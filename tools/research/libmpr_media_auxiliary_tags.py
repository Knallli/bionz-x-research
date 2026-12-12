"""Verify original setup, formatting and forwarding of residual media tags."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path

from tools.research import cpmap_shards
from tools.research import libmpr_diagnostic_contracts as ring
from tools.research import libmpr_media_error_tags as base
from tools.research import libmpr_media_state_output_contracts as media
from tools.research import libmpr_media_trace_contracts as trace
from tools.research import libmpr_residual_table_contracts as proofs
from tools.research.libmpr_request_storage_contracts import DiagnosticSources

EVIDENCE = "E9868"
LEDGER = base.scope.MAP / "media-auxiliary-tag-contracts.jsonl"
LEDGER_SHA256 = "b1c4e119d8fbdef256118b84b25ff7f8cafd7433ebd80c3a8700307ac97c3317"
RECORD = media.RECORD
WRAP = proofs.WRAP
SITES = {
    "DIF_DB": (0x445C44, 0x445CF8, 1), "MSL": (0x47B3EC, 0x47B41E, 1),
    "Delete": (0x2580BC, 0x258130, 0), "HEADER": (0x567580, 0x56770E, 0),
    "RecCnt": (0x2CD908, 0x2CD91A, 1), "PROGRESS": (0x8CBB18, 0x8CBB24, 1),
}


def original_text(machine, tag):
    owner, load, _ = SITES[tag]
    return media.text(machine, owner, load)


def formatted(machine, reverse):
    result = {}
    for value, enabled, cursor in media.ordered(((20, True, 0), (0xFFFFFFFF, True, WRAP),
                                                (0xFFFF, False, 0)), reverse):
        machine.fixture(machine.word(0x46E8E8), bytes((enabled,)))
        data = trace.guarded(machine, RECORD, ring.packed(0, value))
        signed = value if value < 0x80000000 else value - 0x100000000
        expected_dif = original_text(machine, "DIF_DB") % (RECORD, signed) if enabled else b""
        result[f"dif-{value}-{int(enabled)}"] = media.run_slice(
            machine, 0x445CF2, 0x445CFE, {"r4": RECORD, "r6": value}, cursor, expected_dif)
        expected_msl = original_text(machine, "MSL") % (0x1234, value) if enabled else b""
        result[f"msl-{value}-{int(enabled)}"] = media.run_slice(
            machine, 0x47B418, 0x47B424, {"r4": RECORD, "r5": 0x1234}, cursor, expected_msl)
        proofs.require(trace.unchanged(machine, RECORD, data), "The original diagnostic sources changed")
    return result


def headings(machine, reverse):
    result = {}
    for cursor in media.ordered((0, WRAP), reverse):
        for tag, entry, end, suffix in (("Delete", 0x258130, 0x2581E4, base.LINE),
                                         ("HEADER", 0x56770E, 0x5677CE, b"")):
            result[f"{tag}-{cursor}"] = media.run_slice(machine, entry, end, {}, cursor,
                                                        original_text(machine, tag) + suffix)
    for enabled, cursor in media.ordered(((True, 0), (False, 0), (True, WRAP)), reverse):
        machine.fixture(machine.word(0x259B24), ring.packed(ring.CONTEXT))
        machine.fixture(machine.word(0x259B28), bytes(1))
        machine.uc.mem_write(ring.CONTEXT, machine.context[:8] + bytes((enabled, 0, 0, 0)))
        expected = original_text(machine, "RecCnt") if enabled else b""
        result[f"record-counter-{int(enabled)}-{cursor}"] = media.run_slice(
            machine, 0x2CD918, 0x2CD920, {}, cursor, expected)
    return result


def progress_context(machine, reverse):
    results = {}
    obj = machine.source_pointer(0x8CBB18, 0x8CBB1C)
    label = machine.source_pointer(0x8CBB18, 0x8CBB24)
    vtable = machine.word(0x7CB0B4)
    for fill in media.ordered((0xA7, 0x09), reverse):
        byte = bytes((fill,))
        machine.fixture(obj - 4, byte * 20)
        want = byte * 4 + ring.packed(vtable, label) + bytes((1,)) + byte * 7

        def constructor_observer(cpu, _address, _width, _data):
            proofs.require(cpu.mem_read(obj - 4, 20) == want, "Original progress context and guards differ")

        results[f"progress-{fill}"] = media.run_slice(machine, 0x8CBB18, 0x8CBB2A,
                                                        {}, 0, b"", stop_observer=constructor_observer)
    return results


def build(tree, reverse):
    machine = DiagnosticSources(tree)
    context = base.xref.build_context(machine.original)
    index = {tag: base.original_site(machine, context, tag, *witness) for tag, witness in SITES.items()}
    cases = {}
    for group in media.ordered((formatted, headings, progress_context), reverse):
        cases.update(group(machine, reverse))
    return {"schema": "libmpr-media-auxiliary-tags-v1", "evidence": EVIDENCE,
            "image_sha256": proofs.IMAGE_SHA256, "sites": index, "cases": cases, "substituted_calls": 0}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("record", "verify"))
    parser.add_argument("--tree", type=Path, default=base.scope.DEV)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    if args.action == "record":
        proofs.require(not args.ledger.exists(), f"Refusing to overwrite {args.ledger}")
    else:
        stored = args.ledger.read_bytes().replace(b"\r\n", b"\n")
        proofs.require(sha256(stored).hexdigest() == LEDGER_SHA256, "Unexpected E9868 proof ledger")
    result = build(args.tree, args.reverse)
    payload = proofs.serialize(result)
    if args.action == "record":
        cpmap_shards.atomic_write(args.ledger, payload.decode("ascii"))
    else:
        proofs.require(payload == stored, "Original E9868 tag results differ")
    print(f"{EVIDENCE}: {len(result['sites'])} original tags, {len(result['cases'])} exact cases, SHA-256 {sha256(payload).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
