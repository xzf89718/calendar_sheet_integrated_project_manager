# ============================================
# Date-Table Aggregated PM Framework - PyInstaller build script (PowerShell)
# Output (all flat in dist/):
#   sales_pm.exe  db_copy.exe  db_append.exe
#   weekreport_clean.exe  db_assign.exe  db_split.exe  db_analysis.exe
#   db_merge.exe (cross-database 3-way merge GUI)  db_recycled.exe (recycle bin GUI)
#   quick_config.exe (double-click = config editor GUI; check/explain via CLI args)
#   db_migrate.exe   (the ONLY entry that upgrades a database schema)
#   fields.json (next to the exes, edit to take effect after restart)
#   README.txt  (build time + selfcheck result)
#   pm_workbench-v<version>.zip (the thing you hand over)
# Prereq: uv sync --group exe   (installs PyInstaller into .venv)
# Usage: pwsh ./scripts/build_exe.ps1
# ============================================
$ErrorActionPreference = 'Stop'

# Repo root = parent of this scripts/ folder (v6.0.1: moved into scripts/)
$Root = Split-Path -Parent $PSScriptRoot
if (-not $PSScriptRoot) { $Root = (Get-Location).Path }
# Everything below uses paths relative to the repo root (--paths ., dist, fields.json),
# so pin the working directory no matter where the caller stands (bin/build_exe.cmd).
Set-Location $Root

# Version resource (v6.15.0): shows up in the exe's Properties dialog
$VerPath = Join-Path $Root 'build/version_info.txt'
New-Item -ItemType Directory -Force -Path (Join-Path $Root 'build') | Out-Null
uv run python scripts/version_file.py $VerPath
if ($LASTEXITCODE -ne 0) { throw "version_file.py failed (exit $LASTEXITCODE)" }

function Build-One($name, $entry) {
    Write-Host "`n=== Building $name (entry: $entry) ===" -ForegroundColor Cyan
    # Absolute paths: PyInstaller resolves --icon/--version-file relative to the
    # .spec directory (build/$name), not the script directory.
    $extra = @()
    if (Test-Path $VerPath) { $extra += @('--version-file', $VerPath) }
    $iconPath = Join-Path $Root 'icon/pm_workbench_icon.ico'
    if (Test-Path $iconPath) { $extra += @('--icon', $iconPath) }
    uv run --group exe pyinstaller --onefile --console --name $name `
        --paths . `
        --collect-all windows_toasts `
        --distpath "dist" `
        --workpath "build/$name" `
        --specpath "build/$name" `
        --noconfirm `
        @extra `
        $entry
    if ($LASTEXITCODE -ne 0) { throw "$name build failed (exit $LASTEXITCODE)" }
}

function Get-Version() {
    $line = Select-String -Path (Join-Path $Root 'pyproject.toml') `
        -Pattern '^version = "([0-9.]+)"' | Select-Object -First 1
    if (-not $line) { return 'unknown' }
    return $line.Matches[0].Groups[1].Value
}

try {
    Build-One 'sales_pm'             'pm_workbench/entry.py'
    Build-One 'db_copy'              'pm_workbench/tools/db_copy/copy_gui.py'
    Build-One 'db_append'            'pm_workbench/tools/db_append/append_gui.py'
    Build-One 'weekreport_clean'     'pm_workbench/tools/weekreport_clean/clean_gui.py'
    Build-One 'db_assign'            'pm_workbench/tools/db_assign/assign_gui.py'
    Build-One 'db_split'             'pm_workbench/tools/db_split/split_gui.py'
    Build-One 'db_merge'             'pm_workbench/tools/db_merge/merge_gui.py'
    Build-One 'db_recycled'          'pm_workbench/tools/db_recycled/recycled_gui.py'
    Build-One 'quick_config'         'pm_workbench/cli/quick_config/__main__.py'
    Build-One 'db_migrate'           'pm_workbench/core/db_migrate/__main__.py'

    Copy-Item 'fields.json' 'dist/fields.json' -Force

    # Self-check right after packaging: fail loudly here, not at the customer.
    Write-Host "`n=== Self-check dist/sales_pm.exe ===" -ForegroundColor Cyan
    $checkLog = Join-Path $Root 'build/selfcheck.txt'
    try {
        & 'dist/sales_pm.exe' --selfcheck 2>&1 | Out-File -Encoding utf8 $checkLog
        Get-Content $checkLog | Write-Host
    } catch {
        "selfcheck failed: $_" | Out-File -Encoding utf8 $checkLog
        Write-Host "selfcheck failed: $_" -ForegroundColor Yellow
    }
    # Chinese text lives in build_note.py: this script must stay pure ASCII.
    uv run python scripts/build_note.py $checkLog

    $ver = Get-Version

    $zip = Join-Path $Root "dist/pm_workbench-v$ver.zip"
    if (Test-Path $zip) { Remove-Item $zip -Force }
    Compress-Archive -Path (Join-Path $Root 'dist/*') -DestinationPath $zip -Force

    Write-Host "`n=== Done ===" -ForegroundColor Green
    Get-ChildItem (Join-Path $Root 'dist') -File |
        ForEach-Object { Write-Host ("  " + $_.Name) }
    Write-Host "`nCopy the whole dist folder anywhere (or hand over the zip)."
}
catch {
    Write-Host "`nBuild aborted: $_" -ForegroundColor Red
    Write-Host "Common fixes: uv sync --group exe | whitelist dist in antivirus | uv lock may be stale"
    exit 1
}
