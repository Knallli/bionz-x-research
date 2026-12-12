"""Verify native FileIf handle lookup and unlink against an original allocated list."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
from struct import pack

from tools.research import cpmap_shards
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_fileif_guard_contracts as registry
from tools.research import libmpr_iflog_contracts as index
from tools.research import libmpr_mp4_writers as w
from tools.research import libmpr_process_scope as scope
from tools.research import libmpr_xavc_manager_contracts as native

EVIDENCE = "E9886"
LEDGER = scope.MAP / "fileif-handle-list-contracts.jsonl"
LEDGER_SHA256 = "cb19211c7b605863d996144359e1d97fb242dbacce5fb596a75092249e62c4a8"
UNLINK, SEARCH = 0x8809B8, 0x8809FC
ADD = 0x880948
KEYS = (0x4CBF0350, 0x6293FEA1, 0x9CC52F7E)
GUARD = b"\xCB" * 8


def guarded(machine, words):
    start = machine.reserve(16 + 4 * len(words))
    machine.uc.mem_write(start, GUARD + pack(f"<{len(words)}I", *words) + GUARD)
    return start + 8


def expect_guarded(machine, address, words):
    expected = GUARD + pack(f"<{len(words)}I", *words) + GUARD
    w.require(machine.read(address - 8, len(expected)) == expected, "Handle list fields or guards differ")


def check_list(machine, owner, keys, nodes):
    expect_guarded(machine, owner, (nodes[0], nodes[-1]) if nodes else (0, 0))
    for ordinal, (key, node) in enumerate(zip(keys, nodes, strict=True)):
        left = nodes[ordinal - 1] if ordinal else 0
        right = nodes[ordinal + 1] if ordinal + 1 < len(nodes) else 0
        w.require(machine.read(node, 12) == pack("<III", key, right, left), "The original handle node differs")


def recording(machine, enabled):
    gate = machine.word(machine.base + 0x8809F0) - machine.base
    w.require(gate == machine.word(machine.base + 0x880A40) - machine.base == 0xCEF344,
              "Original FileIf diagnostic selector literals differ")
    machine.uc.mem_write(machine.base + gate, bytes((enabled,)))


def make_list(machine, keys):
    recording(machine, False)
    owner = guarded(machine, (0, 0))
    nodes = []
    for key in keys:
        w.require(machine.call(ADD, (owner, key)) == 0, "The original handle allocator failed")
        nodes.append(machine.word(owner + 4))
    check_list(machine, owner, keys, nodes)
    return owner, nodes


def replay(machine, va, key_sets, enabled):
    owner, nodes = make_list(machine, key_sets)
    recording(machine, enabled)
    if va == UNLINK:
        targets = enumerate(key_sets)
    else:
        targets = enumerate((*key_sets, 0xE0023456))
    for ordinal, key in targets:
        if va == UNLINK:
            owner, nodes = make_list(machine, key_sets)
            recording(machine, enabled)
            result = machine.call(va, (owner, nodes[ordinal]))
            w.require(result == 0 and machine.trace.count(0x2CD1B2) == 1, "Original unlink or release differs")
            check_list(machine, owner, key_sets[:ordinal] + key_sets[ordinal + 1:],
                       nodes[:ordinal] + nodes[ordinal + 1:])
        else:
            pointer = guarded(machine, (0xCDCDCDCD,))
            selected = key_sets.index(key) if key in key_sets else None
            head, tail = (nodes[0], nodes[-1]) if nodes else (0, 0)
            result = machine.call(va, (head, tail, key, pointer))
            w.require(result == int(selected is not None), "Original search status differs")
            expect_guarded(machine, pointer, (0 if selected is None else nodes[selected],))
            check_list(machine, owner, key_sets, nodes)
        w.require(machine.trace.count(0x7CB218) == int(enabled), "Original diagnostic call count differs")
        yield machine.trace.copy(), [list(key_sets), ordinal, result, int(enabled), len(machine.trace)]


def build(tree, database, reverse):
    layouts = []
    for base in sorted(w.BASES, reverse=reverse):
        machine = native.Machine(tree, base)
        machine.fixture(0xCEF0B4, registry.logger(machine))
        original = xref.Image(machine.image.target.data)
        decoder = xref.FlowDecoder(original)
        entries = index.index_rows(original, database, {UNLINK, SEARCH}, symbol_prefix="_ZN13MprFileIfCore")
        rows = []
        for va in sorted(entries, reverse=reverse):
            size, symbol, domain = entries[va]
            flow = decoder.decode(va, va + size, True)
            w.require(not flow.unresolved_tables and domain == "M1C", "Handle function index or extent differs")
            coverage, records = set(), []
            rosters = (KEYS[:1], KEYS) if va == UNLINK else ((), KEYS[:1], KEYS, (KEYS[0], KEYS[1], KEYS[0]))
            for roster in sorted(rosters, reverse=reverse):
                for enabled in (False, True):
                    for trace, record in replay(machine, va, roster, enabled):
                        coverage.update(pc for pc in trace if va <= pc < va + size)
                        records.append(record)
            w.require(coverage == set(flow.insns), f"{va:#x}: original owned CFG differs: {sorted(coverage ^ set(flow.insns))}")
            code = b"".join(original.read(pc, inst.size) for pc, inst in sorted(flow.insns.items()))
            rows.append({"va": va, "size": size, "symbol": symbol, "domain": domain, "cases": len(records),
                         "owned_instructions": len(coverage), "body_sha256": index.digest(code),
                         "results_sha256": index.digest(index.encode(sorted(records)))})
        layouts.append(sorted(rows, key=lambda row: row["va"]))
    w.require(layouts[0] == layouts[1], "Original handle receipts differ by linked base")
    header = {"schema": "libmpr-fileif-handle-list-v1", "evidence": EVIDENCE, "substituted_calls": 0,
              "image_sha256": scope.FILES["libmpr"][1], "load_bases": w.BASES}
    return b"".join(index.encode(row) + b"\n" for row in [header, *layouts[0]])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("record", "verify"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--db", type=Path, default=index.DATABASE)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    if args.action == "record":
        w.require(not args.ledger.exists(), f"A fresh output is required: {args.ledger}")
    else:
        stored = args.ledger.read_bytes().replace(b"\r\n", b"\n")
        w.require(sha256(stored).hexdigest() == LEDGER_SHA256, "Unexpected E9886 ledger hash")
    out = build(args.tree, args.db, args.reverse)
    if args.action == "record":
        cpmap_shards.atomic_write(args.ledger, out.decode("ascii"))
    else:
        w.require(out == stored, "The exact original FileIf receipts differ")
    print(f"{EVIDENCE}: exact FileIf handle lookup and unlink, SHA-256 {sha256(out).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
