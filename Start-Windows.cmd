@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv || python -m venv .venv || goto fail
)
set "PY=.venv\Scripts\python.exe"
if not exist ".venv\ready" (
  "%PY%" -m pip install -r requirements.txt || goto fail
  echo OK > ".venv\ready"
)
if /i "%~1"=="build" exit /b 0
"%PY%" linkdesk.py || goto fail
exit /b 0
:fail
echo Install Python 3.12 from python.org with Tcl/Tk and pip, then try again.
pause
exit /b 1
