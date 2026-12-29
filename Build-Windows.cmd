@echo off
setlocal
cd /d "%~dp0"
call Start-Windows.cmd build || exit /b 1
.venv\Scripts\python.exe -m pip install "pyinstaller>=6.10,<7" || goto end
.venv\Scripts\python.exe -m PyInstaller --noconfirm --windowed --onefile --name LinkDesk --icon assets/linkdesk.ico --add-data "assets:assets" --add-data "viewer.html:." --hidden-import pynput.keyboard._win32 --hidden-import pynput.mouse._win32 linkdesk.py
:end
pause
