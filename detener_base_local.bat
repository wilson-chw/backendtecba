@echo off
title Detener PostgreSQL Local SGETECBA
"C:\Program Files\PostgreSQL\18\bin\pg_ctl.exe" -D "%~dp0localdb\pgdata" stop -m fast
pause
