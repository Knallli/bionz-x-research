#!/bin/sh
# Build qemu-system-aarch64 10.0.0 with the sony-a6700 machine (Debian packages: build-essential
# ninja-build pkg-config libglib2.0-dev libpixman-1-dev python3-venv flex bison zlib1g-dev libslirp-dev).
# usage: build_qemu.sh /path/to/qemu-10.0.0 [PRIVATE_DIR]
#        (tarball SHA-256 22c075601fdcf8c7b2671a839ebdcef1d4f2973eb6735254fd2e1bd0f30b3896)
#
# Without PRIVATE_DIR the machine sources are copied into the given tree and it is built in
# <tree>/build (the shared build every default QBIN points at).
#
# With PRIVATE_DIR (for example ~/qemu-a6700-build/<agent-id>) the given tree is only read:
# it is cloned once to PRIVATE_DIR/qemu-10.0.0 (copy-on-write where the filesystem allows,
# its build/ directory left out), the machine sources are installed into the clone and the
# clone is built in its own build/. Parallel agents each use their own PRIVATE_DIR, so no
# two ninja runs share a build directory and no agent's machine sources overwrite another's.
# Run the result with QBIN=<printed path>.
set -e
SRC="$1"; PRIVATE="$2"; HERE="$(cd "$(dirname "$0")" && pwd)"
[ -n "$SRC" ] && [ -f "$SRC/hw/arm/virt.c" ] || { echo "usage: $0 /path/to/qemu-10.0.0 [PRIVATE_DIR]" >&2; exit 2; }
if [ -n "$PRIVATE" ]; then
  DEST="$PRIVATE/$(basename "$(cd "$SRC" && pwd)")"
  if [ ! -f "$DEST/hw/arm/virt.c" ]; then
    mkdir -p "$DEST"
    for entry in "$SRC"/* "$SRC"/.[!.]*; do
      [ -e "$entry" ] || continue
      [ "$(basename "$entry")" = build ] && continue
      # APFS clone (macOS), then reflink (GNU cp), then a plain copy.
      cp -c -R "$entry" "$DEST/" 2>/dev/null \
        || cp -R --reflink=auto "$entry" "$DEST/" 2>/dev/null \
        || cp -R "$entry" "$DEST/"
    done
    echo "cloned $SRC -> $DEST (without build/)"
  fi
  SRC="$DEST"
fi
sh "$HERE/install_machine.sh" "$SRC"
mkdir -p "$SRC/build" && cd "$SRC/build"
[ -f build.ninja ] || ../configure --target-list=aarch64-softmmu --disable-docs --disable-user --disable-tools --disable-guest-agent --disable-gtk --disable-sdl --disable-vnc --disable-opengl --disable-curses --disable-werror --disable-pvg
if command -v nproc >/dev/null 2>&1; then
  JOBS=$(nproc)
else
  JOBS=$(sysctl -n hw.ncpu)
fi
ninja -j"$JOBS" qemu-system-aarch64
echo "QBIN=$SRC/build/qemu-system-aarch64"
