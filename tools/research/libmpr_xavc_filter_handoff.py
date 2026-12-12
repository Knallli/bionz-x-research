#!/usr/bin/env python3
"""Verify E9848's pinned stock XAVC filter, recorder, and backend stop observation."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
from struct import unpack

from tools.research import libmpr_process_scope as scope
from tools.research.libmpr_mp4_writers import require
from tools.research.qemu_wbi_media_flows import validate_mp4_clip

EVIDENCE = 'E9848'
LEDGER = scope.MAP / 'xavc-filter-handoff.json'
LEDGER_SHA256 = 'aaeaaaa5fa0ac6a73d5a4a7443237b07ed2fb72ea995fbbeb86a6bada79c3637'
TRACE_SHA256 = '6c302a9c017afd60fc53cb9970c73695bdaaf966cb9d56f7a4798b54804b329b'
CLIP_SHA256 = '5ab21dcddc3882596943a34abae781d012e0c5a80e6cca777d2b54de4b349e67'
IMAGE_SHA256 = '40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12'
SNAPSHOT_SHA256 = '5163ebf2377ab64ce44be5e2e3fffe0b4332738b8914ccd09616b98960a21889'
BASE = 0x06D00000


def register(event, name):
    return int(event['regs'][name], 16)


def words(event, address, count):
    result = [bytes.fromhex(value['hex']) for value in event['deref'] if int(value['addr'], 16) == address]
    require(len(result) == 1 and len(result[0]) >= 4 * count, 'The pinned QEMU memory observation differs')
    return unpack(f'<{count}I', result[0][:4 * count])


def build(trace: Path, clip: Path):
    raw_trace, raw_clip = trace.read_bytes(), clip.read_bytes()
    require(sha256(raw_trace).hexdigest() == TRACE_SHA256 and sha256(raw_clip).hexdigest() == CLIP_SHA256,
            'The input differs from the E9848 original QEMU observation')
    mp4 = validate_mp4_clip(raw_clip)
    require(mp4['bytes'] == 4197977 and mp4['boxes'] == [('ftyp', 28), ('uuid', 148), ('mdat', 4194128),
                                                     ('moov', 2169), ('meta', 1504)], 'The completed original MP4 boxes differ')
    events = [json.loads(line) for line in raw_trace.splitlines()]

    def hit(name, rva, ordinal=1):
        matches = [(index, event) for index, event in enumerate(events) if event['id'] == name and event['hit'] == ordinal]
        require(len(matches) == 1 and int(matches[0][1]['va'], 16) == BASE + rva,
                f'The original {name} trigger did not identify its recorded instruction')
        return matches[0]

    def entry(name, rva, *, caller=None, ordinal=1):
        index, event = hit(name, rva, ordinal)
        if caller is not None:
            require(register(event, 'lr') == BASE + caller + 1, f'The observed {name} call return differs')
        return index, event

    _, manager = entry('manager_construct', 0x3E7B14, caller=0x3E4EFC)
    _, created = entry('filter_construct', 0x6214F8, caller=0x3E7CF4)
    _, vtable = hit('filter_vtable_assign', 0x621516)
    filter_object = register(created, 'r0')
    require(register(vtable, 'r4') == filter_object and register(vtable, 'r3') == BASE + 0xA72860,
            'The original filter vtable or receiver differs')
    sample_first, sample = entry('filter_sample', 0x6229D8, caller=0x5EDD70)
    sample_second, sample_again = entry('filter_sample', 0x6229D8, caller=0x5EDD70, ordinal=2)
    _, sample_open = entry('filter_sample_open', 0x62261C, caller=0x622A8E)
    require(all(register(event, 'r0') == filter_object for event in (sample, sample_again, sample_open)),
            'The sample methods used a different receiver')
    file_argument = register(sample, 'r1')
    require(file_argument == register(sample_again, 'r1'), 'The sample input file argument changed')
    sps_index, sps_wrapper = entry('sps_wrapper', 0x921468, caller=0x94329C)
    _, sps_helper = entry('sps_helper', 0x7E3A4C, caller=0x921498)
    _, recorder = entry('sps_recorder', 0x7DAD3C, caller=0x7E3A7E)
    _, sps = entry('sps', 0x7DAC88, caller=0x7DAC6E)
    require(sample_first < hit('filter_sample_open', 0x62261C)[0] < sps_index < sample_second,
            'The original initial sample/SPS sequence differs')
    sps_owner = register(sps_wrapper, 'r0')
    wrapper = register(sps_helper, 'r0')
    recording = register(recorder, 'r0')
    mp4_handle = register(sps, 'r0')
    recorder_fields = words(recorder, recording, 8)
    require(words(sps_wrapper, sps_owner + 0x19C, 1) == (3,)
            and words(sps_helper, wrapper, 3)[2] == recording
            and (recorder_fields[1], recorder_fields[7]) == (file_argument, mp4_handle),
            'The original SPS chain or recorder object fields differ')

    _, stop = entry('filter_stop', 0x6223BC, caller=0x5EC0A0)
    _, enqueue = hit('filter_stop_enqueue', 0x62027C)
    _, dispatch = hit('filter_stop_dispatch', 0x62028C)
    wait_before, _ = hit('filter_stop_wait', 0x62029A)
    wait_after, wait = hit('filter_stop_wait_return', 0x62029E)
    packet = words(enqueue, register(enqueue, 'r1'), 6)
    worker = words(stop, filter_object + 0x168, 1)[0]
    require(register(stop, 'r0') == filter_object and register(stop, 'r1') == file_argument
            and packet == (0, file_argument, 0x400000, 0, 0, 0)
            and register(dispatch, 'r0') == register(enqueue, 'r0') == worker
            and register(dispatch, 'r1') == 0x1004 and register(dispatch, 'r3') == BASE + 0x5F20B9
            and words(wait, register(wait, 'r7') + 0x1C, 1) == (0x4403,),
            'The original filter stop packet, dispatch, or acknowledgement differs')

    close_start, wrapper_close = entry('recorder_close_wrapper', 0x7E381C, caller=0x922402)
    _, close = entry('recorder_close', 0x7DC4D8, caller=0x7E387A)
    _, pps = entry('pps', 0x7DC7CC, caller=0x7DC7A4)
    _, movie = entry('movie_facade', 0x7EA8F8, caller=0x7DD526)
    _, file = entry('file_movie', 0x7F456E, caller=0x7EA922)
    flush_index, flush = hit('backend_flush_write', 0x7E6218)
    seek_index, seek = hit('backend_final_seek', 0x7E6270)
    wrapper_end, _ = hit('recorder_close_wrapper_return', 0x7E3898)
    require(wait_before < close_start < flush_index < seek_index < wrapper_end < wait_after,
            'The original wrap, flush, seek, and acknowledgement order differs')
    close_fields = words(close, recording, 8)
    require(register(wrapper_close, 'r0') == wrapper and register(wrapper_close, 'r4') == sps_owner
            and register(close, 'r0') == recording and register(pps, 'r0') == register(movie, 'r0') == mp4_handle
            and (close_fields[1], close_fields[7]) == (file_argument, mp4_handle)
            and words(movie, mp4_handle, 3)[2] == register(file, 'r0'),
            'The native close chain used a different recorder, MP4 handle, or file object')

    native_object = register(flush, 'r0')
    native_controller = words(flush, native_object, 2)[1]
    require(native_object == register(seek, 'r0') and register(flush, 'r1') == register(seek, 'r1') == file_argument
            and register(flush, 'r3') == 0xE59 and words(flush, native_object, 1) == (BASE + 0xB1A480,)
            and register(flush, 'r5') == BASE + 0x7E1B7B and register(seek, 'r3') == BASE + 0x7E1B97,
            'The original native vtable, flush write and final seek handoff differs')
    for index, name, rva, caller in ((flush_index, 'backend_write_impl', 0x49D594, 0x7E621A),
                                      (seek_index, 'backend_seek_impl', 0x49C9B6, 0x7E6272)):
        event = events[index + 1]
        require(event['id'] == name and int(event['va'], 16) == BASE + rva
                and register(event, 'lr') == BASE + caller + 1
                and register(event, 'r0') == native_controller and register(event, 'r1') == file_argument,
                'The original virtual provider did not enter the expected write or seek implementation')
    sites = {
        'filter_stop_dispatch_return': 0x62028E, 'filter_stop_wait_return': 0x62029E,
        'filter_stop_worker_status': 0x6202B6, 'filter_stop_boundary_return': 0x6202B2,
        'filter_stop_return': 0x62252C, 'filter_stop_caller_return': 0x5EC0A0,
        'moov_return': 0x7F460C, 'movie_facade_return': 0x7EA922, 'movie_return': 0x7DD526,
        'backend_flush_write_return': 0x7E621A, 'backend_final_seek_return': 0x7E6272,
        'recorder_close_wrapper_return': 0x7E3898,
    }
    returns = {name: {'rva': va, 'status': register(hit(name, va)[1], 'r0')} for name, va in sites.items()}
    require(all(row['status'] == 0 for row in returns.values()), 'A stop endpoint did not return zero')
    return {'schema': 'libmpr-xavc-filter-handoff-v1', 'evidence': EVIDENCE, 'image_sha256': IMAGE_SHA256,
            'snapshot_sha256': SNAPSHOT_SHA256, 'trace_sha256': TRACE_SHA256, 'clip_sha256': CLIP_SHA256,
            'clip_bytes': mp4['bytes'], 'boxes': mp4['boxes'], 'qemu_movie_codec_hle': True,
            'manager_object': register(manager, 'r0'), 'manager_callback_rva': register(manager, 'r2') - BASE - 1,
            'filter_object': filter_object, 'filter_vtable_rva': 0xA72860, 'file_argument': file_argument,
            'sps_owner': sps_owner, 'recorder_wrapper': wrapper, 'recorder_object': recording, 'mp4_handle': mp4_handle,
            'file_object': register(file, 'r0'), 'stop_worker': worker, 'stop_event': 0x1004, 'stop_ack': 0x4403,
            'stop_packet_words': list(packet), 'backend_object': native_object, 'backend_controller': native_controller,
            'backend_write_bytes': 0xE59, 'backend_write_rva': 0x49D594, 'backend_seek_rva': 0x49C9B6,
            'original_return_statuses': returns}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('record', 'verify'))
    parser.add_argument('--trace', type=Path, required=True)
    parser.add_argument('--clip', type=Path, required=True)
    parser.add_argument('--ledger', type=Path, default=LEDGER)
    args = parser.parse_args()
    if args.action == 'verify':
        stored = args.ledger.read_bytes().replace(b'\r\n', b'\n')
        require(sha256(stored).hexdigest() == LEDGER_SHA256, 'The pinned XAVC stop observation differs')
    data = (json.dumps(build(args.trace, args.clip), sort_keys=True, indent=2) + '\n').encode()
    if args.action == 'record':
        with args.ledger.open('xb') as receipt:
            receipt.write(data)
    else:
        require(data == stored, 'The original stop observation differs from the pinned receipt')
    print(f'{args.action}: {sha256(data).hexdigest()}')


if __name__ == '__main__':
    main()
