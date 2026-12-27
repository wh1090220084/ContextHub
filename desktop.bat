@echo off
cd /d "%~dp0"
set "PY=pythonw.exe"
if exist "C:\ProgramData\miniconda3\pythonw.exe" set "PY=C:\ProgramData\miniconda3\pythonw.exe"
start "" "%PY%" "%~dp0desktop_app.py"
