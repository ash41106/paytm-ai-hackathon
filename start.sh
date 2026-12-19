#!/usr/bin/env bash
# Paytm PulseCredit: launches the backend (8000) and frontend (5173). Ctrl+C stops both.
set -e
cd "$(dirname "$0")"
export PULSE_DEMO_DATE="${PULSE_DEMO_DATE:-2026-12-19}"
PY=python3; command -v $PY >/dev/null || PY=python
if [ -d backend/.venv/Scripts ]; then VPY=backend/.venv/Scripts/python; else VPY=backend/.venv/bin/python; fi
if [ ! -x "$VPY" ] && [ ! -f "$VPY.exe" ]; then
  echo "[setup] creating venv"; $PY -m venv backend/.venv
  if [ -d backend/.venv/Scripts ]; then VPY=backend/.venv/Scripts/python; else VPY=backend/.venv/bin/python; fi
  $VPY -m pip install -q -r backend/requirements.txt
fi
[ -d frontend/node_modules ] || (cd frontend && npm install)

(cd backend && "../$VPY" -m uvicorn main:app --host 127.0.0.1 --port 8000) &
API=$!
(cd frontend && npm run dev) &
UI=$!
trap 'kill $API $UI 2>/dev/null' EXIT INT TERM
echo "Backend: http://localhost:8000/docs   Frontend: http://localhost:5173"
wait
