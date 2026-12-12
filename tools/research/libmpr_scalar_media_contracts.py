"""Verify original media enum, mask and record-field helpers."""
from __future__ import annotations

import argparse
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import product
import json
from pathlib import Path
import struct

from tools.research import cpmap_shards
from tools.research import elf_leaf_specs as specs
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_iflog_contracts as receipts
from tools.research import libmpr_mp4_writers as fixture
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9836"
LEDGER = scope.MAP / "scalar-media-contracts.jsonl"
LEDGER_SHA256 = "995b2f20b7c57a5a4af4b4bf4acb7525c0544132c0ae70052651e0b90b687320"
SENTINEL = b"\xA7"
HIGH = 0xFFFFFFFF
ASPECT = 0x723CCE
PANORAMA = 0x72345C
DUBBING_SUPPORT = 0x4CD578
DUBBING_FIELDS = 0x4CD5C2
SCALARS = {
    0x4B2ED0: (0, 2, 3, 1), 0x4B2F00: (0, 3, 1, 2),
    0x4B2F30: (1, 2, 3, 0), 0x4B2F60: (3, 0, 1, 2),
    ASPECT: (1, 0, 2, 2, 2, 2, 3),
}
GAMMA = {1, 2, 3, 4, 0x21, 0x24, 0x28, 0x30, 0x35, 0x49, 0x51, 0x52, 0x53,
         0x54, 0x55, 0x56, 0x58, 0x61, 0x62, 0xFFFF}
PRIMARIES = {0, 0x31, 0x32, 0x33, 0x34, 0x35, 0x3F, 0xFFFF}
SET_ENUM = {0x723D10: GAMMA, 0x723D80: GAMMA, 0x723E8C: PRIMARIES, 0x723ECC: PRIMARIES}
GPS = {0x72334E, 0x7233AC}
ENTRIES = SCALARS.keys() | SET_ENUM.keys() | GPS | {DUBBING_SUPPORT, DUBBING_FIELDS, PANORAMA}


@dataclass(frozen=True)
class Input:
    registers: tuple[int, ...]
    result: int = 0
    stack: tuple[int, ...] = ()
    source: bytes = b""
    destination: bytes = b""


def scalar_cases(va: int, destination: int) -> Iterator[Input]:
    if va in SCALARS:
        table = SCALARS[va]
        for selector in (*range(len(table) + 2), 0x80000000, HIGH):
            if selector < len(table):
                yield Input((selector, destination), destination=struct.pack("<I", table[selector]))
            elif va == ASPECT:
                yield Input((selector, destination), destination=struct.pack("<I", 2))
            else:
                yield Input((selector, destination), result=0x88000009, destination=SENTINEL * 4)
    else:
        allowed = SET_ENUM[va]
        for selector in (*range(0x64), 0xFE, 0xFFFE, 0xFFFF, 0x10000, 0x80000000, HIGH):
            valid = selector in allowed
            projected = struct.pack("<I", selector) if valid else SENTINEL * 4
            yield Input((selector, destination), result=int(not valid), destination=projected)


def gps_cases(source: int, destination: int) -> Iterator[Input]:
    for seed, selectors in product((1, 0xE5), product((0, 1, 0xABCBA001), repeat=3)):
        record = bytearray((seed + 11 * offset) & 0xFF for offset in range(0x2C))
        expected = bytearray(SENTINEL * len(record))
        for offset, selector in zip((0, 8, 0x1C), selectors, strict=True):
            record[offset:offset + 4] = struct.pack("<I", selector)
            if selector <= 1:
                expected[offset:offset + 4] = record[offset:offset + 4]
        for first, last in ((4, 5), (0xC, 0x19), (0x20, 0x2C)):
            expected[first:last] = record[first:last]
        yield Input((source, destination), source=bytes(record), destination=bytes(expected))


def panorama_cases(source: int, destination: int) -> Iterator[Input]:
    for present, direction, geometry, selector in product(range(2), range(2), range(2), (0, 1, 0xFFEEDDAC)):
        record = b"\xAF" * 12 + struct.pack("<5I", selector, 0x89ABCDE1, 0x76543A21, 0x28CFFDAD, 0x7BCF8876)
        expected = bytearray(SENTINEL * 0x20)
        expected[0] = present
        expected[0x1C] = direction
        if present:
            expected[8] = geometry
            expected[4:8] = struct.pack("<I", selector if geometry and selector <= 1 else 0xFF)
            if geometry:
                expected[0xC:0x1C] = record[0x10:0x20]
        registers = present, direction, geometry, source if present and geometry else 0
        yield Input(registers, stack=(destination,), source=record, destination=bytes(expected))


def distilled(source: int, destination: int, mode: int) -> int:
    if mode == 2:
        return source & 0x10D
    if mode == 1:
        return source & 8
    if mode:
        return 0
    if destination == 32:
        return source & 0x18
    return 0 if destination & 32 else source & destination


def dubbing_cases(va: int) -> Iterator[Input]:
    masks = (0, 1, 5, 8, 16, 24, 32, 40, 0x10D, HIGH)
    for source, destination, mode in product(masks, masks, (0, 1, 2, 3, HIGH)):
        if va == DUBBING_SUPPORT:
            special = not (source & 32) and (source & 0x18) in (8, 16) and destination == 32
            subset = not (destination & 32) and (source & destination) == destination
            result = 0 if special or mode == 2 or subset else 5
        else:
            result = distilled(source, destination, mode)
        yield Input((source, destination, mode), result=result)


def inputs(va: int, source: int, destination: int) -> Iterator[Input]:
    if va in GPS:
        yield from gps_cases(source, destination)
    elif va == PANORAMA:
        yield from panorama_cases(source, destination)
    elif va in (DUBBING_SUPPORT, DUBBING_FIELDS):
        yield from dubbing_cases(va)
    else:
        yield from scalar_cases(va, destination)


def replay_case(machine: fixture.Machine, va: int, source: int, destination: int, vector: Input) -> list:
    guard = SENTINEL * 4
    machine.uc.mem_write(source - 4, guard + vector.source + guard)
    machine.uc.mem_write(destination - 4, SENTINEL * (len(vector.destination) + 8))
    result = machine.call(va, vector.registers, vector.stack)
    if result != vector.result:
        raise ValueError(f"{va:#x}: the original helper result differs")
    if machine.read(source - 4, len(vector.source) + 8) != guard + vector.source + guard:
        raise ValueError(f"{va:#x}: the original source or guard differs")
    if machine.read(destination - 4, len(vector.destination) + 8) != guard + vector.destination + guard:
        raise ValueError(f"{va:#x}: the original destination or guard differs")
    return [vector.registers, vector.stack, receipts.digest(vector.source),
            receipts.digest(vector.destination), result, len(machine.trace)]


def layout(tree: Path, database: Path, base: int) -> tuple[str, list[dict]]:
    machine = fixture.Machine(tree, base)
    image = xref.Image(machine.image.target.data)
    index = receipts.index_rows(image, database, ENTRIES,
                                symbol_prefix=("_ZN7PubUtil", "_ZN12DirectEngCnv", "_ZN11DubbingUtil"))
    source, destination = machine.reserve(0x80) + 8, machine.reserve(0x80) + 8
    decoder = xref.FlowDecoder(image)
    rows = []
    for va, (size, symbol, domain) in index.items():
        seen = set()
        cases = []
        for vector in inputs(va, source, destination):
            cases.append(replay_case(machine, va, source, destination, vector))
            seen.update(pc for pc in machine.trace if va <= pc < va + size)
        flow = decoder.decode(va, va + size, True)
        if flow.unresolved_tables or seen != flow.insns.keys():
            raise ValueError(f"{va:#x}: the original helper CFG differs from covered instructions")
        body = b"".join(image.read(pc, insn.size) for pc, insn in sorted(flow.insns.items()))
        rows.append({"va": va, "size": size, "symbol": symbol, "function_shard": domain,
                     "instructions": len(seen), "body_sha256": receipts.digest(body), "cases": len(cases),
                     "results_sha256": receipts.digest(receipts.encode(cases))})
    return machine.image.set_sha256, rows


def build(tree: Path, database: Path, reverse: bool) -> bytes:
    runs = {}
    rows = None
    for base in reversed(fixture.BASES) if reverse else fixture.BASES:
        digest, result = layout(tree, database, base)
        if rows is not None and result != rows:
            raise ValueError("The original helper outcomes changed at the other layout")
        rows = result
        runs[str(base)] = digest
    header = {"evidence": EVIDENCE, "schema": "libmpr-scalar-media-contracts-v1",
              "image_sha256": specs.LIBRARIES["libmpr"].image_sha256, "linked_runs": runs,
              "rows": len(rows), "cases_per_layout": sum(row["cases"] for row in rows)}
    return b"\n".join(receipts.encode(row) for row in [header, *rows]) + b"\n"


def read_ledger(path: Path) -> bytes:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if receipts.digest(raw) != LEDGER_SHA256:
        raise ValueError(f"Unexpected {EVIDENCE} ledger SHA-256")
    return raw


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("record", "verify"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--db", type=Path, default=receipts.DATABASE)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "record" and args.ledger.exists():
        raise ValueError(f"Refusing to overwrite an existing receipt at {args.ledger}")
    if args.command == "verify":
        expected = read_ledger(args.ledger)
    observed = build(args.tree, args.db, args.reverse)
    if args.command == "verify":
        if observed != expected:
            raise ValueError("The original media helpers differ from the ledger")
    else:
        cpmap_shards.atomic_write(args.ledger, observed.decode("ascii"))
    print(f"{EVIDENCE}: {len(ENTRIES)} exact original export contracts, sha256 {receipts.digest(observed)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
