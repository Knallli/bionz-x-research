"""Stage-0 framebuffer dump tool for the ILCE-6700 (sony-a6700) QEMU machine.

  python3 -m tools.research.a6700_fbdump convert <raw> --format rgba4444 \
      --width 640 --height 480 --stride 640 --out frame.png
  python3 -m tools.research.a6700_fbdump capture <rundir>/hmp.sock --out-dir DIR \
      --preset a6700-ui-osd:0x12340000 --uart-log <rundir>/uart0.log \
      [--qemu-cwd <dir the QEMU process was started in>]
  python3 -m tools.research.a6700_fbdump list-presets

Implements display-output-path.md section 4 "Stage 0: no QEMU change": turn the
UI framebuffer(s) the guest's libObj/GPE path draws into into PNGs, so that the
moment AppFw draws we can see it.  Read-only with respect to the guest: the only
HMP command ever issued is ``pmemsave``; ``stop``/``cont``/``savevm`` or anything
else that changes guest state is never sent.

Pixel formats (display-output-path.md section 1, gpe-draw-static.md section 3):
  rgba4444  16 bpp little-endian, R in bits 15..12, G 11..8, B 7..4, A 3..0
            (nibbles expanded x0x11; alpha kept, nothing is composited)
  rgba8888  32 bpp little-endian register value 0xRRGGBBAA (bytes AA BB GG RR)

Addresses: the a6700 QEMU machine maps guest DRAM at PA 0x4_0000_0000
(A6700_RAM_BASE; gpe-draw-contract-verify.md section 5.2, a 1:1 bus-to-CPU alias
[I] in a -m 4G run).  A framebuffer "PA" in the presets is therefore the 32-bit
SoC physical (bus) address; ``pmemsave`` is pointed at A6700_RAM_BASE + PA.

Hazards enforced or documented here:
  * Capture must not run before guest ~6 s: monitor sampling of the early boot
    window ends the run (A6700_SESSION_SETUP.md section 3).  ``capture`` refuses
    to run unless ``--uart-log`` shows a newest guest timestamp >= 6.0 s, or the
    operator explicitly passes ``--assume-guest-past-6s``.
  * The HMP socket (<rundir>/hmp.sock, a6700_run.py:73, ``-monitor unix:...,
    server,nowait``) is single-client and only exists for snapshot runs; a
    ``--snapshot-at`` run's watcher holds it intermittently.  The socket is
    drained while connected (banner is read, every command is read back to the
    ``(qemu)`` prompt) per the console-socket hazard in the session setup.
  * ``pmemsave`` on a running guest is a host memory observer: the dump may tear
    mid-frame; that is inherent, not a tool defect.
  * The ``a6400-hw-*`` presets are ILCE-6400 *hardware* addresses (E0074/E0298),
    kept as cross-body references for offline a6400 dumps; they are NOT a6700
    QEMU framebuffers, and ``capture`` refuses them.
  * No a6700 framebuffer PA is known statically: the UI surface is DMM MA unit
    0x403 whose address comes from the dmm.ko run-time unit table
    (display-output-path.md sections 2.2 and 5, open item 1).  The a6700
    presets therefore require ``:PA`` (see ``list-presets``).

Not presets: the 0xF30A1000 +0x2A0 write (0x0146E000) and +0x2A4 (0x00760905)
from display-output-path.md section 3 are [I] AIF window seeds with no decoded
geometry, so they cannot honestly be converted.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import socket
import struct
import sys
import zlib
from dataclasses import dataclass
from pathlib import Path

from tools.research.log_store import log_exists, tail_log_bytes

# A6700_RAM_BASE of the QEMU sony-a6700 machine (gpe-draw-contract-verify.md 5.2).
RAM_BASE = 0x400000000
# Monitor sampling of the early window before this guest time ends the run
# (A6700_SESSION_SETUP.md section 3); keep a margin over the observed ~4.5-5.4 s.
MIN_GUEST_TIME = 6.0
# Same UART timestamp convention as tools/research/a6700_run.py (UART_TS).
UART_TS = re.compile(r"^\[\s*(\d+\.\d+)\]")

FORMATS = {
    # format name -> bytes per pixel
    "rgba4444": 2,
    "rgba8888": 4,
}

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


# --------------------------------------------------------------------------- #
# Presets: documented framebuffers, with provenance
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Preset:
    name: str
    fmt: str
    width: int
    height: int
    stride_px: int
    pa: int | None
    source: str          # report/record the values come from
    labels: tuple[str, ...] = ()   # [O]/[I]/[A]/[U] markers, cross-body notes
    cross_body: bool = False      # hardware address of another body, not a6700


PRESETS: dict[str, Preset] = {
    p.name: p for p in (
        Preset(
            name="a6700-ui-osd",
            fmt="rgba4444", width=640, height=480, stride_px=640, pa=None,
            source=("display-output-path.md 2.2 (libObj grm::FrameBuffer: DMM MA "
                    "unit 0x403, offset +0x100, stride = width, double-buffered "
                    "slots +0x18/+0x38, front/back +0x60/+0x68)"),
            labels=(
                "PA [U]: run-time dmm.ko/grm_ma unit-0x403 table, not in any "
                "binary (display-output-path.md 5, open item 1); pass ':<PA>'",
                "geometry 640x480 [A]: a6400 carry-over, not a6700-verified "
                "(display-output-path.md 2.2)",
                "format rgba4444 [A]: colorpref->GRM bitmap format mapping "
                "unresolved (display-output-path.md 5, open item 3)",
            ),
        ),
        Preset(
            name="a6700-ui-osd-32",
            fmt="rgba8888", width=640, height=480, stride_px=640, pa=None,
            source=("display-output-path.md 2.2 (MpOsdTransSetMpOsdData format "
                    "flag msg+0x0C == 2, i.e. colorpref 2) and 1 (32 bpp "
                    "register value 0xRRGGBBAA stored little-endian)"),
            labels=(
                "PA [U]: same DMM MA unit 0x403 surface as a6700-ui-osd; pass "
                "':<PA>'",
                "geometry 640x480 [A]: a6400 carry-over (display-output-path.md "
                "2.2)",
                "format rgba8888 [I]: colorpref 2 -> 32 bpp is inferred from "
                "the message format flag, not decoded from FUN_0020d21c",
            ),
        ),
        Preset(
            name="a6400-hw-osd-a",
            fmt="rgba4444", width=640, height=480, stride_px=640,
            pa=0x23A80000,
            source=("E0074/E0298 (knowledge_map hardware-live C20/C21): ILCE-"
                    "6400 hardware OSD plane A, 614,400 B, R in bits 15..12, "
                    "opaque red 0xF00F; per-line pitch 0x500 B from E0652 AIF "
                    "ch53 (base 0x23a80000, pitch 0x500, lines 480)"),
            labels=(
                "cross-body reference (ILCE-6400 hardware, not an a6700 QEMU "
                "address): convert-only; capture refuses this preset",
            ),
            cross_body=True,
        ),
        Preset(
            name="a6400-hw-osd-b",
            fmt="rgba4444", width=640, height=480, stride_px=640,
            pa=0x23B16000,
            source=("E0074/E0298 (knowledge_map hardware-live C20/C21): ILCE-"
                    "6400 hardware OSD plane B, identical geometry to plane A"),
            labels=(
                "cross-body reference (ILCE-6400 hardware, not an a6700 QEMU "
                "address): convert-only; capture refuses this preset",
            ),
            cross_body=True,
        ),
    )
}


# --------------------------------------------------------------------------- #
# Pixel conversion
# --------------------------------------------------------------------------- #

def convert_to_rgba(data: bytes, fmt: str, width: int, height: int,
                    stride_px: int) -> bytes:
    """Guest framebuffer bytes -> tightly packed 8-bit RGBA bytes (filter 0)."""
    bpp = require_format(fmt)
    if width <= 0 or height <= 0:
        raise ValueError(f"width/height must be positive, got {width}x{height}")
    if stride_px < width:
        raise ValueError(f"stride {stride_px} px < width {width} px")
    need = stride_px * bpp * height
    if len(data) < need:
        raise ValueError(
            f"raw dump too short: {len(data)} bytes < stride*height*bpp = {need}")
    mv = memoryview(data)
    out = bytearray(width * height * 4)
    row_bytes = stride_px * bpp
    if fmt == "rgba4444":
        for y in range(height):
            row = mv[y * row_bytes: y * row_bytes + width * 2]
            o = y * width * 4
            for (v,) in struct.iter_unpack("<H", row):
                out[o] = ((v >> 12) & 0xF) * 0x11
                out[o + 1] = ((v >> 8) & 0xF) * 0x11
                out[o + 2] = ((v >> 4) & 0xF) * 0x11
                out[o + 3] = (v & 0xF) * 0x11
                o += 4
    else:  # rgba8888: u32 LE value 0xRRGGBBAA (bytes AA BB GG RR)
        for y in range(height):
            row = mv[y * row_bytes: y * row_bytes + width * 4]
            o = y * width * 4
            for (v,) in struct.iter_unpack("<I", row):
                out[o] = (v >> 24) & 0xFF
                out[o + 1] = (v >> 16) & 0xFF
                out[o + 2] = (v >> 8) & 0xFF
                out[o + 3] = v & 0xFF
                o += 4
    return bytes(out)


def require_format(fmt: str) -> int:
    try:
        return FORMATS[fmt]
    except KeyError:
        raise ValueError(f"unknown format {fmt!r}; known: {sorted(FORMATS)}") \
            from None


def analyze_buffer(data: bytes, fmt: str, width: int, height: int,
                   stride_px: int) -> dict:
    """All-zero / uniform / nonzero-pixel report for a raw dump.

    Lets "nothing drawn" be visible without opening the PNG: a framebuffer the
    guest never drew into is all-zero; one GPE FillRect cleared it to a solid
    colour is uniform.
    """
    bpp = require_format(fmt)
    row_bytes = stride_px * bpp
    px_bytes = width * bpp
    unpack = "<H" if bpp == 2 else "<I"
    total = width * height
    all_zero = not any(data)
    uniform = True
    nonzero = 0
    first: int | None = None
    for y in range(height):
        row = data[y * row_bytes: y * row_bytes + px_bytes]
        for (v,) in struct.iter_unpack(unpack, row):
            if first is None:
                first = v
            elif v != first:
                uniform = False
            if v != 0:
                nonzero += 1
    return {
        "all_zero": all_zero,
        "uniform": uniform,
        "first_pixel": None if first is None else f"0x{first:0{bpp * 2}x}",
        "nonzero_pixels": nonzero,
        "total_pixels": total,
    }


# --------------------------------------------------------------------------- #
# PNG writer / reader (stdlib zlib only)
# --------------------------------------------------------------------------- #

def _png_chunk(tag: bytes, body: bytes) -> bytes:
    return (struct.pack(">I", len(body)) + tag + body
            + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF))


def write_png(path: Path, rgba: bytes, width: int, height: int) -> None:
    if len(rgba) != width * height * 4:
        raise ValueError("rgba length does not match width*height*4")
    raw = b"".join(
        b"\x00" + rgba[y * width * 4:(y + 1) * width * 4] for y in range(height))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)  # 8-bit RGBA
    Path(path).write_bytes(PNG_SIGNATURE + _png_chunk(b"IHDR", ihdr)
                           + _png_chunk(b"IDAT", zlib.compress(raw, 9))
                           + _png_chunk(b"IEND", b""))


def read_png_rgba(path: Path) -> tuple[bytes, int, int]:
    """Parse back a PNG this module wrote (validity check for tests).

    Only accepts 8-bit RGBA with filter 0 rows, which is exactly what
    :func:`write_png` produces; it is a verifier, not a general PNG loader.
    """
    data = Path(path).read_bytes()
    if data[:8] != PNG_SIGNATURE:
        raise ValueError("not a PNG (bad signature)")
    pos = 8
    ihdr: tuple[int, ...] | None = None
    idat = b""
    seen_iend = False
    while pos < len(data):
        if pos + 8 > len(data):
            raise ValueError("truncated chunk header")
        (length,) = struct.unpack(">I", data[pos:pos + 4])
        tag = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        if len(body) != length:
            raise ValueError(f"truncated {tag!r} chunk")
        (crc,) = struct.unpack(">I", data[pos + 8 + length:pos + 12 + length])
        if zlib.crc32(tag + body) & 0xFFFFFFFF != crc:
            raise ValueError(f"{tag!r} chunk CRC mismatch")
        if tag == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", body)
        elif tag == b"IDAT":
            idat += body
        elif tag == b"IEND":
            seen_iend = True
        pos += 12 + length
    if ihdr is None or not seen_iend:
        raise ValueError("missing IHDR or IEND")
    w, h, depth, ctype = ihdr[0], ihdr[1], ihdr[2], ihdr[3]
    if (depth, ctype) != (8, 6):
        raise ValueError(f"expected 8-bit RGBA, got depth={depth} ctype={ctype}")
    raw = zlib.decompress(idat)
    stride = 1 + w * 4
    if len(raw) != h * stride:
        raise ValueError("decompressed IDAT length mismatch")
    out = bytearray(w * h * 4)
    for y in range(h):
        if raw[y * stride] != 0:
            raise ValueError(f"row {y} uses filter {raw[y * stride]}, expected 0")
        out[y * w * 4:(y + 1) * w * 4] = raw[y * stride + 1:(y + 1) * stride]
    return bytes(out), w, h


# --------------------------------------------------------------------------- #
# HMP monitor client (pmemsave only, no guest-state change)
# --------------------------------------------------------------------------- #

class HmpClient:
    """One connection to the QEMU HMP unix socket, drained while connected.

    Fail-closed: only ``pmemsave`` is ever allowed on the wire, so this client
    cannot stop, resume, snapshot or otherwise change guest state even by
    accident.
    """

    PROMPT = b"(qemu)"
    ALLOWED_COMMANDS = {"pmemsave"}

    def __init__(self, sock: socket.socket):
        self.sock = sock
        self.transcript: list[str] = []

    @classmethod
    def connect(cls, sock_path: Path, timeout: float = 30.0) -> "HmpClient":
        s = socket.socket(socket.AF_UNIX)
        s.settimeout(timeout)
        s.connect(str(sock_path))
        client = cls(s)
        banner = client._recv_until_prompt()  # drained, not skipped
        client.transcript.append(banner)
        return client

    def _recv_until_prompt(self) -> str:
        out = b""
        while not out.rstrip().endswith(self.PROMPT):
            d = self.sock.recv(65536)
            if not d:
                raise ConnectionError("HMP socket closed before the prompt")
            out += d
        return out.decode(errors="replace")

    def command(self, cmd: str) -> str:
        head = cmd.split(maxsplit=1)[0] if cmd.split() else ""
        if head not in self.ALLOWED_COMMANDS:
            raise ValueError(
                f"refusing to send {cmd!r}: only {sorted(self.ALLOWED_COMMANDS)} "
                f"is allowed (no guest-state change from this tool)")
        self.sock.sendall((cmd + "\n").encode())
        out = self._recv_until_prompt()
        self.transcript.append(out)
        return out

    def close(self) -> None:
        self.sock.close()


def pmemsave_command(pa: int, size: int, raw_path: Path) -> str:
    """``pmemsave`` HMP command for one framebuffer window (low DRAM alias).

    ``raw_path`` is the file name as QEMU must see it: QEMU resolves it against
    its own working directory, so it must be a bare name.  HMP parses the size
    argument as a C expression, so a ``/`` in the file argument is read as
    division (E9271 section 6); such paths are refused here.
    """
    if pa < 0 or size <= 0:
        raise ValueError(f"bad pmemsave window pa={pa:#x} size={size}")
    if " " in str(raw_path):
        raise ValueError(f"HMP splits on whitespace; path must not contain "
                         f"spaces: {raw_path}")
    # Check the separator in both spellings: ``str()`` uses backslashes on
    # Windows, where ``Path("/Users/x/osd.raw")`` is also not absolute (it has
    # no drive).  ``as_posix()`` keeps the leading ``/`` on both platforms.
    posix = raw_path.as_posix()
    if "/" in str(raw_path) or "/" in posix or posix != raw_path.name:
        raise ValueError(f"HMP reads a '/' in the pmemsave file argument as "
                         f"division; pass a bare file name, not {raw_path}")
    return f"pmemsave {RAM_BASE + pa:#x} {size} {raw_path.name}"


# Region names become file names (<name>.raw) and HMP file arguments.
REGION_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


# --------------------------------------------------------------------------- #
# Regions (preset or ad-hoc)
# --------------------------------------------------------------------------- #

@dataclass
class Region:
    name: str
    pa: int | None
    fmt: str
    width: int
    height: int
    stride_px: int
    source: str
    labels: tuple[str, ...] = ()
    cross_body: bool = False


def region_from_preset(spec: str) -> Region:
    """`NAME` or `NAME:PA` -> Region; presets with pa=None require `:PA`."""
    name, _, pa_text = spec.partition(":")
    if name not in PRESETS:
        raise ValueError(f"unknown preset {name!r}; see `list-presets`")
    p = PRESETS[name]
    if p.cross_body:
        # Cross-body hardware references are for offline a6400 dumps only; the
        # capture mode refuses them, and no a6700 PA can be attached to them.
        raise ValueError(
            f"preset {name!r} is an ILCE-6400 hardware address "
            f"(PA {p.pa:#x}), not an a6700 QEMU framebuffer: convert-only")
    pa = p.pa
    if pa_text:
        pa = parse_int(pa_text, "preset PA")
    if pa is None:
        raise ValueError(
            f"preset {name!r} has no known PA ({p.labels[0]}); "
            f"pass `--preset {name}:<PA>` from the dmm unit-0x403 table")
    return Region(name=p.name, pa=pa, fmt=p.fmt, width=p.width, height=p.height,
                  stride_px=p.stride_px, source=p.source, labels=p.labels)


def parse_region_spec(spec: str) -> Region:
    """Ad-hoc `NAME:PA:FMT:WxH:STRIDE_PX` region."""
    parts = spec.split(":")
    if len(parts) != 5:
        raise ValueError(f"region spec must be NAME:PA:FMT:WxH:STRIDE_PX, "
                         f"got {spec!r}")
    name, pa_text, fmt, geom, stride_text = parts
    if not name or name in PRESETS:
        raise ValueError(f"region name must be a new name, got {name!r}")
    pa = parse_int(pa_text, "region PA")
    try:
        w_text, _, h_text = geom.lower().partition("x")
        width, height = int(w_text), int(h_text)
    except ValueError:
        raise ValueError(f"geometry must be WxH, got {geom!r}") from None
    return Region(name=name, pa=pa, fmt=fmt, width=width, height=height,
                  stride_px=parse_int(stride_text, "region stride"),
                  source="operator-supplied ad-hoc region (no preset provenance)")


def parse_int(text: str, what: str) -> int:
    try:
        v = int(text, 0)
    except ValueError:
        raise ValueError(f"{what} must be an int (0x... allowed), got {text!r}") \
            from None
    if v < 0:
        raise ValueError(f"{what} must be >= 0, got {v:#x}")
    return v


# --------------------------------------------------------------------------- #
# Guest-time guard (early monitor sampling ends the run)
# --------------------------------------------------------------------------- #

def uart_guest_time(path: Path) -> float | None:
    """Newest `[  <seconds>]` timestamp in the last 64 KiB of a UART log.

    Same convention as tools/research/a6700_run.py (a6700_run.UART_TS).
    """
    if not log_exists(path):
        return None
    tail = tail_log_bytes(path, 65536).decode(errors="replace")
    stamps = [float(m.group(1)) for line in tail.splitlines()
              if (m := UART_TS.match(line))]
    return stamps[-1] if stamps else None


def check_guest_time(uart_log: Path | None, assume_ok: bool) -> float | None:
    """Enforce the not-before-guest-6s hazard; returns the guest time or None."""
    if assume_ok:
        return None
    if uart_log is None:
        raise SystemExit(
            "capture is not allowed before guest ~6 s: monitor sampling of the "
            "early window ends the run (A6700_SESSION_SETUP.md section 3).\n"
            "Pass --uart-log <rundir>/uart0.log so the guest time can be "
            "checked, or --assume-guest-past-6s if you have already verified "
            "the boot is past 6 s another way.")
    t = uart_guest_time(uart_log)
    if t is None:
        raise SystemExit(
            f"no `[ <s>]` timestamp found in {uart_log}; cannot check the "
            f"guest-time guard. Use --assume-guest-past-6s only if the boot is "
            f"known to be past {MIN_GUEST_TIME} s.")
    if t < MIN_GUEST_TIME:
        raise SystemExit(
            f"guest time {t} s < {MIN_GUEST_TIME} s: refusing to sample the "
            f"monitor in the early window (it ends the run; "
            f"A6700_SESSION_SETUP.md section 3).")
    return t


# --------------------------------------------------------------------------- #
# Convert / capture
# --------------------------------------------------------------------------- #

@dataclass
class ConvertResult:
    png_path: Path
    analysis: dict
    raw_sha256: str
    raw_bytes: int
    extra_bytes: int = 0
    receipt_path: Path | None = None


def convert_raw(raw: bytes, fmt: str, width: int, height: int, stride_px: int,
                out_png: Path, name: str = "framebuffer",
                receipt: Path | None = None,
                extra: dict | None = None) -> ConvertResult:
    rgba = convert_to_rgba(raw, fmt, width, height, stride_px)
    write_png(out_png, rgba, width, height)
    analysis = analyze_buffer(raw, fmt, width, height, stride_px)
    result = ConvertResult(
        png_path=out_png, analysis=analysis,
        raw_sha256=hashlib.sha256(raw).hexdigest(), raw_bytes=len(raw),
        extra_bytes=len(raw) - stride_px * require_format(fmt) * height,
        receipt_path=receipt)
    if receipt is not None:
        payload = {
            "tool": "tools/research/a6700_fbdump.py",
            "mode": "convert",
            "name": name,
            "format": fmt,
            "width": width,
            "height": height,
            "stride_px": stride_px,
            "raw_bytes": len(raw),
            "raw_sha256": result.raw_sha256,
            "png": str(out_png),
            "analysis": analysis,
        }
        if extra:
            payload.update(extra)
        Path(receipt).write_text(json.dumps(payload, indent=2) + "\n")
    return result


def describe(result: ConvertResult, name: str, fmt: str, width: int,
             height: int, stride_px: int) -> None:
    a = result.analysis
    print(f"{name}: raw {result.raw_bytes} B sha256={result.raw_sha256}")
    print(f"{name}: {width}x{height} {fmt}, stride {stride_px} px")
    if result.extra_bytes:
        print(f"{name}: NOTE raw file has {result.extra_bytes} extra bytes "
              f"beyond stride*height*bpp (kept, not converted)")
    print(f"{name}: all_zero={a['all_zero']} uniform={a['uniform']} "
          f"first_pixel={a['first_pixel']} "
          f"nonzero_pixels={a['nonzero_pixels']}/{a['total_pixels']}")
    if a["all_zero"]:
        print(f"{name}: nothing drawn (buffer is all zero)")
    elif a["uniform"]:
        print(f"{name}: uniform fill only ({a['first_pixel']}), no content")


def capture(client: HmpClient, regions: list[Region], out_dir: Path,
            guest_time: float | None,
            qemu_cwd: Path | None = None) -> list[ConvertResult]:
    """pmemsave every region over the connected monitor, then convert.

    HMP resolves the pmemsave file name against the QEMU process's working
    directory (``qemu_cwd``), which this client cannot change.  So the file name
    sent is bare: when ``out_dir`` is ``qemu_cwd`` it is ``<name>.raw`` itself;
    otherwise QEMU writes ``fbdump-stage-<name>.raw`` into ``qemu_cwd`` (a name
    that must not already exist) and the verified file is moved to
    ``out_dir/<name>.raw``.  The receipt records both locations.

    Only ``pmemsave`` is sent (see HmpClient.command); the guest keeps running
    and the dump may tear mid-frame, which is inherent to a live observer.
    """
    if not regions:
        raise ValueError("no regions to capture: pass --preset/--region/--pa")
    if qemu_cwd is None:
        raise ValueError("qemu_cwd is required: the directory the QEMU process "
                         "runs in (HMP resolves relative file names there)")
    out_dir = Path(out_dir).resolve()
    qemu_cwd = Path(qemu_cwd).resolve()
    if not qemu_cwd.is_dir():
        raise ValueError(f"qemu_cwd {qemu_cwd} is not a directory")
    out_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for r in regions:
        if r.cross_body:
            raise ValueError(
                f"region {r.name!r} is a cross-body (ILCE-6400 hardware) "
                f"reference; refusing to pmemsave it from an a6700 QEMU")
        if r.pa is None:
            raise ValueError(f"region {r.name!r} has no PA")
        if not REGION_NAME.match(r.name):
            raise ValueError(f"region name {r.name!r} must match "
                             f"{REGION_NAME.pattern} (it becomes a file name)")
        bpp = require_format(r.fmt)
        size = r.stride_px * bpp * r.height
        final_raw = out_dir / f"{r.name}.raw"
        if final_raw.parent == qemu_cwd:
            hmp_name, staged = final_raw.name, False
        else:
            hmp_name, staged = f"fbdump-stage-{r.name}.raw", True
        qemu_file = qemu_cwd / hmp_name
        if qemu_file.exists():
            raise RuntimeError(
                f"{r.name}: {qemu_file} already exists; refusing to let "
                f"pmemsave overwrite it")
        cmd = pmemsave_command(r.pa, size, Path(hmp_name))
        print(f"{r.name}: {cmd}"
              + (f"  (QEMU cwd {qemu_cwd}; moved to {final_raw})" if staged
                 else ""))
        client.command(cmd)
        if not qemu_file.exists():
            raise RuntimeError(
                f"{r.name}: pmemsave produced no file at {qemu_file} (is "
                f"--qemu-cwd the directory QEMU runs in?; transcript tail: "
                f"{client.transcript[-1][-200:]!r})")
        if staged:
            shutil.move(str(qemu_file), str(final_raw))
        raw_path = final_raw
        raw = raw_path.read_bytes()
        if len(raw) != size:
            raise RuntimeError(
                f"{r.name}: pmemsave produced {len(raw)} bytes, expected "
                f"{size}")
        result = convert_raw(
            raw, r.fmt, r.width, r.height, r.stride_px,
            out_dir / f"{r.name}.png", name=r.name,
            receipt=out_dir / f"{r.name}.receipt.json",
            extra={
                "mode": "capture",
                "pa": f"0x{r.pa:x}",
                "ram_base": f"0x{RAM_BASE:x}",
                "pmemsave_command": cmd,
                "hmp_file": hmp_name,
                "qemu_cwd": str(qemu_cwd),
                "staged_from": str(qemu_file) if staged else None,
                "source": r.source,
                "labels": list(r.labels),
                "guest_time_s": guest_time,
                "hmp_transcript": client.transcript,
            })
        results.append(result)
        describe(result, r.name, r.fmt, r.width, r.height, r.stride_px)
    return results


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def _add_geometry_args(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("--format", dest="fmt", choices=sorted(FORMATS))
    ap.add_argument("--width", type=int)
    ap.add_argument("--height", type=int)
    ap.add_argument("--stride", type=int, dest="stride_px",
                    help="stride in pixels (default: --width)")


def _geometry_from(args: argparse.Namespace, preset: Preset | None
                   ) -> tuple[str, int, int, int]:
    fmt = args.fmt or (preset.fmt if preset else None)
    width = args.width if args.width is not None else (preset.width if preset else None)
    height = args.height if args.height is not None \
        else (preset.height if preset else None)
    stride = args.stride_px if args.stride_px is not None \
        else (preset.stride_px if preset else None)
    if stride is None and width is not None:
        stride = width  # documented surface contract: stride = width (libObj)
    if fmt is None or width is None or height is None or stride is None:
        raise SystemExit(
            "geometry incomplete: pass --format/--width/--height (stride "
            "defaults to width) or --preset NAME")
    if stride < width:
        raise SystemExit(f"stride {stride} px < width {width} px")
    return fmt, width, height, stride


def cmd_convert(args: argparse.Namespace) -> int:
    raw_path = Path(args.raw)
    raw = raw_path.read_bytes()
    preset = PRESETS.get(args.preset) if args.preset else None
    if args.preset and preset is None:
        raise SystemExit(f"unknown preset {args.preset!r}; see `list-presets`")
    fmt, width, height, stride = _geometry_from(args, preset)
    name = args.name or (preset.name if preset else raw_path.stem)
    if preset is not None:
        print(f"{name}: preset {preset.name} -- {preset.source}")
        for label in preset.labels:
            print(f"{name}: {label}")
    out_png = Path(args.out)
    if " " in str(out_png):
        raise SystemExit("refusing: PNG path contains a space")
    receipt = Path(args.receipt) if args.receipt else None
    result = convert_raw(raw, fmt, width, height, stride, out_png, name=name,
                        receipt=receipt,
                        extra=None if preset is None else {
                            "preset": preset.name,
                            "source": preset.source,
                            "labels": list(preset.labels),
                        })
    describe(result, name, fmt, width, height, stride)
    print(f"{name}: wrote {out_png}"
          + (f" and {receipt}" if receipt else ""))
    return 0


def cmd_capture(args: argparse.Namespace) -> int:
    regions: list[Region] = []
    preset_specs = list(args.preset or [])
    pa_completed_preset = False
    if args.pa is not None and preset_specs:
        # `--preset NAME --pa PA` fills one preset's unknown PA.
        if len(preset_specs) != 1 or ":" in preset_specs[0]:
            raise SystemExit("--pa can complete at most one --preset and must "
                             "not repeat a PA already given as NAME:PA")
        regions.append(region_from_preset(f"{preset_specs[0]}:{args.pa:#x}"))
        preset_specs = []
        pa_completed_preset = True
    for spec in preset_specs:
        regions.append(region_from_preset(spec))
    for spec in args.region or []:
        regions.append(parse_region_spec(spec))
    if args.pa is not None and not pa_completed_preset:
        if args.region:
            raise SystemExit("--pa defines one ad-hoc region; use --region "
                             "specs when capturing several regions")
        fmt = args.fmt
        if fmt is None or args.width is None or args.height is None:
            raise SystemExit(
                "ad-hoc --pa region needs --format/--width/--height "
                "(--stride defaults to width)")
        regions.append(Region(
            name=args.name or f"fb-{args.pa:#x}", pa=args.pa, fmt=fmt,
            width=args.width, height=args.height,
            stride_px=args.stride_px or args.width,
            source="operator-supplied ad-hoc region"))
    if not regions:
        raise SystemExit("nothing to capture: pass --preset NAME[:PA] and/or "
                         "--region NAME:PA:FMT:WxH:STRIDE_PX and/or --pa")
    guest_time = check_guest_time(
        Path(args.uart_log) if args.uart_log else None,
        args.assume_guest_past_6s)
    out_dir = Path(args.out_dir)
    if " " in str(out_dir):
        raise SystemExit("refusing: out-dir path contains a space (kept as a "
                         "conservative rule; the HMP name is staged, see "
                         "--qemu-cwd)")
    qemu_cwd = Path(args.qemu_cwd) if args.qemu_cwd else Path.cwd()
    if not qemu_cwd.is_dir():
        raise SystemExit(f"--qemu-cwd {qemu_cwd} is not a directory")
    sock_path = Path(args.hmp_socket)
    if not sock_path.exists():
        raise SystemExit(f"no HMP socket at {sock_path} (a6700_run creates "
                         f"rundir/hmp.sock only for snapshot runs)")
    client = HmpClient.connect(sock_path, timeout=args.timeout)
    try:
        results = capture(client, regions, out_dir, guest_time,
                          qemu_cwd=qemu_cwd)
    finally:
        client.close()
    print(f"captured {len(results)} region(s) into {out_dir}; "
          f"guest_time={guest_time}")
    return 0


def cmd_list_presets(_args: argparse.Namespace) -> int:
    for p in PRESETS.values():
        pa = f"0x{p.pa:x}" if p.pa is not None else "[U] (pass :PA)"
        print(f"{p.name}: pa={pa} fmt={p.fmt} {p.width}x{p.height} "
              f"stride={p.stride_px} px")
        print(f"  source: {p.source}")
        for label in p.labels:
            print(f"  {label}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python3 -m tools.research.a6700_fbdump",
        description="Stage-0 framebuffer -> PNG tool for the sony-a6700 "
                    "QEMU machine (display-output-path.md section 4).")
    sub = ap.add_subparsers(dest="mode", required=True)

    c = sub.add_parser("convert", help="convert a raw pmemsave dump to PNG")
    c.add_argument("raw", help="raw framebuffer dump (pmemsave output)")
    c.add_argument("--out", required=True, help="output PNG path")
    c.add_argument("--preset", help="take geometry/format from this preset "
                                    "(PA is not used in convert mode)")
    c.add_argument("--name", help="region name used in the report/receipt")
    c.add_argument("--receipt", help="write a JSON receipt to this path")
    _add_geometry_args(c)
    c.set_defaults(fn=cmd_convert)

    p = sub.add_parser("capture", help="pmemsave + convert over a live HMP "
                                       "socket (read-only for the guest)")
    p.add_argument("hmp_socket", help="path to the QEMU HMP unix socket "
                                       "(<rundir>/hmp.sock)")
    p.add_argument("--out-dir", required=True)
    p.add_argument("--preset", action="append",
                   help="preset NAME or NAME:PA (repeatable); a6700 presets "
                        "have no static PA and require :PA")
    p.add_argument("--region", action="append",
                   help="ad-hoc region NAME:PA:FMT:WxH:STRIDE_PX (repeatable)")
    p.add_argument("--pa", type=lambda s: parse_int(s, "--pa"),
                   help="single ad-hoc region PA (with --format/--width/"
                        "--height) or the PA for one --preset")
    p.add_argument("--name", help="name for a single --pa region")
    p.add_argument("--uart-log",
                   help="<rundir>/uart0.log; capture refuses guest time < 6 s")
    p.add_argument("--assume-guest-past-6s", action="store_true",
                   help="skip the guest-time guard; only with an independent "
                        "verification that the boot is past 6 s")
    p.add_argument("--qemu-cwd",
                   help="directory the QEMU process was started in (HMP "
                        "resolves pmemsave file names there); default: the "
                        "current directory. Files are staged there when "
                        "--out-dir differs from it.")
    p.add_argument("--timeout", type=float, default=30.0)
    _add_geometry_args(p)
    p.set_defaults(fn=cmd_capture)

    l = sub.add_parser("list-presets", help="print the documented "
                                            "framebuffer presets")
    l.set_defaults(fn=cmd_list_presets)

    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
