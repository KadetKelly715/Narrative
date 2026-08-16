#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

HOST="127.0.0.1"
PORT="8080"

free_port() {
  local pids
  pids="$(lsof -tiTCP:"$PORT" -sTCP:LISTEN 2>/dev/null || true)"

  if [ -z "$pids" ]; then
    return
  fi

  echo "Port $PORT is already in use; stopping existing listener(s): $pids"
  kill $pids 2>/dev/null || true

  for _ in {1..20}; do
    if ! lsof -tiTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
      echo "Port $PORT is available."
      return
    fi
    sleep 0.25
  done

  echo "Existing listener did not stop gracefully; forcing it to quit."
  kill -9 $pids 2>/dev/null || true
}

if [ -d ".venv" ]; then
  source ".venv/bin/activate"
fi

free_port
echo "Starting app at http://$HOST:$PORT"
python3 app.py
