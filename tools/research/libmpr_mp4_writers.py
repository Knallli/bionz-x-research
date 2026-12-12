"""Replay original ILCE-6400 in-memory MP4 track and video sample-entry writers."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path
from struct import pack, unpack
import json
from tools.research import elf_linked_specs as linked
from tools.research import libmpr_object_replay as execution
from tools.research import libmpr_tag_consumers as tags

EVIDENCE = "E9816"
LEDGER = tags.MAP / "mp4-writer-contracts.json"
LEDGER_SHA256 = "a76b6304d778cba23b200f006b31c1d81a37fab27707ecd25e46afc1f5b19063"
BASES = (0x02000000, 0x06000000)
MEMORY = 0x08100000
MEMCPY = 0x020601C0
MEMSET = 0x0205FA10


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def box(fourcc: bytes, payload: bytes) -> bytes:
    return pack('>I4s', len(payload) + 8, fourcc) + payload


class Machine(execution.ObjectMachine):
    """Run original linked MP4 writers against a declared memory stream."""

    def __init__(self, tree: Path, base: int) -> None:
        image = linked.LinkedImage(tree, linked.TARGETS["libmpr"], target_base=base)
        linked.check_providers(image,tags.MAP)
        super().__init__(image)
        self.base = base
        self.alloc = MEMORY
        self.uc.mem_map(MEMORY, 0x10000, self.unicorn.UC_PROT_READ | self.unicorn.UC_PROT_WRITE)
        self.fixture(0xCEDAA8, self.reserve(0x100))
        self.fixture(0xCEDAA4, self.reserve(0x100))
        self.context = self.reserve(0x100)
        self.stream = self.reserve(0x100)
        self.buffer = self.reserve(0x1000)
        self.put(self.context, self.stream)
        self.put(self.stream, 1)
        self.put(self.stream + 0x14, 0x1000, self.buffer)
        self.trace = []
        self.libc = image.by_name["libc.so.6"]
        self.uc.hook_add(self.unicorn.UC_HOOK_CODE, self.observe)
        self.uc.hook_add(self.unicorn.UC_HOOK_CODE, self.refuse_helper,
                         begin=linked.KUSER_LOW, end=linked.KUSER_HIGH - 1)

    def reserve(self, size: int) -> int:
        start = self.alloc
        self.alloc += (size + 15) & -16
        require(self.alloc < MEMORY + 0xD000, "MP4 fixture exceeds the declared arena")
        return start

    def fixture(self, va: int, value: int) -> None:
        address = self.base + va
        self.put(address, value)
        page, offset = divmod(address, 0x1000)
        self.image.mem[page][offset:offset + 4] = pack("<I", value)

    def put(self, address: int, *values: int) -> None:
        self.uc.mem_write(address, pack(f"<{len(values)}I", *values))

    def read(self, address: int, size: int) -> bytes:
        return bytes(self.uc.mem_read(address, size))

    def word(self, address: int) -> int:
        return unpack("<I", self.read(address, 4))[0]

    def call(self, entry: int, args: tuple[int, ...], stack: tuple[int, ...] = ()) -> int:
        self.trace.clear()
        status = self.run_profile(entry, "args-zero", args=args, stack_args=stack)
        require(status == "R", f"Writer {entry:#x} stopped with {status} at {list(map(hex, self.trace[-16:]))}")
        return self.uc.reg_read(self.arm.UC_ARM_REG_R0)

    def observe(self, _uc, pc, _size, _user) -> None:
        if self.base <= pc < self.base + 0xD00000:
            self.trace.append(pc - self.base)
        elif self.libc.base <= pc < self.libc.base + 0x100000:
            self.trace.append(0x2000000 + pc - self.libc.base)
        else:
            self.trace.append(pc)

    def refuse_helper(self, cpu, _pc, _width, _data):
        self.stop_reason = "unexpected modeled kernel helper"
        cpu.emu_stop()

    def _clear_itstate(self):
        pass


def visual(m, width, height, child=None):
    entry = m.reserve(0x50)
    record = m.reserve(0x46)
    compressor = b'\x09Test H264' + bytes(22)
    m.uc.mem_write(record, pack('<HHIIIHHIIIH', 0, 0, 0, 0, 0, width, height,
                                 0x480000, 0x480000, 0, 1) + compressor + pack('<HH', 24, 0xFFFF))
    suffix = child[1] if child else b''
    m.uc.mem_write(entry, pack('<II6xH', 86 + len(suffix), 0x61766331, 1))
    m.put(entry + 0x10, 0x76696465)
    m.put(entry + 0x24, record)
    if child:
        m.put(entry + 0x2c, child[0])
    expected = box(b'avc1', bytes(6) + pack('>H', 1) + bytes(16) + pack('>HHII4xH', width, height,
                   0x480000, 0x480000, 1) + compressor + pack('>HH', 24, 0xFFFF) + suffix)
    return entry, expected


def tkhd(m, version, width, height, prefix, missing=None):
    io = m.reserve(0x38)
    selector = m.reserve(0x10)
    descriptor = m.reserve(0x68)
    written_out = m.reserve(8)
    accumulated = m.reserve(8)
    flags = 0x030507
    timestamps = (0x12345678, 0x23456789, 0x3456789A)
    if version:
        timestamps = tuple(value + ((i + 1) << 32) for i, value in enumerate(timestamps))
    creation, modified, duration = timestamps
    track_id, layer, group, volume = 0x3456, 2, 1, 0x0100
    matrix = (0x10000, 0x1200, 0x200, 0x3400, 0x10000, 0x400, 0x4500, 0x5600, 0x40000000)
    m.uc.mem_write(descriptor, pack('<B11xIQQI4xQHHH2x9III', version, flags, creation, modified,
                                    track_id, duration, layer, group, volume, *matrix, width, height))
    m.put(selector, 1)
    m.put(m.stream + 8, 2)
    m.put(m.stream + 0x20, prefix)
    m.put(accumulated, 23, 1)
    require(m.call(0x7E8B6C, (io,)) == 0, "Original stream table initializer failed")
    callbacks = [m.word(io + offset) for offset in (8, 0xC, 0x2C, 0x34)]
    require(callbacks == [m.base + va for va in (0x837D2B, 0x837C79, 0x837EF1, 0x837F2B)],
            "Original stream callback addresses differ")
    m.uc.mem_write(m.buffer, b'\xa7' * 0x1000)
    inputs = (0 if missing == "io" else io, 0 if missing == "selector" else selector, m.stream, 0)
    stack = prefix, 0, 0 if missing == "descriptor" else descriptor, written_out, accumulated
    result = m.call(0x837238, inputs, stack)
    header = pack('>I', (version << 24) | flags)
    timing_format = '>QQI4xQ' if version else '>III4xI'
    timing = pack(timing_format, creation, modified, track_id, duration)
    modifiers = pack('>8xHHH2x9III', layer, group, volume, *matrix, width, height)
    expected = b"" if missing else box(b"tkhd", header + timing + modifiers)
    written = m.word(m.stream + 0x20) - prefix
    actual = m.read(m.buffer + prefix, written)
    remainder = 0x1000 - prefix - len(expected)
    require(written == len(expected) and m.read(m.buffer, 0x1000) == b"\xa7" * prefix + expected + b"\xa7" * remainder,
            f"Original tkhd version {version} emitted different bytes or changed the guards")
    require(result == int(missing is not None) and m.word(written_out) == len(expected) and m.word(written_out + 4) == 0,
            "Original tkhd result or output count differs")
    require(m.word(accumulated) == len(expected) + 23 and m.word(accumulated + 4) == 1,
            "Original tkhd accumulated count differs")
    require(m.trace.count(0x836FA4) == int(missing is None) and m.trace.count(0x856304) == (0 if missing else 2),
            "Unexpected tkhd serializer or backing write call count")
    return {'size': written, 'sha256': sha256(actual).hexdigest(), 'instructions': len(m.trace),
            'version': version, 'width_16_16': width, 'height_16_16': height, 'prefix': prefix, 'missing': missing,
            'memcpy_calls': m.trace.count(MEMCPY), 'memset_calls': m.trace.count(MEMSET)}


def vector(m, items):
    control=m.reserve(0x1C)
    segment=m.reserve(0x10)
    records=m.reserve(max(1,8*len(items)))
    m.put(control,8,len(items),0,max(1,len(items)),1,segment,segment)
    m.put(segment,len(items)*8,records)
    for i, payload in enumerate(items):
        address=m.reserve(max(1,len(payload)))
        if payload: m.uc.mem_write(address,payload)
        m.uc.mem_write(records+i*8,pack('<H2xI',len(payload),address))
    return control


def avcc(m, sps, pps):
    body = bytes((1, 66, 0, 31, 0xFF, 0xE0 | len(sps)))
    body += b"".join(pack(">H", len(unit)) + unit for unit in sps)
    body += bytes([len(pps)]) + b"".join(pack(">H", len(unit)) + unit for unit in pps)
    expected = box(b"avcC", body)
    child = m.reserve(0x20)
    sequence, picture = (vector(m, units) for units in (sps, pps))
    record = pack("<II7BxI4xI", len(expected), 0x61766343, 1, 66, 0, 31, 0x3F, 3, 7, sequence, picture)
    m.uc.mem_write(child, record)
    return child, expected


def stsd(m, mode, dimensions, parameter_sets=None):
    node = m.reserve(0x20)
    entries = [visual(m, width, height, avcc(m, *parameter_sets) if parameter_sets is not None else None)
               for width, height in dimensions]
    for (previous, _), (following, _) in zip(entries, entries[1:]):
        m.put(previous + 0x20, following)
    samples = b"".join(data for _, data in entries)
    complete = box(b"stsd", pack(">II", 0, len(entries)) + samples)
    m.put(node, len(complete), 0x73747364)
    m.put(node + 0x10, entries[0][0] if entries else 0)
    m.put(m.context + 0x50, mode)
    m.uc.mem_write(m.buffer, b"\xa7" * 0x1000)
    m.call(0x86F36C, (node, 0, len(entries), m.context))
    expected = {0: complete[:16], 1: b"", 2: samples, 3: complete}[mode]
    written = m.word(m.stream + 0x20)
    actual = m.read(m.buffer, written)
    require(written == len(expected) and m.read(m.buffer, 0x1000) == expected + b"\xa7" * (0x1000 - written),
            f"Original stsd mode {mode} emitted different bytes or changed the guard")
    count = len(entries) if mode in (2, 3) else 0
    require(m.word(m.context + 8) == 0, "Original stsd context recorded a stream error")
    require(m.trace.count(0x861DE4) == m.trace.count(0x86F33E) == m.trace.count(0x86F1EC) == count,
            "Unexpected stsd lookup and visual writer call counts")
    require(m.trace.count(0x86EA06) == (count if parameter_sets is not None else 0),
            "Unexpected avcC dispatch count from the original sample-entry writer")
    lengths = None
    if parameter_sets is not None:
        lengths = [len(units) for units in parameter_sets]
        require(m.trace.count(0x85906C) == count * sum(lengths), "Unexpected avcC traversal count")
        for entry, _ in entries:
            child = m.word(entry + 0x2C)
            require([m.read(child + offset, 1)[0] for offset in (0xF, 0x14)] == lengths,
                    "Original avcC parameter-set count writeback differs")
    return {"bytes": written, "sha256": sha256(actual).hexdigest(), "instructions": len(m.trace),
            "mode": mode, "dimensions": [list(size) for size in dimensions], "parameter_sets": lengths,
            "memcpy_calls": m.trace.count(MEMCPY)}


def run_layout(tree: Path, base: int, reverse: bool) -> dict:
    sequence = b"\x67\x42\0\x1f"
    picture = b"\x68\xce\x06\xe2"
    sample_inputs = [(0, (), None), (1, ((1920, 1080),), None), (2, ((1620, 1080),), None),
                     (3, ((1920, 1080),), None), (3, ((1620, 1080), (3240, 2160)), None),
                     (3, ((1620, 1080),), ((), ())),
                     (3, ((1620, 1080),), ((sequence,), (picture,))),
                     (3, ((3240, 2160),), ((sequence, b"\x67\x64\0\x28"), (picture, b"\x68\xeb\x73")))]
    track_inputs = [(version, width, height, start) for version in (0, 1)
                    for width, height, start in ((1620 << 16, 1080 << 16, 0), (0xCA81234, 0x870ABCD, 40))]
    track_inputs.extend((0, 1920 << 16, 1080 << 16, 16, field) for field in ("io", "selector", "descriptor"))
    output = {}
    for key, operation, inputs in (("stsd", stsd, sample_inputs), ("tkhd", tkhd, track_inputs)):
        order = reversed(range(len(inputs))) if reverse else range(len(inputs))
        results = {index: operation(Machine(tree, base), *inputs[index]) for index in order}
        output[key] = [results[index] for index in range(len(inputs))]
    return output


def prove(tree: Path, reverse: bool = False) -> dict:
    bases = reversed(BASES) if reverse else BASES
    layouts = {str(base): run_layout(tree, base, reverse) for base in bases}
    if layouts[str(BASES[0])] != layouts[str(BASES[1])]:
        raise ValueError("Original in-memory MP4 replay differs across load layouts")
    return {"schema": "libmpr-mp4-writer-contracts-v1", "evidence": EVIDENCE,
            "image_sha256": tags.FILES["libmpr"][1], "layouts": layouts}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tree", type=Path, default=tags.DEV)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    raw = LEDGER.read_bytes().replace(b"\r\n", b"\n")
    if sha256(raw).hexdigest() != LEDGER_SHA256 or json.loads(raw) != prove(args.tree, args.reverse):
        raise ValueError("Original MP4 writer receipts differ from E9816")
    print("Verified original tkhd, stsd, avc1 and avcC output at both load bases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
