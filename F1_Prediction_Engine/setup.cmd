@echo off
setlocal
cd /d "%~dp0"
py -3 -c "import sys; assert sys.version_info >= (3,11), 'Python 3.11+ required'" || exit /b 1
if not exist ".venv\Scripts\python.exe" py -3 -m venv .venv || exit /b 1
.venv\Scripts\python.exe -m pip install -r requirements.txt || exit /b 1
.venv\Scripts\python.exe -m pytest -q || exit /b 1
if defined F1_TEST_DATA (
  .venv\Scripts\python.exe -m f1engine --data-root "%F1_TEST_DATA%" inspect || exit /b 1
  echo Setup and inspection completed.
  exit /b 0
)
if exist "..\MANIFESTS\F1-SRC-008.json" (
  .venv\Scripts\python.exe -m f1engine inspect || exit /b 1
  echo Setup and inspection completed.
  exit /b 0
)
echo Setup complete. Archive checks skipped: set F1_TEST_DATA to your verified local data root to enable them.
