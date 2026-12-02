"""Build the E9451 [A] AP Backup key-table overlay (LOOKAHEAD, opt-in input).

The AP Backup.bin key unit that input.ko loads (map A, file offset 0x74284,
6 records: the control-wheel ADC keys and CUSTOM) has no FRONT (type 4)
records, so input.ko never polls the front-key service 0x90280132 and MENU /
PLAY / POWER cannot occur (E9450).  The retail table (map B, file offset
0x155944, 42 records) has the FRONT records but no control-wheel keys.

This tool writes a NEW file: a byte copy of Backup.bin whose map A unit is
rewritten as a composite of map A's 6 records plus map B's 7 FRONT records
(27..33).  Map B's GPIO dial keys (records 0..26) and VGRIP records (34..41,
service 0x918A04D1 has no decoded CP server) are deliberately left out: they
have no modelled producer.  The original Backup.bin is never modified.  Both
the input and the output are SHA-256 pinned; a mismatch exits non-zero.

Usage (from the repository root):
    python -m tools.research.a6700_backup_keys_overlay [--out PATH]
"""

from __future__ import annotations

import argparse
import hashlib
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "artifacts" / "a6700-boot" / "run" / "fat" / "Backup.bin"
OUT = ROOT / "artifacts" / "a6700-boot" / "keys" / "Backup-keys-overlay-e9451.bin"
SRC_SHA256 = "63a1f044ff435c8cf8401233ec93828c19fd846676ec833b1a4c3215f8a25823"
OUT_SHA256 = "0f5a8efe8e47d0cbf620d9fa0d6411c088459474cf07ab982a4609a42569c363"  # E9451

MAP_A = 0x74284     # unit item (BIN! header), item length 0x1218
MAP_B = 0x155944
ITEM_LEN = 0x1218
REC = 64
HDR = 0x18
TRAILER = 0x30
MAP_A_N = 6
MAP_B_N = 42
FRONT = range(27, 34)   # map B type-4 records: POWER PLAY MENU 0x70d5 0x7094 0x70f2 0x71c8


def _unit(b: bytes, off: int, n: int) -> list[bytes]:
    magic, area, infra, eff, sets, setsz = struct.unpack_from("<4sIIIII", b, off)
    want = HDR + n * REC + TRAILER
    if magic != b"BIN!" or area != want or eff != want or infra != 1 or sets != 1 \
            or setsz != n * REC:
        raise SystemExit(f"unit at 0x{off:x}: unexpected header {magic!r} 0x{area:x} "
                         f"{infra} 0x{eff:x} {sets} 0x{setsz:x}")
    return [b[off + HDR + i * REC: off + HDR + (i + 1) * REC] for i in range(n)]


def build(src: bytes) -> bytes:
    a = _unit(src, MAP_A, MAP_A_N)
    bmap = _unit(src, MAP_B, MAP_B_N)
    recs = a + [bmap[i] for i in FRONT]
    for i in FRONT:
        if struct.unpack_from("<I", bmap[i], 4)[0] != 4:
            raise SystemExit(f"map B record {i} is not type 4 (FRONT)")
    n = len(recs)
    area = HDR + n * REC + TRAILER
    unit = struct.pack("<4sIIIII", b"BIN!", area, 1, area, 1, n * REC) + b"".join(recs)
    unit += bytes(ITEM_LEN - len(unit))
    out = bytearray(src)
    out[MAP_A:MAP_A + ITEM_LEN] = unit
    return bytes(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    src = SRC.read_bytes()
    sha = hashlib.sha256(src).hexdigest()
    if sha != SRC_SHA256:
        print(f"input {SRC} sha256 {sha} != pinned {SRC_SHA256}", file=sys.stderr)
        return 2
    out = build(src)
    osha = hashlib.sha256(out).hexdigest()
    if OUT_SHA256 is not None and osha != OUT_SHA256:
        print(f"output sha256 {osha} != pinned {OUT_SHA256}", file=sys.stderr)
        return 3
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(out)
    print(f"wrote {args.out} sha256 {osha} (input {sha}); unit 0x{MAP_A:x}: "
          f"{MAP_A_N} map-A + {len(FRONT)} map-B FRONT records")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
