#!/usr/bin/env bash
# Prepare a universal2 (x86_64 + arm64) CPython for the universal macOS build of the Mod Manager
# and print its bin folder on stdout. Progress goes to stderr.
#
#   PY_BIN=$(bash installer/macos/universal_python.sh)      # then use "$PY_BIN/python3"
#
# scripts/build_mod_manager_exe.sh --universal2 calls it. PyInstaller builds a universal2 app only
# from a universal2 Python. python.org's universal2 installer needs sudo (it installs into
# /Library/Frameworks), so this script merges the x86_64 and arm64 python-build-standalone builds
# of one release with lipo instead: no sudo, nothing written outside the cache folder. Every Mach-O
# file gets both slices. All other files (the standard library, sysconfig data) come from the build
# for this Mac's own CPU, so pip works as on a plain native Python.
#
# Cache: $BIONZ_UNIVERSAL_PYTHON_CACHE, else $RUNNER_TOOL_CACHE/bionz-universal-python (CI), else
# ~/Library/Caches/bionz-universal-python. A finished copy is reused.
# Bash 3.2 compatible (the /bin/bash shipped with macOS).
set -euo pipefail

PY_VERSION=3.12.16
PBS_RELEASE=20261201
PBS_URL="https://github.com/astral-sh/python-build-standalone/releases/download/$PBS_RELEASE"
SHA256_X86_64=5f511089f588c511ed3c26bbbc1de5047dcbead229d2a715160f4dd159c0180e
SHA256_ARM64=0e261d16dc690890b864c7e4895dd353b2b90d53177822ad3c16c5949e1417c2

die() {
    echo "error: $*" >&2
    exit 1
}
log() { echo "$*" >&2; }

[ "$(uname -s)" = Darwin ] || die "run this on macOS"
case "$(uname -m)" in
    x86_64) NATIVE=x86_64 OTHER=arm64 ;;
    arm64) NATIVE=arm64 OTHER=x86_64 ;;
    *) die "unexpected CPU $(uname -m)" ;;
esac

CACHE="${BIONZ_UNIVERSAL_PYTHON_CACHE:-}"
[ -n "$CACHE" ] || CACHE="${RUNNER_TOOL_CACHE:+$RUNNER_TOOL_CACHE/bionz-universal-python}"
[ -n "$CACHE" ] || CACHE="$HOME/Library/Caches/bionz-universal-python"
DEST="$CACHE/cpython-$PY_VERSION+$PBS_RELEASE-universal2"
PY_MINOR="${PY_VERSION%.*}"

# is_universal FILE: true when the Mach-O file has an x86_64 and an arm64 slice.
is_universal() {
    local archs
    archs=" $(lipo -archs "$1" 2>/dev/null) " || return 1
    case "$archs" in *" x86_64 "*) ;; *) return 1 ;; esac
    case "$archs" in *" arm64 "*) return 0 ;; *) return 1 ;; esac
}

if [ -f "$DEST/.complete" ] && is_universal "$DEST/bin/python$PY_MINOR" &&
    "$DEST/bin/python3" -c 'import sys' 2>/dev/null; then
    log "Universal2 Python $PY_VERSION (cached): $DEST"
    echo "$DEST/bin"
    exit 0
fi

mkdir -p "$CACHE"
# Work next to the cache so the finished folder is moved into place with one rename.
WORK=$(mktemp -d "$CACHE/.work.XXXXXX")
trap 'rm -rf "$WORK"' EXIT

# fetch ARCH TRIPLE SHA256: download and unpack one python-build-standalone build into $WORK/ARCH.
fetch() {
    local tgz="$WORK/$1.tar.gz"
    log "Downloading CPython $PY_VERSION for $2 (python-build-standalone $PBS_RELEASE)"
    curl -fsSL --retry 3 -o "$tgz" "$PBS_URL/cpython-$PY_VERSION+$PBS_RELEASE-$2-install_only.tar.gz"
    echo "$3  $tgz" | shasum -a 256 -c - >/dev/null || die "SHA-256 mismatch for the $2 download"
    mkdir -p "$WORK/$1"
    tar -xzf "$tgz" -C "$WORK/$1" --strip-components 1
    rm -f "$tgz"
}
fetch x86_64 x86_64-apple-darwin "$SHA256_X86_64"
fetch arm64 aarch64-apple-darwin "$SHA256_ARM64"

OUT="$WORK/universal2"
ditto "$WORK/$NATIVE" "$OUT"
log "Merging the $NATIVE and $OTHER builds with lipo"
merged=0
while IFS= read -r -d '' file; do
    lipo -archs "$file" >/dev/null 2>&1 || continue # not a Mach-O file or static library
    rel="${file#"$OUT"/}"
    other="$WORK/$OTHER/$rel"
    [ -f "$other" ] || die "$rel is only in the $NATIVE build"
    is_universal "$file" && continue
    lipo -create "$file" "$other" -output "$file.universal2"
    chmod "$(stat -f %Lp "$file")" "$file.universal2"
    mv -f "$file.universal2" "$file"
    merged=$((merged + 1))
done < <(find "$OUT" -type f -print0)
# A Mach-O file that only the other build has would stay single-slice; refuse that.
while IFS= read -r -d '' file; do
    rel="${file#"$WORK/$OTHER"/}"
    if [ ! -e "$OUT/$rel" ] && lipo -archs "$file" >/dev/null 2>&1; then
        die "$rel is only in the $OTHER build"
    fi
done < <(find "$WORK/$OTHER" -type f -print0)
log "Merged $merged Mach-O files"

ln -sf python3 "$OUT/bin/python"
is_universal "$OUT/bin/python$PY_MINOR" || die "bin/python$PY_MINOR has no x86_64 + arm64 slices"
"$OUT/bin/python3" -c 'import ctypes, hashlib, lzma, sqlite3, ssl, sys, zlib; print("Universal2 Python", sys.version.split()[0], "runs; OpenSSL:", ssl.OPENSSL_VERSION)' >&2

rm -rf "$DEST"
mv "$OUT" "$DEST"
touch "$DEST/.complete"
log "Universal2 Python $PY_VERSION: $DEST"
echo "$DEST/bin"
