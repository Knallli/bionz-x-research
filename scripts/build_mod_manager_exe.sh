#!/usr/bin/env bash
# Standalone macOS/Linux packager for Sony BIONZ X Mod Manager.
#
# macOS/Linux counterpart of build_mod_manager_exe.ps1: provisions an isolated .venv-packager
# environment, caches Sony-PMCA-RE, bundles libusb-1.0 + shipped .mod binaries (plus optional MLv2
# and debugger binaries), and builds dist/BionzX-Mod-Manager/ via PyInstaller. On macOS the spec
# also writes "dist/BIONZ X Mod Manager.app".
#
# Usage: scripts/build_mod_manager_exe.sh [--onefile] [--mlv2-dir DIR] [--include-debugger-binaries]
#                                        [--skip-pmca-download] [--skip-release-download]
#                                        [--version X.Y.Z] [--universal2]
#
# --universal2 (macOS): one app for Intel and Apple silicon, built on either kind of Mac. The venv
# then uses a universal2 Python (installer/macos/universal_python.sh) and universal2 wheels
# (installer/macos/universal2_wheels.py).
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)/_common.sh"

ONEFILE=0
MLV2_DIR=""
INCLUDE_DBG=0
SKIP_PMCA=0
SKIP_RELEASE=0
VERSION=""
UNIVERSAL2=0
while [ $# -gt 0 ]; do
    case "$1" in
        --onefile) ONEFILE=1; shift ;;
        --mlv2-dir) MLV2_DIR="${2:?--mlv2-dir needs a value}"; shift 2 ;;
        --include-debugger-binaries) INCLUDE_DBG=1; shift ;;
        --skip-pmca-download) SKIP_PMCA=1; shift ;;
        --skip-release-download) SKIP_RELEASE=1; shift ;;
        --version) VERSION="${2:?--version needs a value}"; shift 2 ;;
        --universal2) UNIVERSAL2=1; shift ;;
        -h | --help) sed -n '2,15p' "$0"; exit 0 ;;
        *) die "unknown argument: $1" ;;
    esac
done
if [ -n "$VERSION" ] && ! printf '%s' "$VERSION" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$'; then
    die "--version must look like 1.2.3, got '$VERSION'"
fi

OS=$(host_os)
cd "$REPO_ROOT"
[ "$UNIVERSAL2" = 0 ] || [ "$OS" = macos ] || die "--universal2 is for macOS only"

# py_is_universal2 PYTHON: true when the interpreter binary has an x86_64 and an arm64 slice.
py_is_universal2() {
    local exe archs
    exe=$("$1" -c 'import os, sys; print(os.path.realpath(sys.executable))') || return 1
    archs=" $(lipo -archs "$exe" 2>/dev/null) " || return 1
    case "$archs" in *" x86_64 "*) ;; *) return 1 ;; esac
    case "$archs" in *" arm64 "*) return 0 ;; *) return 1 ;; esac
}

PACKAGER_PY="$REPO_ROOT/.venv-packager/bin/python"
if [ "$UNIVERSAL2" = 1 ] && [ -x "$PACKAGER_PY" ] && ! py_is_universal2 "$PACKAGER_PY"; then
    echo "Removing .venv-packager: it was made from a single-CPU Python"
    rm -rf "$REPO_ROOT/.venv-packager"
fi
if [ ! -x "$PACKAGER_PY" ]; then
    if [ "$UNIVERSAL2" = 1 ]; then
        BASE_PY="$(bash "$REPO_ROOT/installer/macos/universal_python.sh")/python3"
    else
        BASE_PY=$(find_python .venv venv) || die "Python 3.11+ was not found. Install Python and retry."
    fi
    echo "[1/4] Creating isolated .venv-packager environment..."
    "$BASE_PY" -m venv "$REPO_ROOT/.venv-packager"
fi

echo "[2/4] Installing GUI & PyInstaller dependencies..."
"$PACKAGER_PY" -m pip install --upgrade pip --quiet
"$PACKAGER_PY" -m pip install -r "$REPO_ROOT/requirements-gui.txt" --quiet
if [ "$OS" = linux ]; then
    # pywebview has no bundled GUI backend on Linux; the Qt extra makes the bundle self-contained.
    "$PACKAGER_PY" -m pip install "pywebview[qt]>=5.3,<7" --quiet
fi
if [ "$UNIVERSAL2" = 1 ]; then
    # PyInstaller refuses a universal2 build if any collected Mach-O file has only one CPU slice.
    "$PACKAGER_PY" "$REPO_ROOT/installer/macos/universal2_wheels.py" ||
        die "the venv still has single-CPU native modules (listed above)"
fi

echo "[3/4] Preparing bundled Sony-PMCA-RE, official MLv2, and Arrivederci v5..."
if [ "$SKIP_PMCA" = 1 ]; then
    PMCA_PATH=$("$PACKAGER_PY" -c "from src.a6400.mod_manager.tools_bundle import find_pmca_dir; p = find_pmca_dir(); print(p or '')")
else
    PMCA_PATH=$("$PACKAGER_PY" -c "from src.a6400.mod_manager.tools_bundle import ensure_pmca; print(ensure_pmca())")
fi

if [ -n "$MLV2_DIR" ]; then
    "$PACKAGER_PY" -c "import sys; from pathlib import Path; from src.a6400.mod_manager.tools_bundle import validate_mlv2_build; print(validate_mlv2_build(Path(sys.argv[1]))['path'])" "$MLV2_DIR"
elif [ "$SKIP_RELEASE" = 0 ]; then
    MLV2_DIR=$("$PACKAGER_PY" -c "from src.a6400.mod_manager.tools_bundle import ensure_mlv2_release; print(ensure_mlv2_release()['path'])")
fi

if [ "$SKIP_RELEASE" = 0 ]; then
    ARRIVEDERCI_PATH=$("$PACKAGER_PY" -c "from src.a6400.mod_manager.tools_bundle import ensure_arrivederci_v5; print(ensure_arrivederci_v5())")
else
    ARRIVEDERCI_PATH=$("$PACKAGER_PY" -c "from src.a6400.mod_manager.tools_bundle import find_arrivederci_v5; p = find_arrivederci_v5(); print(p or '')")
fi

if [ "$INCLUDE_DBG" = 1 ]; then
    # Same step as build_mod_manager_exe.ps1: fetch the pinned USB debugger payloads (SHA-256
    # checked) so first-time camera setup works offline. The last line is the result; earlier
    # lines are download progress.
    DBG_OK=$("$PACKAGER_PY" -c "from src.a6400.targets.usb_debugger_compat import get_debugger_target; from tools.setup_usb_debugger import ensure_payload_binaries; ensure_payload_binaries(get_debugger_target('ilce_6400')); print('ok')" | tail -n 1) || DBG_OK=""
    [ "$DBG_OK" = ok ] ||
        die "USB debugger payloads are missing or fail their pinned SHA-256; refusing a build that needs a download at runtime."
fi

if [ -n "$VERSION" ]; then
    # Plain version string read by the app's update check (src/a6400/mod_manager/updates.py) and
    # by the spec for the macOS Info.plist.
    mkdir -p "$REPO_ROOT/build/mod-manager"
    printf '%s' "$VERSION" >"$REPO_ROOT/build/mod-manager/app_version.txt"
    export BIONZX_APP_VERSION_FILE="$REPO_ROOT/build/mod-manager/app_version.txt"
fi

export BIONZX_REPO_ROOT="$REPO_ROOT"
export BIONZX_PMCA_DIR="$PMCA_PATH"
export BIONZX_MLV2_DIR="$MLV2_DIR"
export BIONZX_ARRIVEDERCI_PATH="$ARRIVEDERCI_PATH"
export BIONZX_INCLUDE_DEBUGGER_BIN="$INCLUDE_DBG"
export BIONZX_ONEFILE="$ONEFILE"
if [ "$UNIVERSAL2" = 1 ]; then
    export BIONZX_TARGET_ARCH=universal2
else
    unset BIONZX_TARGET_ARCH
fi

echo "[4/4] Building standalone executable via PyInstaller..."
"$PACKAGER_PY" -m PyInstaller --noconfirm --clean \
    --workpath "$REPO_ROOT/build/mod-manager" \
    --distpath "$REPO_ROOT/dist" \
    "$REPO_ROOT/tools/mod_manager.spec" ||
    die "PyInstaller failed (close any running BionzX-Mod-Manager and retry)."

echo
if [ "$ONEFILE" = 1 ]; then
    echo "Done! Standalone executable: $REPO_ROOT/dist/BionzX-Mod-Manager"
elif [ "$OS" = macos ]; then
    echo "Done! App bundle ($(lipo -archs "$REPO_ROOT/dist/BIONZ X Mod Manager.app/Contents/MacOS/BionzX-Mod-Manager")): $REPO_ROOT/dist/BIONZ X Mod Manager.app"
    echo "      (plain folder: $REPO_ROOT/dist/BionzX-Mod-Manager/BionzX-Mod-Manager)"
else
    echo "Done! Standalone bundle: $REPO_ROOT/dist/BionzX-Mod-Manager/BionzX-Mod-Manager"
fi
