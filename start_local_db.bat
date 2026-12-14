@echo off
rem Inicia la instancia PostgreSQL local restaurada desde Railway (puerto 5433).
rem Si ya esta corriendo, no hace nada.
"C:\Program Files\PostgreSQL\18\bin\pg_isready.exe" -q -h localhost -p 5433
if %ERRORLEVEL% EQU 0 exit /b 0

rem Inicia el cluster en segundo plano para no bloquear la consola.
powershell -NoProfile -Command "Start-Process -FilePath 'C:\Program Files\PostgreSQL\18\bin\pg_ctl.exe' -ArgumentList '-D','%~dp0localdb\pgdata','-l','%~dp0localdb\postgres.log','start' -WindowStyle Hidden"

rem Espera hasta 15 segundos a que acepte conexiones.
for /l %%i in (1,1,15) do (
  "C:\Program Files\PostgreSQL\18\bin\pg_isready.exe" -q -h localhost -p 5433
  if not errorlevel 1 goto listo
  ping -n 2 127.0.0.1 >nul
)
:listo
exit /b 0
