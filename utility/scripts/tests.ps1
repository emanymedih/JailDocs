$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    & uv run --frozen python scripts/tests.py
    if ($LASTEXITCODE -ne 0) { throw "Stage checks failed: $LASTEXITCODE" }
} finally { Pop-Location }
