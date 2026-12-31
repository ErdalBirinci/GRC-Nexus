import hashlib

import pytest

from app.seed import (
    FOUNDATION_SEED,
    ISO27001_ANNEX_A_SPECS,
    ISO27001_CLAUSE_SPECS,
    PHASE1_DEMO_SEED,
    PHASE2_DEMO_SEED,
    PHASE3_DEMO_SEED,
    PHASE4_DOCUMENT_ACCESS_SEED,
    PHASE5_DEMO_SEED,
    PHASE6_DEMO_SEED,
    PHASE8_DEMO_SEED,
    PHASE9_DEMO_SEED,
    PHASE10_DEMO_SEED,
    PHASE11_DEMO_SEED,
    PHASE12_DEMO_SEED,
    PHASE14_DEMO_SEED,
    PHASE15_DEMO_SEED,
    SeedConflictError,
    SeedManifest,
    run_seed,
)


def test_foundation_seed_checksum_stays_compatible() -> None:
    expected = hashlib.sha256(
        b'{"name":"foundation-scaffold","records":[],"synthetic_only":true,"version":"phase0.1"}'
    ).hexdigest()

    assert FOUNDATION_SEED.checksum == expected


def test_phase1_seed_checksum_covers_seed_records() -> None:
    assert PHASE1_DEMO_SEED.records
    changed = SeedManifest(
        name=PHASE1_DEMO_SEED.name,
        version=PHASE1_DEMO_SEED.version,
        synthetic_only=True,
        records=PHASE1_DEMO_SEED.records[:-1],
    )

    assert changed.checksum != PHASE1_DEMO_SEED.checksum


def test_phase2_seed_checksum_covers_seed_records() -> None:
    assert PHASE2_DEMO_SEED.records
    changed = SeedManifest(
        name=PHASE2_DEMO_SEED.name,
        version=PHASE2_DEMO_SEED.version,
        synthetic_only=True,
        records=PHASE2_DEMO_SEED.records[:-1],
    )

    assert changed.checksum != PHASE2_DEMO_SEED.checksum


def test_phase3_seed_checksum_covers_seed_records() -> None:
    assert PHASE3_DEMO_SEED.records
    changed = SeedManifest(
        name=PHASE3_DEMO_SEED.name,
        version=PHASE3_DEMO_SEED.version,
        synthetic_only=True,
        records=PHASE3_DEMO_SEED.records[:-1],
    )

    assert changed.checksum != PHASE3_DEMO_SEED.checksum


def test_phase4_document_seed_checksum_covers_seed_records() -> None:
    assert PHASE4_DOCUMENT_ACCESS_SEED.records
    changed = SeedManifest(
        name=PHASE4_DOCUMENT_ACCESS_SEED.name,
        version=PHASE4_DOCUMENT_ACCESS_SEED.version,
        synthetic_only=True,
        records=PHASE4_DOCUMENT_ACCESS_SEED.records[:-1],
    )

    assert changed.checksum != PHASE4_DOCUMENT_ACCESS_SEED.checksum


def test_phase5_seed_checksum_covers_seed_records() -> None:
    assert PHASE5_DEMO_SEED.records
    changed = SeedManifest(
        name=PHASE5_DEMO_SEED.name,
        version=PHASE5_DEMO_SEED.version,
        synthetic_only=True,
        records=PHASE5_DEMO_SEED.records[:-1],
    )

    assert changed.checksum != PHASE5_DEMO_SEED.checksum


def test_phase6_seed_checksum_covers_seed_records() -> None:
    assert PHASE6_DEMO_SEED.records
    changed = SeedManifest(
        name=PHASE6_DEMO_SEED.name,
        version=PHASE6_DEMO_SEED.version,
        synthetic_only=True,
        records=PHASE6_DEMO_SEED.records[:-1],
    )

    assert changed.checksum != PHASE6_DEMO_SEED.checksum


def test_phase8_seed_checksum_covers_seed_records() -> None:
    assert PHASE8_DEMO_SEED.records
    changed = SeedManifest(
        name=PHASE8_DEMO_SEED.name,
        version=PHASE8_DEMO_SEED.version,
        synthetic_only=True,
        records=PHASE8_DEMO_SEED.records[:-1],
    )

    assert changed.checksum != PHASE8_DEMO_SEED.checksum


def test_phase9_seed_checksum_covers_seed_records() -> None:
    assert PHASE9_DEMO_SEED.records
    changed = SeedManifest(
        name=PHASE9_DEMO_SEED.name,
        version=PHASE9_DEMO_SEED.version,
        synthetic_only=True,
        records=PHASE9_DEMO_SEED.records[:-1],
    )

    assert changed.checksum != PHASE9_DEMO_SEED.checksum


def test_phase10_seed_checksum_covers_seed_records() -> None:
    assert PHASE10_DEMO_SEED.records
    changed = SeedManifest(
        name=PHASE10_DEMO_SEED.name,
        version=PHASE10_DEMO_SEED.version,
        synthetic_only=True,
        records=PHASE10_DEMO_SEED.records[:-1],
    )

    assert changed.checksum != PHASE10_DEMO_SEED.checksum


def test_phase11_seed_checksum_covers_seed_records() -> None:
    assert PHASE11_DEMO_SEED.records
    changed = SeedManifest(
        name=PHASE11_DEMO_SEED.name,
        version=PHASE11_DEMO_SEED.version,
        synthetic_only=True,
        records=PHASE11_DEMO_SEED.records[:-1],
    )

    assert changed.checksum != PHASE11_DEMO_SEED.checksum


def test_phase12_seed_checksum_covers_seed_records() -> None:
    assert PHASE12_DEMO_SEED.records
    changed = SeedManifest(
        name=PHASE12_DEMO_SEED.name,
        version=PHASE12_DEMO_SEED.version,
        synthetic_only=True,
        records=PHASE12_DEMO_SEED.records[:-1],
    )

    assert changed.checksum != PHASE12_DEMO_SEED.checksum


def test_phase15_seed_checksum_covers_seed_records() -> None:
    assert PHASE15_DEMO_SEED.records
    changed = SeedManifest(
        name=PHASE15_DEMO_SEED.name,
        version=PHASE15_DEMO_SEED.version,
        synthetic_only=True,
        records=PHASE15_DEMO_SEED.records[:-1],
    )

    assert changed.checksum != PHASE15_DEMO_SEED.checksum
    assert {(record["role"], record["permission"]) for record in PHASE15_DEMO_SEED.records} == {
        ("Organization Administrator", "action.approve"),
        ("Auditor", "action.approve"),
    }


def test_phase14_seed_checksum_covers_seed_records() -> None:
    assert PHASE14_DEMO_SEED.records
    changed = SeedManifest(
        name=PHASE14_DEMO_SEED.name,
        version=PHASE14_DEMO_SEED.version,
        synthetic_only=True,
        records=PHASE14_DEMO_SEED.records[:-1],
    )

    assert changed.checksum != PHASE14_DEMO_SEED.checksum


def test_phase14_iso27001_catalog_has_full_annex_a() -> None:
    framework_records = [
        record for record in PHASE14_DEMO_SEED.records if record["kind"] == "framework"
    ]
    requirement_records = [
        record for record in PHASE14_DEMO_SEED.records if record["kind"] == "requirement"
    ]

    assert len(framework_records) == 1
    assert framework_records[0]["code"] == "iso-27001-2022"
    codes = [record["requirement_code"] for record in requirement_records]
    assert len(codes) == len(set(codes))
    assert len(ISO27001_CLAUSE_SPECS) == 23
    assert len(ISO27001_ANNEX_A_SPECS) == 93
    assert len(requirement_records) == 116
    assert len(PHASE14_DEMO_SEED.records) == 117
    themes = [theme for _, theme, _ in ISO27001_ANNEX_A_SPECS]
    assert themes.count("Organizational") == 37
    assert themes.count("People") == 8
    assert themes.count("Physical") == 14
    assert themes.count("Technological") == 34


@pytest.mark.asyncio
async def test_unknown_seed_manifest_is_rejected() -> None:
    manifest = SeedManifest(name="unknown-seed", version="1", synthetic_only=True)

    with pytest.raises(SeedConflictError, match="has no applier"):
        await run_seed(None, manifest)  # type: ignore[arg-type]
