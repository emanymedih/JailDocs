$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    & uv run --frozen python scripts/dev_start.py
    if ($LASTEXITCODE -ne 0) { throw "Preview stopped: $LASTEXITCODE" }
} finally { Pop-Location }
