#!/usr/bin/env python3
"""Verify native XAVC adapter error returns with the original diagnostic recorder."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
from struct import pack, unpack

from tools.research import libmpr_iflog_contracts as prior
from tools.research import libmpr_original_logger as orig
from tools.research import libmpr_original_logger_kernel as kernel
from tools.research import libmpr_process_scope as scope
from tools.research.libmpr_mp4_writers import require

EVIDENCE = 'E9848'
LEDGER = scope.MAP / 'xavc-native-io-errors.json'
LEDGER_SHA256 = '95e1fe9f38bf2e0e881c2b4c940531deab51307540325b2526033d786ed3b09a'
COUNTER = 0x101
RING_OFFSET = 17
VTABLE = 0xB1AF10
MISSING_BACKEND = 0xB0100006
INVALID_OFFSET = 0xB052000A
ABSENT_FILESYSTEM = 0x0E800005
LOWER_FAILURE = 0xB0520009
BACKEND_VTABLE = 0xB1A480
LOWER_SEEK = 0x7E1B96
WRITE = (0x837C12, 0x837C32, 0x837C34, 0x837C4E, 0x7E5300)
SEEK = (0x837B54, 0x837B78, 0x837B7A, 0x837B8A, 0x7E5F00)
CASES = {
    'write-null-backend': (WRITE, MISSING_BACKEND, (0x37D,), ()),
    'seek-null-backend': (SEEK, MISSING_BACKEND, (0x421,), ()),
    'seek-past-end': (SEEK, INVALID_OFFSET, (0x448, 0x449), ()),
    'write-full-no-filesystem': (WRITE, LOWER_FAILURE, (0x3BA, 0x3BB), (0x7E53C6, 0x7E53C8)),
    'seek-dirty-no-filesystem': (SEEK, LOWER_FAILURE, (0x4C3, 0x4C4), (0x7E61A8, 0x7E61AA)),
}


def diagnostic_payload(*words):
    return pack('<6H', *words, sum(words) & 0xFFFF)


def error_payload(line, status):
    return diagnostic_payload(0xDC, 0xFF03, line, status >> 16, status & 0xFFFF)


def expected_payloads(write, lines, status, deeper):
    if deeper and write:
        parameters = [(0x2502, 0, 0x3B3), (0x3502, 16, 0x3B6)]
    elif deeper:
        parameters = [(0x4502, 0, 0x4BC), (0x5502, 16, 0x4BF)]
    else:
        parameters = []
    payload = [diagnostic_payload(0xDC, kind, 0, value, line) for kind, value, line in parameters]
    payload.extend(error_payload(line, ABSENT_FILESYSTEM if deeper and ordinal == 0 else status)
                   for ordinal, line in enumerate(lines))
    return payload


class Bridge(orig.LoggerBridge):
    def __init__(self, tree, provider_base, expected):
        super().__init__(tree, counter=COUNTER, provider_base=provider_base)
        self.expected = expected
        self.records = []
        self.steps = []
        gate = self.kernel.words(self.kernel.ulog['ulogio_api_handler'] + prior.RECORDER_FLAG_LITERAL, 1)[0]
        self.kernel.put(gate, 1)
        cursor = self.kernel.ring_start + RING_OFFSET
        self.kernel.put(self.kernel.ring, 0, self.kernel.ring_start, kernel.RING_SIZE, kernel.RING_SIZE - 1,
                        cursor, cursor, cursor, 0, 0)
        self.kernel.cpu.mem_write(self.kernel.ring_start, prior.RING_MARKER)

    def _check_request(self, event):
        if event['command'] == orig.ALLOC and self.queued_message is not None:
            self.drain()
        return super()._check_request(event)

    def drain(self):
        require(len(self.records) < len(self.expected), 'An extra original diagnostic was sent')
        data = self.expected[len(self.records)]
        rec = self.consume(data)
        envelope = pack('<IHHQ', len(data), kernel.LOG_ID, 0, kernel.COUNTER_OFFSET + COUNTER)
        require(rec['record'] == envelope + data, 'The original serial diagnostic ring record differs')
        self.records.append(rec['record'])
        self.steps.append(rec['worker']['instructions'])


def run(tree, provider_base, name):
    adapter, status, lines, lower_path = CASES[name]
    entry, dispatch, returned, epilogue, target = adapter
    write, deeper = adapter == WRITE, bool(lower_path)
    expected = expected_payloads(write, lines, status, deeper)
    bridge = Bridge(tree, provider_base, expected)
    root = orig.USER_DATA
    obj, backing, out, source, diagnostic, label, fs_owner, cache = [
        root + offset for offset in (0x100, 0x200, 0x300, 0x400, 0x500, 0x510, 0x600, 0x800)]
    bridge.user.mem_write(label, b'fixture\0')
    bridge.call(bridge.mpr + 0x7CB0A5, diagnostic, label, 0)
    contexts = (0x7CDA88, 0x7CDBF8, 0x7CE590, 0x7CD858)
    slots = tuple(bridge.words(bridge.mpr + va, 1)[0] - bridge.mpr for va in contexts)
    require(slots == (0xCED788, 0xCED788, 0xCED78C, 0xCED798), 'The native error diagnostic context slots differ')
    for va in set(slots):
        bridge.put(bridge.mpr + va, diagnostic)
    bridge.user.mem_write(source, bytes(range(32)))
    bridge.user.mem_write(cache, b'\x77' * 128)
    if deeper:
        bridge.call(bridge.mpr + 0x7E1BC1, backing, fs_owner)
        require(bridge.words(backing, 2) == [bridge.mpr + BACKEND_VTABLE, fs_owner]
                and bridge.words(fs_owner + 4, 1) == [0], 'The declared absent filesystem differs')
    bridge.put(obj, bridge.mpr + VTABLE, backing if deeper or name == 'seek-past-end' else 0,
               123, 2 if deeper else 1, 1024, 0)
    bridge.put(obj + 0x20, 128, cache, 112, 0)
    bridge.put(obj + 0x30, 16, 0, 96, 0)
    bridge.put(obj + 0x40, int(deeper))
    before_io = bytes(bridge.user.mem_read(obj, 0x44))
    require(bridge.words(bridge.mpr + VTABLE + 0x10, 2) == [bridge.mpr + 0x7E5301, bridge.mpr + 0x7E5F01],
            'The native virtual slots differ')
    bridge.user.mem_write(out - 8, b'\x9c' * 24)
    bridge.put(bridge.stack_top, out if write else 0)
    args = (obj, source, 32 if deeper else 16, 0) if write else (obj, 0, 1200 if name == 'seek-past-end' else 56, 0)
    sites = (dispatch, returned, orig.LOGGER_VA) + lower_path
    result = bridge.call(bridge.mpr + entry + 1, *args,
                         trace_sites=tuple(bridge.mpr + site for site in sites), svc_limit=14)
    bridge.drain()
    require(result['r0'] == 0xFFFFFFFF and bridge.active_message is None and bridge.queued_message is None,
            'The original adapter status or logger ownership differs')
    expected_result = bytes(8) if write else b'\x9c' * 8
    require(bytes(bridge.user.mem_read(out - 8, 24)) == b'\x9c' * 8 + expected_result + b'\x9c' * 8,
            'The native adapter result writes differ')
    trace = result['trace_sites']
    order = [dispatch]
    if deeper:
        order.extend((orig.LOGGER_VA, orig.LOGGER_VA, *lower_path))
        require(trace[4]['registers'][0] == ABSENT_FILESYSTEM and all(bridge.trace[bridge.mpr + site] == 1 for site in
                (LOWER_SEEK, 0x49C9B6, 0x4923E6)) and not bridge.trace[bridge.mpr + 0x49C8DC],
                'The stock lower backend guard differs')
    order.extend([orig.LOGGER_VA] * len(lines))
    order.append(returned)
    require([event['pc'] - bridge.mpr for event in trace] == order and trace[-1]['registers'][0] == status
            and bridge.trace[bridge.mpr + epilogue] == 1, 'The exact provider return differs')
    backend_calls = {0x7E53C6, 0x7E5436, 0x7E54CA, 0x7E5FBE, 0x7E6048, 0x7E6078, 0x7E61A8, 0x7E6218, 0x7E6270}
    if deeper:
        backend_calls.remove(lower_path[0])
    require(bridge.trace[bridge.mpr + target] == 1 and not any(bridge.trace[bridge.mpr + pc] for pc in backend_calls),
            'The guard took an unexpected backend action')
    partial_write = deeper and write
    expected_cache = b'\x77' * 112 + (bytes(range(16)) if partial_write else b'\x77' * 16)
    require(bytes(bridge.user.mem_read(obj, 0x44)) == before_io and bytes(bridge.user.mem_read(cache, 128)) == expected_cache,
            'The original error changed the wrong buffered data')
    svc = [s['command'] for s in bridge.syscalls]
    require(svc == [orig.ALLOC, orig.SYNC_DIRECT, orig.SEND] * len(expected)
            and all(s['kernel']['r0'] == 0 for s in bridge.syscalls), 'The original diagnostic syscalls differ')
    return {'fixture': name, 'entry_rva': entry, 'provider_rva': target, 'provider_status': status,
            'adapter_status': -1, 'provider_return_rva': returned, 'return_rva': epilogue,
            'write_count': 0 if write else None, 'backend_call_path': list(lower_path),
            'backend_seek_rva': LOWER_SEEK if deeper else None, 'backend_seek_status': ABSENT_FILESYSTEM if deeper else None,
            'cache_bytes_copied_before_failure': 16 if partial_write else 0, 'instructions': result['instructions'],
            'own_instruction_offsets': sorted(pc - bridge.mpr - entry for pc in bridge.trace
                                             if entry <= pc - bridge.mpr <= epilogue),
            'stock_diagnostic_steps': bridge.steps, 'diagnostic_words': [list(unpack('<6H', line)) for line in expected],
            'diagnostics_sha256': sha256(b''.join(bridge.records)).hexdigest(), 'kernel_uipc_operations': svc}


def build(tree, *, reverse=False):
    bases, names = tuple(orig.LINKED_SETS_BY_PROVIDER_BASE), tuple(CASES)
    receipts = {base: sorted((run(tree, base, name) for name in (names[::-1] if reverse else names)),
                             key=lambda row: row['fixture']) for base in (bases[::-1] if reverse else bases)}
    require(receipts[bases[0]] == receipts[bases[1]], 'The original native error replay differs by linked layout')
    return {'schema': 'libmpr-native-io-errors-v1', 'evidence': EVIDENCE, 'substituted_calls': 0,
            'linked_provider_sets_sha256': {hex(base): orig.LINKED_SETS_BY_PROVIDER_BASE[base] for base in bases},
            'receipts': receipts[bases[0]]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('record', 'verify'))
    parser.add_argument('--tree', type=Path, default=scope.DEV)
    parser.add_argument('--ledger', type=Path, default=LEDGER)
    parser.add_argument('--reverse', action='store_true')
    args = parser.parse_args()
    if args.action == 'verify':
        stored = args.ledger.read_bytes().replace(b'\r\n', b'\n')
        require(sha256(stored).hexdigest() == LEDGER_SHA256, 'The pinned XAVC error receipt differs')
    data = (json.dumps(build(args.tree, reverse=args.reverse), sort_keys=True, indent=2) + '\n').encode()
    if args.action == 'record':
        with args.ledger.open('xb') as receipt:
            receipt.write(data)
    else:
        require(data == stored, 'The original error replay differs from the pinned receipt')
    print(f'{args.action}: {sha256(data).hexdigest()}')


if __name__ == '__main__':
    main()
