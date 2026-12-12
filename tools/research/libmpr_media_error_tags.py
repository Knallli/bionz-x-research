"""Verify original media error and status tag output and selection paths."""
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

EVIDENCE = "E9862"
LEDGER = scope.MAP / "media-error-tag-contracts.jsonl"
LEDGER_SHA256 = "fdaae3f513322ce926f94d283eb3dc644261a24f815bed910b0de6d42b56a1f0"
LINE = b"\r\n"
WRAP = proofs.WRAP
RECORD = replay.RECORD

PLAIN = {
    "BbCtrl": (0x34F904, 0x34F94A, 0x34F950, "context", 0x34F174, b""),
    "DFA": (0x33F134, 0x33F1B0, 0x33F1B6, "byte", 0x33F5A4, LINE),
    "EXISTS": (0x619F3C, 0x61A6A4, 0x61A6B2, "byte", 0x61B68C, LINE),
    "NBL": (0x34E774, 0x34E77E, 0x34E784, "byte", 0x34DFA8, LINE),
    "RSM": (0x700E58, 0x700E5E, 0x700E64, "byte", 0x701374, LINE),
    "ThreadPlot": (0x8E8638, 0x8E8654, 0x8E865A, None, None, b""),
    "ThreadProt": (0x8E8694, 0x8E86C6, 0x8E86CC, None, None, b""),
    "msec": (0x69A50C, 0x69A840, 0x69A846, "pointer", 0x638798, b""),
}
ERRORS = {
    "FILE_NOT_FOUND": (0x5BBA18, 0x5BBB2C, 0x5BBB36, 0x5BD99C, 0x5E1),
    "META": (0x580148, 0x580286, 0x580290, 0x58062C, 0x3B6),
    "WRITE": (0x6207C0, 0x6208B4, 0x6208BE, 0x6231E0, 0x1311),
}
FLASH_OWNER = 0x32D2A4
FLASH_SITES = (0x32D2D4, 0x32D2DC, 0x32D2E4, 0x32D2E8)


def original_site(machine, context, tag, owner, load, register=0):
    target = machine.source_pointer(owner, load) - machine.base
    candidate = xref.Candidate("thumb_ldr_literal_reloc", load, load, register, target)
    row = xref.verify(machine.decoder, context, candidate)
    proofs.require(row["verified"] and int(row["function"], 16) == owner
                   and tag in machine.strings.suffix_tags(target), f"{tag}: original tag reference differs")
    return owner, load, target


def literal(machine, index, tag):
    owner, load, _ = index[tag][0]
    return replay.text(machine, owner, load)


def contexts(machine, index, reverse):
    rows = {}
    for tag in replay.ordered(tuple(PLAIN), reverse):
        _, start, end, gate, slot, suffix = PLAIN[tag]
        variants = ((True, 0), (True, WRAP), (False, 0)) if gate else ((True, 0), (True, WRAP))
        for enabled, cursor in replay.ordered(variants, reverse):
            if gate == "context":
                trace.with_context(machine, machine.word(slot), enabled)
            elif gate == "byte":
                machine.fixture(machine.word(slot), bytes((enabled,)))
            elif gate == "pointer":
                machine.fixture(machine.word(slot), ring.packed(ring.CONTEXT))
                machine.uc.mem_write(ring.CONTEXT, machine.context[:8] + bytes((enabled, 0, 0, 0)))
            prefix = replay.text(machine, 0x61B634, 0x61B642) if tag == "EXISTS" else b""
            expected = prefix + literal(machine, index, tag) + suffix if enabled else b""
            rows[f"{tag}-{int(enabled)}-{cursor}"] = replay.run_slice(machine, start, end, {}, cursor, expected)

    for tag in replay.ordered(tuple(ERRORS), reverse):
        _, start, end, writer, line = ERRORS[tag]
        context = machine.source_pointer(writer, writer + 6)
        first, second, separator = (replay.text(machine, writer, writer + delta) for delta in (0x14, 0x1C, 0x2C))
        for enabled, cursor in replay.ordered(((True, 0), (False, 0), (True, WRAP)), reverse):
            trace.with_context(machine, context, enabled)
            expected = (b"[P]" + first + second + str(line).encode("ascii") + separator
                        + literal(machine, index, tag) + LINE if enabled else b"")
            rows[f"{tag}-{int(enabled)}-{cursor}"] = replay.run_slice(machine, start, end, {}, cursor, expected)
    return rows


def selectors(machine, index, reverse):
    rows = {}
    for number, cursor in replay.ordered(((0, 0), (0x1234, WRAP), (0xFFFFFFFF, 0)), reverse):
        obj = bytes(0x24) + ring.packed(number)
        saved = trace.guarded(machine, RECORD, obj)
        expected = literal(machine, index, "Disc") if number else b""
        rows[f"disc-{number}"] = replay.run_slice(machine, 0x39279A, 0x3927A8, {"r4": RECORD}, cursor, expected)
        proofs.require(trace.unchanged(machine, RECORD, saved), "Disc: guarded original source changed")

    for enabled, cursor in replay.ordered(((True, 0), (False, 0), (True, WRAP)), reverse):
        machine.uc.mem_write(ring.CONTEXT, machine.context[:8] + bytes((enabled, 0, 0, 0)))
        saved = trace.guarded(machine, RECORD, ring.packed(ring.CONTEXT))
        expected = literal(machine, index, "MprLib") if enabled else b""
        rows[f"mprlib-{int(enabled)}-{cursor}"] = replay.run_slice(
            machine, 0x87AED8, 0x87AEE0, {"r4": RECORD}, cursor, expected)
        proofs.require(trace.unchanged(machine, RECORD, saved), "MprLib: guarded original source changed")

    for source, value, cursor in replay.ordered(((0x737A96, 0x30000, 0), (0x737A96, 0x30000, WRAP),
                                                (0x737AA0, 0x40000, 0)), reverse):
        expected = replay.text(machine, 0x737544, source)
        rows[f"storage-{value}-{cursor}"] = replay.run_slice(
            machine, 0x737A90, 0x737AAC, {}, cursor, expected, args=(0, 0, 0, value))
    return rows


def flash(machine, index, reverse):
    rows = {}
    check_at = RECORD + 0x11E8
    expected_table = (0x32D2D0, 0x32D2D8, 0x32D2E0, 0x32D2E8)
    proofs.require(tuple(0x32D2CC + 2 * entry for entry in machine.original.read(0x32D2CC, 4))
                   == expected_table, "The original flash selector table differs")
    for code in replay.ordered(tuple(range(4)), reverse):
        original = trace.guarded(machine, check_at, ring.packed(0xA1234567))
        rows[f"flash-{code}"] = replay.run_slice(machine, 0x32D2C4, 0x32D2F4,
                                                 {"r4": RECORD, "r6": code}, 0, b"")
        _, _, target = index["CS_FLSH"][code]
        want = original[:len(trace.GUARD)] + ring.packed(machine.base + target) + original[-len(trace.GUARD):]
        proofs.require(trace.unchanged(machine, check_at, want), "The original flash label or guards differ")
        rows[f"flash-{code}"]["selected_rva"] = target
    return rows


def build(tree, reverse):
    machine = DiagnosticSources(tree)
    context = xref.build_context(machine.original)
    sources = {tag: ((owner, load, 0),) for tag, (owner, load, *_) in (PLAIN | ERRORS).items()}
    sources.update({"Disc": ((0x392778, 0x39279C, 0),), "MprLib": ((0x87ABDC, 0x87AEDA, 1),),
                    "EXT_MS": ((0x737544, 0x737A96, 0),),
                    "CS_FLSH": tuple((FLASH_OWNER, load, 2) for load in FLASH_SITES)})
    index = {tag: [original_site(machine, context, tag, *site) for site in refs] for tag, refs in sources.items()}
    cases = {}
    for group in replay.ordered((contexts, selectors, flash), reverse):
        cases.update(group(machine, index, reverse))
    return {"schema": "libmpr-media-error-tag-contracts-v1", "evidence": EVIDENCE,
            "image_sha256": proofs.IMAGE_SHA256, "sites": index, "cases": cases, "substituted_calls": 0}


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
        proofs.require(sha256(stored).hexdigest() == LEDGER_SHA256, "Unexpected E9862 proof ledger")
    result = build(args.tree, args.reverse)
    payload = proofs.serialize(result)
    if args.action == "record":
        cpmap_shards.atomic_write(args.ledger, payload.decode("ascii"))
    else:
        proofs.require(payload == stored, "Original E9862 tag results differ")
    print(f"{EVIDENCE}: {len(result['sites'])} original tags, {len(result['cases'])} exact cases, SHA-256 {sha256(payload).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
