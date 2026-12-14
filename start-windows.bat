@echo off
cd /d "%~dp0"
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
if not exist .venv\Scripts\python.exe %PY% -m venv .venv
if not exist .venv\Scripts\python.exe (echo Install Python 3 from python.org first. & pause & exit /b 1)
.venv\Scripts\python.exe -c "import cryptography" 2>nul || .venv\Scripts\python.exe -m pip install -r requirements.txt
start "" .venv\Scripts\pythonw.exe edgehop.py %*
