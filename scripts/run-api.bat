@echo off
title Mi Familia - API (8000)
cd /d "%~dp0..\backend"
echo API en http://localhost:8000
echo.
.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000 --env-file .env
echo.
echo La API se ha detenido. Pulsa una tecla para cerrar.
pause >nul
