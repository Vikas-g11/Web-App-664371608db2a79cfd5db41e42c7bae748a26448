#!/bin/bash
set -e

python manage.py migrate --noinput
python manage.py collectstatic --noinput

exec gunicorn app.wsgi:application \
    --bind 0.0.0.0:8000 \
    --workers 2 \
    --threads 2 \
    --timeout 60
