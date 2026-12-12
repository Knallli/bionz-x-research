#!/usr/bin/env python3
"""Replay the original XAVC record event callback and native buffered I/O adapters."""
from collections import Counter
from hashlib import sha256
from itertools import product
import argparse
import json
from pathlib import Path
from struct import pack, unpack

from tools.research import libmpr_xavc_manager_contracts as constructor
from tools.research import libmpr_avc_entry_producer as producer
from tools.research import libmpr_mp4_writers as w
from tools.research import libmpr_m9r_alternate_flow as alternate_flow
from tools.research import libmpr_m9r_pcode as bounded
from tools.research import libmpr_object_replay as ob
from tools.research import libmpr_process_scope as scope
from tools.research.cpmap_shards import atomic_write

EVIDENCE = 'E9843'
LEDGER = scope.MAP / 'xavc-record-callback-contracts.json'
LEDGER_SHA256 = 'c9f4aa25744e4eb0011622b86c7b0f235fed9af9d896bee3434db9a9a073ca8d'
FUNCTION_GRADE = 'xavc-record-callback-grade.json'
FUNCTION_GRADE_SHA256 = 'f94de7d195931e26ce476fcbd6355265050087ae3b4294010d952cfacde080a9'
PRIOR_SPEC_READY = 1_216

CALLBACK = 0x374B70
CONTEXT_CTOR = 0x374A1C
CALLBACK_CODE_END = 0x374C0C
CALLBACK_END = 0x374C20
CALLBACK_BODY_SHA256 = '5652ef2ddc567e3b540ad747837b02146143434b080980a12c13ee15abed4280'
CALLBACK_CODE_SHA256 = '6c2314c04e5f0f48ee148fccd9e52bfa45518f7c26ed0b0e0d832d63075fc666'
CALLBACK_LITERAL_RVAS = (0x9B7E46, 0x9B7E7A, 0x9B7E87, 0xA0F19B, 0x9B7E91)
QUEUE_VTABLE = 0xAD3358
THREAD_ID = 1234
THREAD_ID_FROM_TP = -0x4C0 + 0x68
VTABLE = 0xB1AF10
IO_WRITE = 0x837C12
IO_SEEK = 0x837B54
WRITE_PROVIDER = 0x7E5300
SEEK_PROVIDER = 0x7E5F00
SLOT_SIZE = 12


def register_events(machine, sites, entry, args, stack):
    seen = {}

    def capture(cpu, pc, _width, _data):
        if pc - machine.base in sites:
            site = pc - machine.base
            w.require(site not in seen, 'An original callback observation site was reached twice')
            registers = [cpu.reg_read(getattr(machine.arm, f'UC_ARM_REG_R{i}')) for i in range(8)]
            sp = cpu.reg_read(machine.arm.UC_ARM_REG_SP)
            seen[site] = registers + list(unpack('<2I', machine.read(sp, 8)))

    handle = machine.uc.hook_add(machine.unicorn.UC_HOOK_CODE, capture)
    try:
        return machine.call(entry, args, stack), seen
    finally:
        machine.uc.hook_del(handle)


def context_fixture(machine, capacity, payload_limit):
    tcb = ob.TLS_LOW - 0x1000
    machine.uc.mem_map(tcb, 0x1000, machine.unicorn.UC_PROT_READ | machine.unicorn.UC_PROT_WRITE)
    machine.put(ob.TLS_LOW + THREAD_ID_FROM_TP, THREAD_ID)
    w.require(machine.uc.reg_read(machine.arm.UC_ARM_REG_C13_C0_3) == ob.TLS_LOW,
              'The original ARM thread pointer fixture differs')
    context = machine.reserve(0x30)
    result = machine.call(CONTEXT_CTOR, (context, 0, capacity, payload_limit), (capacity, payload_limit))
    w.require(result == context and machine.trace.count(0x7214A8) == 2 and machine.trace.count(0x2CD184) == 1,
              'The stock callback context did not construct both queues and its notifier')
    notice = machine.word(context + 0x14)
    queue = machine.word(context + 0x1C)
    w.require(machine.read(queue, 0x14) == pack('<5I', machine.base + QUEUE_VTABLE, capacity, payload_limit, 0, 0),
              'The stock queue header differs')
    w.require(machine.read(notice, 0x50) == bytes(0x50), 'The initialized original notifier differs')
    slots = machine.word(queue + 0x14)
    w.require(producer.HEAP <= slots <= producer.HEAP + producer.HEAP_SIZE - capacity * (payload_limit + SLOT_SIZE),
              'The original queue slots are outside the libc arena')
    return context, notice, queue, slots


def callback_case(machine, name, flag):
    capacity, payload_limit = (60, 768) if name == 'stock-shaped' else (2, 16)
    context, notice, queue, slots = context_fixture(machine, capacity, payload_limit)
    indices, first_ring, second_ring = machine.diagnostic_rings()
    payload = machine.reserve(32)
    data = bytes(range(1, 33))
    machine.uc.mem_write(payload, data)
    event, argument = 0x105, 3
    occupied = {'busy': 1, 'full': 2}.get(name, 0)
    stride = payload_limit + SLOT_SIZE
    for n in range(occupied):
        w.require(machine.call(CALLBACK, (event + n + 1, argument + n + 1, payload, 12), (1, context)) == 1,
                  'The stock prefill callback failed')
    w.require(machine.word(queue + 0x10) == occupied and machine.word(notice + 0x4C) == bool(occupied),
              'The prefill did not create its original busy state')
    prior_queue = machine.read(queue, 0x98)
    prior_notice = machine.read(notice, 0x50)
    prior_context = machine.read(context, 0x30)
    prior_slots = machine.read(slots, capacity * stride)
    target = 0 if name in ('empty-payload', 'invalid-null') else payload
    length = {'empty-payload': 0, 'invalid-length': payload_limit + 1}.get(name, 12)
    queue_status = {'full': 2, 'invalid-length': 1, 'invalid-null': 1}.get(name, 0)
    expected = int(queue_status != 2)
    result, observed = register_events(machine, (0x374B92, 0x374B96, 0x374BFC, 0x374C00), CALLBACK,
                                       (event, argument, target, length), (flag, context))
    w.require(result == expected and machine.trace[-1] == 0x374C08, 'The original callback result or epilogue differs')
    w.require(observed[0x374B92][:4] == [queue, event, argument, target]
              and observed[0x374B92][8:] == [length, 0]
              and observed[0x374B96][0] == queue_status, 'The original queue handoff or response differs')
    want_queue = bytearray(prior_queue)
    want_slots = bytearray(prior_slots)
    if queue_status == 0:
        want_queue[0x10:0x14] = pack('<I', occupied + 1)
        content = pack('<3I', event, argument, length) + data[:length]
        want_slots[occupied * stride:occupied * stride + len(content)] = content
    want_notice = prior_notice
    if expected:
        w.require(observed[0x374BFC][:2] == [notice, 2] and observed[0x374C00][0] == int(not occupied),
                  'The original notifier handoff or return differs')
        if not occupied:
            want_notice = prior_notice[:0x48] + pack('<2I', 2, 1)
    else:
        w.require(0x374BFC not in observed and 0x374C00 not in observed, 'The full queue unexpectedly notified')
    w.require(machine.read(queue, 0x98) == want_queue and machine.read(slots, capacity * stride) == want_slots,
              'The queue header or appended original message differs')
    w.require(machine.read(notice, 0x50) == want_notice and machine.read(context, 0x30) == prior_context
              and machine.read(payload, 32) == data, 'The notifier or immutable input differs')
    diagnostic_count = machine.word(indices + 12)
    w.require(machine.read(indices, 0xC) == bytes(0xC) and 0 <= diagnostic_count < 0x800
              and machine.read(first_ring, 0x400) == bytes(0x400), 'The original diagnostic ring advanced unexpectedly')
    if queue_status:
        w.require(diagnostic_count > 0 and machine.trace.count(0x1938BA) == (8 if queue_status == 2 else 4),
                  'The expected original diagnostics were not delivered')
    else:
        w.require(diagnostic_count == 0 and 0x1938BA not in machine.trace,
                  'The accepted message unexpectedly reached the original diagnostic path')
    own = sorted({pc - CALLBACK for pc in machine.trace if CALLBACK <= pc < CALLBACK_CODE_END})
    diagnostics = machine.read(second_ring, diagnostic_count)
    return {'fixture': name, 'stack_flag': flag, 'event': event, 'argument': argument,
            'payload_length': length, 'queue_capacity': capacity, 'payload_capacity': payload_limit,
            'queue_status': queue_status, 'queue_slots_sha256': sha256(want_slots).hexdigest(),
            'queue_occupancy': machine.word(queue + 0x10), 'status': result,
            'notifier_status': observed[0x374C00][0] if expected else None,
            'notifier_sha256': sha256(want_notice).hexdigest(), 'diagnostic_bytes': diagnostic_count,
            'diagnostics_sha256': sha256(diagnostics).hexdigest(),
            'helper_hits': {hex(pc): n for pc, n in sorted(Counter(machine.trace).items()) if 0xFFFF0FA0 <= pc < 0xFFFF0FE0},
            'return_rva': machine.trace[-1], 'own_instruction_offsets': own, 'instructions': len(machine.trace)}


def io_fixture(machine):
    # Use the same relocated stock vtable and untouched declared backend storage.
    vtable = machine.base + VTABLE
    w.require(machine.read(vtable + 0x10, 8) == pack('<2I', machine.base + WRITE_PROVIDER + 1,
                                                      machine.base + SEEK_PROVIDER + 1), 'The original I/O vtable differs')
    for va in (0xCED78C, 0xCED798):
        diagnostic = machine.reserve(12)
        label = machine.reserve(16)
        machine.uc.mem_write(label, b'fixture\0')
        machine.call(0x7CB0A4, (diagnostic, label, 0))
        machine.fixture(va, diagnostic)
    io = machine.reserve(0x44)
    backend = machine.reserve(0x20)
    cache = machine.reserve(0x100)
    machine.uc.mem_write(cache, b'\x77' * 0x100)
    machine.put(io, vtable, backend, 123, 2, 1024, 0)
    machine.put(io + 0x20, 128, cache, 4, 0)
    machine.put(io + 0x30, 16, 0, 96, 12)
    return io, backend, cache


def short_write(machine, size):
    io, backend, cache = io_fixture(machine)
    offset = 16
    data = bytes(range(128))
    source = machine.reserve(len(data))
    machine.uc.mem_write(source, data)
    count = machine.reserve(24) + 8
    machine.uc.mem_write(count - 8, b'\x9c' * 24)
    before = machine.read(io, 0x44)
    result, events = register_events(machine, (0x837C32, 0x837C34), IO_WRITE, (io, source, size, 0), (count,))
    w.require(result == 0 and events[0x837C32][5] == machine.base + WRITE_PROVIDER + 1
              and events[0x837C34][0] == 0, 'The original buffered write target or return differs')
    w.require(machine.trace[-1] == 0x837C4E and 0x7E535C in machine.trace
              and not {0x7E53C6, 0x7E5436, 0x7E54CA}.intersection(machine.trace),
              'The short native write reached a backend operation')
    want = before[:0x28] + pack('<I', 4 + size) + before[0x2C:0x40] + bytes((int(size != 0),)) + before[0x41:]
    w.require(machine.read(io, 0x44) == want and machine.read(backend, 0x20) == bytes(0x20),
              'The short native write changed the wrong I/O state')
    w.require(machine.read(cache, 0x100) == b'\x77' * offset + data[:size] + b'\x77' * (0x100 - offset - size)
              and machine.read(count - 8, 24) == b'\x9c' * 8 + pack('<Q', size) + b'\x9c' * 8
              and machine.read(source, len(data)) == data, 'The short native write bytes or count differ')
    return {'entry_rva': IO_WRITE, 'provider_rva': WRITE_PROVIDER, 'size': size, 'status': result,
            'returned_count': size, 'cache_sha256': sha256(machine.read(cache, 0x100)).hexdigest(),
            'return_rva': machine.trace[-1], 'instructions': len(machine.trace)}


def cache_seek(machine, origin, offset, move):
    io, backend, cache = io_fixture(machine)
    before = machine.read(io, 0x44)
    expect_origin = origin if origin <= 2 else 0
    result, events = register_events(machine, (0x837B78, 0x837B7A), IO_SEEK,
                                     (io, 0, offset & 0xFFFFFFFF, (offset >> 32) & 0xFFFFFFFF), (origin,))
    w.require(result == 0 and events[0x837B78][4] == machine.base + SEEK_PROVIDER + 1
              and events[0x837B78][1] == expect_origin and events[0x837B7A][0] == 0,
              'The original seek origin, target, or return differs')
    w.require(machine.trace[-1] == 0x837B8A and (0x7E6138 if move else 0x7E6120) in machine.trace
              and not {0x7E5FBE, 0x7E6048, 0x7E6078, 0x7E61A8, 0x7E6218, 0x7E6270}.intersection(machine.trace),
              'A seek in this fixture crossed a native backend call boundary')
    want = before
    if move:
        want = before[:0x18] + pack('<Q', offset) + before[0x20:0x28] + pack('<I', 0) + before[0x2C:0x30]
        want += pack('<Q', offset) + before[0x38:]
    w.require(machine.read(io, 0x44) == want and machine.read(backend, 0x20) == bytes(0x20)
              and machine.read(cache, 0x100) == b'\x77' * 0x100, 'The original seek changed unexpected I/O state')
    return {'entry_rva': IO_SEEK, 'provider_rva': SEEK_PROVIDER, 'origin': origin, 'provider_origin': expect_origin,
            'offset': offset, 'moved_cache_base': move, 'status': result,
            'return_rva': machine.trace[-1], 'instructions': len(machine.trace)}


def build(tree, *, reverse=False):
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB

    cases = list(product(('stock-shaped', 'busy', 'full', 'empty-payload', 'invalid-null', 'invalid-length'), (0, 1)))
    writes = (0, 16, 123)
    seeks = ((0, 20, False), (1, 0, False), (2, -1004, False), (3, 20, False), (0, 56, True))
    layouts = {}
    for base in (w.BASES[::-1] if reverse else w.BASES):
        m = constructor.Machine(tree, base)
        w.require(m.image.set_sha256 == constructor.LINKED_SETS[base], 'The linked provider set differs')
        raw = m.image.target.data[CALLBACK:CALLBACK_END]
        w.require(sha256(raw).hexdigest() == CALLBACK_BODY_SHA256, 'The original callback image extent differs')
        code = m.read(base + CALLBACK, CALLBACK_CODE_END - CALLBACK)
        w.require(sha256(code).hexdigest() == CALLBACK_CODE_SHA256, 'The linked callback code differs')
        literals = [m.word(base + va) - base for va in range(CALLBACK_CODE_END, CALLBACK_END, 4)]
        w.require(tuple(literals) == CALLBACK_LITERAL_RVAS, 'The five relocated callback literals differ')
        instructions = list(Cs(CS_ARCH_ARM, CS_MODE_THUMB).disasm(code, CALLBACK))
        w.require(sum(i.size for i in instructions) == CALLBACK_CODE_END - CALLBACK, 'The callback body is not completely decoded')
        expected = [i.address - CALLBACK for i in instructions]
        rows = [callback_case(constructor.Machine(tree, base), name, flag) for name, flag in (cases[::-1] if reverse else cases)]
        covered = sorted({offset for row in rows for offset in row['own_instruction_offsets']})
        w.require(covered == expected, 'Original callback instruction coverage is incomplete')
        buffered = [short_write(constructor.Machine(tree, base), size) for size in (writes[::-1] if reverse else writes)]
        buffered += [cache_seek(constructor.Machine(tree, base), *case) for case in (seeks[::-1] if reverse else seeks)]
        layouts[base] = {'own_instruction_count': len(expected), 'callback_code_sha256': CALLBACK_CODE_SHA256,
                         'callback_cases': sorted(rows, key=lambda row: (row['fixture'], row['stack_flag'])),
                         'buffered_cases': sorted(buffered, key=lambda row: (row['entry_rva'], row.get('origin', 0),
                                                                           row.get('offset', row.get('size', 0))))}
    w.require(layouts[w.BASES[0]] == layouts[w.BASES[1]], 'The isolated original replay differs between bases')
    return {'schema': 'libmpr-xavc-record-callback-v1', 'evidence': EVIDENCE, 'image_sha256': producer.IMAGE_SHA256,
            'layouts': {hex(base): row for base, row in layouts.items()}, 'substituted_calls': 0,
            'callback_rva': CALLBACK, 'callback_extent': CALLBACK_END - CALLBACK,
            'body_sha256': CALLBACK_BODY_SHA256, 'relocated_literal_rvas': list(CALLBACK_LITERAL_RVAS),
            'thread_fixture_libraries_sha256': [constructor.LINKED_SETS[base] for base in w.BASES],
            'thread_id_from_tp': THREAD_ID_FROM_TP, 'thread_id': THREAD_ID}


def function_grade(map_dir: Path, historical: list[list]) -> str | None:
    """Verify the one complete callback independently of wider adapter coverage."""
    route = map_dir / FUNCTION_GRADE
    if not route.exists():
        return None
    raw = bounded.read_lf(route)
    if sha256(raw).hexdigest() != FUNCTION_GRADE_SHA256:
        raise ValueError(f'{EVIDENCE}: exact function grade ledger differs')
    record = json.loads(raw)
    contract_raw = bounded.read_lf(map_dir / LEDGER.name)
    if sha256(contract_raw).hexdigest() != LEDGER_SHA256:
        raise ValueError(f'{EVIDENCE}: pinned original callback contract differs')
    contract = json.loads(contract_raw)
    if (contract['image_sha256'] != bounded.IMAGE_SHA256 or contract['substituted_calls']
            or contract['callback_rva'] != CALLBACK or contract['callback_extent'] != CALLBACK_END - CALLBACK
            or contract['body_sha256'] != CALLBACK_BODY_SHA256
            or len(contract['layouts']) != 2 or any(
                layout['own_instruction_count'] != 56 or layout['callback_code_sha256'] != CALLBACK_CODE_SHA256
                or len(layout['callback_cases']) != 12 for layout in contract['layouts'].values())):
        raise ValueError(f'{EVIDENCE}: original exact callback scope differs')
    earlier = ob.earlier_decompiled_overlays(map_dir, historical)
    population = alternate_flow.pre_promotion_population(map_dir, historical, earlier)
    update = alternate_flow.read_update(map_dir, historical, earlier, population)
    address = record['address']
    if (address not in earlier[record['prior_evidence']] or address in update.owners | update.promoted
            or address in alternate_flow.proven_addresses(map_dir, historical)):
        raise ValueError(f'{EVIDENCE}: callback is outside the active earlier DECOMPILED cohort')
    index = json.loads((map_dir / bounded.INDEX).read_bytes())
    part, = (part for part in index['parts'] if part['first'] <= address <= part['last'])
    row, = (row for row in map(json.loads, bounded.read_lf(map_dir / part['file']).splitlines()) if row[0] == address)
    if row[1] != record['body_sha256'] or row[1] != CALLBACK_CODE_SHA256:
        raise ValueError(f'{EVIDENCE}: the E9651 bounded code digest differs')
    return address


def grade_is_applied(map_dir: Path, historical: list[list], functions: dict) -> bool:
    return (function_grade(map_dir, historical) is not None
            and functions['spec_ready'] > PRIOR_SPEC_READY
            and functions['located'] + functions['decompiled'] + functions['spec_ready'] == functions['total'])


def apply_grade(map_dir: Path = scope.MAP) -> int:
    _, historical = ob.read_ledger(map_dir)
    shard_path = map_dir / 'shards' / bounded.SHARD
    shard = json.loads(shard_path.read_bytes())
    counts = shard['functions']
    if not ob.has_current_m9r_amendment(map_dir, historical, counts):
        raise ValueError(f'{EVIDENCE}: the exact E9844 grades must be applied first')
    if function_grade(map_dir, historical) is None:
        raise ValueError(f'{EVIDENCE}: the exact function grade ledger is missing')
    if counts['spec_ready'] == PRIOR_SPEC_READY + 1 and counts['decompiled'] == 30_309:
        return 0
    from tools.research import libmpr_ifo_accessor_contracts as ifo

    if ifo.constructor_grades_applied(map_dir, historical, counts):
        return 0
    if counts['spec_ready'] != PRIOR_SPEC_READY or counts['decompiled'] != 30_310:
        raise ValueError(f'{EVIDENCE}: the exact one-row grade baseline differs')
    counts['decompiled'] -= 1
    counts['spec_ready'] += 1
    atomic_write(shard_path, json.dumps(shard, indent=2) + '\n')
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('record', 'verify', 'apply-grade'))
    parser.add_argument('--ledger', type=Path, default=LEDGER)
    parser.add_argument('--tree', type=Path, default=scope.DEV)
    parser.add_argument('--reverse', action='store_true')
    args = parser.parse_args()
    if args.action == 'apply-grade':
        print(f'{EVIDENCE}: {apply_grade()} original M9R callback advanced to SPEC_READY')
        return
    if args.action == 'verify':
        stored = args.ledger.read_bytes().replace(b'\r\n', b'\n')
        w.require(sha256(stored).hexdigest() == LEDGER_SHA256, 'The pinned XAVC record callback receipt differs')
    raw = (json.dumps(build(args.tree, reverse=args.reverse), sort_keys=True, indent=2) + '\n').encode()
    if args.action == 'record':
        with args.ledger.open('xb') as receipt:
            receipt.write(raw)
    else:
        w.require(raw == stored, 'The replay differs from the pinned callback receipt')
    print(f'{args.action}: {sha256(raw).hexdigest()}')


if __name__ == '__main__':
    main()
