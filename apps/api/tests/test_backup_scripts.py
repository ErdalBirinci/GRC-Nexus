import hashlib
import os
import secrets
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = ROOT / "scripts"
PASSPHRASE = secrets.token_urlsafe(24)

pytestmark = pytest.mark.skipif(
    any(shutil.which(tool) is None for tool in ("bash", "gpg", "tar", "gzip")),
    reason="backup script tests need bash, gpg, tar and gzip",
)


def _bash() -> str:
    bash = shutil.which("bash")
    assert bash is not None
    return bash


def _bash_path(path: Path) -> str:
    value = path.as_posix()
    if os.name != "nt":
        return value
    result = subprocess.run(  # noqa: S603 - fixed local cygpath call
        [_bash(), "-c", 'cygpath -u "$1"', "cygpath", value],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    return result.stdout.strip() if result.returncode == 0 else value


def _write_executable(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


@pytest.fixture
def gpg_home() -> str:
    result = subprocess.run(  # noqa: S603 - fixed local mktemp call
        [_bash(), "-c", "mktemp -d /tmp/grc-nexus-gpg.XXXXXX"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    path = result.stdout.strip()
    yield path
    subprocess.run(  # noqa: S603 - fixed local cleanup call
        [_bash(), "-c", 'rm -rf "$1"', "cleanup", path],
        capture_output=True,
        timeout=10,
        check=False,
    )


def _base_env(tmp_path: Path, gpg_home: str) -> dict[str, str]:
    passphrase = tmp_path / "passphrase.txt"
    passphrase.write_text(f"{PASSPHRASE}\n", encoding="utf-8")
    env = os.environ.copy()
    env.update(
        {
            "GNUPGHOME": gpg_home,
            "BACKUP_GPG_PASSPHRASE_FILE": _bash_path(passphrase),
        }
    )
    return env


def _run_script(
    name: str,
    env: dict[str, str],
    args: list[str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed repository scripts, test-controlled env
        [_bash(), str(SCRIPTS / name), *(args or [])],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def _decrypt(env: dict[str, str], encrypted: Path, output: Path) -> bytes:
    result = subprocess.run(  # noqa: S603 - fixed local gpg command
        [
            _bash(),
            "-c",
            "gpg --batch --yes --pinentry-mode loopback "
            '--passphrase-file "$BACKUP_GPG_PASSPHRASE_FILE" '
            '--decrypt --output "$1" "$2"',
            "gpg-decrypt",
            str(output),
            str(encrypted),
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return output.read_bytes()


def test_database_backup_encrypts_verifies_metrics_and_copies_offsite(
    tmp_path: Path, gpg_home: str
) -> None:
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    _write_executable(
        fake_bin / "pg_dump",
        "#!/usr/bin/env bash\nprintf 'synthetic-database-dump-contents\\n'\n",
    )
    rclone_log = tmp_path / "rclone.log"
    _write_executable(
        fake_bin / "rclone",
        '#!/usr/bin/env bash\nprintf \'%s\\n\' "$*" >> "$FAKE_RCLONE_LOG"\n',
    )
    dest = tmp_path / "backups"
    metrics = tmp_path / "grc_nexus_backup.prom"
    env = _base_env(tmp_path, gpg_home)
    env.update(
        {
            "PATH": f"{fake_bin}{os.pathsep}{env.get('PATH', '')}",
            "FAKE_RCLONE_LOG": _bash_path(rclone_log),
            "BACKUP_MODE": "direct",
            "PGDATABASE": "synthetic_backup",
            "BACKUP_DEST_DIR": _bash_path(dest),
            "BACKUP_ENCRYPTION": "gpg",
            "BACKUP_OFFSITE_REMOTE": "remote:grc-nexus/backups/",
            "BACKUP_METRICS_FILE": _bash_path(metrics),
        }
    )

    result = _run_script("backup-database.sh", env)

    assert result.returncode == 0, result.stderr
    assert PASSPHRASE not in result.stdout + result.stderr
    archives = list(dest.glob("synthetic_backup_*.dump.gpg"))
    assert len(archives) == 1
    archive = archives[0]
    checksum_file = Path(f"{archive}.sha256")
    assert checksum_file.is_file()
    expected_hash = hashlib.sha256(archive.read_bytes()).hexdigest()
    assert checksum_file.read_text(encoding="utf-8").split()[0] == expected_hash
    decrypted = _decrypt(env, archive, tmp_path / "decrypted.dump")
    assert decrypted == b"synthetic-database-dump-contents\n"
    assert b"synthetic-database-dump-contents" not in archive.read_bytes()
    metrics_text = metrics.read_text(encoding="utf-8")
    assert "grc_nexus_database_backup_last_success_timestamp_seconds " in metrics_text
    assert "grc_nexus_database_backup_last_size_bytes " in metrics_text
    assert "grc_nexus_database_backup_last_duration_seconds " in metrics_text
    rclone_calls = rclone_log.read_text(encoding="utf-8").splitlines()
    assert len(rclone_calls) == 2
    assert all("copyto" in call and "--immutable" in call for call in rclone_calls)
    assert f"remote:grc-nexus/backups/{archive.name}" in rclone_calls[0]
    assert f"remote:grc-nexus/backups/{checksum_file.name}" in rclone_calls[1]


def test_database_backup_rejects_plaintext_offsite_copy(tmp_path: Path, gpg_home: str) -> None:
    dest = tmp_path / "backups"
    env = _base_env(tmp_path, gpg_home)
    env.update(
        {
            "BACKUP_MODE": "direct",
            "PGDATABASE": "synthetic_backup",
            "BACKUP_DEST_DIR": _bash_path(dest),
            "BACKUP_OFFSITE_REMOTE": "remote:grc-nexus/backups",
        }
    )

    result = _run_script("backup-database.sh", env)

    assert result.returncode == 1
    assert "BACKUP_OFFSITE_REMOTE requires BACKUP_ENCRYPTION=gpg" in result.stderr
    assert not dest.exists()


def test_object_storage_backup_and_restore_drill_detect_tampering(
    tmp_path: Path, gpg_home: str
) -> None:
    source = tmp_path / "evidence"
    (source / "nested").mkdir(parents=True)
    (source / "evidence.pdf").write_bytes(b"%PDF-1.7\nSynthetic evidence\n")
    (source / "nested" / "policy.txt").write_text("synthetic policy\n", encoding="utf-8")
    dest = tmp_path / "backups"
    metrics = tmp_path / "grc_nexus_object_backup.prom"
    env = _base_env(tmp_path, gpg_home)
    env.update(
        {
            "BACKUP_STORAGE_MODE": "path",
            "BACKUP_STORAGE_PATH": _bash_path(source),
            "BACKUP_DEST_DIR": _bash_path(dest),
            "BACKUP_ENCRYPTION": "gpg",
            "BACKUP_METRICS_FILE": _bash_path(metrics),
        }
    )

    backup_result = _run_script("backup-object-storage.sh", env)

    assert backup_result.returncode == 0, backup_result.stderr
    archives = list(dest.glob("object_storage_*.tar.gz.gpg"))
    assert len(archives) == 1
    archive = archives[0]
    assert Path(f"{archive}.sha256").is_file()
    metrics_text = metrics.read_text(encoding="utf-8")
    assert "grc_nexus_object_backup_last_success_timestamp_seconds " in metrics_text
    assert "grc_nexus_object_backup_last_size_bytes " in metrics_text

    drill_env = env.copy()
    drill_env.update(
        {
            "OBJECT_BACKUP_FILE": _bash_path(archive),
            "OBJECT_COMPARE_PATH": _bash_path(source),
        }
    )
    drill_result = _run_script("restore-object-storage-drill.sh", drill_env)
    assert drill_result.returncode == 0, drill_result.stderr
    assert "Object-storage restore drill passed:" in drill_result.stdout
    assert "source comparison: passed" in drill_result.stdout
    assert "restored files: 2" in drill_result.stdout

    archive.write_bytes(archive.read_bytes() + b"tampered")
    tampered_result = _run_script("restore-object-storage-drill.sh", drill_env)
    assert tampered_result.returncode == 1
    assert "Checksum mismatch" in tampered_result.stderr
