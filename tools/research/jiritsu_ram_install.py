"""Fail-closed host installer for Senser/Jiritsu USB-chunk RAM launch (ILCE-7C 2.03, ILCE-7M3 4.04).

ILCE-7RM4A 1.13 uses the SD-card route (card_route=True): the dlopened libJit.so reads MLV2.TAR from
the card, so stage 2 uploads only the ~25 KiB card-reading libJit.so and pushes no USB chunks. Its
Jiritsu command codes, cmd_mask (0x4000) and the /tmp/jmode gate are confirmed by static disassembly
(E0897/E0898), its USB PIDs are known (MSC 0x0D9D, service 0x0336), and the on-camera effect
(constructor -> launcher -> A7RM4A_RAM_INSTALLED, zero persistent writes) is QEMU-validated (E0896,
re-confirmed with the upload-ready libJit.so in E0899). What remains hardware-only and is NOT verified
off-camera: the Senser service-auth LEVEL that permits @JIRITSU_MODE/MOUNT on a real 7RM4A (E0898),
and the USB SET_FILE2 wire transport (QEMU has no Senser device). Use --probe first: it enters service
mode and sends JIRITSU_MOUNT only (no upload, no dlopen) to check whether this body's auth level
permits the Jiritsu layer, failing closed if not.

Implements the E0846 / E0811 USB-chunked ``MLV2.TAR`` RAM-only install protocol:
  * Per-body chunk size table (default 16,000 B across ILCE-7C 2.03 and ILCE-7M3 4.04; hard cap 64 KiB < 93 KiB per E0846).
  * Fresh child-process libusb context after MSC -> 054C:0336 re-enumeration (native WinUSB).
  * 5 s quiet wait after ``usb_ready`` before ``auth.stop()`` (prevents guard freeze race, E0846).
  * Optional ``--poll-receipt`` mode using ``GET_FILE2`` (``../../tmp_bt/mlv2/receipt``) to confirm
    ``A7M3_RAM_USB_DONE`` or surface a launcher refusal immediately instead of waiting blind.

Default mode is ``--check`` (offline preflight only; never touches USB). Pass ``--run`` with
explicit user go-ahead to execute against a physical camera.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import time
from typing import Any

SONY_VID = 0x054C
JIRITSU_CATEGORY = 0x1001
JIRITSU_MOUNT = 0x0002
JIRITSU_GET_FILE = 0x0008
JIRITSU_SET_FILE_PATH = 0x000F
JIRITSU_SET_FILE2 = 0x0010
JIRITSU_GET_FILE2 = 0x0011
JIRITSU_FILE_DELETE2 = 0x0012

# USB-chunk launcher markers (ILCE-7C / ILCE-7M3); kept as the module defaults for back-compat.
TERMINAL_OK_MARKERS = ("A7M3_RAM_USB_DONE",)
TERMINAL_ERR_MARKERS = (
    "A7M3_RAM_LOW_MEM",
    "A7M3_RAM_REFUSED",
    "A7M3_RAM_NOT_READY",
    "A7M3_RAM_USB_TIMEOUT",
    "A7M3_RAM_BAD_MEMBER",
    "A7M3_RAM_GUARD_REFUSED",
    "A7M3_RAM_VERIFY_FAILED",
    "A7M3_RAM_PERSISTENT_CHANGED",
    "A7M3_RAM_LOCKED",
)

# SD-card launcher markers (ILCE-7RM4A ram_launch_ilce7rm4a.sh; success = A7RM4A_RAM_INSTALLED).
A7RM4A_OK_MARKERS = ("A7RM4A_RAM_INSTALLED",)
A7RM4A_ERR_MARKERS = (
    "A7RM4A_RAM_REFUSED",
    "A7RM4A_RAM_NOT_READY",
    "A7RM4A_RAM_BAD_MEMBER",
    "A7RM4A_RAM_GUARD_REFUSED",
    "A7RM4A_RAM_VERIFY_FAILED",
    "A7RM4A_RAM_PERSISTENT_CHANGED",
    "A7RM4A_RAM_LOCKED",
    "A7RM4A_RAM_PACKAGE_UNAVAILABLE",
)
# Prefixes a launcher receipt may lead with, used to strip any binary preamble before the marker.
_MARKER_PREFIXES = ("A7M3_RAM_", "A7RM4A_RAM_")


@dataclass(frozen=True)
class JiritsuRamTarget:
    target_id: str
    model_name: str
    msc_pid: int
    service_pid: int
    default_chunk_bytes: int
    max_single_packet_bytes: int
    quiet_wait_s: float
    get_file2_parent_traversal_verified: bool
    cmd_mask: int = 0x0000
    receipt_path: str = "../../tmp_bt/mlv2/receipt"
    stage_prefix: str = "../../tmp_bt/mlv2"
    # card_route=True: MLV2.TAR is read from the SD card by the dlopened libJit.so, so stage 2
    # uploads ONLY libJit.so and does not push p000..pNNN chunks over USB (the E0896 SD-card variant).
    card_route: bool = False
    ok_markers: tuple[str, ...] = TERMINAL_OK_MARKERS
    err_markers: tuple[str, ...] = TERMINAL_ERR_MARKERS


JIRITSU_RAM_TARGETS: dict[str, JiritsuRamTarget] = {
    "ilce_7c_203": JiritsuRamTarget(
        target_id="ilce_7c_203",
        model_name="ILCE-7C",
        msc_pid=0x0D29,
        service_pid=0x0336,
        default_chunk_bytes=16000,  # MAX_CONTROL_UPLOAD verified on CE Linux 8.2.7.6
        max_single_packet_bytes=64 * 1024,  # E0846: 93,416 B rejected with 0x1000001c
        quiet_wait_s=5.0,
        get_file2_parent_traversal_verified=True,  # GET_FILE code 8 (/.. + abs path) on CE Linux 8.2.7.6
        cmd_mask=0x0000,
        receipt_path="/tmp_bt/mlv2/receipt",
        stage_prefix="/tmp_bt/mlv2",
    ),
    "ilce_7m3": JiritsuRamTarget(
        target_id="ilce_7m3",
        model_name="ILCE-7M3",
        msc_pid=0x0C02,
        service_pid=0x0336,
        default_chunk_bytes=16000,  # safe < 0x8000 Senser bulk buffer; live-verified 1.578 s on ILCE-7M3 FW 4.04
        max_single_packet_bytes=64 * 1024,
        quiet_wait_s=5.0,
        get_file2_parent_traversal_verified=True,  # E0811: ../../tmp_bt verified on 4.04
        cmd_mask=0x4000,
    ),
    "ilce_7rm4a": JiritsuRamTarget(
        target_id="ilce_7rm4a",
        model_name="ILCE-7RM4A",
        msc_pid=0x0D9D,    # camera_telemetry.KNOWN_USB_PIDS: ILCE-7RM4A mass storage
        service_pid=0x0336,  # shared Senser service re-enumeration PID
        default_chunk_bytes=16000,  # same safe default as the 7M3 (same Senser era); not live-timed
        max_single_packet_bytes=64 * 1024,
        quiet_wait_s=5.0,
        # cmd_mask 0x4000 and the full code map are confirmed by static disassembly of the 1.13
        # libJiritsu.so (E0897): jit_thread does `and r3,#0xf000; cmp r3,#0x4000`, and the command
        # code map (MOUNT 0x02, SET_FILE_PATH 0x0F, SET_FILE2 0x10, GET_FILE2 0x11, FILE_DELETE2 0x12)
        # equals the proven 7M3 route (E0811). cmd_mask is therefore 0x4000, as on the 7M3.
        cmd_mask=0x4000,
        # SD-card (E0896) route: libJit.so reads MLV2.TAR from the card, so only libJit.so is
        # uploaded over USB. The card-reading libJit.so is ~25 KiB (rebuilt with max-page-size=4096),
        # one SET_FILE2 under the 64 KiB cap. Success marker A7RM4A_RAM_INSTALLED (E0899).
        card_route=True,
        ok_markers=A7RM4A_OK_MARKERS,
        err_markers=A7RM4A_ERR_MARKERS,
        # E0900: the GET_FILE2 parent-traversal receipt read (../../tmp_bt/mlv2/receipt) now succeeded
        # on a physical 7RM4A (41-attempt --poll-receipt returned the launcher receipt), so this is
        # verified. The card route itself is blocked on hardware: the on-camera SD read fails EIO
        # (E0900 §4), which is why the ilce_7rm4a_usb route below exists.
        get_file2_parent_traversal_verified=True,
    ),
    "ilce_7rm4a_usb": JiritsuRamTarget(
        target_id="ilce_7rm4a_usb",
        model_name="ILCE-7RM4A",
        msc_pid=0x0D9D,
        service_pid=0x0336,
        default_chunk_bytes=16000,  # same Senser era / cap as the proven 7M3 USB route (E0811)
        max_single_packet_bytes=64 * 1024,
        quiet_wait_s=5.0,
        cmd_mask=0x4000,  # same code map as the card target (E0897)
        # USB-chunk route (NOT card_route): the dlopened libJit.so (built -DMLV2_RAM_KIT_USB) mounts
        # /tmp_bt and runs ram_launch_ilce7m3_usb.sh, which reassembles MLV2.TAR from p000..pNNN chunks
        # the host pushes over SET_FILE2 into ../../tmp_bt/mlv2 -- no SD read, so it avoids the E0900
        # service-mode EIO. Markers are the shared USB launcher's A7M3_RAM_* set (A7M3_RAM_USB_DONE).
        card_route=False,
        ok_markers=TERMINAL_OK_MARKERS,
        err_markers=TERMINAL_ERR_MARKERS,
        # E0900: parent-traversal file ops into the loader's /tmp_bt proven on hardware (receipt read).
        # The chunk-push write direction reuses the same SET_FILE2 + traversal; first 7RM4A USB --run
        # is still unproven until executed.
        get_file2_parent_traversal_verified=True,
    ),
}


def get_jiritsu_target(target_id: str) -> JiritsuRamTarget:
    norm = {"a7c_203": "ilce_7c_203", "a7m3": "ilce_7m3", "a7iii": "ilce_7m3",
            "a7rm4a": "ilce_7rm4a", "a7r4a": "ilce_7rm4a", "a7riv": "ilce_7rm4a",
            "ilce_7rm4a_113": "ilce_7rm4a",
            "a7rm4a_usb": "ilce_7rm4a_usb", "a7r4a_usb": "ilce_7rm4a_usb",
            "a7riv_usb": "ilce_7rm4a_usb", "ilce_7rm4a_113_usb": "ilce_7rm4a_usb"}.get(
        target_id.strip().lower().replace("-", "_"),
        target_id.strip().lower().replace("-", "_"),
    )
    if norm not in JIRITSU_RAM_TARGETS:
        raise ValueError(f"Unsupported Jiritsu RAM target {target_id!r}; known: {sorted(JIRITSU_RAM_TARGETS)}")
    return JIRITSU_RAM_TARGETS[norm]


def plan_usb_chunks(
    tar_bytes: bytes,
    *,
    target_id: str,
    chunk_bytes: int | None = None,
) -> list[dict[str, Any]]:
    """Split ``MLV2.TAR`` into bounded ``p000..pNNN`` chunks obeying per-body packet caps."""
    spec = get_jiritsu_target(target_id)
    if not tar_bytes:
        raise ValueError("MLV2.TAR payload is empty")
    if len(tar_bytes) > 4 * 1024 * 1024:
        raise ValueError(f"MLV2.TAR exceeds 4 MiB tmpfs budget ({len(tar_bytes)} B)")
    size = spec.default_chunk_bytes if chunk_bytes is None else int(chunk_bytes)
    if size <= 0 or size > spec.max_single_packet_bytes:
        raise ValueError(
            f"chunk_bytes={size} out of bounds for {spec.target_id} (1..{spec.max_single_packet_bytes})"
        )
    chunks: list[dict[str, Any]] = []
    for idx, off in enumerate(range(0, len(tar_bytes), size)):
        if idx > 999:
            raise ValueError("Archive requires >1000 chunks (p000..p999 limit)")
        part = tar_bytes[off:off + size]
        chunks.append({
            "name": f"p{idx:03d}",
            "remote_path": f"{spec.stage_prefix}/p{idx:03d}",
            "offset": off,
            "bytes": len(part),
            "sha256": hashlib.sha256(part).hexdigest(),
            "data": part,
        })
    return chunks


def parse_launcher_receipt(
    text: str,
    *,
    ok_markers: tuple[str, ...] = TERMINAL_OK_MARKERS,
    err_markers: tuple[str, ...] = TERMINAL_ERR_MARKERS,
) -> dict[str, Any]:
    """Classify a launcher receipt snapshot (USB-chunk ``ram_launch_ilce7m3_usb.sh`` or SD-card)."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for marker in err_markers:
        hit = next((ln for ln in lines if marker in ln), None)
        if hit is not None:
            return {"state": "error", "marker": marker, "line": hit, "lines": lines}
    for marker in ok_markers:
        hit = next((ln for ln in lines if marker in ln), None)
        if hit is not None:
            return {"state": "ok", "marker": marker, "line": hit, "lines": lines}
    return {"state": "pending", "marker": None, "line": lines[-1] if lines else "", "lines": lines}


def _strip_receipt_preamble(raw: bytes) -> bytes:
    """Strip any leading NUL/binary header bytes before an ASCII ``A7*_RAM_`` marker."""
    idxs = [i for i in (raw.find(p.encode("ascii")) for p in _MARKER_PREFIXES) if i >= 0]
    return raw[min(idxs):] if idxs else raw


def poll_receipt_via_get_file2(
    read_fn,
    *,
    receipt_path: str = "../../tmp_bt/mlv2/receipt",
    timeout_s: float = 15.0,
    poll_s: float = 0.5,
    sleep_fn=time.sleep,
    monotonic_fn=time.monotonic,
    fail_on_error: bool = False,
    ok_markers: tuple[str, ...] = TERMINAL_OK_MARKERS,
    err_markers: tuple[str, ...] = TERMINAL_ERR_MARKERS,
) -> dict[str, Any]:
    """Poll ``receipt_path`` via ``GET_FILE2`` until a terminal OK/error marker or timeout."""
    deadline = monotonic_fn() + timeout_s
    last_parsed: dict[str, Any] = {"state": "pending", "marker": None, "line": "", "lines": []}
    attempts = 0
    while True:
        attempts += 1
        try:
            raw = read_fn(receipt_path)
            if raw:
                text = _strip_receipt_preamble(raw).decode("utf-8", errors="replace")
                last_parsed = parse_launcher_receipt(text, ok_markers=ok_markers, err_markers=err_markers)
                if last_parsed["state"] in ("ok", "error"):
                    last_parsed["attempts"] = attempts
                    return last_parsed
        except Exception as exc:
            if fail_on_error:
                raise
            last_parsed = {"state": "pending", "marker": None, "line": f"read_error: {exc}", "lines": []}
        if monotonic_fn() >= deadline:
            last_parsed["state"] = "timeout"
            last_parsed["attempts"] = attempts
            return last_parsed
        sleep_fn(poll_s)


def build_preflight_plan(
    *,
    target_id: str,
    archive_path: Path,
    libjit_path: Path,
    chunk_bytes: int | None = None,
    poll_receipt: bool = False,
) -> dict[str, Any]:
    """Validate inputs offline and produce a deterministic transfer plan."""
    spec = get_jiritsu_target(target_id)
    tar_bytes = archive_path.read_bytes()
    libjit_bytes = libjit_path.read_bytes()
    if len(libjit_bytes) > spec.max_single_packet_bytes:
        raise ValueError(
            f"libJit.so ({len(libjit_bytes)} B) exceeds max single packet {spec.max_single_packet_bytes} B"
        )
    # Validate MLV2.TAR size/digest either way; the card route does not upload it (card supplies it).
    chunks = plan_usb_chunks(tar_bytes, target_id=spec.target_id, chunk_bytes=chunk_bytes)
    warnings: list[str] = []
    if poll_receipt and not spec.get_file2_parent_traversal_verified:
        warnings.append(
            f"GET_FILE2 parent traversal ({spec.receipt_path}) is not yet physically verified on {spec.target_id}; "
            "falling back to quiet_wait if receipt read fails."
        )
    if spec.card_route:
        warnings.append(
            "SD-card route: MLV2.TAR is read from the card by the dlopened libJit.so and is NOT uploaded "
            "over USB; only libJit.so is sent. Put MLV2.TAR in the card root before running."
        )
    return {
        "target_id": spec.target_id,
        "model_name": spec.model_name,
        "route": "card" if spec.card_route else "usb-chunk",
        "msc_pid": hex(spec.msc_pid),
        "service_pid": hex(spec.service_pid),
        "cmd_mask": hex(spec.cmd_mask),
        "archive": {"path": str(archive_path), "bytes": len(tar_bytes), "sha256": hashlib.sha256(tar_bytes).hexdigest(),
                    "uploaded_over_usb": not spec.card_route},
        "libjit": {"path": str(libjit_path), "bytes": len(libjit_bytes), "sha256": hashlib.sha256(libjit_bytes).hexdigest()},
        "chunk_bytes": 0 if spec.card_route else (chunks[0]["bytes"] if chunks else 0),
        "chunk_count": 0 if spec.card_route else len(chunks),
        "quiet_wait_s": spec.quiet_wait_s,
        "poll_receipt": poll_receipt,
        "ok_markers": list(spec.ok_markers),
        "warnings": warnings,
    }


def _load_usb_stack():
    from tools.camera_debugger import _ensure_pmca_path
    _ensure_pmca_path()
    import libusb_package
    import usb.backend.libusb1 as libusb1
    import usb.core
    import usb.util
    from pmca.usb.driver.generic import GenericUsbDriver
    from pmca.usb.driver.generic.libusb import UsbBackend
    from pmca.usb.sony import SonySenserAuthDevice, SonySenserDevice

    backend = libusb1.get_backend(find_library=libusb_package.find_library)
    return {
        "usb_core": usb.core,
        "usb_util": usb.util,
        "backend": backend,
        "GenericUsbDriver": GenericUsbDriver,
        "UsbBackend": UsbBackend,
        "SonySenserAuthDevice": SonySenserAuthDevice,
        "SonySenserDevice": SonySenserDevice,
    }


def _scan_sony_pids(stack) -> dict[int, Any]:
    devs = stack["usb_core"].find(find_all=True, idVendor=SONY_VID, backend=stack["backend"]) or []
    return {d.idProduct: d for d in devs}


def _claim_if0(stack, dev) -> None:
    try:
        if dev.is_kernel_driver_active(0):
            dev.detach_kernel_driver(0)
    except Exception:
        pass
    stack["usb_util"].claim_interface(dev, 0)


_SENSER_HDR = struct.Struct("<IHHBBBB")


def _send_senser_packet_winusb(senser, pfunc: int, data: bytes, *, slice_writes: bool = False) -> tuple[int, bytes]:
    """WinUSB-safe Senser packet exchange: always reads >= 512 B per bulk IN transfer."""
    seq = senser._sequence
    hdr = _SENSER_HDR.pack(len(data), pfunc, seq, 0, 0, 0, 0)
    wire = hdr + data
    if slice_writes:
        for off in range(0, len(wire), 4096):
            senser.driver.write(wire[off:off + 4096])
    else:
        senser.driver.write(wire)
    if len(wire) % 512 == 0:
        senser.driver.write(b"")

    buf = bytearray()
    while len(buf) < _SENSER_HDR.size:
        chunk = senser.driver.read(512)
        if not chunk:
            raise RuntimeError("Unexpected empty Senser header read")
        buf.extend(chunk)
    size, _pf, rseq, _ver, _mic, _off, resp = _SENSER_HDR.unpack_from(buf, 0)
    if rseq != seq:
        raise RuntimeError(f"Wrong Senser sequence: expected {seq}, got {rseq}")
    payload = bytearray(buf[_SENSER_HDR.size:])
    while len(payload) < size:
        rem = size - len(payload)
        ask = max(512, min(0x8000, ((rem + 511) // 512) * 512))
        chunk = senser.driver.read(ask)
        if not chunk:
            raise RuntimeError("Unexpected empty Senser payload read")
        payload.extend(chunk)
    senser._sequence += 1
    return resp, bytes(payload[:size])


def _jiritsu_cmd(senser, code: int, body: bytes, *, cmd_mask: int = 0, slice_writes: bool = False) -> bytes:
    pkt = struct.pack("<HH", JIRITSU_CATEGORY, code | cmd_mask) + body
    res, data = _send_senser_packet_winusb(senser, 0x40, pkt, slice_writes=slice_writes)
    if res != 0 or len(data) < 4:
        raise RuntimeError(f"Senser envelope error for {code:#06x}: res={res!r} len={len(data)}")
    status = struct.unpack_from("<I", data)[0]
    if status != 0:
        raise RuntimeError(f"Jiritsu {code:#06x} failed: status={status:#010x}")
    return data[4:]


def _set_file2(senser, remote_path: str, payload: bytes, *, cmd_mask: int = 0, slice_writes: bool = False) -> None:
    _jiritsu_cmd(senser, JIRITSU_SET_FILE_PATH, b"\x00" + remote_path.encode("ascii") + b"\x00", cmd_mask=cmd_mask)
    _jiritsu_cmd(senser, JIRITSU_SET_FILE2, b"\x00\xff\x00" + payload, cmd_mask=cmd_mask, slice_writes=slice_writes)


def _get_file2(senser, remote_path: str, *, cmd_mask: int = 0) -> bytes:
    if cmd_mask == 0 and remote_path.startswith("/"):
        return _jiritsu_cmd(senser, JIRITSU_GET_FILE, b"\x01\x00\x00/.." + remote_path.encode("ascii") + b"\x00", cmd_mask=0)
    _jiritsu_cmd(senser, JIRITSU_SET_FILE_PATH, b"\x00" + remote_path.encode("ascii") + b"\x00", cmd_mask=cmd_mask)
    # E0525: GET_FILE2 (0x4011) requires 3-byte selector prefix (mode, 0xFF, 0x00):
    # mode 0 = /tmp/jiritsu (matches SET_FILE2 so ../../tmp_bt/mlv2/receipt resolves); mode 1 = /mnt -> 0x10000101.
    return _jiritsu_cmd(senser, JIRITSU_GET_FILE2, b"\x00\xff\x00", cmd_mask=cmd_mask)


def _run_stage1_enter_service(spec: JiritsuRamTarget, timings: dict[str, float]) -> None:
    t0 = time.monotonic()
    stack = _load_usb_stack()
    pids = _scan_sony_pids(stack)
    if spec.service_pid in pids:
        timings["enter_service_s"] = round(time.monotonic() - t0, 3)
        return
    if spec.msc_pid not in pids:
        found = [hex(p) for p in sorted(pids)]
        raise RuntimeError(f"Expected {spec.model_name} MSC PID {spec.msc_pid:#06x} (found {found})")
    ms_dev = pids[spec.msc_pid]
    ms_auth = None
    auth_started = False
    try:
        _claim_if0(stack, ms_dev)
        ms_auth = stack["SonySenserAuthDevice"](stack["GenericUsbDriver"](stack["UsbBackend"](ms_dev)))
        ms_auth.start()
        auth_started = True
        ms_auth.authenticate()
    finally:
        if ms_auth is not None and auth_started:
            try:
                ms_auth.stop()
            except Exception:
                pass
        stack["usb_util"].dispose_resources(ms_dev)
    for _ in range(60):
        time.sleep(0.5)
        if spec.service_pid in _scan_sony_pids(stack):
            break
    else:
        raise RuntimeError(f"Camera did not re-enumerate as service mode {spec.service_pid:#06x}")
    time.sleep(2.5)
    timings["enter_service_s"] = round(time.monotonic() - t0, 3)


def _run_stage2_upload(
    spec: JiritsuRamTarget,
    archive_path: Path,
    libjit_path: Path,
    *,
    chunk_bytes: int | None,
    poll_receipt: bool,
) -> dict[str, Any]:
    t_start = time.monotonic()
    timings: dict[str, float] = {}
    tar_bytes = archive_path.read_bytes()
    libjit_bytes = libjit_path.read_bytes()
    chunks = plan_usb_chunks(tar_bytes, target_id=spec.target_id, chunk_bytes=chunk_bytes)

    stack = _load_usb_stack()
    pids = _scan_sony_pids(stack)
    if spec.service_pid not in pids:
        raise RuntimeError(f"Service device {spec.service_pid:#06x} not found in stage 2")
    svc_dev = pids[spec.service_pid]
    svc_auth = None
    auth_started = False
    senser = None
    mounted = False
    libjit_uploaded = False
    receipt_text: str | None = None
    receipt_status: dict[str, Any] | None = None
    get_file2_error: str | None = None
    try:
        _claim_if0(stack, svc_dev)
        t_auth = time.monotonic()
        svc_auth = stack["SonySenserAuthDevice"](stack["GenericUsbDriver"](stack["UsbBackend"](svc_dev)))
        svc_auth.start()
        auth_started = True
        svc_auth.authenticate()
        time.sleep(0.5)
        timings["service_auth_s"] = round(time.monotonic() - t_auth, 3)
        senser = stack["SonySenserDevice"](svc_auth.driver)
        _jiritsu_cmd(senser, JIRITSU_MOUNT, b"\x00\x00", cmd_mask=spec.cmd_mask)
        mounted = True

        print("[stage2] JIRITSU_MOUNT ok", file=sys.stderr, flush=True)
        t_jit = time.monotonic()
        libjit_uploaded = True
        _set_file2(senser, "/tmp/jiritsu/libJit.so", libjit_bytes, cmd_mask=spec.cmd_mask, slice_writes=True)
        print(f"[stage2] libJit.so SET_FILE2 ok ({len(libjit_bytes)} B)", file=sys.stderr, flush=True)
        _jiritsu_cmd(senser, JIRITSU_SET_FILE_PATH, b"\x00/tmp/jiritsu/libJit.so\x00", cmd_mask=spec.cmd_mask)
        _jiritsu_cmd(senser, JIRITSU_FILE_DELETE2, b"\x00\xff", cmd_mask=spec.cmd_mask)
        print("[stage2] libJit.so FILE_DELETE2 ok", file=sys.stderr, flush=True)
        libjit_uploaded = False
        timings["libjit_s"] = round(time.monotonic() - t_jit, 3)

        # Wait briefly for launcher to mount /tmp_bt and create /tmp_bt/mlv2
        time.sleep(1.0)

        if spec.card_route:
            # SD-card route (E0896): the dlopened libJit.so reads MLV2.TAR from the card itself.
            # Nothing more is uploaded over USB; the launcher runs during the wait/poll below.
            print("[stage2] card route: libJit.so loaded; launcher reads MLV2.TAR from the SD card", file=sys.stderr, flush=True)
            timings["chunks_s"] = 0.0
        else:
            t_chunks = time.monotonic()
            for idx, ch in enumerate(chunks):
                try:
                    for attempt in range(2):
                        try:
                            _set_file2(senser, ch["remote_path"], ch["data"], cmd_mask=spec.cmd_mask, slice_writes=True)
                            break
                        except Exception:
                            if attempt == 1:
                                raise
                            time.sleep(0.2)
                    time.sleep(0.03)
                    if idx == 0 or (idx + 1) % 5 == 0 or idx + 1 == len(chunks):
                        print(f"[stage2] uploaded {ch['name']} ({idx + 1}/{len(chunks)})", file=sys.stderr, flush=True)
                except Exception as exc:
                    raise RuntimeError(f"chunk {ch['name']} ({idx + 1}/{len(chunks)}) failed: {exc}") from exc
            _set_file2(senser, f"{spec.stage_prefix}/usb_ready", b"ok\n", cmd_mask=spec.cmd_mask)
            timings["chunks_s"] = round(time.monotonic() - t_chunks, 3)

        t_wait = time.monotonic()
        if poll_receipt:
            last_raw: dict[str, str | None] = {"text": None}

            def _read_receipt(path: str) -> bytes:
                raw = _get_file2(senser, path, cmd_mask=spec.cmd_mask)
                last_raw["text"] = _strip_receipt_preamble(raw).decode("utf-8", "replace")
                return raw

            try:
                receipt_status = poll_receipt_via_get_file2(
                    _read_receipt,
                    receipt_path=spec.receipt_path,
                    timeout_s=20.0,
                    poll_s=0.5,
                    fail_on_error=True,
                    ok_markers=spec.ok_markers,
                    err_markers=spec.err_markers,
                )
                receipt_text = last_raw["text"]
            except Exception as exc:
                get_file2_error = str(exc)
                time.sleep(spec.quiet_wait_s)
        else:
            time.sleep(spec.quiet_wait_s)
        timings["wait_or_poll_s"] = round(time.monotonic() - t_wait, 3)
    finally:
        if libjit_uploaded:
            try:
                _jiritsu_cmd(senser, JIRITSU_SET_FILE_PATH, b"\x00/tmp/jiritsu/libJit.so\x00", cmd_mask=spec.cmd_mask)
                _jiritsu_cmd(senser, JIRITSU_FILE_DELETE2, b"\x00\xff", cmd_mask=spec.cmd_mask)
            except Exception:
                pass
        if mounted:
            try:
                _jiritsu_cmd(senser, JIRITSU_MOUNT, b"\x00\x01", cmd_mask=spec.cmd_mask)
            except Exception:
                pass
        try:
            if svc_auth is not None and auth_started:
                svc_auth.stop()
        finally:
            stack["usb_util"].dispose_resources(svc_dev)

    timings["stage2_total_s"] = round(time.monotonic() - t_start, 3)
    return {
        "target_id": spec.target_id,
        "route": "card" if spec.card_route else "usb-chunk",
        "chunk_count": 0 if spec.card_route else len(chunks),
        "archive_bytes": len(tar_bytes),
        "timings_s": timings,
        "get_file2_error": get_file2_error,
        "receipt_status": receipt_status,
        "receipt_text": receipt_text,
    }


def _run_stage2_getfiles(spec: JiritsuRamTarget, paths: list[str]) -> dict[str, Any]:
    """Read-only diagnostic: enter the Jiritsu layer (auth + MOUNT) and GET_FILE2 each path, then
    unmount. Uploads nothing and dlopens nothing, so it never triggers the loader (no /tmp_bt mount
    guard) nor disturbs a running install. Used to pull on-camera logs after an install, e.g.
    ../../tmp_bt/mods/mod_loader.log and ../../tmp_bt/mods/film_sim_live.log."""
    t0 = time.monotonic()
    stack = _load_usb_stack()
    pids = _scan_sony_pids(stack)
    if spec.service_pid not in pids:
        raise RuntimeError(f"Service device {spec.service_pid:#06x} not found in get-file stage")
    svc_dev = pids[spec.service_pid]
    svc_auth = None
    auth_started = False
    senser = None
    mounted = False
    files: dict[str, Any] = {}
    try:
        _claim_if0(stack, svc_dev)
        svc_auth = stack["SonySenserAuthDevice"](stack["GenericUsbDriver"](stack["UsbBackend"](svc_dev)))
        svc_auth.start()
        auth_started = True
        svc_auth.authenticate()
        time.sleep(0.5)
        senser = stack["SonySenserDevice"](svc_auth.driver)
        _jiritsu_cmd(senser, JIRITSU_MOUNT, b"\x00\x00", cmd_mask=spec.cmd_mask)
        mounted = True
        for path in paths:
            try:
                raw = _get_file2(senser, path, cmd_mask=spec.cmd_mask)
                files[path] = _strip_receipt_preamble(raw).decode("utf-8", "replace")
            except Exception as exc:
                files[path] = {"error": str(exc)}
    finally:
        try:
            if mounted and senser is not None:
                try:
                    _jiritsu_cmd(senser, JIRITSU_MOUNT, b"\x00\x01", cmd_mask=spec.cmd_mask)
                except Exception:
                    pass
            if svc_auth is not None and auth_started:
                svc_auth.stop()
        finally:
            stack["usb_util"].dispose_resources(svc_dev)
    return {"target_id": spec.target_id, "files": files, "elapsed_s": round(time.monotonic() - t0, 3)}


def _run_stage2_probe(spec: JiritsuRamTarget) -> dict[str, Any]:
    """Safest possible on-camera check: enter the service transport, send JIRITSU_MOUNT, then
    immediately unmount. Uploads nothing and dlopens nothing. It answers one question only -- does
    this body's service-mode auth level permit the Jiritsu command layer (E0898) -- and fails closed
    (the camera refuses the command) rather than running any payload. MOUNT only creates the RAM
    marker /tmp/jmode + dir /tmp/jiritsu, which a power cycle clears."""
    t0 = time.monotonic()
    stack = _load_usb_stack()
    pids = _scan_sony_pids(stack)
    if spec.service_pid not in pids:
        raise RuntimeError(f"Service device {spec.service_pid:#06x} not found in probe stage")
    svc_dev = pids[spec.service_pid]
    svc_auth = None
    auth_started = False
    mounted = False
    jiritsu_ok = False
    error: str | None = None
    try:
        _claim_if0(stack, svc_dev)
        svc_auth = stack["SonySenserAuthDevice"](stack["GenericUsbDriver"](stack["UsbBackend"](svc_dev)))
        svc_auth.start()
        auth_started = True
        svc_auth.authenticate()
        time.sleep(0.5)
        senser = stack["SonySenserDevice"](svc_auth.driver)
        try:
            _jiritsu_cmd(senser, JIRITSU_MOUNT, b"\x00\x00", cmd_mask=spec.cmd_mask)
            mounted = True
            jiritsu_ok = True
        except Exception as exc:
            error = str(exc)
        if mounted:
            try:
                _jiritsu_cmd(senser, JIRITSU_MOUNT, b"\x00\x01", cmd_mask=spec.cmd_mask)
            except Exception:
                pass
    finally:
        try:
            if svc_auth is not None and auth_started:
                svc_auth.stop()
        finally:
            stack["usb_util"].dispose_resources(svc_dev)
    return {
        "target_id": spec.target_id,
        "jiritsu_mount_ok": jiritsu_ok,
        "error": error,
        "elapsed_s": round(time.monotonic() - t0, 3),
        "note": ("MOUNT accepted -> this body's service auth level permits the Jiritsu layer; a full "
                 "install is plausible." if jiritsu_ok else
                 "MOUNT refused -> the Jiritsu layer is not reachable at the achieved auth level; the "
                 "install would not proceed (no payload was sent)."),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--target", required=True, help="Target id (ilce_7c_203, ilce_7m3, ilce_7rm4a)")
    ap.add_argument("--archive", type=Path, help="Path to MLV2.TAR (required unless --probe)")
    ap.add_argument("--libjit", type=Path, help="Path to ram_kit libJit.so (required unless --probe)")
    ap.add_argument("--chunk-bytes", type=int, default=None, help="Override SET_FILE2 chunk size (must be <= target cap)")
    ap.add_argument("--poll-receipt", action="store_true", help="Poll ../../tmp_bt/mlv2/receipt via GET_FILE2")
    ap.add_argument("--output", type=Path, default=None, help="Write JSON execution receipt to this path")
    ap.add_argument("--run", action="store_true", help="Execute against physical USB camera (default: --check offline preflight)")
    ap.add_argument("--probe", action="store_true",
                    help="Safe on-camera check: enter service mode + JIRITSU_MOUNT + unmount, upload/dlopen nothing")
    ap.add_argument("--get-file", action="append", default=[], metavar="REMOTE_PATH",
                    help="Read-only: GET_FILE2 these paths (e.g. ../../tmp_bt/mods/mod_loader.log) and print. "
                         "Enters service mode + MOUNT, uploads/dlopens nothing; use after an install to pull logs.")
    ap.add_argument("--_stage2", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)

    spec = get_jiritsu_target(a.target)
    if a.probe:
        from tools.camera_debugger import host_lock
        timings: dict[str, float] = {}
        with host_lock():
            _run_stage1_enter_service(spec, timings)
            result = _run_stage2_probe(spec)
        result["timings_s"] = timings
        print(json.dumps(result, indent=2))
        return 0 if result["jiritsu_mount_ok"] else 2

    if a.get_file:
        if not spec.get_file2_parent_traversal_verified:
            ap.error(f"GET_FILE2 parent traversal is not verified for {spec.target_id}")
        from tools.camera_debugger import host_lock
        timings = {}
        with host_lock():
            _run_stage1_enter_service(spec, timings)
            result = _run_stage2_getfiles(spec, a.get_file)
        result["timings_s"] = timings
        print(json.dumps(result, indent=2))
        return 0

    if a.archive is None or a.libjit is None:
        ap.error("--archive and --libjit are required unless --probe")
    if a._stage2:
        res = _run_stage2_upload(
            spec,
            a.archive,
            a.libjit,
            chunk_bytes=a.chunk_bytes,
            poll_receipt=a.poll_receipt,
        )
        print(json.dumps(res, indent=2))
        return 0

    plan = build_preflight_plan(
        target_id=a.target,
        archive_path=a.archive,
        libjit_path=a.libjit,
        chunk_bytes=a.chunk_bytes,
        poll_receipt=a.poll_receipt,
    )
    if not a.run:
        print(json.dumps(plan, indent=2))
        return 0

    from tools.camera_debugger import host_lock
    t_all = time.monotonic()
    timings: dict[str, float] = {}
    with host_lock():
        _run_stage1_enter_service(spec, timings)
        cmd = [
            sys.executable, "-m", "tools.research.jiritsu_ram_install",
            "--target", spec.target_id,
            "--archive", str(a.archive),
            "--libjit", str(a.libjit),
            "--_stage2",
        ]
        if a.chunk_bytes is not None:
            cmd.extend(["--chunk-bytes", str(a.chunk_bytes)])
        if a.poll_receipt:
            cmd.append("--poll-receipt")
        try:
            child = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=None, text=True, check=False, timeout=360)
        except subprocess.TimeoutExpired as exc:
            stage2_to = {
                "target_id": spec.target_id,
                "timings_s": {**timings, "wall_total_s": round(time.monotonic() - t_all, 3)},
                "receipt_status": {"state": "timeout", "error": f"stage2 subprocess timed out after {exc.timeout}s"},
            }
            result = {"preflight": plan, "execution": stage2_to}
            if a.output:
                a.output.parent.mkdir(parents=True, exist_ok=True)
                a.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(result, indent=2))
            return 2
    if child.returncode != 0:
        detail = (child.stdout or "").strip() or "see stderr above"
        raise RuntimeError(f"stage2 failed (rc={child.returncode}): {detail}")
    stage2 = json.loads(child.stdout)
    stage2["timings_s"] = {**timings, **stage2.get("timings_s", {}), "wall_total_s": round(time.monotonic() - t_all, 3)}
    result = {"preflight": plan, "execution": stage2}
    if a.output:
        a.output.parent.mkdir(parents=True, exist_ok=True)
        a.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    state = (stage2.get("receipt_status") or {}).get("state")
    if state == "error" or (a.poll_receipt and (stage2.get("get_file2_error") or state != "ok")):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
