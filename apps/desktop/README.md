# GRC Nexus Desktop (Windows)

Windows desktop wrapper for the local synthetic GRC Nexus demo. The app bundles:

- an Electron shell (`main.mjs`) that starts PostgreSQL, the API and a local web server;
- embedded PostgreSQL 17 binaries (`embedded-postgres`);
- the FastAPI backend packaged with PyInstaller (`resources/api`);
- the built React frontend (`resources/web`).

Local data (database, uploaded evidence, logs) is stored in `%APPDATA%\GRC Nexus`.

The app runs with `AUTH_MODE=dev` and synthetic demo data only by default. Choose a development
identity (for example `dev-acme-admin`) in the app, as in the local Docker stack. The chosen
identity, language and theme persist between launches because the web server uses a stable port
(`17645`, with nearby fallback ports if it is busy).

## Data menu

- **Back up data...** stops the local API and PostgreSQL, then writes a `.zip` archive with the
  database directory, evidence files and a manifest.
- **Restore data...** replaces the local database and evidence files from a backup archive.
  A single-instance lock prevents other app instances from running at the same time.
- **Open settings file (config.json)** opens `%APPDATA%\GRC Nexus\config.json`.
- Scripted backups: `"GRC Nexus.exe" --backup=C:\path\backup.zip` and
  `"GRC Nexus.exe" --restore=C:\path\backup.zip` perform the same operation, then exit.

## Tray and notifications

A tray icon opens the app and keeps a **Quit** action. While an identity is selected, the app
checks every minute for new unread notifications and shows a Windows notification for each new
item.

## Real OIDC sign-in

Edit `%APPDATA%\GRC Nexus\config.json` (Data > Open settings file):

```json
{
  "authMode": "oidc",
  "oidc": {
    "issuerUrl": "https://idp.example.com",
    "clientId": "grc-nexus-desktop",
    "clientSecret": "your-client-secret",
    "scopes": "openid profile email",
    "redirectUri": ""
  }
}
```

When `redirectUri` is empty, the app registers
`http://127.0.0.1:17645/api/v1/auth/oidc/callback` as the callback. Register the same URL at
your identity provider. If required fields are missing, the app falls back to the development
identity selector and writes a line to `logs/desktop.log`. Restart the app after editing the
file. The API still runs with `APP_ENV=local`, so keep the original `authMode: "dev"` for
synthetic demo use.

## Auto-update

The app checks GitHub releases (`ErdalBirinci/GRC-Nexus`) for updates after start-up and from
Help > Check for updates. Checks need a published release built with the same version scheme.
Windows installs updates only when both builds use the same code-signing identity; the current
builds are unsigned, so the installer can download an update but Windows rejects its signature.
Code signing is required before auto-update can install files.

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
