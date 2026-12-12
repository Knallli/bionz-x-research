#!/usr/bin/env python3
"""Run pinned stock AVC descriptor assembly in a declared guest memory fixture."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path
from struct import pack

import json
from tools.research import libmpr_mp4_writers as w
from tools.research import cpmap_shards
from tools.research import libmpr_process_scope as scope
from tools.research import libmpr_object_replay as ob
from src.a6400.execution.guest_kuser import extract_kuser_template

EVIDENCE = "E9826"
LEDGER = scope.MAP / "avc-entry-producer-contracts.json"
LEDGER_SHA256 = "30a791a39a52b6f712b3a6a0e0e61b142b77afc2fb2a0a36a99ffcfe54a6bc94"
IMAGE_SHA256 = "40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12"
TEMPLATE_SHA256 = "f9e6a6128970c915c1b372dbeb16ebed77e032b9be042e21f1540c466d5f4297"
HEAP = 0x09000000
HEAP_SIZE = 0x20000
KUSER = 0xFFFF0F60
KERNEL = '12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707'


class SeededMachine(w.Machine):
    """Use a fixed guest-memory libc arena and the original allocation code."""

    def __init__(self, tree: Path, base: int) -> None:
        super().__init__(tree, base)
        w.require(sha256(self.image.target.data).hexdigest() == IMAGE_SHA256, "The original libmpr input differs")
        self.uc.mem_map(HEAP, HEAP_SIZE, self.unicorn.UC_PROT_READ | self.unicorn.UC_PROT_WRITE)
        template = extract_kuser_template(tree / 'nflasha3_unpacked/vmlinux.bin', KERNEL)
        w.require(sha256(template).hexdigest() == TEMPLATE_SHA256, "The original helper template differs")
        self.uc.mem_write(KUSER, template)
        self.put(0xFFFF0FF0, ob.TLS_LOW)
        self.libc_base = self.libc.base
        self.arena = self.libc_base + 0xF7230
        self.call_absolute(self.libc_base + 0x57B58, (self.arena,))
        w.require(self.word(self.arena + 0x30) == self.arena + 0x30, "Original libc arena top pointer differs")
        w.require(self.word(self.arena + 0x38) == self.arena + 0x30, "Original libc arena initial bin differs")
        malloc_tp_slot_ptr = 0x5B3E8 + self.word(self.libc_base + 0x5B614)
        tls_slot = self.word(self.libc_base + malloc_tp_slot_ptr)
        w.require(0 < tls_slot < ob.TLS_SIZE, "Original TLS cell is out of bounds")
        self.put(self.libc_base + 0xF646C, 0)  # initialized libc's __malloc_hook
        self.put(ob.TLS_LOW + tls_slot, self.arena)
        self.put(self.arena + 0x30, HEAP)
        self.put(self.arena + 0x444, HEAP_SIZE, HEAP_SIZE)
        self.put(HEAP, 0, HEAP_SIZE | 1)

    def refuse_helper(self, cpu, pc, _width, _data):
        if not 0xFFFF0FA0 <= pc < 0xFFFF0FE0:
            self.stop_reason = 'unexpected kernel-helper entry'
            cpu.emu_stop()

    def call_absolute(self, address, args):
        self.trace.clear()
        self.stop_reason = None
        cpu, arm = self.uc, self.arm
        for i, value in enumerate(args + (0,) * (4 - len(args))):
            cpu.reg_write(getattr(arm, f'UC_ARM_REG_R{i}'), value)
        for name, value in ob.MARKERS.items():
            cpu.reg_write(getattr(arm, f'UC_ARM_REG_{name.upper()}'), value)
        cpu.reg_write(arm.UC_ARM_REG_SP, ob.STACK_INIT)
        cpu.reg_write(arm.UC_ARM_REG_LR, ob.SENTINEL | 1)
        cpu.reg_write(arm.UC_ARM_REG_CPSR, self.cpsr0)
        try:
            cpu.emu_start(address | 1, ob.SENTINEL, count=90000)
        except self.unicorn.UcError as error:
            raise RuntimeError(f'{address:#x}: {self.stop_reason} at {list(map(hex, self.trace[-18:]))}') from error
        w.require(not self.stop_reason and cpu.reg_read(arm.UC_ARM_REG_PC) == ob.SENTINEL, "Original producer stopped before its return")
        w.require(cpu.reg_read(arm.UC_ARM_REG_SP) == ob.STACK_INIT, "Original producer changed its caller stack")
        w.require(
            all(cpu.reg_read(getattr(arm, f'UC_ARM_REG_{name.upper()}')) == value for name, value in ob.MARKERS.items()),
            "Original callee-saved registers differ")
        self.dirty.clear()  # The fixture intentionally keeps producer state for the next call.
        return cpu.reg_read(arm.UC_ARM_REG_R0)

    def call(self, entry, args):
        return self.call_absolute(self.base + entry, args)


def parameter_sets(units: tuple[bytes, ...]) -> bytes:
    return b"".join(pack(">H", len(unit)) + unit for unit in units)


def expected_entry(machine, width, height, config, sps, pps):
    child = w.box(b'avcC', bytes((1, *config[:3], 0xFC | config[3], 0xE0 | len(sps)))
                  + parameter_sets(sps) + bytes((len(pps),)) + parameter_sets(pps))
    # Read the original read-only literal locally. The ledger contains only output digests.
    source = machine.word(machine.base + 0x870AE4)
    w.require(source == machine.base + 0xB1CC64, "The original compressor-name pointer differs")
    text = machine.read(source, 11)
    w.require(text[10] == 0 and 0 not in text[:10], "The original compressor-name terminator differs")
    name = bytes((10,)) + text[:10] + bytes(21)
    body = bytes(16) + pack('>HHII4xH', width, height, 0x480000, 0x480000, 1)
    body += name + pack('>HH', 24, 0xFFFF)
    entry = w.box(b'avc1', bytes(6) + pack('>H', 1) + body + child)
    return w.box(b'stsd', pack('>II', 0, 1) + entry)


def update_existing_config(m, length_size_minus_one):
    entry, _ = w.visual(m, 1620, 1080, w.avcc(m, (b'\x67\x42\0\x1f',), (b'\x68\xce\x06\xe2',)))
    config = m.reserve(4)
    new = bytes((0x4D, 0xD0, 0x33, length_size_minus_one))
    m.uc.mem_write(config, new)
    child = m.word(entry + 0x2C)
    before = m.read(child, 0x1C)
    result = m.call(0x870C14, (entry, config))
    if length_size_minus_one == 2 or length_size_minus_one > 3:
        w.require(result == 6 and m.read(child, 0x1C) == before, "Invalid length-size selector changed the original AVC child")
    else:
        w.require(
            result == 0 and m.read(child, 0x1C) == before[:9] + new[:3] + before[12:13] + new[3:] + before[14:],
            "Original AVC configuration update differs")
    w.require(m.word(entry + 0x2C) == child, "Original AVC configuration pointer changed")
    w.require(0x861570 not in m.trace, "Existing AVC configuration unexpectedly allocated")
    return {'size_selector': length_size_minus_one, 'status': result, 'instructions': len(m.trace),
            'child_sha256': sha256(m.read(child, 0x1C)).hexdigest()}


def geometry_call(m, width, height, *, missing_input=None):
    track = m.reserve(0x2D8)
    data_reference = m.reserve(0x20)
    visual_input = m.reserve(0x14)
    out = m.reserve(4)
    handler = 0x736F756E if missing_input == 'video-handler' else 0x76696465
    m.put(track + 0xD8, handler)
    node = track + 0x1A8
    m.put(node, 16, 0x73747364)
    m.put(data_reference + 0x10, 1)
    reference = 0 if missing_input == 'data-reference' else data_reference
    m.uc.mem_write(visual_input, pack('<IIHHII', 0x61766331, reference, width, height, 0x480000, 0x480000))
    status = m.call(0x8582A0, (0 if missing_input == 'track' else track, visual_input, out))
    if missing_input:
        w.require(status == {'track': 4, 'video-handler': 0x100F, 'data-reference': 0x1006}[missing_input], "Original geometry error status differs")
        w.require(m.word(out) == 0 and m.word(node + 0xC) == 0 and m.word(node + 0x10) == 0, "Rejected geometry wrote the entry or link")
        w.require(0x861570 not in m.trace, "Rejected geometry unexpectedly allocated")
        return {'input': missing_input, 'status': status, 'instructions': len(m.trace)}
    w.require(status == 0, "Original geometry producer failed")
    entry = m.word(out)
    w.require(m.word(node + 0xC) == 1 and m.word(node + 0x10) == m.word(track + 0x2A0) == entry, "Original geometry entry was not linked")
    w.require(m.read(m.word(entry + 0x24) + 0x10, 4) == pack('<HH', width, height), "Original visual entry dimensions differ")
    w.require(m.word(entry + 0x2C) == 0, "New visual entry already contains an AVC child")
    w.require(0x870A74 in m.trace and 0x870940 in m.trace and m.trace.count(0x861570) == 2, "Original geometry call path or allocation count differs")
    return node, entry


def receipt(m):
    return {'instructions': len(m.trace), 'atomic_calls': m.trace.count(0xFFFF0FC0),
            'barrier_calls': m.trace.count(0xFFFF0FA0), 'allocator_calls': m.trace.count(0x861570)}


def build(m, width, height, config, sps, pps):
    node, entry = geometry_call(m, width, height)
    stages = {'geometry': receipt(m), 'appends': []}

    config_address = m.reserve(4)
    m.uc.mem_write(config_address, bytes(config))
    w.require(m.call(0x870C14, (entry, config_address)) == 0, "Original AVC child allocation failed")
    child = m.word(entry + 0x2C)
    w.require(m.word(child + 4) == 0x61766343 and m.read(child + 9, 3) == bytes(config[:3]), "Original AVC header differs")
    w.require(m.read(child + 0xD, 1) == bytes(config[3:]), "Original length-size selector differs")
    w.require(m.read(child + 0x0F, 1) == b'\x00' and m.read(child + 0x14, 1) == b'\x00', "Original AVC count bytes are not zero")
    w.require(m.word(m.word(child + 0x10) + 4) == 0 and m.word(m.word(child + 0x18) + 4) == 0, "New AVC list is not empty")
    stages['config'] = receipt(m)

    for fn, sets in ((0x870CD8, sps), (0x870D68, pps)):
        for payload in sets:
            source = m.reserve(max(len(payload), 1))
            if payload:
                m.uc.mem_write(source, payload)
            w.require(m.call(fn, (entry, len(payload), source)) == 0, "Original parameter-set append failed")
            m.uc.mem_write(source, b'\xDD' * len(payload))  # Verify the original append owns the payload copy.
            stages['appends'].append({'entry': fn, 'length': len(payload), **receipt(m)})
    w.require(m.read(child + 0xF, 1) == bytes((len(sps),)), "Original SPS count byte differs")
    w.require(m.read(child + 0x14, 1) == bytes((len(pps),)), "Original PPS count byte differs")
    w.require(m.word(m.word(child + 0x10) + 4) == len(sps) and m.word(m.word(child + 0x18) + 4) == len(pps), "Original parameter set list sizes differ")
    expected = expected_entry(m, width, height, config, sps, pps)
    m.call(0x85B4AC, (node, 0, m.word(node + 0xC)))
    w.require(m.trace.count(0x85B436) == 1 and m.trace.count(0x85906C) == len(sps) + len(pps), "Original sizing traversal differs")
    w.require(m.word(node) == len(expected), "Original stsd size differs")
    w.require(m.word(entry) == len(expected) - 16, "Original visual entry size differs")
    w.require(m.word(child) == len(expected) - 16 - 86, "Original AVC child size differs")
    stages['size'] = receipt(m)
    m.put(m.context + 0x50, 3)
    m.uc.mem_write(m.buffer, b'\xa7' * 0x1000)
    m.call(0x86F36C, (node, 0, 1, m.context))
    actual = m.read(m.buffer, m.word(m.stream + 0x20))
    if actual != expected:
        raise ValueError('The original stsd byte oracle differs')
    w.require(m.read(m.buffer, 0x1000) == expected + b'\xa7' * (0x1000 - len(expected)), "Original stsd write changed the guard")
    stages['write'] = receipt(m)
    return {'size': len(actual), 'sha256': sha256(actual).hexdigest(), 'width': width, 'height': height,
            'config': config, 'stages': stages}


def append_limits(m):
    entry, _ = w.visual(m, 1620, 1080)
    storage = m.reserve(16)
    results = []
    for fn in (0x870CD8, 0x870D68):
        status = m.call(fn, (entry, 4, storage))
        w.require(status == 0x2003 and m.word(entry + 0x2C) == 0 and 0x861570 not in m.trace, "Absent AVC child control differs")
        results.append({'entry': fn, 'condition': 'absent-child', 'status': status, **receipt(m)})
    child, _ = w.avcc(m, (), ())
    m.put(entry + 0x2C, child)
    for fn, offset, maximum in ((0x870CD8, 0x0F, 31), (0x870D68, 0x14, 255)):
        m.uc.mem_write(child + offset, bytes((maximum,)))
        before = m.read(child, 0x1C)
        status = m.call(fn, (entry, 4, storage))
        w.require(status == 0xE and m.read(child, 0x1C) == before and 0x861570 not in m.trace, "Parameter-set count limit control differs")
        results.append({'entry': fn, 'condition': 'count-limit', 'status': status, **receipt(m)})
    return results


def experiment(tree: Path, reverse: bool) -> dict:
    sequence = b'\x67\x42\0\x1f'
    picture = b'\x68\xce\x06\xe2'
    cases = (
        (1920, 1080, (66, 0, 31, 3), (), ()),
        (1620, 1080, (66, 0, 31, 3), (sequence,), (picture,)),
        (3240, 2160, (77, 0xD0, 51, 1), (sequence, b'\x67\x64\0\x28'), (picture, b'\x68\xeb\x73')),
        (0x8123, 0xABCD, (100, 8, 40, 0), (b'\x67',), (b'\x68', b'\x68\x01')),
    )
    layouts = {}
    for base in (reversed(w.BASES) if reverse else w.BASES):
        chosen = reversed(range(len(cases))) if reverse else range(len(cases))
        results = {i: build(SeededMachine(tree, base), *cases[i]) for i in chosen}
        layouts[hex(base)] = {'samples': [results[i] for i in range(len(cases))],
            'configuration_update': [update_existing_config(w.Machine(tree, base), n) for n in (0, 1, 2, 3, 4)],
            'geometry_controls': [geometry_call(w.Machine(tree, base), 1620, 1080, missing_input=field)
                                  for field in ('track', 'video-handler', 'data-reference')],
            'parameter_set_controls': append_limits(w.Machine(tree, base))}
    return layouts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("record", "verify"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "record" and args.ledger.exists():
        raise ValueError(f"Refusing to overwrite an existing receipt at {args.ledger}")
    if args.command == "verify":
        recorded = args.ledger.read_bytes().replace(b"\r\n", b"\n")
        w.require(sha256(recorded).hexdigest() == LEDGER_SHA256, f"The {EVIDENCE} ledger differs")
    observed = json.dumps(experiment(args.tree, args.reverse), sort_keys=True, indent=2) + "\n"
    if args.command == "verify":
        w.require(observed.encode("ascii") == recorded, "The original AVC producer results differ")
    else:
        cpmap_shards.atomic_write(args.ledger, observed)
    print(f"{EVIDENCE}: 4 complete AVC producer cases and 12 controls per layout, "
          f"sha256 {sha256(observed.encode('ascii')).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
