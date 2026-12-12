#!/usr/bin/env bash
# Wrap an already built desktop app into a Linux AppImage and a Debian package.
#
#   installer/linux/package_linux.sh --app mod-manager --version 0.1.0 [--deb-version 0.1.0+git20261208.abcd1234]
#   installer/linux/package_linux.sh --app look-lab    --version 0.1.0 [--deb-version ...]
#
# Input (made by the existing build scripts):
#   mod-manager  dist/BionzX-Mod-Manager/           scripts/build_mod_manager_exe.sh
#   look-lab     dist/BIONZ-Look-Lab-linux-<arch>/  scripts/build_look_lab_release.sh
# Output in dist/:
#   BionzX-Mod-Manager-linux-<arch>.AppImage   bionzx-mod-manager_<debver>_<debarch>.deb
#   BIONZ-Look-Lab-linux-<arch>.AppImage       bionz-look-lab_<debver>_<debarch>.deb
#
# Needs dpkg-deb and dpkg-shlibdeps (package dpkg-dev), file, and curl to fetch appimagetool once
# (or set APPIMAGETOOL to a local appimagetool AppImage). Works without FUSE (containers).
set -euo pipefail
umask 022

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_ROOT="$(cd "$HERE/../.." && pwd -P)"
ICONS="$REPO_ROOT/installer/icons"
DIST="$REPO_ROOT/dist"
HOMEPAGE="https://github.com/ivica00/bionz-x-research"
MAINTAINER="BIONZ X community project <$HOMEPAGE/issues>"

die() {
    echo "error: $*" >&2
    exit 1
}

APP=""
VERSION=""
DEB_VERSION=""
while [ $# -gt 0 ]; do
    case "$1" in
        --app) APP="${2:?--app needs a value}"; shift 2 ;;
        --version) VERSION="${2:?--version needs a value}"; shift 2 ;;
        --deb-version) DEB_VERSION="${2:?--deb-version needs a value}"; shift 2 ;;
        -h | --help) sed -n '2,16p' "$0"; exit 0 ;;
        *) die "unknown argument: $1" ;;
    esac
done
[ -n "$APP" ] || die "--app mod-manager|look-lab is required"
printf '%s' "$VERSION" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || die "--version must look like 1.2.3, got '$VERSION'"
DEB_VERSION="${DEB_VERSION:-$VERSION}"
printf '%s' "$DEB_VERSION" | grep -Eq '^[0-9][A-Za-z0-9.+~-]*$' || die "invalid --deb-version '$DEB_VERSION'"
[ "$(uname -s)" = Linux ] || die "run this on Linux"
for tool in dpkg-deb dpkg-shlibdeps file; do
    command -v "$tool" >/dev/null || die "$tool is missing (apt-get install dpkg-dev file)"
done

case "$(uname -m)" in
    x86_64 | amd64) AI_ARCH=x86_64 ; HOST_ARCH=x64 ;;
    aarch64 | arm64) AI_ARCH=aarch64 ; HOST_ARCH=arm64 ;;
    *) die "unsupported machine $(uname -m)" ;;
esac
DEB_ARCH=$(dpkg --print-architecture)

case "$APP" in
    mod-manager)
        ID=bionzx-mod-manager
        TITLE="BIONZ X Mod Manager"
        SOURCE="$DIST/BionzX-Mod-Manager"
        [ -x "$SOURCE/BionzX-Mod-Manager" ] || die "$SOURCE/BionzX-Mod-Manager is missing; run scripts/build_mod_manager_exe.sh first"
        ICON_PNG="$ICONS/bionzx-mod-manager.png"
        APPIMAGE="$DIST/BionzX-Mod-Manager-linux-$AI_ARCH.AppImage"
        SUMMARY="Switch Sony BIONZ X camera mods on and off"
        LONG=" Desktop app for Sony BIONZ X cameras (ILCE-6400, ILCE-6400A, ILCE-6100):
 switches mods on and off, installs Mod Loader v2 and mods to the camera over
 USB or to its SD card, and keeps receipts of every change. Mods live in camera
 RAM; internal firmware partitions are never written.
 .
 Includes a udev rule that lets the signed-in user reach Sony cameras over
 USB without root."
        # Only used when dpkg-shlibdeps cannot work out the libraries the bundle needs.
        FALLBACK_DEPENDS="libc6 (>= 2.35), libgl1, libegl1, libfontconfig1, libxkbcommon-x11-0, libxcb-cursor0, libnss3, libdbus-1-3"
        EXTRA_DEPENDS=""
        RECOMMENDS=""
        ;;
    look-lab)
        ID=bionz-look-lab
        TITLE="BIONZ Look Lab"
        SOURCE="$DIST/BIONZ-Look-Lab-linux-$HOST_ARCH"
        [ -x "$SOURCE/bionz-look-lab" ] || die "$SOURCE/bionz-look-lab is missing; run scripts/build_look_lab_release.sh first"
        ICON_PNG="$ICONS/bionz-look-lab.png"
        APPIMAGE="$DIST/BIONZ-Look-Lab-linux-$AI_ARCH.AppImage"
        SUMMARY="Film-simulation looks and camera mods for Sony BIONZ X cameras"
        LONG=" Desktop studio for .bzlook color presets: open a photo or a Sony ARW, pick
 one of the built-in film simulations, compare it with the stock camera
 rendering, and export it as a Mod Loader v2 camera mod (.mod) for the
 ILCE-6400 or ILCE-6100. Nothing here talks to the camera; files are written
 to the folder you choose."
        FALLBACK_DEPENDS="libc6 (>= 2.35), libgcc-s1, libgtk-3-0"
        # The window libraries are loaded at start-up (dlopen), so dpkg-shlibdeps cannot see them.
        EXTRA_DEPENDS="libgl1, libegl1, libxkbcommon0, libx11-6, libxcursor1, libxi6, libxrandr2, libwayland-client0"
        RECOMMENDS="libvulkan1"
        ;;
    *) die "--app must be mod-manager or look-lab, got '$APP'" ;;
esac
[ -f "$ICON_PNG" ] || die "$ICON_PNG is missing; run installer/icons/make_icons.py"
ICON_SIZE=$(file -b "$ICON_PNG" | sed -n 's/.* \([0-9]*\) x \([0-9]*\).*/\1x\2/p')
[ -n "$ICON_SIZE" ] || die "cannot read the size of $ICON_PNG"
DEB="$DIST/${ID}_${DEB_VERSION}_${DEB_ARCH}.deb"
WORK="$REPO_ROOT/build/linux-package/$ID"
rm -rf "$WORK"
mkdir -p "$WORK"

# install_payload ROOT: lays the app out under ROOT the way both package types use it.
#   mod-manager: ROOT/<libdir>/ = the PyInstaller folder, ROOT/usr/bin/bionzx-mod-manager = launcher
#   look-lab:    ROOT/usr/bin/bionz-look-lab = the binary
install_payload() {
    local root="$1" libdir="$2"
    mkdir -p "$root/usr/bin" "$root/usr/share/applications" \
        "$root/usr/share/icons/hicolor/$ICON_SIZE/apps" "$root/usr/share/doc/$ID"
    if [ "$APP" = mod-manager ]; then
        mkdir -p "$root/$libdir"
        cp -a "$SOURCE/." "$root/$libdir/"
        install -m 0755 "$HERE/bionzx-mod-manager.sh" "$root/usr/bin/$ID"
    else
        install -m 0755 "$SOURCE/bionz-look-lab" "$root/usr/bin/$ID"
        [ -f "$SOURCE/README.txt" ] && install -m 0644 "$SOURCE/README.txt" "$root/usr/share/doc/$ID/README.txt"
    fi
    install -m 0644 "$HERE/$ID.desktop" "$root/usr/share/applications/$ID.desktop"
    install -m 0644 "$ICON_PNG" "$root/usr/share/icons/hicolor/$ICON_SIZE/apps/$ID.png"
    {
        echo "$TITLE, packaged from $HOMEPAGE"
        echo
        cat "$REPO_ROOT/LICENSE"
    } >"$root/usr/share/doc/$ID/copyright"
    chmod 0644 "$root/usr/share/doc/$ID/copyright"
}

# ------------------------------------------------------------------ AppImage
echo "[1/2] AppImage: $(basename "$APPIMAGE")"
APPDIR="$WORK/AppDir"
install_payload "$APPDIR" "usr/lib/$ID"
if [ "$APP" = mod-manager ]; then
    install -m 0755 "$HERE/bionzx-mod-manager.sh" "$APPDIR/AppRun"
    mkdir -p "$APPDIR/usr/share/$ID"
    install -m 0644 "$HERE/60-bionzx-sony-camera.rules" "$APPDIR/usr/share/$ID/60-bionzx-sony-camera.rules"
else
    cat >"$APPDIR/AppRun" <<EOF
#!/bin/sh
# AppRun for $TITLE: the binary is self-contained apart from the system window/GL libraries.
HERE=\$(dirname "\$(readlink -f "\$0")")
exec "\${APPDIR:-\$HERE}/usr/bin/$ID" "\$@"
EOF
    chmod 0755 "$APPDIR/AppRun"
fi
cp "$APPDIR/usr/share/applications/$ID.desktop" "$APPDIR/$ID.desktop"
cp "$ICON_PNG" "$APPDIR/$ID.png"
ln -sf "$ID.png" "$APPDIR/.DirIcon"

TOOL="${APPIMAGETOOL:-}"
if [ -z "$TOOL" ]; then
    TOOL="$REPO_ROOT/build/tools/appimagetool-$AI_ARCH.AppImage"
    if [ ! -x "$TOOL" ]; then
        command -v curl >/dev/null || die "curl is needed to download appimagetool (or set APPIMAGETOOL)"
        mkdir -p "$(dirname "$TOOL")"
        curl -fsSL --retry 3 -o "$TOOL.part" \
            "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-$AI_ARCH.AppImage"
        chmod 0755 "$TOOL.part"
        mv "$TOOL.part" "$TOOL"
    fi
fi
rm -f "$APPIMAGE"
# APPIMAGE_EXTRACT_AND_RUN: appimagetool is itself an AppImage and containers have no FUSE.
ARCH="$AI_ARCH" APPIMAGE_EXTRACT_AND_RUN=1 "$TOOL" --no-appstream "$APPDIR" "$APPIMAGE"
[ -x "$APPIMAGE" ] || die "appimagetool did not write $APPIMAGE"

# ------------------------------------------------------------------ .deb
echo "[2/2] Debian package: $(basename "$DEB")"
PKG="$WORK/deb"
if [ "$APP" = mod-manager ]; then
    install_payload "$PKG" "opt/$ID"
    # The launcher finds /opt/bionzx-mod-manager/BionzX-Mod-Manager.
    mkdir -p "$PKG/usr/lib/udev/rules.d"
    install -m 0644 "$HERE/60-bionzx-sony-camera.rules" "$PKG/usr/lib/udev/rules.d/60-bionzx-sony-camera.rules"
else
    install_payload "$PKG" ""
fi

# Depends: let dpkg-shlibdeps read every ELF file. Libraries the bundle carries itself are
# "private" (-l), so only system libraries become dependencies.
SHLIB="$WORK/shlibdeps"
mkdir -p "$SHLIB/debian"
printf 'Source: %s\n\nPackage: %s\nArchitecture: any\n' "$ID" "$ID" >"$SHLIB/debian/control"
ELF_LIST="$WORK/elf-files.txt"
LIB_DIRS="$WORK/lib-dirs.txt"
find "$PKG" -type f ! -path "$PKG/DEBIAN/*" -print0 |
    while IFS= read -r -d '' f; do
        case "$(file -b "$f")" in ELF*) printf '%s\n' "$f" ;; esac
    done >"$ELF_LIST"
find "$PKG" -type f -name '*.so*' -printf '%h\n' | sort -u >"$LIB_DIRS"
[ -s "$ELF_LIST" ] || die "no ELF files found under $PKG"
LIB_ARGS=()
while IFS= read -r d; do LIB_ARGS+=("-l$d"); done <"$LIB_DIRS"
ELF_ARGS=()
while IFS= read -r f; do ELF_ARGS+=("$f"); done <"$ELF_LIST"
echo "      dpkg-shlibdeps over ${#ELF_ARGS[@]} ELF files (${#LIB_ARGS[@]} private library folders)"
if SHLIBS=$(cd "$SHLIB" && dpkg-shlibdeps -O --ignore-missing-info "${LIB_ARGS[@]}" "${ELF_ARGS[@]}" 2>"$WORK/shlibdeps.log"); then
    DEPENDS=$(printf '%s\n' "$SHLIBS" | sed -n 's/^shlibs:Depends=//p')
    grep -E 'warning|error' "$WORK/shlibdeps.log" | sort -u | head -n 20 || true
else
    echo "warning: dpkg-shlibdeps failed; using the fallback dependency list. Log:" >&2
    head -n 40 "$WORK/shlibdeps.log" >&2 || true
    DEPENDS=""
fi
[ -n "$DEPENDS" ] || DEPENDS="$FALLBACK_DEPENDS"
[ -n "$EXTRA_DEPENDS" ] && DEPENDS="$DEPENDS, $EXTRA_DEPENDS"
echo "      Depends: $DEPENDS"

mkdir -p "$PKG/DEBIAN"
INSTALLED_KB=$(du -sk --exclude=DEBIAN "$PKG" | cut -f1)
{
    echo "Package: $ID"
    echo "Version: $DEB_VERSION"
    echo "Section: graphics"
    echo "Priority: optional"
    echo "Architecture: $DEB_ARCH"
    echo "Maintainer: $MAINTAINER"
    echo "Installed-Size: $INSTALLED_KB"
    echo "Depends: $DEPENDS"
    [ -n "$RECOMMENDS" ] && echo "Recommends: $RECOMMENDS"
    echo "Homepage: $HOMEPAGE"
    echo "Description: $SUMMARY"
    printf '%s\n' "$LONG"
} >"$PKG/DEBIAN/control"

if [ "$APP" = mod-manager ]; then
    cat >"$PKG/DEBIAN/postinst" <<'EOF'
#!/bin/sh
# Apply the Sony camera udev rule to cameras that are already plugged in.
set -e
if [ "$1" = configure ] && [ -d /run/udev ] && command -v udevadm >/dev/null 2>&1; then
    udevadm control --reload-rules || true
    udevadm trigger --subsystem-match=usb --attr-match=idVendor=054c || true
fi
exit 0
EOF
    cat >"$PKG/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
if { [ "$1" = remove ] || [ "$1" = purge ]; } && [ -d /run/udev ] && command -v udevadm >/dev/null 2>&1; then
    udevadm control --reload-rules || true
fi
exit 0
EOF
    chmod 0755 "$PKG/DEBIAN/postinst" "$PKG/DEBIAN/postrm"
fi

# Containers can run with umask 0000; dpkg-deb refuses group/world-writable control folders.
find "$PKG" -type d -exec chmod 0755 {} +
rm -f "$DEB"
dpkg-deb --root-owner-group -Zxz --build "$PKG" "$DEB" >/dev/null
dpkg-deb --info "$DEB" | sed -n '/Package:/,$p'

sha() { sha256sum "$1" | awk '{print $1}'; }
size_mb() { awk -v b="$(stat -c %s "$1")" 'BEGIN { printf "%.1f", b / 1048576 }'; }
echo
echo "AppImage: $APPIMAGE ($(size_mb "$APPIMAGE") MB)  sha256 $(sha "$APPIMAGE")"
echo "Debian:   $DEB ($(size_mb "$DEB") MB)  sha256 $(sha "$DEB")"
