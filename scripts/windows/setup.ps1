$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Set-Location $projectRoot
if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) { throw 'Install Ollama from https://ollama.com/download/windows first.' }
if (-not (Test-Path .venv\Scripts\python.exe)) {
    py -3.12 -m venv .venv
    if ($LASTEXITCODE) { throw 'Install Python 3.12 and its Windows launcher.' }
}
$python = '.venv\Scripts\python.exe'
& $python -m pip install -r requirements.txt
if ($LASTEXITCODE) { throw 'Python dependency installation failed.' }
& $python -m playwright install chromium
if ($LASTEXITCODE) { throw 'Chromium installation failed.' }
New-Item -ItemType Directory -Force models | Out-Null
$model = 'models\ggml-base.bin'
if (-not (Test-Path $model)) {
    Invoke-WebRequest -Uri 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.bin' -OutFile "$model.part"
    if ((Get-FileHash "$model.part" -Algorithm SHA1).Hash -ne '465707469ff3a37a2b9b8d8f89f2f99de7299dac') { throw 'Whisper model integrity check failed.' }
    Move-Item "$model.part" $model
}
ollama pull qwen3:1.7b
if ($LASTEXITCODE) { throw 'Start Ollama and retry setup.' }
Write-Host 'Run .\scripts\windows\start.ps1 to start Oxygen.'
