"""Verify E9871 original libmpr media headings, selectors and queue diagnostics."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path

from tools.research import cpmap_shards
from tools.research import libmpr_diagnostic_contracts as ring
from tools.research import libmpr_media_state_output_contracts as media
from tools.research import libmpr_media_trace_contracts as trace
from tools.research import libmpr_process_scope as scope
from tools.research import libmpr_residual_table_contracts as proofs
from tools.research.libmpr_request_storage_contracts import DiagnosticSources

EVIDENCE = "E9871"
LEDGER = scope.MAP / "residual-camera-tag-contracts.jsonl"
LEDGER_SHA256 = "b726d93ec4e03191985eb1b88c578778a49b0f41e395c2d87b3f3f22c8a1bdce"
RECORD, WRAP = media.RECORD, proofs.WRAP
LINE = b"\r\n"
UNREACHED_SOURCES = {
    "AppFormat": (0x8D84F8, 0x8D8688), "AppFormatSub": (0x8D84F8, 0x8D86CC),
    "CMD_FACE_SET": (0x3627A0, 0x36295A), "CMD_NEXT_PHOTO_MOVIE": (0x3627A0, 0x36295A),
    "cache": (0x8E0C84, 0x8E0CEC), "mbpMemMgr": (0x7041AE, 0x7041E4),
}
FORMAT_ENTRY, FORMAT_END = 0x8D8688, 0x8D8712
FORMAT_TABLE = (0x8D86A2, 0x8D86A6, 0x8D86AA, 0x8D86AE, 0x8D86B2,
                0x8D86B6, 0x8D86BA, 0x8D86C2, 0x8D86C2, 0x8D86BE)
FORMAT_SHIFTS = (0, 0x44)
MEMINFO_ENTRY = 0x7146F8
MEMINFO_LOADS = (0x714710, 0x71475C, 0x714776)
MEMCONDIG_PATHS = ((0x712A6A, 0x712A70, 0x712A78), (0x712A88, 0x712A8E, 0x712A96))
QUEUE_WRITER = 0x721EA8
QUEUE_BOUNDARY = 0x721DEC
QUEUE_PATHS = {
    "front-empty": (0x50201C, 0, (0x502026, 0x50202A, 0x50202C), 0x47),
    "pop-empty": (0x50207C, 0, (0x502084, 0x502088, 0x50208A), 0x73),
    "push-full": (0x5017B0, 2, (0x5017BC, 0x5017C0, 0x5017C2), 0x2D),
}


def pointer(machine, load):
    return machine.source_pointer(load, load)


def original(machine, load):
    return machine.string(pointer(machine, load))


def sources(machine):
    result = {}
    for tag, (owner, load) in UNREACHED_SOURCES.items():
        target = pointer(machine, load) - machine.base
        proofs.require(tag in machine.strings.suffix_tags(target) and any(
            row["kind"] == "thumb_ldr_literal_reloc" and row["reason"] == "not_reached"
            and tuple(int(row[key], 16) for key in ("exidx_start", "site", "target")) == (owner, load, target)
            for row in machine.sources[tag]["unverified_sites"]), f"{tag}: E2742 Thumb candidate differs")
        result[tag] = ((load, target),)
    verified = {"Unknown": ((0x1D735C, 0x1D746A),),
                "MemCondig": tuple((0x712980, load) for _, load, _ in MEMCONDIG_PATHS),
                "MPR_UTIL": tuple((entry, loads[0]) for entry, _, loads, _ in QUEUE_PATHS.values()),
                "QUEUE": tuple((entry, loads[0]) for entry, _, loads, _ in QUEUE_PATHS.values())}
    for tag, sites in verified.items():
        result[tag] = tuple((load, machine.source_tag(tag, owner, load) - machine.base) for owner, load in sites)
    targets = tuple(pointer(machine, load) - machine.base for load in MEMINFO_LOADS)
    proofs.require(all("MemInfo" in machine.strings.suffix_tags(target) for target in targets),
                   "Original memory mode diagnostic tag differs")
    result["MemInfo"] = tuple(zip(MEMINFO_LOADS, targets, strict=True))
    return result


def print_formats(machine, reverse):
    for shift in FORMAT_SHIFTS:
        table = 0x8D8698 + shift
        decoded = tuple(table + 2 * entry for entry in machine.original.read(table, 10))
        proofs.require(decoded == tuple(load + shift for load in FORMAT_TABLE), "Original format table differs")
    cases = {}
    variants = [(choice, choice, False, 0) for choice in range(10)]
    variants.extend((choice, 10 - choice, True, WRAP) for choice in range(11))
    for primary, secondary, enabled, cursor in media.ordered(variants, reverse):
        primary_load = FORMAT_TABLE[primary] if primary < 10 else 0x8D86C2
        secondary_load = FORMAT_TABLE[secondary] + 0x44 if secondary < 10 else 0x8D8706
        loads = (0x8D8688, primary_load, 0x8D86CC, secondary_load) if enabled else (0x8D8688, primary_load, 0x8D870A)
        seen = []

        def observe_writer(_cpu, _site, _width, _data):
            seen.append((machine.reg(0) - machine.base, machine.reg(1)))

        want = [(pointer(machine, load) - machine.base, 1) for load in loads]
        expected = b"".join(original(machine, load) for load in loads)
        case = media.run_slice(machine, FORMAT_ENTRY, FORMAT_END, {"r4": primary, "r5": int(enabled), "r6": secondary},
                               cursor, expected, (machine.code(0x8CBFA6, observe_writer),))
        proofs.require(seen == want, "Original application format label order differs")
        case["source_loads"] = loads
        cases[f"app-format-{primary}-{secondary}-{int(enabled)}"] = case
    return cases


def headings(machine, reverse):
    cases = {}
    for cursor in media.ordered((0, WRAP), reverse):
        cases[f"command-usage-{cursor}"] = media.run_slice(
            machine, 0x36295A, 0x362A12, {}, cursor, original(machine, 0x36295A))
        values = (0x13245, 0xABC00000, 0xFFFFFFFF, 0x9876) if cursor else (0, 0x102, 0xFFFFFFFF, 0x35)
        saved = trace.guarded(machine, RECORD, ring.packed(*values))
        tokens = (original(machine, 0x7041E4), original(machine, 0x7041F0), original(machine, 0x7041FC))
        expected = b"".join(token + (b"%08X" % values[i]) for token, i in zip(tokens, (0, 1, 3), strict=True))
        cases[f"mux-work-{cursor}"] = media.run_slice(machine, 0x7041E4, 0x704216, {"r4": RECORD}, cursor,
                                                         expected + original(machine, 0x704208))
        cases[f"mux-work-{cursor}"]["fields"] = tuple(values[i] for i in (0, 1, 3))
        cases[f"mux-work-unallocated-{cursor}"] = media.run_slice(
            machine, 0x70420C, 0x704216, {"r4": RECORD}, cursor, original(machine, 0x70420C))
        proofs.require(trace.unchanged(machine, RECORD, saved), "Original mux-work reporting changed its source")
    for enabled, cursor in media.ordered(((0, 0), (1, 0), (255, WRAP)), reverse):
        machine.fixture(machine.relocated(0x8E0CF8), bytes((enabled,)))
        expected = original(machine, 0x8E0CEC) if enabled else b""
        cases[f"cache-{enabled}"] = machine.run(0x8E0CE4, (), cursor, expected, return_value=1)
    return cases


def unknown_aspect(machine, reverse):
    cases = {}
    machine.fixture(machine.relocated(0x259A60), ring.packed(ring.CONTEXT))
    machine.fixture(machine.relocated(0x259A5C), b"\0")
    for enabled, mask, cursor in media.ordered(((1, 1, 0), (1, 1, WRAP), (0, 1, 0), (1, 0, 0)), reverse):
        machine.fixture(machine.relocated(0x1CE600), bytes((enabled,)))
        machine.fixture(machine.relocated(0x19BEA8), ring.packed(mask))
        expected = machine.literal(0x1CE604) + original(machine, 0x1D746A) + machine.literal(0x1CE608)
        cases[f"unknown-aspect-{enabled}-{mask}-{cursor}"] = media.run_slice(
            machine, 0x1D746A, 0x1D7474, {}, cursor, expected if enabled and mask else b"")
    return cases


def memory_tags(machine, reverse):
    cases = {}
    machine.fixture(machine.relocated(0x714554), b"\1")
    for slot in (0x7145D8, 0x714608):
        machine.fixture(machine.relocated(slot), b"\0")
    variants = ((1, 0, 16, 5, 0, 17, 1, 0), (1, 1, 16, 5, 0, 20, 1, WRAP),
                (1, 0, 2, 3, 6, 1, 1, 0), (1, 1, 0, 2, 3, 6, 1, 0),
                (1, 0, 99, 4, 0, 17, 0, 0), (0, 1, 99, 4, 0, 17, 0, 0))
    # The guest long is 32 bits.
    system_format, selection_format = (original(machine, load).replace(b"%ld", b"%d")
                                       for load in MEMINFO_LOADS[:2])
    for enabled, system, kind, subtype, ram, table, found, cursor in media.ordered(variants, reverse):
        for slot in (0x7145DC, 0x71460C):
            machine.fixture(machine.relocated(slot), bytes((enabled,)))
        machine.fixture(pointer(machine, 0x7146FE), ring.packed(system))
        before = trace.guarded(machine, RECORD, ring.packed(0xDEADBEEF, 0xCAFEBABE))
        expected = (system_format % system) + LINE + (selection_format % (kind, subtype, ram, table)) + LINE
        if not found:
            expected += original(machine, 0x714776) + LINE
        case = machine.run(MEMINFO_ENTRY, (kind, subtype, RECORD, RECORD + 4), cursor,
                           expected if enabled else b"", return_value=found)
        after = before[:len(media.GUARD)] + ring.packed(ram, table) + before[-len(media.GUARD):]
        proofs.require(trace.unchanged(machine, RECORD, after), "Original memory mode fields or guards differ")
        case.update(area_mode=ram, table_mode=table, found=found)
        cases[f"mem-info-{enabled}-{system}-{kind}-{subtype}"] = case
    for enabled, value, cursor in media.ordered(((1, 0xFF372A, 0), (1, 0xFFFFFFFF, WRAP), (0, 0, 0)), reverse):
        machine.fixture(machine.relocated(0x71460C), bytes((enabled,)))
        saved = trace.guarded(machine, RECORD, bytes(0x14) + ring.packed(value))
        for entry, load, end in MEMCONDIG_PATHS:
            expected = (original(machine, load).replace(b"%08lx", b"%08X") % value) + LINE if enabled else b""
            cases[f"mem-condig-{load:x}-{enabled}-{value}"] = media.run_slice(
                machine, entry, end, {"r4": RECORD}, cursor, expected)
            proofs.require(trace.unchanged(machine, RECORD, saved), "Original memory address source or guards changed")
    return cases


def queue_tags(machine, reverse):
    cases = {}
    for name in media.ordered(tuple(QUEUE_PATHS), reverse):
        entry, count, loads, line = QUEUE_PATHS[name]
        fmt, path, operation = (pointer(machine, load) for load in loads)
        expected = machine.string(fmt) % (machine.string(path), line, machine.string(operation))
        saved = trace.guarded(machine, RECORD, ring.packed(count, 0, 0))
        seen = []

        def observe_formatter(_cpu, _site, _width, _data):
            seen.append(tuple(machine.reg(reg) for reg in range(4)))

        def observe_submit(cpu, _site, _width, _data):
            buffer = machine.reg(4)
            sp = cpu.reg_read(machine.arm.UC_ARM_REG_SP)
            submit_format = machine.relocated(0x721EE8)
            proofs.require(tuple(machine.reg(reg) for reg in range(4)) == (0x3C, 0, 1, submit_format)
                           and cpu.mem_read(sp, 4) == ring.packed(buffer), "Original queue submit arguments differ")
            proofs.require(cpu.mem_read(buffer, len(expected) + 1) == expected + b"\0",
                           "Original queue formatted bytes or terminator differ")

        hooks = (machine.code(QUEUE_WRITER, observe_formatter),)
        case = media.run_slice(machine, entry, QUEUE_BOUNDARY, {}, 0, b"", hooks, args=(RECORD,),
                               stop_observer=observe_submit)
        proofs.require(seen == [(fmt, path, line, operation)] and trace.unchanged(machine, RECORD, saved),
                       "Original queue source arguments or guards differ")
        case.update(buffer_sha256=sha256(expected).hexdigest(), buffer_size=len(expected), line=line)
        cases[name] = case
    seen = []

    def called_formatter(*_):
        seen.append(machine.pc())

    saved = trace.guarded(machine, RECORD, ring.packed(1, 0, 1))
    with machine.observe((machine.code(QUEUE_WRITER, called_formatter),)):
        cases["front-present"] = machine.run(0x50201C, (RECORD,), 0, b"", return_value=RECORD + 0x20C)
    proofs.require(not seen and trace.unchanged(machine, RECORD, saved), "Nonempty queue front path differs")
    return cases


def build(tree, reverse):
    machine = DiagnosticSources(tree)
    index = sources(machine)
    cases = {}
    groups = (print_formats, headings, unknown_aspect, memory_tags, queue_tags)
    for group in media.ordered(groups, reverse):
        cases.update(group(machine, reverse))
    return {"schema": "libmpr-residual-camera-tags-v1", "evidence": EVIDENCE,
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
        proofs.require(sha256(stored).hexdigest() == LEDGER_SHA256, "Unexpected E9871 proof ledger")
    result = build(args.tree, args.reverse)
    payload = proofs.serialize(result)
    if args.action == "record":
        cpmap_shards.atomic_write(args.ledger, payload.decode("ascii"))
    else:
        proofs.require(payload == stored, "Original E9871 tag results differ")
    print(f"{EVIDENCE}: {len(result['sites'])} original tags, {len(result['cases'])} exact cases, SHA-256 {sha256(payload).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
