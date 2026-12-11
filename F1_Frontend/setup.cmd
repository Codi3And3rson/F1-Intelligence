@echo off
setlocal
cd /d "%~dp0"
py -3 -c "import sys; assert sys.version_info >= (3,11), 'Python 3.11+ required'" || exit /b 1
if not exist ".venv\Scripts\python.exe" py -3 -m venv .venv || exit /b 1
.venv\Scripts\python.exe -m pip install -r requirements.txt || exit /b 1
.venv\Scripts\python.exe -m pytest -q || exit /b 1
echo Frontend setup complete. Run launch.cmd. Configure the engine separately.
