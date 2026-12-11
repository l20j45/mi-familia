@echo off
setlocal EnableExtensions
title Mi Familia - parar
cd /d "%~dp0"

echo Deteniendo API (8000) y web (5173)...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\stop-dev.ps1"

echo.
echo Puedes cerrar tambien las ventanas "API" y "Web" si siguen abiertas.
echo.
ping -n 7 127.0.0.1 >nul
exit /b 0
