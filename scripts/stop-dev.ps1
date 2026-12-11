# Detiene los procesos de desarrollo de este proyecto (API 8000 y web 5173).
# Uvicorn --reload y vite dejan procesos hijos: se matan por linea de comandos
# y ademas por puerto, en dos pasadas.
$ErrorActionPreference = 'SilentlyContinue'
$root = Split-Path -Parent $PSScriptRoot

for ($pass = 1; $pass -le 2; $pass++) {
  Get-CimInstance Win32_Process |
    Where-Object {
      $_.CommandLine -and (
        $_.CommandLine -match 'uvicorn\s+app\.main:app' -or
        ($_.CommandLine -match 'vite' -and $_.CommandLine -match 'copia')
      )
    } |
    ForEach-Object { taskkill /PID $_.ProcessId /T /F 2>$null | Out-Null }

  Get-NetTCPConnection -LocalPort 8000, 5173 -State Listen -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty OwningProcess -Unique |
    ForEach-Object {
      $p = Get-CimInstance Win32_Process -Filter "ProcessId=$_" -ErrorAction SilentlyContinue
      if ($p -and $p.CommandLine -and $p.CommandLine -match 'python|node|vite|uvicorn') {
        taskkill /PID $p.ProcessId /T /F 2>$null | Out-Null
      }
    }

  Start-Sleep -Milliseconds 600
}

# Un socket en Listen cuyo proceso ya no existe es residual: Windows lo lista
# unos segundos pero no impide volver a escuchar en ese puerto.
$busy = Get-NetTCPConnection -LocalPort 8000, 5173 -State Listen -ErrorAction SilentlyContinue |
  Where-Object { Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue }
if ($busy) {
  Write-Output 'Aun hay algo escuchando en 8000/5173 (propiedad de otro proceso).'
} else {
  Write-Output 'Puertos 8000 y 5173 libres.'
}
