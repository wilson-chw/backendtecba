@echo off
title PostgreSQL Local SGETECBA (5433)
cd /d "%~dp0"
call "%~dp0start_local_db.bat"
echo.
"C:\Program Files\PostgreSQL\18\bin\pg_isready.exe" -h localhost -p 5433
echo Base local: localhost:5433 / DB: sgetecba / usuario: postgres
echo Contrasena: SgeTecbaLocal2026
pause
