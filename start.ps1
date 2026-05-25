# Run from the repo root: .\start.ps1
Set-Location "$PSScriptRoot\backend"
$env:PYTHONPATH = "$PSScriptRoot\backend"
uvicorn main:app --reload --host 0.0.0.0 --port 8000
