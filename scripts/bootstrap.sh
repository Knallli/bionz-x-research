#!/usr/bin/env bash
# One-command host setup: repository virtual environment, dependencies and
# host path pinning. Counterpart of bootstrap.ps1. Safe to re-run; it creates or
# updates venv/ but never deletes user data, artifacts or the host config.
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)/_common.sh"

cd "$REPO_ROOT"
echo "host    $(host_os)/$(host_arch)"
echo "repo    $REPO_ROOT"

PY="$REPO_ROOT/venv/bin/python"
if [ -x "$PY" ]; then
    echo "venv    existing $REPO_ROOT/venv"
else
    BASE_PY=${BOOTSTRAP_PYTHON:-$(command -v python3 || true)}
    [ -n "$BASE_PY" ] || die "python3 not found; install Python >= 3.11"
    echo "venv    creating $REPO_ROOT/venv"
    "$BASE_PY" -m venv "$REPO_ROOT/venv" \
        || die "venv creation failed; on Debian/Ubuntu install python3-venv and re-run"
fi
"$PY" -m pip install --upgrade pip >/dev/null
echo "venv    installing requirements-tools.txt"
"$PY" -m pip install -r "$REPO_ROOT/requirements-tools.txt"
echo "venv    import smoke (capstone, unicorn, elftools)"
for mod in capstone unicorn elftools; do
    "$PY" -c "import $mod" \
        || die "$mod does not import under $PY after pip install; check requirements-tools.txt and re-run scripts/bootstrap.sh"
done

echo "host    pinning paths to artifacts/.host-state/<platform>/hostconfig.json"
"$PY" -m tools.research.a6700_env --write-config

echo "host    writing MCP client config (.mcp.json, .cursor/, .vscode/)"
"$PY" -m tools.research.mcp_config write

echo
"$PY" -m tools.research.a6700_env || true
echo
echo "next steps"
echo "  $PY -m tools.research.a6700_preflight"
echo "  $PY -m tools.research.ghidra_mcp env"
echo "  $PY -m tools.research.ghidra_mcp start --project ~/ghidra-projects/a6700-headless.gpr"
