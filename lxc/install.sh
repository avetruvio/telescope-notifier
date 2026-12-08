#!/usr/bin/env bash
set -euo pipefail

# Installer for Debian/Ubuntu LXC containers (run as root inside the LXC).
APP_DIR="/opt/telescope-notifier"
STATE_DIR="/var/lib/telescope-notifier"
ENV_FILE="/etc/telescope-notifier.env"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(dirname "$SCRIPT_DIR")"

if [[ $EUID -ne 0 ]]; then
  echo "Run as root inside the LXC container." >&2
  exit 1
fi

apt-get update
apt-get install -y --no-install-recommends python3 python3-venv ca-certificates

if ! id -u notifier >/dev/null 2>&1; then
  useradd --system --no-create-home --shell /usr/sbin/nologin notifier
fi

mkdir -p "$APP_DIR" "$STATE_DIR"
cp -r "$REPO_DIR/app" "$REPO_DIR/requirements.txt" "$APP_DIR/"

python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install --no-cache-dir -r "$APP_DIR/requirements.txt"

if [[ ! -f "$ENV_FILE" ]]; then
  cp "$REPO_DIR/.env.example" "$ENV_FILE"
  sed -i "s|^STATE_DB_PATH=.*|STATE_DB_PATH=${STATE_DIR}/state.db|" "$ENV_FILE"
  chmod 600 "$ENV_FILE"
  echo "Created $ENV_FILE — set DISCORD_WEBHOOK_URL before starting the service."
fi

chown -R notifier:notifier "$APP_DIR" "$STATE_DIR"

cp "$SCRIPT_DIR/telescope-notifier.service" /etc/systemd/system/telescope-notifier.service
systemctl daemon-reload
systemctl enable telescope-notifier.service

echo "Installed. Edit $ENV_FILE, then run: systemctl start telescope-notifier"
