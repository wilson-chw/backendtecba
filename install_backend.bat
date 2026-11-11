@echo off
cd /d %~dp0
py -3.14 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
echo Backend instalado correctamente.
pause
