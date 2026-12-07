# ============================================
# Date-Table Aggregated PM Framework - PyInstaller build script (PowerShell)
# Output (all flat in dist/):
#   pm_workbench.exe   (ONE exe, v6.15.0)
#     double-click / "gui"        -> main window
#     pm_workbench.exe db_copy gui -> that tool's GUI
#     pm_workbench.exe mail send   -> that tool's CLI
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
        --collect-all keyring `
        --collect-submodules pm_workbench `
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
    # v6.15.0: ONE exe. GUI is selected by the first argument (see pm_workbench/entry.py).
    # Old multi-exe builds may still sit in dist/: clear them so the zip
    # does not carry stale binaries.
    Get-ChildItem (Join-Path $Root 'dist') -Filter '*.exe' -ErrorAction SilentlyContinue |
        Remove-Item -Force -ErrorAction SilentlyContinue
    Build-One 'pm_workbench' 'pm_workbench/entry.py'

    Copy-Item 'fields.json' 'dist/fields.json' -Force

    # Self-check right after packaging: fail loudly here, not at the customer.
    Write-Host "`n=== Self-check dist/pm_workbench.exe ===" -ForegroundColor Cyan
    $checkLog = Join-Path $Root 'build/selfcheck.txt'
    try {
        & 'dist/pm_workbench.exe' --selfcheck 2>&1 | Out-File -Encoding utf8 $checkLog
        Get-Content $checkLog | Write-Host
    } catch {
        "selfcheck failed: $_" | Out-File -Encoding utf8 $checkLog
        Write-Host "selfcheck failed: $_" -ForegroundColor Yellow
    }
    # Chinese text lives in build_note.py: this script must stay pure ASCII.
    uv run python scripts/build_note.py $checkLog

    $ver = Get-Version

    # Double-click launchers: one .cmd per tool (see scripts/make_launchers.py)
    uv run python scripts/make_launchers.py (Join-Path $Root 'dist')

    # .cmd files always show the generic console icon, so also drop .lnk shortcuts
    # that carry the product icon (that is what users actually see in a folder).
    $exePath = Join-Path $Root 'dist/pm_workbench.exe'
    $icoPath = Join-Path $Root 'icon/pm_workbench_icon.ico'
    if ((Test-Path $exePath) -and (Test-Path $icoPath)) {
        $targets = [ordered]@{
            '0-Workbench'   = 'gui'
            '1-CopyDB'      = 'db_copy gui'
            '2-AppendDB'    = 'db_append gui'
            '3-SplitDB'     = 'db_split gui'
            '4-AssignDB'    = 'db_assign gui'
            '5-MergeDB'     = 'db_merge gui'
            '6-Recycled'    = 'db_recycled gui'
            '7-WeekReport'  = 'weekreport_clean gui'
            '8-QuickConfig' = 'quick_config gui'
            '9-Mail'        = 'mail gui'
        }
        $shell = New-Object -ComObject WScript.Shell
        foreach ($k in $targets.Keys) {
            $lnk = Join-Path $Root ('dist/' + $k + '.lnk')
            $sc = $shell.CreateShortcut($lnk)
            $sc.TargetPath = $exePath
            $sc.Arguments = $targets[$k]
            $sc.WorkingDirectory = (Join-Path $Root 'dist')
            $sc.IconLocation = ($icoPath + ',0')
            $sc.Description = 'pm_workbench ' + $targets[$k]
            $sc.Save()
        }
        Write-Host ("created " + $targets.Count + " .lnk shortcuts with the product icon")
    }

    $zip = Join-Path $Root "dist/pm_workbench-v$ver.zip"
    if (Test-Path $zip) { Remove-Item $zip -Force }
    # Only ship what a fresh machine needs: the exe, fields.json and the note.
    # logs/ and *.db are runtime artifacts of *this* machine - never in the zip.
    $ship = @(
        (Join-Path $Root 'dist/pm_workbench.exe'),
        (Join-Path $Root 'dist/fields.json'),
        (Join-Path $Root 'dist/README.txt'),
        (Join-Path $Root 'dist/*.cmd'),
        (Join-Path $Root 'dist/*.lnk'),
        (Join-Path $Root ('dist/' + [char]0x542F + [char]0x52A8 + [char]0x8BF4 + [char]0x660E + '.txt'))
    ) | Where-Object { Test-Path $_ }
    Compress-Archive -Path $ship -DestinationPath $zip -Force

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
