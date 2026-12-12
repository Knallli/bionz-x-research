#!/bin/sh
# Starts the BIONZ X Mod Manager. The same file is the AppImage's AppRun, its usr/bin entry, and
# /usr/bin/bionzx-mod-manager in the .deb (which installs the app in /opt/bionzx-mod-manager).
set -e

APP=""
HERE=$(dirname "$(readlink -f "$0")")
for cand in \
    "${APPDIR:-/nonexistent}/usr/lib/bionzx-mod-manager/BionzX-Mod-Manager" \
    "$HERE/usr/lib/bionzx-mod-manager/BionzX-Mod-Manager" \
    "$HERE/../lib/bionzx-mod-manager/BionzX-Mod-Manager" \
    /opt/bionzx-mod-manager/BionzX-Mod-Manager; do
    if [ -x "$cand" ]; then
        APP=$cand
        break
    fi
done
if [ -z "$APP" ]; then
    echo "bionzx-mod-manager: the BionzX-Mod-Manager executable was not found" >&2
    exit 1
fi

# The window is Qt WebEngine (Chromium). Its sandbox needs unprivileged user namespaces, which
# some systems block (Ubuntu 23.10+ AppArmor policy, hardened kernels), and Chromium refuses to
# run sandboxed as root. In those cases the window would stay blank, so turn the sandbox off
# there only. The window shows nothing but the app's own bundled pages. Set
# QTWEBENGINE_DISABLE_SANDBOX yourself to override this check.
if [ -z "${QTWEBENGINE_DISABLE_SANDBOX:-}" ]; then
    no_userns=0
    [ "$(id -u)" = 0 ] && no_userns=1
    [ "$(cat /proc/sys/kernel/apparmor_restrict_unprivileged_userns 2>/dev/null || echo 0)" = 1 ] && no_userns=1
    [ "$(cat /proc/sys/kernel/unprivileged_userns_clone 2>/dev/null || echo 1)" = 0 ] && no_userns=1
    [ "$(cat /proc/sys/user/max_user_namespaces 2>/dev/null || echo 1)" = 0 ] && no_userns=1
    if [ "$no_userns" = 1 ]; then
        export QTWEBENGINE_DISABLE_SANDBOX=1
    fi
fi

exec "$APP" "$@"
