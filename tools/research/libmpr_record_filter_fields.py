"""Verify native recording filter projections from caller-supplied records."""
from __future__ import annotations

import argparse
from itertools import product
import json
from pathlib import Path
from struct import pack_into

from tools.research import cpmap_shards
from tools.research import elf_entry_witness_located as witness
from tools.research import elf_leaf_specs as specs
from tools.research import elf_linked_specs as linked
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_diagnostic_contracts as diag
from tools.research import libmpr_iflog_contracts as receipts
from tools.research import libmpr_media_adapter_contracts as adapter
from tools.research import libmpr_media_internal_contracts as ownership
from tools.research import libmpr_media_parameter_contracts as prior
from tools.research import libmpr_m9r_alternate_flow as alt
from tools.research import libmpr_object_replay as ob
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9885"
LEDGER = scope.MAP / "record-filter-field-contracts.jsonl"
LEDGER_SHA256 = "fb65e79646240b1a2131c2845165443491df8765392e164b89900f0899efe9c8"
RATE = 0x3E4BAC
VERSION, REPORT, FLAGS = 0x3E4690, 0x3E46A8, 0x3E4912
RATES = (24, 24, 25, 30, 50, 60, 100, 120, 200, 240)
CHAR_LABELS = (0x3E4C9C, 0x3E4CA4, 0x3E4CA8, 0x3E4CAC, 0x3E4CB0)
INTERNAL = {VERSION: ("E9651", "ptr 0x009d8370"), REPORT: ("E9651", "ptr 0x009d86a4"),
            FLAGS: ("E2751", "bl 0x003e49d2")}
OWNER, LINES, MOVIE, TARGET = (diag.SOURCE_ARENA + offset for offset in (0x100, 0x500, 0x1900, 0x2300))
MATCH = 0x80000000


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def fixtures(defaults, reverse):
    rows = tuple(enumerate(defaults))
    return reversed(rows) if reverse else rows


def rate_cases(machine, reverse):
    ptr = machine.word(0x723FE4)
    require(ptr == machine.base + 0xAD367C and machine.read(ptr, 40) == diag.packed(*RATES),
            "The linked original frame-rate table differs")
    variants = ((0, (), 0, 0), (1, (), 0, 0), (2, (0,), 0, 0), (2, (1,), 1, 0),
                (2, (1,), 0, 1), (2, (1,), 255, 0), (3, (0, 2), 9, 3), (3, (0, 2), 2, 0))
    codes = (*range(11), 0x80000000, 0xFFFFFFFF)
    records = []
    for key, (enabled, code, variant) in fixtures(product((0, 1), codes, variants), reverse):
        machine.set_context(enabled)
        count, matches, primary, secondary = variant
        lines = bytearray(prior.patterned(3 * 0xE4, key))
        pack_into("<I", lines, 0, count)
        movie = bytearray(prior.patterned(3 * 0x1CC, key + 15))
        index = 0
        for row in range(count):
            offset = row * 0xE4
            matched = row in matches
            pack_into("<II", lines, offset + 4, row, MATCH if matched else 0x33333333)
            lines[offset + 0x1C:offset + 0x1E] = bytes((primary, secondary))
            if matched:
                index = row
        for row in range(3):
            pack_into("<I", movie, row * 0x1CC + 0x74, code if row == index else 10)
            pack_into("<H", movie, row * 0x1CC + 0xB8, 0x8123 + row)
        expected_rate = RATES[code] if code < len(RATES) else 30
        override = bool(matches and primary and not secondary)
        result_rate = 0x8123 + index if override else expected_rate
        target = prior.patterned(0x30, key + 29)
        expected = bytearray(target)
        pack_into("<II", expected, 0x24, expected_rate, result_rate)
        owner = bytearray(prior.patterned(0x28, key + 25))
        pack_into("<I", owner, 0x20, diag.CONTEXT)
        text = b""
        if enabled:
            text = machine.literal_text(0x3E4C98)
            numbers = (index, primary if matches else 0, secondary if matches else 0, expected_rate, result_rate)
            text += b"".join(machine.literal_text(label) + str(value).encode("ascii") + b"\n"
                             for label, value in zip(CHAR_LABELS, numbers, strict=True))
        machine.uc.ctl_flush_tb()
        records.append(machine.verify_case(RATE, key, (OWNER, LINES, MOVIE, MATCH),
                                            {OWNER: owner, LINES: lines, MOVIE: movie, TARGET: target},
                                            {TARGET: expected}, text=text, stack=(TARGET,)))
    return records


def report_cases(machine, va, reverse):
    records = []
    for key, (enabled, first, second) in fixtures(product((0, 1), (0, 1, 0xFFFFFFFF), (0, 0x80000000)), reverse):
        machine.set_context(enabled)
        before = bytearray(prior.patterned(0x28, key))
        pack_into("<I", before, 0x24, diag.CONTEXT)
        literal = 0x3E46A0 if va == VERSION else 0x3E46C8
        records.append(machine.verify_case(va, key, (OWNER, 0, first, second), {OWNER: before}, {},
                                            returned=0x1C000003 if va == VERSION else 0,
                                            text=machine.literal_text(literal) if enabled else b""))
    return records


def flags_cases(machine, reverse):
    records = []
    variants = product((0, 1, 2, 3, 5), (False, True), (False, True), (0, 1, 255), (0, 1), (0, 0x80), (0, 0xFF))
    for key, (index, linked_row, different, inhibit, kind, requested, final) in fixtures(variants, reverse):
        lines = bytearray(prior.patterned(0xB00, key))
        provider_index = 0 if index > 3 else int(different)
        actual_row = 0 if index > 3 else index
        pack_into("<2I", lines, actual_row * 0xE4 + 0x3C, 1 + key % 2 if linked_row else 3, provider_index)
        pack_into("<I", lines, provider_index * 0xE4 + 0x40, actual_row if linked_row else actual_row ^ 1)
        pack_into("<I", lines, provider_index * 0xE4 + 0x0C, 11)
        pack_into("<I", lines, actual_row * 0xE4 + 0x0C, (12 if different else 11) if actual_row != provider_index else 11)
        lines[provider_index * 0xFC + 0x487] = inhibit
        lines[actual_row * 0xFC + 0x488] = requested
        lines[actual_row * 0xFC + 0x484] = final
        matching_provider = index <= 3 and linked_row and not inhibit
        differs = actual_row != provider_index and different
        flagged = matching_provider and bool(not differs if kind else requested)
        expected = 1 | (4 if flagged else 0) | (2 if index <= 3 and final else 0)
        machine.uc.ctl_flush_tb()
        records.append(machine.verify_case(FLAGS, key, (0, LINES, index, kind), {LINES: lines}, {}, returned=expected))
    return records


def validate_internal(tree, machine, database):
    index = specs.RowIndex(specs.LIBRARIES["libmpr"], machine.raw_elf.data, database)
    original = linked.LinkedImage(tree, linked.TARGETS["libmpr"])
    elf = specs.ElfImage(original.target.data)
    elf.place_set = set(elf.relative_places)
    grades = ownership.original_grades()
    _, early = alt.linked.read_internal_ledger(scope.MAP)
    _, historic = ob.read_ledger(scope.MAP)
    previous = ob.earlier_decompiled_overlays(scope.MAP, historic)
    updates = alt.read_update(scope.MAP, historic, previous, alt.pre_promotion_population(scope.MAP, historic, previous))
    check = f"{FLAGS:#010x}"
    require(any(row[0] == check and row[1] == "D" for row in early) and check not in updates.owners,
            "The exact E2751 candidate or remaining ownership differs")
    grades[check] = "E2751"
    states = json.loads((scope.MAP / "shards/M9R_residue.json").read_bytes())["functions"]["states"]
    for va, (grade, entry) in INTERNAL.items():
        key = f"{va:#010x}"
        require(index.internal(va) and index.domain(va) == "M9R" and grades.get(key) == grade,
                "An earlier D grade or indexed extent differs")
        state = states.get(key)
        require(state is None or state["evidence"] == [EVIDENCE], f"{key}: earlier explicit owner exists")
        witness.check_witness(original, elf, va, entry)
    return {va: (index.extent(va), None, index.domain(va)) for va in INTERNAL}


def build(tree, database, reverse):
    rows = None
    sets = {}
    for base in sorted(prior.writers.BASES, reverse=reverse):
        machine = adapter.Replay(tree, base)
        index = receipts.index_rows(machine.raw_elf, database, {RATE}, symbol_prefix="_ZN14MRecFltMgr_bni")
        index.update(validate_internal(tree, machine, database))
        decoder = xref.FlowDecoder(machine.raw_elf)
        layout = []
        for va in sorted(index, reverse=reverse):
            size, symbol, domain = index[va]
            flow = decoder.decode(va, va + size, True)
            machine.own.clear()
            machine.bounds = (base + va, base + va + size)
            if va == RATE:
                cases = rate_cases(machine, reverse)
            elif va == FLAGS:
                cases = flags_cases(machine, reverse)
            else:
                cases = report_cases(machine, va, reverse)
            require(not flow.unresolved_tables and machine.own == set(flow.insns),
                    f"{va:#x}: original owned CFG differs: {sorted(machine.own ^ set(flow.insns))}")
            body = b"".join(machine.raw_elf.read(pc, ins.size) for pc, ins in sorted(flow.insns.items()))
            row = {"va": va, "size": size, "domain": domain, "cases": len(cases),
                   "owned_instructions": len(machine.own), "body_sha256": receipts.digest(body),
                   "results_sha256": receipts.digest(receipts.encode(sorted(cases)))}
            if symbol:
                row["symbol"] = symbol
            else:
                row["prior_evidence"], row["entry_witness"] = INTERNAL[va]
            layout.append(row)
        layout.sort(key=lambda row: row["va"])
        require(rows is None or layout == rows, "The original record filter contracts differ by linked layout")
        rows = layout
        sets[str(base)] = machine.image.set_sha256
    header = {"schema": "libmpr-record-filter-fields-v1", "evidence": EVIDENCE,
              "image_sha256": prior.ifo.IMAGE, "linked_runs": sets, "substituted_calls": 0}
    return b"".join(receipts.encode(row) + b"\n" for row in [header, *rows])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("record", "verify"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--db", type=Path, default=receipts.DATABASE)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    if args.action == "record":
        require(not args.ledger.exists(), f"A fresh output is required: {args.ledger}")
    else:
        known = args.ledger.read_bytes().replace(b"\r\n", b"\n")
        require(receipts.digest(known) == LEDGER_SHA256, f"Unexpected {EVIDENCE} ledger digest")
    observed = build(args.tree, args.db, args.reverse)
    if args.action == "record":
        cpmap_shards.atomic_write(args.ledger, observed.decode("ascii"))
    else:
        require(observed == known, "The original record filter receipts differ")
    print(f"{EVIDENCE}: exact recording filter contracts, SHA-256 {receipts.digest(observed)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
