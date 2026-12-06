#!/usr/bin/env bash
# setup.sh - create one-word command shims for the pm_workbench tools and scripts
# (Linux/macOS).
#
# After running this script you can type, from any directory:
#   db_split <args>     (instead of: uv run python -m pm_workbench.tools.db_split <args>)
#   db_copy / db_append / db_assign / db_recycled / db_analysis / db_merge /
#   weekreport_clean / quick_config / db_migrate / workbench_ui work the same.
#   runmyanalysis       (instead of: uv run python scripts/runmyanalysis.py)
#   build_manual        (instead of: uv run python scripts/build_manual_pdf.py)
#
# build_exe is Windows-only (PyInstaller + PowerShell), so it is not shimmed here;
# on Windows run scripts/setup.ps1 instead, or call scripts/build_exe.ps1 directly.
#
# What it does:
#   1. Creates a "bin" folder in the repo root.
#   2. Writes one small shim per command into that folder: bash scripts on
#      Linux/macOS, .cmd wrappers when running under Git Bash / MSYS / Cygwin
#      (one command name, one file - mixing both forms breaks PowerShell).
#   3. Symlinks them into ~/.local/bin (creating it if needed) so they
#      land on PATH in most distributions.
#
# Requirements: uv on PATH (https://docs.astral.sh/uv/) and one `uv sync`
# in this repo so the .venv exists; shims run `uv run --project <root>`.
#
# Usage (run once):
#   bash scripts/setup.sh
set -euo pipefail

# Repo root = parent of this scripts/ folder (v6.0.1: moved into scripts/)
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN="$ROOT/bin"
mkdir -p "$BIN"

# On Windows (Git Bash / MSYS / Cygwin) a .cmd wrapper is the only form that
# works in PowerShell, CMD and Git Bash at the same time.
case "$(uname -s 2>/dev/null || echo unknown)" in
    MINGW*|MSYS*|CYGWIN*) WINDOWS=1 ;;
    *) WINDOWS=0 ;;
esac

MODULES="workbench_ui db_recycled db_split db_copy db_append db_assign db_analysis weekreport_clean db_merge quick_config db_migrate mail"
# script name -> path relative to repo root (run with `python <script>`)
LINK=0
for a in "$@"; do
    case "$a" in
        --link) LINK=1 ;;
    esac
done

SCRIPTS="runmyanalysis:scripts/runmyanalysis.py build_manual:scripts/build_manual_pdf.py"
SCRIPTS_NAMES="runmyanalysis build_manual"

module_path() {
    case "$1" in
        workbench_ui)     echo "pm_workbench.ui" ;;
        quick_config)     echo "pm_workbench.tools.quick_config" ;;
        db_migrate)       echo "pm_workbench.core.db_migrate" ;;
        *)                echo "pm_workbench.tools.$1" ;;
    esac
}

# Create one shim: make_shim <command-name> <args for python (-m X | script)>
make_shim() {
    name="$1"; shift
    if [ "$WINDOWS" = "1" ]; then
        shim="$BIN/$name.cmd"
        {
            echo "@echo off"
            echo "rem One-word shim for: uv run python $*"
            echo "set ROOT=%~dp0.."
            echo "set PYTHONPATH=%ROOT%;%PYTHONPATH%"
            echo "uv run --project \"%ROOT%\" python $* %*"
        } > "$shim"
        # drop the extension-less twin: PowerShell would pick it and fail
        rm -f "$BIN/$name"
    else
        shim="$BIN/$name"
        cat > "$shim" <<EOF
#!/usr/bin/env bash
# One-word shim for: uv run python $*
SELF="\$(readlink -f "\${BASH_SOURCE[0]}")"
PKG_ROOT="\$(cd "\$(dirname "\$SELF")/.." && pwd)"
export PYTHONPATH="\$PKG_ROOT\${PYTHONPATH:+:\$PYTHONPATH}"
exec uv run --project "\$PKG_ROOT" python $* "\$@"
EOF
        chmod +x "$shim"
        rm -f "$BIN/$name.cmd"
    fi
    echo "created $shim"
}

for m in $MODULES; do
    target="$(module_path "$m")"
    make_shim "$m" "-m $target"
done

for entry in $SCRIPTS; do
    name="${entry%%:*}"
    target="${entry#*:}"
    if [ "$WINDOWS" = "1" ]; then
        shim="$BIN/$name.cmd"
        {
            echo "@echo off"
            echo "rem One-word shim for: uv run python $target"
            echo "set ROOT=%~dp0.."
            echo "set PYTHONPATH=%ROOT%;%PYTHONPATH%"
            echo "uv run --project \"%ROOT%\" python \"%ROOT%\\$target\" %*"
        } > "$shim"
        rm -f "$BIN/$name"
    else
        shim="$BIN/$name"
        cat > "$shim" <<EOF
#!/usr/bin/env bash
# One-word shim for: uv run python $target
SELF="\$(readlink -f "\${BASH_SOURCE[0]}")"
PKG_ROOT="\$(cd "\$(dirname "\$SELF")/.." && pwd)"
export PYTHONPATH="\$PKG_ROOT\${PYTHONPATH:+:\$PYTHONPATH}"
exec uv run --project "\$PKG_ROOT" python "\$PKG_ROOT/$target" "\$@"
EOF
        chmod +x "$shim"
        rm -f "$BIN/$name.cmd"
    fi
    echo "created $shim"
done

# v6.15.0: by default we do NOT symlink into ~/.local/bin and do NOT touch any
# global PATH: shims are created in this repo's bin/ and the script prints one
# "export PATH=..." line for the CURRENT shell. Pass --link to opt into the old
# behavior (persistent symlinks); the project no longer pollutes your env.
if [ "$LINK" = "1" ]; then
    LINK_DIR="$HOME/.local/bin"
    mkdir -p "$LINK_DIR"
    shim_name() { if [ "$WINDOWS" = "1" ]; then echo "$1.cmd"; else echo "$1"; fi; }
    linked=0
    for m in $MODULES $SCRIPTS_NAMES; do
        f="$(shim_name "$m")"
        [ -f "$BIN/$f" ] || continue
        if ln -sf "$BIN/$f" "$LINK_DIR/$f" 2>/dev/null; then
            linked=$((linked + 1))
        fi
    done
    echo "linked $linked shim(s) into $LINK_DIR (because --link was given)"
fi

# v6.15.0: GUI launchers for POSIX (the Windows side creates .lnk shortcuts).
# Same idea: "pm_workbench <tool> gui", packaged or not.
for m in $MODULES; do
    case "$m" in
        workbench_ui) tool=ui ;;
        *) tool=$m ;;
    esac
    gui="$BIN/gui_$m"
    {
        echo "#!/bin/sh"
        echo "# GUI launcher for pm_workbench: $tool gui"
        echo "ROOT=\"\$(cd \"\$(dirname \"\$0\")/..\" && pwd)\""
        echo "cd \"\$ROOT\""
        echo "for exe in \"\$ROOT/dist/pm_workbench\" \"\$ROOT/dist/pm_workbench.exe\"; do"
        echo "    [ -x \"\$exe\" ] && exec \"\$exe\" $tool gui \"\$@\""
        echo "done"
        echo "exec uv run --project \"\$ROOT\" python -m pm_workbench.entry $tool gui \"\$@\""
    } > "$gui"
    chmod +x "$gui"
done
echo "created gui_* launchers in $BIN"

# Warn when another folder on PATH still provides the same command names
# (an old copy of this project): PATH order makes it silently win.
stale=0
OLDIFS="$IFS"; IFS=":"
for dir in $PATH; do
    [ -z "$dir" ] && continue
    [ "$dir" = "$BIN" ] && continue
    [ "$dir" = "$LINK_DIR" ] && continue
    for entry in $MODULES $SCRIPTS_NAMES; do
        name="${entry%%:*}"
        if [ -f "$dir/$name" ] || [ -f "$dir/$name.cmd" ]; then
            if [ "$stale" = "0" ]; then
                echo ""
                echo "WARNING: another folder on PATH shadows these commands:"
                stale=1
            fi
            echo "  $dir ($name)"
        fi
    done
done
IFS="$OLDIFS"

case ":$PATH:" in
    *":$LINK_DIR:"*) ;;
    *)
        echo "note: $LINK_DIR is not on your PATH in this shell."
        echo "      add this line to ~/.bashrc (then open a new shell):"
        echo "      export PATH=\"\$HOME/.local/bin:\$PATH\""
        ;;
esac

echo ""
echo "Done. Try one:"
for m in $MODULES; do
    echo "    $m --help"
done
echo "    runmyanalysis    (edits scripts/runmyanalysis.py to configure)"
echo "    build_manual     (compile README/manuals into docs/manual.pdf)"

echo ""
echo "This affects the CURRENT shell only. Run the line below (do not add it to"
echo ".bashrc unless you really want it permanent):"
echo "    export PATH=\"$BIN:\$PATH\""
