@echo off
rem AI SafeSight with the demo companies. Dashboard: http://127.0.0.1:8000   App preview: http://127.0.0.1:8000/app/
rem Sign-ins are written to demo_data\demo_accounts.local.json. Delete the demo_data folder to start over.
cd /d "%~dp0"
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=%~dp0..\.venv\Scripts\python.exe"
if not exist "%PY%" (
  python -m venv "%~dp0.venv"
  "%~dp0.venv\Scripts\python.exe" -m pip install -r api\requirements-online.txt
  set "PY=%~dp0.venv\Scripts\python.exe"
)
set "SAFESIGHT_DEMO=1"
set "SAFESIGHT_DB=%~dp0demo_data\safesight.db"
set "SAFESIGHT_SNAPSHOTS=%~dp0demo_data\snapshots"
set "SAFESIGHT_DETECT=0"
set "SAFESIGHT_TRANSLATE=0"
set "SAFESIGHT_SERVE_FRONTEND=1"
"%PY%" -m uvicorn api.main:app --host 127.0.0.1 --port 8000
pause
