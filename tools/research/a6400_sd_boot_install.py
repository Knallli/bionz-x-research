"""Prepare SD card (`MLV2.TAR`) and install/uninstall Option B standalone SD auto-boot on ILCE-6400 FW 2.00 (8.2.6.0).

Modes:
  - ``prep-card``: Copy verified ``MLV2.TAR`` to the root of a FAT32/exFAT SD card and verify readback.
  - ``dry-run``: Offline validation of companion binaries, ``MLV2.TAR`` digest pinning, and worker scripts.
  - ``install`` / ``uninstall`` / ``full-install`` / ``full-uninstall``: Closed by default; physical
    ILCE-6400 FW 2.00 (054C:0CA8 -> 054C:0336) Jiritsu deployment requires explicit owner flags and
    a qualified FW 2.00 ``libJit.so`` session. Disposable QEMU ``/setting`` + ``/etc`` overlay
    verification uses ``build_worker_script`` directly without touching any physical camera.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import tarfile

from project_paths import PROJECT_ROOT
from tools.research.a6400a_sd_boot_install import (
    COMPANION_DESTS,
    DISABLE_MARKERS,
    HOOK_NAME,
    MAX_CARD_ARCHIVE,
    MAX_CONTROL_UPLOAD,
    PRELOAD_ENTRY,
    READER_NAME,
    SCRIPT_NAME,
    prep_sd_card,
    sha256_bytes,
)

DEFAULT_SD_BUILD = PROJECT_ROOT / "artifacts" / "tests" / "mlv2-fw200-build-1"
SHIM_CAVE_START = 0x05662000
SHIM_CAVE_END = 0x05663000


def sha1_bytes(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


def validate_sd_build(build_dir: Path, *, allow_arrivederci: bool = False) -> dict[str, object]:
    """Validate an ILCE-6400 FW 2.00 (8.2.6.0) Option B build directory and its pinned archive digest."""
    build_dir = build_dir.resolve()
    info = json.loads((build_dir / "build.json").read_text(encoding="utf-8"))
    shim_addr = int(str(info["shim"]["addr"]), 16)
    if not (SHIM_CAVE_START <= shim_addr < SHIM_CAVE_END):
        raise ValueError(
            f"Build at {build_dir} has shim addr {hex(shim_addr)}, "
            f"expected ILCE-6400 FW 2.00 {hex(0x05662800)} cave"
        )

    hook_path = build_dir / "companion" / HOOK_NAME
    sh_path = build_dir / "companion" / SCRIPT_NAME
    read_path = build_dir / "companion" / READER_NAME
    tar_path = build_dir / "card" / "MLV2.TAR"
    for p in (hook_path, sh_path, read_path, tar_path):
        if not p.is_file():
            raise FileNotFoundError(f"Missing required Option B artifact: {p}")

    hook_bytes = hook_path.read_bytes()
    sh_bytes = sh_path.read_bytes()
    read_bytes = read_path.read_bytes()
    tar_bytes = tar_path.read_bytes()

    for label, blob in ((HOOK_NAME, hook_bytes), (SCRIPT_NAME, sh_bytes), (READER_NAME, read_bytes)):
        if not (0 < len(blob) <= MAX_CONTROL_UPLOAD):
            raise ValueError(
                f"{label} is {len(blob)} bytes; must be 1..{MAX_CONTROL_UPLOAD} bytes for single-packet Jiritsu upload"
            )
    if hook_bytes[:4] != b"\x7fELF" or read_bytes[:4] != b"\x7fELF":
        raise ValueError("Companion hook/reader binaries must be valid ARM ELF files")
    if not (0 < len(tar_bytes) <= MAX_CARD_ARCHIVE):
        raise ValueError(f"MLV2.TAR size {len(tar_bytes)} exceeds 1 MiB card_read limit")

    tar_sha = sha256_bytes(tar_bytes)
    tar_sha1 = sha1_bytes(tar_bytes)
    sh_text = sh_bytes.decode("ascii")
    m = re.search(r"^set -- ([0-9a-f]{40}|[0-9a-f]{64})$", sh_text, re.M)
    if m is None or m.group(1) not in (tar_sha, tar_sha1):
        raise ValueError("mlv2_sd_boot.sh pinned digest does not match card/MLV2.TAR SHA-256/SHA-1")

    with tarfile.open(tar_path, mode="r:*") as tf:
        names = [m_info.name for m_info in tf.getmembers()]
    for req_member in ("guard", "mlv2.req", "core.bin", "MenuTouchFull.mod"):
        if req_member not in names:
            raise ValueError(f"MLV2.TAR is missing required member {req_member!r}")
    if "UsbStreamingTest.mod" in names:
        raise ValueError("QEMU-only UsbStreamingTest.mod must not be bundled in physical MLV2.TAR")
    if not allow_arrivederci and "Arrivederci.mod" in names:
        raise ValueError(
            "Arrivederci.mod must not be bundled in default physical MLV2.TAR "
            "(color matrix persists in Backup.bin if powered off while ON; pass --allow-arrivederci to override)"
        )

    return {
        "build_dir": str(build_dir),
        "target": "ilce_6400",
        "firmware_version": "2.00 (8.2.6.0)",
        "shim_addr": hex(shim_addr),
        "tar_path": str(tar_path),
        "tar_bytes": len(tar_bytes),
        "tar_sha256": tar_sha,
        "tar_sha1": tar_sha1,
        "tar_members": names,
        "companions": {
            "hook": {"name": HOOK_NAME, "path": str(hook_path), "bytes": len(hook_bytes), "sha256": sha256_bytes(hook_bytes), "sha1": sha1_bytes(hook_bytes)},
            "sh": {"name": SCRIPT_NAME, "path": str(sh_path), "bytes": len(sh_bytes), "sha256": sha256_bytes(sh_bytes), "sha1": sha1_bytes(sh_bytes)},
            "read": {"name": READER_NAME, "path": str(read_path), "bytes": len(read_bytes), "sha256": sha256_bytes(read_bytes), "sha1": sha1_bytes(read_bytes)},
        },
    }


def build_worker_script(
    *,
    mode: str,
    nonce: str,
    companions: dict[str, dict[str, object]] | None = None,
) -> bytes:
    """Build the bounded `/bin/sh` worker for ILCE-6400 FW 2.00 install/uninstall."""
    if re.fullmatch(r"[0-9a-f]{32}", nonce) is None:
        raise ValueError("Worker nonce must be 32 lowercase hex characters")
    if mode not in ("install", "uninstall"):
        raise ValueError(f"Unsupported worker mode: {mode!r}")

    done_path = f"/tmp/jiritsu/sdboot_{nonce}.done"
    common_head = f"""#!/bin/sh
set -u
bb=""
if [ -x /bin/busybox ]; then bb=/bin/busybox
elif command -v busybox >/dev/null 2>&1; then bb=busybox
fi
run_bb() {{ if [ -n "$bb" ]; then "$bb" "$@"; else "$@"; fi; }}
OUT_LOG="${{MLV2_TEST_OUT_LOG:-/tmp/jiritsu/out.txt}}"
exec >"$OUT_LOG" 2>&1
echo "__A6400_WORKER_LOG__:{nonce}"
SETTING_ROOT="${{MLV2_TEST_SETTING_ROOT:-/setting}}"
ETC_ROOT="${{MLV2_TEST_ETC_ROOT:-/etc}}"
STAGE_DIR="${{MLV2_TEST_STAGE_DIR:-/tmp/jiritsu}}"
DONE_FILE="${{MLV2_TEST_DONE_FILE:-{done_path}}}"

fail() {{
    echo "__A6400_SDBOOT_ERROR__:$1"
    echo "__A6400_SDBOOT_FAIL__:{nonce}:$1" >"$DONE_FILE.tmp"
    run_bb mv -f "$DONE_FILE.tmp" "$DONE_FILE"
    exit 1
}}

if [ -z "${{MLV2_TEST_SKIP_MOUNT_CHECK:-}}" ]; then
    run_bb grep -q ' /setting vfat rw[, ]' /proc/mounts || fail "setting_not_mounted_rw"
    run_bb grep -q ' /etc vfat rw[, ]' /proc/mounts || fail "etc_not_mounted_rw"
fi
[ -f "$SETTING_ROOT/Backup.bin" ] || fail "setting_backup_bin_missing"
[ -f "$ETC_ROOT/toprc" ] || fail "etc_toprc_missing"
"""
    if mode == "install":
        if companions is None:
            raise ValueError("install script requires validated companion metadata")
        h_sha = companions["hook"].get("sha1") or companions["hook"]["sha256"]
        s_sha = companions["sh"].get("sha1") or companions["sh"]["sha256"]
        r_sha = companions["read"].get("sha1") or companions["read"]["sha256"]
        body = f"""
verify_digest() {{
    expected=$1; path=$2
    if [ "${{#expected}}" -eq 40 ]; then
        actual=$(run_bb sha1sum "$path" 2>/dev/null | run_bb cut -d' ' -f1) || return 1
    else
        actual=$(run_bb sha256sum "$path" 2>/dev/null | run_bb cut -d' ' -f1) || return 1
    fi
    [ "$actual" = "$expected" ]
}}
stage_hook="$STAGE_DIR/sdboot_{nonce}_hook"
stage_sh="$STAGE_DIR/sdboot_{nonce}_sh"
stage_read="$STAGE_DIR/sdboot_{nonce}_read"

verify_digest '{h_sha}' "$stage_hook" || fail "stage_hook_sha"
verify_digest '{s_sha}' "$stage_sh" || fail "stage_sh_sha"
verify_digest '{r_sha}' "$stage_read" || fail "stage_read_sha"

install_one() {{
    src=$1; dst=$2; expected=$3
    run_bb cp -f "$src" "$dst.new" || fail "cp_failed_$dst"
    run_bb chmod 755 "$dst.new" || fail "chmod_failed_$dst"
    verify_digest "$expected" "$dst.new" || fail "verify_new_$dst"
    run_bb mv -f "$dst.new" "$dst" || fail "mv_failed_$dst"
    verify_digest "$expected" "$dst" || fail "verify_final_$dst"
}}

install_one "$stage_hook" "$SETTING_ROOT/{HOOK_NAME}" '{h_sha}'
install_one "$stage_sh" "$SETTING_ROOT/{SCRIPT_NAME}" '{s_sha}'
install_one "$stage_read" "$SETTING_ROOT/{READER_NAME}" '{r_sha}'
run_bb rm -f "$SETTING_ROOT/disable_sd_boot"

preload="$ETC_ROOT/ld.so.preload"
if [ -f "$preload" ] && [ ! -f "$ETC_ROOT/ld.so.preload.stock_bak" ]; then
    run_bb cp -f "$preload" "$ETC_ROOT/ld.so.preload.stock_bak" || fail "backup_preload_failed"
fi
: > "$preload.new" || fail "create_preload_failed"
if [ -f "$preload" ]; then
    while IFS= read -r line || [ -n "$line" ]; do
        [ -n "$line" ] || continue
        [ "$line" = "{PRELOAD_ENTRY}" ] && continue
        echo "$line" >> "$preload.new" || fail "append_preload_failed"
    done < "$preload"
fi
echo "{PRELOAD_ENTRY}" >> "$preload.new" || fail "write_preload_entry_failed"
run_bb mv -f "$preload.new" "$preload" || fail "mv_preload_failed"
run_bb grep -q '^{PRELOAD_ENTRY}$' "$preload" || fail "verify_preload_failed"
run_bb sync
echo "__A6400_SDBOOT_DONE__:{nonce}:INSTALLED" > "$DONE_FILE.tmp"
run_bb mv -f "$DONE_FILE.tmp" "$DONE_FILE"
"""
    else:
        body = f"""
run_bb rm -f "$SETTING_ROOT/{HOOK_NAME}" "$SETTING_ROOT/{SCRIPT_NAME}" \\
    "$SETTING_ROOT/{READER_NAME}" "$SETTING_ROOT/disable_sd_boot" \\
    "$SETTING_ROOT/{HOOK_NAME}.new" "$SETTING_ROOT/{SCRIPT_NAME}.new" "$SETTING_ROOT/{READER_NAME}.new"

preload="$ETC_ROOT/ld.so.preload"
if [ -f "$preload" ]; then
    : > "$preload.new" || fail "create_preload_uninstall_failed"
    kept=0
    while IFS= read -r line || [ -n "$line" ]; do
        [ -n "$line" ] || continue
        [ "$line" = "{PRELOAD_ENTRY}" ] && continue
        echo "$line" >> "$preload.new" || fail "keep_preload_line_failed"
        kept=$((kept + 1))
    done < "$preload"
    if [ "$kept" -eq 0 ]; then
        run_bb rm -f "$preload.new" "$preload" "$ETC_ROOT/ld.so.preload.stock_bak" || fail "rm_empty_preload_failed"
    else
        run_bb mv -f "$preload.new" "$preload" || fail "mv_kept_preload_failed"
    fi
fi
[ ! -e "$SETTING_ROOT/{HOOK_NAME}" ] || fail "hook_still_present"
[ ! -e "$SETTING_ROOT/{SCRIPT_NAME}" ] || fail "script_still_present"
[ ! -e "$SETTING_ROOT/{READER_NAME}" ] || fail "reader_still_present"
run_bb sync
echo "__A6400_SDBOOT_DONE__:{nonce}:UNINSTALLED" > "$DONE_FILE.tmp"
run_bb mv -f "$DONE_FILE.tmp" "$DONE_FILE"
"""
    encoded = (common_head + body).encode("ascii")
    if len(encoded) > MAX_CONTROL_UPLOAD:
        raise ValueError("Generated worker script exceeds single-packet Jiritsu limit")
    return encoded


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode",
        required=True,
        choices=("prep-card", "dry-run", "install", "uninstall", "full-install", "full-uninstall"),
    )
    parser.add_argument("--build", type=Path, default=DEFAULT_SD_BUILD)
    parser.add_argument("--sd-root", type=Path, help="Mounted SD card root directory for prep-card")
    parser.add_argument("--clear-disable-markers", action="store_true")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--identity-receipt", type=Path)
    parser.add_argument("--loader-manifest", type=Path)
    parser.add_argument("--owner-authorized-sd-boot", action="store_true")
    parser.add_argument("--confirm-firmware-200", action="store_true")
    parser.add_argument("--permit-control-pipe", action="store_true")
    parser.add_argument(
        "--allow-arrivederci",
        action="store_true",
        help="Allow MLV2.TAR builds that explicitly opted in to bundling Arrivederci.mod.",
    )
    args = parser.parse_args(argv)

    if args.mode == "prep-card":
        if args.sd_root is None:
            parser.error("--mode prep-card requires --sd-root")
        build_info = validate_sd_build(args.build, allow_arrivederci=args.allow_arrivederci)
        res = prep_sd_card(args.sd_root, build_info, clear_disable_markers=args.clear_disable_markers)
        print(json.dumps(res, indent=2))
        return 0

    if args.mode == "dry-run":
        if args.output_dir is None:
            parser.error("--mode dry-run requires --output-dir under artifacts/")
        out = args.output_dir.resolve()
        if not out.is_relative_to(PROJECT_ROOT / "artifacts"):
            raise ValueError("--output-dir must stay under artifacts/")
        out.mkdir(parents=True, exist_ok=False)
        build_info = validate_sd_build(args.build, allow_arrivederci=args.allow_arrivederci)
        nonce = "0" * 32
        inst_sh = build_worker_script(mode="install", nonce=nonce, companions=build_info["companions"])
        uninst_sh = build_worker_script(mode="uninstall", nonce=nonce)
        (out / "install_worker.sh").write_bytes(inst_sh)
        (out / "uninstall_worker.sh").write_bytes(uninst_sh)
        manifest = {
            "status": "dry_run_verified",
            "usb_contacted": False,
            "sd_build": build_info,
            "install_script_bytes": len(inst_sh),
            "install_script_sha256": sha256_bytes(inst_sh),
            "uninstall_script_bytes": len(uninst_sh),
            "uninstall_script_sha256": sha256_bytes(uninst_sh),
        }
        (out / "dry-run-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(manifest, indent=2))
        return 0

    if not (args.owner_authorized_sd_boot and args.confirm_firmware_200 and args.permit_control_pipe):
        print(
            f"{args.mode}: Camera entry is closed by default. Explicit --owner-authorized-sd-boot, "
            "--confirm-firmware-200, and --permit-control-pipe are required.",
            file=sys.stderr,
        )
        return 2

    print(
        f"{args.mode}: ILCE-6400 FW 2.00 (054C:0CA8 -> 054C:0336) physical Jiritsu deployment is not yet "
        "qualified in this standalone module; use --mode dry-run / prep-card or QEMU overlay testing.",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
