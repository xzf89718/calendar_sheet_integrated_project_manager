#!/usr/bin/env bash
# setup.sh - create one-word command shims for the pm_workbench tools and scripts
# (Linux/macOS).
#
# After running this script you can type, from any directory:
#   db_split <args>     (instead of: uv run python -m pm_workbench.tools.db_split <args>)
#   db_copy / db_append / db_assign / db_recycled / db_analysis / db_merge /
#   weekreport_clean / quick_config / db_migrate / workbench_ui work the same.
#   runmyanalysis       (instead of: uv run python scripts/runmyanalysis.py)
#
# build_exe is Windows-only (PyInstaller + PowerShell), so it is not shimmed here;
# on Windows run scripts/setup.ps1 instead, or call scripts/build_exe.ps1 directly.
#
# What it does:
#   1. Creates a "bin" folder in the repo root.
#   2. Writes one small bash shim per command into that folder.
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

MODULES="workbench_ui db_recycled db_split db_copy db_append db_assign db_analysis weekreport_clean db_merge quick_config db_migrate"
# script name -> path relative to repo root (run with `python <script>`)
SCRIPTS="runmyanalysis:scripts/runmyanalysis.py"

module_path() {
    case "$1" in
        workbench_ui)     echo "pm_workbench.ui" ;;
        quick_config)     echo "pm_workbench.cli.quick_config" ;;
        db_migrate)       echo "pm_workbench.core.db_migrate" ;;
        *)                echo "pm_workbench.tools.$1" ;;
    esac
}

for m in $MODULES; do
    target="$(module_path "$m")"
    shim="$BIN/$m"
    cat > "$shim" <<EOF
#!/usr/bin/env bash
# One-word shim for: uv run python -m $target
SELF="\$(readlink -f "\${BASH_SOURCE[0]}")"
PKG_ROOT="\$(cd "\$(dirname "\$SELF")/.." && pwd)"
export PYTHONPATH="\$PKG_ROOT\${PYTHONPATH:+:\$PYTHONPATH}"
exec uv run --project "\$PKG_ROOT" python -m $target "\$@"
EOF
    chmod +x "$shim"
    echo "created $shim"
done

for entry in $SCRIPTS; do
    name="${entry%%:*}"
    target="${entry#*:}"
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
    echo "created $shim"
done

LINK_DIR="$HOME/.local/bin"
mkdir -p "$LINK_DIR"
for m in $MODULES; do
    ln -sf "$BIN/$m" "$LINK_DIR/$m"
done
for entry in $SCRIPTS; do
    ln -sf "$BIN/${entry%%:*}" "$LINK_DIR/${entry%%:*}"
done
echo "linked into $LINK_DIR"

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
