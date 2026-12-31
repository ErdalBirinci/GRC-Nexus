# GRC Nexus Desktop (Windows)

Windows desktop wrapper for the local synthetic GRC Nexus demo. The app bundles:

- an Electron shell (`main.mjs`) that starts PostgreSQL, the API and a local web server;
- embedded PostgreSQL 17 binaries (`embedded-postgres`);
- the FastAPI backend packaged with PyInstaller (`resources/api`);
- the built React frontend (`resources/web`).

Local data (database, uploaded evidence, logs) is stored in `%APPDATA%\GRC Nexus`.

The app runs with `AUTH_MODE=dev` and synthetic demo data only. Choose a development identity
(for example `dev-acme-admin`) in the app, as in the local Docker stack.

## Build

From `apps/desktop` in Git Bash:

```bash
# 1. Frontend bundle
(cd ../web && npm run build)

# 2. Python environment for the API bundle
uv venv --python 3.12 build/venv
uv pip install --python build/venv/Scripts/python.exe -r ../api/pyproject.toml pyinstaller pillow

# 3. API executable (Windows-style absolute paths are required for --add-data)
P=$(cygpath -m "$(pwd)")
build/venv/Scripts/python.exe -m PyInstaller --noconfirm --clean --onedir \
  --name grc-nexus-api --distpath "$P/resources/api-tmp" --workpath "$P/build/api-work" \
  --specpath "$P/build" --paths "$P/../api" \
  --add-data "$P/../api/alembic;alembic" --add-data "$P/../api/alembic.ini;." \
  --collect-submodules app --collect-submodules alembic --collect-submodules uvicorn \
  --collect-submodules sqlalchemy.dialects.postgresql --hidden-import app.main \
  "$P/api_launcher.py"
shopt -s dotglob
mv resources/api-tmp/grc-nexus-api/* resources/api/ && rmdir resources/api-tmp/grc-nexus-api

# 4. Static assets
rm -rf resources/web && cp -r ../web/dist resources/web

# 5. Install desktop dependencies (only needed once)
npm install --no-audit --no-fund

# 6. Package
npm run dist
```

Artifacts are written to `apps/desktop/dist/`:

- `GRC-Nexus-Setup-<version>.exe` - per-user installer;
- `GRC-Nexus-<version>-portable.exe` - single-file portable app.

The executables are not code-signed, so Windows SmartScreen can show a warning on first launch.

## Development run

`npm start` runs the app from `apps/desktop` using the files in `resources/`.
