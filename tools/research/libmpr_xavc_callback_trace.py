#!/usr/bin/env python3
"""Join native XAVC dispatch and I/O results with the independently parsed clip."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from struct import unpack
from project_paths import PROJECT_ROOT
from tools.research.libmpr_stock_muxer_trace import reconcile

LEDGER = PROJECT_ROOT / "docs/libmpr-map/stock-xavc-record-callback-trace.json"
LEDGER_SHA256 = "e7899722b13c0bdb0650c8b2f96d55c37912cc5d24289d3e83c53f070a776466"

CALLS = {0x553AC8: 0x553AC6, 0x4EBD74: 0x4EBD72, 0x400D44: 0x400D40}


def regs(row):
    return {name: int(value, 16) for name, value in row['regs'].items()}


def memory(row, address):
    return next(bytes.fromhex(value['hex']) for value in row['deref'] if int(value['addr'], 16) == address)


def value64(reg, low, high):
    return reg[low] | reg[high] << 32


def build(trace: bytes, clip: bytes, r: dict) -> dict:
    header_receipt = reconcile(trace, clip)
    base = r['libmpr_base']
    rows = defaultdict(dict)
    for ordinal, line in enumerate(trace.splitlines()):
        data = json.loads(line)
        assert data['type'] == 'probe_hit'
        rows[data['id']][data['hit']] = (ordinal, data)
    _, record = rows['manager_construct'][1]
    constructor = regs(record)
    assert constructor['r2'] == base + 0x374B71
    context = constructor['r3']
    events = []
    for hit, (entry_ordinal, entry) in rows['manager_callback'].items():
        er = regs(entry)
        flag, context_at_call = unpack('<II', memory(entry, er['sp']))
        assert context_at_call == context and flag == 0
        call_return = (er['lr'] & ~1) - base
        assert call_return in CALLS
        span = []
        for name in ('queue_call', 'queue_return', 'notifier_call', 'manager_callback_return'):
            index, data = rows[name][hit]
            assert index > entry_ordinal and data['cpu'] == entry['cpu']
            span.append((index, data))
        assert [idx for idx, _ in span] == sorted(idx for idx, _ in span)
        queue, finished, notify, ret = [record for _, record in span]
        qr, qfinish, nr, rr = map(regs, (queue, finished, notify, ret))
        vtable, capacity, max_payload, head, occupied, slot_buffer = unpack('<6I', memory(queue, qr['r0']))
        assert vtable == base + 0xAD3358 and capacity == 60 and max_payload == 768 and occupied < capacity
        assert qr['r1'] == er['r0'] and qr['r2'] == er['r1'] and qr['r3'] == er['r2']
        assert unpack('<II', memory(queue, qr['sp'])) == (er['r3'], 0)
        assert qr['r4'] == nr['r4'] == context
        notifier, _other_queue, destination_queue = unpack('<III', memory(queue, context + 0x14))
        assert destination_queue == qr['r0'] and nr['r0'] == notifier and nr['r1'] == 2
        assert qfinish['r0'] == 0 and rr['r0'] == 1
        events.append({'hit': hit, 'call_site_rva': CALLS[call_return], 'call_return_rva': call_return,
                       'event': er['r0'], 'argument': er['r1'], 'payload_length': er['r3'],
                       'stack_flag': flag, 'queue_capacity': capacity, 'payload_capacity': max_payload,
                       'read_index': head, 'occupancy': occupied, 'queue_status': qfinish['r0'], 'notifier_code': nr['r1'],
                       'callback_return': rr['r0']})
    assert len(events) == 24 and len({(e['call_site_rva']) for e in events}) == 3
    stream_pointers = set()
    operations = {}
    for kind, expected, target in (('write', 180, 0x7E5300), ('seek', 155, 0x7E5F00)):
        prefix = 'native_' + kind
        count = []
        assert len(rows[prefix]) == len(rows[prefix+'_call']) == len(rows[prefix+'_return']) == expected
        for hit, (index, entry) in rows[prefix].items():
            call_index, call = rows[prefix+'_call'][hit]
            ret_index, ret = rows[prefix+'_return'][hit]
            er, cr, rr = map(regs, (entry, call, ret))
            assert index < call_index < ret_index and entry['cpu'] == call['cpu'] == ret['cpu']
            assert er['r0'] == cr['r0'] and rr['r0'] == 0
            stream_pointers.add(er['r0'])
            if kind == 'write':
                assert er['r1'] == cr['r1'] and cr['r6'] == base + 0xB1AF10
                assert cr['r5'] == rr['r5'] == base + target + 1
                offered = value64(er, 'r2', 'r3')
                returned, = unpack('<Q', memory(ret, rr['r7']))
                assert offered == value64(cr, 'r2', 'r3') == returned
                count.append({'hit': hit, 'ordinal': index, 'requested': offered, 'reported': returned,
                              'buffer': er['r1'], 'caller_rva': (er['lr'] & ~1) - base, 'result': rr['r0']})
            else:
                assert cr['r4'] == rr['r4'] == base + target + 1 and cr['r1'] == 0
                requested = value64(er, 'r2', 'r3')
                assert requested == value64(cr, 'r2', 'r3')
                count.append({'hit': hit, 'ordinal': index, 'requested': requested,
                              'provider_origin': cr['r1'], 'caller_rva': (er['lr'] & ~1) - base, 'result': rr['r0']})
        operations[kind] = count
    assert len(stream_pointers) == 1
    writes = operations['write']
    for header in header_receipt['headers']:
        number = header['hit']
        index, row = rows['header_write'][number]
        hr = regs(row)
        assert hr['r1'] in stream_pointers
        match = next(record for record in writes if record['ordinal'] > index)
        assert match['buffer'] == hr['r2'] and header['header_bytes'] == match['requested'] == match['reported']
        assert header['matches_final']
        header['native_write_hit'] = match['hit']
        header['native_provider_status'] = match['result']
    assert len({header['native_write_hit'] for header in header_receipt['headers']}) == 80
    for record in writes:
        del record['buffer']
    return {'schema': 'libmpr-xavc-record-trace-v1', 'evidence': 'E9843', 'image_sha256': r['libmpr_sha256'],
            'snapshot_sha256': r['snapshot_sha256'], 'trace_sha256': r['trace_sha256'], 'clip_sha256': r['clips'][0]['sha256'],
            'clip_bytes': r['clips'][0]['bytes'], 'constructor_context_word_at_entry': context,
            'caller_counts': [{ 'call_site_rva': site, 'hits': count } for site, count in sorted(Counter(e['call_site_rva'] for e in events).items())],
            'manager_event_dispatch': events, 'native_provider_writes': writes, 'native_provider_seeks': operations['seek'],
            'native_write_provider_rva': 0x7E5300, 'native_seek_provider_rva': 0x7E5F00,
            'native_stream_vtable_rva': 0xB1AF10, 'header_receipt': header_receipt}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="Ignored E9843 run directory containing trace, receipt and clip")
    args = parser.parse_args(argv)
    ledger = LEDGER.read_bytes().replace(b"\r\n", b"\n")
    if sha256(ledger).hexdigest() != LEDGER_SHA256:
        raise ValueError("The E9843 stock trace ledger SHA-256 differs")
    expected = json.loads(ledger)
    trace = (args.run / "trace.jsonl").read_bytes()
    clip = (args.run / "export/PRIVATE/M4ROOT/CLIP/C0001.MP4").read_bytes()
    receipt = json.loads((args.run / "receipt.json").read_bytes())
    if sha256(trace).hexdigest() != expected["trace_sha256"] or sha256(clip).hexdigest() != expected["clip_sha256"]:
        raise ValueError("The trace and clip must match the pinned original E9843 observation")
    if build(trace, clip, receipt) != expected:
        raise ValueError("The original XAVC dispatch and provider joins differ from the ledger")
    print("E9843: 24 stock callbacks, 180 native writes, 155 native seeks and 80 matched headers")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
