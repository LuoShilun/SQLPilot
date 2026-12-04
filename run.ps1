param([int]$Port = 8765)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$SqlPilotPython = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $SqlPilotPython)) {
    throw 'Run python -m venv .venv and install requirements.txt first.'
}
& $SqlPilotPython -m uvicorn sqlpilot.app:app --host 127.0.0.1 --port $Port
exit $LASTEXITCODE
