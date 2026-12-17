$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (-not (Test-Path '.oxygen.pid')) { return }
$processId = [int](Get-Content '.oxygen.pid')
$server = Get-CimInstance Win32_Process -Filter "ProcessId=$processId"
if ($server) {
    if ($server.CommandLine -notmatch 'app\.py --host 127\.0\.0\.1 --port 8000' -or $server.CommandLine -notlike "*$PSScriptRoot*") { throw 'PID no longer matches this Oxygen server.' }
    Stop-Process -Id $processId
}
Remove-Item '.oxygen.pid'
