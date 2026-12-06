# setup.ps1 - create one-word command shims for the pm_workbench tools and scripts.
#
# After running this script you can type, from any directory:
#   db_split <args>     (instead of: uv run python -m pm_workbench.tools.db_split <args>)
#   db_copy / db_append / db_assign / db_recycled / db_analysis / db_merge /
#   weekreport_clean / quick_config / db_migrate / workbench_ui work the same.
#   runmyanalysis       (instead of: uv run python scripts/runmyanalysis.py)
#   build_manual        (instead of: uv run python scripts/build_manual_pdf.py)
#   build_exe           (instead of: pwsh ./scripts/build_exe.ps1)
#
# What it does:
#   1. Creates a "bin" folder in the repo root.
#   2. Writes one small .cmd shim per command into that folder.
#   3. Updates PATH for THIS session only (-Persist appends to user PATH) and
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

# One command name, one shim file. Windows executes the extension-less bash
# shim as a document and fails ("cannot be run in a pipeline"), so drop it.
function Remove-LegacyShim([string]$name) {
    $plain = Join-Path $Bin $name
    if (Test-Path -LiteralPath $plain -PathType Leaf) {
        Remove-Item -LiteralPath $plain -Force
        Write-Host ("removed stale shim (no extension): " + $plain)
    }
}

# Warn about OTHER folders on PATH that still provide the same commands -
# an old copy of this project (e.g. Downloads\pm_workbench_v3.7.1\bin)
# silently wins depending on PATH order, which looks like "command is flaky".
function Show-StalePathHits([string[]]$names) {
    $linkDir = Join-Path $HOME ".local\bin"
    $skip = @($Bin, $linkDir) | ForEach-Object { $_.TrimEnd([char]92) }
    $dirs = ($env:Path -split ";") |
        Where-Object { $_ -and ($skip -notcontains $_.TrimEnd([char]92)) }
    foreach ($dir in $dirs) {
        if (-not (Test-Path -LiteralPath $dir)) { continue }
        $hit = @()
        foreach ($n in $names) {
            foreach ($cand in @("$n.cmd", "$n.exe", $n)) {
                if (Test-Path -LiteralPath (Join-Path $dir $cand) -PathType Leaf) {
                    $hit += $n
                    break
                }
            }
        }
        if ($hit.Count -gt 0) {
            Write-Host ""
            Write-Host ("WARNING: another folder on PATH shadows these commands:")
            Write-Host ("  " + $dir)
            Write-Host ("  commands: " + (($hit | Sort-Object -Unique) -join ", "))
            Write-Host ("  an old copy of this project looks like a flaky command.")
            Write-Host ("  fix: keep ONE copy - run scripts\setup.ps1 there, and")
            Write-Host ("       remove the other folders from PATH (or just delete them).")
            Write-Host ("       after cleaning PATH, RESTART this terminal: an open shell")
            Write-Host ("       keeps the env it was started with, so it still sees them.")
        }
    }
}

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
    "quick_config"   = "pm_workbench.tools.quick_config"
    "db_migrate"     = "pm_workbench.core.db_migrate"
    "mail"           = "pm_workbench.tools.mail"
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
    Remove-LegacyShim $m
    Write-Host ("created " + $shim)
}

# command name -> script (relative to repo root); run with `python <script>`
$Scripts = [ordered]@{
    "runmyanalysis" = "scripts\runmyanalysis.py"
    "build_manual"  = "scripts\build_manual_pdf.py"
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
    Remove-LegacyShim $s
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
Remove-LegacyShim "build_exe"
Write-Host ("created " + $shim)

# v6.15.0: by default we do NOT touch the user's persistent PATH (it used to
# accumulate one entry per copy of this project - eleven of them in one real
# report). Shims live in this repo's bin/; we only update the CURRENT session
# and print the one line to add if you really want it permanent.
#   -Persist : opt into the old behavior (appends bin/ to the user PATH).
if ($Persist) {
    $UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
    if (-not $UserPath) { $UserPath = "" }
    $entries = $UserPath -split ";" | Where-Object { $_ -ne "" }
    if ($entries -notcontains $Bin) {
        $newPath = $Bin
        if ($UserPath) { $newPath = $Bin + ";" + $UserPath }
        [Environment]::SetEnvironmentVariable("Path", $newPath, "User")
        Write-Host ("added to user PATH (because -Persist): " + $Bin)
    } else {
        Write-Host ("already on user PATH: " + $Bin)
    }
}

# Current session PATH update
if (($env:Path -split ";") -notcontains $Bin) {
    $env:Path = $Bin + ";" + $env:Path
}

Show-StalePathHits @($Modules.Keys) + @($Scripts.Keys) + @("build_exe")

# v6.15.0: GUI shortcuts for the single packaged exe.
# Each shortcut = "pm_workbench.exe <tool> gui", so users never type arguments.
$Exe = Join-Path $Root 'dist\pm_workbench.exe'
$ShortcutDir = Join-Path $Root 'shortcuts'
$GuiTargets = [ordered]@{
    "Workbench"    = "gui"
    "CopyDB"       = "db_copy gui"
    "AppendDB"     = "db_append gui"
    "SplitDB"      = "db_split gui"
    "AssignDB"     = "db_assign gui"
    "Recycled"     = "db_recycled gui"
    "MergeDB"      = "db_merge gui"
    "WeekReport"   = "weekreport_clean gui"
    "QuickConfig"  = "quick_config gui"
}
if (Test-Path $Exe) {
    New-Item -ItemType Directory -Force -Path $ShortcutDir | Out-Null
    $shell = New-Object -ComObject WScript.Shell
    foreach ($k in $GuiTargets.Keys) {
        $lnk = Join-Path $ShortcutDir ($k + '.lnk')
        $s = $shell.CreateShortcut($lnk)
        $s.TargetPath = $Exe
        $s.Arguments = $GuiTargets[$k]
        $s.WorkingDirectory = (Join-Path $Root 'dist')
        $s.IconLocation = $Exe
        $s.Save()
        Write-Host ("created " + $lnk)
    }
    Write-Host ("shortcuts are in " + $ShortcutDir + " - copy them next to dist, or pin to Start")
} else {
    Write-Host "note: dist\pm_workbench.exe not found - run build_exe first, then setup again"
}

Write-Host ""
Write-Host "Done. New terminals will have the commands automatically."
Write-Host "This terminal has them too. Try one:"
foreach ($m in $Modules.Keys) {
    Write-Host ("    " + $m + " --help")
}
Write-Host ("    runmyanalysis    (edits scripts\runmyanalysis.py to configure)")
Write-Host ("    build_manual     (compile README/manuals into docs/manual.pdf)")
Write-Host ("    build_exe        (needs: uv sync --group exe)")

Write-Host ""
Write-Host "This affects the CURRENT session only. To make it permanent yourself, run:"
Write-Host ('    [Environment]::SetEnvironmentVariable("Path", "' + $Bin + ';" + [Environment]::GetEnvironmentVariable("Path","User"), "User")')
Write-Host "or re-run this script with -Persist."
