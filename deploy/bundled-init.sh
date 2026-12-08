#!/bin/sh
# The bundled Postgres's first start (deploy/compose.yaml, deploy/demo/compose.yaml): what a DBA
# does with install.sql, done once. Runs in the Planlayer image as the database's superuser
# (PGHOST, PGUSER, PGPASSWORD). The app role's and the backup role's passwords are taken from
# PLANLAYER_APP_DATABASE_URL and PLANLAYER_BACKUP_DATABASE_URL (and, for the demo's warehouse,
# the source role's from PLANLAYER_SOURCE_DATABASE_URL), so they are set in one place.
#
#   bundled-init.sh          app store and output in one database; the source is elsewhere
#   bundled-init.sh --demo   also the Nordwerk test warehouse (schemas bronze and gold), the
#                            migrations and the demo's data (planlayer seed-demo)
set -eu

mode=${1:-}
part() {
  python -c 'import sys; from sqlalchemy import make_url; print(getattr(make_url(sys.argv[1]), sys.argv[2]) or "")' "$1" "$2"
}
db=$(part "$PLANLAYER_APP_DATABASE_URL" database)

# Names go to psql as variables, which it quotes (:'name', :"name"); passwords as environment
# variables a prelude reads with \getenv, so they are on no command line.
exists=$(echo "SELECT 1 FROM pg_database WHERE datname = :'db'" | psql -tA -d postgres -v db="$db")
if [ -n "$exists" ]; then
  echo "database $db exists; nothing to do"
  exit 0
fi
prelude=$(mktemp)
trap 'rm -f "$prelude"; echo "first start failed: remove the database volume (docker compose down -v) and start again" >&2' EXIT
cat > "$prelude" <<'SQL'
\getenv app_password INIT_APP_PASSWORD
\getenv backup_password INIT_BACKUP_PASSWORD
\getenv source_password INIT_SOURCE_PASSWORD
SQL
INIT_APP_PASSWORD=$(part "$PLANLAYER_APP_DATABASE_URL" password)
export INIT_APP_PASSWORD

set -- -q -v ON_ERROR_STOP=1 -d postgres -v app_db="$db" \
  -v app_role="$(part "$PLANLAYER_APP_DATABASE_URL" username)"
if [ -n "${PLANLAYER_BACKUP_DATABASE_URL:-}" ]; then
  set -- "$@" -v backup_role="$(part "$PLANLAYER_BACKUP_DATABASE_URL" username)"
  INIT_BACKUP_PASSWORD=$(part "$PLANLAYER_BACKUP_DATABASE_URL" password)
  export INIT_BACKUP_PASSWORD
fi

echo 'CREATE DATABASE :"db"' | psql -v ON_ERROR_STOP=1 -d postgres -v db="$db"
if [ "$mode" = "--demo" ]; then
  psql -v ON_ERROR_STOP=1 -d "$db" -c "CREATE SCHEMA bronze" -c "CREATE SCHEMA gold"
  # The superuser's URL without its password, which libpq takes from PGPASSWORD.
  url=$(INIT_DB="$db" python -c 'import os; from sqlalchemy import URL; print(URL.create("postgresql", os.environ["PGUSER"], None, os.environ["PGHOST"], database=os.environ["INIT_DB"]).render_as_string())')
  gen-testdata --db "$url" --variant standard
  set -- "$@" -v source_schema=gold \
    -v source_role="$(part "$PLANLAYER_SOURCE_DATABASE_URL" username)"
  INIT_SOURCE_PASSWORD=$(part "$PLANLAYER_SOURCE_DATABASE_URL" password)
  export INIT_SOURCE_PASSWORD
fi
psql "$@" -f "$prelude" -f /app/deploy/install.sql
rm -f "$prelude"
echo "database $db created with the install script"

if [ "$mode" = "--demo" ]; then
  planlayer migrate
  planlayer seed-demo
fi
trap - EXIT
