"""Reconcile original sidecar writes with independently exported virtual FAT files."""
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import argparse
from project_paths import PROJECT_ROOT
from xml.etree import ElementTree as XML

IMAGE = '40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12'
SNAPSHOT = '5163ebf2377ab64ce44be5e2e3fffe0b4332738b8914ccd09616b98960a21889'
BASE = 0x06D00000
CLIP = r'\PRIVATE\M4ROOT\CLIP\C0001M01.XML'
PROFILE = r'\PRIVATE\M4ROOT\MEDIAPRO.XML'


def require(value, message):
    if not value:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def reg(row, name):
    return int(row['regs'][name], 16)


def memory(row, item=0):
    return bytes.fromhex(row['deref'][item]['hex'])


def word(row, offset=0, item=0):
    data = memory(row, item)
    require(len(data) >= offset + 4, 'Incomplete observed guest word')
    return int.from_bytes(data[offset:offset+4], 'little')


def cstring(data):
    value, zero, _ = data.partition(b'\0')
    require(zero, 'Original path or sidecar termination was not observed')
    return value


def chunked(row, pointer, size):
    require(0 < size <= 2048, 'Transfer outside declared observed size')
    start = reg(row, pointer)
    segments = []
    for offset in range(0, size, 256):
        item = row['deref'][offset // 256]
        require(int(item['addr'], 16) == start + offset, 'Wrong observed guest buffer')
        part = bytes.fromhex(item['hex'])
        require(len(part) == 256, 'Incomplete observed guest buffer')
        segments.append(part)
    return b''.join(segments)[:size]


def one(by, key):
    require(len(by[key]) == 1, f'Expected exactly one {key} probe')
    return by[key][0]


def exports(root):
    m4root = root/'export'/'PRIVATE'/'M4ROOT'
    return ((m4root/'CLIP'/'C0001M01.XML').read_bytes(), (m4root/'MEDIAPRO.XML').read_bytes())


def verified_xml(clip, profile):
    clip = XML.fromstring(clip)
    profile = XML.fromstring(profile)
    require(clip.tag.endswith('}NonRealTimeMeta') and profile.tag.endswith('}MediaProfile'), 'Sidecar XML roots differ')
    material, = profile.findall('./{*}Contents/{*}Material')
    info = material.findall('./{*}RelevantInfo')
    duration = int(clip.find('./{*}Duration').attrib['value'])
    video = clip.find('./{*}VideoFormat')
    layout = video.find('./{*}VideoLayout').attrib
    require(duration > 0 and int(material.attrib['dur']) == duration, 'Sidecar durations differ')
    require(material.attrib['umid'] == clip.find('./{*}TargetMaterial').attrib['umidRef'], 'Sidecar material identifiers differ')
    require(material.attrib['uri'] == './CLIP/C0001.MP4' and [r.attrib['uri'] for r in info] ==
            ['./CLIP/C0001M01.XML', './THMBNL/C0001T01.JPG'], 'Original sidecar URI linkage differs')
    require((layout['pixel'], layout['numOfVerticalLine'], layout['aspectRatio']) == ('1920', '1080', '16:9'),
            'Original recording geometry differs')
    require(video.find('./{*}VideoFrame').attrib['formatFps'] == material.attrib['fps'] == '59.94p', 'Original frame-rate linkage differs')
    require(len(profile.findall('./{*}Properties/{*}System')) == 1 and len(profile.findall('./{*}Properties/{*}Attached')) == 1,
            'Original profile properties are incomplete')
    return {'matched_material_identifier': True, 'duration_frames': duration, 'geometry': [1920,1080],
            'fps': '59.94p', 'aspect': '16:9', 'profile_relevant_info_count': len(info)}


def replay_profile(by, target, native):
    ordered = ['profile_backend_seek', 'profile_backend_seek_return', 'profile_backend_write', 'profile_backend_write_return']
    groups = [by[k] for k in ordered]
    require(all(len(group) == 5 for group in groups), 'Original profile write count differs')
    image = bytearray()
    transfers = []
    for seek, sought, write, wrote in zip(*groups, strict=True):
        start = (reg(seek, 'r3') << 32) + reg(seek, 'r2')
        size = reg(write, 'r2')
        owner = reg(seek, 'r0')
        require(owner == reg(write, 'r0') and reg(seek, 'r5') == BASE + 0x6C618D and
                reg(write, 'r5') == BASE + 0x6C623D, 'Unexpected profile provider')
        require(reg(sought, 'r0') == reg(wrote, 'r0') == 0 and word(wrote) == size, 'Profile provider did not return an exact transfer')
        require(write['index'] > sought['index'] > seek['index'] and wrote['index'] > write['index'], 'Profile events are out of order')
        require(int(wrote['deref'][0]['addr'], 16) == reg(write, 'r3'), 'Profile transferred-count pointer differs')
        data = chunked(write, 'r1', size)
        transfer = {'offset': start, 'bytes': size, 'sha256': digest(data), 'provider_rva': '0x6c623c'}
        if native:
            call, = [e for e in by['native_write'] if write['index'] < e['index'] < wrote['index']]
            fs, = [e for e in by['fs_write'] if call['index'] < e['index'] < wrote['index']]
            opened = [e for e in by['native_open_return'] if e['index'] < call['index'] and reg(e, 'r4') == owner and reg(e, 'r0') == 0]
            opened = opened[-1]
            previous = [e for e in by['native_open'] if e['index'] < opened['index'] and reg(e, 'r0') == owner][-1]
            require(cstring(memory(previous)).decode() == PROFILE, 'Profile write was not bound to the named file')
            require(reg(fs, 'r0') == word(opened, 4) and reg(fs, 'r1') == word(opened, 8) == word(call, 8) != 0 and
                    reg(fs, 'r2') == reg(call, 'r1') == reg(write, 'r1') and reg(fs, 'r3') == size,
                    'Profile lower provider handle or data pointer differs')
            require(not any(opened['index'] < e['index'] < fs['index'] and reg(e, 'r0') == owner for e in by['native_close']),
                    'Profile stream was closed before its write')
            if fs.get('deref'):
                require(chunked(fs, 'r2', size) == data, 'Profile lower provider received different bytes')
            transfer['open_mode'] = reg(previous, 'r2')
            transfer['lower_provider_rva'] = '0x49d54c'
        require(start <= len(image), 'Original profile created an unexplained gap')
        image[start:start+size] = data
        transfers.append(transfer)
    require(bytes(image) == target, 'Observed ordered profile write image differs from the exported file')
    if native:
        call = one(by, 'profile_close')
        returned = one(by, 'profile_close_return')
        owner = reg(call, 'r0')
        closed, = [e for e in by['native_close_return'] if call['index'] < e['index'] < returned['index'] and reg(e, 'r4') == owner]
        require(reg(returned, 'r0') == reg(closed, 'r0') == word(closed, 8) == 0, 'Initial profile native close differs')
    return transfers


def replay_clip(by, target, native):
    serialized = one(by, 'clip_serialize_return')
    body = cstring(chunked(serialized, 'r0', 2048))
    require(body == target, 'Original CLIP serializer bytes differ from the exported file')
    if not native:
        return {'serializer_only': True}
    collector = one(by, 'clip_collect_return')
    opened, = [e for e in by['native_open'] if cstring(memory(e)).decode(errors='replace') == CLIP]
    owner = reg(opened, 'r0')
    native_result = [e for e in by['native_open_return'] if e['index'] > opened['index'] and reg(e,'r4') == owner][0]
    handle, fs_context = word(native_result, 8), word(native_result, 4)
    require(reg(native_result, 'r0') == 0 and handle != 0 and word(collector) == len(body) and
            word(collector, item=1) == reg(serialized, 'r0'), 'Original CLIP open or collected buffer differs')
    close, = [e for e in by['native_close'] if e['index'] > opened['index'] and reg(e, 'r0') == owner]
    closed, = [e for e in by['fs_close'] if close['index'] < e['index'] < close['index'] + 4 and
               reg(e, 'r0') == fs_context and reg(e, 'r1') == handle]
    close_result, = [e for e in by['native_close_return'] if closed['index'] < e['index'] < closed['index'] + 4 and reg(e, 'r4') == owner]
    require(word(close, 8) == handle and word(close_result, 8) == reg(close_result, 'r0') == 0,
            'Original CLIP close failed to release the named handle')
    if not by['clip_file_write_call']:
        return {'named_file_open_and_close': True, 'file_provider_write_not_observed': True}
    write = one(by, 'clip_file_write_call')
    wrote = one(by, 'clip_file_write_return')
    require(reg(write, 'r0') == owner and reg(write, 'r1') == reg(serialized, 'r0') and
            reg(write, 'r2') == len(body) and reg(write, 'r5') == BASE + 0x6C629D and word(write, 8) == handle,
            'Original CLIP writer received a different buffer, size or handle')
    lower, = [e for e in by['clip_fs_write'] if write['index'] < e['index'] < wrote['index']]
    require(reg(lower, 'r0') == fs_context and reg(lower, 'r1') == handle and reg(lower, 'r2') == reg(write, 'r1') and
            reg(lower, 'r3') == len(body) and chunked(lower, 'r2', len(body)) == target,
            'Original CLIP lower provider bytes differ from the named file')
    require(reg(wrote, 'r0') == 0 and word(wrote) == len(body) and
            reg(one(by, 'clip_file_complete'), 'r0') == 0, 'Original CLIP transfer count or wrapper status differs')
    return {'named_file_open_and_close': True, 'write_provider_rva': '0x6c629c', 'lower_provider_rva': '0x49d594',
            'transfer_bytes': len(body), 'writer_return': 0, 'open_mode': reg(opened, 'r2')}


def check(root):
    receipt = json.loads((root/'receipt.json').read_bytes())
    original_trace = (root/'trace.jsonl').read_bytes()
    require(receipt['libmpr_sha256'] == IMAGE and receipt['snapshot_sha256'] == SNAPSHOT and receipt['libmpr_base'] == BASE and
            receipt['trace_sha256'] == digest(original_trace), 'QEMU run provenance differs')
    by = defaultdict(list)
    for i, line in enumerate(original_trace.splitlines()):
        row = json.loads(line)
        require(row['type'] == 'probe_hit', 'Unexpected QEMU trace record')
        by[row['id']].append(row | {'index': i})
    clip, profile = exports(root)
    native = bool(by['native_open'])
    return {'trace_sha256': receipt['trace_sha256'], 'trace_events': sum(map(len, by.values())),
            'clip': {'bytes': len(clip), 'sha256': digest(clip)} | replay_clip(by, clip, native),
            'profile': {'bytes': len(profile), 'sha256': digest(profile), 'transfers': replay_profile(by, profile, native)},
            'cross_file_checks': verified_xml(clip, profile)}


LEDGER = PROJECT_ROOT / 'docs/libmpr-map/xavc-stock-sidecar-receipts.json'
LEDGER_SHA256 = '1767fa4b064b6b0a071ea8b32ac8787a55ed7651623417cf812136c2c0306c5d'


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path, nargs='+', help='Ignored stock QEMU sidecar run directories')
    args = parser.parse_args(argv)
    raw = LEDGER.read_bytes().replace(b'\r\n', b'\n')
    require(digest(raw) == LEDGER_SHA256, 'The pinned E9847 capture ledger differs')
    expected = {value['trace_sha256']: value for value in json.loads(raw).values()}
    for run in args.run:
        observed = check(run)
        require(observed == expected.get(observed['trace_sha256']), f'{run}: the original E9847 file joins differ')
    print(f'E9847: confirmed both original XML files in {len(args.run)} independent QEMU observations')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
