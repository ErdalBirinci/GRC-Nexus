"""Re-encrypt Integration Hub credentials with the active encryption key.

Operator command::

    python -m app.rotate_integration_keys --dry-run
    python -m app.rotate_integration_keys

Set ``INTEGRATION_ENCRYPTION_KEYS`` to a comma-separated ``id:base64key`` list that
contains both old and new keys, and set ``INTEGRATION_ACTIVE_KEY_ID`` to the new key.
The command needs ``DATABASE_ADMIN_URL`` with an RLS-bypass role to list tenants and
then switches to an explicit tenant context for every update.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import secret_box
from app.core.config import Settings, get_settings
from app.core.database import create_engine, create_session_factory
from app.core.logging import configure_logging
from app.core.tenant_context import set_current_tenant_setting
from app.modules.integrations.models import Integration
from app.modules.organizations.models import Organization


class KeyRotationConfigError(RuntimeError):
    """Raised when key rotation configuration is missing or unsafe."""


@dataclass
class RotationResult:
    tenants: int = 0
    scanned: int = 0
    rotated: int = 0
    skipped_current: int = 0
    failed: int = 0


async def _list_tenant_ids(session_factory: async_sessionmaker[AsyncSession]) -> list[uuid.UUID]:
    async with session_factory() as session, session.begin():
        can_bypass = await session.scalar(
            text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user")
        )
        if can_bypass is not True:
            raise KeyRotationConfigError(
                "DATABASE_ADMIN_URL must use a role with RLS bypass (superuser or BYPASSRLS)."
            )
        return list(await session.scalars(select(Organization.id).order_by(Organization.id)))


def _load_keys(settings: Settings) -> tuple[dict[str, str], str]:
    try:
        return secret_box.load_keyring(
            settings.integration_encryption_keys,
            settings.integration_encryption_key,
            settings.integration_active_key_id,
        )
    except secret_box.SecretBoxError as exc:
        raise KeyRotationConfigError(str(exc)) from None


async def rotate_integration_keys(
    settings: Settings,
    *,
    dry_run: bool = False,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> RotationResult:
    keys, active_key_id = _load_keys(settings)
    owned_engine = None
    if session_factory is None:
        if not settings.database_admin_url:
            raise KeyRotationConfigError("DATABASE_ADMIN_URL is required for key rotation.")
        owned_engine = create_engine(settings, admin=True)
        session_factory = create_session_factory(owned_engine)
    result = RotationResult()
    try:
        tenant_ids = await _list_tenant_ids(session_factory)
        result.tenants = len(tenant_ids)
        for tenant_id in tenant_ids:
            async with session_factory() as session, session.begin():
                await set_current_tenant_setting(session, tenant_id)
                rows = list(
                    await session.scalars(
                        select(Integration)
                        .where(
                            Integration.tenant_id == tenant_id,
                            Integration.credentials_ciphertext.is_not(None),
                        )
                        .with_for_update()
                    )
                )
                for integration in rows:
                    result.scanned += 1
                    if (
                        integration.credentials_ciphertext is None
                        or integration.credentials_nonce is None
                    ):
                        result.failed += 1
                        continue
                    stored_key_id = integration.credentials_key_id or "v1"
                    if stored_key_id == active_key_id:
                        result.skipped_current += 1
                        continue
                    old_key = keys.get(stored_key_id)
                    if old_key is None:
                        result.failed += 1
                        continue
                    try:
                        plaintext = secret_box.decrypt_secret(
                            secret_box.EncryptedSecret(
                                nonce=integration.credentials_nonce,
                                ciphertext=integration.credentials_ciphertext,
                            ),
                            old_key,
                            aad=secret_box.tenant_aad(tenant_id),
                        )
                        encrypted = secret_box.encrypt_secret(
                            plaintext,
                            keys[active_key_id],
                            aad=secret_box.tenant_aad(tenant_id),
                        )
                    except secret_box.SecretBoxError:
                        result.failed += 1
                        continue
                    if not dry_run:
                        integration.credentials_ciphertext = encrypted.ciphertext
                        integration.credentials_nonce = encrypted.nonce
                        integration.credentials_key_id = active_key_id
                    result.rotated += 1
    finally:
        if owned_engine is not None:
            await owned_engine.dispose()
    return result


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Re-encrypt Integration Hub credentials with the active key."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Check and count credentials that need rotation without writing changes.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        settings = get_settings()
        configure_logging(settings.log_level)
        result = asyncio.run(rotate_integration_keys(settings, dry_run=bool(args.dry_run)))
    except ValidationError:
        print(
            "Key rotation failed: invalid configuration. Check the API settings.",
            file=sys.stderr,
        )
        return 1
    except KeyRotationConfigError as exc:
        print(f"Key rotation failed: {exc}", file=sys.stderr)
        return 1
    except SQLAlchemyError as exc:
        print(
            f"Key rotation failed: database error ({type(exc).__name__}). "
            "Check DATABASE_ADMIN_URL and that the migrations are applied.",
            file=sys.stderr,
        )
        return 1
    prefix = "Dry run" if args.dry_run else "Key rotation"
    print(
        f"{prefix} complete: tenants={result.tenants} scanned={result.scanned} "
        f"rotated={result.rotated} skipped_current={result.skipped_current} "
        f"failed={result.failed}"
    )
    return 0 if result.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
