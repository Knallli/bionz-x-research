"""CAM_INIT Backup overlay: derived CP config-blob inputs (E9297 option A, E9300, E9311/E9312).

No measured Backup is ever written. ``make`` copies a measured base (mapB by default, the
E9218 patched file every CP run uses; or the stock file) and changes exactly the eight payload
bytes of each selected BK4 map-A item (module ``0xFA``, type 8) from the all-ones sentinel:

- item ``0x6C`` -> ``0x5_00000000`` (E9297 option A). Window 0 of the CP window table at
  ``0x00CD0960`` translates that value to ``0x80000000``, which the QEMU model maps as RAM
  (``cp.memcfg3``).
- item ``0x7B`` -> ``0x8_09139000``. This is the map-B payload the same volume carries
  (E9311 sections 3.2/8: bytes ``00 90 13 09 08 00 00 00``, identical in all six full map-B
  copies). Window row 1 (src ``0x8_00000000``, dst 0, len ``0x80000000``) maps it to
  ``P = 0x09139000`` in CP DRAM. It is a measured value copied from the same store, not a
  chosen address. ``--items 6c,7b`` writes both in one overlay.

``check`` is the static half of the acceptance: it reports whether the item's payload falls
in one of the four window records. For ``0x6C`` the consumer is ``FUN_0044C4D0``; for
``0x7B`` it is ``IdtTopCheckSaVersion`` (``0x002F9550``), whose match path calls the
MMU-walk gate ``FUN_005F278C`` and then requires ``u16[P] == 0x003D``. It does not run QEMU
and does not show whether the gate accepts the translated address, nor what is at ``P``;
those are runtime questions (E9300 section 4, E9311 sections 6/9).

No camera, USB, SD, or service-mode access. Reads and writes only the paths it is given.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import struct
import sys
from pathlib import Path

from project_paths import PROJECT_ROOT

STOCK_BACKUP = PROJECT_ROOT / "artifacts" / "a6700-boot" / "run" / "fat" / "Backup.bin"
MAPB_BACKUP = (PROJECT_ROOT / "artifacts" / "a6700-boot" / "analysis" / "cp-preload-smoke"
               / "Backup-mapB.bin")
CP_IMAGE = PROJECT_ROOT / "artifacts" / "a6700-boot" / "cp-fw" / "cpapp-b.bin"
DEFAULT_OUT = (PROJECT_ROOT / "artifacts" / "a6700-boot" / "analysis" / "caminit-overlay"
               / "Backup-caminit-overlay-mapB.bin")
DEFAULT_OUT_7B = (PROJECT_ROOT / "artifacts" / "a6700-boot" / "analysis" / "caminit-overlay"
                  / "Backup-caminit-overlay-6c7b-mapB.bin")

# [O] E9297 section 1: identities of the inputs the static check was measured on.
STOCK_SHA256 = "63a1f044ff435c8cf8401233ec93828c19fd846676ec833b1a4c3215f8a25823"
# [O] E9218 section 1: mapB = stock with 8 bytes at file 0x70364 changed from {0x110C4000, 4}
# to {0x09A08E00, 8}. Every CP run since E9218 uses mapB, and CAM_INIT is reached only with it
# (E9300 section 3): the stock base aborts earlier in INIT1.
MAPB_SHA256 = "dd90714328fc9eccadf10567c4fefef4a472c1de1774d79e5121a4b287de123e"
# Measured bases accepted by `make`; the label is recorded in the output.
BASE_BACKUPS = {STOCK_SHA256: "stock", MAPB_SHA256: "mapB (E9218)"}
CP_SHA256 = "61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559"
STOCK_SIZE = 2351065

CP_BASE = 0x108000            # Ghidra address = file offset + CP_BASE (E9297 section 1)
WINDOW_TABLE = 0x00CD0960     # four 0x20-byte records (E9297 section 4)
WINDOW_COUNT = 4
MODULE, ITEM = 0xFA, 0x6C     # BK4 map-A item 0x00FA006C
SENTINEL = b"\xff" * 8        # the all-ones "absent" payload in the captured file [O]
OVERLAY_VALUE = 0x5_0000_0000  # window 0 src -> 0x80000000 (E9297 option A)
ITEM_7B = 0x7B
# [O] E9311 sections 3.2/8: the chained (map-B) block of the same volume carries
# 00 90 13 09 08 00 00 00 for item 0x00FA007B in all six full copies; window row 1 maps it to
# P = 0x09139000. Written here only as that measured alternative, never a chosen address.
OVERLAY_VALUE_7B = 0x8_09139000
# Each overlay item: BK4 module/item, the derived payload, and the consumer text `check` prints.
OVERLAY_ITEMS = {
    "6c": {"module": MODULE, "item": ITEM, "value": OVERLAY_VALUE,
           "null_path": "FUN_0044C4D0 takes the NULL path (str r1,[r0]) at 0x0044C536",
           "match_path": "NULL path not taken by this resolver"},
    "7b": {"module": MODULE, "item": ITEM_7B, "value": OVERLAY_VALUE_7B,
           "null_path": ("IdtTopCheckSaVersion (0x002F9550) takes the NULL path "
                         "(ldr r1,[r0]) at 0x002F95A6"),
           "match_path": ("IdtTopCheckSaVersion calls FUN_005F278C, then reads u16[P] "
                          "and requires 0x003D")},
}
DEFAULT_ITEMS = ("6c",)

_SHA256_RE = re.compile(r"[0-9a-f]{64}")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _u16(buf: bytes, off: int) -> int:
    return struct.unpack_from("<H", buf, off)[0]


def _u32(buf: bytes, off: int) -> int:
    return struct.unpack_from("<I", buf, off)[0]


def _u64(buf: bytes, off: int) -> int:
    return struct.unpack_from("<Q", buf, off)[0]


def locate_item(backup: bytes, module: int = MODULE, item: int = ITEM) -> dict:
    """Locate a BK4 map-A item record and its payload (E9231 section 2.2, E9297 section 4).

    The first BK4 header must be at file offset 0 (magic at +0xC, E9297 section 1);
    otherwise the layout is not the one measured and the function refuses.
    """
    if backup[0xC:0x10] != b"BK4\x00":
        raise ValueError("Backup has no BK4 header at file offset 0 (magic at +0xC)")
    bk4 = 0
    count = _u32(backup, bk4 + 0x10)
    dent = bk4 + 0x100 + 6 * module
    n, first = _u16(backup, dent), _u32(backup, dent + 2)
    if item >= n:
        raise ValueError(f"item {item:#x} outside module {module:#x} directory (n={n:#x})")
    rec = bk4 + 0x100 + 6 * count + 6 * (first + item)
    w = _u32(backup, rec + 2)
    off24, typ = w & 0xFFFFFF, w >> 24
    payload = bk4 + off24
    return {"record_offset": rec, "record_bytes": backup[rec:rec + 6].hex(" "),
            "off24": off24, "type": typ, "payload_offset": payload,
            "payload": backup[payload:payload + 8]}


def _item_spec(name: str) -> dict:
    try:
        return OVERLAY_ITEMS[name]
    except KeyError:
        raise ValueError(f"unknown overlay item {name!r}; "
                         f"known: {', '.join(sorted(OVERLAY_ITEMS))}") from None


def parse_items(text: str) -> tuple[str, ...]:
    """``--items`` value: ``6c``, ``7b`` or ``6c,7b`` (order-free, no duplicates)."""
    names = tuple(part.strip().lower() for part in
                  text.replace("+", ",").split(",") if part.strip())
    if not names:
        raise SystemExit("--items needs at least one item (6c, 7b)")
    if len(set(names)) != len(names):
        raise SystemExit(f"--items names an item twice: {text}")
    for name in names:
        if name not in OVERLAY_ITEMS:
            raise SystemExit(f"unknown --items entry {name!r}; "
                             f"known: {', '.join(sorted(OVERLAY_ITEMS))}")
    return names


def make_overlay_items(stock: bytes,
                       names: tuple[str, ...] = DEFAULT_ITEMS) -> tuple[bytes, list[dict]]:
    """Return (overlay bytes, per-item info). Refuses anything but the measured sentinels.

    Every selected item must be a type-8 record holding the all-ones sentinel; each item's
    8-byte payload is replaced by its derived value. The changed byte set must be exactly the
    union of the selected payload ranges, so no other byte of the measured base can move.
    """
    new = bytearray(stock)
    infos, ranges = [], []
    for name in names:
        spec = _item_spec(name)
        info = locate_item(stock, spec["module"], spec["item"])
        if info["type"] != 8:
            raise ValueError(f"item {name}: record type {info['type']} is not 8 "
                             "(FUN_00BCCEDA accepts only 8)")
        if info["payload"] != SENTINEL:
            raise ValueError(f"item {name}: payload is {info['payload'].hex(' ')}, not the "
                             "all-ones sentinel; refusing to overlay an unexpected value")
        off = info["payload_offset"]
        payload = struct.pack("<Q", spec["value"])
        new[off:off + 8] = payload
        ranges.append((off, off + 8))
        infos.append(dict(info, item_name=name, item=spec["item"],
                          changed_offset=off, changed_length=8,
                          old=SENTINEL.hex(" "), new=payload.hex(" ")))
    ranges.sort()
    for (_, end), (start, _) in zip(ranges, ranges[1:]):
        if start < end:
            raise ValueError(f"overlay items overlap at 0x{start:x}")
    changed = [i for i in range(len(stock)) if stock[i] != new[i]]
    if changed != [i for start, end in ranges for i in range(start, end)]:
        raise ValueError(f"overlay changes {len(changed)} bytes, not the "
                         f"{sum(end - start for start, end in ranges)} payload bytes")
    return bytes(new), infos


def make_overlay(stock: bytes) -> tuple[bytes, dict]:
    """Single-item (0x6C) overlay, the E9300 behaviour and output."""
    overlay, infos = make_overlay_items(stock, ("6c",))
    return overlay, infos[0]


def read_windows(cp_image: bytes) -> list[tuple[int, int, int]]:
    """(src, length, dst) of the four records at 0xCD0960 (E9297 section 4)."""
    base = WINDOW_TABLE - CP_BASE
    out = []
    for i in range(WINDOW_COUNT):
        r = base + 0x20 * i
        out.append((_u64(cp_image, r), _u64(cp_image, r + 0x18), _u64(cp_image, r + 8)))
    return out


def window_hit(value: int, windows: list[tuple[int, int, int]]) -> tuple[int, int] | None:
    for i, (src, length, dst) in enumerate(windows):
        if src <= value < src + length:
            return i, value - src + dst
    return None


def diagnose(backup: bytes, cp_image: bytes, name: str = "6c") -> dict:
    spec = _item_spec(name)
    info = locate_item(backup, spec["module"], spec["item"])
    value = _u64(backup, info["payload_offset"]) if info["type"] == 8 else 0
    hit = window_hit(value, read_windows(cp_image))
    return {**info, "item_name": name, "payload": info["payload"].hex(" "), "value": value,
            "window": None if hit is None else {"index": hit[0], "dst": hit[1]}}


def verify_overlay_pin(path: Path | str | None, sha: str | None,
                       stock: Path = STOCK_BACKUP) -> Path | None:
    """Fail-closed check of ``--cp-backup-overlay`` / ``--cp-backup-overlay-sha256``.

    Both or neither: an overlay needs a pinned hash, and a pin without an overlay is refused.
    The overlay must be a different file from the stock Backup, and its path must not contain
    ',' or ';' (it is embedded in the QEMU option string).
    """
    if path is None and sha is None:
        return None
    if path is None or sha is None:
        raise SystemExit("--cp-backup-overlay and --cp-backup-overlay-sha256 must be given together")
    if not _SHA256_RE.fullmatch(sha):
        raise SystemExit(f"--cp-backup-overlay-sha256 must be 64 lowercase hex digits: {sha}")
    p = Path(path).resolve()
    if "," in str(p) or ";" in str(p):
        raise SystemExit(f"--cp-backup-overlay path must not contain ',' or ';': {p}")
    if p in (stock.resolve(), MAPB_BACKUP.resolve()):
        raise SystemExit("--cp-backup-overlay must not be a measured Backup (stock or mapB)")
    if not p.is_file():
        raise SystemExit(f"--cp-backup-overlay not found: {p}")
    actual = sha256(p.read_bytes())
    if actual != sha:
        raise SystemExit(f"--cp-backup-overlay sha256 mismatch: pinned {sha}, file {actual}")
    return p


def _cmd_make(args: argparse.Namespace) -> int:
    names = parse_items(args.items)
    base_path = Path(args.base).resolve()
    out = (Path(args.out).resolve() if args.out
           else (DEFAULT_OUT_7B if "7b" in names else DEFAULT_OUT))
    if out == base_path or out in (STOCK_BACKUP.resolve(), MAPB_BACKUP.resolve()):
        raise SystemExit("refusing to write the overlay over a measured Backup")
    if out.exists():
        raise SystemExit(f"{out} exists; refusing to overwrite")
    base = base_path.read_bytes()
    base_sha = sha256(base)
    label = BASE_BACKUPS.get(base_sha)
    if label is None:
        raise SystemExit(f"base sha256 {base_sha} is not a measured Backup "
                         f"({', '.join(BASE_BACKUPS)}); refusing")
    print(f"base    sha256 {base_sha}  {label}  {base_path}")
    # When the base is the mapB file, show the stock file's identity too and verify both are
    # unchanged after the write. The synthetic-base tests patch BASE_BACKUPS, so this branch
    # reads no measured file there.
    stock_sha = None
    if base_sha == MAPB_SHA256 and STOCK_BACKUP.is_file():
        stock_sha = sha256(STOCK_BACKUP.read_bytes())
        if stock_sha != STOCK_SHA256:
            raise SystemExit(f"stock Backup sha256 is {stock_sha}, not the measured {STOCK_SHA256}")
        print(f"stock   sha256 {stock_sha}  {STOCK_BACKUP}")
    overlay, infos = make_overlay_items(base, names)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "xb") as f:  # exclusive create
        f.write(overlay)
    print(f"overlay sha256 {sha256(overlay)}  {out}")
    for info in infos:
        print(f"changed offset 0x{info['changed_offset']:x} length {info['changed_length']} "
              f"(record {info['record_bytes']} type {info['type']}): "
              f"{info['old']} -> {info['new']}")
    if sha256(base_path.read_bytes()) != base_sha:
        raise SystemExit(f"base {base_path} changed during the overlay write")
    print(f"base unchanged sha256 {base_sha}  {base_path}")
    if stock_sha is not None:
        if sha256(STOCK_BACKUP.read_bytes()) != stock_sha:
            raise SystemExit(f"stock {STOCK_BACKUP} changed during the overlay write")
        print(f"stock unchanged sha256 {stock_sha}  {STOCK_BACKUP}")
    return 0


# --------------------------------------------------------------------------- make-adam (E9428)
#
# [A] input (E9423 section 5 "prerequisite input"): the retail map A (block 0) is ASSUMED to
# carry the map-B (block 1) values of the Adam ids below; which component writes the retail
# map A is [U] (E9219). The CP reads these ids only through map A (0xBCD466) [O, E9423 s2].
#
# - In place: the six Adam pin ids of module 0xF9 (type-4 records whose map-A payload is the
#   all-ones value) take the map-B payload (E9423 section 2: P8.4, P9.7, P9.4).
# - Appended: modules 0x2F0, 0x2F1 and 0x30C have no map-A records (directory n = 0). Their
#   map-B record runs (21 records: the seven ids below plus the 14 absent 0x2F1 items 2..0xF,
#   copied as the same 0xFFFFFFFF words) are appended to the record array; their payload span
#   is copied verbatim. The record array grows, so every map-A payload moves by one 32-byte
#   aligned shift and every present record offset is rebased by it (map A has 8 bytes of slack
#   at 0x37B58..0x37B60, E9423 section 5). Header +0x18/+0x1C (size words) are rewritten; the
#   span round4k(+0x18 + +0x1C) and so the block-1 offset do not change. The +0x20 word is
#   kept: E9233 found no reader of it [O-neg]. [A] No map-A payload holds a block-relative
#   offset (only record offsets are rebased).
CONFIG_E_SHA256 = "3b6c1c4dcc8ddb91b30df25462bed182bd17bc2eb7bec3aa2cf50944b77d729e"
ADAM_BASES = {CONFIG_E_SHA256: "config E (6c7b mapB, E9394)", **BASE_BACKUPS}
DEFAULT_OUT_ADAM = (PROJECT_ROOT / "artifacts" / "a6700-boot" / "analysis" / "caminit-overlay"
                    / "Backup-caminit-overlay-6c7b-mapB-adam.bin")
ADAM_PIN_IDS = (0xF90B0C, 0xF90B0D, 0xF90B14, 0xF90B15, 0xF90B12, 0xF90B13)
ADAM_APPEND_MODULES = (0x2F0, 0x2F1, 0x30C)
ADAM_APPEND_IDS = (0x02F00000, 0x02F10000, 0x02F10001, 0x02F10010, 0x02F10011, 0x02F10012,
                   0x030C0000)
ADAM_IDS = ADAM_PIN_IDS + ADAM_APPEND_IDS
_ABSENT = 0xFFFFFFFF


def _payload_len(blk: bytes, off: int, typ: int) -> int:
    """Byte length of one payload: the type byte, or the u16 indirection of types 0/0xFF."""
    if typ in (0x00, 0xFF):
        return (4 if typ == 0 else 2) + _u16(blk, off)
    return typ


def adam_values(data: bytes, block: int = 0) -> dict[int, bytes | None]:
    """Payload bytes of every Adam id through one block (None = absent)."""
    from tools.research.cp_volume import Volume
    blk = Volume(data).blocks[block]
    out: dict[int, bytes | None] = {}
    for rid in ADAM_IDS:
        mod, item = rid >> 16, rid & 0xFFFF
        entry = blk.directory()[mod]
        if item >= entry.count:
            out[rid] = None
            continue
        rec = blk.record(entry.first_index + item)
        raw = _u32(data, rec.offset + 2)
        if raw == _ABSENT:
            out[rid] = None
            continue
        off = blk.offset + rec.data_offset
        out[rid] = bytes(data[off:off + _payload_len(data[blk.offset:], rec.data_offset, rec.type)])
    return out


def make_adam_overlay(base: bytes) -> tuple[bytes, dict]:
    """Rebuild block 0 (map A) with the Adam records of block 1 (map B). Fail-closed."""
    from tools.research.cp_volume import Volume
    vol = Volume(base)
    if len(vol.blocks) < 2:
        raise ValueError("Backup has no map-B block")
    a, b = vol.blocks[0], vol.blocks[1]
    if a.offset != 0 or b.offset != a.header.span:
        raise ValueError("block layout is not the measured one (block 1 at block 0 span)")
    old_lo, old_hi, span = a.header.size_lo, a.header.size_hi, a.header.span
    old_rec_end = a.records_offset + a.record_count * 6
    if old_lo != (old_rec_end + 31) & ~31 or any(base[old_rec_end:old_lo]):
        raise ValueError("block-0 size word +0x18 is not the 32-aligned zero-padded record end")
    if any(base[old_lo + old_hi:span]):
        raise ValueError("block-0 tail after the payloads is not zero")
    work = bytearray(base)
    info: dict = {"pins": [], "appended": [], "absent_copied": 0}
    # 1. pins, in place (before the move)
    for rid in ADAM_PIN_IDS:
        la, lb = a.lookup(rid), b.lookup(rid)
        if not la.found or not lb.found:
            raise ValueError(f"id {rid:#x}: record missing in map A or map B")
        if la.record.type != 4 or lb.record.type != 4:
            raise ValueError(f"id {rid:#x}: types {la.record.type}/{lb.record.type}, not 4/4")
        pa, pb = la.payload_offset, lb.payload_offset
        if base[pa:pa + 4] != b"\xff" * 4:
            raise ValueError(f"id {rid:#x}: map-A payload {base[pa:pa + 4].hex()} is not all-ones")
        work[pa:pa + 4] = base[pb:pb + 4]
        info["pins"].append({"id": rid, "offset": pa, "old": "ffffffff",
                             "new": base[pb:pb + 4].hex()})
    # 2. map-B record runs of the appended modules
    new_recs: list[tuple[int, int]] = []   # (tag, raw word) with B-relative offsets for now
    dir_updates = []
    for mod in ADAM_APPEND_MODULES:
        ea, eb = a.directory()[mod], b.directory()[mod]
        if ea.count != 0:
            raise ValueError(f"module {mod:#x}: map A already has {ea.count} records")
        if eb.count == 0:
            raise ValueError(f"module {mod:#x}: map B has no records")
        dir_updates.append((mod, eb.count, a.record_count + len(new_recs)))
        for item in range(eb.count):
            rec = b.record(eb.first_index + item)
            raw = _u32(base, rec.offset + 2)
            rid = (mod << 16) | item
            if raw == _ABSENT:
                new_recs.append((rec.tag, raw))
                info["absent_copied"] += 1
                continue
            if rid not in ADAM_APPEND_IDS:
                raise ValueError(f"map B holds unlisted present id {rid:#x}; refusing")
            new_recs.append((rec.tag, raw))
    present = [(t, w) for t, w in new_recs if w != _ABSENT]
    if len(present) != len(ADAM_APPEND_IDS):
        raise ValueError(f"{len(present)} present map-B records, expected {len(ADAM_APPEND_IDS)}")
    b_lo = min(w & 0xFFFFFF for _, w in present)
    b_hi = max((w & 0xFFFFFF) + _payload_len(base[b.offset:], w & 0xFFFFFF, w >> 24)
               for _, w in present)
    # 3. geometry: grown record array, one 32-byte aligned shift, appended payload span
    new_rec_end = old_rec_end + 6 * len(new_recs)
    new_lo = (new_rec_end + 31) & ~31
    shift = new_lo - old_lo
    moved_end = new_lo + old_hi
    span_at = moved_end + ((b_lo - moved_end) % 32)   # keep b_lo's offset mod 32
    end = span_at + (b_hi - b_lo)
    if end > span:
        raise ValueError(f"rebuilt block 0 needs {end:#x} bytes, span is {span:#x}")
    out = bytearray(base)
    blk0 = bytearray(span)
    blk0[:a.records_offset] = work[:a.records_offset]
    struct.pack_into("<II", blk0, 0x18, new_lo, end - new_lo)
    for mod, n, first in dir_updates:
        struct.pack_into("<HI", blk0, 0x100 + 6 * mod, n, first)
    pos = a.records_offset
    for i in range(a.record_count):
        tag, raw = struct.unpack_from("<HI", work, a.records_offset + 6 * i)
        if (raw & 0xFFFFFF) != 0xFFFFFF:
            raw += shift
        struct.pack_into("<HI", blk0, pos, tag, raw)
        pos += 6
    for tag, raw in new_recs:
        if raw != _ABSENT:
            raw = (raw & 0xFF000000) | ((raw & 0xFFFFFF) - b_lo + span_at)
        struct.pack_into("<HI", blk0, pos, tag, raw)
        pos += 6
    blk0[new_lo:moved_end] = work[old_lo:old_lo + old_hi]
    blk0[span_at:end] = base[b.offset + b_lo:b.offset + b_hi]
    out[:span] = blk0
    # 4. verification
    if out[span:] != base[span:]:
        raise ValueError("bytes outside block 0 changed")
    new_vol = Volume(bytes(out))
    na = new_vol.blocks[0]
    for i in range(a.record_count):
        o, n = a.record(i), na.record(i)
        if (o.tag, o.type) != (n.tag, n.type):
            raise ValueError(f"record {i}: tag/type changed")
        if o.data_offset == 0xFFFFFF:
            continue
        if n.data_offset != o.data_offset + shift:
            raise ValueError(f"record {i}: offset not rebased by {shift:#x}")
    want_b = adam_values(base, 1)
    got_a = adam_values(bytes(out), 0)
    for rid in ADAM_IDS:
        if want_b[rid] is None or got_a[rid] != want_b[rid]:
            raise ValueError(f"id {rid:#x}: rebuilt map A {got_a[rid]!r} != map B {want_b[rid]!r}")
    info.update({"shift": shift, "records_added": len(new_recs), "old_size": (old_lo, old_hi),
                 "new_size": (new_lo, end - new_lo), "span": span,
                 "appended_payload": (span_at, end), "map_b_span": (b_lo, b_hi),
                 "values": {rid: got_a[rid].hex() for rid in ADAM_IDS}})
    return bytes(out), info


# --------------------------------------------------------------------------- make-mapb / list-missing
#
# General form of make-adam (E9428, requested by M6a for 0x01250003): rebuild map A from an
# explicit list of map-B ids. Same [A] label: the retail map A is assumed to hold the map-B value
# for every listed id; the producer of the retail map A is [U]. Classes per id (map B must hold it):
#   sentinel     map-A record present, same type, payload all-ones, payload not shared -> in place
#   absent-word  map-A record word 0xFFFFFFFF (or sentinel shared) -> record repointed to a copy
#   no-record    item >= map-A module count -> the module's record run is moved to the end of the
#                record array (map-A records kept, gaps absent words, listed items from map B)
#   already      map-A value equals map B -> nothing to do
# A map-A value that differs from map B and is not the all-ones sentinel is refused.
DEFAULT_OUT_MAPB = (PROJECT_ROOT / "artifacts" / "a6700-boot" / "analysis" / "caminit-overlay"
                    / "Backup-caminit-overlay-6c7b-mapB-mapAfix.bin")
LENS_BL_ID = 0x01250003   # M6a: gates the lens-BL server task (answers AP cmd 4); map B = 0x01
# E9768: the current co-sim CP input (the E9513 repin of the E9446 -ld overlay) is also a
# make-mapb base, so further map-B ids are added on top of the run input instead of a rebuild.
E9513_6CB_SHA256 = "a8736fb2bf47d847371db95742e47d877b78179a9e01583374e71eb92d301056"
MAPB_EXTRA_BASES = {E9513_6CB_SHA256: "6c7b-mapB-g29a-tp-lif-l5-ld-6cB (E9513, the co-sim run input)"}
# E9768: the six items InitModeSequencerTable 0x35B470 reads with Backup_nread (variant index of
# the capcon mode-sequencer rows); map B holds 5, 0, 0, 6, 1, 0, all inside the table sizes.
CAPCON_MODE_SEQ_IDS = (0x000300A5, 0x000300A6, 0x000300A7, 0x000300A8, 0x00030101, 0x0003015E)


def _rec_word(data: bytes, blk, mod: int, item: int):
    """(record, raw word) of id in one block, or (None, None) when the directory has no slot."""
    entry = blk.directory()[mod] if mod < blk.header.count else None
    if entry is None or item >= entry.count:
        return None, None
    rec = blk.record(entry.first_index + item)
    return rec, _u32(data, rec.offset + 2)


def _payload(data: bytes, blk, rec) -> bytes:
    off = blk.offset + rec.data_offset
    return bytes(data[off:off + _payload_len(data[blk.offset:], rec.data_offset, rec.type)])


def classify_mapb(data: bytes, rid: int) -> str:
    """Map-A state of one id that map B holds (see the class list above)."""
    from tools.research.cp_volume import Volume
    vol = Volume(data)
    a, b = vol.blocks[0], vol.blocks[1]
    mod, item = rid >> 16, rid & 0xFFFF
    rb, wb = _rec_word(data, b, mod, item)
    if rb is None or wb == _ABSENT:
        return "not-in-map-b"
    ra, wa = _rec_word(data, a, mod, item)
    if ra is None:
        return "no-record"
    if wa == _ABSENT:
        return "absent-word"
    pa, pb = _payload(data, a, ra), _payload(data, b, rb)
    if pa == pb:
        return "already"
    if ra.type == rb.type and ra.type not in (0, 0xFF) and pa == b"\xff" * len(pa):
        return "sentinel"
    return "differs"


def list_missing(data: bytes) -> list[tuple[int, str, int]]:
    """Every present map-B item whose map-A state is no-record, absent-word or sentinel."""
    from tools.research.cp_volume import Volume
    vol = Volume(data)
    a, b = vol.blocks[0], vol.blocks[1]
    out = []
    for mod, eb in enumerate(b.directory()):
        for item in range(eb.count):
            rb = b.record(eb.first_index + item)
            if _u32(data, rb.offset + 2) == _ABSENT:
                continue
            ra, wa = _rec_word(data, a, mod, item)
            if ra is None:
                out.append(((mod << 16) | item, "no-record", rb.type))
            elif wa == _ABSENT:
                out.append(((mod << 16) | item, "absent-word", rb.type))
            elif ra.type == rb.type and ra.type not in (0, 0xFF):
                pa = _payload(data, a, ra)
                if pa == b"\xff" * len(pa) and pa != _payload(data, b, rb):
                    out.append(((mod << 16) | item, "sentinel", rb.type))
    return out


def make_mapb_overlay(base: bytes, ids: tuple[int, ...],
                      grow_block0: bool = False) -> tuple[bytes, dict]:
    """Rebuild block 0 so every listed id resolves through map A to its map-B bytes. Fail-closed.

    grow_block0 (E9441, opt-in): when the rebuilt block 0 does not fit its span, round its size
    up to the next 4 KiB and move every later block by the difference, unchanged. The CP chains
    blocks by round4k(+0x18 + +0x1C) (cp_volume Header.span), and record offsets are
    block-relative, so the moved blocks resolve as before. Default off: earlier outputs stay
    byte-identical.
    """
    from tools.research.cp_volume import Volume
    vol = Volume(base)
    if len(vol.blocks) < 2:
        raise ValueError("Backup has no map-B block")
    a, b = vol.blocks[0], vol.blocks[1]
    if a.offset != 0 or b.offset != a.header.span:
        raise ValueError("block layout is not the measured one (block 1 at block 0 span)")
    old_lo, old_hi, span = a.header.size_lo, a.header.size_hi, a.header.span
    old_rec_end = a.records_offset + a.record_count * 6
    if old_lo != (old_rec_end + 31) & ~31 or any(base[old_rec_end:old_lo]):
        raise ValueError("block-0 size word +0x18 is not the 32-aligned zero-padded record end")
    if any(base[old_lo + old_hi:span]):
        raise ValueError("block-0 tail after the payloads is not zero")
    ids = tuple(dict.fromkeys(ids))
    work = bytearray(base)
    # shared-payload check for in-place patches
    users: dict[int, int] = {}
    for i in range(a.record_count):
        r = a.record(i)
        if r.data_offset != 0xFFFFFF:
            users[r.data_offset] = users.get(r.data_offset, 0) + 1
    recs = [struct.unpack_from("<HI", base, a.records_offset + 6 * i) for i in range(a.record_count)]
    recs = [[t, w] for t, w in recs]
    appended: list[bytes] = []          # payloads to append, referenced as ('new', k)
    runs: dict[int, list] = {}          # module -> relocated record run
    log = []
    for rid in ids:
        cls = classify_mapb(base, rid)
        mod, item = rid >> 16, rid & 0xFFFF
        rb, wb = _rec_word(base, b, mod, item)
        if cls == "not-in-map-b":
            raise ValueError(f"id {rid:#x}: map B holds no value; refusing")
        if cls == "differs":
            raise ValueError(f"id {rid:#x}: map A holds a different non-sentinel value; refusing")
        if cls == "already":
            log.append((rid, cls, ""))
            continue
        pb = _payload(base, b, rb)
        ra, wa = _rec_word(base, a, mod, item)
        if cls == "sentinel" and users.get(ra.data_offset, 0) == 1:
            off = a.offset + ra.data_offset
            work[off:off + len(pb)] = pb
            log.append((rid, "sentinel->in-place", pb.hex()))
            continue
        appended.append(pb)
        ref = ("new", len(appended) - 1, rb.type, rb.tag, b.offset + rb.data_offset)
        if cls in ("sentinel", "absent-word"):
            recs[ra.index] = [rb.tag, ref]
            log.append((rid, f"{cls}->repointed", pb.hex()))
            continue
        # no-record: relocate (or extend) the module run
        if mod not in runs:
            ea = a.directory()[mod]
            runs[mod] = [list(recs[ea.first_index + k]) for k in range(ea.count)]
        run = runs[mod]
        while len(run) <= item:
            run.append([0, _ABSENT])
        run[item] = [rb.tag, ref]
        log.append((rid, "no-record->appended", pb.hex()))
    run_first = {}
    for mod in sorted(runs):
        run_first[mod] = len(recs)
        recs.extend(runs[mod])
    new_rec_end = a.records_offset + 6 * len(recs)
    new_lo = (new_rec_end + 31) & ~31
    shift = new_lo - old_lo
    pos = new_lo + old_hi
    new_offs = []
    for k, pb in enumerate(appended):
        src_off = next(r[1][4] for r in recs if isinstance(r[1], tuple) and r[1][1] == k)
        pos += (src_off - pos) % 16                      # keep the map-B alignment mod 16
        new_offs.append(pos)
        pos += len(pb)
    end = pos
    new_span = span
    if end > span:
        if not grow_block0:
            raise ValueError(f"rebuilt block 0 needs {end:#x} bytes, span is {span:#x}")
        new_span = (end + 0xFFF) & ~0xFFF
    blk0 = bytearray(new_span)
    blk0[:a.records_offset] = work[:a.records_offset]
    struct.pack_into("<II", blk0, 0x18, new_lo, end - new_lo)
    for mod, first in run_first.items():
        struct.pack_into("<HI", blk0, 0x100 + 6 * mod, len(runs[mod]), first)
    for i, (tag, w) in enumerate(recs):
        if isinstance(w, tuple):
            word = (w[2] << 24) | new_offs[w[1]]
        elif (w & 0xFFFFFF) != 0xFFFFFF:
            word = w + shift
        else:
            word = w
        struct.pack_into("<HI", blk0, a.records_offset + 6 * i, tag, word)
    blk0[new_lo:new_lo + old_hi] = work[old_lo:old_lo + old_hi]
    for k, pb in enumerate(appended):
        blk0[new_offs[k]:new_offs[k] + len(pb)] = pb
    out = bytearray(blk0) + base[span:]
    if out[new_span:] != base[span:]:
        raise ValueError("bytes outside block 0 changed")
    if Volume(bytes(out)).blocks[0].header.span != new_span:
        raise ValueError("rebuilt block-0 size words do not chain to the moved block 1")
    na = Volume(bytes(out)).blocks[0]
    for i in range(a.record_count):
        o, n = a.record(i), na.record(i)
        if o.data_offset == 0xFFFFFF or isinstance(recs[i][1], tuple):
            continue
        if (o.tag, o.type) != (n.tag, n.type) or n.data_offset != o.data_offset + shift:
            raise ValueError(f"record {i}: not rebased by {shift:#x}")
    for rid in ids:
        if classify_mapb(bytes(out), rid) != "already":
            raise ValueError(f"id {rid:#x}: rebuilt map A does not equal map B")
    return bytes(out), {"log": log, "shift": shift, "records_added": len(recs) - a.record_count,
                        "old_size": (old_lo, old_hi), "new_size": (new_lo, end - new_lo),
                        "span": span, "new_span": new_span, "relocated_modules": sorted(runs)}


def parse_ids(text: str) -> tuple[int, ...]:
    """``--ids``: comma list of hex ids; ``adam`` expands to the 13 Adam ids."""
    out: list[int] = []
    for part in text.split(","):
        part = part.strip().lower()
        if not part:
            continue
        if part == "adam":
            out.extend(ADAM_IDS)
        else:
            try:
                out.append(int(part, 16))
            except ValueError:
                raise SystemExit(f"--ids: not a hex id: {part!r}") from None
    if not out:
        raise SystemExit("--ids names no id")
    return tuple(dict.fromkeys(out))


def _cmd_make_mapb(args: argparse.Namespace) -> int:
    base_path = Path(args.base).resolve()
    out = Path(args.out).resolve() if args.out else DEFAULT_OUT_MAPB
    if out in {STOCK_BACKUP.resolve(), MAPB_BACKUP.resolve(), base_path}:
        raise SystemExit("refusing to write over the base or a measured Backup")
    if out.exists():
        raise SystemExit(f"{out} exists; refusing to overwrite")
    ids = parse_ids(args.ids)
    base = base_path.read_bytes()
    base_sha = sha256(base)
    label = ADAM_BASES.get(base_sha) or MAPB_EXTRA_BASES.get(base_sha)
    if label is None:
        raise SystemExit(f"base sha256 {base_sha} is not a pinned Backup "
                         f"({', '.join([*ADAM_BASES, *MAPB_EXTRA_BASES])}); refusing")
    print(f"base    sha256 {base_sha}  {label}  {base_path}")
    overlay, info = make_mapb_overlay(base, ids, grow_block0=args.grow_block0)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "xb") as f:
        f.write(overlay)
    print(f"overlay sha256 {sha256(overlay)}  {out}")
    print("[A] input: retail map A assumed to equal map B for every listed id (E9428)")
    for rid, cls, val in info["log"]:
        print(f"id {rid:#010x} {cls} {val[:64]}{'...' if len(val) > 64 else ''}")
    print(f"records added {info['records_added']} (relocated modules "
          f"{', '.join(f'{m:#x}' for m in info['relocated_modules']) or 'none'}); shift "
          f"0x{info['shift']:x}; size words 0x{info['old_size'][0]:x}/0x{info['old_size'][1]:x}"
          f" -> 0x{info['new_size'][0]:x}/0x{info['new_size'][1]:x} (span 0x{info['span']:x})")
    if info["new_span"] != info["span"]:
        print(f"block 0 grown: span 0x{info['span']:x} -> 0x{info['new_span']:x}; later blocks "
              f"moved by 0x{info['new_span'] - info['span']:x}, unchanged (--grow-block0, [A])")
    if sha256(base_path.read_bytes()) != base_sha:
        raise SystemExit(f"base {base_path} changed during the overlay write")
    print(f"base unchanged sha256 {base_sha}  {base_path}")
    return 0


def _cmd_list_missing(args: argparse.Namespace) -> int:
    data = Path(args.backup).resolve().read_bytes()
    rows = list_missing(data)
    by_cls: dict[str, int] = {}
    by_mod: dict[int, int] = {}
    for rid, cls, _ in rows:
        by_cls[cls] = by_cls.get(cls, 0) + 1
        by_mod[rid >> 16] = by_mod.get(rid >> 16, 0) + 1
    lines = [f"# map-B items absent from map A: {sha256(data)} {args.backup}",
             f"# total {len(rows)}: " + ", ".join(f"{k} {v}" for k, v in sorted(by_cls.items())),
             "# modules: " + " ".join(f"{m:#x}:{n}" for m, n in sorted(by_mod.items()))]
    lines += [f"{rid:#010x} {cls} type {typ}" for rid, cls, typ in rows]
    text = "\n".join(lines) + "\n"
    if args.out:
        Path(args.out).write_text(text)
        print("\n".join(lines[:3]))
        print(f"wrote {len(rows)} rows to {args.out}")
    else:
        print(text, end="")
    return 0


def _cmd_make_adam(args: argparse.Namespace) -> int:
    base_path = Path(args.base).resolve()
    out = Path(args.out).resolve() if args.out else DEFAULT_OUT_ADAM
    measured = {STOCK_BACKUP.resolve(), MAPB_BACKUP.resolve(), base_path}
    if out in measured:
        raise SystemExit("refusing to write the Adam overlay over its base or a measured Backup")
    if out.exists():
        raise SystemExit(f"{out} exists; refusing to overwrite")
    base = base_path.read_bytes()
    base_sha = sha256(base)
    label = ADAM_BASES.get(base_sha)
    if label is None:
        raise SystemExit(f"base sha256 {base_sha} is not a pinned Backup "
                         f"({', '.join(ADAM_BASES)}); refusing")
    print(f"base    sha256 {base_sha}  {label}  {base_path}")
    overlay, info = make_adam_overlay(base)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "xb") as f:  # exclusive create
        f.write(overlay)
    print(f"overlay sha256 {sha256(overlay)}  {out}")
    print("[A] input: retail map A assumed to equal map B for these ids (E9423 section 5)")
    for p in info["pins"]:
        print(f"pin  {p['id']:#08x} payload 0x{p['offset']:x}: {p['old']} -> {p['new']}")
    print(f"appended {info['records_added']} records ({info['absent_copied']} absent) for modules "
          + ", ".join(f"{m:#x}" for m in ADAM_APPEND_MODULES)
          + f"; payload shift 0x{info['shift']:x}; size words "
          f"0x{info['old_size'][0]:x}/0x{info['old_size'][1]:x} -> "
          f"0x{info['new_size'][0]:x}/0x{info['new_size'][1]:x} (span 0x{info['span']:x})")
    for rid, val in info["values"].items():
        print(f"map A {rid:#010x} = {val}")
    if sha256(base_path.read_bytes()) != base_sha:
        raise SystemExit(f"base {base_path} changed during the overlay write")
    print(f"base unchanged sha256 {base_sha}  {base_path}")
    return 0


# --- repin-mapb (E9513) ------------------------------------------------------------------
# Replace one map-A payload that an earlier run set to an [A] value with the map-B payload of
# the same id, in place. Use: item 0x00FA006C, whose E9297/E9300 [A] value 0x5_00000000
# satisfies CAM_INIT but not the capidtbl server task 0xE5 (E9507); map B of every camera-origin
# copy carries 0x8_09000000 (E9311 section 3.2). The base must be hash-pinned, map A must hold
# exactly the expected old bytes, the payload must be referenced by exactly one map-A record,
# and the changed bytes must be exactly that payload range.
E9446_LD_SHA256 = "1390c6f8dd5f5b97ee4c67d446421682f9f1cb5207a692a2c3c43adccbcf374e"
REPIN_BASES = {E9446_LD_SHA256: "6c7b-mapB-g29a-tp-lif-l5-ld (E9446, the E9465/E9507 run input)",
               **ADAM_BASES}


def repin_mapb(base: bytes, rid: int, expect_old: bytes) -> tuple[bytes, dict]:
    """Return (overlay, info): map-A payload of ``rid`` := its map-B payload. Fail-closed."""
    from tools.research.cp_volume import Volume
    vol = Volume(base)
    if len(vol.blocks) < 2:
        raise ValueError("Backup has no map-B block")
    a, b = vol.blocks[0], vol.blocks[1]
    mod, item = rid >> 16, rid & 0xFFFF
    ra, wa = _rec_word(base, a, mod, item)
    rb, wb = _rec_word(base, b, mod, item)
    if ra is None or wa == _ABSENT:
        raise ValueError(f"id {rid:#x}: map A has no present record; refusing")
    if rb is None or wb == _ABSENT:
        raise ValueError(f"id {rid:#x}: map B holds no value; refusing")
    if ra.type != rb.type or ra.type in (0, 0xFF):
        raise ValueError(f"id {rid:#x}: types {ra.type}/{rb.type} are not one fixed-size type")
    pa, pb = _payload(base, a, ra), _payload(base, b, rb)
    if pa != expect_old:
        raise ValueError(f"id {rid:#x}: map A holds {pa.hex()}, not the expected "
                         f"{expect_old.hex()}; refusing")
    if pb == SENTINEL[:1] * len(pb) or pb == pa:
        raise ValueError(f"id {rid:#x}: map B payload {pb.hex()} is the sentinel or unchanged")
    users = sum(1 for i in range(a.record_count)
                if a.record(i).data_offset == ra.data_offset)
    if users != 1:
        raise ValueError(f"id {rid:#x}: map-A payload shared by {users} records; refusing")
    off = a.offset + ra.data_offset
    out = bytearray(base)
    out[off:off + len(pb)] = pb
    changed = [i for i in range(len(base)) if base[i] != out[i]]
    if not changed or changed[0] < off or changed[-1] >= off + len(pb):
        raise ValueError("bytes outside the payload range changed")
    if classify_mapb(bytes(out), rid) != "already":
        raise ValueError(f"id {rid:#x}: repinned map A does not equal map B")
    return bytes(out), {"id": rid, "offset": off, "old": pa.hex(" "), "new": pb.hex(" "),
                        "changed": len(changed), "type": ra.type}


def _cmd_repin_mapb(args: argparse.Namespace) -> int:
    base_path = Path(args.base).resolve()
    out = Path(args.out).resolve()
    if out in {STOCK_BACKUP.resolve(), MAPB_BACKUP.resolve(), base_path}:
        raise SystemExit("refusing to write over the base or a measured Backup")
    if out.exists():
        raise SystemExit(f"{out} exists; refusing to overwrite")
    try:
        rid = int(args.id, 16)
        expect = bytes.fromhex(args.expect_old)
    except ValueError:
        raise SystemExit("--id must be hex and --expect-old hex bytes") from None
    base = base_path.read_bytes()
    base_sha = sha256(base)
    label = REPIN_BASES.get(base_sha)
    if label is None:
        raise SystemExit(f"base sha256 {base_sha} is not a pinned Backup "
                         f"({', '.join(REPIN_BASES)}); refusing")
    print(f"base    sha256 {base_sha}  {label}  {base_path}")
    overlay, info = repin_mapb(base, rid, expect)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "xb") as f:
        f.write(overlay)
    print(f"overlay sha256 {sha256(overlay)}  {out}")
    print(f"[A] input: retail map A assumed to equal map B for id {rid:#010x} (E9513)")
    print(f"id {rid:#010x} type {info['type']} payload 0x{info['offset']:x}: "
          f"{info['old']} -> {info['new']} ({info['changed']} bytes changed)")
    if sha256(base_path.read_bytes()) != base_sha:
        raise SystemExit(f"base {base_path} changed during the overlay write")
    print(f"base unchanged sha256 {base_sha}  {base_path}")
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    name = args.item
    spec = _item_spec(name)
    backup = Path(args.backup).resolve().read_bytes()
    cp = Path(args.image).resolve().read_bytes()
    if sha256(cp) != CP_SHA256:
        raise SystemExit(f"CP image sha256 is not the measured {CP_SHA256}")
    d = diagnose(backup, cp, name)
    print(f"item 0x{spec['module']:02X}{spec['item']:02X} record {d['record_bytes']} "
          f"off24 0x{d['off24']:x} type {d['type']} payload {d['payload']} "
          f"V=0x{d['value']:016x}")
    if d["window"] is None:
        print(f"window: none -> {spec['null_path']}")
    else:
        w = d["window"]
        print(f"window: {w['index']} -> 0x{w['dst']:x}; {spec['match_path']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make", help="write the overlay (new file, never a measured Backup)")
    m.add_argument("--base", default=str(MAPB_BACKUP),
                   help="measured Backup to derive from (stock or mapB; default mapB)")
    m.add_argument("--out", default=None,
                   help="output path (default: the E9300 mapB name, or the 6c7b name "
                        "when --items includes 7b)")
    m.add_argument("--items", default=",".join(DEFAULT_ITEMS),
                   help="BK4 map-A items to overlay: 6c, 7b or 6c,7b (default 6c)")
    m.set_defaults(func=_cmd_make)
    ma = sub.add_parser("make-adam", help="E9428 [A] input: rebuild map A with the Adam map-B "
                                          "records (new file, hash-pinned base)")
    ma.add_argument("--base", required=True,
                    help="pinned Backup (config E 6c7b mapB, mapB or stock)")
    ma.add_argument("--out", default=None, help=f"output (default {DEFAULT_OUT_ADAM.name})")
    ma.set_defaults(func=_cmd_make_adam)
    mb = sub.add_parser("make-mapb", help="E9428 [A] input: rebuild map A from an explicit list "
                                          "of map-B ids (new file, hash-pinned base)")
    mb.add_argument("--base", required=True, help="pinned Backup (config E, mapB or stock)")
    mb.add_argument("--ids", required=True,
                    help="comma list of hex ids; 'adam' = the 13 Adam ids (e.g. adam,0x01250003)")
    mb.add_argument("--out", default=None, help=f"output (default {DEFAULT_OUT_MAPB.name})")
    mb.add_argument("--grow-block0", action="store_true",
                    help="E9441 opt-in: if block 0 overflows its span, grow it to the next 4 KiB "
                         "and move later blocks unchanged (the CP chains blocks by size words)")
    mb.set_defaults(func=_cmd_make_mapb)
    lm = sub.add_parser("list-missing", help="every map-B item absent from map A "
                                             "(no-record, absent-word, all-ones sentinel)")
    lm.add_argument("backup")
    lm.add_argument("--out", default=None, help="write the full list here (summary on stdout)")
    lm.set_defaults(func=_cmd_list_missing)
    rp = sub.add_parser("repin-mapb", help="E9513 [A] input: set one map-A payload that holds "
                                           "an expected earlier value to its map-B payload "
                                           "(in place, new file, hash-pinned base)")
    rp.add_argument("--base", required=True, help="pinned Backup (E9446 ld, config E, mapB, stock)")
    rp.add_argument("--id", required=True, help="hex id, e.g. 0x00FA006C")
    rp.add_argument("--expect-old", required=True,
                    help="hex bytes map A must hold now, e.g. 0000000005000000")
    rp.add_argument("--out", required=True, help="new output file (never overwritten)")
    rp.set_defaults(func=_cmd_repin_mapb)
    c = sub.add_parser("check", help="static window check of item 0xFA/0x6C or 0xFA/0x7B")
    c.add_argument("backup")
    c.add_argument("--item", choices=sorted(OVERLAY_ITEMS), default="6c")
    c.add_argument("--image", default=str(CP_IMAGE))
    c.set_defaults(func=_cmd_check)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
