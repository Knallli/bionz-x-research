#!/usr/bin/env bash
# Print the package versions as KEY=VALUE lines; CI appends them to $GITHUB_ENV.
#
#   MOD_MANAGER_VERSION      newest mod-manager-vX.Y.Z tag in origin, the upstream repository
#                            (UPSTREAM_URL) or the local tags, else 0.0.0
#   LOOK_LAB_VERSION         [workspace.package] version in apps/isp-studio/Cargo.toml
#   BUILD_ID                 git<commit date YYYYMMDD>.<8-char commit>
#   MOD_MANAGER_DEB_VERSION  <version>+<BUILD_ID>, or <version> when HEAD carries that release tag
#   LOOK_LAB_DEB_VERSION     the same for BIONZ Look Lab
#   ANDROID_VERSION          version: in apps/android/bionz_look_lab/pubspec.yaml (name+build)
#
# A value already exported (for example MOD_MANAGER_VERSION=0.2.0) is kept.
# Bash 3.2 compatible (macOS).
set -euo pipefail
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
# Release tags live upstream; a fork or mirror may not carry them (and pushing them to one would
# start the tag-triggered release workflows there), so the upstream repository is asked as well.
UPSTREAM_URL="${UPSTREAM_URL:-https://github.com/ivica00/bionz-x-research.git}"

# newest_tag_version PREFIX: highest X.Y.Z among PREFIX<X.Y.Z> tags.
newest_tag_version() {
    local prefix=$1 found remote
    found=$(
        {
            for remote in origin "$UPSTREAM_URL"; do
                git ls-remote --tags --refs "$remote" "refs/tags/${prefix}*" 2>/dev/null | awk '{print $2}' | sed 's#^refs/tags/##' || true
            done
            git tag --list "${prefix}*" 2>/dev/null || true
        } | sed -n "s/^${prefix}\([0-9][0-9]*\.[0-9][0-9]*\.[0-9][0-9]*\)$/\1/p" |
            sort -t. -k1,1n -k2,2n -k3,3n | tail -n 1
    )
    echo "${found:-0.0.0}"
}

# deb_version APP_VERSION TAG: plain version on the release commit, otherwise a post-release build.
deb_version() {
    if git tag --points-at HEAD 2>/dev/null | grep -qx "$2"; then
        echo "$1"
    else
        echo "$1+$BUILD_ID"
    fi
}

MOD_MANAGER_VERSION="${MOD_MANAGER_VERSION:-$(newest_tag_version mod-manager-v)}"
LOOK_LAB_VERSION="${LOOK_LAB_VERSION:-$(awk '
    /^\[workspace\.package\]/ { inside = 1; next }
    /^\[/ { inside = 0 }
    inside && /^version[ \t]*=/ { gsub(/^version[ \t]*=[ \t]*"|".*$/, ""); print; exit }
' apps/isp-studio/Cargo.toml)}"
[ -n "$LOOK_LAB_VERSION" ] || { echo "error: no [workspace.package] version in apps/isp-studio/Cargo.toml" >&2; exit 1; }
BUILD_ID="${BUILD_ID:-git$(git show -s --format=%cd --date=format:%Y%m%d HEAD).$(git rev-parse --short=8 HEAD)}"
MOD_MANAGER_DEB_VERSION="${MOD_MANAGER_DEB_VERSION:-$(deb_version "$MOD_MANAGER_VERSION" "mod-manager-v$MOD_MANAGER_VERSION")}"
LOOK_LAB_DEB_VERSION="${LOOK_LAB_DEB_VERSION:-$(deb_version "$LOOK_LAB_VERSION" "look-lab-v$LOOK_LAB_VERSION")}"
ANDROID_VERSION="${ANDROID_VERSION:-$(sed -n 's/^version:[ \t]*//p' apps/android/bionz_look_lab/pubspec.yaml | head -n 1)}"

for key in MOD_MANAGER_VERSION LOOK_LAB_VERSION BUILD_ID MOD_MANAGER_DEB_VERSION LOOK_LAB_DEB_VERSION ANDROID_VERSION; do
    eval "printf '%s=%s\n' \"\$key\" \"\$$key\""
done
