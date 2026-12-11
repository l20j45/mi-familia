@echo off
title Mi Familia - Web (5173)
cd /d "%~dp0..\frontend"
echo Web en http://localhost:5173
echo.
call pnpm dev
echo.
echo La web se ha detenido. Pulsa una tecla para cerrar.
pause >nul
