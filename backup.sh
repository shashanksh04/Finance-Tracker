#!/usr/bin/env bash
# Back up and restore the database and uploaded files.
#
#   backup.sh                  back up now
#   backup.sh nightly          back up every night, and at once if the last one is over a day old
#   backup.sh restore          list the backups
#   backup.sh restore <name>   replace the current data with a backup (stop the app first)
#
# In Docker the `backup` service runs this; with deploy.sh, finance-backup.timer does.
# Settings come from the environment or backend/.env: DATABASE_URL_SYNC, UPLOAD_DIR,
# BACKUP_DIR, BACKUP_KEEP (how many to keep) and BACKUP_HOUR (nightly only, 0-23).
set -euo pipefail
umask 077  # backups hold financial data: readable by their owner only

ROOT="$(cd "$(dirname "$0")" && pwd)"

setting() {  # name, default
  local value="${!1:-}"
  if [ -z "$value" ] && [ -f "$ROOT/backend/.env" ]; then
    value="$(sed -n "s/^$1=//p" "$ROOT/backend/.env" | tail -1)"
  fi
  printf '%s' "${value:-$2}"
}

URL="$(setting DATABASE_URL_SYNC '')"
UPLOADS="$(setting UPLOAD_DIR uploads)"
BACKUPS="$(setting BACKUP_DIR "$ROOT/backups")"
KEEP="$(setting BACKUP_KEEP 14)"
HOUR="$(setting BACKUP_HOUR 3)"
[[ "$UPLOADS" = /* ]] || UPLOADS="$ROOT/backend/$UPLOADS"

fail() { echo "backup.sh: $*" >&2; exit 1; }
[[ "$KEEP" =~ ^[1-9][0-9]*$ ]] || fail "BACKUP_KEEP must be a number above 0"
[[ "$HOUR" =~ ^([01]?[0-9]|2[0-3])$ ]] || fail "BACKUP_HOUR must be 0 to 23"
[[ "$URL" =~ ^postgresql[^:]*://([^:@/]+)(:([^@]*))?@([^:/]+)(:([0-9]+))?/([^?]+) ]] || fail "DATABASE_URL_SYNC is missing or not a PostgreSQL address"
export PGUSER="${BASH_REMATCH[1]}" PGHOST="${BASH_REMATCH[4]}" PGPORT="${BASH_REMATCH[6]:-5432}" PGDATABASE="${BASH_REMATCH[7]}"
# Passed through the environment, so it never shows in the process list.
password="${BASH_REMATCH[3]}"
printf -v PGPASSWORD '%b' "${password//%/\\x}"
export PGPASSWORD

mkdir -p "$BACKUPS"

newest_first() { find "$BACKUPS" -maxdepth 1 -name 'finance-*.dump' | sort -r; }

backup() {
  local base
  base="$BACKUPS/finance-$(date +%Y%m%d-%H%M%S)"
  # Written under another name first, so an interrupted run never looks like a backup.
  trap 'rm -f "$BACKUPS"/finance-*.partial' EXIT
  # The database goes first: any file it mentions is then already on disk.
  pg_dump --format=custom --file="$base.dump.partial"
  pg_restore --list "$base.dump.partial" > /dev/null
  if [ -d "$UPLOADS" ]; then
    # Status 1 only means a file changed while it was being read.
    tar --numeric-owner -czf "$base-uploads.tar.gz.partial" -C "$UPLOADS" . || [ $? -eq 1 ]
    mv "$base-uploads.tar.gz.partial" "$base-uploads.tar.gz"
  fi
  mv "$base.dump.partial" "$base.dump"
  echo "Backed up to $base.dump"
}

remove_old() {
  newest_first | tail -n +$((KEEP + 1)) | while read -r dump; do
    rm -f "$dump" "${dump%.dump}-uploads.tar.gz"
  done
}

nightly() {
  if [ -z "$(find "$BACKUPS" -maxdepth 1 -name 'finance-*.dump' -mmin -1440)" ]; then
    bash "$0" now || echo "Backup failed" >&2
  fi
  while true; do
    local now=$((10#$(date +%H) * 3600 + 10#$(date +%M) * 60 + 10#$(date +%S)))
    sleep $(((10#$HOUR * 3600 - now + 86399) % 86400 + 1))
    bash "$0" now || echo "Backup failed" >&2
  done
}

restore() {
  if [ -z "${1:-}" ]; then
    newest_first | sed 's|.*/||'
    return
  fi
  local dump="$BACKUPS/$(basename "$1")" others answer
  [ -f "$dump" ] || fail "no backup called $(basename "$1") in $BACKUPS"
  others="$(psql -XAtc "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid()")"
  [ "$others" = 0 ] || fail "the database is in use. Stop the app first, then try again."

  echo "This replaces everything now in the app with $(basename "$dump")."
  echo "The current data is backed up first."
  read -rp "Type 'restore' to continue: " answer
  [ "$answer" = restore ] || fail "cancelled, nothing was changed"
  backup

  # Written out in full before touching the database, then applied as one
  # transaction: it either all works or changes nothing.
  local sql="$BACKUPS/finance-restore.sql.partial"
  cat > "$sql" <<'SQL'
DO $$
DECLARE item record;
BEGIN
  FOR item IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' LOOP
    EXECUTE format('DROP TABLE public.%I CASCADE', item.tablename);
  END LOOP;
  FOR item IN SELECT typname FROM pg_type WHERE typtype = 'e' AND typnamespace = 'public'::regnamespace LOOP
    EXECUTE format('DROP TYPE public.%I CASCADE', item.typname);
  END LOOP;
END $$;
SQL
  pg_restore --no-owner --no-privileges --no-comments --file=- "$dump" >> "$sql"
  psql -Xq --single-transaction -v ON_ERROR_STOP=1 -f "$sql" > /dev/null
  if [ -f "${dump%.dump}-uploads.tar.gz" ]; then
    mkdir -p "$UPLOADS"
    tar --numeric-owner -xzpf "${dump%.dump}-uploads.tar.gz" -C "$UPLOADS"
  else
    echo "This backup has no uploaded files, so those were left as they are." >&2
  fi
  echo "Restored. Start the app again."
}

case "${1:-now}" in
  now) backup; remove_old ;;
  nightly) nightly ;;
  restore) restore "${2:-}" ;;
  *) fail "unknown command '$1'. Use now, nightly or restore." ;;
esac
