@echo off
setlocal EnableExtensions
title Mi Familia - desarrollo
cd /d "%~dp0"

echo ============================================
echo   Mi Familia - entorno de desarrollo
echo ============================================
echo.

where pnpm >nul 2>&1
if errorlevel 1 (
  echo [ERROR] No encuentro pnpm.
  echo         Instala Node 20+ y luego:  npm install -g pnpm
  echo.
  pause
  exit /b 1
)

REM ---------- 1. Backend: entorno virtual ----------
if not exist "backend\.venv\Scripts\python.exe" (
  echo [1/3] Creando entorno virtual del backend...
  where uv >nul 2>&1
  if errorlevel 1 (
    python -m venv backend\.venv
    if errorlevel 1 (
      echo [ERROR] No se pudo crear el entorno virtual ^(falta Python^).
      pause
      exit /b 1
    )
    backend\.venv\Scripts\python -m pip install -q -r backend\requirements.txt
    if errorlevel 1 (
      echo [ERROR] Fallo instalando dependencias del backend.
      pause
      exit /b 1
    )
  ) else (
    uv venv backend\.venv
    uv pip install --python backend\.venv -q -r backend\requirements.txt
    if errorlevel 1 (
      echo [ERROR] Fallo instalando dependencias del backend con uv.
      pause
      exit /b 1
    )
  )
) else (
  echo [1/3] Entorno del backend listo.
)

REM ---------- 2. Frontend: dependencias ----------
if not exist "frontend\node_modules" (
  echo [2/3] Instalando dependencias del frontend...
  pushd frontend
  call pnpm install
  if errorlevel 1 (
    popd
    echo [ERROR] Fallo pnpm install.
    pause
    exit /b 1
  )
  popd
) else (
  echo [2/3] Dependencias del frontend listas.
)

if not exist "backend\.env" (
  echo.
  echo [AVISO] No existe backend\.env: Papra y SECRET_KEY quedan sin configurar.
  echo         Crea el archivo con PAPRA_URL, PAPRA_API_KEY y SECRET_KEY.
  echo.
)

REM ---------- 3. Liberar puertos ----------
echo [3/3] Liberando puertos 8000 y 5173...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\stop-dev.ps1" >nul 2>&1

REM ---------- Arrancar ----------
start "Mi Familia - API (8000)" /D "%~dp0backend" cmd /k ".venv\Scripts\python -m uvicorn app.main:app --reload --port 8000 --env-file .env"
start "Mi Familia - Web (5173)" /D "%~dp0frontend" cmd /k "pnpm dev"

ping -n 7 127.0.0.1 >nul
start "" http://localhost:5173

echo.
echo Listo:
echo   API  ->  http://localhost:8000/api/health
echo   Web  ->  http://localhost:5173
echo.
echo Se han abierto dos ventanas. Para parar todo: stop.bat
echo.
echo Esta ventana se cierra sola en 10 segundos...
ping -n 11 127.0.0.1 >nul
exit /b 0
