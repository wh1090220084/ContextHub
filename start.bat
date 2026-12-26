@echo off
cd /d "%~dp0"
"C:\ProgramData\miniconda3\python.exe" app.py
if errorlevel 1 pause
