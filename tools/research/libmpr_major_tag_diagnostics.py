"""Reproduce E9856 original media, sequence and buffer diagnostic paths."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path

from tools.research import cpmap_shards
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_diagnostic_contracts as ring
from tools.research import libmpr_media_state_output_contracts as replay
from tools.research import libmpr_media_trace_contracts as trace
from tools.research import libmpr_process_scope as scope
from tools.research import libmpr_residual_table_contracts as proofs
from tools.research.libmpr_request_storage_contracts import DiagnosticSources

EVIDENCE = "E9856"
LEDGER = scope.MAP / "major-tag-diagnostic-contracts.jsonl"
LEDGER_SHA256 = "25831fdd446f3d1c45512f3a2a889791aaf00014b01eb288c8112b49e0571b26"
LINE = b"\r\n"
RECORD = replay.RECORD
WRAP = proofs.WRAP

SITES = {
    "Avi": (0x25644C, 0x256450), "Mon": (0x25644C, 0x256450),
    "CPR": (0x608A50, 0x608A64), "DFB": (0x33E548, 0x33E5D6),
    "IFO": (0x6F52DC, 0x6F52FC), "M2PS": (0x48E3DC, 0x48E44E),
    "METAMGR": (0x614A58, 0x614B0E), "MMgrtoMprIf": (0x7A9AD0, 0x7AA2CA),
    "MON": (0x255230, 0x255296), "SEQ": (0x6D0448, 0x6D0450),
}


def original_sites(machine):
    context = xref.build_context(machine.original)
    rows = {}
    for tag, (owner, load) in SITES.items():
        target = machine.source_pointer(owner, load) - machine.base
        candidate = xref.Candidate("thumb_ldr_literal_reloc", load, load, 0, target)
        row = xref.verify(machine.decoder, context, candidate)
        proofs.require(row["verified"] and int(row["function"], 16) == owner
                       and tag in machine.strings.suffix_tags(target), f"{tag}: original tag reference differs")
        rows[tag] = {key: row[key] for key in ("load", "target", "function", "symbol", "function_source")}
    return rows


def tag_text(machine, tag):
    return replay.text(machine, *SITES[tag])


def returning(machine, reverse):
    cases = {}
    for cursor in replay.ordered((0, WRAP), reverse):
        cases[f"avi-mon-{cursor}"] = machine.run(0x25644C, (), cursor, tag_text(machine, "Avi") + LINE,
                                                 return_value=1)
    ready = machine.source_pointer(0x33E548, 0x33E54C)
    machine.fixture(ready, bytes(1))
    for enabled, cursor in replay.ordered(((True, 0), (False, 0), (True, WRAP)), reverse):
        machine.fixture(machine.word(0x33F5B8), bytes((enabled,)))
        expected = tag_text(machine, "DFB") + LINE if enabled else b""
        cases[f"dfb-{int(enabled)}-{cursor}"] = machine.run(0x33E548, (0,), cursor, expected, return_value=0)
    return cases


def structured(machine, reverse):
    cases = {}
    prefix = tuple(replay.text(machine, 0x611F34, load) for load in
                   (0x611F4A, 0x611F52, 0x611F62, 0x611F6A, 0x611F7A))
    routes = (("CPR", 0x608A50, 0x608A6A, 0x50, (RECORD,), {}),
              ("METAMGR", 0x614B06, 0x614B14, 0x5C8, (), {"r8": RECORD}))
    variants = ((41, True, 0), (0x1234, True, WRAP), (1, False, 0))
    for tag, entry, end, line, args, registers in replay.ordered(routes, reverse):
        for field, enabled, cursor in replay.ordered(variants, reverse):
            payload = trace.guarded(machine, RECORD, ring.packed(0, field))
            trace.with_context(machine, machine.word(0x611F8C), enabled)
            a, b, c, d, e = prefix
            expected = (b"[P]" + a + b + str(line).encode("ascii") + c + d + str(field).encode("ascii")
                        + e + tag_text(machine, tag) + LINE if enabled else b"")
            cases[f"{tag}-{field}-{int(enabled)}-{cursor}"] = replay.run_slice(
                machine, entry, end, registers, cursor, expected, args=args)
            proofs.require(trace.unchanged(machine, RECORD, payload), f"{tag}: guarded input changed")

    for value, cursor in replay.ordered(((0, 0), (0x1234, WRAP), (0xFFFFFFFF, 0)), reverse):
        payload = trace.guarded(machine, RECORD, ring.packed(value))
        expected = tag_text(machine, "M2PS") + f"{value:08X}".encode("ascii") + LINE
        cases[f"m2ps-{value}"] = replay.run_slice(machine, 0x48E44E, 0x48E462, {"r4": RECORD + 4},
                                                  cursor, expected)
        proofs.require(trace.unchanged(machine, RECORD, payload), "M2PS: guarded source changed")
    return cases


def gated(machine, reverse):
    cases = {}
    seq_gate = machine.word(0x6E2218)
    ifo_prefix = replay.text(machine, 0x6F52DC, 0x6F52F6)
    variants = ((1, True, 0), (0xFF, True, WRAP), (0, True, 0), (1, False, 0))
    for value, enabled, cursor in replay.ordered(variants, reverse):
        payload = trace.guarded(machine, RECORD, bytes((value,)))
        machine.fixture(seq_gate, bytes((enabled,)))
        end = 0x6F580E if not enabled else (0x6F5302 if value else 0x6F5338)
        expected = ifo_prefix + tag_text(machine, "IFO") if enabled and value else b""
        cases[f"ifo-{value}-{int(enabled)}-{cursor}"] = replay.run_slice(
            machine, 0x6F52DC, end, {}, cursor, expected, args=(RECORD,))
        expected = tag_text(machine, "SEQ") + LINE if enabled else b""
        cases[f"seq-{value}-{int(enabled)}-{cursor}"] = replay.run_slice(
            machine, 0x6D0448, 0x6D0456, {}, cursor, expected, args=(RECORD, RECORD + 4))
        expected = tag_text(machine, "MMgrtoMprIf") + LINE if value else b""
        cases[f"mmgr-{value}-{int(enabled)}-{cursor}"] = replay.run_slice(
            machine, 0x7AA2C6, 0x7AA2D0, {"r5": RECORD}, cursor, expected)
        proofs.require(trace.unchanged(machine, RECORD, payload), "gated reporter changed its source")

    for cursor in replay.ordered((0, WRAP), reverse):
        cases[f"mon-{cursor}"] = replay.run_slice(machine, 0x255296, 0x2552A2, {}, cursor,
                                                 tag_text(machine, "MON") + LINE)
    return cases


def build(tree: Path, reverse: bool) -> dict:
    machine = DiagnosticSources(tree)
    cases = {}
    for group in replay.ordered((returning, structured, gated), reverse):
        cases.update(group(machine, reverse))
    return {"schema": "libmpr-major-tag-diagnostics-v1", "evidence": EVIDENCE,
            "image_sha256": proofs.IMAGE_SHA256, "sites": original_sites(machine), "cases": cases,
            "substituted_calls": 0}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("record", "verify"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    if args.action == "record":
        proofs.require(not args.ledger.exists(), f"Refusing to overwrite {args.ledger}")
    else:
        stored = args.ledger.read_bytes().replace(b"\r\n", b"\n")
        proofs.require(sha256(stored).hexdigest() == LEDGER_SHA256, "Unexpected E9856 proof ledger")
    result = build(args.tree, args.reverse)
    payload = proofs.serialize(result)
    if args.action == "record":
        cpmap_shards.atomic_write(args.ledger, payload.decode("ascii"))
    else:
        proofs.require(payload == stored, "Original E9856 diagnostic results differ")
    print(f"{EVIDENCE}: {len(result['sites'])} original tags, {len(result['cases'])} exact cases, SHA-256 {sha256(payload).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
