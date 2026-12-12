#!/usr/bin/env bash
# Put a built desktop app into a macOS .app and a compressed DMG.
#
#   installer/macos/package_dmg.sh --app mod-manager --version 0.1.0
#       Uses "dist/BIONZ X Mod Manager.app" (scripts/build_mod_manager_exe.sh writes it) and writes
#       dist/BionzX-Mod-Manager-macos-<arch>.dmg: universal after build_mod_manager_exe.sh
#       --universal2, else x64 or arm64 (the build host's CPU).
#   A universal app is refused if any Mach-O file in it lacks the x86_64 or the arm64 slice.
#   installer/macos/package_dmg.sh --app look-lab --version 0.1.0 --binary PATH [--binary PATH]
#       Builds "BIONZ Look Lab.app" around bionz-look-lab. Two binaries (x86_64 + arm64) are
#       merged with lipo into one universal binary. Writes dist/BIONZ-Look-Lab-macos-<arch>.dmg
#       (<arch> = universal, x64 or arm64).
#
# The apps are ad-hoc signed, not notarized: the first launch needs right-click > Open, or
#   xattr -dr com.apple.quarantine "/Applications/<App>.app"
set -euo pipefail
umask 022

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_ROOT="$(cd "$HERE/../.." && pwd -P)"
DIST="$REPO_ROOT/dist"
ICONS="$REPO_ROOT/installer/icons"

die() {
    echo "error: $*" >&2
    exit 1
}

APP=""
VERSION=""
BINARIES=()
while [ $# -gt 0 ]; do
    case "$1" in
        --app) APP="${2:?--app needs a value}"; shift 2 ;;
        --version) VERSION="${2:?--version needs a value}"; shift 2 ;;
        --binary) BINARIES+=("${2:?--binary needs a value}"); shift 2 ;;
        -h | --help) sed -n '2,15p' "$0"; exit 0 ;;
        *) die "unknown argument: $1" ;;
    esac
done
[ "$(uname -s)" = Darwin ] || die "run this on macOS"
printf '%s' "$VERSION" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || die "--version must look like 1.2.3, got '$VERSION'"

# arch_label BINARY: universal, x64 or arm64 from the slices lipo reports.
arch_label() {
    local archs
    archs=$(lipo -archs "$1")
    case "$archs" in
        *x86_64*arm64* | *arm64*x86_64*) echo universal ;;
        *x86_64*) echo x64 ;;
        *arm64*) echo arm64 ;;
        *) die "unexpected architectures in $1: $archs" ;;
    esac
}

WORK="$REPO_ROOT/build/macos-package/$APP"
rm -rf "$WORK"
mkdir -p "$WORK" "$DIST"

case "$APP" in
    mod-manager)
        TITLE="BIONZ X Mod Manager"
        BUNDLE="$DIST/$TITLE.app"
        EXE="$BUNDLE/Contents/MacOS/BionzX-Mod-Manager"
        [ -x "$EXE" ] || die "$BUNDLE is missing; run scripts/build_mod_manager_exe.sh on this Mac first"
        [ "${#BINARIES[@]}" = 0 ] || die "--binary is only for --app look-lab"
        ARCH=$(arch_label "$EXE")
        DMG="$DIST/BionzX-Mod-Manager-macos-$ARCH.dmg"
        NOTES="USB: unmount the camera's SD card in Finder before a service-mode step, so macOS releases
the camera's mass-storage device. Settings, receipts and logs are kept in
~/Library/Application Support/BionzXModManager."
        # PyInstaller signs the bundle ad hoc; sign again only if that signature does not verify.
        if ! codesign --verify --deep --strict "$BUNDLE" 2>/dev/null; then
            echo "Re-signing $TITLE.app ad hoc (PyInstaller's signature did not verify)"
            codesign --force --deep --sign - "$BUNDLE"
        fi
        ;;
    look-lab)
        TITLE="BIONZ Look Lab"
        [ "${#BINARIES[@]}" -ge 1 ] && [ "${#BINARIES[@]}" -le 2 ] || die "--app look-lab needs one or two --binary"
        BUNDLE="$WORK/$TITLE.app"
        mkdir -p "$BUNDLE/Contents/MacOS" "$BUNDLE/Contents/Resources"
        EXE="$BUNDLE/Contents/MacOS/bionz-look-lab"
        if [ "${#BINARIES[@]}" = 2 ]; then
            lipo -create -output "$EXE" "${BINARIES[0]}" "${BINARIES[1]}"
        else
            cp "${BINARIES[0]}" "$EXE"
        fi
        chmod 0755 "$EXE"
        ARCH=$(arch_label "$EXE")
        DMG="$DIST/BIONZ-Look-Lab-macos-$ARCH.dmg"
        cp "$ICONS/bionz-look-lab.icns" "$BUNDLE/Contents/Resources/bionz-look-lab.icns"
        printf 'APPL????' >"$BUNDLE/Contents/PkgInfo"
        cat >"$BUNDLE/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleDevelopmentRegion</key><string>en</string>
    <key>CFBundleExecutable</key><string>bionz-look-lab</string>
    <key>CFBundleIconFile</key><string>bionz-look-lab</string>
    <key>CFBundleIdentifier</key><string>io.github.ivica00.bionz.looklab</string>
    <key>CFBundleInfoDictionaryVersion</key><string>6.0</string>
    <key>CFBundleName</key><string>$TITLE</string>
    <key>CFBundleDisplayName</key><string>$TITLE</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleShortVersionString</key><string>$VERSION</string>
    <key>CFBundleVersion</key><string>$VERSION</string>
    <key>LSApplicationCategoryType</key><string>public.app-category.photography</string>
    <key>LSMinimumSystemVersion</key><string>11.0</string>
    <key>NSHighResolutionCapable</key><true/>
    <key>NSRemovableVolumesUsageDescription</key><string>BIONZ Look Lab writes the camera mods you export to the SD card you choose.</string>
</dict>
</plist>
EOF
        plutil -lint "$BUNDLE/Contents/Info.plist" >/dev/null
        README_SRC=$(ls "$DIST"/BIONZ-Look-Lab-macos-*/README.txt 2>/dev/null | head -n 1 || true)
        [ -n "$README_SRC" ] && cp "$README_SRC" "$BUNDLE/Contents/Resources/README.txt"
        codesign --force --sign - "$BUNDLE"
        NOTES="Open photos or Sony ARW files with Cmd+O or drag them onto the window. The camera mods you
export are written to the folder you choose (for example <SD card>/mods)."
        ;;
    *) die "--app must be mod-manager or look-lab, got '$APP'" ;;
esac
codesign --verify --deep --strict --verbose=1 "$BUNDLE"
echo "Architectures: $(lipo -archs "$EXE")"
if [ "$ARCH" = universal ]; then
    # One single-slice library would crash the app on the other kind of Mac only.
    checked=0
    thin=0
    while IFS= read -r -d '' file; do
        archs=$(lipo -archs "$file" 2>/dev/null) || continue # not a Mach-O file
        checked=$((checked + 1))
        if [[ " $archs " != *" x86_64 "* || " $archs " != *" arm64 "* ]]; then
            echo "missing a slice (has: $archs): ${file#"$BUNDLE"/}" >&2
            thin=$((thin + 1))
        fi
    done < <(find "$BUNDLE" -type f -print0)
    [ "$thin" = 0 ] || die "$thin of $checked Mach-O files in $TITLE.app lack the x86_64 or the arm64 slice"
    echo "All $checked Mach-O files have x86_64 and arm64 slices"
fi

STAGE="$WORK/dmg"
rm -rf "$STAGE"
mkdir -p "$STAGE"
ditto "$BUNDLE" "$STAGE/$TITLE.app"
ln -s /Applications "$STAGE/Applications"
cat >"$STAGE/READ ME FIRST.txt" <<EOF
$TITLE $VERSION for macOS ($ARCH)
$(printf '%*s' $((${#TITLE} + ${#VERSION} + ${#ARCH} + 14)) '' | tr ' ' '=')

1. Drag "$TITLE" onto Applications.
2. The app is not notarized by Apple. On the first start, right-click (Control-click) it in
   Applications and choose Open, then Open again. If macOS still refuses, run once in Terminal:
       xattr -dr com.apple.quarantine "/Applications/$TITLE.app"

$NOTES

Project: https://github.com/ivica00/bionz-x-research
EOF

rm -f "$DMG"
for attempt in 1 2 3; do
    if hdiutil create -volname "$TITLE" -srcfolder "$STAGE" -fs HFS+ -format UDZO -ov "$DMG" >/dev/null; then
        break
    fi
    [ "$attempt" = 3 ] && die "hdiutil create failed three times"
    echo "hdiutil create failed (attempt $attempt); retrying in 5 s"
    sleep 5
done
hdiutil verify "$DMG" >/dev/null

SHA=$(shasum -a 256 "$DMG" | awk '{print $1}')
SIZE=$(awk -v b="$(stat -f %z "$DMG")" 'BEGIN { printf "%.1f", b / 1048576 }')
echo
echo "App: $BUNDLE"
echo "DMG: $DMG ($SIZE MB)  sha256 $SHA"
