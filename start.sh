#!/usr/bin/env bash
cd "$(dirname "$0")"
source .venv/bin/activate
PORT=$(grep -E '^PORT=' .env 2>/dev/null | cut -d= -f2); PORT=${PORT:-8765}
( sleep 2
  if [[ "$OSTYPE" == darwin* ]]; then open "http://127.0.0.1:$PORT"; else xdg-open "http://127.0.0.1:$PORT" >/dev/null 2>&1; fi ) &
python server.py
