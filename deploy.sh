#!/usr/bin/env bash
set -euo pipefail

# ============================================================
# Finance Tracker on Raspberry Pi OS (bookworm) without Docker.
# Docker Compose is the usual way to run it: see docs/OPERATIONS.md.
#
# Safe to run again to update: it keeps backend/.env, backs up the
# database before changing it, and restarts the services.
# ============================================================

PI_USER="${PI_USER:-$USER}"
APP_DIR="${APP_DIR:-$HOME/app}"
PI_HOST="${PI_HOST:-raspberrypi.local}"
ENV_FILE="$APP_DIR/backend/.env"

echo "=== Prerequisites ==="
echo "  1. Raspberry Pi OS (bookworm)"
echo "  2. The code in $APP_DIR. To copy it, run from your dev machine:"
echo "     rsync -avz --exclude=__pycache__ --exclude=.git --exclude=node_modules --exclude=venv \\"
echo "       --exclude=.env --exclude=/backups --exclude=/backend/uploads ./ ${PI_USER}@${PI_HOST}:${APP_DIR}/"
echo "  3. Optional: a Cloudflare account for the tunnel, and an Ollama Cloud API key"
echo ""
read -rp "Press Enter to continue or Ctrl+C to abort..."

# ---- System packages ----
echo ">>> Installing system packages..."
sudo apt-get update -qq
# --no-upgrade: updating the app must not move PostgreSQL to a new major version.
sudo apt-get install -y -qq --no-upgrade \
  curl ca-certificates libgomp1 \
  nginx postgresql postgresql-client \
  python3 python3-pip python3-dev \
  nodejs npm \
  redis-server
sudo systemctl enable --now postgresql redis-server

# The copilot's memory needs pgvector, built for the PostgreSQL version in use.
PG_VERSION="$(pg_lsclusters -h | awk '$3 == 5432 { print $1 }')"
if ! sudo apt-get install -y -qq "postgresql-${PG_VERSION}-pgvector"; then
  echo ">>> Adding the PostgreSQL project's package source for pgvector..."
  sudo /usr/share/postgresql-common/pgdg/apt.postgresql.org.sh -y
  sudo apt-get install -y -qq "postgresql-${PG_VERSION}-pgvector"
fi

# ---- Settings: created once, then kept ----
random_hex() { python3 -c "import secrets; print(secrets.token_hex(32))"; }
set_value() {  # name, value (letters and digits only)
  sed -i "/^$1=/d" "$ENV_FILE"
  printf '\n%s\n' "$1=$2" >> "$ENV_FILE"  # the file may not end in a newline
}

if [ ! -f "$ENV_FILE" ]; then
  echo ">>> Creating $ENV_FILE..."
  DB_PASSWORD_NEW="$(random_hex)"
  (umask 077; cat > "$ENV_FILE" <<ENVEOF
DATABASE_URL=postgresql+asyncpg://finance_user:${DB_PASSWORD_NEW}@localhost:5432/finance_db
DATABASE_URL_SYNC=postgresql+psycopg2://finance_user:${DB_PASSWORD_NEW}@localhost:5432/finance_db
SECRET_KEY=$(random_hex)
REDIS_URL=redis://localhost:6379/0
CELERY_BROKER_URL=redis://localhost:6379/1
CELERY_RESULT_BACKEND=redis://localhost:6379/2
CORS_ORIGINS=http://localhost
OLLAMA_BASE_URL=https://ollama.com
OLLAMA_MODEL=gpt-oss:120b-cloud
OLLAMA_API_KEY=${OLLAMA_API_KEY:-}
UPLOAD_DIR=/var/www/finance-tracker/uploads
ENVEOF
  )
else
  echo ">>> Keeping the settings in $ENV_FILE"
  chmod 600 "$ENV_FILE"
  # Earlier versions of this script used a password that is public on GitHub.
  if grep -q "://finance_user:finance_pass@localhost" "$ENV_FILE"; then
    echo ">>> Replacing the default database password"
    DB_PASSWORD_NEW="$(random_hex)"
    sed -i "s|://finance_user:finance_pass@localhost|://finance_user:${DB_PASSWORD_NEW}@localhost|" "$ENV_FILE"
  fi
  # A key that is missing or copied from .env.example lets anyone forge a sign-in.
  if ! grep -qE "^SECRET_KEY=.{32,}" "$ENV_FILE" || grep -q "^SECRET_KEY=generate-a-random" "$ENV_FILE"; then
    set_value SECRET_KEY "$(random_hex)"
  fi
fi

# ---- PostgreSQL ----
echo ">>> Configuring PostgreSQL..."
# The role's password always follows backend/.env. Sent on stdin, not the command line.
python3 - "$ENV_FILE" <<'PYEOF' | sudo -u postgres psql -Xq -v ON_ERROR_STOP=1
import sys
from urllib.parse import unquote, urlsplit

url = next(l.split("=", 1)[1].strip() for l in open(sys.argv[1]) if l.startswith("DATABASE_URL_SYNC="))
parts = urlsplit(url)
if parts.username != "finance_user" or parts.path != "/finance_db":
    sys.exit("backend/.env must use the finance_user role and the finance_db database")
password = unquote(parts.password or "").replace("'", "''")
print("SELECT 'CREATE ROLE finance_user LOGIN' WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'finance_user')\n\\gexec")
print("SET standard_conforming_strings = on;")
print(f"ALTER ROLE finance_user LOGIN PASSWORD '{password}';")
print("SELECT 'CREATE DATABASE finance_db OWNER finance_user' WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'finance_db')\n\\gexec")
PYEOF
# Needs a superuser, so it cannot be left to the migrations.
sudo -u postgres psql -Xq -v ON_ERROR_STOP=1 -d finance_db -c "CREATE EXTENSION IF NOT EXISTS vector"

# ---- Python dependencies (system-wide, no venv) ----
echo ">>> Installing Python packages..."
sudo pip3 install --break-system-packages -r "$APP_DIR/backend/requirements.txt"

# ---- Frontend ----
echo ">>> Building frontend..."
cd "$APP_DIR/frontend"
npm ci
npm run build
sudo mkdir -p /var/www/finance-tracker/uploads
sudo cp -r dist/* /var/www/finance-tracker/
sudo chown -R "$PI_USER:$PI_USER" /var/www/finance-tracker

# ---- Database changes, after a backup ----
echo ">>> Backing up the database..."
bash "$APP_DIR/backup.sh"
echo ">>> Running database migrations..."
cd "$APP_DIR/backend"
PYTHONPATH="$APP_DIR/backend" alembic upgrade head

# ---- Services ----
echo ">>> Creating services..."
service() {  # name, description, command
  sudo tee "/etc/systemd/system/$1.service" > /dev/null <<SERVICEEOF
[Unit]
Description=$2
After=network.target postgresql.service redis-server.service
Requires=postgresql.service

[Service]
User=${PI_USER}
WorkingDirectory=${APP_DIR}/backend
Environment=PYTHONPATH=${APP_DIR}/backend
Environment=OMP_NUM_THREADS=3
ExecStart=$3
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
SERVICEEOF
}
service finance-api "Finance Tracker API" "/usr/bin/python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1"
# Recurring transactions, alerts and notifications run in these two.
service finance-worker "Finance Tracker background worker" "/usr/bin/python3 -m celery -A app.tasks worker --loglevel=info --concurrency=1"
service finance-beat "Finance Tracker scheduler" "/usr/bin/python3 -m celery -A app.tasks beat --loglevel=info"

sudo tee /etc/systemd/system/finance-backup.service > /dev/null <<SERVICEEOF
[Unit]
Description=Finance Tracker backup
After=postgresql.service

[Service]
Type=oneshot
User=${PI_USER}
ExecStart=/bin/bash ${APP_DIR}/backup.sh
SERVICEEOF
sudo tee /etc/systemd/system/finance-backup.timer > /dev/null <<'TIMEREOF'
[Unit]
Description=Nightly Finance Tracker backup

[Timer]
OnCalendar=*-*-* 03:00
# Runs at the next start if the Pi was off at 3 am.
Persistent=true

[Install]
WantedBy=timers.target
TIMEREOF

sudo systemctl daemon-reload
sudo systemctl enable finance-api finance-worker finance-beat
sudo systemctl restart finance-api finance-worker finance-beat
sudo systemctl enable --now finance-backup.timer

# ---- Nginx: the same config as the Docker image ----
echo ">>> Configuring Nginx..."
sudo cp "$APP_DIR/nginx.conf" /etc/nginx/sites-available/finance-tracker
sudo rm -f /etc/nginx/sites-enabled/default
sudo ln -sf /etc/nginx/sites-available/finance-tracker /etc/nginx/sites-enabled/finance-tracker
sudo nginx -t
sudo systemctl enable nginx
sudo systemctl restart nginx

# ---- Cloudflare Tunnel ----
if ! command -v cloudflared &> /dev/null; then
  echo ">>> Installing Cloudflare Tunnel..."
  curl -fL https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-arm64.deb -o /tmp/cloudflared.deb
  sudo dpkg -i /tmp/cloudflared.deb
  rm /tmp/cloudflared.deb
fi

echo ">>> Waiting for the app to start..."
if ! curl -fsS --retry 30 --retry-delay 2 --retry-all-errors http://127.0.0.1/api/health > /dev/null; then
  echo "The app did not start. See: journalctl -u finance-api -n 50" >&2
  exit 1
fi

echo ""
echo "=== Finance Tracker is running at http://$(hostname -I | awk '{print $1}') ==="
echo ""
echo "  AI features: set OLLAMA_API_KEY in $ENV_FILE, then run"
echo "    sudo systemctl restart finance-api finance-worker finance-beat"
echo "  Public address, one time:"
echo "    cloudflared tunnel login"
echo "    cloudflared tunnel create finance-tracker"
echo "    cloudflared tunnel route dns finance-tracker your-domain.com"
echo "    cloudflared tunnel run finance-tracker"
echo "  Logs: journalctl -u finance-api -f"
echo "  Backups: every night at 3 am in $APP_DIR/backups. Copy them off this Pi too."
