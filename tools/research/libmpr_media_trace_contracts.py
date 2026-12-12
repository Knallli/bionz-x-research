#!/usr/bin/env python3
"""Verify E9839 original libmpr media-stage trace output."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct

from tools.research import libmpr_diagnostic_contracts as ring
from tools.research import libmpr_residual_table_contracts as proofs
from tools.research.libmpr_media_output_contracts import verify_call
from tools.research.libmpr_media_state_output_contracts import GUARD, RECORD, ordered, run_slice, text, thumb_lr
from tools.research.libmpr_request_storage_contracts import DiagnosticSources

EVIDENCE = "E9839"
SCHEMA = "libmpr-media-trace-output-v1"
LEDGER = proofs.tags.MAP / "media-trace-output-contracts.json"
LEDGER_SHA256 = "3c152a1b855d20c7659e6c19e1fe981f09e005c6555f174a002f1d432fbf4e25"
COMMAND_REPORTS = (
    (0x8558E4, 0x7E7EA8, (0x8558F2, 0x855908), (0x8558FC, 0x855910, 0x85591A), (0x855900, 0x855914, 0x85591C)),
    (0x94A8C8, 0x8F907C, (0x94A8D8, 0x94A8E6), (0x94A8E0, 0x94A8F2, 0x94AA14), (0x94A8F4, 0x94A8F4, 0x94AA16)),
)
USAGE_REPORTS = ((0x945614, 0x94562A, 0x94562C, 0x945622), (0x945650, 0x945662, 0x945664, 0x94565A),
                 (0x945670, 0x945682, 0x945684, 0x94567A))
RECORDER_WRITER = 0x59DD1C
RECORDER_MAIN = 0x59AE74
RECORDER_DEBUG = 0x59C7C0
EF_OWNER, EF_HEADING, EF_NUMBER = 0x5927E0, 0x5938E0, 0x593930


def guarded(m, address, payload):
    contents = GUARD + bytes(payload) + GUARD
    m.uc.mem_write(address - len(GUARD), contents)
    return contents


def unchanged(m, address, contents):
    return m.uc.mem_read(address - len(GUARD), len(contents)) == contents


def with_context(m, address, enabled):
    m.fixture(address, m.context[:8] + bytes((enabled, 0, 0, 0)))


def argv_fixture(m, token):
    header = ring.packed(RECORD + 0x10, RECORD + 0x20).ljust(0x10, b"\0")
    return guarded(m, RECORD, header + b"command\0".ljust(0x10, b"\0") + token + b"\0")


def replay_commands(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)
    calls = []

    def called(cpu, site, _size, _data):
        calls.append((site - m.base, m.reg(0), thumb_lr(m, cpu)))

    reports = {}
    for entry, writer, options, labels, sites in ordered(COMMAND_REPORTS, reverse):
        series = m.source_tag("SERIES", entry, labels[0])
        reset = m.source_tag("RESET", entry, labels[1])
        invalid = m.source_pointer(entry, labels[2])
        sources = (series, reset, invalid)
        for site in set(sites):
            verify_call(m, entry, site, writer)
        opt_series, opt_reset = [text(m, entry, opt) for opt in options]
        slot = m.source_pointer(writer, writer)
        m.fixture(slot, ring.packed(ring.CONTEXT))
        modes = [("series", opt_series, 0, True, 0), ("reset", opt_reset, 1, True, 0),
                 ("series-uppercase-wrap", opt_series.upper(), 0, True, proofs.WRAP),
                 ("reset-uppercase-wrap", opt_reset.upper(), 1, True, proofs.WRAP),
                 ("invalid", b"unknown-option", 2, True, 0), ("disabled", opt_reset, 1, False, 0)]
        results = {}
        for name, token, select, enabled, start in ordered(modes, reverse):
            fixture = argv_fixture(m, token)
            m.uc.mem_write(ring.CONTEXT, m.context[:8] + bytes((enabled, 0, 0, 0)))
            source, site = sources[select], sites[select]
            output = m.string(source) + b"\r\n" if enabled else b""
            calls.clear()
            hooks = (m.code(writer, called),)
            if select < 2:
                results[name] = run_slice(m, entry, site + 4, {}, start, output, hooks, args=(2, RECORD))
            else:
                with m.observe(hooks):
                    results[name] = m.run(entry, (2, RECORD), start, output, return_value=0)
            proofs.require(calls == [(writer, source, (site + 4) | 1)] and unchanged(m, RECORD, fixture),
                           f"{entry:#x}/{name}: original media option or read-only argument differs")
            results[name].update(source=hex(source - m.base), choice=select, gate=enabled)
        reports[hex(entry)] = results

    usage_reports = {}
    for entry, load, call, valid in ordered(USAGE_REPORTS, reverse):
        writer = 0x8F907C
        source = m.source_tag("USAGE", entry, load)
        verify_call(m, entry, call, writer)
        fixture = argv_fixture(m, b"7")
        results = {}
        for name, argc, enabled, start in ordered([("missing", 1, True, 0), ("extra-wrap", 3, True, proofs.WRAP),
                                                  ("missing-disabled", 1, False, 0), ("accepted-argc", 2, True, 0)], reverse):
            calls.clear()
            m.uc.mem_write(ring.CONTEXT, m.context[:8] + bytes((enabled, 0, 0, 0)))
            hooks = (m.code(writer, called),)
            if argc == 2:
                results[name] = run_slice(m, entry, valid, {}, start, b"", hooks, args=(argc, RECORD))
            else:
                output = m.string(source) + b"\r\n" if enabled else b""
                with m.observe(hooks):
                    results[name] = m.run(entry, (argc, RECORD), start, output, return_value=0)
            expected_calls = [(writer, source, (call + 4) | 1)] if argc != 2 else []
            proofs.require(calls == expected_calls and unchanged(m, RECORD, fixture), f"{entry:#x}/{name}: original usage differs")
            results[name].update(argc=argc, gate=enabled)
        usage_reports[hex(entry)] = {"source": hex(source - m.base), "cases": results}
    return {"series_reset": reports, "usage": usage_reports, "tags": ["RESET", "SERIES", "USAGE"]}


def replay_recorder(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)
    main = m.source_tag("Main", RECORDER_MAIN, 0x59B9B0)
    proxy = m.source_tag("Proxy", RECORDER_MAIN, 0x59B9A6)
    debugging = m.source_tag("DEBUGGING", RECORDER_DEBUG, 0x59CC72)
    first_debug = m.source_pointer(RECORDER_DEBUG, 0x59CC4A)
    log = m.source_pointer(RECORDER_WRITER, 0x59DD22)
    decorations = tuple(text(m, RECORDER_WRITER, load) for load in (0x59DD32, 0x59DD3A, 0x59DD4A, 0x59DD5A))
    calls = []

    def called(cpu, site, _size, _data):
        calls.append((site - m.base, m.reg(0), m.reg(1), m.reg(2), thumb_lr(m, cpu)))

    def fmt(source, value, line):
        a, b, c, d = decorations
        return b"[P]" + a + b + str(line).encode() + c + m.string(source) + d + str(value).encode() + b"\r\n"

    for owner, site in ((RECORDER_MAIN, 0x59B9B8), (RECORDER_DEBUG, 0x59CC6E), (RECORDER_DEBUG, 0x59CC7C)):
        verify_call(m, owner, site, RECORDER_WRITER)
    frame = RECORD + 0x500
    modes = [("main", 0, 17, True, 0), ("proxy", 1, 299, True, 0),
             ("proxy-non-one-wrap", 2, 31, True, proofs.WRAP), ("main-disabled", 0, 17, False, 0)]
    selectors = {}
    for name, mode, value, enabled, start in ordered(modes, reverse):
        obj = guarded(m, RECORD, bytes(0xC8) + bytes((mode,)))
        before = guarded(m, frame, bytes(0x40) + ring.packed(value))
        with_context(m, log, enabled)
        calls.clear()
        source, line = (proxy, 0x76A) if mode else (main, 0x76C)
        output = fmt(source, value, line) if enabled else b""
        selectors[name] = run_slice(m, 0x59B99E, 0x59B9BC, {"r4": RECORD, "r7": frame}, start,
                                    output, (m.code(RECORDER_WRITER, called),), args=(17,))
        proofs.require(calls == [(RECORDER_WRITER, source, value, line, 0x59B9BD)]
                       and unchanged(m, RECORD, obj) and unchanged(m, frame, before),
                       f"{name}: original recorder handoff or supplied output frame differs")
        selectors[name].update(mode=mode, prior_word=value, gate=enabled)

    modes = [("higher", 311, 139, True, 0), ("lower-wrap", 49, 141, True, proofs.WRAP),
             ("equal", 50, 50, True, 0), ("disabled", 311, 139, False, 0)]
    debug = {}
    for name, observed, minimum, enabled, start in ordered(modes, reverse):
        data = bytearray(b"\x3D" * 0x30C)
        guarded(m, RECORD, data)
        winner = max(observed, minimum)
        struct.pack_into("<I", data, 0x308, winner)
        with_context(m, log, enabled)
        calls.clear()
        output = fmt(first_debug, minimum, 0x2F5) + fmt(debugging, winner, 0x2F6) if enabled else b""
        run_slice(m, 0x59CC58, 0x59CC6C, {"r4": RECORD, "r9": minimum}, 0, b"",
                  args=(first_debug, observed, 0, 0))
        proofs.require(unchanged(m, RECORD, GUARD + bytes(data) + GUARD), f"{name}: original recorder max field differs")
        debug[name] = run_slice(m, 0x59CC6C, 0x59CC80, {"r4": RECORD, "r9": minimum}, start,
                                output, (m.code(RECORDER_WRITER, called),), args=(first_debug, observed, 0x2F5))
        proofs.require(calls == [(RECORDER_WRITER, first_debug, minimum, 0x2F5, 0x59CC73),
                                 (RECORDER_WRITER, debugging, winner, 0x2F6, 0x59CC81)]
                       and unchanged(m, RECORD, GUARD + bytes(data) + GUARD),
                       f"{name}: original recorder max field or writer values differ")
        debug[name].update(observed=observed, minimum=minimum, stored=winner, gate=enabled)

    ef_log = m.source_pointer(EF_NUMBER, 0x593936)
    proofs.require(ef_log == m.source_pointer(EF_HEADING, 0x5938E6), "original EF reporter context differs")
    head = m.source_tag("EF", EF_OWNER, 0x592B58)
    fields = [m.source_tag("EF", EF_OWNER, load) for load in (0x592B62, 0x592B6E, 0x592B7A)]
    decoration = tuple(text(m, EF_NUMBER, load) for load in (0x593946, 0x59394E, 0x59395E, 0x59396E))
    proofs.require(tuple(text(m, EF_HEADING, load) for load in (0x5938F4, 0x5938FC, 0x59390C)) == decoration[:3],
                   "original EF heading and number prefixes differ")
    for site, writer in ((0x592B5E, EF_HEADING), (0x592B6A, EF_NUMBER), (0x592B76, EF_NUMBER), (0x592B82, EF_NUMBER)):
        verify_call(m, EF_OWNER, site, writer)
    modes = [("ordinary", 0x3D, 0x1234, True, 0), ("changed-wrap", 0xABCD1234, 0xFFFF, True, proofs.WRAP),
             ("disabled", 0x3D, 0x1234, False, 0)]
    ef = {}
    for name, first, second, enabled, start in ordered(modes, reverse):
        a, b, c, d = decoration
        header = b"[P]" + a + b + b"867" + c + m.string(head) + b"\r\n"
        numbers = (0, first, second)
        rows = [b"[P]" + a + b + str(line).encode() + c + m.string(ptr) + d + f"{number:08X}".encode() + b"\r\n"
                for line, ptr, number in zip((868, 869, 870), fields, numbers, strict=True)]
        calls.clear()
        with_context(m, ef_log, enabled)
        output = header + b"".join(rows) if enabled else b""
        hooks = (m.code(EF_HEADING, called), m.code(EF_NUMBER, called))
        ef[name] = run_slice(m, 0x592B58, 0x592B86, {"r8": first, "r11": second}, start, output, hooks)
        expected = [(EF_HEADING, head, 0x363, 0, 0x592B63),
                    *((EF_NUMBER, src, num, line, lr) for src, num, line, lr in
                      zip(fields, numbers, (0x364, 0x365, 0x366), (0x592B6F, 0x592B7B, 0x592B87), strict=True))]
        proofs.require(calls == expected, f"{name}: original EF values or native emitter handoff differ")
        ef[name].update(first=first, second=second, gate=enabled)
    return {"selector": selectors, "debugging": debug, "ef": ef, "tags": ["DEBUGGING", "EF", "Main", "Proxy"]}


INPUT_LABEL, INPUT_HEADER = 0x6052FC, 0x6051EC
INPUT_REPORTS = (
    (0x6028D4, 0x6028DA, 0x6028DC, (0x6028E0,), (0x6028E2,)), (0x602938, 0x60293E, 0x602940, (0x602944,), (0x602946,)),
    (0x60299C, 0x6029A6, 0x6029AC, (0x6029BC,), (0x6029BE,)),
    (0x602A30, 0x602A3A, 0x602A3E, (0x602A92, 0x602A54), (0x602A94, 0x602A56)),
)
ACCESS_WRITER = 0x7871CC
ACCESS_REPORTS = ((0x7C6CE4, 0x7C6CEC, 0x7C6D0A, 0x7C6D14), (0x7C6F74, 0x7C6F7C, 0x7C6F82, 0x7C6F8E),
                  (0x7C71C0, 0x7C71C6, 0x7C71CE, 0x7C71D4))
DISPATCH = 0x7AD7F4
DISPATCH_TARGETS = (0x7AD834, 0x7AD868, 0x7AD8A2, 0x7AD8C8, 0x7AD908, 0x7AD924, 0x7AD93E, 0x7AD9F0)
DISPATCH_LABELS = ((0x7AD838, 0x7AD83A), (0x7AD86C, 0x7AD86E), (0x7AD8A2, 0x7AD8A8), (0x7AD8CE, 0x7AD8D0),
                   (0x7AD90A, 0x7AD90E), (None, None), (0x7AD942, 0x7AD948), (0x7AD9F0, 0x7AD9F6))


def replay_inputs(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)
    label_gate = m.source_pointer(INPUT_LABEL, INPUT_LABEL)
    header_gate = m.source_pointer(INPUT_HEADER, INPUT_HEADER)
    proofs.require(label_gate != header_gate, "independent original input report gates differ")
    decoration = tuple(text(m, INPUT_HEADER, load) for load in (0x6051FA, 0x60520A))
    seen = []

    def called(cpu, site, _size, _data):
        seen.append((site - m.base, m.reg(0), thumb_lr(m, cpu)))

    hooks = tuple(m.code(site, called) for site in (INPUT_HEADER, INPUT_LABEL))
    results = {}
    for entry, header_load, header_call, source_loads, calls in ordered(INPUT_REPORTS, reverse):
        header = m.source_pointer(entry, header_load)
        verify_call(m, entry, header_call, INPUT_HEADER)
        sides = [(choice, source, call) for choice, (source, call) in enumerate(zip(source_loads, calls, strict=True))]
        for choice, load, call in ordered(sides, reverse):
            verify_call(m, entry, call, INPUT_LABEL)
            source = m.source_tag("In", entry, load)
            cases = {}
            modes = [("normal", True, True, 0), ("wrap", True, True, proofs.WRAP), ("disabled", False, False, 0),
                     ("header-only", True, False, 0), ("label-only", False, True, 0)]
            for name, header_enabled, label_enabled, start in ordered(modes, reverse):
                initial = guarded(m, RECORD, bytes(0x20))
                m.fixture(header_gate, bytes((header_enabled,)))
                m.fixture(label_gate, bytes((label_enabled,)))
                seen.clear()
                first, second = decoration
                output = (first + m.string(header) + second + b"\r\n" if header_enabled else b"")
                output += m.string(source) + b"\r\n" if label_enabled else b""
                cases[name] = run_slice(m, entry, call + 4, {}, start, output, hooks, args=(RECORD, choice, 0, 0))
                required = [(INPUT_HEADER, header, (header_call + 4) | 1),
                            (INPUT_LABEL, source, (call + 4) | 1)]
                proofs.require(seen == required and unchanged(m, RECORD, initial), f"{entry:#x}/{name}: original input-stage handoff differs: {seen}")
                cases[name].update(header_gate=header_enabled, label_gate=label_enabled, source=hex(source - m.base), choice=choice)
            results[hex(load)] = {"owner": hex(entry), "cases": cases}
    return {"sources": results, "tags": ["In"]}


def replay_access(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)
    views, copies = [], []

    def called(cpu, _site, _size, _data):
        views.append((m.reg(0), m.reg(1), m.reg(2), thumb_lr(m, cpu)))

    def copied(cpu, _site, _size, _data):
        copies.append((m.reg(0), m.reg(1), m.reg(2), thumb_lr(m, cpu)))

    provider = m.image.plt_slots[m.base + 0x192410]
    definition = m.image.places[provider]
    proofs.require((definition["symbol"], definition["provider"]) == ("memcpy", "libc.so.6"), "original access copy provider differs")
    copy_pc = definition["value"] & ~1
    source_data, flag, target = RECORD + 0x100, RECORD + 0x200, RECORD + 0x300
    outputs = {}
    for owner, gate_load, load, call in ordered(ACCESS_REPORTS, reverse):
        gate = m.source_pointer(owner, gate_load)
        tagged = m.source_tag("MbpAcsr", owner, load)
        verify_call(m, owner, call, ACCESS_WRITER)
        cases = {}
        for name, seed, enabled, start in ordered([("normal", 17, True, 0), ("changed-wrap", 29, True, proofs.WRAP),
                                                   ("disabled", 17, False, 0)], reverse):
            contents = bytes((seed + 11 * i) & 0xFF for i in range(0x8C))
            initial = guarded(m, source_data, contents)
            original = guarded(m, target, b"\x3D" * len(contents))
            before_flag = guarded(m, flag, b"\xFF")
            m.fixture(gate, bytes((enabled,)))
            views.clear()
            copies.clear()
            output = m.string(tagged) + b"\r\n" if enabled else b""
            hooks = (m.code(ACCESS_WRITER, called), (m.unicorn.UC_HOOK_CODE, copied, copy_pc, copy_pc))
            cases[name] = run_slice(m, owner, call + 4, {}, start, output, hooks, args=(RECORD, source_data, flag, target))
            copy_expected = owner == 0x7C6CE4
            proofs.require(views == [(tagged, int(enabled), 0, (call + 4) | 1)]
                           and copies == ([(target, source_data, 0x8C, 0x7C6D0B)] if copy_expected else [])
                           and unchanged(m, source_data, initial)
                           and unchanged(m, target, initial if copy_expected else original)
                           and unchanged(m, flag, GUARD + b"\0" + GUARD if copy_expected else before_flag),
                           f"{owner:#x}/{name}: original access output, copy or guards differ")
            cases[name].update(gate=enabled, seed=seed, original_copy=copy_expected)
        outputs[hex(owner)] = {"source": hex(tagged - m.base), "cases": cases}
    return {"sources": outputs, "tags": ["MbpAcsr"]}


def replay_dispatch(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)
    computed = tuple(0x7AD824 + 2 * offset for offset in struct.unpack("<8H", m.original.read(0x7AD824, 16)))
    proofs.require(computed == DISPATCH_TARGETS, "original controller dispatch table differs")
    gate = m.source_pointer(DISPATCH, 0x7AD7FA)
    seen = []

    def called(cpu, _site, _size, _data):
        seen.append((m.reg(0), m.reg(1), m.reg(2), thumb_lr(m, cpu)))

    cases = {}
    for i, (load, call) in ordered(list(enumerate(DISPATCH_LABELS, 1)), reverse):
        candidates = [("normal", True, 0), ("wrap", True, proofs.WRAP), ("disabled", False, 0)] if load is not None else [("alternate-case", True, 0)]
        for name, enabled, start in ordered(candidates, reverse):
            selected = m.source_tag("MMgrCtrltoMprIf", DISPATCH, load) if load is not None else None
            if selected is not None:
                verify_call(m, DISPATCH, call, ACCESS_WRITER)
            obj = guarded(m, RECORD, bytes(0x250))
            m.fixture(gate, bytes((enabled,)))
            seen.clear()
            stop = call + 4 if call else DISPATCH_TARGETS[i - 1]
            output = m.string(selected) + b"\r\n" if selected and enabled else b""
            cases[f"{i}-{name}"] = run_slice(m, 0x7AD814, stop, {"r4": RECORD, "r5": 0x29000000 + i, "r6": gate},
                                             start, output, (m.code(ACCESS_WRITER, called),))
            required = [(selected, int(enabled), 0, (call + 4) | 1)] if selected is not None else []
            proofs.require(seen == required and unchanged(m, RECORD, obj), f"{i}-{name}: original controller event handoff differs")
            cases[f"{i}-{name}"].update(operation=hex(0x29000000 + i), gate=enabled,
                                         source=hex(selected - m.base) if selected else None, stop=hex(stop))
    m.fixture(gate, b"\x01")
    for marker in ordered((0, 9), reverse):
        seen.clear()
        cases[f"outside-range-{marker}"] = run_slice(m, 0x7AD814, 0x7AD9FC, {"r5": 0x29000000 + marker, "r6": gate},
                                                    0, b"", (m.code(ACCESS_WRITER, called),))
        proofs.require(not seen, "out-of-range event called an original indexed emitter")
        cases[f"outside-range-{marker}"].update(operation=hex(0x29000000 + marker), gate=True, source=None, stop="0x7ad9fc")
    return {"cases": cases, "tags": ["MMgrCtrltoMprIf"]}


REPLAY_GROUPS = (("commands", replay_commands), ("recorder", replay_recorder), ("inputs", replay_inputs),
                 ("access", replay_access), ("dispatch", replay_dispatch))
TAGS = frozenset(("RESET", "SERIES", "USAGE", "DEBUGGING", "EF", "Main", "Proxy", "In", "MbpAcsr", "MMgrCtrltoMprIf"))


def build(tree: Path, reverse: bool = False) -> dict:
    groups = {name: replay(tree, reverse) for name, replay in ordered(REPLAY_GROUPS, reverse)}
    return {"schema": SCHEMA, "evidence": EVIDENCE, "image_sha256": proofs.IMAGE_SHA256,
            "linked_set_sha256": proofs.LINKED_SHA256, "xref_sha256": proofs.tags.XREF_SHA256, **groups}


def checked_ledger(path: Path) -> tuple[dict, bytes]:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    proofs.require(hashlib.sha256(raw).hexdigest() == LEDGER_SHA256, "E9839 ledger SHA-256 differs")
    data = json.loads(raw)
    observed = {tag for group, _ in REPLAY_GROUPS for tag in data[group]["tags"]}
    proofs.require(data["schema"] == SCHEMA and data["evidence"] == EVIDENCE and observed == TAGS,
                   "E9839 ledger cohort or schema differs")
    return data, raw


def plan(directory: Path) -> dict:
    seen, moves = set(), []
    for path in sorted(directory.glob("M*.json")):
        shard = json.loads(path.read_bytes())
        proofs.require(shard["image_sha256"] == proofs.IMAGE_SHA256, f"{path.name}: wrong image")
        for item in shard["tags"]:
            tag = item["tag"]
            if tag not in TAGS:
                continue
            proofs.require(tag not in seen and shard["domain"] == "M9R", f"{tag}: unexpected shard ownership")
            seen.add(tag)
            if item["state"] == "SPEC_READY" and EVIDENCE in item["evidence"]:
                continue
            proofs.require(item["state"] == "LOCATED" and EVIDENCE not in item["evidence"], f"{tag}: unexpected prior grade")
            moves.append({"tag": tag, "prior": "LOCATED", "shard": shard["domain"]})
    proofs.require(seen == TAGS, f"missing E9839 shard tags: {sorted(TAGS - seen)}")
    return {"evidence": EVIDENCE, "moves": moves}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("verify", "plan"))
    parser.add_argument("--tree", type=Path, default=proofs.tags.DEV)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--shards", type=Path, default=proofs.tags.MAP / "shards")
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    data, raw = checked_ledger(args.ledger)
    if args.command == "plan":
        print(json.dumps(plan(args.shards), indent=2))
    else:
        observed = build(args.tree, args.reverse)
        proofs.require(proofs.serialize(observed) == raw, "original E9839 diagnostics differ from the ledger")
        commands = data["commands"]
        cases = sum(len(source) for source in commands["series_reset"].values())
        cases += sum(len(source["cases"]) for source in commands["usage"].values())
        cases += sum(len(data["recorder"][key]) for key in ("selector", "debugging", "ef"))
        cases += sum(len(source["cases"]) for group in ("inputs", "access") for source in data[group]["sources"].values())
        cases += len(data["dispatch"]["cases"])
        print(f"Verified {len(TAGS)} original media trace tags across {cases} output cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
