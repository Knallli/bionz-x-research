#!/usr/bin/env python3
"""Verify E9821 original libmpr GPS field selection and diagnostic output."""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
from pathlib import Path
import struct

from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_diagnostic_contracts as ring
from tools.research import libmpr_residual_table_contracts as proofs

EVIDENCE = "E9821"
LEDGER = proofs.tags.MAP / "gps-output-contracts.json"
LEDGER_SHA256 = "4adf2261e0e42ad29394d18a2390847fa751ed99393fd08c5702071cf90da693"
ENTRY = 0x637940
OBJECT = ring.ARENA + 0x500
RECORD_SIZE = 0xC0
INSTRUCTION_BUDGET = 500_000
PRESENCE_AND_SELECTOR = ((0x19, 0x2C), (0x1A, 0x3C), (0x1E, 0x64), (0x1F, 0x68),
                         (0x21, 0x70), (0x22, 0x78), (0x23, 0x80))
TAGS = {
    'LATITUDE_REF_N': (0x6379B8, 0x6379BE), 'LATITUDE_REF_E': (0x637A24, 0x637A2A),
    'GPS_STATUS_A': (0x637B86, 0x637B90), 'GPS_MEASURE_MODE_2': (0x637BA8, 0x637BB2),
    'GPS_MEASURE_MODE_3': (0x637BAC, 0x637BB2), 'SPEED_REF_K': (0x637C7C, 0x637C88),
    'SPEED_REF_M': (0x637C84, 0x637C88), 'SPEED_REF_N': (0x637C86, 0x637C88),
    'TRACK_REF_T': (0x637CC4, 0x637CCA), 'IMG_DIRECTION_REF_T': (0x637D08, 0x637D0E),
}


def replay(tree: Path, reverse: bool = False) -> dict:
    m = proofs.TableReplay(tree)
    original = m.original
    context = xref.build_context(original)
    decoder = xref.FlowDecoder(original)
    flow = decoder.decode(ENTRY, context.boundaries[bisect.bisect_right(context.boundaries, ENTRY)], True)

    def pointer(site):
        instruction = flow.insns[site]
        operand = instruction.operands[1]
        proofs.require(instruction.insn_id == decoder.A.ARM_INS_LDR and operand[:3] == ('mem', 15, -1),
                       f'{site:#x}: source instruction is not an original relocated literal load')
        return m.relocated(((site + 4) & ~3) + operand[3])

    def text(site):
        return m.string(pointer(site))

    def line(site):
        return text(site) + b'\r\n'

    def field(word, offset):
        return struct.unpack_from('<I', word, offset)[0]

    def values(start, separators, word):
        output = str(struct.unpack_from('<H', word, start)[0]).encode()
        for count, separator in enumerate(separators, 1):
            value = struct.unpack_from('<H', word, start + 2 * count)[0]
            output += text(separator) + str(value).encode()
        return output + b'\r\n'

    def oracle(word):
        out = line(0x63794E) + text(0x637954) + f'{field(word, 0x14):08X}{field(word, 0x10):08X}'.encode() + b'\r\n'
        out += line(0x63796A) + text(0x637970) + line(0x63799E)
        lat = text(0x6379AE) + text(0x6379BC if field(word, 0x2C) else 0x6379B8)
        lon = text(0x637A1A) + text(0x637A28 if field(word, 0x3C) else 0x637A24)
        out += text(0x6379A4) + (lat + values(0x30, (0x6379C8, 0x6379D4, 0x6379E0, 0x6379EC, 0x6379F8), word)
                                 if word[0x19] else line(0x637A0A))
        out += text(0x637A10) + (lon + values(0x40, (0x637A36, 0x637A44, 0x637A52, 0x637A60, 0x637A6E), word)
                                 if word[0x1A] else line(0x637A82))
        out += text(0x637A88) + line(0x637AC2) + text(0x637AC8) + line(0x637B02) + text(0x637B08) + line(0x637B6C)
        out += text(0x637B72) + (text(0x637B7C) + line(0x637B8A if field(word, 0x64) else 0x637B86)
                                 if word[0x1E] else line(0x637B8E))
        out += text(0x637B94) + (text(0x637B9E) + line(0x637BAC if field(word, 0x68) else 0x637BA8)
                                 if word[0x1F] else line(0x637BB0))
        out += text(0x637BB6) + line(0x637C60)
        speed = field(word, 0x70)
        speed_site = (0x637C7C, 0x637C84, 0x637C86)[min(speed, 2)]
        out += text(0x637C66) + (text(0x637C72) + text(speed_site) + values(0x74, (0x637C94,), word)
                                 if word[0x21] else line(0x637CA8))
        out += text(0x637CAE) + (text(0x637CBA) + text(0x637CC8 if field(word, 0x78) else 0x637CC4)
                                 + values(0x7C, (0x637CD6,), word) if word[0x22] else line(0x637CEA))
        out += text(0x637CF0) + (text(0x637CFC) + text(0x637D0C if field(word, 0x80) else 0x637D08)
                                 + values(0x84, (0x637D1A,), word) if word[0x23] else line(0x637D2E))
        out += text(0x637D34) + line(0x637D4C) + text(0x637D52) + text(0x637D60)
        out += f'{struct.unpack_from("<H", word, 0x54)[0]:04d}'.encode() + text(0x637D70)
        out += f'{word[0x56]:02d}'.encode() + text(0x637D80) + f'{word[0x57]:02d}'.encode() + b'\r\n'
        return out

    def make_fields(present, selectors):
        word = bytearray(RECORD_SIZE)
        struct.pack_into('<II', word, 0x10, 0x9ABCDEF0, 0x12345678)
        struct.pack_into('<HBB', word, 0x54, 45, 6, 7)
        for flag, selector in PRESENCE_AND_SELECTOR:
            word[flag] = flag in present
            struct.pack_into('<I', word, selector, selectors.get(flag, 0))
        for index, offset in enumerate((0x30, 0x32, 0x34, 0x36, 0x38, 0x3A, 0x40, 0x42, 0x44, 0x46, 0x48,
                                        0x4A, 0x74, 0x76, 0x7C, 0x7E, 0x84, 0x86), 1):
            struct.pack_into('<H', word, offset, index * 19)
        return word

    literal_pointers = {}
    for tag, (load, join) in TAGS.items():
        va = pointer(load)
        proofs.require(tag in m.strings.suffix_tags(va - m.base)
                       and any((int(row[0], 16), int(row[4], 16), int(row[5], 16)) == (load, va - m.base, ENTRY)
                               for row in m.sources[tag]['code_refs']), f'{tag}: E2742 source differs')
        literal_pointers[tag] = (join, va)

    event = []

    def sent(_cpu, address, _length, _data):
        here = (address - m.base, m.reg(0))
        event.extend(tag for tag, pair in literal_pointers.items() if pair == here)

    flags = tuple(flag for flag, _selector in PRESENCE_AND_SELECTOR)
    enabled_raw = make_fields(flags, {})
    opposite = make_fields(flags, {flag: index for index, flag in enumerate(flags, 1)})
    mode3 = make_fields(flags, {0x1F: 1})
    absent = make_fields([], {flag: 1 for flag in flags})
    expected_first = [tag for tag in TAGS if tag not in ('GPS_MEASURE_MODE_3', 'SPEED_REF_M', 'SPEED_REF_N')]
    expected_other = [tag if tag != 'GPS_MEASURE_MODE_2' else 'GPS_MEASURE_MODE_3' for tag in expected_first]
    speed_m = make_fields(flags, {0x21: 1})
    expected_speed_m = [tag if tag != 'SPEED_REF_K' else 'SPEED_REF_M' for tag in expected_first]
    needed = [('enabled', 0, True, enabled_raw, expected_first), ('enabled-wrap', proofs.WRAP, True, enabled_raw, expected_first),
              ('mode3', 0, True, mode3, expected_other), ('mode3-wrap', proofs.WRAP, True, mode3, expected_other),
              ('speed-m', 0, True, speed_m, expected_speed_m), ('speed-m-wrap', proofs.WRAP, True, speed_m, expected_speed_m),
              ('opposite', 0, True, opposite, ['GPS_MEASURE_MODE_3', 'SPEED_REF_N']),
              ('opposite-wrap', proofs.WRAP, True, opposite, ['GPS_MEASURE_MODE_3', 'SPEED_REF_N']),
              ('fields-absent', 0, True, absent, []),
              ('output-disabled', 0, False, enabled_raw, [])]
    result = {}
    with m.observe([m.code(join, sent) for join in sorted({join for join, _ in literal_pointers.values()})]):
        for name, start, enable, word, expected_tags in reversed(needed) if reverse else needed:
            memory = b'\xA5' * 8 + word + b'\xA5' * 8
            m.uc.mem_write(OBJECT - 8, memory)
            m.context_gate(0x638338, enable)
            event.clear()
            output = oracle(word) if enable else b''
            result[name] = m.run(ENTRY, (OBJECT,), start, output, budget=INSTRUCTION_BUDGET)
            expected_witnesses = expected_tags if enable else expected_first
            proofs.require(event == expected_witnesses and m.uc.mem_read(OBJECT - 8, len(memory)) == memory,
                           f'{name}: original field selection or input guard differs {event}')
            emitted_tags = [tag for tag in TAGS if b'[' + tag.encode() + b']' in output]
            proofs.require(set(emitted_tags) == set(expected_tags), f'{name}: emitted tag set differs')
            result[name]['tags'] = emitted_tags
            result[name]['selected'] = list(event)
    return {'image_sha256': proofs.IMAGE_SHA256, 'linked_set_sha256': proofs.LINKED_SHA256,
            'xref_sha256': proofs.tags.XREF_SHA256, 'entry': hex(ENTRY), 'cases': result,
            'tags': {tag: [hex(load), hex(join), hex(literal_pointers[tag][1] - m.base)]
                     for tag, (load, join) in TAGS.items()}}



def checked_ledger(path: Path) -> tuple[dict, bytes]:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    proofs.require(hashlib.sha256(raw).hexdigest() == LEDGER_SHA256, "E9821 ledger SHA-256 differs")
    data = json.loads(raw)
    proofs.require(data["image_sha256"] == proofs.IMAGE_SHA256 and data["entry"] == hex(ENTRY)
                   and set(data["tags"]) == set(TAGS) and len(data["cases"]) == 10,
                   "E9821 source, entry or cohort differs")
    return data, raw


def plan(data: dict, directory: Path) -> dict:
    cohort = set(data["tags"])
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
            proofs.require(item["state"] == "LOCATED" and EVIDENCE not in item["evidence"],
                           f"{tag}: unexpected prior grade")
            moves.append({"tag": tag, "prior": item["state"], "shard": shard["domain"]})
    proofs.require(seen == cohort, f"missing E9821 shard tags: {sorted(cohort - seen)}")
    return {"evidence": EVIDENCE, "moves": moves}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("verify", "plan"))
    parser.add_argument("--tree", type=Path, default=proofs.tags.DEV)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--shards", type=Path, default=proofs.tags.MAP / "shards")
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    known, raw = checked_ledger(args.ledger)
    if args.command == "plan":
        print(json.dumps(plan(known, args.shards), indent=2))
    else:
        observed = replay(args.tree, args.reverse)
        checked = (json.dumps(observed, indent=2, sort_keys=True) + "\n").encode("utf-8")
        proofs.require(checked == raw, "original E9821 GPS outputs differ from the ledger")
        print(f"Verified {len(known['tags'])} original GPS tags across {len(known['cases'])} cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
