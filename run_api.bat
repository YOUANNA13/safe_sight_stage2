@echo off
cd /d "%~dp0"
set "ROOT=%~dp0"
set "PY=%ROOT%.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=%ROOT%..\.venv\Scripts\python.exe"
set "SAFESIGHT_DETECT=0"
set "SAFESIGHT_SERVE_FRONTEND=1"
set "SAFESIGHT_CAMERAS=1"
set "SAFESIGHT_TRANSLATE=0"
"%PY%" -m uvicorn api.main:app --host 127.0.0.1 --port 8000
pause
