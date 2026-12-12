#!/usr/bin/env python3
"""Verify E9837 original libmpr metadata and field diagnostics."""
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

EVIDENCE = "E9837"
SCHEMA = "libmpr-metadata-diagnostic-output-v1"
LEDGER = proofs.tags.MAP / "metadata-diagnostic-output-contracts.json"
LEDGER_SHA256 = "06f719f18470b5e73b8a96933d5390873fa676367293f874f707453587f37bb1"
BUFFER = "BaseFileBufferFilter"
READER = "BaseFileReaderFilter"
WRITER = "BaseFileWriterFilter"
BGM = "BgmReaderFilter"
# Output rows pair original literal loads with the exact field projection in their original caller.
BUFFER_ROWS = (
    (0x55546A, ()), (0x555470, ()), (0x555476, ("self",)), (0x555488, (4,)), (0x55549A, ("30",)),
    (0x5554AE, ("31",)), (0x5554C2, ("32",)), (0x5554D6, ()), (0x5554DC, (0x34,)), (0x5554EE, (0x38,)),
    (0x555500, (0x3C,)), (0x555512, ()), (0x555518, ("40",)), (0x55552C, (0x44,)), (0x55553E, ()),
    (0x555544, (0x48,)), (0x555556, (0x4C,)), (0x555568, (0x50,)), (0x55557A, (0x54,)),
    (0x55558C, (0x5C, 0x58)), (0x5555A6, (0x64, 0x60)), (0x5555C0, (0x6C, 0x68)), (0x5555DA, ("70",)),
    (0x5555EE, ()), (0x5555F4, (0x88,)), (0x555676, ()), (0x55567C, (0x8C,)), (0x5556FE, ()),
    (0x555704, (0x90,)), (0x555718, ("94",)), (0x55572C, (0x98,)), (0x555740, (0xA0,)),
    (0x555754, ("a4",)), (0x555768, (0xA8,)), (0x55577C, (0xB0,)), (0x555790, ()),
)
BUFFER_CHILD_ROWS = ((0x55560E, 0x555628, 0x555642, 0x55565C), (0x555696, 0x5556B0, 0x5556CA, 0x5556E4))
READER_ROWS = (
    (0x5A7B1E, ()), (0x5A7B24, ()), (0x5A7B2A, ("self",)), (0x5A7B3C, (4,)), (0x5A7B4E, ("28",)),
    (0x5A7B62, ("29",)), (0x5A7B76, ("2a",)), (0x5A7B8A, ()), (0x5A7B90, (0x2C,)), (0x5A7BA2, (0x30,)),
    (0x5A7BB4, ()), (0x5A7BBA, ("text0",)), (0x5A7BCC, ("text1",)), (0x5A7BDE, ("text2",)),
    (0x5A7BF0, (0x334,)), (0x5A7C04, (0x338,)), (0x5A7C18, (0x344, 0x340)), (0x5A7C36, (0x34C, 0x348)),
    (0x5A7C54, (0x354, 0x350)), (0x5A7C72, (0x35C, 0x358)), (0x5A7C90, (0x360,)), (0x5A7CA4, ()),
)
WRITER_ROWS = (
    (0x5FD4C2, ()), (0x5FD4C8, ()), (0x5FD4CE, ("self",)), (0x5FD4E0, (4,)), (0x5FD4F2, ("28",)),
    (0x5FD506, ("29",)), (0x5FD51A, ("2a",)), (0x5FD52E, ("2b",)), (0x5FD542, ()), (0x5FD548, (0x30,)),
    (0x5FD55A, (0x34,)), (0x5FD56C, ()), (0x5FD572, ("enum",)), (0x5FD5A4, ("text0",)),
    (0x5FD5B6, ("text1",)), (0x5FD5C8, ("text2",)), (0x5FD5DA, (0x33C,)), (0x5FD5EE, (0x340,)),
    (0x5FD602, (0x34C, 0x348)), (0x5FD620, (0x354, 0x350)), (0x5FD63E, (0x35C, 0x358)), (0x5FD65C, ()),
)
WRITER_ENUM = (0x5FD586, 0x5FD58A, 0x5FD592, 0x5FD596)
REPORTS = (
    (BUFFER, 0x555464, 0x555470, 0x5570AC, 0x557004, 0x557018, 0x557070, 0xB4, None, BUFFER_ROWS),
    (READER, 0x5A7B18, 0x5A7B24, 0x5A95A8, 0x5A9500, 0x5A9514, 0x5A956C, 0x364, 0x34, READER_ROWS),
    (WRITER, 0x5FD4BC, 0x5FD4C8, 0x5FF11C, 0x5FF074, 0x5FF088, 0x5FF0E0, 0x360, 0x3C, WRITER_ROWS),
)
FILTER_TAGS = (BUFFER, READER, WRITER, BGM)


def set_context(m, address, enabled):
    m.fixture(address, m.context[:8] + bytes((enabled, 0, 0, 0)))


def fixture_record(m, record, data):
    initial = GUARD + bytes(data) + GUARD
    m.uc.mem_write(record - len(GUARD), initial)
    return initial


def replay_filters(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)
    newline = text(m, 0x7CCDF0, 0x7CCDF6)
    proofs.require(tuple(0x5FD582 + 2 * a for a in m.original.read(0x5FD582, 4)) == WRITER_ENUM,
                   "original writer enum table differs")
    seen, derived = [], []

    def called(cpu, site, _size, _data):
        seen.append((site - m.base, m.reg(0), m.reg(1), thumb_lr(m, cpu)))

    def child_called(_cpu, site, _size, _data):
        derived.append((site - m.base, m.reg(0)))

    results = {}
    routines = (0x8E09B8, 0x8E0988, 0x8E0A3E, 0x8E0A56)
    for tag, entry, load, line, part, number, ending, size, inline, rows in ordered(REPORTS, reverse):
        source = m.source_tag(tag, entry, load)
        verify_call(m, entry, load + 2, line)
        log = m.source_pointer(line, line + 6)
        proofs.require(all(m.source_pointer(owner, load) == log for owner, load in
                           ((part, part + 6), (number, number + 10), (ending, ending + 4))),
                       f"{tag}: original filter writers use different contexts")
        cases = [("normal", 17, False, 0, True, 0), ("changed-wrap", 29, tag == BUFFER, 3, True, proofs.WRAP),
                 ("disabled", 17, False, 0, False, 0)]
        if tag == WRITER:
            cases.extend([(f"enum-{enum}", 29, False, enum, True, 0) for enum in (1, 2, 4)])
        output = {}
        for name, seed, nested, enum, enabled, start in ordered(cases, reverse):
            child_rows = {}
            children = ()
            data = bytearray((seed + byte * 13) & 0xFF for byte in range(size))
            if tag == BUFFER:
                for i, (offset, access) in enumerate(((0x88, (641, 123)), (0x8C, (20, 761)))):
                    p = RECORD + 0x200 + i * 0x40
                    struct.pack_into("<I", data, offset, p if nested else 0)
                    initial_child = fixture_record(m, p, ring.packed(0x20100000 + i * 0x10000, 1000, *access)) if nested else None
                    if nested:
                        children += ((p, initial_child),)
                        base = 0x20100000 + i * 0x10000
                        left, right = access
                        used = (left - right) % 1000
                        child_rows[offset] = tuple(zip(BUFFER_CHILD_ROWS[i], (used, 999 - used, base + right, base + left), strict=True))
            if inline is not None:
                strings = (b"entry-a", b"child-a", b"part-a") if seed == 17 else (b"", b"file-B", b"stream-B-2")
                for index, value in enumerate(strings):
                    offset = inline + index * 0x100
                    data[offset:offset + len(value) + 1] = value + b"\0"
            if tag == WRITER:
                struct.pack_into("<I", data, 0x38, enum)
            initial = fixture_record(m, RECORD, data)
            set_context(m, log, enabled)
            expected = bytearray()
            expected_inputs = []

            def literal(pointer, writer):
                expected.extend(m.string(pointer))
                expected_inputs.append((writer, pointer, None))

            def hex_value(value):
                expected.extend(f"{value:08X}".encode())
                expected_inputs.append((number, 8, value))

            def finish(partial):
                expected.extend(newline)
                if partial:
                    expected_inputs.append((ending, None, None))

            for va, fields in rows:
                literal(m.source_pointer(entry, va), part if fields else line)
                for field in fields:
                    if field == "self":
                        hex_value(RECORD)
                    elif field == "enum":
                        if enum < len(WRITER_ENUM):
                            literal(m.source_pointer(entry, WRITER_ENUM[enum]), part)
                        else:
                            hex_value(enum)
                    elif isinstance(field, int):
                        hex_value(struct.unpack_from("<I", data, field)[0])
                    elif field.startswith("text"):
                        literal(RECORD + inline + 0x100 * int(field[-1]), part)
                    else:
                        hex_value(data[int(field, 16)])
                finish(bool(fields))
                if fields and fields[0] in child_rows:
                    for field_label, field_value in child_rows[fields[0]]:
                        literal(m.source_pointer(entry, field_label), part)
                        hex_value(field_value)
                        finish(True)
            seen.clear()
            derived.clear()
            hooks = [m.code(site, called) for site in (line, part, number, ending)]
            if tag == BUFFER:
                hooks.extend(m.code(site, child_called) for site in routines)
            with m.observe(hooks):
                output[name] = m.run(entry, (RECORD,), start, bytes(expected) if enabled else b"", budget=300_000)
            actual_inputs = [(site, None if site == ending else r0, r1 if site == number else None) for site, r0, r1, _ in seen]
            proofs.require(actual_inputs == expected_inputs
                           and len([1 for site, r0, _, lr in seen if (site, r0, lr) == (line, source, (load + 6) | 1)]) == 1,
                           f"{tag}/{name}: original output handoffs differ")
            proofs.require(m.uc.mem_read(RECORD - len(GUARD), len(initial)) == initial
                           and derived == [(site, p) for p, _ in children for site in routines]
                           and all(m.uc.mem_read(p - len(GUARD), len(raw)) == raw for p, raw in children),
                           f"{tag}/{name}: original field probe or read-only guards differ")
            output[name].update(seed=seed, gate=enabled, nested=nested, enum=enum, calls=len(seen))
        results[tag] = {"entry": hex(entry), "tag_source": hex(source - m.base), "cases": output}

    entry, load, writer = 0x5A33F8, 0x5A33FC, 0x5A39C0
    source = m.source_tag(BGM, entry, load)
    log = m.source_pointer(writer, writer + 6)
    results[BGM] = {"entry": hex(entry), "tag_source": hex(source - m.base), "cases": {}}
    for name, enabled, start in ordered([("normal", True, 0), ("wrap", True, proofs.WRAP), ("disabled", False, 0)], reverse):
        seen.clear()
        set_context(m, log, enabled)
        with m.observe([m.code(writer, called)]):
            case = m.run(entry, (), start, m.string(source) + newline if enabled else b"")
        proofs.require(len(seen) == 1 and seen[0][:2] == (writer, source), "original BGM tail handoff differs")
        results[BGM]["cases"][name] = dict(case, gate=enabled)
    return {"sources": results, "tags": sorted(FILTER_TAGS)}


DEMUX_REPORTS = (
    (0x579A44, (0x579A52, 0x579A5A, 0x579A66, 0x579A6E, 0x579A7A, 0x579A82, 0x579A8C, 0x579A94)),
    (0x57C124, (0x57C132, 0x57C13A, 0x57C146, 0x57C14E, 0x57C15A, 0x57C162, 0x57C16C, 0x57C174)),
)
DEMUX_GATE = 0x57A5F4
DEMUX_HEADER, DEMUX_NUMBER = 0x575C6A, 0x575D54
HD_DEMUX_OWNER, HD_DEMUX_FORMATTER = 0x5769D0, 0x575C8C


def replay_demux(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)
    gate = m.source_pointer(DEMUX_GATE, DEMUX_GATE)
    calls = []

    def called(cpu, site, _size, _data):
        calls.append((site - m.base, m.reg(0), m.reg(1), thumb_lr(m, cpu)))

    modes = [("normal", (17, 13, 11), 0x5, True, 0), ("changed-wrap", (0, 47, 300), 0xA, True, proofs.WRAP),
             ("disabled", (17, 13, 11), 0x5, False, 0)]
    reports = {}
    for entry, loads in ordered(DEMUX_REPORTS, reverse):
        header = m.source_tag("PiDemuxData", entry, loads[0])
        verify_call(m, entry, loads[0] + 2, DEMUX_HEADER)
        ptrs = [m.source_pointer(entry, load) for load in loads]
        results = {}
        for name, words, flags, enabled, start in ordered(modes, reverse):
            record = ring.packed(*words, flags)
            before = fixture_record(m, RECORD, record)
            m.fixture(gate, bytes((enabled,)))
            calls.clear()
            fields = (flags & 1, words[0], (flags >> 2) & 1, words[2], (flags >> 1) & 1, words[1])
            text_rows = [m.string(header), *(m.string(ptr) + str(value).encode()
                                             for ptr, value in zip(ptrs[1:-1], fields, strict=True)), m.string(ptrs[-1])]
            output = b"".join(row + b"\r\n" for row in text_rows)
            with m.observe([m.code(site, called) for site in (DEMUX_HEADER, DEMUX_NUMBER)]):
                results[name] = m.run(entry, (0, RECORD), start, output if enabled else b"")
            required = [(ptr, value) for ptr, value in zip(ptrs[1:-1], fields, strict=True)] if enabled else []
            headers = [(header, (loads[0] + 6) | 1), (ptrs[-1], None)] if enabled else []
            observed = [(src, lr if src == header else None) for site, src, _, lr in calls if site == DEMUX_HEADER]
            numbers = [(src, value) for site, src, value, _ in calls if site == DEMUX_NUMBER]
            proofs.require(observed == headers and numbers == required and
                           m.uc.mem_read(RECORD - len(GUARD), len(before)) == before,
                           f"{entry:#x}/{name}: original demux projection or input guards differ")
            results[name].update(fields=list(words), flags=flags, gate=enabled)
        reports[hex(entry)] = {"source": hex(header - m.base), "cases": results}

    verify_call(m, HD_DEMUX_OWNER, 0x576A0A, DEMUX_GATE)
    verify_call(m, HD_DEMUX_OWNER, 0x576A12, HD_DEMUX_FORMATTER)
    source = m.source_tag("hdAvcDmx", HD_DEMUX_OWNER, 0x576A10)
    label = text(m, HD_DEMUX_FORMATTER, 0x575C94)
    hd = {}
    for name, enabled, start in ordered([("normal", True, 0), ("wrap", True, proofs.WRAP), ("disabled", False, 0)], reverse):
        m.fixture(gate, bytes((enabled,)))
        calls.clear()
        output = label + m.string(source) + b"\r\n"
        hd[name] = run_slice(m, 0x576A0A, 0x576A16, {}, start, output if enabled else b"", (m.code(HD_DEMUX_FORMATTER, called),))
        proofs.require([(site, pointer, lr) for site, pointer, _, lr in calls] ==
                       ([(HD_DEMUX_FORMATTER, source, 0x576A17)] if enabled else []),
                       f"{name}: original HD demux tag handoff differs")
        hd[name].update(gate=enabled)
    return {"reports": reports, "hd": hd, "tags": ["PiDemuxData", "hdAvcDmx"]}


DIRECTORY_REPORTS = (
    ("getEntryNum", 0x4E7DCC, 0x4E7DD2, 0x4E7DD4, 0x4E7E4E, 0x4E7E54, 0x4E7E58, 0x4E7E5A, 2),
    ("getEntryNum", 0x4E7E8C, 0x4E7E90, 0x4E7E92, 0x4E7F00, 0x4E7F06, 0x4E7F0C, 0x4E7F0E, 1),
    ("pathTblIdx", 0x4E7918, 0x4E791C, 0x4E791E, 0x4E7964, 0x4E796A, 0x4E7970, 0x4E7972, 1),
)
DIRECTORY_WRITER = 0x4E7700
MEDIA_REPORTS = ((0x6F4E94, 0x6F4EA6, 0x6F4EA8, 0x6F4EEC, 0x6F4EF0),
                 (0x6F4F18, 0x6F4F28, 0x6F4F2A, 0x6F4F5A, 0x6F4F5E))


def replay_directories(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)
    calls = []

    def called(cpu, _site, _size, _data):
        calls.append((m.reg(0), m.reg(1), m.reg(2), m.reg(3), thumb_lr(m, cpu)))

    reports = {}
    for tag, entry, idx_load, table_load, prompt, missing, ctx_load, call, max_count in ordered(DIRECTORY_REPORTS, reverse):
        index = m.source_pointer(entry, idx_load)
        table = m.source_pointer(entry, table_load)
        usage = m.source_tag(tag, entry, prompt)
        fallback = m.source_pointer(entry, missing)
        context = m.source_pointer(entry, ctx_load)
        verify_call(m, entry, call, DIRECTORY_WRITER)
        cases = [("first-device", 0, True, True, 0), ("second-device-wrap", 1, True, True, proofs.WRAP),
                 ("unavailable", 1, False, True, 0), ("disabled", 0, True, False, 0)]
        results = {}
        for name, device, present, enabled, start in ordered(cases, reverse):
            initial = fixture_record(m, RECORD, bytes(32))
            m.fixture(index, bytes((device,)))
            devices = ring.packed(*(RECORD if i == device and present else 0 for i in range(2)))
            m.fixture(table, devices)
            set_context(m, context, enabled)
            calls.clear()
            source = usage if present else fallback
            expected = m.string(source) + b"\r\n"
            with m.observe([m.code(DIRECTORY_WRITER, called)]):
                results[name] = m.run(entry, (max_count, 0), start, expected if enabled else b"", return_value=1)
            proofs.require(calls == [(source, 0, 1, context, (call + 4) | 1)]
                           and m.uc.mem_read(table, len(devices)) == devices
                           and m.uc.mem_read(RECORD - len(GUARD), len(initial)) == initial,
                           f"{entry:#x}/{name}: original table selector or usage output handoff differs")
            results[name].update(device=device, present=present, argc=max_count, gate=enabled)
        reports[hex(entry)] = {"tag": tag, "source": hex(usage - m.base), "cases": results}
    return {"reports": reports, "tags": ["getEntryNum", "pathTblIdx"]}


def replay_media_id(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)
    calls = []

    def called(cpu, _site, _size, _data):
        calls.append((m.reg(0), m.reg(1), thumb_lr(m, cpu)))

    results = {}
    for entry, gate_load, usage_load, missing_load, call in ordered(MEDIA_REPORTS, reverse):
        gate = m.source_pointer(entry, gate_load)
        usage = m.source_tag("MEDIAID", entry, usage_load)
        fallback = m.source_pointer(entry, missing_load)
        root_load = 0x6F4EC0 if entry == 0x6F4E94 else 0x6F4F38
        root = m.source_pointer(entry, root_load)
        m.fixture(root, ring.packed(0))
        verify_call(m, entry, call, 0x7CCE48)
        cases = [("question-mark", b"?\0", 2, True, 0), ("question-mark-wrap", b"?long\0", 2, True, proofs.WRAP),
                 ("question-mark-disabled", b"?\0", 2, False, 0)]
        if entry == 0x6F4F18:
            cases.append(("missing-controller", b"0\0", 1, True, 0))
        group = {}
        for name, token, argc, enabled, start in ordered(cases, reverse):
            header = ring.packed(RECORD + 0x10, RECORD + 0x20).ljust(0x10, b"\0")
            initial = fixture_record(m, RECORD, header + b"command\0".ljust(0x10, b"\0") + token)
            m.fixture(gate, bytes((enabled,)))
            source = fallback if argc == 1 else usage
            calls.clear()
            with m.observe([m.code(0x7CCE48, called)]):
                group[name] = m.run(entry, (argc, RECORD), start, m.string(source) + b"\r\n" if enabled else b"", return_value=1)
            proofs.require(calls == [(source, int(enabled), (call + 4) | 1)]
                           and m.uc.mem_read(RECORD - len(GUARD), len(initial)) == initial,
                           f"{entry:#x}/{name}: original MEDIAID handoff or argv differs")
            group[name].update(argc=argc, gate=enabled, source=hex(source - m.base))
        results[hex(entry)] = {"cases": group}
    return {"reports": results, "tags": ["MEDIAID"]}


ASPECT, ASPECT_WRITER = 0x6149C8, 0x61260C
ASPECT_TAG = "ASPECT_RATIO_4_TO_3"
DCIM, DCIM_WRAPPER, SLOT_FORMATTER = 0x4214B4, 0x41C300, 0x41C1B0
DCIM_TAG, HDM_TAG = "DCIM_DIRFLG", "HDM"


def replay_aspect(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)
    source = m.source_tag(ASPECT_TAG, ASPECT, 0x6149FC)
    alternate = m.source_pointer(ASPECT, 0x614A0A)
    verify_call(m, ASPECT, 0x614A1A, ASPECT_WRITER)
    table = tuple(0x6149F4 + 2 * b for b in m.original.read(0x6149F4, 6))
    proofs.require(table[:2] == (0x6149FA, 0x614A0A), "original aspect ratio table differs")
    log = m.source_pointer(ASPECT_WRITER, 0x612612)
    prefixes = [text(m, ASPECT_WRITER, load) for load in (0x612622, 0x61262A, 0x61263A, 0x612642, 0x612652)]
    calls = []

    def called(cpu, _site, _size, _data):
        calls.append((m.reg(0), m.reg(1), m.reg(2), thumb_lr(m, cpu)))

    cases = [("four-three", 0, False, 7, True, 0), ("four-three-wrap", 0, False, 198, True, proofs.WRAP),
             ("alternate", 1, False, 7, True, 0), ("special-dimensions", 0, True, 7, True, 0),
             ("disabled", 0, False, 7, False, 0)]
    results = {}
    target0, target1 = RECORD + 0x30, RECORD + 0x34
    for name, selector, special, field, enabled, start in ordered(cases, reverse):
        obj = fixture_record(m, RECORD, ring.packed(0, field))
        fixture_record(m, target0, ring.packed(0xAAAA, 0xBBBB))
        set_context(m, log, enabled)
        calls.clear()
        selected = alternate if selector else source
        line = 0xA4F if selector else 0xA49
        mode, ratio = (8, 3) if special else (4, 2) if selector else (2, 1)
        a, b, c, d, e = prefixes
        output = b"[P]" + a + b + str(line).encode() + c + d + str(field).encode() + e + m.string(selected) + b"\r\n"
        args = (RECORD, selector, 3 if special else 0, 4096 if special else 1920)
        stack = (2160 if special else 1080, target0, target1)
        m.reset_output(start)
        with m.observe([m.code(ASPECT_WRITER, called)]):
            status = m.run_profile(ASPECT, "args-zero", args=args, stack_args=stack)
        proofs.require(status == "R" and m.reg(0) == 0 and calls == ([] if special else [(selected, line, field, 0x614A1F)])
                       and m.uc.mem_read(target0 - len(GUARD), 8 + 2 * len(GUARD)) == GUARD + ring.packed(mode, ratio) + GUARD
                       and m.uc.mem_read(RECORD - len(GUARD), len(obj)) == obj,
                       f"{name}: original aspect ratio projection differs")
        results[name] = m.expect_output(start, output if enabled and not special else b"")
        results[name].update(selector=selector, field=field, special=special, gate=enabled, mode=mode, ratio=ratio)
    return {"entry": hex(ASPECT), "source": hex(source - m.base), "cases": results, "tags": [ASPECT_TAG]}


def replay_dcim(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)
    source = m.source_tag(DCIM_TAG, DCIM, 0x421514)
    hdm = m.source_tag(HDM_TAG, SLOT_FORMATTER, 0x41C1E2)
    verify_call(m, DCIM, 0x42154C, DCIM_WRAPPER)
    verify_call(m, DCIM_WRAPPER, 0x41C34C, SLOT_FORMATTER)
    writer_gate = m.source_pointer(DCIM_WRAPPER, 0x41C344)
    region_loads = (0x41C31E, 0x41C326, 0x41C32E)
    regions = (0x41C1DA, 0x41C1E2, 0x41C1E4)
    slot_labels = (0x41C1F6, 0x41C1FE, 0x41C206)
    slot_ordinal = {0: (0, 0), 8: (1, 1), 15: (2, 2)}
    seen, stores = [], []

    def entered(cpu, site, _size, _data):
        seen.append((site - m.base, m.reg(0), m.reg(1), thumb_lr(m, cpu)))

    def finished(cpu, _site, _size, _data):
        stack = cpu.reg_read(m.arm.UC_ARM_REG_SP)
        stores.append(bytes(cpu.mem_read(stack, 12)))

    modes = [("hdm", 8, True, True, 0), ("hdm-wrap", 8, True, True, proofs.WRAP), ("region-zero", 0, True, True, 0),
             ("region-two", 15, True, True, 0), ("region-disabled", 8, False, True, 0), ("writer-disabled", 8, True, False, 0)]
    results = {}
    for name, ordinal, region_gate, enabled, start in ordered(modes, reverse):
        region, slot = slot_ordinal[ordinal]
        for load in region_loads:
            register = m.source_pointer(DCIM_WRAPPER, load)
            m.fixture(register, bytes((region_gate,)))
        m.fixture(writer_gate, bytes((enabled,)))
        owner = RECORD + 0x4000
        initial = fixture_record(m, owner, bytes(0x84) + ring.packed(ordinal))
        seen.clear()
        stores.clear()
        heading = m.source_pointer(SLOT_FORMATTER, regions[region])
        if region == 1:
            proofs.require(heading == hdm, "original region-one heading is not the E2742 HDM source")
        title = m.source_pointer(SLOT_FORMATTER, slot_labels[slot])
        output = m.string(heading) + m.string(title) + m.string(source) + b"\r\n"
        hooks = tuple(m.code(site, entered) for site in (DCIM_WRAPPER, SLOT_FORMATTER, 0x41C1E6))
        results[name] = run_slice(m, 0x42150C, 0x421550, {"r4": 0, "r5": owner}, start,
                                  output if enabled and region_gate else b"", hooks, stop_observer=finished)
        required = [(DCIM_WRAPPER, ordinal, source, 0x421551)]
        if region_gate:
            required.extend([(SLOT_FORMATTER, ordinal, source, 0x41C351), (0x41C1E6, heading, source, 0x41C1D9)])
        proofs.require(seen == required and stores == [ring.packed(0, 1, 1)]
                       and m.uc.mem_read(owner - len(GUARD), len(initial)) == initial,
                       f"{name}: original DCIM formatter or guarded slot input differs: {seen}")
        results[name].update(ordinal=ordinal, gate=enabled, region_enabled=region_gate, region=hex(heading - m.base))
    return {"entry": hex(DCIM), "source": hex(source - m.base), "cases": results, "tags": [DCIM_TAG, HDM_TAG]}


REPLAY_GROUPS = (("filters", replay_filters), ("demux", replay_demux), ("directories", replay_directories),
                 ("media_id", replay_media_id), ("aspect", replay_aspect), ("dcim", replay_dcim))
TAGS = frozenset((*FILTER_TAGS, "PiDemuxData", "hdAvcDmx", "getEntryNum", "pathTblIdx", "MEDIAID",
                  ASPECT_TAG, DCIM_TAG, HDM_TAG))


def build(tree: Path, reverse: bool = False) -> dict:
    groups = {name: replay(tree, reverse) for name, replay in ordered(REPLAY_GROUPS, reverse)}
    return {"schema": SCHEMA, "evidence": EVIDENCE, "image_sha256": proofs.IMAGE_SHA256,
            "linked_set_sha256": proofs.LINKED_SHA256, "xref_sha256": proofs.tags.XREF_SHA256, **groups}


def checked_ledger(path: Path) -> tuple[dict, bytes]:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    proofs.require(hashlib.sha256(raw).hexdigest() == LEDGER_SHA256, "E9837 ledger SHA-256 differs")
    data = json.loads(raw)
    observed = {tag for group, _ in REPLAY_GROUPS for tag in data[group]["tags"]}
    proofs.require(data["schema"] == SCHEMA and data["evidence"] == EVIDENCE and observed == TAGS,
                   "E9837 ledger cohort or schema differs")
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
    proofs.require(seen == TAGS, f"missing E9837 shard tags: {sorted(TAGS - seen)}")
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
        proofs.require(proofs.serialize(observed) == raw, "original E9837 diagnostics differ from the ledger")
        cases = sum(len(source["cases"]) for source in data["filters"]["sources"].values())
        cases += sum(len(source["cases"]) for group in ("demux", "directories", "media_id")
                     for source in data[group]["reports"].values())
        cases += len(data["demux"]["hd"]) + len(data["aspect"]["cases"]) + len(data["dcim"]["cases"])
        print(f"Verified {len(TAGS)} original metadata diagnostic tags across {cases} output cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
