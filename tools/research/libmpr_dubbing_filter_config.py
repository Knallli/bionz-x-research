"""Verify the original MP4 dubbing filter configuration and its table projection."""
from __future__ import annotations

import argparse
from hashlib import sha256
from itertools import product
from pathlib import Path
from struct import pack_into, unpack

from tools.research import cpmap_shards
from tools.research import libmpr_iflog_contracts as receipts
from tools.research import libmpr_mp4_writers as execution
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9846"
LEDGER = scope.MAP / "dubbing-filter-config-contracts.jsonl"
LEDGER_SHA256 = "87100fd678472743f7347d7d45ea1137081438acba8e1a5a1c6d6cbbc7a08e42"
WRAPPER = 0x386404
WRAPPER_END = 0x386436
PROJECT = 0x37602C
DEVICE_TO_GROUP = (0, 1, 2, 4, 2, 3)
TABLE_SHA256 = "ccab421ed1f7053d55dd62efd4a9bac9a1e731f222c5a2667110944459689f77"
WRAPPER_SHA256 = "63822cd98ef7007e6b45dd8c3b6e2d9fca94de6e421696868080da6ab80b88f2"
GUARD = b"\xBD" * 8


def project(table: bytes, definition: int, group: int, rate: int, use_second: int, second: int) -> tuple[bytes, int]:
    offset = 120 * definition + 24 * group
    output = bytearray(table[offset:offset + 24] + bytes(12))
    if group == 0:
        pack_into("<I", output, 8, (rate - 0x500000) & 0xFFFFFFFF)
        return bytes(output), unpack("<I", output[16:20])[0]
    second_rate = (second << 10) & 0xFFFFFFFF if use_second & 0xFF else 0x100000
    pack_into("<II", output, 12, rate if group == 1 else second_rate, 0x400000 if definition == 2 else rate)
    if group != 1:
        pack_into("<I", output, 20, second_rate)
    output[24] = output[32] = output[33] = 1
    return bytes(output), 0


def run(tree: Path, base: int, reverse: bool) -> dict:
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB

    machine = execution.Machine(tree, base)
    table_rva = machine.word(base + 0x3760E4) - base
    selectors_rva = machine.word(base + 0x386438) - base
    table = machine.read(base + table_rva, 720)
    raw = machine.image.target.data[WRAPPER:WRAPPER + 56]
    if table_rva != 0xC1C84C or sha256(table).hexdigest() != TABLE_SHA256:
        raise ValueError("The original six definition rows differ")
    if selectors_rva != 0x9BD37C or unpack("<6I", machine.read(base + selectors_rva, 24)) != DEVICE_TO_GROUP:
        raise ValueError("The original dubbing device selectors differ")
    if sha256(raw).hexdigest() != WRAPPER_SHA256:
        raise ValueError("The original indexed wrapper extent differs")
    raw_instructions = machine.read(base + WRAPPER, WRAPPER_END - WRAPPER)
    instructions = list(Cs(CS_ARCH_ARM, CS_MODE_THUMB).disasm(raw_instructions, WRAPPER))
    owned = {item.address for item in instructions}
    if len(owned) != 21 or sum(item.size for item in instructions) != len(raw_instructions):
        raise ValueError("The original wrapper decode does not cover its instruction range")
    output = machine.reserve(0x24 + 2 * len(GUARD))
    parameters = ((0, 0, 0), (0x4FFFFF, 1, 0x1234), (0x623456, 0x100, 0xDEADBEEF),
                  (0xFFFFFFFF, 0x80, 0x12345678))
    fixtures = list(product(range(6), (0, 1, 2, 3, 4, 5, 6, 7, 0xFFFFFFFF), parameters))
    results = {}
    observed = set()
    for definition, device, (rate, enabled, second) in reversed(fixtures) if reverse else fixtures:
        group = DEVICE_TO_GROUP[device - 1] if 1 <= device <= 6 else 2
        expected, expected_r0 = project(table, definition, group, rate, enabled, second)
        machine.uc.mem_write(output, GUARD + bytes([0xA7]) * 0x24 + GUARD)
        result = machine.call(WRAPPER, (0x3D000000, definition, device, rate), (enabled, second, output + len(GUARD)))
        if machine.read(output, 0x24 + 2 * len(GUARD)) != GUARD + expected + GUARD or result != expected_r0:
            raise ValueError(f"Original dubbing projection differs for definition {definition}, device {device}")
        if machine.trace.count(PROJECT) != 1 or machine.trace.count(0x193D7C) != 1:
            raise ValueError("The original tail provider or its clearing call did not execute")
        observed.update(pc for pc in machine.trace if WRAPPER <= pc < WRAPPER_END)
        results[definition, device, rate, enabled, second] = [group, result, sha256(expected).hexdigest(), len(machine.trace)]
    if observed != owned or machine.read(base + table_rva, len(table)) != table:
        raise ValueError("The original wrapper coverage or table preservation differs")
    return {"owned": sorted(observed), "cases": [[list(key), results[key]] for key in sorted(results)]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("record", "verify"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "record" and args.ledger.exists():
        raise ValueError(f"Refusing to overwrite {args.ledger}")
    if args.command == "verify":
        expected = args.ledger.read_bytes().replace(b"\r\n", b"\n")
        if sha256(expected).hexdigest() != LEDGER_SHA256:
            raise ValueError("The pinned E9846 ledger differs")
    bases = execution.BASES
    traversal = reversed(bases) if args.reverse else bases
    layouts = [run(args.tree, base, args.reverse) for base in traversal]
    if layouts[0] != layouts[1]:
        raise ValueError("The original dubbing outputs differ by ELF layout")
    result = {"evidence": EVIDENCE, "schema": "libmpr-dubbing-filter-config-v1", "bases": bases,
              "wrapper_sha256": WRAPPER_SHA256, "table_sha256": TABLE_SHA256, **layouts[0]}
    data = receipts.encode(result) + b"\n"
    if args.command == "verify" and data != expected:
        raise ValueError("The original dubbing projection differs from its pinned replay")
    if args.command == "record":
        cpmap_shards.atomic_write(args.ledger, data.decode("ascii"))
    print(f"{EVIDENCE}: {len(result['cases'])} exact cases per layout, sha256 {sha256(data).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
