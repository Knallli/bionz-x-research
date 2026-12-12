"""Replay stock ARM loader TLS layout and the original libc TLS data relocations."""
from __future__ import annotations
from hashlib import sha256
from pathlib import Path
from struct import pack

from tools.research import elf_plt_providers as plt
from tools.research import libmpr_binding_replay as stock
from tools.research import libmpr_process_scope as scope

TLS_LAYOUT = 0xCF4D
REL_ENTRY = 0x8628
TLS_SLOTS = (0xF6034, 0xF6038, 0xF6054, 0xF605C, 0xF60D4, 0xF60D8, 0xF6118, 0xF6140, 0xF6148, 0xF6168)
REQUESTS = ((0xF46D4, 0, 23), (0xF46D8, 379, 2), *((va, 0, 19) for va in TLS_SLOTS))


def require(value: object, message: str) -> None:
    if not value:
        raise ValueError(message)


def replay_layout(tree: Path, reverse: bool = False) -> dict:
    p = stock._Probe(tree)
    rtld_global = plt.LDBASE + p.loader.defined()['_rtld_global']['value']
    libc = p.elfs['libc.so.6']
    lib_base = p.bases['libc.so.6']
    lib_map = p.maps['libc.so.6']
    maps = ['im.elf']
    segments = {}
    for name in p.scope_labels[0]:
        ph = next((seg for seg in p.elfs[name].e.iter_segments() if seg['p_type'] == 'PT_TLS'), None)
        if ph is None:
            continue
        segments[name] = ph
        maps.append(name)
    size = len(maps)
    head = p.reserve(8 + size*8)
    p.words(head, size, 0)
    next_offset = 8
    oracle = {}
    for i, name in enumerate(maps):
        address = p.maps[name]
        p.words(head + 8 + i*8, 0, address)
        if name in segments:
            ph = segments[name]
            first = ph['p_vaddr'] & (ph['p_align']-1)
            p.words(address+0x224, p.bases[name]+ph['p_vaddr'], ph['p_filesz'], ph['p_memsz'], ph['p_align'], first, 0, i)
            assigned = stock.align(next_offset-first, ph['p_align']) + first
            oracle[name] = assigned
            next_offset = assigned + ph['p_memsz']
        else:
            p.words(address+0x224, 0, 0, 0, 1, 0, 0)
    p.words(rtld_global+0x7E8, head)
    error = p.call(plt.LDBASE+TLS_LAYOUT, (), 10000)
    result = {name: p.read_word(p.maps[name]+0x238) for name in maps}
    layout = {'actual': result, 'expected': oracle, 'instruction_count': p.instructions,
              'error': str(error) if error else None, 'pc': hex(p.reg(p.a.UC_ARM_REG_PC)),
              'rtld_global': hex(rtld_global), 'rtld_global_ro': hex(plt.LDBASE+p.loader.defined()['_rtld_global_ro']['value'])}
    require(not error and p.reg(p.a.UC_ARM_REG_PC) == plt.RT and all(result[name] == exp for name, exp in oracle.items()),
            f'Original loader initial static TLS layout differs: {layout}')

    require(all(row in libc.rel_dyn for row in REQUESTS), 'Actual libc TLS relocations differ')
    order = reversed(REQUESTS) if reverse else REQUESTS
    rel = b''.join(pack('<II', va, (index << 8) | kind) for va, index, kind in order)
    table = p.reserve(len(rel))
    p.engine.mem_write(table, rel)
    for field, number, value in ((0x64, 17, table), (0x68, 18, len(rel))):
        at = p.reserve(8)
        p.words(at, number, value)
        p.words(lib_map+field, at)
    scope_address = p.read_word(p.maps['libmpr.so']+0x1CC)
    p.words(lib_map+0x1CC, scope_address)
    p.words(lib_map+0x7C, 0)
    p.words(lib_map+0xBC, 0)
    state = p.engine.mem_read(lib_map+0x194, 1)[0]
    p.engine.mem_write(lib_map+0x194, bytes([state & ~4]))
    vas = {va for va, _, _ in REQUESTS}
    require({va for va, symbol, kind in libc.rel_dyn if symbol == 0 and kind == 19} == set(TLS_SLOTS),
            'Original libc local TLS relocation population differs')
    # The reused fatal-path fixture applies one TLS word first. Restore exact ELF REL addends.
    for va in vas:
        p.words(lib_base+va, scope.word(libc, va))
    before = {va: p.read_word(lib_base+va) for va in vas}
    observed = []

    def write(cpu, _access, address, width, value, _):
        if address-lib_base in vas:
            observed.append([cpu.reg_read(p.a.UC_ARM_REG_PC)-plt.LDBASE, address-lib_base, width, value])

    watcher = p.engine.hook_add(p.u.UC_HOOK_MEM_WRITE, write)
    error = p.call(plt.LDBASE+REL_ENTRY, (lib_map, scope_address, 0, 0), 30_000)
    p.engine.hook_del(watcher)
    after = {va: p.read_word(lib_base+va) for va in vas}
    normalized = {va: val - lib_base if va < 0xF6034 else val for va, val in after.items()}
    relocations = {'before': before, 'after': normalized, 'observed': sorted([pc, va, width, normalized[va]] for pc, va, width, _ in observed),
                   'instruction_count': p.instructions, 'error': str(error) if error else None, 'pc': hex(p.reg(p.a.UC_ARM_REG_PC)),
                   'lookup': p.actual_lookup}
    require(not error and p.reg(p.a.UC_ARM_REG_PC) == plt.RT and len(observed) == len(REQUESTS)
            and all(width == 4 and after[va] == value for _, va, width, value in observed)
            and normalized[0xF46D4] == before[0xF46D4] and normalized[0xF46D8] == libc.defined()['_res']['value']
            and all(normalized[va] == before[va]+result['libc.so.6'] for va in TLS_SLOTS),
            f'Original libc TLS relocations differ: {relocations}')

    p.words(rtld_global+0x7E4, len(maps)-1)
    template_source = {name: bytes(p.engine.mem_read(p.bases[name]+ph['p_vaddr'], ph['p_filesz'])) if ph['p_filesz'] else b''
                       for name, ph in segments.items()}
    thread_image = bytearray(b'\xA7' * (next_offset+8))
    p.engine.mem_write(plt.TP, bytes(thread_image))
    slot_storage = p.reserve(8*(size+2))
    dtv = slot_storage + 8
    p.words(slot_storage, size+1, 0)
    p.words(plt.TP, dtv, 0)
    error = p.call(plt.LDBASE+0xD411, (plt.TP,), 10000)
    expected_tpl = bytearray(pack('<II', dtv, 0))+thread_image[8:]
    template_details = {}
    for i, name in enumerate(maps[1:], 1):
        ph = segments[name]
        start = result[name]
        actual = bytes(p.engine.mem_read(plt.TP+start, ph['p_memsz']))
        template = template_source[name]+bytes(ph['p_memsz']-ph['p_filesz'])
        expected_tpl[start:start+len(template)] = template
        require(actual == template and p.read_word(dtv+8*i) == plt.TP+start, 'Original initial TLS bytes or DTV slot differ')
        if name == 'libc.so.6':
            template = pack('<II', normalized[0xF46D4], normalized[0xF46D8])+template[8:]
        template_details[name] = {'offset': start, 'init_size': ph['p_filesz'], 'size': ph['p_memsz'], 'sha256': sha256(template).hexdigest()}
    require(not error and p.reg(p.a.UC_ARM_REG_PC) == plt.RT and p.reg(p.a.UC_ARM_REG_R0) == plt.TP
            and bytes(p.engine.mem_read(plt.TP,len(expected_tpl))) == expected_tpl,
            'Original initial TLS image or guards differ')
    return {'layout': layout, 'relocations': relocations,
            'tls_initialization': {'instruction_count': p.instructions, 'modules': template_details}}
