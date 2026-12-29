#!/usr/bin/env bash
# Sets up the NIVAS hub on a Raspberry Pi 5 (64-bit Raspberry Pi OS). Safe to run again.
#   sudo bash deploy/setup.sh            demo mode: real nodes plus the simulated building and the Lab
#   sudo bash deploy/setup.sh pilot      real building: no simulator, sign-in codes, HTTPS through Caddy
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run with sudo"; exit 1; }
MODE="${1:-demo}" UNIT="${UNIT:-101}" SRC="$(cd "$(dirname "$0")/.." && pwd)" APP=/opt/nivas
say() { printf '\n== %s\n' "$*"; }
code() { local c; c="$(od -An -N8 -tx1 /dev/urandom)"; echo "${c//[[:space:]]/}"; }

say "Packages"
apt-get update -qq
apt-get install -y -qq mosquitto mosquitto-clients avahi-daemon curl rsync nodejs npm
node -e 'const [a, b] = process.versions.node.split(".").map(Number); process.exit((a === 20 && b >= 19) || (a === 22 && b >= 12) || a > 22 ? 0 : 1)' && BUILD=1 || BUILD=0
[ "$BUILD" = 1 ] || [ -f "$SRC/web/dist/index.html" ] || { echo "Node.js is too old to build the web app. Run 'npm --prefix web run build' on your computer and copy the project again."; exit 1; }
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin sh
command -v ollama >/dev/null || curl -fsSL https://ollama.com/install.sh | sh

say "Project in $APP"
id nivas >/dev/null 2>&1 || useradd --system --create-home --home-dir /var/lib/nivas nivas
mkdir -p "$APP/data"
rsync -a --delete --exclude .venv --exclude node_modules --exclude data --exclude .env --exclude secrets.h "$SRC"/ "$APP"/
chown -R nivas:nivas "$APP"
cd "$APP"
sudo -u nivas env HOME=/var/lib/nivas uv sync --no-dev --quiet
if [ "$BUILD" = 1 ]; then
  sudo -u nivas env HOME=/var/lib/nivas npm --prefix web ci --silent
  sudo -u nivas env HOME=/var/lib/nivas npm --prefix web run build --silent
fi

say "Message broker"
PASS=/etc/mosquitto/nivas.passwd FIRST=0
hostnamectl set-hostname nivas
grep -q '\snivas$' /etc/hosts || echo "127.0.1.1 nivas" >> /etc/hosts
if [ ! -f "$PASS" ]; then
  FIRST=1; touch "$PASS"
  HUB="$(code)" LIVING="$(code)" KITCHEN="$(code)" BATHROOM="$(code)"
  mosquitto_passwd -b "$PASS" hub "$HUB"
  mosquitto_passwd -b "$PASS" "node-$UNIT-living" "$LIVING"
  mosquitto_passwd -b "$PASS" "node-$UNIT-kitchen" "$KITCHEN"
  mosquitto_passwd -b "$PASS" "node-$UNIT-bathroom" "$BATHROOM"
fi
sed "s/101/$UNIT/g" deploy/nivas.acl > /etc/mosquitto/nivas.acl
cp deploy/mosquitto.conf /etc/mosquitto/conf.d/nivas.conf
chown mosquitto: "$PASS" /etc/mosquitto/nivas.acl
chmod 600 "$PASS" /etc/mosquitto/nivas.acl
systemctl enable -q mosquitto
systemctl restart mosquitto

say "Settings"
if [ ! -f .env ]; then
  [ "$FIRST" = 1 ] || { echo "The broker has passwords but .env is missing. Delete $PASS and run this again."; exit 1; }
  cp .env.example .env
  put() { sed -i "s|^$1=[^ ]*|$1=$2|" .env; }
  put MQTT_HOST 127.0.0.1; put MQTT_USER hub; put MQTT_PASSWORD "$HUB"
  if [ "$MODE" = pilot ]; then
    put NIVAS_DEMO 0; put NIVAS_ACCESS_CODES "$UNIT:$(code),family-$UNIT:$(code),manager:$(code)"
  else
    put NIVAS_HOST 0.0.0.0
  fi
fi
chown nivas:nivas .env
chmod 600 .env

say "Local AI model"
systemctl enable -q --now ollama
ollama pull "$(sed -n 's/^LOCAL_MODEL=\([^ ]*\).*/\1/p' .env)"

say "Service"
cp deploy/nivas.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable -q nivas
systemctl restart nivas
for _ in $(seq 30); do curl -fs http://127.0.0.1:8000/api/health && break; sleep 1; done; echo

if [ "$FIRST" = 1 ]; then
  say "Copy these into firmware/nivas_node/secrets.h. They are shown once"
  printf '#define HUB_HOST "nivas.local"\n#define UNIT "%s"\n#define MQTT_PASSWORD_LIVING "%s"\n#define MQTT_PASSWORD_KITCHEN "%s"\n#define MQTT_PASSWORD_BATHROOM "%s"\n' "$UNIT" "$LIVING" "$KITCHEN" "$BATHROOM"
fi
[ "$MODE" = pilot ] && echo "Sign-in codes are in $APP/.env. Now set your domain in deploy/Caddyfile and start Caddy." || echo "Open http://nivas.local:8000 on any device on this Wi-Fi."
