"""Verify native AVC width admission and original ILCE-6400 MP4 stbl output."""
import argparse
from hashlib import sha256
from pathlib import Path
from struct import pack
import json

from tools.research import libmpr_avc_entry_producer as producer
from tools.research import libmpr_mp4_writers as w
from tools.research import libmpr_object_replay as ob
from tools.research import libmpr_process_scope as p


class Machine(producer.SeededMachine):
    """Supply stack arguments and retain original allocator and producer state."""

    def call(self, entry, args, stack=()):
        self.put(ob.STACK_INIT, *(stack + (0,) * (8 - len(stack))))
        return super().call(entry, args)


def expected_visual(m, width, height, config, sps, pps):
    def units(values):
        return b''.join(pack('>H', len(payload)) + payload for payload in values)

    avcc = w.box(b'avcC', bytes((1, *config[:3], 0xFC | config[3], 0xE0 | len(sps)))
                 + units(sps) + bytes((len(pps),)) + units(pps))
    literal = m.word(m.base + 0x827D9C)
    assert literal == m.base + 0xB1CC64
    name = m.read(literal, 11)
    assert name[10] == 0 and 0 not in name[:10]
    comp = bytes((10,)) + name[:10] + bytes(21)
    visual = w.box(b'avc1', bytes(6) + pack('>H', 1) + bytes(16)
                   + pack('>HHII4xH', width, height, 0x480000, 0x480000, 1)
                   + comp + pack('>HH', 24, 0xFFFF) + avcc)
    return visual, avcc


def track_fixture(m):
    io = m.reserve(0x38)
    selector = m.reserve(0x10)
    file = m.reserve(0x40)
    movie = m.reserve(0x70)
    track = m.reserve(0x170)
    reference = m.reserve(0x30)
    m.put(file, io)
    m.put(file + 0x38, movie)
    m.put(movie + 0x60, track)
    m.put(track + 0xA0, 0x76696465)
    m.put(track + 0xC4, reference)
    assert m.call(0x7E8B6C, (io,)) == 0
    m.put(selector, 1)
    return file, track, io, selector, reference


def controls(m):
    file, track, io, selector, reference = track_fixture(m)
    template = m.reserve(0x14)
    number = m.reserve(4)
    config = m.reserve(16)
    unit = m.reserve(8)
    source = m.reserve(4)
    final = m.reserve(0x18)
    t = pack('<II6H', 2, 1, 1620, 1080, 0x48, 0, 0x48, 0)
    m.uc.mem_write(template, t)
    m.put(number, 0xADADADAD)
    m.put(unit, source, 4)
    m.uc.mem_write(source, b'\x67ABC')
    rows = {}

    def reject(name, fn, args, expected, stack=()):
        top = m.word(m.arena + 0x30)
        status = m.call(fn, args, stack)
        assert status == expected, (name, hex(status), hex(expected))
        assert m.word(m.arena + 0x30) == top, name
        rows[name] = {'status': status, 'instructions': len(m.trace)}

    reject('geometry-track-index-zero', 0x7F52D4, (file, 0, template, number), 1)
    m.put(track + 0xA0, 0x736F756E)
    reject('geometry-non-video', 0x7F52D4, (file, 1, template, number), 2)
    m.put(track + 0xA0, 0x76696465)
    m.put(track + 0xC4, 0)
    reject('geometry-absent-data-reference', 0x7F52D4, (file, 1, template, number), 2)
    assert m.word(number) == 0xADADADAD and m.read(track + 0xD0, 8) == bytes(8)
    m.put(track + 0xC4, reference)
    assert m.call(0x7F52D4, (file, 1, template, number)) == 0 and m.word(number) == 1
    entry = m.word(track + 0xD0)
    reject('config-missing-entry', 0x7F6412, (file, 1, 2, config), 0x200)
    reject('sps-missing-config', 0x7F647E, (file, 1, 1, unit), 2)
    reject('pps-missing-config', 0x7F6542, (file, 1, 1, unit), 2)
    assert m.word(entry + 0x44) == 0
    m.uc.mem_write(config, bytes((1, 66, 0, 31, 4)))
    reject('bad-length-selector', 0x7F6412, (file, 1, 1, config), 1)
    assert m.word(entry + 0x44) == 0
    m.uc.mem_write(config, bytes((1, 66, 0, 31, 3)))
    assert m.call(0x7F6412, (file, 1, 1, config)) == 0
    child = m.word(entry + 0x44)
    snap = m.read(child, 0x28)
    m.put(unit, 0, 4)
    reject('sps-null-with-length', 0x7F647E, (file, 1, 1, unit), 1)
    reject('pps-null-with-length', 0x7F6542, (file, 1, 1, unit), 1)
    assert m.read(child, 0x28) == snap
    reject('translate-null-selector', 0x82E884, (io, 0, 0, track + 0xCC), 1, (final,))
    assert m.read(final, 0x18) == bytes(0x18)
    m.uc.mem_write(m.buffer, b'\xa7' * 0x1000)
    reject('write-null-descriptor', 0x82E7D4, (io, selector, m.stream, 0), 1, (0, 0, 0, 0, 0))
    assert m.read(m.buffer, 0x1000) == b'\xa7' * 0x1000 and m.word(m.stream + 0x20) == 0
    return rows


def build(m, cases, prefix=0):
    file, track, io, selector, _reference = track_fixture(m)
    intermediate = track + 0xCC
    final = m.reserve(0x18)
    count = m.reserve(8)
    accumulator = m.reserve(8)
    m.put(m.stream + 8, 2)
    m.put(m.stream + 0x20, prefix)
    m.put(accumulator, 19, 0)
    descriptions = []
    geometry_instructions, configuration_instructions, append_instructions = [], [], []
    for i, (width, height, config, sps, pps) in enumerate(cases):
        frame = m.reserve(0x14)
        num = m.reserve(4)
        m.uc.mem_write(frame, pack('<II6H', 2, 1, width, height, 0x48, 0, 0x48, 0))
        r = m.call(0x7F52D4, (file, 1, frame, num))
        assert r == 0, (hex(r), [hex(pc) for pc in m.trace[-60:]])
        assert m.word(num) == i + 1 and m.trace.count(0x827CE0) == m.trace.count(0x8280F0) == 1
        geometry_instructions.append(len(m.trace))
        entry = m.word(intermediate + 8)
        assert m.read(entry + 0xE, 4) == pack('<HH', width, height)
        assert m.word(entry + 0x44) == 0
        config_input = m.reserve(0x10)
        m.uc.mem_write(config_input, bytes((1, *config)))
        assert m.call(0x7F6412, (file, 1, i + 1, config_input)) == 0
        assert m.trace.count(0x8289D6) == 1
        parameters = m.word(entry + 0x44)
        assert m.read(parameters, 5) == bytes((1, *config))
        assert m.read(parameters + 0x8, 0x10) == bytes(0x10)
        configuration_instructions.append(len(m.trace))
        for fn, offset, units in ((0x7F647E, 0x8, sps), (0x7F6542, 0x10, pps)):
            for payload in units:
                sample = m.reserve(max(len(payload), 1))
                unit_input = m.reserve(8)
                if payload:
                    m.uc.mem_write(sample, payload)
                m.put(unit_input, sample, len(payload))
                assert m.call(fn, (file, 1, i + 1, unit_input)) == 0
                assert m.trace.count(0x828A6C) == m.trace.count(0x8195B0) == 1
                tail = m.word(parameters + offset + 4)
                copied = m.word(tail)
                assert m.word(tail + 8) == len(payload) and m.word(tail + 0xC) == m.word(tail + 0x10) == 0
                if payload:
                    assert copied != sample and m.read(copied, len(payload)) == payload
                    m.uc.mem_write(sample, bytes([0xAE]) * len(payload))
                else:
                    assert copied == 0
                append_instructions.append({'entry': fn, 'bytes': len(payload), 'instructions': len(m.trace)})
        descriptions.append(expected_visual(m, width, height, config, sps, pps))
    r = m.call(0x82E884, (io, selector, 0, intermediate), (final,))
    assert r == 0, (hex(r), [hex(pc) for pc in m.trace[-60:]])
    translate_instructions = len(m.trace)
    assert m.trace.count(0x82C9F6) == m.trace.count(0x82AB94) == len(cases)
    expected = w.box(b'stsd', pack('>II', 0, len(cases)) + b''.join(vis for vis, _ in descriptions))
    assert m.word(final) == len(expected) and m.word(final + 4) == 0, (m.word(final), len(expected))
    entry = m.word(final + 0xC)
    for (width, height, _, _, _), (vis, avcc) in zip(cases, descriptions):
        assert m.word(entry) == 2 and m.word(entry+8) == len(vis)
        assert m.read(entry + 0x1A, 4) == pack('<HH', width, height)
        assert m.word(m.word(entry + 0x50)) == len(avcc)
        entry = m.word(entry + 0x68)
    assert entry == 0
    m.uc.mem_write(m.buffer, b'\xa7' * 0x1000)
    r = m.call(0x82E7D4, (io, selector, m.stream, 0), (prefix, 0, final, count, accumulator))
    assert r == 0
    assert m.word(count) == len(expected) and m.word(count + 4) == 0
    assert m.word(accumulator) == len(expected) + 19 and m.word(accumulator + 4) == 0
    actual = m.read(m.buffer + prefix, m.word(m.stream + 0x20) - prefix)
    w.require(actual == expected, "The original stsd byte oracle differs")
    assert m.read(m.buffer, 0x1000) == b'\xa7'*prefix + expected + b'\xa7'*(0x1000 - prefix - len(expected))
    assert all(m.trace.count(pc) == len(cases) for pc in (0x82E008, 0x82C624, 0x82AAEC, 0x82A888))
    write_instructions = len(m.trace)
    stbl = m.reserve(0x90)
    stbl_expected = w.box(b'stbl', expected + w.box(b'stts', bytes(8)) + w.box(b'stsc', bytes(8))
                          + w.box(b'stsz', bytes(12)) + w.box(b'stco', bytes(8)))
    r = m.call(0x824642, (io, selector, track, stbl))
    assert r == 0, (hex(r), [hex(pc) for pc in m.trace[-60:]])
    assert m.trace.count(0x82E884) == m.trace.count(0x836C04) == m.trace.count(0x82E7D4) == 1
    assert m.word(stbl) == len(stbl_expected), (m.word(stbl), len(stbl_expected))
    assert m.word(stbl + 8) == len(expected)
    stbl_build_instructions = len(m.trace)
    m.put(m.stream + 0x20, prefix)
    m.put(count, 0, 0)
    m.put(accumulator, 19, 0)
    m.uc.mem_write(m.buffer, b'\xa7' * 0x1000)
    r = m.call(0x836EF4, (io, selector, m.stream, 0), (prefix, 0, stbl, count, accumulator))
    assert r == 0, (hex(r), [hex(pc) for pc in m.trace[-60:]])
    stbl_actual = m.read(m.buffer + prefix, m.word(m.stream + 0x20) - prefix)
    w.require(stbl_actual == stbl_expected, "The original stbl byte oracle differs")
    assert m.trace.count(0x836C04) == m.trace.count(0x82E7D4) == 1
    assert m.word(count) == len(stbl_expected) and m.word(count + 4) == 0
    assert m.word(accumulator) == len(stbl_expected) + 19 and m.word(accumulator + 4) == 0
    assert m.read(m.buffer, 0x1000) == b'\xa7'*prefix + stbl_expected + b'\xa7'*(0x1000 - prefix - len(stbl_expected))
    return {'size': len(expected), 'sha256': sha256(expected).hexdigest(), 'prefix': prefix,
            'geometry_instructions': geometry_instructions, 'configuration_instructions': configuration_instructions,
            'append_instructions': append_instructions, 'translate_instructions': translate_instructions,
            'write_instructions': write_instructions, 'stbl_bytes': len(stbl_expected),
            'stbl_sha256': sha256(stbl_expected).hexdigest(), 'stbl_build_instructions': stbl_build_instructions,
            'stbl_write_instructions': len(m.trace)}


START = 0x7DA708
ADMIT = 0x7DA810
REJECT = 0x7DA80A
WIDTHS = (480, 640, 800, 1280, 1440, 1920, 3840, 1620, 3240)


def width_guard(m, width, media):
    """Stop before mode-specific construction or the unrelated diagnostic sink."""
    fit = width not in (1620, 3240)
    recorder = m.reserve(0x2500)
    media_fields = m.reserve(0x10)
    m.fixture(0xCED798, m.reserve(0x20))
    m.put(recorder, media_fields)
    m.put(media_fields + 0xC, media)
    m.put(recorder + 0x60, 3)
    m.uc.mem_write(recorder + 0x64, pack('<HH', width, 1080))
    m.put(recorder + 0x104, 1)
    m.put(ob.STACK_INIT, 0, 0, 0, 0)
    cpu, arm = m.uc, m.arm
    for number, value in enumerate((recorder, 0, 0, 0)):
        cpu.reg_write(getattr(arm, f'UC_ARM_REG_R{number}'), value)
    for name, value in ob.MARKERS.items():
        cpu.reg_write(getattr(arm, f'UC_ARM_REG_{name.upper()}'), value)
    cpu.reg_write(arm.UC_ARM_REG_SP, ob.STACK_INIT)
    cpu.reg_write(arm.UC_ARM_REG_LR, ob.SENTINEL | 1)
    cpu.reg_write(arm.UC_ARM_REG_CPSR, m.cpsr0)
    read_media = []

    def read_mode(_cpu, _access, addr, size, _value, _data):
        read_media.append((addr - media_fields, size))

    def stop(uc, _pc, _width, _data):
        uc.emu_stop()

    for va in ADMIT, REJECT:
        cpu.hook_add(m.unicorn.UC_HOOK_CODE, stop, begin=m.base + va, end=m.base + va)
    cpu.hook_add(m.unicorn.UC_HOOK_MEM_READ, read_mode, begin=media_fields + 12, end=media_fields + 15)
    m.trace.clear()
    m.stop_reason = None
    cpu.emu_start((m.base + START) | 1, ob.SENTINEL, count=20_000)
    stopped = cpu.reg_read(arm.UC_ARM_REG_PC) - m.base
    frame = cpu.reg_read(arm.UC_ARM_REG_R7)
    observed = m.read(frame, 0x14)
    assert stopped == (ADMIT if fit else REJECT) and m.stop_reason is None
    assert observed[:12] == pack('<IIHH', 2, 1, width, 1080)
    assert not read_media and 0x7DA89A not in m.trace and 0x7DAB30 not in m.trace
    assert m.trace.count(0x7DA778) == 1 and m.trace.count(0x7DA77E) == 1
    assert m.trace.count(0x7DA788) == 1 and m.trace.count(0x7DA782) == 1
    metrics = {'width': width, 'media_word': media, 'status': 'admitted' if fit else 'rejected', 'stop_va': stopped,
               'instructions': len(m.trace), 'width_dispatch_pcs': [pc for pc in m.trace if 0x7DA784 <= pc <= 0x7DA810]}
    if fit:
        vertical = 0x60 if width == 1440 else 0x48
        assert observed[12:] == pack('<HHHH', 0x48, 0, vertical, 0)
        assert 0x7DA802 not in m.trace
        metrics['resolution_halves'] = [0x48, 0, vertical, 0]
    else:
        pc_site = m.word(m.base + 0x7DA9C8)
        error_arg = cpu.reg_read(arm.UC_ARM_REG_R2)
        assert pc_site == error_arg == 0xB0810001
        assert 0x7DA802 in m.trace and 0x7DA808 in m.trace
        metrics['diagnostic_code_arg'] = error_arg
        metrics['diagnostic_line_arg'] = cpu.reg_read(arm.UC_ARM_REG_R1)
    return metrics


EVIDENCE = "E9830"
LEDGER = p.MAP / "recorder-avc-stbl-contract.json"
LEDGER_SHA256 = "421e6079764996849b5daee73d0d53def6933fd771e1b72e232758374ce53ee8"


def ordered_indices(size, reverse):
    return range(size - 1, -1, -1) if reverse else range(size)


def run_replay(tree: Path, reverse: bool = False) -> dict:
    if not __debug__:
        raise RuntimeError("The replay requires Python assertions enabled")
    sps, pps = b"\x67\x42\0\x1f", b"\x68\xce\x06\xe2"
    cases = (
        [(1920, 1080, (66, 0, 31, 3), (), ())],
        [(1620, 1080, (66, 0, 31, 3), (sps,), (pps,))],
        [(3240, 2160, (77, 208, 51, 1), (sps, b"\x67\x64\0\x28"), (pps, b"\x68\xeb\x73"))],
        [(0x8123, 0xABCD, (100, 8, 40, 0), (b"\x67",), (b"\x68", b"\x68\x01")),
         (1620, 1080, (66, 0, 31, 3), (sps,), (pps,))],
    )
    guard_inputs = tuple((width, media) for media in (0x58415643, 0x4D534E56) for width in WIDTHS)
    layouts = {}
    for base in (reversed(w.BASES) if reverse else w.BASES):
        samples = {i: build(Machine(tree, base), cases[i], 32 if i >= 2 else 0)
                   for i in ordered_indices(len(cases), reverse)}
        guards = {i: width_guard(Machine(tree, base), *guard_inputs[i])
                  for i in ordered_indices(len(guard_inputs), reverse)}
        layouts[hex(base)] = {"samples": samples, "controls": controls(Machine(tree, base)), "width_guard": guards}
    w.require(layouts[hex(w.BASES[0])] == layouts[hex(w.BASES[1])], "Replay outputs differ across load bases")
    return {"evidence": EVIDENCE, "schema": 1, "image_sha256": producer.IMAGE_SHA256, "layouts": layouts}


def canonical_json(data: dict) -> bytes:
    return (json.dumps(data, sort_keys=True, indent=2) + "\n").encode("utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("record", "verify"))
    parser.add_argument("--tree", type=Path, default=p.DEV)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "record" and args.ledger.exists():
        raise ValueError(f"Refusing to overwrite an existing receipt at {args.ledger}")
    if args.command == "verify":
        expected = args.ledger.read_bytes().replace(b"\r\n", b"\n")
        w.require(sha256(expected).hexdigest() == LEDGER_SHA256, "The pinned recorder AVC receipt differs")
    data = canonical_json(run_replay(args.tree, args.reverse))
    if args.command == "record":
        with args.ledger.open("xb") as output:
            output.write(data)
    else:
        w.require(expected == data, "The original MP4 and width-guard receipts differ")
    print(f"{EVIDENCE} {args.command} {sha256(data).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
