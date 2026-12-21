# Despliega este proyecto en la Raspberry Pi.
#   .\scripts\deploy-pi.ps1
# Empaqueta el codigo (sin node_modules, venv, dist ni datos), lo copia por scp,
# reconstruye las imagenes y muestra el estado.
param(
  [string]$Host_ = "l20j45@192.168.50.149",
  [string]$Dest = "/home/l20j45/mi-familia"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
  $tgz = Join-Path $env:TEMP "opencode\mi-familia.tgz"
  New-Item -ItemType Directory -Force (Split-Path $tgz) | Out-Null
  Remove-Item $tgz -ErrorAction SilentlyContinue

  Write-Host "Empaquetando..." -ForegroundColor Cyan
  tar -czf $tgz --exclude=./.git --exclude=./frontend/node_modules --exclude=./frontend/dist `
      --exclude=./frontend/android --exclude=./frontend/src-tauri/target --exclude=./backend/.venv --exclude=./backend/data `
      --exclude=./.unslop-anything --exclude=./dev-log.txt --exclude=./.env `
      --exclude=./backend/.env --exclude=./.mcp.json .
  $mb = [math]::Round((Get-Item $tgz).Length / 1MB, 2)
  Write-Host "  $mb MB" -ForegroundColor DarkGray

  Write-Host "Copiando a $Host_..." -ForegroundColor Cyan
  scp $tgz "${Host_}:/tmp/mi-familia.tgz"

  Write-Host "Reconstruyendo en la Pi (puede tardar)..." -ForegroundColor Cyan
  ssh $Host_ "mkdir -p $Dest && tar -xzf /tmp/mi-familia.tgz -C $Dest && rm /tmp/mi-familia.tgz && chmod +x $Dest/scripts/*.sh && cd $Dest && docker compose up -d --build 2>&1 | tail -20"

  Write-Host "Comprobando..." -ForegroundColor Cyan
  $check = 'cd ' + $Dest + ' && if [ ! -f .env ]; then echo "FALTA .env en la Pi"; elif [ $(awk -F= ''/^SECRET_KEY=/{print length($2)}'' .env) -lt 32 ]; then echo "AVISO: SECRET_KEY corta o placeholder"; fi'
  ssh $Host_ $check
  ssh $Host_ "curl -s -o /dev/null -w 'API  %{http_code}\n' http://localhost:9040/api/health; curl -s -o /dev/null -w 'Web  %{http_code}\n' http://localhost:9040/; docker ps --filter name=mi-familia --format '{{.Names}}: {{.Status}}'"
} finally {
  Pop-Location
}
