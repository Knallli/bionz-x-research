#!/usr/bin/env python3
"""Verify E9817 original libmpr selector stores and copied diagnostic output."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from tools.research import libmpr_diagnostic_contracts as ring
from tools.research import libmpr_residual_table_contracts as proofs

EVIDENCE = "E9817"
SCHEMA = "libmpr-selection-output-v1"
LEDGER = proofs.tags.MAP / "selection-output-contracts.json"
LEDGER_SHA256 = "3572a15a823700228d4373e273203b8a1e3228073d86e070a0f87015889274c7"
SELECTOR = 0x786A14
SLICES = {2: (0x767344, 0x76734C, 0x767352, 0x76733A),
          6: (0x79C13C, 0x79C144, 0x79C14A, 0x79C132)}
TBB = (0x786A68, 0x786A6C, 0x786A76, 0x786A86, 0x786A7A, 0x786A86, 0x786A7E, 0x786A82)
TYPE2_LITERALS = {2: (0x786ACC, 0x786A68), 4: (0x786AD8, 0x786A76), 6: (0x786ADC, 0x786A7A),
                  8: (0x786AE0, 0x786A7E), 9: (0x786AE4, 0x786A82)}
OWNER = ring.ARENA + 0x500
SETTINGS = ring.ARENA + 0x600
OBJECT = ring.ARENA + 0x700
FILL = b'\xA5'
COHORT = {'AVIMMGR', 'BGMMMGR', 'FLASH', 'NAND', 'SSD', 'USB'}

PLT = 0x192410
EMIT = 0x3307D8
ARGV = ring.ARENA + 0x500
FLAG = ring.ARENA + 0x560
ROW = ring.ARENA + 0x600
USAGE_SOURCES = {
    # tag: original caller, load, copy, length, argc for usage, negative literal slot
    'LENGTH': (0x337C30, 0x337C40, 0x337C42, 0x22, 4, 0x337D38),
    'WP': (0x337AC4, 0x337AD4, 0x337AD6, 0x1F, 4, 0x337B6C),
    'cnt': (0x332454, 0x332468, 0x33246A, 0x28, 0, 0x332498),
    'loopcount': (0x337FCC, 0x337FE0, 0x337FE4, 0x25, 3, 0x3380D0),
    'size': (0x338208, 0x338218, 0x33821A, 0x24, 2, 0x3382D4),
}


def expected_selection(kind: int, code: int, variant: int) -> tuple[int, int]:
    if kind == 2:
        if code == 3:
            return (0x786AD0, 0x786A70) if variant == 1 else (0x786AD4, 0x786A72)
        return TYPE2_LITERALS.get(code, (0x786AE8, 0x786A86))
    if kind == 6:
        return 0x786AF0, 0x786A96
    return 0x786AF8, 0x786AA4


def checked_source(machine: proofs.TableReplay, tag: str, load: int, pointer: int) -> None:
    proofs.require(tag in machine.strings.suffix_tags(pointer - machine.base), f'{tag}: source tag differs')
    proofs.require(any(int(r[0], 16) == load and int(r[4], 16) == pointer - machine.base and int(r[5], 16) == SELECTOR
                       for r in machine.sources[tag].get('code_refs', [])), f'{tag}: E2742 selector load differs')


def replay_selector(tree: Path, reverse: bool) -> dict:
    m = proofs.TableReplay(tree)
    tbb = tuple(0x786A60 + byte * 2 for byte in m.original.read(0x786A60, 8))
    proofs.require(tbb == TBB, 'original TBB target table differs')
    common = m.relocated(0x786AAC)
    word = m.relocated(0x786AB8)
    clauses = [(m.relocated(slot), count) for slot, count in [(0x786AB0, 5), (0x786AB4, 5), (0x786ABC, 1)]]
    cases = [(2, index, 1, False) for index in range(10)]
    cases.extend([(2, 3, 0, False), (2, 0xFFFFFFFF, 1, False), (6, 0, 1, False),
                  (6, 8, 1, False), (2, 9, 1, True), (6, 0, 1, True)])
    rows = []
    accepted = set()
    for kind, code, variant, already_present in reversed(cases) if reverse else cases:
        start, call, stop, presence_check = SLICES[kind]
        slot, use = expected_selection(kind, code, variant)
        pointer = m.relocated(slot)
        tag_set = m.strings.suffix_tags(pointer - m.base) & COHORT
        m.uc.mem_write(OWNER - 4, FILL * 32)
        m.uc.mem_write(OWNER + 12, ring.packed(OBJECT if already_present else 0))
        owner_baseline = bytes(m.uc.mem_read(OWNER - 4, 32))
        m.uc.mem_write(SETTINGS, ring.packed(0, code, variant))
        m.uc.mem_write(OBJECT - 4, FILL * 16)
        saved = {'r4': OWNER, 'r5': SETTINGS, 'r11': code}
        global_baseline = []
        for address, count in clauses:
            fill = FILL * (count * 4 + 8)
            m.fixture(address - 4, fill)
            global_baseline.append(fill)
        hits, loads, links, source_hits, completed = [], [], [], [], []

        def transfer(cpu, address, _length, _data):
            hits.append((address - m.base, m.reg(0), m.reg(1), m.reg(2), m.reg(3)))
            if address == m.base + SELECTOR:
                links.append(cpu.reg_read(m.arm.UC_ARM_REG_LR) - m.base)

        def selected(_cpu, _address, _length, _data):
            source_hits.append((m.reg(0), m.reg(3)))

        def loaded(_cpu, address, _length, _data):
            loads.append(address - m.base)

        def finish(cpu, _address, _length, _data):
            completed.append((bytes(m.uc.mem_read(OBJECT - 4, 16)), bytes(m.uc.mem_read(OWNER - 4, 32)),
                              [bytes(m.uc.mem_read(address - 4, count * 4 + 8)) for address, count in clauses]))
            m.stop_reason = 'original-owner-published'
            cpu.emu_stop()

        begin, r0 = (presence_check, OWNER if kind == 6 else OBJECT) if already_present else (start, OBJECT)
        hooks = [m.code(call, transfer), m.code(SELECTOR, transfer), m.code(use, loaded),
                 m.code(0x786AA0, selected), m.code(stop, finish)]
        with m.observe(hooks):
            status = m.run_profile(begin, 'args-zero', args=(r0,), saved_inputs=saved)
        proofs.require(status == 'original-owner-published' and len(completed) == 1, f'caller branch stopped at {status}')
        object_data, owner_data, globals_data = completed[0]
        if already_present:
            proofs.require(not hits and not loads and not source_hits, 'existing object unexpectedly reselected')
            proofs.require(object_data == FILL * 16 and owner_data == owner_baseline
                           and globals_data == global_baseline, 'existing-object gate changed memory')
        else:
            original_bindings = (OBJECT, kind, code, variant)
            proofs.require(hits == [(call, *original_bindings), (SELECTOR, *original_bindings)]
                           and links == [(call + 4) | 1] and loads == [use] and source_hits == [(OBJECT, pointer)],
                           'actual caller arguments or original choice differs')
            proofs.require(object_data == FILL * 4 + ring.packed(common, pointer) + FILL * 4,
                           'exact object pair or guards differ')
            proofs.require(owner_data == owner_baseline[:16] + ring.packed(OBJECT) + owner_baseline[20:],
                           'owner published unexpected object pointer or changed surrounding fields')
            for (address, count), observed in zip(clauses, globals_data, strict=True):
                proofs.require(observed == FILL * 4 + ring.packed(*([word] * count)) + FILL * 4,
                               f'original callback reset disagrees at {address:#x}')
            for tag in tag_set:
                # IT-block loads exist beyond the E2742 code-ref approach. Admission still
                # requires a simple exact load witness for at least one path to each tag.
                if any(int(r[0], 16) == use for r in m.sources[tag].get('code_refs', [])):
                    checked_source(m, tag, use, pointer)
                    accepted.add(tag)
        rows.append({'kind': kind, 'code': code, 'variant': variant, 'existing': already_present,
                     'entry': hex(begin), 'call': hex(call), 'stop': hex(stop), 'target': None if already_present else hex(pointer - m.base),
                     'literal': None if already_present else hex(slot), 'load': None if already_present else hex(use),
                     'observed_tags': [] if already_present else sorted(tag_set)})
    proofs.require(accepted == COHORT, 'one or more cohort tags lacks source corroboration')

    # An unrecognized type does not select a tagged object field in the original direct ABI.
    notes = []
    for kind in (0, 0xFFFFFFFF):
        m.uc.mem_write(OBJECT - 4, FILL * 16)
        result = m.run_profile(SELECTOR, 'args-zero', args=(OBJECT, kind, 2, 1))
        alternate = m.relocated(0x786AF8)
        proofs.require(result == 'R' and m.uc.mem_read(OBJECT - 4, 16) == FILL * 4 + ring.packed(common, alternate) + FILL * 4,
                       'original unsupported type fallback field differs')
        notes.append({'kind': kind, 'target': hex(alternate - m.base)})
    return {'selector': hex(SELECTOR), 'tags': sorted(accepted),
            'record': [hex(common - m.base), 'selected'], 'callback_word': hex(word - m.base),
            'callbacks': [[hex(address - m.base), count] for address, count in clauses],
            'rows': sorted(rows, key=lambda row: (row['kind'], row['code'], row['variant'], row['existing'])),
            'direct_fallbacks': notes}


def replay_usage(tree: Path, reverse: bool) -> dict:
    m = proofs.TableReplay(tree)
    plt = m.base + PLT
    slot = m.image.plt_slots[plt]
    provider = m.image.word(slot)
    module = m.image.module_of(provider & ~1)
    proofs.require(m.image.places[slot]['symbol'] == 'memcpy' and module.soname == 'libc.so.6'
                   and m.image.executable(provider & ~1), 'the real memcpy provider differs')
    m.uc.mem_write(ROW, ring.packed(0))
    m.uc.mem_write(FLAG, b'!\0')
    m.uc.mem_write(ARGV, ring.packed(proofs.DATA, FLAG, FLAG, FLAG, 0))
    index, table = m.relocated(0x337D30), m.relocated(0x337D34)
    prefix = m.literal(0x3307EC)
    rows = {}
    for tag in reversed(sorted(USAGE_SOURCES)) if reverse else sorted(USAGE_SOURCES):
        entry, load, call, length, argc, negative_slot = USAGE_SOURCES[tag]
        ref = next(r for r in m.sources[tag]['code_refs'] if int(r[0], 16) == load and int(r[5], 16) == entry)
        ptr = m.base + int(ref[4], 16)
        copied = bytes(m.uc.mem_read(ptr, length))
        token = b'[' + tag.encode('ascii') + b']'
        proofs.require(token in copied and b'\0' in copied and token in copied.split(b'\0', 1)[0],
                       f'{tag}: source is not fully within emitted copy')
        text = copied.split(b'\0', 1)[0]
        destination, observed, guards, returns, passed = [], [], [], [], []
        return_site = call + 4

        def guarded_edges(target, sp):
            low = bytes(m.uc.mem_read(target - 4, 4)) if target - 4 >= sp else None
            return low, bytes(m.uc.mem_read(target + length, 4))

        def actual_copy(cpu, _address, _size, _data):
            target = m.reg(0)
            if cpu.reg_read(m.arm.UC_ARM_REG_LR) != ((m.base + return_site) | 1):
                return
            observed.append((m.reg(1), m.reg(2)))
            destination.append(target)
            guards.append(guarded_edges(target, cpu.reg_read(m.arm.UC_ARM_REG_SP)))

        def returned(cpu, _address, _size, _data):
            target = destination[0]
            returns.append((m.reg(0), bytes(m.uc.mem_read(target, length)),
                            guarded_edges(target, cpu.reg_read(m.arm.UC_ARM_REG_SP))))

        def emitted(_cpu, _address, _size, _data):
            passed.append(m.reg(0))

        hooks = [(m.unicorn.UC_HOOK_CODE, actual_copy, provider & ~1, provider & ~1),
                 m.code(return_site, returned), m.code(EMIT, emitted)]
        cases = [('usage', argc, True, 0), ('wrapped', argc, True, proofs.WRAP),
                 ('rejected', 3 if tag == 'cnt' else argc, False, 0)]
        receipts = {}
        with m.observe(hooks):
            for name, count, admitted, start in reversed(cases) if reverse else cases:
                m.fixture(index, ring.packed(0))
                m.fixture(table, ring.packed(ROW if admitted else 0))
                destination.clear()
                observed.clear()
                guards.clear()
                returns.clear()
                passed.clear()
                negative = m.relocated(negative_slot)
                wanted = b'\r\n' + prefix + text + b'\r\n' if admitted else prefix + m.string(negative) + b'\r\n'
                if tag == 'cnt' and not admitted:
                    wanted += b'\r\n'
                receipts[name] = m.run(entry, (count, ARGV), start, wanted, return_value=0)
                proofs.require(len(destination) == 1 and observed == [(ptr, length)]
                               and returns == [(destination[0], copied, guards[0])],
                               f'{tag}: original memcpy result, exact source or edge guards differ')
                proofs.require(passed == [destination[0] if admitted else negative],
                               f'{tag}: expected original copied buffer or separate rejection text was not emitted')
                proofs.require((token in wanted) == admitted, f'{tag}: control and output tokens not distinct')
                receipts[name]['argc'] = count
                receipts[name]['row_present'] = admitted
                receipts[name]['guarded_before_copy'] = guards[0][0] is not None
        rows[tag] = {'entry': hex(entry), 'load': hex(load), 'call': hex(call), 'source': hex(ptr - m.base),
                     'copied_size': length, 'copied_sha256': hashlib.sha256(copied).hexdigest(),
                     'output': receipts}
    return {'provider': {'module': module.soname, 'sha256': module.sha256, 'entry': hex(provider)},
            'rows': rows}



def build(tree: Path, reverse: bool = False) -> dict:
    paths = (("selector", replay_selector), ("usage", replay_usage))
    families = {name: replay(tree, reverse) for name, replay in (reversed(paths) if reverse else paths)}
    return {"evidence": EVIDENCE, "schema": SCHEMA, "image_sha256": proofs.IMAGE_SHA256,
            "linked_set_sha256": proofs.LINKED_SHA256, "xref_sha256": proofs.tags.XREF_SHA256,
            **families}


def read_ledger(path: Path) -> tuple[dict, bytes]:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    proofs.require(hashlib.sha256(raw).hexdigest() == LEDGER_SHA256, "E9817 ledger SHA-256 differs")
    data = json.loads(raw)
    proofs.require(data["evidence"] == EVIDENCE and data["schema"] == SCHEMA
                   and set(data["selector"]["tags"]) == COHORT and set(data["usage"]["rows"]) == set(USAGE_SOURCES),
                   "E9817 ledger cohort or schema differs")
    return data, raw


def plan(data: dict, directory: Path) -> dict:
    cohort = set(data["selector"]["tags"]) | set(data["usage"]["rows"])
    seen, moves = set(), []
    for path in sorted(directory.glob("M*.json")):
        shard = json.loads(path.read_bytes())
        proofs.require(shard["image_sha256"] == proofs.IMAGE_SHA256, f"{path.name}: wrong image")
        for item in shard["tags"]:
            tag = item["tag"]
            if tag not in cohort:
                continue
            proofs.require(tag not in seen, f"{tag}: duplicate shard entry")
            seen.add(tag)
            if item["state"] == "SPEC_READY" and EVIDENCE in item["evidence"]:
                continue
            expected_owner = "M1A" if tag == "FLASH" else "M9R"
            proofs.require(item["state"] == "LOCATED" and EVIDENCE not in item["evidence"]
                           and shard["domain"] == expected_owner, f"{tag}: unexpected shard state or owner")
            moves.append({"tag": tag, "shard": shard["domain"], "prior": item["state"]})
    proofs.require(seen == cohort, f"missing E9817 shard tags: {sorted(cohort - seen)}")
    return {"evidence": EVIDENCE, "moves": moves, "shards": dict(Counter(row["shard"] for row in moves))}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("verify", "plan"))
    parser.add_argument("--tree", type=Path, default=proofs.tags.DEV)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--shards", type=Path, default=proofs.tags.MAP / "shards")
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    checked, raw = read_ledger(args.ledger)
    if args.command == "plan":
        print(json.dumps(plan(checked, args.shards), indent=2))
    else:
        replayed = build(args.tree, args.reverse)
        proofs.require(proofs.serialize(replayed) == raw, "original E9817 selector or usage output differs")
        selector_cases = len(replayed["selector"]["rows"]) + len(replayed["selector"]["direct_fallbacks"])
        output_cases = sum(len(row["output"]) for row in replayed["usage"]["rows"].values())
        print(f"Verified {len(COHORT) + len(USAGE_SOURCES)} original tags across {selector_cases + output_cases} cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
