# Installs the DocChase on a Windows 10/11 machine with Docker Desktop (WSL 2).
#   powershell -ExecutionPolicy Bypass -File deploy\installer\install.ps1 [-Demo]
param([switch]$Demo)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..\..")

function Fail($message) { Write-Error $message; exit 1 }

Write-Host "==> Checking this machine"
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Fail "Install Docker Desktop first." }
docker compose version | Out-Null
if ($LASTEXITCODE -ne 0) { Fail "Docker Compose v2 is missing." }
docker info | Out-Null
if ($LASTEXITCODE -ne 0) { Fail "Docker Desktop is not running." }

$memGb = [math]::Floor((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
$freeGb = [math]::Floor((Get-PSDrive -Name (Get-Location).Drive.Name).Free / 1GB)
try {
  $bitlocker = (Get-BitLockerVolume -MountPoint $env:SystemDrive).ProtectionStatus
  if ("$bitlocker" -ne "On") { Write-Warning "BitLocker is off. Turn it on: documents are stored on this disk." }
} catch { Write-Warning "Could not read BitLocker status (run as administrator to check)." }

$versions = @{}
Get-Content versions.env | Where-Object { $_ -match '^[A-Z_]+=' } | ForEach-Object {
  $k, $v = $_ -split '=', 2; $versions[$k] = $v }
if ($Demo) { $text = $versions.CI_TEXT_MODEL; $vision = $versions.CI_VISION_MODEL; $needMem = 8; $needDisk = 15 }
else { $text = $versions.OFFICE_TEXT_MODEL; $vision = $versions.OFFICE_VISION_MODEL; $needMem = 16; $needDisk = 40 }
if ($memGb -lt $needMem) { Fail "Needs at least $needMem GB of memory." }
if ($freeGb -lt $needDisk) { Fail "Needs at least $needDisk GB of free disk." }

$profileArgs = @()
if ($Demo) {
  Copy-Item deploy\compose\demo.env .env -Force
  $profileArgs = @("--profile", "demo")
} elseif (-not (Test-Path .env)) {
  Copy-Item .env.example .env
  function Rand($n) { -join ((48..57) + (65..90) + (97..122) | Get-Random -Count $n | ForEach-Object { [char]$_ }) }
  (Get-Content .env) -replace '^POSTGRES_PASSWORD=.*', "POSTGRES_PASSWORD=$(Rand 32)" `
                     -replace '^DOCCHASE_SESSION_SECRET=.*', "DOCCHASE_SESSION_SECRET=$(Rand 48)" `
                     -replace '^DOCCHASE_OWNER_PASSWORD=.*', "DOCCHASE_OWNER_PASSWORD=$(Rand 16)" | Set-Content .env
  Write-Host "Fill in the WhatsApp and Tally settings in .env, then run this script again."
  exit 0
}
(Get-Content .env) | Where-Object { $_ -notmatch '^DOCCHASE_(TEXT|VISION)_MODEL=' } | Set-Content .env
Add-Content .env "DOCCHASE_TEXT_MODEL=$text"
Add-Content .env "DOCCHASE_VISION_MODEL=$vision"

$compose = @("compose", "--env-file", "versions.env", "--env-file", ".env", "-f", "deploy/compose/compose.yaml") + $profileArgs
Write-Host "==> Building and starting"
docker @compose up -d --build postgres ollama
Write-Host "==> Downloading the local models (first time only)"
docker @compose run --rm models
docker @compose up -d --build
if ($Demo) { docker @compose exec -T app python -m app.seed scenario simulator/scenarios/ca-firm.yaml }
Write-Host "==> Ready: open http://localhost:8000"
