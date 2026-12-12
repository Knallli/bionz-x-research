"""Verify native content-condition and media date field projections."""
from __future__ import annotations

import argparse
from itertools import product
from pathlib import Path
from struct import pack, pack_into, unpack_from

from tools.research import cpmap_shards
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_diagnostic_contracts as diag
from tools.research import libmpr_iflog_contracts as receipts
from tools.research import libmpr_ifo_accessor_contracts as ifo
from tools.research import libmpr_media_parameter_contracts as prior
from tools.research import libmpr_mmgr_diagnostic_construction as constructors
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9882"
LEDGER = scope.MAP / "metadata-field-projections.jsonl"
LEDGER_SHA256 = "fe939bc6a79b80ed01b1fb134a8eff761f427f28bb8c36aa34dd8dd56c0e8b54"
CONDITION = 0x873C28
MEDIA_TIME = 0x7C79A4
ENTRIES = {CONDITION, MEDIA_TIME}
CONDITION_FIELDS = ((0x04, 3, 0x873DAC), (0x08, 1, 0x873DB0), (0x14, 1, 0x873DB4),
                    (0x18, 2, 0x873DB8), (0x2C, 1, 0x873DBC), (0x38, 1, 0x873DC0),
                    (0x3C, 11, 0x873BEC), (0x48, 1, 0x873DC4), (0x4C, 3, 0x873C24))
FLAGS_PASS = 0x000FFFBF
FLAGS_GROUP = 0x004FFC00
SOURCE, TARGET, OWNER = (diag.SOURCE_ARENA + offset for offset in (0x100, 0x400, 0x700))
DAY_FIELDS = (8, 12, 20, 24, 28)
WIDE = (0x80000000, 0xFFFFFFFF)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def flags(value):
    return (value & FLAGS_PASS) | (FLAGS_GROUP if value & FLAGS_GROUP == FLAGS_GROUP else 0)


def ordered(items, reverse):
    return reversed(items) if reverse else items


def condition_rows():
    bits = tuple(1 << bit for bit in range(32))
    masks = (0, *bits, 0xFFFFFFFF, 0x55555555, FLAGS_GROUP,
             *(FLAGS_GROUP ^ bit for bit in bits if bit & FLAGS_GROUP))
    for key, mask in enumerate(masks):
        yield bytearray(pack("<21I", mask, key % 4, key % 2, 0x88801234, 0x01230012,
                             (key // 2) % 2, key % 3, masks[-key - 1], 0x88802000, 0x91200024,
                             mask ^ 0x55555555, key % 2, 0x80803000, 0xB2200034, (key // 3) % 2,
                             key % 12, 0x88804000, 0xA0400044, key % 2, key % 4, key % 8))
    for offset, limit, _diagnostic in CONDITION_FIELDS:
        for value in (0, limit, limit + 1, *WIDE):
            record = bytearray(84)
            pack_into("<I", record, offset, value)
            yield record
    for admitted, value in product((0, 0x100), (0, 1, 2, 3, 4, 0xFFFFFFFF)):
        record = bytearray(84)
        pack_into("<I", record, 0, admitted)
        pack_into("<I", record, 0x50, value)
        yield record
    yield bytearray(b"\xff" * 84)


def condition_cases(machine, reverse):
    records = []
    for key, source in ordered(tuple(enumerate(condition_rows())), reverse):
        fields = unpack_from("<21I", source)
        result = bytearray(source)
        for offset in (0, 0x1C):
            pack_into("<I", result, offset, flags(fields[offset // 4]))
        pack_into("<I", result, 0x28, fields[0x28 // 4] & 0x3F)
        pack_into("<I", result, 0x50, (fields[0x50 // 4] & 3) if fields[0] & 0x100 else 0)
        notices = []
        for offset, limit, literal in CONDITION_FIELDS:
            if fields[offset // 4] > limit:
                pack_into("<I", result, offset, 11 if offset == 0x3C else 0)
                notices.append(machine.literal_text(literal))
        # A cached Unicorn Thumb block can skip the first unconditional load
        # after the native flag helper returns. Keep only the current case's translations.
        machine.uc.ctl_flush_tb()
        records.append(machine.verify_case(CONDITION, key, (TARGET, SOURCE),
                                           {SOURCE: source, TARGET: b"\xD3" * len(result)},
                                           {TARGET: result}, text=b"".join(notices)))
    return records


def media_time_cases(machine, reverse):
    records = []
    constructor_arguments = (5, 0, 0)
    log = constructors.OBJECT
    machine.invoke(machine.base + constructors.ENTRY, (log, *constructor_arguments))
    selected = constructors.oracle(*constructor_arguments)
    tag_address = machine.word(selected)
    require(machine.read(log, 8) == diag.packed(machine.base + constructors.VTABLE, tag_address),
            "The original MMgr logger constructor selected a different type")
    tag = machine.string(tag_address)
    gate = machine.word(0x7C7A14)
    require(gate == machine.base + 0xC2B9FA, "The original timestamp diagnostics gate differs")
    variants = ((0, 0, 0, 0, 0, 0, 0), (2, 2048, 12, 31, 23, 59, 59),
                (-32768, 32767, 1, 2, 3, 4, 5), (32767, -32768, 255, 254, 253, 252, 251),
                (-30, -16, 10, 11, 12, 13, 14), (512, 16, 1, 1, 1, 1, 1))
    fixtures = tuple(enumerate(product(variants, ((True, True), (False, True), (True, False), (False, False)), (0, 1))))
    for key, (numbers, (has_source, has_destination), enabled) in ordered(fixtures, reverse):
        machine.fixture(gate, bytes((enabled,)))
        source = bytearray(prior.patterned(32, key))
        pack_into("<h", source, 0, numbers[0])
        pack_into("<h", source, 4, numbers[1])
        for offset, value in zip(DAY_FIELDS, numbers[2:], strict=True):
            source[offset] = value
        before = bytearray(prior.patterned(0x6C, key + 7))
        pack_into("<I", before, 0x68, log)
        target = bytes(prior.patterned(12, key + 22))
        outputs = {}
        text = b""
        if has_source and has_destination:
            outputs[TARGET] = pack("<hh5B", *numbers) + target[9:]
            if enabled:
                fmt = machine.literal_text(0x7C7A1C)
                require(fmt.count(b"%d") == 7, "The original timestamp renderer differs")
                text = tag + fmt % tuple(value & 0xFFFFFFFF for value in numbers)
        elif enabled:
            text = tag + machine.literal_text(0x7C7A18)
        records.append(machine.verify_case(MEDIA_TIME, key,
                                           (OWNER, SOURCE if has_source else 0, TARGET if has_destination else 0),
                                           {OWNER: before, SOURCE: source, TARGET: target}, outputs, text=text))
    return records


def build(tree, database, reverse):
    rows = None
    sets = {}
    for base in sorted(prior.writers.BASES, reverse=reverse):
        machine = prior.Replay(tree, base)
        index = receipts.index_rows(machine.raw_elf, database, ENTRIES, symbol_prefix="_ZN")
        decoder = xref.FlowDecoder(machine.raw_elf)
        layout = []
        for va in sorted(ENTRIES, reverse=reverse):
            size, symbol, domain = index[va]
            flow = decoder.decode(va, va + size, True)
            machine.own.clear()
            machine.bounds = (base + va, base + va + size)
            cases = condition_cases(machine, reverse) if va == CONDITION else media_time_cases(machine, reverse)
            require(not flow.unresolved_tables and machine.own == set(flow.insns),
                    f"{va:#x}: original owned CFG differs: {sorted(machine.own ^ set(flow.insns))}")
            body = b"".join(machine.raw_elf.read(pc, ins.size) for pc, ins in sorted(flow.insns.items()))
            layout.append({"va": va, "size": size, "symbol": symbol, "domain": domain, "cases": len(cases),
                           "owned_instructions": len(machine.own), "body_sha256": receipts.digest(body),
                           "results_sha256": receipts.digest(receipts.encode(sorted(cases)))})
        layout.sort(key=lambda row: row["va"])
        require(rows is None or layout == rows, "The original field projections differ by linked layout")
        rows = layout
        sets[str(base)] = machine.image.set_sha256
    header = {"schema": "libmpr-metadata-field-projections-v1", "evidence": EVIDENCE,
              "image_sha256": ifo.IMAGE, "linked_runs": sets, "substituted_calls": 0}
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
        require(observed == known, "The original metadata field projection receipts differ")
    print(f"{EVIDENCE}: exact field projections, SHA-256 {receipts.digest(observed)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
