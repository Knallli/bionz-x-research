#!/usr/bin/env python3
"""Verify E9829 original libmpr multimedia diagnostic output."""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
from pathlib import Path
import struct

from tools.research import libmpr_diagnostic_contracts as ring
from tools.research import libmpr_residual_table_contracts as proofs
from tools.research.libmpr_request_storage_contracts import DiagnosticSources

EVIDENCE = "E9829"
SCHEMA = "libmpr-media-diagnostic-output-v1"
LEDGER = proofs.tags.MAP / "media-diagnostic-output-contracts.json"
LEDGER_SHA256 = "cfd132576954fedcb2f019b288bdc7693374441701623ce2ad2335c033eb3902"
MANAGER = 0x784238
MANAGER_TAGS = {1: 'DISC', 3: 'CTRL', 4: 'MMGR_ACSR'}
MANAGER_LOADS = (0x784270, 0x784274, 0x784278, 0x78427C, 0x784280)
MREC = 0x507200
GPS = 0x507834
DATA = ring.ARENA + 0x500
AUXILIARY = ring.ARENA + 0x600

FRAME = ring.ARENA + 0x500
VALUE = 0x1234ABCD
PREFIX_WRAPPERS = {0x3C56C4: 0x3C56E0, 0x3A7308: 0x3A7324, 0x3C3DF4: 0x3C3E10, 0x3C82F0: 0x3C830C}
HEX_WRAPPERS = {0x6053E0: True, 0x6053B8: False}
PREFIX = [
    ('EFFECT-IF', 0x3C4A44, 0x3C4A60, 0x3C4A62, 0x3C3DF4),
    ('MOVIE-DECODER', 0x3C4794, 0x3C47BC, 0x3C47BE, 0x3C3DF4),
    ('PRE-LOAD-STILL-READER', 0x3C8384, 0x3C839C, 0x3C83A0, 0x3C82F0),
    ('STILL-CP-READER', 0x3C6350, 0x3C63EC, 0x3C63EE, 0x3C56C4),
    ('STILL-DECODER', 0x3AA16C, 0x3AA18E, 0x3AA190, 0x3A7308),
    ('STILL-DECODER', 0x3C61D8, 0x3C61F8, 0x3C61FA, 0x3C56C4),
    ('STILL-PLAY-ETC', 0x3C5EB4, 0x3C5ED0, 0x3C5ED2, 0x3C56C4),
    ('STILL-READER', 0x3C8484, 0x3C849A, 0x3C84A2, 0x3C82F0),
    ('THUMBNAIL-READER', 0x3A98E0, 0x3A9AC2, 0x3A9AC4, 0x3A7308),
]
HEX = [
    (('HDAVC', 'MOVW'), 0x601BE0, 0x601BF2, 0x601BF8, 0x6053E0),
    (('HDAVC', 'MOVW'), 0x602250, 0x602266, 0x602274, 0x6053B8),
    (('Out',), 0x6028D4, 0x6028F2, 0x6028F6, 0x6053E0),
    (('Out',), 0x602938, 0x602956, 0x60295A, 0x6053E0),
    (('Out',), 0x60299C, 0x6029D2, 0x6029D6, 0x6053E0),
    (('Out',), 0x602A30, 0x602A6A, 0x602A6E, 0x6053E0),
    (('Out',), 0x602A30, 0x602AA8, 0x602AAC, 0x6053E0),
]

WRITER = 0x42E798
COLUMN_FRAME = ring.ARENA + 0x500
COUNTERS = ring.ARENA + 0xA40
TOT = (0x43147C, 0x431676, 0x4316CE)
ENT = (0x42F714, 0x42F826, 0x42F86C)
TOTAL_FIELDS = (
    ('CURRENT', 0x431680, 0x431690, 1, 0), (None, 0x43169C, 0x4316A2, 0, 0),
    ('TOTAL', 0x4316AE, 0x4316B4, 0, 0), (None, 0x4316C2, 0x4316CA, 0, 1),
)
ENTRY_FIELDS = (
    ('GetComEntryId', 0x42F828, 0x42F834, 1, 1), ('GetComEntryId', 0x42F844, 0x42F854, 1, 1),
    ('GetComEntryId', 0x42F862, 0x42F868, 1, 1),
)



def verify_call(machine: DiagnosticSources, owner: int, site: int, destination: int) -> None:
    extent = machine.boundaries[bisect.bisect_right(machine.boundaries, site)]
    instruction = machine.decoder.decode(owner, extent, True).insns[site]
    proofs.require(instruction.insn_id == machine.decoder.A.ARM_INS_BL and instruction.operands == (("imm", destination),),
                   f"{site:#x}: original direct BL differs")


def replay_media(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)

    def text(owner, load):
        return m.string(m.source_pointer(owner, load))

    names = {code: m.source_tag(tag, MANAGER, MANAGER_LOADS[code - 1]) for code, tag in MANAGER_TAGS.items()}
    proofs.require(tuple(0x78426C + 2 * offset for offset in m.original.read(0x78426C, 4)) == MANAGER_LOADS[:-1],
                   'original manager TBB layout differs')
    input_text = (b'alpha\0', b'bravo\0', b'gamma\0')
    inputs = tuple(DATA + 0x20 * i for i in range(len(input_text)))
    for guest, payload in zip(inputs, input_text, strict=True):
        m.uc.mem_write(guest, payload)
    guard = b'\xA5' * 8
    seen = []

    def selected(_cpu, _site, _size, _data):
        seen.append(m.reg(0))

    cases = [('disc', 1, 0, True, 0x1234ABCD), ('disc-wrap', 1, proofs.WRAP, True, 0x1234ABCD),
             ('ctrl', 3, 0, True, 0x1234ABCD), ('ctrl-wrap', 3, proofs.WRAP, True, 0x1234ABCD),
             ('access', 4, 0, True, 0x1234ABCD), ('access-wrap', 4, proofs.WRAP, True, 0x1234ABCD),
             ('alternate', 2, 0, True, 0x1234ABCD), ('underflow', 0, 0, True, 0x1234ABCD),
             ('overflow', 5, 0, True, 0x1234ABCD), ('disabled', 1, 0, False, 0x1234ABCD),
             ('zero-handle', 1, 0, True, 0)]
    manager = {}
    with m.observe([m.code(0x784282, selected)]):
        for name, category, start, gate, handle in reversed(cases) if reverse else cases:
            enabled = gate and bool(handle)
            vao = names.get(category)
            if vao is None:
                vao = m.source_pointer(MANAGER, MANAGER_LOADS[category - 1] if 1 <= category <= 4 else MANAGER_LOADS[-1])
            m.fixture(m.relocated(0x7842CC), bytes((gate,)))
            seen.clear()
            output = (text(MANAGER, 0x78425C) + m.string(vao) + text(MANAGER, 0x784286)
                      + input_text[0][:-1] + f'{handle:08X}'.encode() + text(MANAGER, 0x78429A) + input_text[1][:-1]
                      + text(MANAGER, 0x7842A6) + b'4711' + text(MANAGER, 0x7842B2) + input_text[2][:-1]
                      + text(MANAGER, 0x7842BE)) if enabled else b''
            m.reset_output(start)
            status = m.run_profile(MANAGER, 'args-zero', args=(category, *inputs), stack_args=(handle, 4711))
            proofs.require(status == 'R' and seen == ([vao] if enabled else []), f'{name}: original manager selection differs')
            manager[name] = m.expect_output(start, output)
            manager[name].update(category=category, gate=gate, handle=handle,
                                 selected=MANAGER_TAGS.get(category) if enabled else None)
            for guest, payload in zip(inputs, input_text, strict=True):
                proofs.require(m.uc.mem_read(guest, len(payload)) == payload, 'original manager modified input string')

    source = m.source_tag('MREC', MREC, 0x507208)
    cases = [('record', 0, 0, 41, 207), ('record-wrap', 0, proofs.WRAP, 41, 207),
             ('other-fields', 0, 0, 9, 0xFFFF), ('selection-disabled', 1, 0, 41, 207)]
    record = {}
    with m.observe([m.code(0x50720A, selected)]):
        for name, disabled, start, first, second in reversed(cases) if reverse else cases:
            original_data = guard + ring.packed(0, first, second) + guard
            m.uc.mem_write(DATA - 8, original_data)
            seen.clear()
            output = m.string(source) + str(first).encode() + text(MREC, 0x507214) + str(second).encode() + text(MREC, 0x507220)
            record[name] = m.run(MREC, (0, disabled, DATA), start, output if not disabled else b'', return_value=1)
            proofs.require(seen == ([] if disabled else [source]) and m.uc.mem_read(DATA - 8, len(original_data)) == original_data,
                           f'{name}: original recorder handoff or guarded inputs differ')
            record[name].update(disabled=bool(disabled), fields=[first, second])

    source = m.source_tag('GPSLog', GPS, 0x50783E)
    proofs.require(m.source_tag('RETC', GPS, 0x50783E) == source, 'original GPS log and recorder tag have different sources')
    tail = text(GPS, 0x50784A)
    results = {}
    gps_cases = [('normal', 0, False, 309), ('wrap', proofs.WRAP, False, 309), ('missing-nested-context', 0, True, 17)]
    watched = []

    def external(cpu, address, _size, _data):
        watched.append(address - m.base)
        m.stop_reason = 'unexpected-recorder-dependency'
        cpu.emu_stop()

    hooks = [m.code(0x507840, selected), *(m.code(site, external) for site in (0x4FFC30, 0x4FF804, 0x4FF6FC))]
    with m.observe(hooks):
        for name, start, present, serial in reversed(gps_cases) if reverse else gps_cases:
            m.fixture(m.relocated(0x5078AC), ring.packed(AUXILIARY if present else 0))
            m.uc.mem_write(AUXILIARY, bytes(0xD0))
            seen.clear()
            watched.clear()
            output = m.string(source) + str(serial).encode() + tail
            results[name] = m.run(GPS, (1, serial), start, output)
            proofs.require(seen == [source] and not watched and m.uc.mem_read(AUXILIARY, 0xD0) == bytes(0xD0),
                           f'{name}: original GPS diagnostic changed its context or attempted a recorder dependency')
            results[name].update(serial=serial, context_present=present)
    return {'image_sha256': proofs.IMAGE_SHA256, 'linked_set_sha256': proofs.LINKED_SHA256,
            'xref_sha256': proofs.tags.XREF_SHA256, 'manager': manager, 'mrec': record, 'gps': results,
            'tags': sorted((*MANAGER_TAGS.values(), 'MREC', 'GPSLog', 'RETC'))}


def replay_decoders(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)
    sources = [((tag,), owner, load, call, wrapper) for tag, owner, load, call, wrapper in PREFIX] + HEX
    result = []
    for tags, owner, load, call, wrapper in reversed(sources) if reverse else sources:
        verify_call(m, owner, call, wrapper)
        source = m.source_tag(tags[0], owner, load)
        for tag in tags[1:]:
            proofs.require(m.source_tag(tag, owner, load) == source, f"{tag}: original stage source differs")
        gate = m.relocated(0x39B424 if wrapper in PREFIX_WRAPPERS else 0x60540C)
        if wrapper in HEX_WRAPPERS:
            proofs.require(gate == m.relocated(0x6053DC), 'shared original hexadecimal gate differs')
        prefix_ptr = m.relocated(PREFIX_WRAPPERS[wrapper]) if wrapper in PREFIX_WRAPPERS else None
        guard = b'\xA5' * 8
        saved, args, wanted = {}, (0, 0, 0, 0), b'\xA5' * 16
        if load == 0x3C839C:
            saved = {'r7': FRAME}
            args = (0, 0, 0, 0xBEEF1234)
            wanted = b'\xA5' * 4 + ring.packed(args[3]) + b'\xA5' * 8
        elif load == 0x3C849A:
            saved = {'r7': FRAME, 'r5': 2}
            args = (0, 0, 0, 31)
            wanted = ring.packed(2) + bytes((31 << 2,)) + b'\xA5' * 11
        elif load == 0x602266:
            saved = {'r7': FRAME}
            args = (0, 8, VALUE, 0)
            wanted = bytes(16)
        elif wrapper in HEX_WRAPPERS:
            saved = {'r4': VALUE}
            args = (0, 8, VALUE, 0)

        before, entered, rendered, returned = [], [], [], []

        def regs(cpu):
            return tuple(m.reg(number) for number in range(4, 12)) + (cpu.reg_read(m.arm.UC_ARM_REG_SP),)

        def calling(cpu, _site, _count, _data):
            before.append((m.reg(0), m.reg(1), m.reg(2), regs(cpu)))

        def enter(cpu, _site, _count, _data):
            entered.append((m.reg(0), m.reg(1), m.reg(2), cpu.reg_read(m.arm.UC_ARM_REG_LR) - m.base))

        def render(_cpu, site, _count, _data):
            rendered.append((site - m.base, m.reg(0), m.reg(1), m.reg(2)))

        def finish(cpu, _site, _count, _data):
            returned.append(regs(cpu))
            m.stop_reason = 'original-output-wrapper-return'
            cpu.emu_stop()

        hooks = [m.code(call, calling), m.code(wrapper, enter), m.code(call + 4, finish)]
        if prefix_ptr is not None:
            hooks.append(m.code(0x39B408, render))
        else:
            hooks.extend([m.code(0x7CCE48, render), m.code(0x7CCEC4, render)])
        cases = {}
        modes = [('normal', 0, True), ('wrap', proofs.WRAP, True), ('disabled', 0, False)]
        with m.observe(hooks):
            for name, start, enabled in reversed(modes) if reverse else modes:
                m.fixture(gate, bytes((enabled,)))
                m.uc.mem_write(FRAME - 8, guard + b'\xA5' * 16 + guard)
                m.reset_output(start)
                for items in (before, entered, rendered, returned):
                    items.clear()
                status = m.run_profile(load, 'args-zero', args=args, saved_inputs=saved)
                proofs.require(status == 'original-output-wrapper-return' and len(before) == 1 and len(entered) == 1
                               and returned == [before[0][-1]] and entered[0][:3] == before[0][:3]
                               and entered[0][0] == source and entered[0][-1] == (call + 4) | 1,
                               f'{name} {tags}: exact original source, transfer or caller frame differs')
                if prefix_ptr is not None:
                    proofs.require([(pc, r0, r1) for pc, r0, r1, _ in rendered]
                                   == [(0x39B408, prefix_ptr, 0), (0x39B408, source, 0)],
                                   f'{name} {tags}: exact original common writer arguments differ')
                    output = m.string(prefix_ptr) + m.string(source)
                else:
                    proofs.require(before[0][1:3] == (8, VALUE), f'{name} {tags}: original hexadecimal arguments differ')
                    writes = [(0x7CCE48, source, 1), (0x7CCEC4, 8, VALUE)] if enabled else []
                    proofs.require([(pc, r0, r1) for pc, r0, r1, _ in rendered] == writes,
                                   f'{name} {tags}: original hexadecimal calls differ')
                    output = m.string(source) + f'{VALUE:08X}'.encode() + (b'\r\n' if HEX_WRAPPERS[wrapper] else b'')
                cases[name] = m.expect_output(start, output if enabled else b'')
                proofs.require(m.uc.mem_read(FRAME - 8, 32) == guard + wanted + guard,
                               f'{name} {tags}: original caller frame write or guard differs')
        result.append({'tags': list(tags), 'function': hex(owner), 'load': hex(load), 'call': hex(call),
                       'wrapper': hex(wrapper), 'target': hex(source - m.base), 'cases': cases})
    result.sort(key=lambda row: row['load'])
    return {'image_sha256': proofs.IMAGE_SHA256, 'linked_set_sha256': proofs.LINKED_SHA256,
            'xref_sha256': proofs.tags.XREF_SHA256, 'sources': result,
            'tags': sorted({tag for row in result for tag in row['tags']})}


def replay_columns(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)
    syntax = tuple(m.literal(slot) for slot in (0x42E76C, 0x42E770, 0x42E774))
    gate = m.relocated(0x42E7BC)
    rows = {}
    groups = [('current-total', TOT, TOTAL_FIELDS), ('common-entry-id', ENT, ENTRY_FIELDS)]
    for group, (owner, start, stop), fields in reversed(groups) if reverse else groups:
        verified = []
        for tag, site, call, indent, newline in fields:
            verify_call(m, owner, call, WRITER)
            target = m.source_pointer(owner, site) if tag is None else m.source_tag(tag, owner, site)
            verified.append((target, (call + 4) | 1, indent, newline))

        seen = []

        def caller(cpu, _site, _size, _data):
            pc = cpu.reg_read(m.arm.UC_ARM_REG_LR) - m.base
            sp = cpu.reg_read(m.arm.UC_ARM_REG_SP)
            indent, newline = struct.unpack('<II', cpu.mem_read(sp, 8))
            seen.append((m.reg(0), pc, m.reg(1), m.reg(3), indent, newline))

        def finish(cpu, _site, _size, _data):
            m.stop_reason = 'original-information-output-return'
            cpu.emu_stop()

        cases = {}
        modes = [('normal', 0, True), ('wrap', proofs.WRAP, True), ('disabled', 0, False)]
        with m.observe([m.code(WRITER, caller), m.code(stop, finish)]):
            for name, pos, enabled in reversed(modes) if reverse else modes:
                m.fixture(gate, bytes((enabled,)))
                initial_stack = b'\xA5' * 0x500
                snapshot = bytearray(initial_stack)
                guard = b'\xA5' * 8
                result_data = ring.packed(17, 29, 300, 421)
                m.uc.mem_write(COUNTERS - 8, guard + result_data + guard)
                if group == 'current-total':
                    values = (17, 29, 300, 421)
                    before = initial_stack
                    snapshot[0x1C:0x20] = ring.packed(1)
                    saved = {'r7': COLUMN_FRAME, 'r8': COUNTERS, 'r9': COUNTERS + 4, 'r11': COUNTERS + 8, 'r6': COUNTERS + 12}
                else:
                    values = (17, 29, 18)
                    snapshot[0x4EC:0x4F0] = ring.packed(17)
                    before = bytes(snapshot)
                    result_data = ring.packed(17, 29, 18, 421)
                    saved = {'r7': COLUMN_FRAME, 'r5': COUNTERS + 4, 'r6': COUNTERS + 8}
                m.uc.mem_write(COLUMN_FRAME - 8, guard + before + guard)
                m.reset_output(pos)
                seen.clear()
                status = m.run_profile(start, 'args-zero', saved_inputs=saved)
                wanted = [(target, lr, 4, value, indent, newline)
                          for (target, lr, indent, newline), value in zip(verified, values, strict=True)]
                proofs.require(status == 'original-information-output-return' and seen == wanted,
                               f'{name} {group}: original calls or counters differ {status}: {seen} versus {wanted}')
                output = b''.join((syntax[0] if indent else b'') + m.string(target) + syntax[1] + str(value).encode()
                                  + syntax[2] + (b'\r\n' if newline else b'')
                                  for target, _, _, value, indent, newline in wanted)
                cases[name] = m.expect_output(pos, output if enabled else b'')
                proofs.require(m.uc.mem_read(COLUMN_FRAME - 8, len(snapshot) + 16) == guard + snapshot + guard
                               and m.uc.mem_read(COUNTERS - 8, len(result_data) + 16) == guard + result_data + guard,
                               f'{name} {group}: original supplied record or guard changed unexpectedly')
                cases[name].update(values=list(values), enabled=enabled)
        rows[group] = {'owner': hex(owner), 'start': hex(start), 'stop': hex(stop), 'cases': cases,
                       'sources': [[tag, hex(site), hex(call), hex(target - m.base)]
                                   for (tag, site, call, _, _), (target, _, _, _) in zip(fields, verified, strict=True)]}
    return {'image_sha256': proofs.IMAGE_SHA256, 'linked_set_sha256': proofs.LINKED_SHA256,
            'xref_sha256': proofs.tags.XREF_SHA256, 'cases': rows, 'tags': ['CURRENT', 'GetComEntryId', 'TOTAL']}



def build(tree: Path, reverse: bool = False) -> dict:
    paths = (("media", replay_media), ("decoders", replay_decoders), ("columns", replay_columns))
    groups = {name: replay(tree, reverse) for name, replay in (reversed(paths) if reverse else paths)}
    return {"schema": SCHEMA, "evidence": EVIDENCE, **groups}


def cohort(data: dict) -> set[str]:
    return set(data["media"]["tags"]) | set(data["decoders"]["tags"]) | set(data["columns"]["tags"])


def checked_ledger(path: Path) -> tuple[dict, bytes]:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    proofs.require(hashlib.sha256(raw).hexdigest() == LEDGER_SHA256, "E9829 ledger SHA-256 differs")
    data = json.loads(raw)
    expected = set(MANAGER_TAGS.values()) | {"MREC", "GPSLog", "RETC"}
    expected.update(row[0] for row in PREFIX)
    expected.update(tag for row in HEX for tag in row[0])
    expected.update(tag for fields in (TOTAL_FIELDS, ENTRY_FIELDS) for tag, *_ in fields if tag is not None)
    proofs.require(data["schema"] == SCHEMA and data["evidence"] == EVIDENCE and cohort(data) == expected,
                   "E9829 ledger cohort or schema differs")
    return data, raw


def plan(data: dict, directory: Path) -> dict:
    tags = cohort(data)
    seen, moves = set(), []
    for path in sorted(directory.glob("M*.json")):
        shard = json.loads(path.read_bytes())
        proofs.require(shard["image_sha256"] == proofs.IMAGE_SHA256, f"{path.name}: wrong image")
        for item in shard["tags"]:
            tag = item["tag"]
            if tag not in tags:
                continue
            proofs.require(tag not in seen and shard["domain"] == "M9R", f"{tag}: unexpected shard ownership")
            seen.add(tag)
            if item["state"] == "SPEC_READY" and EVIDENCE in item["evidence"]:
                continue
            proofs.require(item["state"] == "LOCATED" and EVIDENCE not in item["evidence"], f"{tag}: unexpected prior grade")
            moves.append({"tag": tag, "prior": item["state"], "shard": shard["domain"]})
    proofs.require(seen == tags, f"missing E9829 shard tags: {sorted(tags - seen)}")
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
        proofs.require(proofs.serialize(observed) == raw, "original E9829 diagnostics differ from the ledger")
        cases = sum(len(data["media"][group]) for group in ("manager", "mrec", "gps"))
        cases += sum(len(row["cases"]) for row in data["decoders"]["sources"])
        cases += sum(len(row["cases"]) for row in data["columns"]["cases"].values())
        print(f"Verified {len(cohort(data))} original multimedia diagnostic tags across {cases} output cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
