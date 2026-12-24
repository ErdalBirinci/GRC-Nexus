#!/bin/sh
set -eu

echo "Running database migrations..."
uv run --no-sync alembic upgrade head

echo "Bootstrapping the application database role..."
uv run --no-sync python -m app.db_bootstrap

echo "Running synthetic demo seed..."
uv run --no-sync python -m app.seed
