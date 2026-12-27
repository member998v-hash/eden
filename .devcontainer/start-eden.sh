#!/usr/bin/env bash
set -euo pipefail

ROOT="/workspaces/eden"
WEB2PY_DIR="/tmp/web2py"
PORT="${PORT:-8080}"
DB_HOST="${DB_HOST:-postgres}"
DB_PORT="${DB_PORT:-5432}"
DB_NAME="${DB_NAME:-eden}"
DB_USERNAME="${DB_USERNAME:-eden}"
: "${DB_PASSWORD:?DB_PASSWORD is required}"
: "${EDEN_HMAC_KEY:?EDEN_HMAC_KEY is required}"
: "${WEB2PY_ADMIN_PASSWORD:?WEB2PY_ADMIN_PASSWORD is required}"

# Use the exact Web2py version pinned by the official Eden setup guide.
if [[ ! -f "$WEB2PY_DIR/web2py.py" ]]; then
  rm -rf "$WEB2PY_DIR"
  git clone https://github.com/web2py/web2py.git "$WEB2PY_DIR"
  git -C "$WEB2PY_DIR" reset --hard 9005306
  git -C "$WEB2PY_DIR" submodule update --init --recursive
fi

mkdir -p "$WEB2PY_DIR/applications"
if [[ -e "$WEB2PY_DIR/applications/eden" && ! -L "$WEB2PY_DIR/applications/eden" ]]; then
  rm -rf "$WEB2PY_DIR/applications/eden"
fi
ln -sfn "$ROOT" "$WEB2PY_DIR/applications/eden"

# Generate the instance-local config from Eden's tracked template.
mkdir -p "$ROOT/models"
if [[ ! -f "$ROOT/models/000_config.py" ]]; then
  cp "$ROOT/modules/templates/000_config.py" "$ROOT/models/000_config.py"
fi

python - <<'PY'
import os
from pathlib import Path

path = Path("/workspaces/eden/models/000_config.py")
text = path.read_text(encoding="utf-8")
text = text.replace("FINISHED_EDITING_CONFIG_FILE = False",
                    "FINISHED_EDITING_CONFIG_FILE = True", 1)
marker = "# --- Codespaces local deployment settings ---"
if marker in text:
    text = text.split(marker, 1)[0].rstrip()
block = f'''
\n\n{marker}
settings.database.db_type = "postgres"
settings.database.host = {os.environ["DB_HOST"]!r}
settings.database.port = {int(os.environ.get("DB_PORT", "5432"))}
settings.database.database = {os.environ["DB_NAME"]!r}
settings.database.username = {os.environ["DB_USERNAME"]!r}
settings.database.password = {os.environ["DB_PASSWORD"]!r}
settings.gis.spatialdb = True
settings.auth.hmac_key = {os.environ["EDEN_HMAC_KEY"]!r}
settings.base.system_name = "Eastern Provinces Emergency and Disaster Management"
settings.base.system_name_short = "Emergency Management"
settings.base.debug = True
settings.base.migrate = True
'''
path.write_text(text.rstrip() + block, encoding="utf-8")
PY

cd "$WEB2PY_DIR"
echo "[Eden] Initializing application models and PostgreSQL schema..."
python web2py.py -S eden -M -R applications/eden/static/scripts/tools/noop.py

if [[ -f /tmp/eden-web2py.pid ]] && kill -0 "$(cat /tmp/eden-web2py.pid)" 2>/dev/null; then
  echo "[Eden] Web2py is already running (PID $(cat /tmp/eden-web2py.pid))."
  exit 0
fi

echo "[Eden] Starting Web2py on 0.0.0.0:$PORT"
nohup python web2py.py --no_gui -a "$WEB2PY_ADMIN_PASSWORD" -i 0.0.0.0 -p "$PORT" >/tmp/eden.log 2>&1 &
echo $! >/tmp/eden-web2py.pid

for attempt in $(seq 1 60); do
  if ! kill -0 "$(cat /tmp/eden-web2py.pid)" 2>/dev/null; then
    echo "[Eden] Web2py exited during startup:"
    tail -n 100 /tmp/eden.log || true
    exit 1
  fi
  if curl -fsS "http://127.0.0.1:$PORT/eden/" >/dev/null 2>&1; then
    echo "[Eden] Application responded at http://127.0.0.1:$PORT/eden/"
    exit 0
  fi
  sleep 2
done

echo "[Eden] Startup did not become healthy within 120 seconds:"
tail -n 100 /tmp/eden.log || true
exit 1
