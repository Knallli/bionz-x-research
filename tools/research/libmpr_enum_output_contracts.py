#!/usr/bin/env python3
"""Verify E9822 original libmpr GPS and recovery enum diagnostic output."""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
from pathlib import Path
import re
import struct

from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_diagnostic_contracts as ring
from tools.research import libmpr_residual_table_contracts as proofs

EVIDENCE = "E9822"
SCHEMA = "libmpr-enum-output-v1"
LEDGER = proofs.tags.MAP / "enum-output-contracts.json"
LEDGER_SHA256 = "0412cd2402502076da0eb6701899a6357a1a41dc073a4630552e30dd9c0ed5f9"
INSTRUCTION_BUDGET = 500_000
GPS_ENTRY = 0x3AC89C
GPS_OBJECT = ring.ARENA + 0x500
GPS_SIZE = 0xB0
GPS_FIELDS = ((9, 0xC), (0x1C, 0x20), (0x66, 0x68), (0x7C, 0x80))
GPS_TAGS = {
    '1.LATITUDE_REF_N': (0x3AC8EC, 0x3AC8F6),
    '1.LONGITUDE_REF_E': (0x3AC964, 0x3AC96E),
    '1.SPEED_REF_K': (0x3ACBCA, 0x3ACBDC),
    '2.SPEED_REF_M': (0x3ACBD2, 0x3ACBDC),
    '1.IMG_DIRECTION_REF_T': (0x3ACC60, 0x3ACC6A),
}

FIRST = 0x789440
SECOND = 0x7A2A88
ENUM_A = (0x78F8A4, 0x78F8A8, 0x78F8AC, 0x78F8B0, 0x78F8B4, 0x78F8B8)
ENUM_B = (0x7A2BB6, 0x7A2BBC, 0x7A2BC2, 0x7A2BC8, 0x7A2BCE, 0x7A2BD2)
RESTORE = (0x789EE6, 0x789EF2, 0x789EFC, 0x789F04)
NAMES = ('NO_NEED', 'NEED_SALVAGE', 'NEED_RESTORE', 'NEED_RESTART_FINALIZE')
RESTORE_NAMES = ('RESTORE_NO_NEED', 'RESTORE_NEED')
MIXED = (0, 1, 2, 3, 4, 5, 0xFFFFFFFF, 0)
UNKNOWN = (5, 0xFFFFFFFF, 6, 7, 8, 9, 10, 11)
FORMAT = re.compile(rb'(%(?:[1-8]?x|[dsc%])|\\n)')
CONTEXT, RECORD, ARRAY = (ring.ARENA + offset for offset in (0x500, 0x600, 0x800))


def replay_gps(tree: Path, reverse: bool) -> dict:
    m = proofs.TableReplay(tree)
    original = m.original
    context = xref.build_context(original)
    decoder = xref.FlowDecoder(original)
    flow = decoder.decode(GPS_ENTRY, context.boundaries[bisect.bisect_right(context.boundaries, GPS_ENTRY)], True)

    def pointer(site):
        instruction = flow.insns[site]
        operand = instruction.operands[1]
        proofs.require(instruction.insn_id == decoder.A.ARM_INS_LDR and operand[:3] == ('mem', 15, -1),
                       f'{site:#x}: source instruction is not an original relocated literal load')
        return m.relocated(((site + 4) & ~3) + operand[3])

    def text(site):
        return m.string(pointer(site))

    def enum(record, offset, choices, fallback):
        value = struct.unpack_from('<I', record, offset)[0]
        return text(choices[value]) if value < len(choices) else fallback

    def numbers(record, offset, sites):
        return b''.join(text(site) + str(struct.unpack_from('<H', record, offset + 2 * step)[0]).encode()
                        for step, site in enumerate(sites)) + b'\r\n'

    def expected(record):
        result = m.literal(0x3AA4F8) + text(0x3AC8A2)
        if not record[0]:
            return result + text(0x3AC8AC)
        result += text(0x3AC8D6)
        if record[9]:
            result += text(0x3AC8E2) + enum(record, 0xC, (0x3AC8EC, 0x3AC8F4), b'\r\n')
            result += numbers(record, 0x10, (0x3AC900, 0x3AC90C, 0x3AC918, 0x3AC924, 0x3AC930, 0x3AC93C))
        else:
            result += text(0x3AC94E)
        if record[0x1C]:
            result += text(0x3AC95A) + enum(record, 0x20, (0x3AC964, 0x3AC96C), b'\r\n')
            result += numbers(record, 0x24, (0x3AC978, 0x3AC984, 0x3AC990, 0x3AC99C, 0x3AC9A8, 0x3AC9B4))
        else:
            result += text(0x3AC9C6)
        result += b''.join(text(site) for site in (0x3ACA08, 0x3ACA42, 0x3ACAA8, 0x3ACAD0, 0x3ACAF8, 0x3ACBB4))
        if record[0x66]:
            result += text(0x3ACBC0) + enum(record, 0x68, (0x3ACBCA, 0x3ACBD2, 0x3ACBDA), b'')
            result += numbers(record, 0x6C, (0x3ACBE0, 0x3ACBEE))
        else:
            result += text(0x3ACC02)
        result += text(0x3ACC48)
        if record[0x7C]:
            result += text(0x3ACC54) + enum(record, 0x80, (0x3ACC60, 0x3ACC68), b'')
            result += numbers(record, 0x84, (0x3ACC6E, 0x3ACC7C))
        else:
            result += text(0x3ACC90)
        return result + text(0x3ACCAE)

    def fixture(record_present, presence, choices):
        record = bytearray(GPS_SIZE)
        record[0] = record_present
        for present, (_, offset) in zip(choices, GPS_FIELDS, strict=True):
            struct.pack_into('<I', record, offset, present)
        for flag, _ in GPS_FIELDS:
            record[flag] = presence
        for field in (0x10, 0x24, 0x6C, 0x84):
            width = 6 if field < 0x6C else 2
            for index in range(width):
                struct.pack_into('<H', record, field + index * 2, field + index * 3)
        return record

    pointers = {}
    for tag, (load, join) in GPS_TAGS.items():
        value = pointer(load)
        proofs.require(tag in m.strings.suffix_tags(value - m.base)
                       and any((int(row[0], 16), int(row[4], 16), int(row[5], 16)) == (load, value - m.base, GPS_ENTRY)
                               for row in m.sources[tag]['code_refs']), f'{tag}: E2742 source differs')
        pointers[tag] = (join, value)
    seen = []

    def select(_cpu, site, _size, _data):
        chosen = (site - m.base, m.reg(0))
        seen.extend(tag for tag, witness in pointers.items() if witness == chosen)

    primary = tuple(tag for tag in GPS_TAGS if tag != '2.SPEED_REF_M')
    secondary = tuple(tag for tag in GPS_TAGS if tag != '1.SPEED_REF_K')
    ready = fixture(1, 1, (0, 0, 0, 0))
    alternate = fixture(1, 1, (0, 0, 1, 0))
    other = fixture(1, 1, (1, 1, 2, 1))
    absent = fixture(1, 0, (0, 0, 0, 0))
    none = fixture(0, 1, (0, 0, 0, 0))
    run_cases = [('primary', 0, True, ready, primary), ('primary-wrap', proofs.WRAP, True, ready, primary),
                 ('secondary', 0, True, alternate, secondary), ('secondary-wrap', proofs.WRAP, True, alternate, secondary),
                 ('opposite', 0, True, other, ()), ('fields-absent', 0, True, absent, ()),
                 ('record-absent', 0, True, none, ()), ('stream-disabled', 0, False, ready, primary)]
    runs = {}
    all_gates = tuple(sorted({m.relocated(slot) for slot in (0x39B404, 0x39B490, 0x39B5A4)}))
    hooks = [m.code(join, select) for join in sorted({join for join, _ in pointers.values()})]
    with m.observe(hooks):
        for name, start, enabled, record, selected in reversed(run_cases) if reverse else run_cases:
            for gate in all_gates:
                m.fixture(gate, bytes((enabled,)))
            guarded = b'\xA5' * 8 + record + b'\xA5' * 8
            m.uc.mem_write(GPS_OBJECT - 8, guarded)
            seen.clear()
            output = expected(record) if enabled else b''
            runs[name] = m.run(GPS_ENTRY, (0, GPS_OBJECT), start, output, budget=INSTRUCTION_BUDGET)
            proofs.require(tuple(seen) == selected and m.uc.mem_read(GPS_OBJECT - 8, len(guarded)) == guarded,
                           f'{name}: original field handoff or guarded input differs')
            tags = tuple(tag for tag in GPS_TAGS if b'[' + tag.encode() + b']' in output)
            proofs.require(tags == (selected if enabled else ()), f'{name}: output tag set differs')
            runs[name].update(selected=list(seen), tags=list(tags))
    return {'image_sha256': proofs.IMAGE_SHA256, 'linked_set_sha256': proofs.LINKED_SHA256,
            'xref_sha256': proofs.tags.XREF_SHA256, 'entry': hex(GPS_ENTRY), 'cases': runs,
            'stream_gates': [hex(gate - m.base) for gate in all_gates],
            'tags': {tag: [hex(load), hex(join), hex(pointers[tag][1] - m.base)]
                     for tag, (load, join) in GPS_TAGS.items()}}


def replay_recovery(tree: Path, reverse: bool) -> dict:
    m = proofs.TableReplay(tree)
    original = m.original
    context = xref.build_context(original)
    decoder = xref.FlowDecoder(original)
    first_end = context.boundaries[bisect.bisect_right(context.boundaries, 0x78F8BA)]
    flows = {FIRST: decoder.decode(FIRST, first_end, True),
             SECOND: decoder.decode(SECOND, context.boundaries[bisect.bisect_right(context.boundaries, SECOND)], True)}

    def pointer(owner, site):
        instruction = flows[owner].insns[site]
        operand = instruction.operands[1]
        proofs.require(instruction.insn_id == decoder.A.ARM_INS_LDR and operand[:3] == ('mem', 15, -1),
                       f'{site:#x}: source instruction is not an original relocated literal load')
        return m.relocated(((site + 4) & ~3) + operand[3])

    def literal(owner, site):
        return m.string(pointer(owner, site))

    def render(source, operands):
        fields = FORMAT.split(source)
        supplied = iter(operands)
        result = bytearray()
        for index, field in enumerate(fields):
            if index % 2 == 0:
                proofs.require(b'%' not in field and b'\\' not in field, 'unsupported stock format byte')
                result.extend(field)
            elif field == b'\\n':
                result.extend(b'\r\n')
            elif field == b'%%':
                result.extend(b'%')
            else:
                value = next(supplied)
                if field[-1:] == b'x':
                    width = int(field[1:-1] or b'8')
                    result.extend(f'{value & ((1 << (width * 4)) - 1):0{width}X}'.encode())
                elif field[-1:] == b'd':
                    result.extend(str(value).encode())
                elif field[-1:] == b's':
                    result.extend(m.string(value))
                elif field[-1:] == b'c':
                    result.append(value & 0xFF)
        proofs.require(next(supplied, None) is None, 'fixture supplied an unused format input')
        return bytes(result)

    prefix = m.literal(0x7871A0)
    gates = {m.relocated(0x789724), m.relocated(0x7A2CA4)}
    proofs.require(len(gates) == 1, 'original recovery output gate addresses differ')
    gate = gates.pop()
    error_table = m.relocated(0x7885C4) - m.base
    first_kind = m.word(error_table)
    first_label = m.relocated(error_table + 4)
    selectors_a = tuple(0x78F89E + 2 * value for value in original.read(0x78F89E, 5))
    selectors_b = tuple(0x7A2BAE + 2 * value for value in original.read(0x7A2BAE, 5))
    proofs.require(selectors_a == ENUM_A[:5] and selectors_b == tuple(site - 2 for site in ENUM_B[:5]),
                   'original enum jump tables differ')
    first_event = m.word(0x789730) - 0x6D
    restore_event = m.word(0x78973C) - 1
    observation = {}
    for owner, loads, join, register, names in [(FIRST, ENUM_A, 0x78F8BE, 0, NAMES),
                                                 (SECOND, ENUM_B, 0x7A2BD6, 1, NAMES),
                                                 (FIRST, RESTORE, 0x789F0A, 0, RESTORE_NAMES)]:
        for site, tag in zip(loads, names):
            va = pointer(owner, site)
            proofs.require(tag in m.strings.suffix_tags(va - m.base)
                           and any((int(row[0], 16), int(row[4], 16), int(row[5], 16)) == (site, va - m.base, owner)
                                   for row in m.sources[tag]['code_refs']), f'{tag}: E2742 source differs')
            observation[(join, register, va)] = tag

    def fmt(owner, site, *operands):
        return (prefix if owner == FIRST else b'') + render(literal(owner, site), operands)

    def record8(codes, nested):
        columns = b''.join(ring.packed(1, 0x7E, code) for code in codes)
        pair = ring.packed(0x2211, 0x31)
        record = ring.packed(first_kind, ARRAY, 1) if nested else ring.packed(first_kind) + pair + columns
        return record, pair + columns if nested else b''

    def oracle_a(codes):
        out = fmt(FIRST, 0x78945E, 0x11223344, 0x5601) + fmt(FIRST, 0x78946E, RECORD, 0x6702)
        out += fmt(FIRST, 0x78F80E) + fmt(FIRST, 0x78F820, first_label) + fmt(FIRST, 0x78F82E)
        out += fmt(FIRST, 0x78F838, 0x2211) + fmt(FIRST, 0x78F844, 0x31)
        for index, code in enumerate(codes):
            out += fmt(FIRST, 0x78F850, index) + literal(FIRST, 0x78F87C)
            out += render(literal(FIRST, 0x78F88C), (0x7E,)) + literal(FIRST, ENUM_A[min(code, 5)])
            out += literal(FIRST, 0x78F8C8)
        return out

    def oracle_b(codes):
        out = b'\r\n' + fmt(SECOND, 0x7A2AB0, 0x11223344, 0x5601) + fmt(SECOND, 0x7A2AC0, RECORD, 0x6702)
        out += fmt(SECOND, 0x7A2AE4) + fmt(SECOND, 0x7A2AF2, first_label) + fmt(SECOND, 0x7A2B02, 1)
        out += fmt(SECOND, 0x7A2B0E, 0) + fmt(SECOND, 0x7A2B1C, 0x2211) + fmt(SECOND, 0x7A2B28, 0x31)
        for index, code in enumerate(codes):
            out += fmt(SECOND, 0x7A2B36, index) + fmt(SECOND, 0x7A2B78) + fmt(SECOND, 0x7A2B90, 0x7E)
            out += fmt(SECOND, ENUM_B[min(code, 5)]) + fmt(SECOND, 0x7A2BDE)
        return out

    def summary(codes):
        out = fmt(FIRST, 0x78945E, 0x11223344, 0x5601) + fmt(FIRST, 0x78946E, RECORD, 0x6702)
        out += fmt(FIRST, 0x789E46) + fmt(FIRST, 0x789E58, first_label) + fmt(FIRST, 0x789E66, len(codes))
        for index, code in enumerate(codes):
            out += fmt(FIRST, 0x789E76, index) + literal(FIRST, 0x789E9E) + literal(FIRST, RESTORE[min(code, 3)])
            out += literal(FIRST, 0x789F0E)
        return out

    seen = []
    def sent(_cpu, site, _size, _data):
        pc = site - m.base
        register = 1 if pc == 0x7A2BD6 else 0
        seen.append((pc, m.reg(register), observation.get((pc, register, m.reg(register)))))

    m.uc.mem_write(CONTEXT, ring.packed(0, 0))
    cases = [('first-normal', FIRST, first_event, MIXED, 0, True), ('first-wrap', FIRST, first_event, MIXED, proofs.WRAP, True),
             ('first-unknown', FIRST, first_event, UNKNOWN, 0, True), ('first-off', FIRST, first_event, MIXED, 0, False),
             ('second-normal', SECOND, 0x29000002, MIXED, 0, True), ('second-wrap', SECOND, 0x29000002, MIXED, proofs.WRAP, True),
             ('second-unknown', SECOND, 0x29000002, UNKNOWN, 0, True), ('second-off', SECOND, 0x29000002, MIXED, 0, False),
             ('summary-normal', FIRST, restore_event, (0, 1, 2, 7), 0, True),
             ('summary-wrap', FIRST, restore_event, (0, 1, 2, 7), proofs.WRAP, True),
             ('summary-unknown', FIRST, restore_event, (2, 7), 0, True)]
    result = {}
    with m.observe([m.code(site, sent) for site in (0x78F8BE, 0x7A2BD6, 0x789F0A)]):
        for name, owner, event, codes, start, enabled in reversed(cases) if reverse else cases:
            if owner == FIRST:
                is_summary = event == restore_event
                record, array = ((ring.packed(first_kind, ARRAY, len(codes)), b''.join(ring.packed(1, code) for code in codes))
                                 if is_summary else record8(codes, False))
                args, stack = (CONTEXT, 0x11223344, event, RECORD), (0x6702, 0x5601)
                output = (summary(codes) if is_summary else oracle_a(codes)) if enabled else b''
                enum_sites, join = (RESTORE, 0x789F0A) if is_summary else (ENUM_A, 0x78F8BE)
            else:
                record, array = record8(codes, True)
                args, stack = (0x11223344, event, RECORD, 0x6702), (0x5601,)
                output = oracle_b(codes) if enabled else b''
                enum_sites, join = ENUM_B, 0x7A2BD6
            fill = b'\xA5' * 8
            m.uc.mem_write(RECORD - 8, fill + record + fill)
            m.uc.mem_write(ARRAY - 8, fill + array + fill)
            m.fixture(gate, bytes((enabled,)))
            seen.clear()
            m.reset_output(start)
            previous = ring.obj.RUN_BUDGET
            try:
                ring.obj.RUN_BUDGET = INSTRUCTION_BUDGET
                stop = m.run_profile(owner, 'args-zero', args=args, stack_args=stack)
            finally:
                ring.obj.RUN_BUDGET = previous
            proofs.require(stop == 'R', f'{name}: original output stopped at {stop}, PC {m.pc():#x}')
            result[name] = m.expect_output(start, output)
            expected = [(join, pointer(owner, enum_sites[min(code, len(enum_sites) - 1)])) for code in codes] if enabled else []
            proofs.require([(pc, va) for pc, va, _ in seen] == expected, f'{name}: original enum output disagrees')
            proofs.require(m.uc.mem_read(RECORD - 8, len(record) + 16) == fill + record + fill
                           and m.uc.mem_read(ARRAY - 8, len(array) + 16) == fill + array + fill,
                           f'{name}: caller changed guarded inputs')
            emitted = {tag for tag in (*NAMES, *RESTORE_NAMES) if b'[' + tag.encode() + b']' in output}
            proofs.require(emitted == {tag for _, _, tag in seen if tag is not None}, f'{name}: output tag set differs')
            result[name].update(event=hex(event), entry=hex(owner), codes=list(codes), tags=sorted(emitted),
                                witnesses=[[hex(pc), hex(va - m.base), tag] for pc, va, tag in seen])
    return {'image_sha256': proofs.IMAGE_SHA256, 'linked_set_sha256': proofs.LINKED_SHA256,
            'xref_sha256': proofs.tags.XREF_SHA256, 'cases': result,
            'tags': sorted((*NAMES, *RESTORE_NAMES)), 'gate': hex(gate - m.base),
            'mapped_kind': hex(first_kind), 'mapped_name': hex(first_label - m.base)}



def build(tree: Path, reverse: bool = False) -> dict:
    paths = (("gps", replay_gps), ("recovery", replay_recovery))
    groups = {name: replay(tree, reverse) for name, replay in (reversed(paths) if reverse else paths)}
    return {"schema": SCHEMA, "evidence": EVIDENCE, **groups}


def checked_ledger(path: Path) -> tuple[dict, bytes]:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    proofs.require(hashlib.sha256(raw).hexdigest() == LEDGER_SHA256, "E9822 ledger SHA-256 differs")
    data = json.loads(raw)
    proofs.require(data["schema"] == SCHEMA and data["evidence"] == EVIDENCE
                   and set(data["gps"]["tags"]) == set(GPS_TAGS)
                   and set(data["recovery"]["tags"]) == set(NAMES) | set(RESTORE_NAMES), "E9822 cohort differs")
    return data, raw


def plan(data: dict, directory: Path) -> dict:
    cohort = set(data["gps"]["tags"]) | set(data["recovery"]["tags"])
    seen, moves = set(), []
    for path in sorted(directory.glob("M*.json")):
        shard = json.loads(path.read_bytes())
        proofs.require(shard["image_sha256"] == proofs.IMAGE_SHA256, f"{path.name}: wrong image")
        for item in shard["tags"]:
            tag = item["tag"]
            if tag not in cohort:
                continue
            proofs.require(tag not in seen and shard["domain"] == "M9R", f"{tag}: unexpected shard ownership")
            seen.add(tag)
            if item["state"] == "SPEC_READY" and EVIDENCE in item["evidence"]:
                continue
            proofs.require(item["state"] == "LOCATED" and EVIDENCE not in item["evidence"], f"{tag}: unexpected prior grade")
            moves.append({"tag": tag, "prior": item["state"], "shard": shard["domain"]})
    proofs.require(seen == cohort, f"missing E9822 shard tags: {sorted(cohort - seen)}")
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
        proofs.require(proofs.serialize(observed) == raw, "original E9822 enum output differs from the ledger")
        tag_count = sum(len(data[group]["tags"]) for group in ("gps", "recovery"))
        case_count = sum(len(data[group]["cases"]) for group in ("gps", "recovery"))
        print(f"Verified {tag_count} original enum tags across {case_count} output cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
