#!/bin/sh
set -e

# SQLite is created and upgraded by the app itself, PostgreSQL by Alembic
case "$DATABASE_URL" in
  postgres*) alembic upgrade head ;;
esac

exec "$@"
