"""Exercise the stock file-facing CLIP and MEDIAPRO preconditions offline."""
from hashlib import sha256
from project_paths import PROJECT_ROOT
import json
from struct import pack

from unicorn import UC_PROT_READ, UC_PROT_WRITE
from tools.research import libmpr_media_profile_writer as profile
from tools.research import libmpr_original_logger as orig
from tools.research import libmpr_original_logger_kernel as kernel
from tools.research import libmpr_iflog_contracts as prior
from tools.research.libmpr_avc_entry_producer import SeededMachine
from tools.research.libmpr_process_scope import DEV

TABLE = 0x0A000000
CLIP, CLIP_FILE, MATERIAL = 0x918F9C, 0x90F550, 0x907A98
CANARY = 0xA29B3174


def require(value, detail):
    if not value:
        raise ValueError(detail)


def single(base, name, entry, owner, args, configure, supports, unsupported):
    m = SeededMachine(DEV, base)
    m.uc.mem_map(TABLE, 0x10000, UC_PROT_READ | UC_PROT_WRITE)
    context = profile.FieldRecord(m, 0x100)
    context.write(*owner)
    context.upload()
    output = profile.FieldRecord(m, 0x20)
    for i in range(0, 0x20, 4):
        output.write(i, CANARY)
    output.upload()
    configure(m)
    before = m.read(TABLE, 0x10000)
    if entry == CLIP_FILE:
        log = m.reserve(16)
        prefix = m.reserve(8)
        m.uc.mem_write(prefix, b'E9847\0')
        m.call(0x7CB0A4, (log, prefix, 0))
        m.fixture(0xCF79A0, log)
    if entry == MATERIAL:
        selected = (context.address, output.address, args[0])
    else:
        selected = (context.address,)
    result = m.call(entry, selected)
    require(m.read(TABLE, 0x10000) == before, f'{name} changed its table')
    context.check()
    output.check()
    require(all(p in m.trace for p in supports), f'{name} did not reach its original branch')
    require(not set(unsupported) & set(m.trace), f'{name} reached another writer path')
    expected = 0x67 if entry == MATERIAL else 2
    require(result == expected and result != 0, f'{name} returned {result:#x}; expected {expected:#x}')
    code = [p for p in m.trace if p < 0xD00000]
    return {'base': hex(base), 'case': name, 'entry': hex(entry), 'result': hex(result),
            'original_branch_pcs': list(map(hex, supports)), 'instruction_count': len(m.trace),
            'libmpr_trace_sha256': sha256(pack(f'<{len(code)}I', *code)).hexdigest(),
            'supplied_owner_source_and_output_guards_retained': True}


def setup(m, count=0, flags=0):
    m.put(TABLE, count)
    m.uc.mem_write(TABLE + 0xECB0, bytes((flags,)))


def run(reverse=False):
    result = []
    for base in reversed(profile.LAYOUTS) if reverse else profile.LAYOUTS:
        cases = (
            ('material-index-beyond-count', MATERIAL, (0x2C, TABLE), (1,), setup,
             (0x907A4E, 0x907A52, 0x907A6E, 0x907AEE, 0x907C3C), (0x907914, 0x90A9E0, 0x906D7C)),
            ('material-index-beyond-ceiling', MATERIAL, (0x2C, TABLE), (0x3A96,),
             lambda m: setup(m, count=0x3A96), (0x907A60, 0x907A64, 0x907A6E, 0x907AEE, 0x907C3C),
             (0x907914, 0x90A9E0, 0x906D7C)),
            ('material-blocked-table-zero-index', MATERIAL, (0x2C, TABLE), (0,),
             lambda m: setup(m, flags=1), (0x907A7C, 0x907A82, 0x907A8C, 0x907AEE, 0x907C3C),
             (0x907914, 0x90A9E0, 0x906D7C)),
            ('clip-file-absent-buffer', CLIP_FILE, (0x88, 0), (), setup,
             (0x90F564, 0x90F568, 0x90F56E, 0x90F656, 0x90F65E), (0x90F57C, 0x90F5D2, 0x90F61C)),
        )
        for case in reversed(cases) if reverse else cases:
            result.append(single(base, *case))
    return result



def clip_owner_rejected(base):
    counter = 0x101
    b = orig.LoggerBridge(DEV, counter=counter, provider_base=base)
    owner, out = orig.USER_DATA + 0x10, orig.USER_DATA + 0x110
    ctx, prefix = orig.USER_DATA + 0x210, orig.USER_DATA + 0x290
    b.user.mem_write(prefix, b'E9847\0')
    b.call((b.mpr + 0x7CB0A4) | 1, ctx, prefix, 0, svc_limit=0)
    require(b.words(ctx + 4, 2) == [prefix, 0], 'Original diagnostic context layout differs')
    b.put(b.mpr + 0xCF79A4, ctx)
    b.put(owner - 4, CANARY, 0, 1, CANARY)
    b.put(out - 4, CANARY, CANARY, CANARY, CANARY)
    expected_owner = b.words(owner - 4, 4)
    expected_output = b.words(out - 4, 4)
    sites = (0x918FA6, 0x918FAA, 0x918FB2, 0x918FB8)
    r = b.call((b.mpr + CLIP) | 1, owner, 0, out, out + 4,
               trace_sites=tuple(b.mpr + va for va in sites), svc_limit=3)
    require(r['r0'] == 0xB0100006, 'Original CLIP state result differs')
    require(tuple(e['pc'] - b.mpr for e in r['trace_sites']) == sites, 'Original CLIP state branches differ')
    require(not any(b.trace[b.mpr + va] for va in (0x918FC2, 0x90D7AE, 0x90F848, CLIP_FILE)),
            'CLIP invalid owner invoked an output writer')
    require(b.words(owner - 4, 4) == expected_owner and b.words(out - 4, 4) == expected_output,
            'Original rejected CLIP call changed its records or guards')
    require([e['command'] for e in b.syscalls] == [orig.ALLOC, orig.SYNC_DIRECT, orig.SEND],
            'Original CLIP diagnostic syscall order differs')
    payload = pack('<6H', 0x00DB, 0xFF41, 0x0EA5, 0xB010, 6, 0xBED7)
    worker = b.consume(payload)
    expected_record = pack('<IHHQ', 12, kernel.LOG_ID, 0, kernel.COUNTER_OFFSET + counter) + payload
    require(worker['record'] == expected_record, 'Original CLIP rejection diagnostic differs')
    return {'base': hex(b.mpr), 'case': 'clip-owner-state-unavailable', 'entry': hex(CLIP), 'result': '0xb0100006',
            'original_branch_pcs': list(map(hex, sites)), 'instruction_count': r['instructions'],
            'supplied_owner_source_and_output_guards_retained': True,
            'diagnostic_record_sha256': sha256(worker['record']).hexdigest(),
            'original_diagnostic_ioctls': [hex(e['command']) for e in b.syscalls],
            'original_worker_steps': worker['worker']['instructions']}


LEDGER = PROJECT_ROOT / 'docs/libmpr-map/xavc-stock-sidecar-rejections.json'
LEDGER_SHA256 = 'bf669c91ed855a052e64d39ca379312fbc595cd942916a43fd0dcbf7247009cf'


def main() -> int:
    stored = LEDGER.read_bytes().replace(b'\r\n', b'\n')
    require(sha256(stored).hexdigest() == LEDGER_SHA256, 'The pinned E9847 rejection ledger differs')
    forward, reverse = run(), run(reverse=True)
    require(forward == list(reversed(reverse)), 'Fresh reverse cases drifted')
    clips = [clip_owner_rejected(base) for base in prior.PROVIDER_BASES]
    require(clips == list(reversed([clip_owner_rejected(base) for base in reversed(prior.PROVIDER_BASES)])),
            'Fresh reverse CLIP state cases drifted')
    require(forward + clips == json.loads(stored), 'The original E9847 rejections differ')
    print(f'E9847: {len(forward + clips)} exact original rejection receipts in both traversal orders')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
