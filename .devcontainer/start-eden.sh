#!/usr/bin/env bash
set -euo pipefail

mkdir -p /tmp/web2py
cd /tmp/web2py

if [[ -f /tmp/eden-main.pid ]] && kill -0 "$(cat /tmp/eden-main.pid)" 2>/dev/null; then
  echo "Sahana Eden launcher is already running."
  exit 0
fi

echo "Starting Sahana Eden. First startup downloads Web2py and initializes PostgreSQL; this can take several minutes."
nohup python /workspaces/eden/main.py >/tmp/eden.log 2>&1 &
echo $! >/tmp/eden-main.pid

for attempt in $(seq 1 360); do
  if curl -fsS http://127.0.0.1:8080/eden/ >/dev/null 2>&1; then
    echo "Sahana Eden is responding at the forwarded port 8080."
    exit 0
  fi
  if ! kill -0 "$(cat /tmp/eden-main.pid)" 2>/dev/null; then
    echo "Sahana Eden exited during startup. Recent log:"
    tail -n 100 /tmp/eden.log || true
    exit 1
  fi
  sleep 5
done

echo "Sahana Eden did not become ready within 30 minutes. Recent log:"
tail -n 150 /tmp/eden.log || true
exit 1
