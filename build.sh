#!/usr/bin/env bash
# Build script run by the host (Render) on every deploy.
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --noinput
python manage.py migrate --noinput

# Optional: create the demo accounts and sample project (set SEED_DEMO_DATA=True on the host). Safe to repeat.
if [ "${SEED_DEMO_DATA:-}" = "True" ]; then
  python manage.py seed_demo
fi
