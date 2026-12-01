# Shared helpers for the Windows scripts (Windows PowerShell 5.1 or later).
$ErrorActionPreference = 'Stop'
$Root      = Split-Path -Parent $PSScriptRoot
$Backend   = Join-Path $Root 'backend'
$Frontend  = Join-Path $Root 'frontend'
$Venv      = Join-Path $Backend '.venv'
$VenvPy    = Join-Path $Venv 'Scripts\python.exe'
$Logs      = Join-Path $Root 'logs'
$OllamaUrl = if ($env:OLLAMA_BASE_URL) { $env:OLLAMA_BASE_URL } else { 'http://localhost:11434' }
$Model     = if ($env:OLLAMA_MODEL) { $env:OLLAMA_MODEL } else { 'llama3' }
$BackendPort  = 8000
$FrontendPort = 5173

function Step($m) { Write-Host ''; Write-Host $m -ForegroundColor Cyan }
function Ok($m)   { Write-Host "  OK  $m" -ForegroundColor Green }
function Warn($m) { Write-Host "  !   $m" -ForegroundColor Yellow }
function Fail($m) { Write-Host ''; Write-Host "ERRO: $m" -ForegroundColor Red; Write-Host ''; exit 1 }

function Test-OllamaUp {
  try { Invoke-RestMethod -Uri "$OllamaUrl/api/tags" -TimeoutSec 3 | Out-Null; return $true } catch { return $false }
}

function Test-ModelPresent {
  $names = (& ollama list 2>$null) | Select-Object -Skip 1 | ForEach-Object { ($_ -split '\s+')[0] }
  return [bool]($names | Where-Object { $_ -eq $Model -or $_ -eq "${Model}:latest" })
}

# Starts Ollama. Default: CPU only, the configuration used in the TCC
# (small NVIDIA GPUs fail silently with llama3). Pass $UseGpu to keep the GPU.
function Start-Ollama([bool]$UseGpu) {
  if ($UseGpu -and (Test-OllamaUp)) { Ok "Ollama respondendo em $OllamaUrl"; return }
  Get-Process -Name 'ollama', 'ollama app' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
  Start-Sleep -Seconds 1
  if (-not $UseGpu) { $env:CUDA_VISIBLE_DEVICES = '-1'; $env:HIP_VISIBLE_DEVICES = '-1' }
  # Started from the user's folder: Ollama keeps running after the HAPM closes, and with the
  # project as working directory it would lock the folder (no deleting or moving C:\HAPM).
  Start-Process -FilePath 'ollama' -ArgumentList 'serve' -WorkingDirectory $env:USERPROFILE -WindowStyle Hidden | Out-Null
  for ($i = 0; $i -lt 30; $i++) { if (Test-OllamaUp) { if ($UseGpu) { Ok 'Ollama iniciado' } else { Ok 'Ollama iniciado em modo CPU' }; return }; Start-Sleep -Seconds 1 }
  Fail 'O Ollama nao respondeu em 30 s. Reinicie o computador e tente de novo.'
}

function Get-PortOwner([int]$Port) {
  $c = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
  if (-not $c) { return $null }
  return Get-CimInstance Win32_Process -Filter "ProcessId = $($c.OwningProcess)" -ErrorAction SilentlyContinue
}

# Frees a port only if it is held by an HAPM process (uvicorn or vite).
# -Shutdown: normal exit of this session; otherwise it is a leftover from a closed window.
function Clear-HapmPort([int]$Port, [switch]$Shutdown) {
  $p = Get-PortOwner $Port
  if (-not $p) { return }
  if ($p.CommandLine -match 'uvicorn|vite') {
    Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 1
    if ($Shutdown) { Ok "Porta $Port liberada" }
    else { Warn "Encerrado um HAPM que tinha ficado aberto na porta $Port" }
  } else {
    Fail "A porta $Port esta em uso por outro programa ($($p.Name)). Feche esse programa e tente de novo."
  }
}
