#!/usr/bin/env bash
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate --no-input
python manage.py seed_catalog

if [ -n "${INITIAL_ADMIN_EMAIL:-}" ] && [ -n "${INITIAL_ADMIN_PASSWORD:-}" ]; then
  python manage.py create_first_admin "$INITIAL_ADMIN_EMAIL" \
    --name "${INITIAL_ADMIN_NAME:-Admin Toko}" \
    --password "$INITIAL_ADMIN_PASSWORD"
fi
