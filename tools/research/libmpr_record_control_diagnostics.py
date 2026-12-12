"""Verify E9853 scoped original recording-control and storage diagnostics."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path

from tools.research import cpmap_shards
from tools.research import libmpr_diagnostic_contracts as ring
from tools.research import libmpr_media_state_output_contracts as replay
from tools.research import libmpr_media_trace_contracts as trace
from tools.research import libmpr_process_scope as scope
from tools.research import libmpr_residual_table_contracts as proofs
from tools.research.libmpr_request_storage_contracts import DiagnosticSources

EVIDENCE = "E9853"
LEDGER = scope.MAP / "record-control-diagnostic-contracts.jsonl"
LEDGER_SHA256 = "abb6f0377c44a8c8601ff319cf94df3bded3c320c4f60e3241cc943bd2865e4c"
WRAP = proofs.WRAP
MODES = ((True, 0), (True, WRAP), (False, 0))
RECORD = replay.RECORD
LINE = b"\r\n"


def reports(machine, reverse):
    ordered = replay.ordered
    cases = {}
    entry = 0x8E895C
    thread = machine.source_tag("ThreadInfo", entry, 0x8E8964)
    for cursor in ordered((0, WRAP), reverse):
        cases[f"thread-{cursor}"] = replay.run_slice(machine, entry, 0x8E896E, {}, cursor, machine.string(thread))

    entry = 0x61B7AC
    command = machine.source_tag("MCMD", entry, 0x61B7B6)
    prefix = replay.text(machine, 0x61B634, 0x61B642)
    receiver = machine.word(0x61B7FC)
    gate = machine.word(0x61B678)
    machine.fixture(receiver, ring.packed(0))
    for enabled, cursor in ordered(MODES, reverse):
        machine.fixture(gate, bytes((enabled,)))
        expected = prefix + machine.string(command) + LINE if enabled else b""
        cases[f"command-{int(enabled)}-{cursor}"] = machine.run(entry, (0, 0), cursor, expected, return_value=1)

    snapshots = ((0x5DFBC0, 0x5DFBCE, 0x5DFBE0, 0x5DFBE6), (0x5E2C54, 0x5E2C62, 0x5E2C74, 0x5E2C7C),
                 (0x5E4814, 0x5E4822, 0x5E4834, 0x5E483A))
    for entry, load, suffix, end in ordered(snapshots, reverse):
        source = machine.source_tag("RECBUF", entry, load)
        expected = machine.string(source) + replay.text(machine, entry, suffix) + LINE
        for cursor in ordered((0, WRAP), reverse):
            record = trace.guarded(machine, RECORD, bytes(0x100))
            cases[f"buffer-{entry:x}-{cursor}"] = replay.run_slice(machine, entry, end, {}, cursor, expected, args=(RECORD,))
            proofs.require(trace.unchanged(machine, RECORD, record), "The original record-buffer heading changed its receiver")
    return cases


def controls(machine, reverse):
    ordered = replay.ordered
    cases = {}
    entry = 0x4A2790
    sizes = machine.source_tag("writeSize", entry, 0x4A27C8)
    chars = machine.source_tag("writeChar", entry, 0x4A27C8)
    proofs.require(sizes == chars, "The original write usage tags must share their literal")
    question = replay.text(machine, entry, 0x4A27BE)
    for accepted, cursor in ordered(((True, 0), (True, WRAP), (False, 0)), reverse):
        token = question if accepted else b"ordinary-value"
        content = ring.packed(0, RECORD + 0x20).ljust(0x20, b"\0") + token + b"\0"
        fixture = trace.guarded(machine, RECORD, content)
        end = 0x4A27DA if accepted else 0x4A27DC
        expected = machine.string(sizes) + b" " + LINE if accepted else b""
        cases[f"write-{int(accepted)}-{cursor}"] = replay.run_slice(machine, 0x4A27BC, end, {"r5": RECORD}, cursor, expected)
        proofs.require(trace.unchanged(machine, RECORD, fixture), "The original write option changed its argv")

    entry = 0x70B9DC
    active = machine.source_tag("MDV", entry, 0x70B9EA)
    gate = machine.word(0x70B814)
    for value, (enabled, cursor) in ordered([(v, mode) for v in (0, 1, 0x102) for mode in MODES], reverse):
        machine.fixture(gate, bytes((enabled,)))
        original = bytearray([0xA7]) * 0x2E0
        trace.guarded(machine, RECORD, original)
        original[0x2DC] = value & 0xFF
        expected = machine.string(active) + replay.text(machine, entry, 0x70B9F8 if value else 0x70BA02) + LINE if enabled else b""
        cases[f"mdv-{value}-{int(enabled)}-{cursor}"] = replay.run_slice(machine, entry, 0x70BA14, {}, cursor, expected,
                                                                        args=(RECORD, value))
        proofs.require(trace.unchanged(machine, RECORD, trace.GUARD + original + trace.GUARD), "The original MDV state byte or guards differ")

    entry = 0x789440
    invalid = machine.source_tag("INVALID", entry, 0x789ED4)
    for mode, cursor in ordered(((0x211, 0), (0xFFFFFFFF, WRAP), (0x200, 0)), reverse):
        expected = replay.text(machine, entry, 0x789ED2) if mode == 0x200 else machine.string(invalid)
        cases[f"format-{mode}-{cursor}"] = replay.run_slice(machine, 0x789ECC, 0x789EDE, {}, cursor, expected,
                                                             args=(0, mode))
    return cases


def selector_text(machine, owner, table_rva, select):
    step = machine.uc.mem_read(machine.base + table_rva + select, 1)[0]
    return replay.text(machine, owner, table_rva + 2 * step)


def structured(machine, reverse):
    ordered = replay.ordered
    cases = {}
    formatter_context = machine.word(0x6CDEB8)
    for entry, load in ordered(((0x6CE000, 0x6CE00C), (0x6CE038, 0x6CE042)), reverse):
        heading = machine.source_tag("Func", entry, load)
        suffix = replay.text(machine, entry, 0x6CE018) if entry == 0x6CE000 else b""
        for mode, value, enabled, cursor in ordered(((17, 0xF1234567, True, 0), (0, 29, True, WRAP),
                                                     (9, 0x80000000, False, 0)), reverse):
            trace.with_context(machine, formatter_context, enabled)
            title = f"fixture-{mode}".encode("ascii")
            record = trace.guarded(machine, RECORD, title + b"\0")
            label = (selector_text(machine, 0x6CD890, 0x6CD89C, mode) if mode < 10
                     else replay.text(machine, 0x6CD890, 0x6CD8C6))
            tail = suffix + f"{value:08X}".encode("ascii") if suffix else b""
            expected = b"[P]" + label + machine.string(heading) + title + tail + LINE if enabled else b""
            cases[f"func-{entry:x}-{mode}"] = machine.run(entry, (mode, RECORD, value), cursor, expected)
            proofs.require(trace.unchanged(machine, RECORD, record), "The original function diagnostic mutated its label")

    dma_context = machine.word(0x710604)
    proofs.require(dma_context == machine.word(0x71054C), "The original DMA helper and owner contexts differ")
    title = replay.text(machine, 0x710550, 0x710558)
    dmac = machine.source_tag("330Dmac", 0x710550, 0x710560)
    for enabled, cursor in ordered(MODES, reverse):
        trace.with_context(machine, dma_context, enabled)
        expected = b"[P]" + title + LINE + b"[P]" + machine.string(dmac) + 2 * LINE if enabled else b""
        cases[f"dmac-{int(enabled)}-{cursor}"] = replay.run_slice(machine, 0x710550, 0x71056C, {}, cursor, expected)

    logger_cell = machine.word(0x5F03D0) + 8
    machine.fixture(logger_cell, ring.packed(ring.CONTEXT))
    source_prefix = (b"[P]" + selector_text(machine, 0x5EFFFC, 0x5F0008, 0)
                     + selector_text(machine, 0x5F003C, 0x5F0048, 0))
    for tag, entry, load, end in ordered((("Src", 0x5EA130, 0x5EA132, 0x5EA138), ("Dst", 0x5EA162, 0x5EA164, 0x5EA16A)), reverse):
        source = machine.source_tag(tag, 0x5EA00C, load)
        for enabled, cursor in ordered(MODES, reverse):
            machine.uc.mem_write(ring.CONTEXT, machine.context[:8] + bytes((enabled, 0, 0, 0)))
            expected = source_prefix + machine.string(source) + LINE if enabled else b""
            cases[f"direction-{tag}-{int(enabled)}-{cursor}"] = replay.run_slice(machine, entry, end, {"r4": RECORD},
                                                                                 cursor, expected)
    return cases


def build(tree: Path, reverse: bool) -> dict:
    machine = DiagnosticSources(tree)
    cases = {}
    for group in replay.ordered((reports, controls, structured), reverse):
        cases.update(group(machine, reverse))
    return {"evidence": EVIDENCE, "schema": "libmpr-record-control-diagnostic-v1", "cases": cases,
            "tags": ["330Dmac", "Dst", "Func", "INVALID", "MCMD", "MDV", "RECBUF", "Src", "ThreadInfo", "writeChar", "writeSize"]}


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
        proofs.require(sha256(stored).hexdigest() == LEDGER_SHA256, "The E9853 diagnostic ledger differs")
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
