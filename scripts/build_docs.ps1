# Build the API reference HTML with Sphinx.
# Usage: pwsh scripts/build_docs.ps1
# Dependencies come from pyproject.toml's "docs" group and are synced into
# the repo-root .venv by uv (no separate .docs-venv any more).
# Offline/slow network: set UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$html = Join-Path $root "docs/build/html"

Push-Location $root
try {
    Write-Host "syncing docs dependencies..."
    & uv sync --group docs
    if ($LASTEXITCODE -ne 0) { exit 1 }

    Write-Host "checking docstrings (documented modules only)..."
    $modules = @()
    Get-ChildItem (Join-Path $root "docs/*.rst") | ForEach-Object {
        Select-String -Path $_.FullName -Pattern '^\.\. automodule:: (\S+)' |
            ForEach-Object { $modules += ($_.Matches[0].Groups[1].Value -replace '\.', '/') + ".py" }
    }
    & uv run --group docs python (Join-Path $root "scripts/check_docs.py") $modules
    if ($LASTEXITCODE -ne 0) {
        Write-Host "docstring check failed; fix the issues above first" -ForegroundColor Red
        exit 1
    }

    Write-Host "building html..."
    & uv run --group docs python -m sphinx -b html -q (Join-Path $root "docs") $html
    if ($LASTEXITCODE -ne 0) { exit 1 }

    Write-Host "done: docs/build/html/index.html"
    Start-Process (Join-Path $html "index.html")
}
finally {
    Pop-Location
}
