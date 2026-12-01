# Replaces the local database with the demo database (keeps a backup of the current one).
. (Join-Path $PSScriptRoot '_common_windows.ps1')
Set-Location $Root
$demoDb   = Join-Path $Root 'demo\hapm_demo.db'
$targetDb = Join-Path $Backend 'hapm_agile.db'
if (-not (Test-Path $demoDb)) { Fail 'Base de demonstracao nao encontrada em demo\hapm_demo.db' }
Clear-HapmPort $BackendPort
if (Test-Path $targetDb) {
  $backup = Join-Path $Backend ("hapm_agile.backup-{0}.db" -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
  Copy-Item $targetDb $backup
  Ok "Base atual salva em $(Split-Path -Leaf $backup)"
}
Copy-Item $demoDb $targetDb -Force
Ok 'Base de demonstracao carregada'
$demoData = Join-Path $Root 'demo\data'
if (Test-Path $demoData) {
  New-Item -ItemType Directory -Force -Path (Join-Path $Backend 'data') | Out-Null
  Copy-Item (Join-Path $demoData '*') (Join-Path $Backend 'data') -Force
  Ok 'Pesos e contexto estrategico da demonstracao carregados'
}
Step 'Pronto. Agora rode 3_INICIAR_HAPM.bat'
