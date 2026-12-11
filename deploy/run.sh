#!/bin/sh
umask 077  # DBs, renders and logs readable by the app user only
# Container launcher: keeps the StickFrame server up and runs one agency tick at the start of every hour.
# Ticks never overlap (agency.lock) and a failed tick never stops the loop.
cd /app
python -m backend &
sleep 20
while true; do
  if ! python -c "import httpx,sys; sys.exit(0 if httpx.get('http://127.0.0.1:8765/api/health',timeout=5).status_code==200 else 1)" 2>/dev/null; then
    echo "$(date -u) server down, restarting"; python -m backend & sleep 20
  fi
  python -m agency tick || echo "$(date -u) tick failed"
  now=$(date -u +%s); sleep $(( 3600 - now % 3600 + 120 ))
done
