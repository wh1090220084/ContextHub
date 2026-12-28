@echo off
setlocal
cd /d "%~dp0"
set "PY=%LOCALAPPDATA%\ContextHubBuild\v1\Scripts\python.exe"
if not exist "%PY%" (
  python -m venv "%LOCALAPPDATA%\ContextHubBuild\v1" || exit /b 1
)
"%PY%" -m pip install -i https://pypi.org/simple -r requirements-build.txt || exit /b 1
"%PY%" build_windows.py || exit /b 1
echo Done: %CD%\release
