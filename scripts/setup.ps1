# setup.ps1 - create one-word command shims for the pm_workbench tools and scripts.
#
# After running this script you can type, from any directory:
#   db_split <args>     (instead of: uv run python -m pm_workbench.tools.db_split <args>)
#   db_copy / db_append / db_assign / db_recycled / db_analysis / db_merge /
#   weekreport_clean / quick_config / db_migrate / workbench_ui work the same.
#   runmyanalysis       (instead of: uv run python scripts/runmyanalysis.py)
#   build_exe           (instead of: pwsh ./scripts/build_exe.ps1)
#
# What it does:
#   1. Creates a "bin" folder in the repo root.
#   2. Writes one small .cmd shim per command into that folder.
#   3. Adds the folder to your user PATH (persistent) and to the
#      current session, so the commands work right away.
#
# Usage (run once):
#   powershell -ExecutionPolicy ByPass -File scripts/setup.ps1
#
# Requirements:
#   - uv on PATH (https://docs.astral.sh/uv/), and `uv sync` run once here
#     so the repo-root .venv exists; shims run `uv run --project <root>`.
#   - Shims set PYTHONPATH to the repo root so `python -m <module>` resolves
#     the package from any working directory.
#   - build_exe needs `uv sync --group exe` (PyInstaller) first.
# ASCII only, by design.
$ErrorActionPreference = "Stop"

# Repo root = parent of this scripts/ folder (v6.0.1: moved into scripts/)
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$Bin  = Join-Path $Root "bin"
New-Item -ItemType Directory -Force -Path $Bin | Out-Null

# command name -> dotted module path inside the pm_workbench package
$Modules = [ordered]@{
    "workbench_ui"   = "pm_workbench.ui"
    "db_recycled"    = "pm_workbench.tools.db_recycled"
    "db_split"       = "pm_workbench.tools.db_split"
    "db_copy"        = "pm_workbench.tools.db_copy"
    "db_append"      = "pm_workbench.tools.db_append"
    "db_assign"      = "pm_workbench.tools.db_assign"
    "db_analysis"    = "pm_workbench.tools.db_analysis"
    "weekreport_clean" = "pm_workbench.tools.weekreport_clean"
    "db_merge"       = "pm_workbench.tools.db_merge"
    "quick_config"   = "pm_workbench.cli.quick_config"
    "db_migrate"     = "pm_workbench.core.db_migrate"
}

foreach ($m in $Modules.Keys) {
    $target = $Modules[$m]
    $shim = Join-Path $Bin "$m.cmd"
    $lines = @(
        "@echo off",
        "rem One-word shim for: uv run python -m $target",
        "set ROOT=%~dp0..",
        "set PYTHONPATH=%ROOT%;%PYTHONPATH%",
        "uv run --project `"%ROOT%`" python -m $target %*"
    )
    [System.IO.File]::WriteAllText($shim, ($lines -join "`r`n") + "`r`n")
    Write-Host ("created " + $shim)
}

# command name -> script (relative to repo root); run with `python <script>`
$Scripts = [ordered]@{
    "runmyanalysis" = "scripts\runmyanalysis.py"
}

foreach ($s in $Scripts.Keys) {
    $target = $Scripts[$s]
    $shim = Join-Path $Bin "$s.cmd"
    $lines = @(
        "@echo off",
        "rem One-word shim for: uv run python $target",
        "set ROOT=%~dp0..",
        "set PYTHONPATH=%ROOT%;%PYTHONPATH%",
        "uv run --project `"%ROOT%`" python `"%ROOT%\$target`" %*"
    )
    [System.IO.File]::WriteAllText($shim, ($lines -join "`r`n") + "`r`n")
    Write-Host ("created " + $shim)
}

# build_exe: the PyInstaller build script is PowerShell, so the shim calls pwsh/powershell
$shim = Join-Path $Bin "build_exe.cmd"
$lines = @(
    "@echo off",
    "rem One-word shim for: pwsh ./scripts/build_exe.ps1",
    "set ROOT=%~dp0..",
    "powershell -NoProfile -ExecutionPolicy ByPass -File `"%ROOT%\scripts\build_exe.ps1`" %*"
)
[System.IO.File]::WriteAllText($shim, ($lines -join "`r`n") + "`r`n")
Write-Host ("created " + $shim)

# Persistent user PATH update
$UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (-not $UserPath) { $UserPath = "" }
$entries = $UserPath -split ";" | Where-Object { $_ -ne "" }
if ($entries -notcontains $Bin) {
    $newPath = $Bin
    if ($UserPath) { $newPath = $Bin + ";" + $UserPath }
    [Environment]::SetEnvironmentVariable("Path", $newPath, "User")
    Write-Host ("added to user PATH: " + $Bin)
} else {
    Write-Host ("already on user PATH: " + $Bin)
}

# Current session PATH update
if (($env:Path -split ";") -notcontains $Bin) {
    $env:Path = $Bin + ";" + $env:Path
}

Write-Host ""
Write-Host "Done. New terminals will have the commands automatically."
Write-Host "This terminal has them too. Try one:"
foreach ($m in $Modules.Keys) {
    Write-Host ("    " + $m + " --help")
}
Write-Host ("    runmyanalysis    (edits scripts\runmyanalysis.py to configure)")
Write-Host ("    build_exe        (needs: uv sync --group exe)")
