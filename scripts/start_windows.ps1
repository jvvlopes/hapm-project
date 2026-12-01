# Starts Ollama (CPU mode by default), the backend and the frontend, then opens the browser.
param([switch]$UseGpu)
. (Join-Path $PSScriptRoot '_common_windows.ps1')
Set-Location $Root

if (-not (Test-Path $VenvPy)) { Fail 'Backend nao instalado. Rode antes 1_INSTALAR.bat' }
if (-not (Test-Path (Join-Path $Frontend 'node_modules'))) { Fail 'Frontend nao instalado. Rode antes 1_INSTALAR.bat' }

Step 'Verificando portas e Ollama'
Clear-HapmPort $BackendPort
Clear-HapmPort $FrontendPort
Start-Ollama ([bool]$UseGpu)
if (-not (Test-ModelPresent)) { Fail "Modelo $Model nao encontrado. Rode 1_INSTALAR.bat de novo." }

# Load the model into memory now and keep it there, so the first request is fast.
$warm = @{ model = $Model; prompt = 'ok'; stream = $false; keep_alive = '3h'; options = @{ num_predict = 1 } } | ConvertTo-Json -Compress
Start-Job -ScriptBlock { param($u, $b) try { Invoke-RestMethod -Uri "$u/api/generate" -Method Post -Body $b -ContentType 'application/json' -TimeoutSec 300 | Out-Null } catch { } } -ArgumentList $OllamaUrl, $warm | Out-Null
Ok "Carregando $Model na memoria em segundo plano"

New-Item -ItemType Directory -Force -Path $Logs | Out-Null

Step "Iniciando backend (porta $BackendPort)"
# The SQLite file is created relative to the working directory, so it must be backend\.
Start-Process -FilePath $VenvPy -ArgumentList '-m', 'uvicorn', 'main:app', '--host', '127.0.0.1', '--port', "$BackendPort" `
  -WorkingDirectory $Backend -WindowStyle Hidden `
  -RedirectStandardOutput (Join-Path $Logs 'backend.log') -RedirectStandardError (Join-Path $Logs 'backend.err.log') | Out-Null
$up = $false
for ($i = 0; $i -lt 40; $i++) { try { Invoke-WebRequest -Uri "http://127.0.0.1:$BackendPort/docs" -UseBasicParsing -TimeoutSec 2 | Out-Null; $up = $true; break } catch { Start-Sleep -Milliseconds 500 } }
if (-not $up) { Get-Content (Join-Path $Logs 'backend.err.log') -Tail 30 -ErrorAction SilentlyContinue; Fail 'O backend nao subiu. Veja logs\backend.err.log' }
Ok 'Backend no ar'

Step "Iniciando frontend (porta $FrontendPort)"
$frontLog = Join-Path $Logs 'frontend.log'
Start-Process -FilePath 'cmd.exe' -ArgumentList '/c', "npm run dev -- --port $FrontendPort --strictPort > `"$frontLog`" 2>&1" `
  -WorkingDirectory $Frontend -WindowStyle Hidden | Out-Null
$up = $false
for ($i = 0; $i -lt 60; $i++) { try { Invoke-WebRequest -Uri "http://localhost:$FrontendPort" -UseBasicParsing -TimeoutSec 2 | Out-Null; $up = $true; break } catch { Start-Sleep -Milliseconds 500 } }
if (-not $up) { Get-Content $frontLog -Tail 30 -ErrorAction SilentlyContinue; Fail 'O frontend nao subiu. Veja logs\frontend.log' }
Ok 'Frontend no ar'

Start-Process "http://localhost:$FrontendPort"
Step "HAPM rodando em http://localhost:$FrontendPort"
Write-Host '  Deixe esta janela aberta durante a apresentacao.'
Write-Host ''
Read-Host '  Para encerrar o HAPM, pressione Enter nesta janela' | Out-Null
Clear-HapmPort $FrontendPort -Shutdown
Clear-HapmPort $BackendPort -Shutdown
Get-Job | Remove-Job -Force -ErrorAction SilentlyContinue
Write-Host 'HAPM encerrado.'
