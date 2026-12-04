# ============================================
# Date-Table Aggregated PM Framework - PyInstaller build script (PowerShell)
# Output (all flat in dist/):
#   sales_pm.exe  db_copy.exe  db_append.exe
#   weekreport_clean.exe  db_assign.exe  db_split.exe
#   quick_config.exe (read-only config self-check: check / explain)
#   db_migrate.exe   (the ONLY entry that upgrades a database schema)
#   fields.json (next to the exes, edit to take effect after restart)
# Prereq: uv sync --group exe   (installs PyInstaller into .venv)
# Usage: pwsh ./build_exe.ps1
# ============================================
$ErrorActionPreference = 'Stop'

# Repo root = this script's own directory (robust in powershell.exe and pwsh)
$Root = $PSScriptRoot
if (-not $Root) { $Root = (Get-Location).Path }

function Build-One($name, $entry) {
    Write-Host "`n=== Building $name (entry: $entry) ===" -ForegroundColor Cyan
    # Absolute path: PyInstaller resolves --icon relative to the .spec
    # directory (build\$name), not the script directory.
    $iconArgs = @()
    $iconPath = Join-Path $Root 'icon\pm_workbench_icon.ico'
    if (Test-Path $iconPath) {
        $iconArgs = @('--icon', $iconPath)
    }
    uv run --group exe pyinstaller --onefile --console --name $name `
        --paths . `
        --collect-all windows_toasts `
        --distpath "dist" `
        --workpath "build\$name" `
        --specpath "build\$name" `
        --noconfirm `
        @iconArgs `
        $entry
    if ($LASTEXITCODE -ne 0) { throw "$name build failed (exit $LASTEXITCODE)" }
}

try {
    Build-One 'sales_pm'         'main.py'
    Build-One 'db_copy'          'db_copy\copy_gui.py'
    Build-One 'db_append'        'db_append\append_gui.py'
    Build-One 'weekreport_clean' 'weekreport_clean\clean_gui.py'
    Build-One 'db_assign'        'db_assign\assign_gui.py'
    Build-One 'db_split'         'db_split\split_gui.py'
    Build-One 'quick_config'     'quick_config\__main__.py'
    Build-One 'db_migrate'       'db_migrate\__main__.py'

    Copy-Item 'fields.json' 'dist\fields.json' -Force

    Write-Host "`n=== Done ===" -ForegroundColor Green
    Get-ChildItem dist -File | ForEach-Object { Write-Host ("  " + $_.Name) }
    Write-Host "`nCopy the whole dist folder anywhere. Eight exes + fields.json in one dir."
}
catch {
    Write-Host "`nBuild aborted: $_" -ForegroundColor Red
    Write-Host "Common fixes: uv sync --group exe | whitelist dist in antivirus | uv lock may be stale"
    exit 1
}