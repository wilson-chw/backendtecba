@echo off
title Backend FastAPI - SGE TECBA
cd /d "%~dp0"
echo Iniciando Backend FastAPI en http://127.0.0.1:8000 ...
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
pause
