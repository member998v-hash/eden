#!/usr/bin/env bash
set -euo pipefail

mkdir -p /tmp/web2py
cd /tmp/web2py

if [[ -f /tmp/eden-main.pid ]] && kill -0 "$(cat /tmp/eden-main.pid)" 2>/dev/null; then
  echo "Sahana Eden launcher is already running."
  exit 0
fi

echo "Starting Sahana Eden in the background. First startup downloads Web2py and initializes PostgreSQL."
nohup python /workspaces/eden/main.py >/tmp/eden.log 2>&1 &
echo $! >/tmp/eden-main.pid
echo "Startup PID: $(cat /tmp/eden-main.pid)"
echo "The browser preview will open when port 8080 becomes available."
echo "If startup fails, inspect the log with: tail -n 150 /tmp/eden.log"
