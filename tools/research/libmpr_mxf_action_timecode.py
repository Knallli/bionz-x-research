"""Verify native MXF essence-mark selectors and packed timecode output."""
from __future__ import annotations

import argparse
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from struct import pack

from tools.research import cpmap_shards
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_iflog_contracts as prior
from tools.research import libmpr_iflog_oracles as scalar
from tools.research import libmpr_iflog_sequence_oracles as oracle
from tools.research import libmpr_logger_application_mixed as mixed
from tools.research import libmpr_object_family_contracts as mxf
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9881"
LEDGER = scope.MAP / "mxf-action-timecode-contracts.jsonl"
LEDGER_SHA256 = "1c00bd6581d69939571654551848850356ef4e44fe7c7e33db39a628da849963"
FORWARD, BACKWARD, TIMECODE = 0x8B7324, 0x8B739C, 0x8B795C
ACTION_TYPES = (8, 5, 6, 13, 14, 15, 16, 17, 18, 19, 20, 9)
BITS = (4, 2, 1, 1, 4, 3, 1, 4, 3, 1, 4, 2, 1, 1)
WORD, FLAG, DROP, SOURCE, CONTEXT = (mixed.OBJECT + 0x100 * number for number in range(1, 6))
INITIAL = b"\xD3" * 0x500
UNKNOWN_ACTION = 0xB0510002
INVALID_TIMECODE = 0xB0810001


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def literal(machine, address):
    return machine.text(machine.words(machine.mpr + address, 1)[0] - machine.mpr)


def numeric_report(machine, field, line, value):
    return (b"[" + machine.text(mxf.MXF_TAG) + b"]" + machine.text(0xAD3478) + str(line).encode("ascii")
            + machine.text(0xB319F8) + literal(machine, field) + machine.text(0xB47C31)
            + f"{value:08X}\r\n".encode("ascii"))


def error_report(machine, source, line, status):
    return (b"[" + literal(machine, 0x8AE23C) + b"]" + literal(machine, 0x8BDAB8) + literal(machine, source)
            + literal(machine, 0x8BDABC) + str(line).encode("ascii") + literal(machine, 0x8BDAC0)
            + f"{status:08X}\r\n".encode("ascii"))


def action_cases(va):
    forward = va == FORWARD
    mapping = dict(enumerate(ACTION_TYPES)) if forward else {value: index for index, value in enumerate(ACTION_TYPES)}
    log_line, field, error = (0x1A3A, 0x8B7398, 0x1A36) if forward else (0x1A77, 0x8B7418, 0x1A73)
    keys = (*range(13 if forward else 22), 0x80000000, 0xFFFFFFFF)
    for key in keys:
        value = mapping.get(key)
        status = 0 if value is not None else UNKNOWN_ACTION
        reports = ((field, log_line, value if value is not None else 0xD3D3D3D3),)
        outputs = {WORD: pack("<I", value)} if value is not None else {}
        yield (key,), (0, key, WORD), (), status, {}, outputs, reports, (0x8B7390, error) if status else None


def timecode_cases():
    for variant, validity in product(range(7), ((True, True), (False, True), (True, False), (False, False))):
        if variant and not all(validity):
            continue
        values = tuple((0, 1, 0xFFFFFFFF, 0x80000000, 0x100, 0xABCDEF01, 219)[(i + variant) % 7]
                       for i in range(len(BITS)))
        shifts = tuple(sum(BITS[:index]) for index in range(len(BITS)))
        fields = tuple(value & ((1 << width) - 1) for value, width in zip(values, BITS, strict=True))
        packed = sum(value << shift for value, shift in zip(fields, shifts, strict=True))
        reports = tuple((0x8B7AF8 + index * 4, 0x1C2A + index, value) for index, value in enumerate(fields))
        success = all(validity)
        inputs = {SOURCE: pack("<14I", *values)}
        outputs = {FLAG: b"\x01", WORD: pack("<I", packed), DROP: pack("<I", int(values[2] == 0))} if success else {}
        yield (variant, *validity), (0, SOURCE if validity[0] else 0, FLAG, WORD if validity[1] else 0), (DROP,), 0, inputs, outputs, reports if success else (), None if success else (0x8B7B30, 0x1C3A)


def init_monitors(machine, enabled):
    for pointer, address, tag, gate in ((0xCF1084, CONTEXT, 0x8AE234, enabled),
                                        (0xCF1074, CONTEXT + 16, 0x8AE23C, True)):
        tag_address, = machine.words(machine.mpr + tag, 1)
        machine.call(machine.mpr + mxf.MXF_CTOR | 1, address, tag_address, gate, svc_limit=0)
        require(machine.words(address, 2) == [machine.mpr + mxf.MXF_VTABLE, tag_address]
                and machine.user.mem_read(address + 8, 4) == bytes((gate,)) + b"\xD3" * 3,
                "The original MXF monitor layout differs")
        machine.put(machine.mpr + pointer, address)


def replay(machine, va, size, case, enabled, recorder):
    key, args, frame, status, inputs, outputs, reports, error = case
    machine.user.mem_write(WORD, INITIAL)
    init_monitors(machine, enabled)
    expected = bytearray(machine.user.mem_read(WORD, len(INITIAL)))
    for address, raw in inputs.items():
        machine.user.mem_write(address, raw)
    for address, raw in (inputs | outputs).items():
        offset = address - WORD
        expected[offset:offset + len(raw)] = raw
    cursor = mixed.CAP - 3 if key[0] & 1 else 19
    machine.put(mixed.SHARED, 0, 0, cursor, cursor)
    machine.user.mem_write(mixed.SHARED + 0x10, mixed.MARKER * mixed.CONTROL_CAP)
    machine.user.mem_write(mixed.BUFFER, mixed.MARKER * mixed.CAP)
    text = b""
    records = ()
    if error:
        source, line = error
        code = INVALID_TIMECODE if va == TIMECODE else UNKNOWN_ACTION
        records = (scalar.record_words(0xF8, 0xFF02, line, code >> 16, code & 0xFFFF),)
        text = error_report(machine, source, line, code)
    if enabled:
        text += b"".join(numeric_report(machine, *row) for row in reports)
    owned, receipt = machine.run(va, size, oracle.Input(args, records, stack=frame, result=status), recorder, key[0])
    require(machine.user.mem_read(WORD, len(INITIAL)) == expected, f"{va:#x}/{key}: output or guard differs")
    machine.text_check(text, cursor)
    caller_bytes = expected[:CONTEXT - WORD]
    return owned, [key, int(enabled), int(recorder), status, prior.digest(caller_bytes), prior.digest(text),
                   receipt["queue_sha256"], receipt["ring_sha256"]]


def build(tree, database, reverse):
    layouts = []
    for provider in sorted(prior.PROVIDER_BASES, reverse=reverse):
        machine = mixed.Mixer(tree, provider)
        entries = {FORWARD, BACKWARD, TIMECODE}
        index = prior.index_rows(machine.raw, database, entries, symbol_prefix="_ZN21mxfIfo_CommonSequence")
        decoder = xref.FlowDecoder(machine.raw)
        rows = []
        for va in sorted(entries, reverse=reverse):
            size, symbol, domain = index[va]
            flow = decoder.decode(va, va + size, True)
            require(not flow.unresolved_tables and domain == "M2E", "Unexpected MXF flow or index domain")
            cases = list(timecode_cases() if va == TIMECODE else action_cases(va))
            seen, results = set(), []
            for case, enabled, recorder in product(sorted(cases, reverse=reverse), (False, True), (False, True)):
                observed, result = replay(machine, va, size, case, enabled, recorder)
                seen.update(observed)
                results.append(result)
            require(seen == set(flow.insns), f"{va:#x}: original owned CFG differs: {sorted(seen ^ set(flow.insns))}")
            body = b"".join(machine.raw.read(pc, ins.size) for pc, ins in sorted(flow.insns.items()))
            rows.append({"va": va, "size": size, "symbol": symbol, "domain": domain, "cases": len(results),
                         "owned_instructions": len(seen), "body_sha256": prior.digest(body),
                         "results_sha256": prior.digest(prior.encode(sorted(results)))})
        layouts.append(sorted(rows, key=lambda row: row["va"]))
    require(layouts[0] == layouts[1], "MXF conversion receipts differ across linked layouts")
    header = {"schema": "libmpr-mxf-action-timecode-v1", "evidence": EVIDENCE, "substituted_calls": 0,
              "image_sha256": scope.FILES["libmpr"][1], "load_bases": prior.EXPECTED_MPR_BASES}
    return b"".join(prior.encode(row) + b"\n" for row in [header, *layouts[0]])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("record", "verify"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--db", type=Path, default=prior.DATABASE)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    if args.action == "record":
        require(not args.ledger.exists(), f"A fresh output is required: {args.ledger}")
    else:
        stored = args.ledger.read_bytes().replace(b"\r\n", b"\n")
        require(sha256(stored).hexdigest() == LEDGER_SHA256, "Unexpected E9881 ledger hash")
    out = build(args.tree, args.db, args.reverse)
    if args.action == "record":
        cpmap_shards.atomic_write(args.ledger, out.decode("ascii"))
    else:
        require(out == stored, "The exact original MXF receipts differ")
    print(f"{EVIDENCE}: exact MXF action and timecode conversions, SHA-256 {sha256(out).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
