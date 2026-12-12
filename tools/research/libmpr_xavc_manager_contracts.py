#!/usr/bin/env python3
"""Verify the shared stock XAVC manager constructor body and factory selection."""
from __future__ import annotations

import argparse
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from struct import pack

from tools.research import libmpr_avc_entry_producer as producer
from tools.research import libmpr_mp4_writers as w
from tools.research import libmpr_object_replay as ob
from tools.research import libmpr_process_scope as scope

EVIDENCE = 'E9838'
LEDGER = scope.MAP / 'xavc-manager-constructor-contracts.json'
LEDGER_SHA256 = '873a3ad7233535a09c8a65b220c47654128e832e71e1bccf5189c87aad2a0626'
LINKED_SETS = {
    0x02000000: 'ac5c0ea1f1bb1764bb265ccda3a3e76f95a39f0d47a73f188d671c7383414a71',
    0x06000000: '84b5eb48b995c2f3e327e90a67ecb3f782b0097540d06d9431634036d0da474c',
}
START = 0x3E7B14
CODE_END = 0x3E7B68
END = 0x3E7B6C
FACTORY = 0x3E4E24
VTABLE = 0x9DB7F0
OBJECT_SIZE = 0x9C
BODY_SHA256 = 'b830f8eabb532d680ddcda7c9fa78b3e45a2c3948ea74fa3308c82755146b37b'
FACTORY_TARGETS = (
    0x3E4E5C, 0x3E4E78, 0x3E4E90, 0x3E4EAC, 0x3E4EC8, 0x3E4EE0, 0x3E4EFE,
    *([0x3E4F16] * 8), 0x3E4F30, 0x3E4F16, 0x3E4F16,
    0x3E4EE0, 0x3E4EE0, 0x3E4EE0, 0x3E4F16,
)
XAVC_CODECS = (6, 19, 20, 21)
REJECTED_CODECS = (0, 23, 0xFFFFFFFF)
MEDIA_OFFSETS = (0x4BC, 0x4D4, 0x4C8, 0x4C4)
ALIAS_END = 'EP8RecMediaPFbmmPvmbS2_ES2_mN11RecorderDef9CodecTypeEN3MPR12ProxyRecTypeE'
ALIASES = ((594, '_ZN18XavcMRecFltMgr_bniC2' + ALIAS_END),
           (2236, '_ZN18XavcMRecFltMgr_bniC1' + ALIAS_END))


class Machine(producer.SeededMachine):
    """Use intact linked original code and the stock allocator."""

    def call(self, entry, args, stack=()):
        w.require(len(stack) <= 8, 'The call exceeds the declared stack arguments')
        self.put(ob.STACK_INIT, *(stack + (0,) * (8 - len(stack))))
        return super().call(entry, args)

    def diagnostic_rings(self):
        """Set up the two E9802 descriptors using their original constructor."""
        indices = self.reserve(0x10)
        descriptors = self.reserve(0x20)
        first = self.reserve(0x400)
        second = self.reserve(0x800)
        self.call(0x7CCF68, (descriptors, indices, indices + 4, first), (0x400,))
        self.call(0x7CCF68, (descriptors + 0x10, indices + 8, indices + 12, second), (0x800,))
        w.require(self.read(descriptors, 0x20) == pack('<8I', indices, indices + 4, first, 0x400,
                                                       indices + 8, indices + 12, second, 0x800),
                  'The stock diagnostic descriptors differ')
        mode = self.word(self.base + 0x7CBD7C)
        region = self.image.region(mode, 1)
        w.require(region is not None and region.flags & 2, 'The diagnostic selector is outside writable ELF data')
        self.uc.mem_write(mode, bytes(1))
        for va, value in ((0xCEC3C4, indices), (0xCEC3C8, descriptors), (0xCEC3CC, descriptors + 0x10),
                          (0xCEC910, 0xFFFFFFFF)):
            self.fixture(va, value)
        return indices, first, second


def expected_object(machine, media, codec, proxy, callback, context, misc, *, padding):
    values = (machine.base + VTABLE, codec, callback, context, misc, media + 0x30,
              *(machine.word(media + offset) for offset in MEDIA_OFFSETS), *([0] * 24),
              3 if codec in (6, 20) else 15, codec, 1, proxy, proxy)
    expected = pack('<39I', *values)
    return expected[:0x91] + bytes((padding,)) * 3 + expected[0x94:]


def prepare_media(machine):
    media = machine.reserve(0x4D8)
    pointees = [machine.reserve(0x18) for _ in MEDIA_OFFSETS]
    for index, (offset, pointer) in enumerate(zip(MEDIA_OFFSETS, pointees, strict=True)):
        machine.uc.mem_write(pointer, bytes((0x31 + index,)) * 0x18)
        machine.put(media + offset, pointer)
    return media, [(media, 0x4D8), *((pointer, 0x18) for pointer in pointees)]


def constructor_case(machine, codec, proxy, *, factory, null_callback=False):
    media, inputs = prepare_media(machine)
    # Keep addresses deterministic between the direct and factory inputs.
    context = machine.reserve(0x20)
    callback = 0xEE000001
    machine.uc.mem_write(context, b'\x5c' * 0x20)
    inputs.append((context, 0x20))
    before = [machine.read(address, size) for address, size in inputs]
    if null_callback:
        callback = context = 0
    misc = 0xC13F9587
    if factory:
        obj = machine.call(FACTORY, (codec, proxy, media, callback), (context, misc))
        w.require(producer.HEAP <= obj <= producer.HEAP + producer.HEAP_SIZE - OBJECT_SIZE,
                  'The factory result is outside its original allocator arena')
        w.require(all(machine.trace.count(site) == 1 for site in (0x3E4E42, 0x3E4EE0, 0x3E4EE2, 0x3E4EF8)),
                  'The stock XAVC allocation or constructor dispatch differs')
    else:
        space = machine.reserve(OBJECT_SIZE + 32)
        obj = space + 16
        machine.uc.mem_write(space, b'\xdd' * 16 + b'\xa7' * OBJECT_SIZE + b'\xbb' * 16)
        result = machine.call(START, (obj, media, callback, context), (misc, codec, proxy))
        w.require(result == obj, 'The original constructor result differs from the receiver')
        w.require(machine.read(space, 16) == b'\xdd' * 16 and machine.read(obj + OBJECT_SIZE, 16) == b'\xbb' * 16,
                  'The original constructor changed a receiver guard')
    observed = machine.read(obj, OBJECT_SIZE)
    expected = expected_object(machine, media, codec, proxy, callback, context, misc, padding=0 if factory else 0xA7)
    w.require(observed == expected, 'The complete original XAVC manager object differs')
    w.require(before == [machine.read(address, size) for address, size in inputs], 'The constructor mutated an input')
    w.require(all(machine.trace.count(entry) == 1 for entry in (START, 0x3E485C, 0x3E75C0)),
              'The original constructor call chain differs')
    w.require(0xEE000000 not in machine.trace, 'Construction attempted to call the supplied callback')
    return_rva = 0x3E4F5C if factory else 0x3E7B66
    w.require(machine.trace[-1] == return_rva, 'The last original caller-facing instruction differs')
    own = sorted({pc - START for pc in machine.trace if START <= pc < END})
    normalized = pack('<I', machine.word(obj) - machine.base) + observed[4:]
    return {'case': 'factory-xavc' if factory else 'direct', 'codec': codec, 'proxy': proxy,
            'null_callback_context': null_callback, 'return_rva': return_rva,
            'object_sha256': sha256(normalized).hexdigest(), 'native_instruction_count': len(machine.trace),
            'own_instruction_offsets': own}


def factory_guard(machine, codec):
    indices, first, second = machine.diagnostic_rings()
    media, inputs = prepare_media(machine)
    before = [machine.read(address, size) for address, size in inputs]
    initial_top = machine.word(machine.arena + 0x30)
    result = machine.call(FACTORY, (codec, 3, media, 0xEE000001), (0, 0))
    w.require(before == [machine.read(address, size) for address, size in inputs], 'The factory guard mutated an input')
    w.require(result == 0 and machine.word(machine.arena + 0x30) == initial_top,
              'The original out-of-range guard allocated or returned an object')
    path = (0x3E4E3C, 0x3E4E3E, 0x3E4F4C, 0x3E4F50, 0x1938BA, 0x3E4F54, 0x3E4F5C)
    w.require(all(machine.trace.count(pc) == 1 for pc in path), 'The original guard diagnostics or return differed')
    w.require(not {START, 0x3E4E42, 0x3E4EE2}.intersection(machine.trace), 'The factory guard reached its dispatch')
    message = machine.read(machine.word(machine.base + 0x3E4F7C), 256).partition(b'\0')[0]
    w.require(0 < len(message) < 256 and machine.read(first, 0x400) == bytes(0x400),
              'The original guard diagnostic routing differs')
    w.require(machine.read(indices, 0x10) == pack('<4I', 0, 0, 0, len(message))
              and machine.read(second, 0x800) == message + bytes(0x800 - len(message)),
              'The original guard did not finish its diagnostic output')
    return {'case': 'factory-out-of-range', 'codec': codec, 'status': result, 'path': list(path),
            'diagnostic_bytes': len(message), 'diagnostic_sha256': sha256(message).hexdigest(),
            'native_instruction_count': len(machine.trace)}


def factory_alternate(machine):
    media, inputs = prepare_media(machine)
    before = [machine.read(address, size) for address, size in inputs]
    obj = machine.call(FACTORY, (7, 3, media, 0xEE000001), (0, 0))
    path = (0x3E4E3E, 0x3E4E42, 0x3E4EFE, 0x3E4F00, 0x3E4F10, 0x3E6A04, 0x3E4F5C)
    w.require(producer.HEAP <= obj <= producer.HEAP + producer.HEAP_SIZE - 0x88
              and machine.word(obj) != machine.base + VTABLE, 'The alternate stock factory returned an XAVC receiver')
    w.require(all(machine.trace.count(pc) == 1 for pc in path) and START not in machine.trace,
              'The alternate original factory route differs')
    w.require(before == [machine.read(address, size) for address, size in inputs], 'The alternate factory mutated an input')
    return {'case': 'factory-alternate-class', 'codec': 7, 'path': list(path), 'vtable_rva': machine.word(obj) - machine.base,
            'native_instruction_count': len(machine.trace)}


def owned_body(tree: Path, machine: Machine) -> dict:
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB

    elf = scope.epp.Elf(tree / 'nflasha15_unpacked/lib/libmpr.so')
    records = [row for row in elf.dynsym if row['value'] == START | 1]
    identities = [(row['index'], row['name']) for row in records]
    w.require(identities == list(ALIASES) and all(row['size'] == END - START and row['type'] == 2 for row in records),
              'The two original constructor symbol extents differ')
    raw = machine.image.target.data[START:END]
    w.require(sha256(raw).hexdigest() == BODY_SHA256, 'The original constructor body differs')
    code = machine.read(machine.base + START, CODE_END - START)
    own = list(Cs(CS_ARCH_ARM, CS_MODE_THUMB).disasm(code, START))
    w.require(code == raw[:CODE_END - START] and len(own) == 31
              and sum(instruction.size for instruction in own) == CODE_END - START,
              'The original Thumb body is not completely decoded')
    w.require(machine.word(machine.base + CODE_END) == machine.base + VTABLE, 'The relocated constructor literal differs')
    w.require(machine.image.set_sha256 == LINKED_SETS[machine.base], 'The linked provider set differs')
    allocation = machine.image.places[machine.base + 0xC08AE0]
    w.require(allocation.get('applied') and allocation.get('symbol') == '_Znwj'
              and allocation.get('provider') == 'libstdc++.so.6', 'The original factory allocator binding differs')
    jump_table = machine.read(machine.base + 0x3E4E46, 22)
    targets = tuple(0x3E4E46 + 2 * entry for entry in jump_table)
    w.require(targets == FACTORY_TARGETS and tuple(index for index, target in enumerate(targets, 1) if target == 0x3E4EE0) == XAVC_CODECS,
              'The original guarded factory dispatch table differs')
    return {'rva': START, 'thumb_symbol_value': START | 1, 'extent': END - START, 'vtable_rva': VTABLE,
            'own_instruction_offsets': [instruction.address - START for instruction in own],
            'literal_offset': CODE_END - START, 'body_sha256': BODY_SHA256,
            'aliases': [{'index': index, 'symbol': symbol} for index, symbol in identities],
            'factory_targets': list(targets), 'factory_rva': FACTORY, 'factory_bound': 21, 'factory_case_bias': 1,
            'allocation_jump_slot_rva': 0xC08AE0, 'allocation_provider': 'libstdc++.so.6'}


def build(tree: Path, *, reverse: bool = False) -> dict:
    cases = [(codec, proxy, factory, False) for codec, proxy, factory in product(XAVC_CODECS, (0, 3), (False, True))]
    cases.extend(((0xFFFFFFFF, 3, False, False), (6, 3, False, True)))
    layouts = {}
    bodies = {}
    bases = w.BASES[::-1] if reverse else w.BASES
    for base in bases:
        scope_machine = Machine(tree, base)
        body = owned_body(tree, scope_machine)
        bodies[base] = body
        rows = [constructor_case(Machine(tree, base), codec, proxy, factory=factory, null_callback=null)
                for codec, proxy, factory, null in (cases[::-1] if reverse else cases)]
        guards = REJECTED_CODECS[::-1] if reverse else REJECTED_CODECS
        rows.extend(factory_guard(Machine(tree, base), codec) for codec in guards)
        rows.append(factory_alternate(Machine(tree, base)))
        offsets = {offset for row in rows for offset in row.get('own_instruction_offsets', [])}
        w.require(sorted(offsets) == body['own_instruction_offsets'], 'The original constructor instruction coverage is incomplete')
        layouts[base] = {'linked_set_sha256': scope_machine.image.set_sha256,
                         'cases': sorted(rows, key=lambda row: (row['case'], row['codec'], row.get('proxy', 0),
                                                               row.get('null_callback_context', False)))}
    first, second = w.BASES
    w.require(bodies[first] == bodies[second] and layouts[first]['cases'] == layouts[second]['cases'],
              'The exact constructor and dispatch receipts differ between linked bases')
    return {'schema': 'libmpr-xavc-manager-constructor-v1', 'evidence': EVIDENCE,
            'image_sha256': producer.IMAGE_SHA256, 'object_bytes': OBJECT_SIZE, 'substituted_calls': 0,
            'body': bodies[first], 'layouts': {hex(base): row for base, row in layouts.items()}}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('record', 'verify'))
    parser.add_argument('--tree', type=Path, default=scope.DEV)
    parser.add_argument('--ledger', type=Path, default=LEDGER)
    parser.add_argument('--reverse', action='store_true')
    args = parser.parse_args()
    if args.action == 'verify':
        stored = args.ledger.read_bytes().replace(b'\r\n', b'\n')
        w.require(sha256(stored).hexdigest() == LEDGER_SHA256, 'The pinned XAVC constructor receipt differs')
    raw = (json.dumps(build(args.tree, reverse=args.reverse), indent=2, sort_keys=True) + '\n').encode()
    if args.action == 'record':
        with args.ledger.open('xb') as receipt:
            receipt.write(raw)
    else:
        w.require(raw == stored, 'The replay differs from the pinned XAVC constructor receipt')
    print(f'{args.action}: {sha256(raw).hexdigest()}')


if __name__ == '__main__':
    main()
