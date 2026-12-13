#!/bin/sh
set -eu

# The Railway volume must be mounted at /data and DATABASE_PATH must point
# to /data/db.sqlite3 before this script runs.
mkdir -p "$(dirname "${DATABASE_PATH:-/data/db.sqlite3}")"

python manage.py migrate --noinput
python manage.py collectstatic --noinput

# Import the assessment CSV only on a new/empty persistent database. This
# avoids re-importing 8,151 source rows on every restart or cold wake.
if ! python manage.py shell -c "from fuel.models import Station; raise SystemExit(0 if Station.objects.exists() else 1)"; then
    echo "No fuel stations found; importing the assessment CSV into the persistent database."
    python manage.py import_fuel_prices data/fuel-prices-for-be-assessment.csv --policy "${FUEL_PRICE_POLICY:-min}"
else
    echo "Fuel station data already exists; skipping CSV import."
fi

exec gunicorn config.wsgi:application \
    --bind "0.0.0.0:${PORT:-8000}" \
    --workers 1 \
    --threads 4 \
    --timeout 120 \
    --access-logfile - \
    --error-logfile -
