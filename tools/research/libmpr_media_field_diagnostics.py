"""Verify E9855 scoped original libmpr media-field and status output."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path
from struct import pack

from tools.research import cpmap_shards
from tools.research import libmpr_diagnostic_contracts as ring
from tools.research import libmpr_media_state_output_contracts as replay
from tools.research import libmpr_media_trace_contracts as trace
from tools.research import libmpr_process_scope as scope
from tools.research import libmpr_residual_table_contracts as proofs
from tools.research.libmpr_request_storage_contracts import DiagnosticSources

EVIDENCE = "E9855"
LEDGER = scope.MAP / "media-field-diagnostic-contracts.jsonl"
LEDGER_SHA256 = "de3103cd30f8afb912fd3cc839b7d4a4d5651e2f41816e3930583d8e6e02692a"
WRAP = proofs.WRAP
RECORD = replay.RECORD
LINE = b"\r\n"


def choices(machine, reverse):
    ordered = replay.ordered
    cases = {}
    result_text = (machine.source_tag("OK", 0x341500, 0x341668),
                   machine.source_tag("BLANK", 0x341500, 0x34166C), machine.source_pointer(0x341500, 0x341670))
    for value, cursor, enabled in ordered(((0, 0, True), (1, WRAP, True), (2, 0, True), (3, 0, True), (1, 0, False)), reverse):
        machine.fixture(machine.word(0x33F5B8), bytes((enabled,)))
        expected = machine.string(result_text[value]) + LINE if enabled and value < 3 else b""
        cases[f"disk-{value}-{int(enabled)}"] = replay.run_slice(machine, 0x34165E, 0x341676, {}, cursor, expected, args=(value,))

    current = machine.source_tag("current", 0x8A9D28, 0x8A9DEE)
    different = machine.source_pointer(0x8A9D28, 0x8A9DF0)
    for selected, stored, cursor in ordered(((3, 3, 0), (0xFF, 0xFF, WRAP), (2, 3, 0)), reverse):
        original = trace.guarded(machine, RECORD, bytes((stored,)))
        source = current if selected == stored else different
        expected = machine.string(source) + LINE
        cases[f"current-{selected}-{stored}"] = replay.run_slice(machine, 0x8A9DE8, 0x8A9DFA,
                                                                  {"r5": selected, "r6": RECORD}, cursor, expected)
        proofs.require(trace.unchanged(machine, RECORD, original), "The currently selected mode was changed by the report")

    tags = (machine.source_tag("INITTABLE", 0x36255C, 0x3625E2), machine.source_pointer(0x36255C, 0x3625E6))
    for entry, source, cursor in ordered(((0x3625E2, tags[0], 0), (0x3625E2, tags[0], WRAP), (0x3625E6, tags[1], 0)), reverse):
        cases[f"init-{entry:x}-{cursor}"] = replay.run_slice(machine, entry, 0x3625EE, {}, cursor, machine.string(source))

    context = machine.word(0x623B54)
    null_dfs = machine.source_tag("0x00000000", 0x624644, 0x624740)
    for prefix, enabled, cursor in ordered(((1, True, 0), (1, True, WRAP), (0, True, 0), (1, False, 0)), reverse):
        trace.with_context(machine, context, enabled)
        expected = (b"[P]" if prefix else b"") + machine.string(null_dfs) + LINE if enabled else b""
        cases[f"dfs-null-{prefix}-{int(enabled)}-{cursor}"] = replay.run_slice(machine, 0x624740, 0x62474A,
                                                                                {"r8": prefix}, cursor, expected)
    return cases


def words(machine, reverse):
    ordered = replay.ordered
    cases = {}
    label = machine.source_tag("63-32", 0x5AB460, 0x5AB49E)
    for value, cursor in ordered(((0, 0), (0x12345678, WRAP), (0xFFFFFFFF, 0)), reverse):
        payload = bytearray(0xC8)
        payload[0xC4:] = pack("<I", value)
        original = trace.guarded(machine, RECORD, payload)
        expected = machine.string(label) + f"{value:08X}".encode("ascii") + LINE
        cases[f"word-{value}"] = replay.run_slice(machine, 0x5AB498, 0x5AB4A4, {"r4": RECORD}, cursor, expected)
        proofs.require(trace.unchanged(machine, RECORD, original), "The original high-word formatter wrote its source")

    entry = 0x5FC39C
    head = machine.source_tag("CNTWT", entry, 0x5FC80A)
    labels = [replay.text(machine, entry, load) for load in (0x5FC810, 0x5FC81E, 0x5FC82C)]
    context = machine.word(0x5FAE60)
    for directory, file, rating, enabled, cursor in ordered(((123, 431, 0xF7, True, 0), (0xFFFF, 0, 127, True, WRAP),
                                                             (0, 0xFFFF, 0x80, True, 0), (8, 9, 0, False, 0)), reverse):
        payload = trace.guarded(machine, RECORD, ring.packed(rating))
        trace.with_context(machine, context, enabled)
        signed = rating if rating < 128 else rating - 256
        fields = (directory, file, signed & 0xFFFFFFFF)
        expected = (machine.string(head) + b"".join(text + f"{value:08d}"[-8:].encode("ascii")
                                                    for text, value in zip(labels, fields, strict=True)) + LINE
                    if enabled else b"")
        cases[f"rate-{directory}-{file}-{rating}"] = replay.run_slice(machine, 0x5FC80A, 0x5FC842,
                                                                        {"r7": RECORD, "r9": directory, "r10": file}, cursor, expected)
        proofs.require(trace.unchanged(machine, RECORD, payload), "The original rating report changed the supplied input")
    return cases


def reporter_oracle(machine, entry, literals, tag, lineno, number):
    first, second, separator, last = (replay.text(machine, entry, address) for address in literals)
    return b"[P]" + first + second + str(lineno).encode("ascii") + separator + tag + last + str(number).encode("ascii") + LINE


def reporters(machine, reverse):
    ordered = replay.ordered
    cases = {}
    context = machine.word(0x6083EC)
    heading = machine.source_tag("KKAB", 0x583E8C, 0x583E9E)
    for enabled, cursor in ordered(((True, 0), (True, WRAP), (False, 0)), reverse):
        trace.with_context(machine, context, enabled)
        payload = bytearray([0xA7]) * 0x28
        trace.guarded(machine, RECORD, payload)
        payload[:4] = bytes(4)
        expected = (reporter_oracle(machine, 0x60839C, (0x6083B2, 0x6083BA, 0x6083CA, 0x6083DA),
                                    machine.string(heading), 0x30, 0) if enabled else b"")
        cases[f"arbitration-{int(enabled)}-{cursor}"] = replay.run_slice(machine, 0x583E9C, 0x583EA8,
                                                                        {"r4": RECORD}, cursor, expected)
        proofs.require(trace.unchanged(machine, RECORD, trace.GUARD + payload + trace.GUARD), "The original arbitration count store differs")

    context = machine.word(0x6232E8)
    heading = machine.source_tag("KKAD", 0x6204E0, 0x620652)
    for number, enabled, cursor in ordered(((123, True, 0), (0x12345678, True, WRAP), (0, True, 0), (23, False, 0)), reverse):
        trace.with_context(machine, context, enabled)
        original = trace.guarded(machine, RECORD, pack(">I", number))
        expected = (reporter_oracle(machine, 0x623298, (0x6232AE, 0x6232B6, 0x6232C6, 0x6232D6),
                                    machine.string(heading), 0x123A, number) if enabled else b"")
        cases[f"first-ts-{number}-{int(enabled)}"] = replay.run_slice(machine, 0x620646, 0x620658,
                                                                      {"r8": RECORD}, cursor, expected)
        proofs.require(trace.unchanged(machine, RECORD, original), "The original timestamp reporter changed its source")

    heading = machine.source_tag("Value...", 0x4B40CC, 0x4B4298)
    known = replay.text(machine, 0x4B40CC, 0x4B4278)
    alternate = machine.source_pointer(0x4B40CC, 0x4B4286)
    prefix = b"[P]" + replay.text(machine, 0x4B5D94, 0x4B5DA6)
    for matching, enabled, cursor in ordered(((False, True, 0), (False, True, WRAP), (True, True, 0),
                                              (False, False, 0)), reverse):
        machine.uc.mem_write(ring.CONTEXT, machine.context[:8] + bytes((enabled, 0, 0, 0)))
        token = known if matching else b"other-fixture-command"
        payload = ring.packed(ring.CONTEXT).ljust(0x30, b"\0") + token + b"\0"
        original = trace.guarded(machine, RECORD, payload)
        expected = prefix + machine.string(alternate if matching else heading) + LINE if enabled else b""
        cases[f"value-{int(matching)}-{int(enabled)}-{cursor}"] = replay.run_slice(machine, 0x4B4278, 0x4B42A6,
                                                                                    {"r4": RECORD, "r6": 2}, cursor,
                                                                                    expected, args=(RECORD + 0x30,))
        proofs.require(trace.unchanged(machine, RECORD, original), "The original usage path changed the supplied argument")
    return cases


def build(tree: Path, reverse: bool) -> dict:
    machine = DiagnosticSources(tree)
    cases = {}
    for group in replay.ordered((choices, words, reporters), reverse):
        cases.update(group(machine, reverse))
    return {"evidence": EVIDENCE, "schema": "libmpr-media-field-diagnostic-v1", "cases": cases,
            "tags": ["0x00000000", "63-32", "BLANK", "CNTWT", "INITTABLE", "KKAB", "KKAD", "OK", "Value...", "current"]}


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
        stored = args.ledger.read_bytes().replace(b"\r\n", b"\n")
        proofs.require(sha256(stored).hexdigest() == LEDGER_SHA256, "The E9855 diagnostic ledger differs")
    report = build(args.tree, args.reverse)
    payload = proofs.serialize(report)
    if args.command == "verify":
        proofs.require(payload == stored, "The original record-control diagnostics differ from the ledger")
    else:
        cpmap_shards.atomic_write(args.ledger, payload.decode("ascii"))
    print(f"{EVIDENCE}: {len(report['cases'])} exact original output cases, sha256 {sha256(payload).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
