#!/usr/bin/env python3
"""Join original stock FileIf and AviMMgr SD calls with exported file bytes."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from struct import pack, unpack

from tools.research import libmpr_process_scope as scope
from tools.research.libmpr_mp4_writers import require
from tools.research.qemu_wbi_media_flows import validate_mp4_clip

EVIDENCE = 'E9852'
LEDGER = scope.MAP / 'fileif-sd-stock-trace.json'
LEDGER_SHA256 = 'ce69e649fedde6c0dd22c6f7d3dc33381dbaa3ff57b3cebfe005b0fbf9c22c2a'
TRACE_SHA256 = '1526ec2c1d028a42988ad4aec47ce77a21461242a94bb23f3506b8f3fe4aa443'
CLIP_SHA256 = '99d577d12d20a7ba2e33e8955e76a00d9ce830fe17ef76843c17ab848bd6570c'
IMAGE_SHA256 = '40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12'
SNAPSHOT_SHA256 = '5163ebf2377ab64ce44be5e2e3fffe0b4332738b8914ccd09616b98960a21889'
BASE = 0x06D00000
VTABLE = 0xAF3708
DFS_VTABLE = 0xA116A8
FILES = ('AVIN0001.INT', 'AVIN0001.BNP', 'AVIN0001.INP', 'PRV00001.BIN')
# Core entry, indirect call, its return, epilogue, original vtable target/register,
# lower implementation, lower call return, and sizes used to join stack frames.
OPERATIONS = {
    'open': (0x880D00, 0x880D48, 0x880D4A, 0x880D9C, 0x75E4DC, 'r5', 0x49CB0C, 0x75E5C8, 24, 8),
    'read': (0x88121C, 0x881260, 0x881262, 0x881270, 0x75E29C, 'r6', 0x49A728, 0x75E318, 24, 16),
    'write': (0x88114C, 0x881190, 0x881192, 0x8811A0, 0x75E180, 'r6', 0x49D594, 0x75E200, 24, 16),
    'flush': (0x8810E8, 0x88112C, 0x88112E, 0x88113C, 0x75E064, 'r6', 0x49D54C, 0x75E0E4, 24, 16),
    'seek': (0x8811B0, 0x8811FC, 0x8811FE, 0x88120C, 0x75DF2C, 'r5', 0x49C9B6, 0x75DFCE, 24, 16),
    'size': (0x881280, 0x8812BE, 0x8812C0, 0x8812CE, 0x75DA24, 'r3', 0x499C88, 0x75DA96, 16, 8),
    'close': (0x880A4C, 0x880AC8, 0x880ACA, 0x880B3E, 0x75E3B0, 'r3', 0x499030, 0x75E41E, 36, 20),
}


def register(event, name):
    return int(event['regs'][name], 16)


def memory(event, address, count, *, exact=True):
    matches = [bytes.fromhex(value['hex']) for value in event['deref'] if int(value['addr'], 16) == address]
    require(len(matches) == 1 and (not exact or len(matches[0]) >= count) and len(matches[0]) > 0,
            'The original observer memory word differs')
    return matches[0][:count]


def uint(event, address, size):
    return int.from_bytes(memory(event, address, size), 'little')


def rows_by_kind(events):
    by_kind = defaultdict(list)
    for index, event in enumerate(events):
        require(event['type'] == 'probe_hit', 'The pinned trace contains an undeclared observation')
        by_kind[event['id']].append((index, event))
    return by_kind


def operation_rows(by_kind):
    joined = []
    for op, (start, call_pc, provider_exit, exit_pc, provider, target_reg, lower, lower_lr, frame, locals_) in OPERATIONS.items():
        groups = [by_kind[op + suffix] for suffix in ('', '_call', '_provider_return', '_return')]
        if op in ('read', 'write', 'flush', 'seek'):
            probe = {'read': '_provider_data', 'write': '_provider_count', 'flush': '_provider_count',
                     'seek': '_provider_pos'}[op]
            groups.append(by_kind[op + probe])
        require(len(set(map(len, groups))) == 1 and bool(groups[0]), f'Unpaired stock {op} observation')
        for hit, observations in enumerate(zip(*groups, strict=True), 1):
            (start_index, event), (call_index, call), (returned_index, original), (end_index, ended) = observations[:4]
            require([event['hit'], call['hit'], original['hit'], ended['hit']] == [hit] * 4
                    and start_index < call_index < returned_index < end_index,
                    f'The original {op} event order differs')
            require(tuple(int(entry['va'], 16) - BASE for entry in (event, call, original, ended))
                    == (start, call_pc, provider_exit, exit_pc), f'The original {op} PCs differ')
            sp = register(event, 'sp')
            require(register(ended, 'sp') + frame == sp and register(call, 'sp') + frame + locals_ == sp
                    and register(original, 'sp') == register(call, 'sp'), f'Original {op} frames do not match')
            require(register(call, target_reg) == BASE + provider + 1 and register(ended, 'r0') == register(original, 'r0') == 0,
                    f'The original {op} target or return differs')
            raw = [(i, sample) for i, sample in by_kind['lower_' + op] if call_index < i < returned_index and
                   register(sample, 'lr') == BASE + lower_lr + 1]
            require(len(raw) == 1 and int(raw[0][1]['va'], 16) == BASE + lower,
                    f'The original {op} lower implementation differs')
            lower_index, lower_entry = raw[0]
            expected_handle = register(event, 'r0')
            row = {'operation': op, 'ordinal': start_index, 'return_ordinal': end_index, 'lower_ordinal': lower_index,
                   'mmgr': register(call, 'r0'), 'filesystem': register(lower_entry, 'r0'),
                   'slot_call_rva': call_pc, 'slot_target_rva': provider, 'lower_rva': lower, 'status': 0}
            if op in ('read', 'write', 'seek'):
                require(uint(lower_entry, row['filesystem'], 4) == BASE + DFS_VTABLE,
                        'The original lower DFS object type differs')
            if op == 'open':
                path = memory(event, expected_handle, 80).split(bytes(1), 1)[0].decode('ascii')
                number = FILES.index(path.removeprefix('ms:/AVF_INFO/'))
                require(path == 'ms:/AVF_INFO/' + FILES[number], 'The observed path is outside the declared SD media fixture')
                row['file'] = number
                row['mode'] = register(event, 'r1')
                row['handle'] = uint(ended, register(event, 'r2'), 4)
                require(uint(call, row['mmgr'], 4) == BASE + VTABLE, 'The resolved stock AviMMgr address point differs')
                cell = [a for i, a in by_kind['registry_add_cell'] if returned_index < i < end_index]
                require(len(cell) == 1 and register(cell[0], 'r1') == row['handle'] != 0
                        and register(cell[0], 'r0') == BASE + 0xCEF064, 'Original open did not insert its own handle')
            else:
                row['handle'] = expected_handle
                require(register(call, 'r1') == register(lower_entry, 'r1') == expected_handle,
                        f'The original {op} used another handle')
            if op in ('read', 'write', 'flush', 'seek'):
                index, data = observations[4]
                require(lower_index < index < returned_index and register(data, 'sp') < register(call, 'sp'),
                        f'The original {op} final provider output escaped the parent call')
            if op in ('read', 'write', 'flush'):
                require(register(data, 'r6') == register(event, 'r1') and register(data, 'r9') == register(event, 'r3'),
                        f'The original {op} buffer or output pointer differs')
                row['requested'] = register(event, 'r2')
                row['bytes'] = uint(data, register(data, 'r9'), 4)
                require(row['bytes'] <= row['requested'], f'The original {op} result exceeds its request')
                src = data if op == 'read' else event
                if row['bytes']:
                    row['sample'] = memory(src, register(event, 'r1'), min(row['bytes'], 64))
            elif op == 'seek':
                origin, out = unpack('<2I', memory(event, sp, 8))
                require(register(data, 'r10') == out and origin in (0, 1, 2), 'The original seek out pointer or origin differs')
                row['origin'] = origin
                row['requested_offset'] = int.from_bytes(pack('<2I', register(event, 'r2'), register(event, 'r3')),
                                                         'little', signed=True)
                row['position'] = uint(data, out, 8)
            elif op == 'size':
                row['size'] = uint(ended, register(event, 'r1'), 8)
            elif op == 'close':
                cell = [a for i, a in by_kind['registry_remove_cell'] if returned_index < i < end_index]
                require(len(cell) == 1 and register(cell[0], 'r0') == BASE + 0xCEF064
                        and uint(cell[0], register(cell[0], 'r1'), 4) == expected_handle,
                        'Original close did not remove the same handle cell')
                row['close_flag'] = register(event, 'r1')
            joined.append(row)
    require(len({row['mmgr'] for row in joined}) == len({row['filesystem'] for row in joined}) == 1,
            'The original observed MMgr or lower filesystem identity changed')
    return sorted(joined, key=lambda row: row['ordinal'])


def check_interposition(events, joined):
    controller = joined[0]['filesystem']
    lower_owners = {row['lower_ordinal'] for row in joined}
    endpoints = {row['return_ordinal']: row for row in joined if row['operation'] in ('open', 'close')}
    active = set()
    for ordinal, event in enumerate(events):
        if ordinal in endpoints:
            row = endpoints[ordinal]
            if row['operation'] == 'open':
                active.add(row['handle'])
            else:
                active.remove(row['handle'])
        if ordinal not in lower_owners and event['id'] in ('lower_read', 'lower_write', 'lower_flush', 'lower_seek'):
            require(register(event, 'r0') != controller or register(event, 'r1') not in active,
                    'A direct lower operation changed a tracked FileIf handle position')


def match_bytes(joined, exports):
    active = {}
    counts = defaultdict(Counter)
    seek_counts = Counter()
    lengths = defaultdict(list)
    transferred = Counter()
    tracked_samples = []
    for row in joined:
        op, handle = row['operation'], row['handle']
        if op == 'open':
            require(handle not in active, 'The stock trace opened an already tracked handle')
            active[handle] = (row['file'], 0)
        require(handle in active, 'The stock trace used a handle whose open is outside the capture')
        filename, position = active[handle]
        row['file'] = filename
        counts[filename][op] += 1
        if op == 'seek':
            if row['origin'] == 0:
                require(row['position'] == max(0, row['requested_offset']), 'A real absolute seek position differs')
            if row['origin'] == 1:
                require(row['position'] == max(0, position + row['requested_offset']), 'A real relative seek position differs')
            active[handle] = (filename, row['position'])
            seek_counts[row['origin']] += 1
        if op in ('read', 'write', 'flush'):
            row['position'] = position
            active[handle] = (filename, position + row['bytes'])
            transferred[op] += row['bytes']
            require(row['requested'] == row['bytes'], f'An original {op} transfer returned a short count')
            if 'sample' in row:
                tracked_samples.append(row)
        if op == 'size':
            lengths[filename].append(row['size'])
        if op == 'close':
            del active[handle]

    matched = defaultdict(Counter)
    for row in tracked_samples:
        sample = row.pop('sample')
        start, stop = row['position'], row['position'] + len(sample)
        payload = exports[row['file']]
        row['sample_bytes'] = len(sample)
        row['sample_sha256'] = sha256(sample).hexdigest()
        superseded = any(later['ordinal'] > row['ordinal'] and later['file'] == row['file']
                         and later['operation'] in ('write', 'flush') and later['position'] < stop
                         and later['position'] + later['bytes'] > start for later in joined)
        if superseded:
            outcome = 'later-overlap'
        else:
            require(payload[start:stop] == sample, 'A stable stock file transfer sample differs from the FAT export')
            outcome = 'matches-export'
        row['export_comparison'] = outcome
        matched[row['file']][row['operation'] + '-' + outcome] += 1

    return {'operations_by_file': {FILES[k]: dict(v) for k, v in counts.items()},
            'sample_matches_by_file': {FILES[k]: dict(v) for k, v in matched.items()},
            'seek_origins': dict(seek_counts), 'remaining_open_handles': sorted(active), 'transferred_bytes': dict(transferred),
            'observed_sizes': {FILES[k]: v for k, v in lengths.items()}}


def build(run):
    trace = (run / 'trace.jsonl').read_bytes()
    clip = (run / 'export/PRIVATE/M4ROOT/CLIP/C0001.MP4').read_bytes()
    require(sha256(trace).hexdigest() == TRACE_SHA256 and sha256(clip).hexdigest() == CLIP_SHA256,
            'The original QEMU trace or clip identity differs')
    mp4 = validate_mp4_clip(clip)
    events = [json.loads(line) for line in trace.splitlines()]
    grouped = rows_by_kind(events)
    exports = [(run / 'export/AVF_INFO' / name).read_bytes() for name in FILES]
    joined = operation_rows(grouped)
    check_interposition(events, joined)
    projection = match_bytes(joined, exports)
    return {'schema': 'libmpr-fileif-sd-stock-v1', 'evidence': EVIDENCE, 'image_sha256': IMAGE_SHA256,
            'snapshot_sha256': SNAPSHOT_SHA256, 'trace_sha256': TRACE_SHA256, 'clip_sha256': CLIP_SHA256,
            'clip_bytes': mp4['bytes'], 'files': {name: {'size': len(blob), 'sha256': sha256(blob).hexdigest()}
                                                for name, blob in zip(FILES, exports, strict=True)},
            'original_calls': dict(Counter(row['operation'] for row in joined)), 'vtable_rva': VTABLE, 'lower_dfs_vtable_rva': DFS_VTABLE,
            'call_rows_sha256': sha256(json.dumps(joined, sort_keys=True, separators=(',', ':')).encode()).hexdigest(),
            'higher_stat_hits': len(grouped['stat']), 'higher_fstat_hits': len(grouped['fstat']),
            'lower_stat_hits': len(grouped['lower_stat']), 'lower_fstat_hits': len(grouped['lower_fstat']), **projection}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('record', 'verify'))
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--ledger', type=Path, default=LEDGER)
    args = parser.parse_args()
    if args.action == 'verify':
        stored = args.ledger.read_bytes().replace(b'\r\n', b'\n')
        require(sha256(stored).hexdigest() == LEDGER_SHA256, 'The pinned stock FileIf receipt differs')
    data = (json.dumps(build(args.run), sort_keys=True, indent=2) + '\n').encode()
    if args.action == 'record':
        with args.ledger.open('xb') as receipt:
            receipt.write(data)
    else:
        require(data == stored, 'The original stock FileIf trace differs from the pinned ledger')
    print(f'{args.action}: {sha256(data).hexdigest()}')


if __name__ == '__main__':
    main()
