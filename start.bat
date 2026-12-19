@echo off
setlocal
cd /d "%~dp0"
if not defined PULSE_DEMO_DATE set PULSE_DEMO_DATE=2026-12-19
echo === Paytm PulseCredit: starting backend (8000) and frontend (5173) ===

if not exist backend\.venv\Scripts\python.exe (
  echo [setup] Creating Python venv...
  python -m venv backend\.venv || goto :err
  backend\.venv\Scripts\python -m pip install -q -r backend\requirements.txt || goto :err
)
if not exist frontend\node_modules (
  echo [setup] Installing frontend packages...
  pushd frontend && call npm install && popd
)

start "PulseCredit API" cmd /k "cd /d %~dp0backend && .venv\Scripts\python -m uvicorn main:app --host 127.0.0.1 --port 8000"
start "PulseCredit UI" cmd /k "cd /d %~dp0frontend && npm run dev"
timeout /t 6 >nul
start http://localhost:5173
echo Backend: http://localhost:8000/docs    Frontend: http://localhost:5173
exit /b 0

:err
echo Setup failed. Check that Python 3.10+ and Node 18+ are installed.
exit /b 1
