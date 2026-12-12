#!/usr/bin/env python3
"""Verify stock FileIf and WFS guard contracts through their original code."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
from struct import pack

from tools.research import libmpr_xavc_manager_contracts as native
from tools.research import libmpr_avc_entry_producer as producer
from tools.research import libmpr_mp4_writers as w
from tools.research import libmpr_object_replay as ob
from tools.research import libmpr_process_scope as scope

EVIDENCE = 'E9852'
LEDGER = scope.MAP / 'fileif-guard-contracts.json'
LEDGER_SHA256 = '5e9aaf24f27489afaaeeaebb542de7f4f75f2a50c96d16537cbc3cb1ff2471a2'
REGISTRY = 0xCEF060
REGISTRY_COUNT = 0xCEF0AC
REGISTRY_LOCK = 0xCEF0C0
BASE_MGR = 0xB05368
WFS = 0xB14C88
DFS = 0xB12708
WFS_DEVICE_LITERALS = (0x7C6984, 0x7C698C, 0x7C6990, 0x7C6994)
CORE = {
    'read': (0x882522, 0x881270, 0x798FB8, 0x2BC, 4),
    'write': (0x88256A, 0x8811A0, 0x79906C, 0x2F8, 4),
    'flush': (0x882576, 0x88113C, 0x799078, 0x2FC, 4),
    'seek': (0x882552, 0x88120C, 0x798FC4, 0x2C0, 8),
    'size': (0x8824CE, 0x8812CE, 0x799000, 0x2D4, 8),
    'fstat': (0x8824C2, 0x88132C, 0x799024, 0x2E0, 56),
    'close': (0x882490, 0x880B3E, 0x798FDC, 0x2C8, 0),
}


def guest_string(m, data):
    pointer = m.reserve(len(data) + 1)
    m.uc.mem_write(pointer, data + bytes(1))
    return pointer


def logger(m):
    m.diagnostic_rings()
    context = m.reserve(12)
    label = guest_string(m, b'fixture')
    m.call(0x7CB0A4, (context, label, 0))
    w.require(m.read(context + 8, 1) == bytes(1), 'The original disabled diagnostic context differs')
    return context


def wfs_case(m):
    logger(m)
    mcmd, log = m.reserve(0xA0), m.reserve(0xA0)
    cases = []
    ctrl = None
    for ordinal, source in enumerate((*WFS_DEVICE_LITERALS, 0, 0)):
        if source:
            local = m.read(m.word(m.base + source), 24)
            head, nul, _tail = local.partition(bytes(1))
            w.require(nul and len(head) > 4, 'The original WFS device literal differs')
            input_pointer = guest_string(m, head)
        else:
            input_pointer = guest_string(m, b'/dev/mmca' if ordinal == 4 else b'/dev/local-fixture')
        expected = WFS if source else DFS
        receiver = m.call(0x7C68F4, (input_pointer, mcmd, log))
        ctor = 0x7CA174 if source else 0x7C3A30
        w.require(m.trace.count(0x350C3E) == min(4, ordinal + 1) and m.trace.count(ctor) == 1,
                  'The actual original device comparisons or constructor differ')
        w.require(m.read(receiver, 24) == pack('<6I', m.base + expected, mcmd, log, int(bool(source)), 0, 0)
                  and m.trace[-1] == 0x7C6954, 'The original WFS/DFS object and epilogue differ')
        cases.append({'device_case': ordinal, 'device_literal_rva': source, 'vtable_rva': expected, 'ctor_rva': ctor,
                      'strcmp_calls': min(4, ordinal + 1), 'instructions': len(m.trace)})
        if source:
            ctrl = receiver
    for index in range(3):
        args = (input_pointer, mcmd, log)
        result = m.call(0x7C68F4, args[:index] + (0,) + args[index + 1:])
        w.require(result == 0 and not {0x350C3E, 0x7CA174, 0x7C3A30}.intersection(m.trace),
                  'The original null guard reached device comparisons or allocation')
        cases.append({'null_argument': index, 'status': result, 'instructions': len(m.trace)})
    w.require(ctrl is not None, 'The original WFS receiver was missing')
    table = m.base + 0xB14E1C
    head, nul, _tail = m.read(table + 4, 0x100).partition(bytes(1))
    w.require(m.word(table) == 0 and m.word(table + 0x104) == 1 and nul, 'The original WFS access table differs')
    paths = (guest_string(m, head + b'X/file'), guest_string(m, b'/local-fixture/file'), 0)
    access = []
    for ordinal, pointer in enumerate(paths):
        for kind in (0, 1, 2):
            result = m.call(0x7CA118, (ctrl, pointer, kind))
            w.require(result == int(ordinal == kind == 0), 'The original WFS access predicate differs')
            access.append({'path_case': ordinal, 'kind': kind, 'status': result})
    converted = guest_string(m, b'A:\\fixture\\file')
    w.require(m.call(0x7CA12C, (ctrl, converted)) == 0 and m.read(converted, 16) == b'A:/fixture/file\0',
              'The original WFS separator projection differs')
    w.require(m.call(0x7CA12C, (ctrl, 0)) == 0x31000001, 'The original null path result differs')
    sync = []
    for label, pointer, mbp, expected in (
            ('path-null', 0, 0, 0x31000001), ('accessor-null', paths[0], 0, 0x31000003),
            ('not-pending', paths[0], m.reserve(0x70), 0)):
        m.call(0x7CA002, (ctrl, mbp))
        result = m.call(0x7CA00C, (ctrl, pointer))
        w.require(result == expected and 0x7C7CD4 not in m.trace and m.read(ctrl + 0x10, 1) == bytes(1),
                  'The original WFS sync guard differs')
        sync.append({'fixture': label, 'status': result})
    for label, other, path, tail, expected in (
            ('null-delete-path', paths[0], 0, paths[0], 0x31000001),
            ('disallowed-delete', paths[0], paths[1], paths[0], 0x31000003)):
        result = m.call(0x7CA05C, (ctrl, other, path, tail), (2,))
        w.require(result == expected and 0x7C7D54 not in m.trace and m.read(ctrl + 0x10, 1) == bytes(1),
                  'The original WFS delete guard differs')
        access.append({'fixture': label, 'status': result})
    return {'prefix_sha256': sha256(head).hexdigest(), 'factory': cases, 'access': access, 'sync': sync}


def setup(m):
    m.uc.mem_map(ob.TLS_LOW - 0x1000, 0x1000, m.unicorn.UC_PROT_READ | m.unicorn.UC_PROT_WRITE)
    m.put(ob.TLS_LOW - 0x458, 1234)
    m.call(0x88133C, ())
    w.require(m.trace.count(0x720FD4) == 2 and m.trace[-1] == 0x88144C,
              'The original registry global lock initialization differs')
    m.fixture(0xCEF0A0, logger(m))
    manager = m.reserve(0x280)
    m.call(0x7996FC, (manager,))
    w.require(m.word(manager) == m.base + BASE_MGR, 'The original base MMgr constructor differs')
    m.uc.mem_write(manager + 0x10, b'/mnt/fixture\0')
    registry = m.base + REGISTRY
    m.put(registry, manager, 0, 0)
    m.put(m.base + REGISTRY_COUNT, 1)
    handle, neighbor = m.reserve(8), m.reserve(8)
    for candidate in (handle, neighbor):
        w.require(m.call(0x880948, (registry + 4, candidate)) == 0, 'The original handle insertion failed')
    first, last = m.word(registry + 4), m.word(registry + 8)
    w.require(first != last and m.read(first, 12) == pack('<3I', handle, last, 0)
              and m.read(last, 12) == pack('<3I', neighbor, 0, first), 'The original two-handle list differs')
    return manager, handle, (first, last)


def args_for(operation, handle, buffer, output, null_buffer=False):
    if operation in ('read', 'write', 'flush'):
        return (handle, 0 if null_buffer else buffer, 12, output), ()
    if operation == 'seek':
        return (handle, 0, 0xFFFFFFFF, 0xFFFFFFFF), (1, output)
    if operation == 'close':
        return (handle,), ()
    return (handle, output), ()


def api_case(m, operation, variant):
    manager, handle, nodes = setup(m)
    raw_registry = m.read(m.base + REGISTRY, 12)
    raw_nodes = [m.read(node, 12) for node in nodes]
    entry, ret, provider, slot, width = CORE[operation]
    w.require(m.word(m.word(manager) + slot) == m.base + provider + 1, 'The original base MMgr operation slot differs')
    buffer, output = m.reserve(0x80), m.reserve(0x60) + 8
    m.uc.mem_write(buffer, bytes(range(128)))
    m.uc.mem_write(output - 8, b'\xa7' * 72)
    input_handle = {'unknown': 0xE0100000, 'null-handle': 0}.get(variant, handle)
    args, stack = args_for(operation, input_handle, buffer, 0 if variant == 'null-output' else output,
                           variant == 'null-buffer')
    status = m.call(entry, args, stack)
    expected = 0x2C if variant == 'registered' else 5
    dispatched = variant == 'registered'
    clear = width if variant in ('registered', 'unknown') else 0
    w.require(status == expected and m.trace[-1] == ret and m.trace.count(provider) == int(dispatched),
              'The original FileIf guard/dispatch result differs')
    w.require(m.read(output - 8, 72) == b'\xa7' * 8 + bytes(clear) + b'\xa7' * (64 - clear)
              and m.read(buffer, 128) == bytes(range(128)), 'The output width or immutable buffer differs')
    w.require(m.read(m.base + REGISTRY, 12) == raw_registry and [m.read(node, 12) for node in nodes] == raw_nodes,
              'An unsuccessful call changed the registry or handles')
    return {'operation': operation, 'variant': variant, 'status': status, 'output_bytes_cleared': clear,
            'provider_rva': provider if dispatched else None, 'return_rva': ret, 'instructions': len(m.trace)}


def route_case(m, variant):
    manager, _handle, _nodes = setup(m)
    sample = {'upper-slash': b'/MNT/FIXTURE/file', 'upper-backslash': b'/MNT/FIXTURE\\file',
              'not-full': b'/mnt/fixtureX/file', 'prefix-only': b'/mnt/fixture', 'nonmatch': b'/mnt/other/file'}[variant]
    path, output = guest_string(m, sample), m.reserve(16)
    result = m.call(0x880B74, (path, output, output + 4))
    found = variant in ('upper-slash', 'upper-backslash')
    w.require(result == (0 if found else 5)
              and m.read(output, 8) == pack('<2I', manager if found else 0, m.base + REGISTRY + 4 if found else 0),
              'The original path routing projection differs')
    return {'variant': variant, 'status': result, 'instructions': len(m.trace)}


def lower_guards(m):
    owner, data, output, handle = (m.reserve(size) for size in (0x20, 0x80, 0x80, 4))
    path = guest_string(m, b'ms:/AVF_INFO/fixture')
    m.uc.mem_write(data, b'\xa6' * 0x80)
    m.uc.mem_write(output, b'\xa7' * 0x80)
    cases = (
        (0x49A728, (owner, handle, data, 32), (output,), 0x49A880),
        (0x49D594, (owner, handle, data, 32), (output,), 0x49218E),
        (0x49D54C, (owner, handle, data, 32), (output,), 0x49218E),
        (0x49C9B6, (owner, handle, 0, 0), (16, 0, output), 0x49218E),
        (0x49B234, (owner, handle, output), (), 0x49218E),
        (0x49CF74, (owner, path, output), (), 0x49CFD0),
        (0x499C88, (owner, handle, output), (), 0x49218E),
        (0x499030, (owner, handle, 0), (), 0x49218E),
    )
    rows = []
    for va, args, stack, ret in cases:
        status = m.call(va, args, stack)
        w.require(status == 0x0E800005 and m.trace[-1] == ret and m.trace.count(0x4923E6) == 1,
                  'The actual original lower filesystem guard differs')
        w.require(m.read(data, 0x80) == b'\xa6' * 0x80 and m.read(output, 0x80) == b'\xa7' * 0x80
                  and m.read(owner, 0x20) == bytes(0x20), 'A lower guard changed caller or backend-owned memory')
        rows.append({'entry_rva': va, 'status': status, 'guard_rva': 0x4923E6,
                     'return_rva': ret, 'instructions': len(m.trace)})
    return rows


def list_replay(m):
    manager, _handle, (first, last) = setup(m)
    registry = m.base + REGISTRY
    middle_handle = m.reserve(8)
    w.require(m.call(0x880948, (registry + 4, middle_handle)) == 0, 'Original append failed')
    end = m.word(registry + 8)
    w.require(m.word(last + 4) == end and m.read(end, 12) == pack('<3I', middle_handle, 0, last),
              'Original append did not link its two neighbors')
    results = []
    for case, node, expected, neighbor, link in (
            ('middle', last, (first, end), end, first), ('head', first, (end, end), end, 0),
            ('only', end, (0, 0), 0, 0)):
        status = m.call(0x8809B8, (registry + 4, node))
        w.require(status == 0 and m.read(registry, 12) == pack('<3I', manager, *expected) and 0x2CD1B2 in m.trace,
                  'Original handle unlink did not complete its list mutation and deallocation')
        if neighbor:
            w.require(m.word(neighbor + 8) == link, 'Original handle unlink left a stale back-link')
        results.append({'case': case, 'status': status, 'instructions': len(m.trace)})
    return results


def build(tree, *, reverse=False):
    api = [(name, variant) for name in CORE for variant in ('registered', 'unknown', 'null-handle')]
    api += [(name, 'null-output') for name in CORE if name != 'close']
    api += [(name, 'null-buffer') for name in ('read', 'write', 'flush')]
    routes = ('upper-slash', 'upper-backslash', 'not-full', 'prefix-only', 'nonmatch')
    layouts = {}
    for base in (w.BASES[::-1] if reverse else w.BASES):
        m = native.Machine(tree, base)
        w.require(m.image.set_sha256 == native.LINKED_SETS[base], 'The linked provider set differs')
        constructors = wfs_case(m)
        methods = [api_case(native.Machine(tree, base), *case) for case in (api[::-1] if reverse else api)]
        path_rows = [route_case(native.Machine(tree, base), route) for route in (routes[::-1] if reverse else routes)]
        layouts[base] = {'wfs': constructors, 'lower_guards': lower_guards(native.Machine(tree, base)),
                         'handle_list': list_replay(native.Machine(tree, base)), 'api': sorted(methods, key=lambda row: (row['operation'], row['variant'])),
                         'path': sorted(path_rows, key=lambda row: row['variant'])}
    w.require(layouts[w.BASES[0]] == layouts[w.BASES[1]], 'The original FileIf guard receipts differ by linked base')
    return {'schema': 'libmpr-fileif-guards-v1', 'evidence': EVIDENCE, 'image_sha256': producer.IMAGE_SHA256,
            'linked_set_sha256': {hex(base): native.LINKED_SETS[base] for base in w.BASES},
            'registry_rva': REGISTRY, 'registry_count_rva': REGISTRY_COUNT, 'registry_lock_rva': REGISTRY_LOCK,
            'original_calls_substituted': 0, **layouts[w.BASES[0]]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('record', 'verify'))
    parser.add_argument('--tree', type=Path, default=scope.DEV)
    parser.add_argument('--ledger', type=Path, default=LEDGER)
    parser.add_argument('--reverse', action='store_true')
    args = parser.parse_args()
    if args.action == 'verify':
        stored = args.ledger.read_bytes().replace(b'\r\n', b'\n')
        w.require(sha256(stored).hexdigest() == LEDGER_SHA256, 'The pinned FileIf guard receipt differs')
    raw = (json.dumps(build(args.tree, reverse=args.reverse), indent=2, sort_keys=True) + '\n').encode()
    if args.action == 'record':
        with args.ledger.open('xb') as receipt:
            receipt.write(raw)
    else:
        w.require(raw == stored, 'The original FileIf guard replay differs from the pinned ledger')
    print(f'{args.action}: {sha256(raw).hexdigest()}')


if __name__ == '__main__':
    main()
