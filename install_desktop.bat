@echo off
cd /d "%~dp0"
set "PY=python.exe"
if exist "C:\ProgramData\miniconda3\python.exe" set "PY=C:\ProgramData\miniconda3\python.exe"
"%PY%" -c "from PyQt5 import QtWidgets; import win32cred,win32crypt,win32com.client,PIL" || "%PY%" -m pip install PyQt5 pywin32 Pillow
if errorlevel 1 goto fail
"%PY%" desktop_app.py --install
if errorlevel 1 goto fail
call desktop.bat
exit /b
:fail
pause
exit /b 1
