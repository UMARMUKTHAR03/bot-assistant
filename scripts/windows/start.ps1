param([switch]$Accounts)
$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Set-Location $projectRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { throw 'Run .\scripts\windows\setup.ps1 first.' }
& $python -c 'import app, backend.accounts'
if ($LASTEXITCODE) { throw 'Dependencies missing. Run setup again.' }
$tags = Invoke-RestMethod 'http://127.0.0.1:11434/api/tags' -TimeoutSec 8
if ($tags.models.name -notcontains 'qwen3:1.7b') { throw 'Run ollama pull qwen3:1.7b' }
if (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue) { throw 'Port 8000 is already occupied.' }
$arguments = @('app.py','--host','127.0.0.1','--port','8000')
if ($Accounts) { $arguments += '--accounts' }
$server = Start-Process -FilePath $python -ArgumentList $arguments -WorkingDirectory $projectRoot -PassThru
$server.Id | Set-Content '.oxygen.pid'
for ($attempt=0; $attempt -lt 30; $attempt++) {
    if ($server.HasExited) { throw 'Oxygen stopped before startup completed. Check its console.' }
    Start-Sleep -Milliseconds 500
    try {
        $health = Invoke-RestMethod 'http://127.0.0.1:8000/api/health' -TimeoutSec 2
        if ($health.status -eq 'ok') { Write-Host 'Open http://127.0.0.1:8000/'; return }
    } catch { continue }
}
throw 'Server did not respond. Check the console.'
