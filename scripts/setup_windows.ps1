# One-time setup on Windows: backend venv, frontend packages and the llama3 model.
. (Join-Path $PSScriptRoot '_common_windows.ps1')
Set-Location $Root

Step '1/5 Verificando o computador'
$ramGb  = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
$drive  = (Get-Item $Root).PSDrive.Name
$freeGb = [math]::Round((Get-PSDrive $drive).Free / 1GB)
if ($ramGb -ge 16) { Ok "Memoria: $ramGb GB" } else { Warn "Memoria: $ramGb GB. Feche outros programas antes de usar o HAPM" }
if ($freeGb -ge 8) { Ok "Espaco livre em ${drive}: $freeGb GB" } else { Fail "Espaco livre insuficiente em ${drive}: ($freeGb GB). Sao necessarios cerca de 8 GB." }
if ($Root -match 'OneDrive') { Warn 'A pasta esta dentro do OneDrive. Se a instalacao falhar, mova o projeto para C:\HAPM' }

Step '2/5 Verificando pre-requisitos'
$py = $null
foreach ($cand in @(@{exe='py';pre=@('-3.12')}, @{exe='py';pre=@('-3.11')}, @{exe='py';pre=@('-3')}, @{exe='python';pre=@()})) {
  try {
    $pre = $cand.pre
    $v = & $cand.exe @pre -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
    if ($LASTEXITCODE -eq 0 -and $v -and ([version]$v -ge [version]'3.11')) { $py = $cand; Ok "Python $v"; break }
  } catch { }
}
if (-not $py) { Fail 'Python 3.11 ou superior nao encontrado. Instale o Python 3.12 em https://www.python.org/downloads/windows/ marcando "Add python.exe to PATH", e abra este instalador de novo.' }
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { Fail 'Node.js nao encontrado. Instale a versao LTS em https://nodejs.org e abra este instalador de novo.' }
$nv = [version](& node -v).TrimStart('v')
# Vite 7 requires Node ^20.19 or >=22.12 (Node 21 and 22.0-22.11 are not supported).
$nodeOk = ($nv.Major -eq 20 -and $nv -ge [version]'20.19') -or ($nv.Major -eq 22 -and $nv -ge [version]'22.12') -or ($nv.Major -ge 23)
if (-not $nodeOk) { Fail "Node $nv nao e compativel (minimo 20.19 ou 22.12). Instale a versao LTS em https://nodejs.org" }
Ok "Node $nv"
if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) { Fail 'Ollama nao encontrado. Instale em https://ollama.com/download/windows e abra este instalador de novo.' }
Ok 'Ollama instalado'

Step '3/5 Backend (Python)'
if (-not (Test-Path $VenvPy)) { $pre = $py.pre; & $py.exe @pre -m venv $Venv; if ($LASTEXITCODE -ne 0) { Fail 'Nao foi possivel criar o ambiente virtual do Python.' } }
& $VenvPy -m pip install --upgrade pip --quiet --disable-pip-version-check
& $VenvPy -m pip install -r (Join-Path $Backend 'requirements.txt') --quiet --disable-pip-version-check
if ($LASTEXITCODE -ne 0) { Fail 'Falha ao instalar as dependencias do backend. Confira a conexao com a internet e rode de novo.' }
Ok 'Dependencias do backend instaladas'

Step '4/5 Frontend (Node)'
Push-Location $Frontend
if (Test-Path 'package-lock.json') { & npm ci --no-audit --no-fund --loglevel=error } else { & npm install --no-audit --no-fund --loglevel=error }
$npmExit = $LASTEXITCODE
Pop-Location
if ($npmExit -ne 0) { Fail 'Falha ao instalar as dependencias do frontend. Confira a conexao com a internet e rode de novo.' }
Ok 'Dependencias do frontend instaladas'

Step "5/5 Modelo de linguagem ($Model)"
if (-not (Test-OllamaUp)) { Start-Ollama $true }
if (Test-ModelPresent) { Ok "$Model ja esta baixado" }
else {
  Warn "Baixando $Model (cerca de 4,7 GB). Use uma conexao estavel."
  & ollama pull $Model
  if ($LASTEXITCODE -ne 0) { Fail "Falha ao baixar $Model. Rode de novo este instalador." }
  Ok "$Model baixado"
}

Step 'Pronto. Agora rode 2_CARREGAR_DEMO.bat e depois 3_INICIAR_HAPM.bat'
