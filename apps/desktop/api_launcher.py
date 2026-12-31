"""Entry point for the bundled GRC Nexus API used by the Windows desktop app.

It applies migrations, bootstraps the limited application role, runs the synthetic
seed and then serves the API on 127.0.0.1. Only a local synthetic demo.
"""

import asyncio
import os
import sys
from pathlib import Path


def _bundle_root() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def _run_migrations() -> None:
    from alembic import command
    from alembic.config import Config

    root = _bundle_root()
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "alembic"))
    command.upgrade(config, "head")


def _run_bootstrap() -> None:
    from app.core.config import get_settings
    from app.db_bootstrap import ensure_app_role

    settings = get_settings()
    if settings.database_admin_url is None:
        raise RuntimeError("DATABASE_ADMIN_URL is required for desktop startup.")
    asyncio.run(ensure_app_role(settings.database_admin_url, settings.database_url))


def _run_seed() -> None:
    from app.seed import main as seed_main

    if seed_main() != 0:
        raise RuntimeError("Synthetic seed failed.")


def main() -> int:
    try:
        _run_migrations()
        _run_bootstrap()
        _run_seed()
    except Exception as exc:  # noqa: BLE001 - desktop startup must log a safe failure
        print(f"GRC Nexus desktop startup failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    import uvicorn

    from app.main import app as fastapi_app

    port = int(os.environ.get("GRC_API_PORT", "8000"))
    log_level = os.environ.get("LOG_LEVEL", "INFO").lower()
    uvicorn.run(fastapi_app, host="127.0.0.1", port=port, log_level=log_level, access_log=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
