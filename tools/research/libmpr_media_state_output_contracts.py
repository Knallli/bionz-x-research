#!/usr/bin/env python3
"""Verify E9831 original libmpr supplied-state multimedia diagnostics."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct

from tools.research import libmpr_diagnostic_contracts as ring
from tools.research import libmpr_residual_table_contracts as proofs
from tools.research.libmpr_media_output_contracts import verify_call
from tools.research.libmpr_request_storage_contracts import DiagnosticSources

EVIDENCE = "E9831"
SCHEMA = "libmpr-media-state-output-v1"
LEDGER = proofs.tags.MAP / "media-state-output-contracts.json"
LEDGER_SHA256 = "08375739cd94da44cd65d56295b1c3d66f513d63df9d491be2155cb035ce0848"
GUARD = b"\xA5" * 8
RECORD = ring.SOURCE_ARENA + len(GUARD)
EDIT, ENUMERATE = 0x7A1CB8, 0x7A20E8
EDIT_SLICE, EDIT_END = 0x7A1CC6, 0x7A1F04
ENUM_SLICE, ENUM_END = 0x7A20FC, 0x7A21C4
MASK_FORMATTER = 0x786BD4
MASK_TAGS = {0: "UNLOAD", 0x200: "XAVC_PROXY", 0x400: "XAVC_PXSTYLE"}
OLD_LABELS = {0: 0x7A1CF2, 0x200: 0x7A1D98, 0x400: 0x7A1DAE}
NEW_LABELS = {0: 0x7A1E02, 0x200: 0x7A1EA8, 0x400: 0x7A1EBE}
ENUM_LABELS = {0x200: 0x7A2196, 0x400: 0x7A21A6}
AVI_ENTRY, AVI_WRITER, AVI_CALL = 0x3C1BDC, 0x3C1984, 0x3C1BF8
AVI_MODES = {True: ("ONLY_I", 0x3C1BEE), False: ("Full_Frame", 0x3C1BF2)}
SLOT_ENTRY, SLOT_WRAPPER, SLOT_FORMATTER = 0x423634, 0x41C2D4, 0x41C1B0
SLOT_NAMES = {1: ("MS1", 0x41C1F6), 2: ("MS2", 0x41C1FE)}
SLOT_TAG_LOADS = {"ordinary": ("SINGLE", 0x4236C8), "alternate": ("MULTI", 0x42377A),
                  "alternate-field": ("SINGLE", 0x423678), "alternate-both": ("MULTI", 0x423724)}
CACHE_WRITER = 0x7CD9E4
CACHE_SITES = (
    (0x7E5BF0, 0x7E5C04, 0x7E5C08, 0x7E5C0C, 0x7E5C14, 0x81, True),
    (0x7E5CA0, 0x7E5CBA, 0x7E5CBE, 0x7E5CC2, 0x7E5CCC, 0xA5, True),
    (0x7E5BF0, 0x7E5C40, 0x7E5C44, 0x7E5C48, 0x7E5C50, 0x8E, False),
    (0x7E5CA0, 0x7E5D30, 0x7E5D34, 0x7E5D38, 0x7E5D42, 0xD5, False),
)
PRINT_ENTRY, PRINT_WRITER, PRINT_ERROR = 0x4C49C0, 0x4C50D8, 0x4C51A4
PRINT_TAGS = {"AUTPRINT": (0x4C49F4, 0x4C49F6), "AUTXFER": (0x4C4AB2, 0x4C4AB6)}
TIMING_TEXT, TIMING_NUMBER = 0x7CD788, 0x7CD8AC
TIMING_SITES = (
    (0x7CFD04, 0x7CFEF2, 0x7CFEF4, 0x7CFF3E, 0x7CFF56, 0x7D00E4, 0x7CFFE2, "r9", "r8", "r6", 2),
    (0x7D011C, 0x7D0366, 0x7D0368, 0x7D03AE, 0x7D03CC, 0x7D0584, 0x7D0472, "r8", "r6", "r8", 3),
    (0x7D44D4, 0x7D4776, 0x7D4778, 0x7D47FA, 0x7D4810, 0x7D4952, 0x7D4844, "r9", "r8", "r6", 2),
)
TIMING_TAGS = ("presentationEndPTM", "specifiedEndPTM")


def ordered(items, reverse):
    return reversed(items) if reverse else items


def text(m, owner, load):
    return m.string(m.source_pointer(owner, load))


def thumb_lr(m, cpu):
    return cpu.reg_read(m.arm.UC_ARM_REG_LR) - m.base


def run_slice(m, entry, end, inputs, start, expected, hooks=(), args=(), stop_observer=None):
    stop_reason = "original-diagnostic-boundary"

    def stop(cpu, site, size, data):
        if stop_observer is not None:
            stop_observer(cpu, site, size, data)
        m.stop_reason = stop_reason
        cpu.emu_stop()

    m.reset_output(start)
    with m.observe([*hooks, m.code(end, stop)]):
        status = m.run_profile(entry, "args-zero", args=args, saved_inputs=inputs)
    proofs.require(status == stop_reason and m.pc() == end,
                   f"{entry:#x}: expected original boundary {end:#x}, reached {m.pc():#x} ({status})")
    return m.expect_output(start, expected)


def replay_masks(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)
    table = m.source_pointer(EDIT, 0x7A1CCA)
    proofs.require(table == m.source_pointer(ENUMERATE, 0x7A20F2), "shared mask table relocation differs")
    gate = m.source_pointer(EDIT, 0x7A1CD4)
    selected = 2
    for owner, loads in ((EDIT, OLD_LABELS), (EDIT, NEW_LABELS), (ENUMERATE, ENUM_LABELS)):
        for mask, load in loads.items():
            m.source_tag(MASK_TAGS[mask], owner, load)
    seen, stores = [], []

    def consume(cpu, _site, _size, _data):
        seen.append((m.reg(0), m.reg(1), thumb_lr(m, cpu)))

    def stored(_cpu, access, address, size, value, _data):
        if access == m.unicorn.UC_MEM_WRITE:
            stores.append((address - table, size, value))

    def mask_calls(mask, labels):
        if not mask and 0 in labels:
            return [labels[0]]
        return [load for bit, load in labels.items() if bit and mask & bit]

    def calls_text(owner, loads):
        return b"".join(text(m, owner, load) for load in loads)

    def assert_sources(owner, loads, returns):
        expected = [(1, m.source_pointer(owner, load), lr | 1) for load, lr in zip(loads, returns, strict=True)]
        proofs.require(seen == expected, f"{owner:#x}: original formatter arguments or return sites differ: {seen}")

    def record(index, value):
        return struct.pack("<IIH2x", 17 + index, 0x0AB10CD0 + index, value)

    edit_cases = [("unload-to-proxy", 0, 0x200, True, True, 0), ("proxy-to-style", 0x200, 0x400, True, True, 0),
                  ("style-to-unload-wrap", 0x400, 0, True, True, proofs.WRAP),
                  ("combined-to-proxy-wrap", 0x600, 0x200, True, True, proofs.WRAP),
                  ("disabled", 0x200, 0x400, False, True, 0), ("unknown-key", 0x200, 0x400, True, False, 0)]
    edit = {}
    write_offset = 12 * selected + 8
    edit_hooks = [m.code(MASK_FORMATTER, consume), m.memory(table, 60, stored, relative=False, write=True)]
    for name, old, new, enabled, present, start in ordered(edit_cases, reverse):
        before = GUARD + b"".join(record(i, old if i == selected else 0) for i in range(5)) + GUARD
        after = bytearray(before)
        if present:
            struct.pack_into("<H", after, len(GUARD) + write_offset, new)
        m.fixture(table - len(GUARD), before)
        m.fixture(gate, bytes((enabled,)))
        seen.clear()
        stores.clear()
        emitted = enabled and present
        old_loads, new_loads = mask_calls(old, OLD_LABELS), mask_calls(new, NEW_LABELS)
        loads = [0x7A1CE0, *old_loads, 0x7A1DE2, *new_loads, 0x7A1EF2] if emitted else []
        lr = {0x7A1CF2: 0x7A1DE0, 0x7A1E02: 0x7A1EF0}

        def observe_table(cpu, _site, _size, _data):
            proofs.require(cpu.mem_read(table - len(GUARD), len(after)) == after, "original mask row or guard differs")

        key = 17 + selected if present else 999
        edit[name] = run_slice(m, EDIT_SLICE, EDIT_END, {"r4": key, "r8": new}, start, calls_text(EDIT, loads),
                               edit_hooks, stop_observer=observe_table)
        assert_sources(EDIT, loads, [lr.get(load, load + 6) for load in loads])
        proofs.require(stores == ([(write_offset, 2, new)] if present else []), f"original halfword write differs: {stores}")
        edit[name].update(old=old, new=new, gate=enabled, key=key, writes=len(stores))

    enumerate_cases = [("zero", 0, 0), ("proxy", 0x200, 0), ("style-wrap", 0x400, proofs.WRAP), ("both", 0x600, 0)]
    enumerate_output = {}
    for name, mask, start in ordered(enumerate_cases, reverse):
        fields = GUARD + record(selected, mask) + GUARD
        m.fixture(table + 12 * selected - len(GUARD), fields)
        seen.clear()
        loads = [0x7A20FE, 0x7A2108, 0x7A2112]
        fmt_values = (str(selected).encode(), f"{17 + selected:08X}".encode(), f"{0x0AB10CD0 + selected:08X}".encode())
        output = b""
        for load, token, value in zip(loads, (b"%d", b"%x", b"%x"), fmt_values, strict=True):
            template = text(m, ENUMERATE, load)
            proofs.require(template.count(b"%") == 1 and template.count(token) == 1, "original mask field format differs")
            output += template.replace(token, value)
        tail = [0x7A2120] if not mask else [0x7A2126, *mask_calls(mask, ENUM_LABELS), 0x7A21BC]
        loads.extend(tail)
        output += calls_text(ENUMERATE, tail)
        enumerate_output[name] = run_slice(m, ENUM_SLICE, ENUM_END, {"r4": table + 12 * selected, "r5": selected},
                                            start, output, (m.code(MASK_FORMATTER, consume),))
        lr = {0x7A20FE: 0x7A2106, 0x7A2108: 0x7A2110, 0x7A2112: 0x7A211A,
              0x7A2120: 0x7A21C4, 0x7A21BC: 0x7A21C4}
        assert_sources(ENUMERATE, loads, [lr.get(load, load + 6) for load in loads])
        proofs.require(m.uc.mem_read(table + 12 * selected - len(GUARD), len(fields)) == fields,
                       "original enumerator modified its supplied row")
        enumerate_output[name].update(index=selected, mask=mask)
    return {"edit": edit, "enumeration": enumerate_output, "tags": sorted(MASK_TAGS.values())}


def replay_avi(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)
    verify_call(m, AVI_ENTRY, AVI_CALL, AVI_WRITER)
    names = {choice: m.source_tag(tag, AVI_ENTRY, load) for choice, (tag, load) in AVI_MODES.items()}
    prefix = text(m, AVI_WRITER, 0x3C198C)
    gate = m.relocated(0x39B424)
    handoff, stack_value = [], []

    def enter(cpu, _site, _size, _data):
        handoff.append((m.reg(0), thumb_lr(m, cpu)))

    def complete(cpu, _site, _size, _data):
        stack_value.append(bytes(cpu.mem_read(m.reg(7), 4)))

    cases = [("only-i", 1, True, 0), ("full-frame", 0, True, 0), ("non-one-wrap", 2, True, proofs.WRAP),
             ("only-i-wrap", 1, True, proofs.WRAP), ("disabled", 1, False, 0)]
    results = {}
    for name, mode, enabled, start in ordered(cases, reverse):
        initial = GUARD + ring.packed(0, 4, 13, 17, mode, 18) + GUARD
        m.uc.mem_write(RECORD - len(GUARD), initial)
        m.fixture(gate, bytes((enabled,)))
        source = names[mode == 1]
        handoff.clear()
        stack_value.clear()
        results[name] = run_slice(m, AVI_ENTRY, AVI_CALL + 4, {}, start, prefix + m.string(source) if enabled else b"",
                                 (m.code(AVI_WRITER, enter),), args=(0, RECORD), stop_observer=complete)
        proofs.require(handoff == [(source, (AVI_CALL + 4) | 1)] and stack_value == [ring.packed(int(mode == 1))]
                       and m.uc.mem_read(RECORD - len(GUARD), len(initial)) == initial,
                       f"{name}: original AVI mode or guarded input differs")
        results[name].update(mode=mode, gate=enabled, source=hex(source - m.base))
    return {"cases": results, "tags": sorted(tag for tag, _ in AVI_MODES.values())}


def replay_slots(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)
    verify_call(m, SLOT_ENTRY, 0x4236D0, SLOT_WRAPPER)
    verify_call(m, SLOT_WRAPPER, 0x41C2EE, SLOT_FORMATTER)
    for tag, load in SLOT_NAMES.values():
        m.source_tag(tag, SLOT_FORMATTER, load)
    names = {case: m.source_tag(tag, SLOT_ENTRY, load) for case, (tag, load) in SLOT_TAG_LOADS.items()}
    types = (1, 2, 3, 4, 5, 6, 0) + (1, 2, 3, 4, 5, 6) * 2
    original_types = m.source_pointer(0x41C17C, 0x41C184)
    proofs.require(m.uc.mem_read(original_types, 4 * len(types)) == ring.packed(*types), "original slot table differs")
    gate = m.source_pointer(SLOT_WRAPPER, 0x41C2E4)
    calls = []

    def selected(cpu, site, _size, _data):
        calls.append((site - m.base, m.reg(0), m.reg(1), thumb_lr(m, cpu)))

    modes = [("ordinary-ms1", False, 0, 7, True, 0), ("ordinary-ms2-wrap", False, 0, 8, True, proofs.WRAP),
             ("alternate-ms1", True, 0, 13, True, 0), ("alternate-ms2-wrap", True, 0, 14, True, proofs.WRAP),
             ("alternate-field", False, 2, 0, True, 0), ("alternate-both", True, 2, 1, True, 0),
             ("third-slot", False, 0, 9, True, 0), ("unknown-id", False, 0, 0xFFFFFFFF, True, 0),
             ("disabled", False, 0, 8, False, 0)]
    results = {}
    for name, alternate, field, slot, enabled, start in ordered(modes, reverse):
        key = {(False, 0): "ordinary", (True, 0): "alternate", (False, 2): "alternate-field",
                (True, 2): "alternate-both"}[(alternate, field)]
        record = bytearray(0x4088)
        for offset, value in ((0x1C8, field), (0x1D4, 1), (0x1DC, 0x64), (0x1E3, 2),
                              (0x3F84, alternate), (0x4084, slot)):
            struct.pack_into("<I", record, offset, value)
        data = GUARD + record + GUARD
        m.uc.mem_write(RECORD - len(GUARD), bytes(data))
        m.fixture(gate, bytes((enabled,)))
        calls.clear()
        region = 1 if 7 <= slot <= 12 else 2 if 13 <= slot <= 18 else 0
        slot_type = types[slot] if slot < len(types) else 1
        region_text = text(m, SLOT_FORMATTER, (0x41C1DA, 0x41C1E2, 0x41C1E4)[region])
        slot_text = text(m, SLOT_FORMATTER, {1: 0x41C1F6, 2: 0x41C1FE, 3: 0x41C206, 0: 0x41C20C}[slot_type])
        expected = region_text + slot_text + m.string(names[key]) + text(m, 0x7CCDF0, 0x7CCDF6)
        with m.observe([m.code(site, selected) for site in (SLOT_WRAPPER, SLOT_FORMATTER)]):
            results[name] = m.run(SLOT_ENTRY, (RECORD,), start, expected if enabled else b"", return_value=2)
        proofs.require(calls == [(SLOT_WRAPPER, slot, names[key], 0x4236D5), (SLOT_FORMATTER, slot, names[key], 0x41C2F3)]
                       and m.uc.mem_read(RECORD - len(GUARD), len(data)) == data,
                       f"{name}: original slot wrapper or unchanged input differs")
        results[name].update(slot=slot, mode=key, gate=enabled, source=hex(names[key] - m.base))
    return {"cases": results, "tags": ["MS1", "MS2", "SINGLE"]}


def replay_cache(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)
    slot = m.source_pointer(CACHE_WRITER, 0x7CD9E6)
    prefix = b"[P]" + text(m, 0x7CD474, 0x7CD486)
    separator = text(m, 0x7CD474, 0x7CD496)
    calls = []

    def entered(cpu, _site, _size, _data):
        calls.append((m.reg(0), m.reg(1), thumb_lr(m, cpu)))

    results = {}
    for owner, entry, load, call, skip, line, nonzero in ordered(CACHE_SITES, reverse):
        verify_call(m, owner, call, CACHE_WRITER)
        source = m.source_tag("mp4FileLib_LocalCache", owner, load)
        if nonzero:
            proofs.require(m.source_tag("INFO", owner, load) == source, "original cache INFO tag source differs")
        cases = [("selected", nonzero, True, 0), ("selected-wrap", nonzero, True, proofs.WRAP),
                 ("branch-skips", not nonzero, True, 0), ("disabled", nonzero, False, 0)]
        result = {}
        for name, exists, enabled, start in ordered(cases, reverse):
            record = bytearray(b"\x23" * 0x48)
            struct.pack_into("<I", record, 0x24, 0x1234 if exists else 0)
            data = GUARD + record + GUARD
            m.uc.mem_write(RECORD - len(GUARD), bytes(data))
            m.fixture(slot, ring.packed(ring.CONTEXT))
            m.uc.mem_write(ring.CONTEXT, m.context[:8] + bytes((enabled, 0, 0, 0)))
            calls.clear()
            active = exists == nonzero
            output = prefix + str(line).encode() + separator + m.string(source) + b"\r\n"
            end = call + 4 if active else skip
            result[name] = run_slice(m, entry, end, {"r4": RECORD}, start, output if active and enabled else b"",
                                     (m.code(CACHE_WRITER, entered),))
            proofs.require(calls == ([(source, line, (call + 4) | 1)] if active else [])
                           and m.uc.mem_read(RECORD - len(GUARD), len(data)) == data,
                           f"{name}: original MP4 cache handoff or record differs")
            result[name].update(present=exists, gate=enabled, end=hex(end))
        results[hex(entry)] = {"owner": hex(owner), "source": hex(source - m.base), "cases": result}
    return {"sources": results, "tags": ["INFO", "mp4FileLib_LocalCache"]}


def replay_print(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)
    for tag, (load, call) in PRINT_TAGS.items():
        m.source_tag(tag, PRINT_ENTRY, load)
        verify_call(m, PRINT_ENTRY, call, PRINT_WRITER)
    slot = m.source_pointer(PRINT_ENTRY, 0x4C49C4)
    logs = m.source_pointer(PRINT_WRITER, PRINT_WRITER)
    proofs.require(logs == m.source_pointer(PRINT_ERROR, PRINT_ERROR), "print reporters no longer share a context")
    m.fixture(logs, ring.packed(ring.CONTEXT))
    output_loads = (0x4C49EC, *(load for load, _ in PRINT_TAGS.values()))
    output_sites = (0x4C49F0, *(call for _, call in PRINT_TAGS.values()))
    full_output = b"".join(text(m, PRINT_ENTRY, load) + b"\r\n" for load in output_loads)
    error_output = b"[P]" + text(m, PRINT_ENTRY, 0x4C49E2) + b"\r\n"
    calls = []

    def entered(cpu, site, _size, _data):
        calls.append((site - m.base, m.reg(0), thumb_lr(m, cpu)))

    modes = [("empty-lists", True, True, 0), ("empty-lists-wrap", True, True, proofs.WRAP),
             ("missing-queue-root", False, True, 0), ("empty-lists-disabled", True, False, 0),
             ("missing-queue-root-disabled", False, False, 0)]
    cases = {}
    body = ring.packed(0, 0, RECORD + 0x40, RECORD + 0x80) + bytes(0x90)
    contents = GUARD + body + GUARD
    hooks = [m.code(site, entered) for site in (PRINT_WRITER, PRINT_ERROR)]
    with m.observe(hooks):
        for name, present, enabled, start in ordered(modes, reverse):
            calls.clear()
            m.uc.mem_write(RECORD - len(GUARD), contents)
            m.fixture(slot, ring.packed(RECORD if present else 0))
            m.uc.mem_write(ring.CONTEXT, m.context[:8] + bytes((enabled, 0, 0, 0)))
            expected = (full_output if present else error_output) if enabled else b""
            cases[name] = m.run(PRINT_ENTRY, (), start, expected, return_value=int(present))
            handoffs = [(PRINT_WRITER, m.source_pointer(PRINT_ENTRY, load), (call + 4) | 1)
                        for load, call in zip(output_loads, output_sites, strict=True)]
            required = handoffs if present else [(PRINT_ERROR, m.source_pointer(PRINT_ENTRY, 0x4C49E2), 0x4C49E9)]
            proofs.require(calls == required and m.uc.mem_read(RECORD - len(GUARD), len(contents)) == contents,
                           f"{name}: original print labels or guarded empty-list fixture differs")
            cases[name].update(present=present, gate=enabled)
    return {"cases": cases, "tags": sorted(PRINT_TAGS)}


def replay_timing(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)
    slot = m.source_pointer(TIMING_TEXT, TIMING_TEXT)
    proofs.require(slot == m.source_pointer(TIMING_NUMBER, TIMING_NUMBER), "original MP4 time diagnostics use different contexts")
    m.fixture(slot, ring.packed(ring.CONTEXT))
    threshold_record, stack_record = RECORD + 0x40, RECORD + 0x80
    calls = []

    def format_input(cpu, site, _size, _data):
        calls.append((site - m.base, m.reg(0), thumb_lr(m, cpu)))

    sources = {}
    hooks = tuple(m.code(site, format_input) for site in (TIMING_TEXT, TIMING_NUMBER))
    for (owner, present, present_load, specified, specified_load, call, skip,
         flags_register, number_register, threshold_register, base_bits) in ordered(TIMING_SITES, reverse):
        verify_call(m, owner, call, TIMING_TEXT)
        verify_call(m, owner, call + 6, TIMING_NUMBER)
        names = {timing: m.source_tag(tag, owner, load) for timing, tag, load in
                 zip((True, False), TIMING_TAGS, (present_load, specified_load), strict=True)}
        modes = [("presentation", True, 271, True, 0), ("presentation-wrap", True, 934, True, proofs.WRAP),
                 ("specified", False, 271, True, 0), ("specified-wrap", False, 934, True, proofs.WRAP),
                 ("specified-zero", False, 0, True, 0), ("specified-at-limit", False, 1000, True, 0),
                 ("specified-disabled", False, 271, False, 0)]
        cases = {}
        for name, presentation, ptm, enabled, start in ordered(modes, reverse):
            data = bytearray(b"\xA5" * 0xA8)
            for record, offset, value in ((RECORD, 0, 0xA0), (threshold_record, 0x10, 1000), (stack_record, 0x1C, ptm)):
                struct.pack_into("<I", data, record - RECORD + len(GUARD) + offset, value)
            m.uc.mem_write(RECORD - len(GUARD), bytes(data))
            m.uc.mem_write(ring.CONTEXT, m.context[:8] + bytes((enabled, 0, 0, 0)))
            calls.clear()
            allowed = presentation or 0 < ptm < 1000
            flag = 1 if presentation else base_bits | (8 if allowed else 0)
            struct.pack_into("<I", data, len(GUARD), 0xA0 | flag)
            supplied = {flags_register: RECORD, number_register: ptm} if presentation else {
                "r4": RECORD, threshold_register: threshold_record, "r7": stack_record, "r11": ptm, number_register: ptm,
            }
            source = names[presentation]
            output = m.string(source) + str(ptm).encode() + b"\r\n"
            cases[name] = run_slice(m, present if presentation else specified, call + 10 if allowed else skip,
                                    supplied, start, output if allowed and enabled else b"", hooks)
            expected_calls = [(TIMING_TEXT, source, (call + 4) | 1), (TIMING_NUMBER, ptm, (call + 10) | 1)] if allowed else []
            proofs.require(calls == expected_calls and m.uc.mem_read(RECORD - len(GUARD), len(data)) == data,
                           f"{name} in {owner:#x}: original timing handoff or flag update differs")
            cases[name].update(ptm=ptm, gate=enabled, diagnostic=allowed, flags=0xA0 | flag)
        sources[hex(owner)] = {"presentation": hex(names[True] - m.base), "specified": hex(names[False] - m.base),
                               "cases": cases}
    return {"sources": sources, "tags": sorted(TIMING_TAGS)}


def build(tree: Path, reverse: bool = False) -> dict:
    functions = (("masks", replay_masks), ("avi", replay_avi), ("slots", replay_slots), ("cache", replay_cache),
                 ("print", replay_print), ("timing", replay_timing))
    groups = {name: replay(tree, reverse) for name, replay in ordered(functions, reverse)}
    return {"schema": SCHEMA, "evidence": EVIDENCE, "image_sha256": proofs.IMAGE_SHA256,
            "linked_set_sha256": proofs.LINKED_SHA256, "xref_sha256": proofs.tags.XREF_SHA256, **groups}


def cohort(data: dict) -> set[str]:
    return set().union(*(data[family]["tags"] for family in ("masks", "avi", "slots", "cache", "print", "timing")))


def checked_ledger(path: Path) -> tuple[dict, bytes]:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    proofs.require(hashlib.sha256(raw).hexdigest() == LEDGER_SHA256, "E9831 ledger SHA-256 differs")
    data = json.loads(raw)
    expected = (set(MASK_TAGS.values()) | {tag for tag, _ in AVI_MODES.values()} | set(PRINT_TAGS) | set(TIMING_TAGS)
                | {"MS1", "MS2", "SINGLE", "INFO", "mp4FileLib_LocalCache"})
    proofs.require(data["schema"] == SCHEMA and data["evidence"] == EVIDENCE and cohort(data) == expected,
                   "E9831 ledger cohort or schema differs")
    return data, raw


def plan(data: dict, directory: Path) -> dict:
    tags = cohort(data)
    prior = {tag: ("M9R", "LOCATED") for tag in tags}
    prior.update({tag: ("M2B", "DECOMPILED") for tag in ("XAVC_PROXY", "XAVC_PXSTYLE", "mp4FileLib_LocalCache")})
    seen, moves = set(), []
    for path in sorted(directory.glob("M*.json")):
        shard = json.loads(path.read_bytes())
        proofs.require(shard["image_sha256"] == proofs.IMAGE_SHA256, f"{path.name}: wrong image")
        for item in shard["tags"]:
            tag = item["tag"]
            if tag not in tags:
                continue
            domain, grade = prior[tag]
            proofs.require(tag not in seen and shard["domain"] == domain, f"{tag}: unexpected shard ownership")
            seen.add(tag)
            if item["state"] == "SPEC_READY" and EVIDENCE in item["evidence"]:
                continue
            proofs.require(item["state"] == grade and EVIDENCE not in item["evidence"], f"{tag}: unexpected prior grade")
            moves.append({"tag": tag, "prior": grade, "shard": domain})
    proofs.require(seen == tags, f"missing E9831 shard tags: {sorted(tags - seen)}")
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
        print(json.dumps(plan(data, args.shards), indent=2))
    else:
        observed = build(args.tree, args.reverse)
        proofs.require(proofs.serialize(observed) == raw, "original E9831 diagnostics differ from the ledger")
        cases = sum(len(data["masks"][key]) for key in ("edit", "enumeration"))
        cases += sum(len(data[key]["cases"]) for key in ("avi", "slots", "print"))
        cases += sum(len(source["cases"]) for key in ("cache", "timing") for source in data[key]["sources"].values())
        print(f"Verified {len(cohort(data))} original supplied-state diagnostic tags across {cases} output cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
