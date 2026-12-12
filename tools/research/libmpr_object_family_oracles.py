#!/usr/bin/env python3
"""Independent numeric selector and diagnostic record oracles for the E9812 exports."""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from itertools import product
import struct

from tools.research import libmpr_diagnostic_contracts as diag
from tools.research.elf_tag_xrefs import Image

PAYLOAD = diag.SOURCE_ARENA
OUT = PAYLOAD + 0x1000
MARKER = b"\x9b" * 64
MASK = 0xFFFFFFFF
GENERAL_KEYS = (*range(18), 0x47, 0x48, 0x7FFFFFFF, 0x80000000, MASK)

# Selector destinations derived from the instruction immediates after each bounded TBB.
# The separate decoder reads the index-to-PC edges from the original table bytes.
CLIP = {0x8b7466: 1, 0x8b746a: 2, 0x8b746e: 3, 0x8b7472: 0}
ASPECT = {
    0x8b78a0: 0, 0x8b78a4: 3, 0x8b78a8: 4, 0x8b78ac: 5, 0x8b78b0: 6,
    0x8b78b4: 7, 0x8b78b8: 8, 0x8b78bc: 1, 0x8b78c0: 9, 0x8b78c4: 10,
}
FORMAT = {
    0x8b7d06: 0x80000, 0x8b7d0c: 0x2000, 0x8b7d12: 0x8000, 0x8b7d18: 0x4000,
    0x8b7d1e: 0x400, 0x8b7d24: 0x800, 0x8b7d2a: 0x1000, 0x8b7d30: 0x10000,
    0x8b7d36: 0x20000, 0x8b7d3c: 0x40000, 0x8b7d42: 0x400000, 0x8b7d48: 0,
}
VIDEO = {0x8b7e8e: 7, 0x8b7e92: 5, 0x8b7e96: 9, 0x8b7e9a: 6, 0x8b7e9e: 12,
         0x8b7ea2: 13, 0x8b7ea6: 14, 0x8b7eaa: 10, 0x8b7eae: 8, 0x8b7eb2: 254}
FPR = {0x8b7d8a: (0, 0), 0x8b7d90: (1, 0), 0x8b7d98: (2, 0), 0x8b7da0: (3, 0),
       0x8b7da4: (4, 0), 0x8b7da8: (5, 0), 0x8b7db0: (4, 1), 0x8b7db8: (5, 1),
       0x8b7dc0: (255, 0)}
SIZE = {
    0x8b7550: (1920, 1080), 0x8b7556: (1440, 1080), 0x8b7564: (1280, 720),
    0x8b7570: (720, 480), 0x8b7576: (720, 576), 0x8b7582: (1600, 1200),
    0x8b758e: (1280, 1024), 0x8b759a: (1280, 768), 0x8b75a0: (1024, 768),
    0x8b75ac: (640, 480), 0x8b75b8: (720, 512), 0x8b75c4: (720, 608),
    0x8b75d0: (4096, 2160), 0x8b75d6: (3840, 2160), 0x8b75e2: (2048, 1080),
    0x8b75e8: (0, 0),
}
FIRST_COMBINED = {
    0x8b7644: (0x2000, 1), 0x8b764a: (0x4000, 2), 0x8b7650: (0x400, 1),
    0x8b7656: (0x800, 1), 0x8b765c: (0x1000, 1), 0x8b7662: (0x1000, 3),
    0x8b7668: (0x10000, 1), 0x8b766e: (0x20000, 1), 0x8b7678: (0x20000, 3),
    0x8b769a: (0, 1),
}
SECOND_COMBINED = {
    0x8b770a: (0x2000, 1), 0x8b7710: (0x4000, 2), 0x8b7716: (0x400, 1),
    0x8b771c: (0x1000, 1), 0x8b7722: (0x1000, 3), 0x8b772c: (0x10000, 1),
    0x8b7732: (0x20000, 1), 0x8b7738: (0x20000, 4), 0x8b7760: (0x40000, 1),
    0x8b777c: (0x400000, 2), 0x8b7786: (0, 1),
}
QUALITY = {0x8b7b66: 0x38, 0x8b7b6a: 0x36, 0x8b7b70: 0x34, 0x8b7b74: 0xc2,
           0x8b7b78: 0xc3, 0x8b7b7c: 0xbd, 0x8b7b80: 0xbe, 0x8b7b84: 0xc5, 0x8b7b88: None}


def scalar(value: int) -> bytes:
    return struct.pack("<I", value)


LogLine = tuple[int] | tuple[int, int, int] | tuple[int, int, int, str]


@dataclass(frozen=True)
class MxfCase:
    key: tuple[int, ...]
    args: tuple[int, ...]
    stack: tuple[int, ...]
    fields: tuple[bytes, bytes]
    lines: tuple[LogLine, ...]


def mxf_cases(image: Image, va: int) -> Iterator[MxfCase]:
    def destination(value: int, table_pc: int, low: int, count: int, fallback: int) -> int:
        index = (value - low) & MASK
        if index >= count:
            return fallback
        start = table_pc + 4
        return start + 2 * image.read(start + index, 1)[0]

    def simple(value: int, expected: int, labels: tuple[int, int], line: int,
               field: bytes | None = None) -> MxfCase:
        output = scalar(expected) if field is None else field
        lines = ((labels[0], line, value), (labels[1], line + 1, expected))
        return MxfCase((value,), (PAYLOAD, value, OUT), (), (output, b""), lines)

    def pair(value: int, outputs: tuple[int, int], labels: tuple[int, int, int],
             line: int, *, dimensions: bool = False) -> MxfCase:
        first, second = outputs
        if dimensions:
            lines = ((labels[0], line, value), (labels[1], line + 1, first, "dec"),
                     (labels[2], line + 2, second, "dec"))
            fields = (struct.pack("<HH", first, second), b"")
            return MxfCase((value,), (PAYLOAD, value, OUT), (), fields, lines)
        lines = ((labels[0], line, value), (labels[1], line + 1, first), (labels[2], line + 2, second))
        return MxfCase((value,), (PAYLOAD, value, OUT, OUT + 0x100), (),
                       (scalar(first), bytes((second,))), lines)

    if va in (0x8B7620, 0x8B76E4):
        format_cases = tuple(range(16)) + (MASK,)
        dimensions = ((1920, 1080), (3840, 1080), (3840, 2160), (1920, 2160))
        labels = (0xB49D2A, 0xB49D49, 0xB49D69, 0xB49D90)
        for encoding, mode in product(format_cases, (0, 2, 4, MASK)):
            mode_color = 2 if mode in (2, 4) else 0
            if va == 0x8B7620:
                target = destination(encoding, 0x8B7632, 2, 13, 0x8B769A)
                content, color = (0x8000, mode_color) if target == 0x8B7682 else FIRST_COMBINED[target]
                outputs = (scalar(content), scalar(color))
                values = (encoding, mode, content, color)
                lines = tuple((label, 0x1B3A + index, value)
                              for index, (label, value) in enumerate(zip(labels, values, strict=True)))
                yield MxfCase((encoding, mode), (PAYLOAD, encoding, mode, OUT), (OUT + 0x100,), outputs, lines)
                continue
            target = destination(encoding, 0x8B76F6, 0, 15, 0x8B7786)
            for width, height in dimensions:
                if target == 0x8B7742:
                    content, color = (0x800, 2 if (width, height) == (3840, 2160) else 1)
                elif target in (0x8B7758, 0x8B776A):
                    content, color = (0x8000 if target == 0x8B7758 else 0x80000, mode_color)
                else:
                    content, color = SECOND_COMBINED[target]
                key = (encoding, mode, width, height)
                args = (PAYLOAD, encoding, mode, width | (height << 16))
                outputs = (scalar(content), scalar(color))
                values = (encoding, mode, content, color)
                lines = tuple((label, 0x1B9F + index, value)
                              for index, (label, value) in enumerate(zip(labels, values, strict=True)))
                yield MxfCase(key, args, (OUT, OUT + 0x100), outputs, lines)
        return
    if va == 0x8B7B38:
        cases = {(0, quality, 0, 0) for quality in GENERAL_KEYS}
        cases |= {
            (8, 8, 0, 0), (8, 7, 0, 0), (7, 8, 0, 0),
            (7, 9, 7, 15), (7, 9, 6, 15), (7, 8, 7, 15), (7, 9, 7, 14), (6, 9, 7, 15),
            (0, 4, 0, 14), (0, 7, 0, 14), (0, 8, 0, 14), (0, 4, 0, 15), (0, 7, 0, 15), (0, 4, 0, 16),
        }
        labels = (0xB4A1A4, 0xB4A1BF, 0xB4A1DB, 0xB4A1F7, 0xB4A213)
        for encoding, quality, rate, size in sorted(cases):
            output = QUALITY[destination(quality, 0x8B7B56, 1, 12, 0x8B7B88)]
            flag = int(output is not None)
            special: tuple[LogLine, ...] = ()
            if encoding == 8 and quality == 8:
                output = 0xC4
                special = ((0xB4A143,),)
            if size in (14, 15) and quality in (4, 7):
                output = {4: 0x33, 7: 0x31}[quality]
            if (encoding, quality, rate, size) == (7, 9, 7, 15):
                output = 0xC1
                special = ((0xB4A170,),)
            fields = (bytes((flag,)), scalar(output) if output is not None else b"")
            printed_output = output if output is not None else int.from_bytes(MARKER[:4], "little")
            values = (quality, size, encoding, rate, printed_output)
            lines = special + tuple((label, 0x1C8C + index, value)
                                    for index, (label, value) in enumerate(zip(labels, values, strict=True)))
            yield MxfCase((encoding, quality, rate, size), (PAYLOAD, encoding, quality, rate),
                          (size, OUT, OUT + 0x100), fields, lines)
        return
    for value in GENERAL_KEYS:
        if va == 0x8B741C:
            yield simple(value, 2 if value == 2 else 1, (0xB49C0B, 0xB49C27), 0x1A8A)
        elif va == 0x8B7454:
            target = destination(value, 0x8B745E, 0, 4, 0x8B7472)
            yield simple(value, CLIP[target], (0xB49C43, 0xB49C61), 0x1A9B)
        elif va == 0x8B7498:
            fps = {2: (5, 1), 3: (4, 1), 4: (5, 0), 5: (4, 0), 6: (3, 0),
                   7: (2, 0), 8: (0, 0), 0x47: (1, 0)}
            yield pair(value, fps.get(value, (255, 0)), (0xB49C7F, 0xB49C99, 0xB49CB9), 0x1AB5)
        elif va == 0x8B7530:
            target = destination(value, 0x8B753C, 2, 15, 0x8B75E8)
            yield pair(value, SIZE[target], (0xB49CD9, 0xB49CF4, 0xB49D0F), 0x1B02, dimensions=True)
        elif va == 0x8B7888:
            target = destination(value, 0x8B7892, 0, 9, 0x8B78C4)
            yield simple(value, ASPECT[target], (0xB49E5B, 0xB49E77), 0x1BF0)
        elif va == 0x8B78EC:
            yield simple(value, int(value == 0), (0xB49E93, 0xB49EAF), 0x1BFD)
        elif va == 0x8B7920:
            yield simple(value, {0: 0x11, 1: 0x12}.get(value, 0xFE), (0xB49ECB, 0xB49EDA), 0x1C0A)
        elif va == 0x8B7CE8:
            target = destination(value, 0x8B7CF2, 0, 15, 0x8B7D48)
            yield simple(value, FORMAT[target], (0xB4A304, 0xB4A320), 0x1CD0)
        elif va == 0x8B7D70:
            target = destination(value, 0x8B7D7E, 1, 8, 0x8B7DC0)
            yield pair(value, FPR[target], (0xB4A33C, 0xB4A350, 0xB4A350), 0x1CE5)
        elif va == 0x8B7E70:
            target = destination(value, 0x8B7E7A, 0, 15, 0x8B7EB2)
            yield simple(value, VIDEO[target], (0xB4A3AC, 0xB4A3C7), 0x1D27)
        elif va == 0x8B7ED8:
            expected = int(value != 0)
            yield simple(value, expected, (0xB4A3E2, 0xB4A3F8), 0x1D35, bytes((expected,)))
        elif va == 0x8B7F78:
            target = destination(value, 0x8B7F82, 0, 4, 0x8B7F96)
            yield simple(value, CLIP[target - 0xB24], (0xB4A447, 0xB4A466), 0x1D5D)
        elif va == 0x8B8080:
            mapping = {0x8B8096: 0, 0x8B809A: 3, 0x8B809E: 1, 0x8B80A2: 2, 0x8B80A6: 5}
            target = destination(value, 0x8B808C, 0, 5, 0x8B80A6)
            expected = mapping[target]
            lines = ((0xB4A4CD, 0x1DCB, value), (0xB4A4E5, 0x1DCC, expected), (0xB4A505, 0x1DCD, 0))
            yield MxfCase((value,), (PAYLOAD, value, OUT), (), (scalar(expected) + b"\0", b""), lines)
        elif va == 0x8B812C:
            mapping = {0x8B8148: 1, 0x8B814C: 2, 0x8B8150: 0}
            target = destination(value, 0x8B813C, 7, 8, 0x8B8150)
            yield simple(value, mapping[target], (0xB4A590, 0xB4A5B3), 0x1E28)
        else:
            raise ValueError(f"No typed oracle at {va:#x}")


MXF_ENTRIES = {
    0x8B741C: 56, 0x8B7454: 68, 0x8B7498: 152, 0x8B7530: 240,
    0x8B7620: 196, 0x8B76E4: 244, 0x8B7888: 100, 0x8B78EC: 52,
    0x8B7920: 60, 0x8B7B38: 264, 0x8B7CE8: 136, 0x8B7D70: 136,
    0x8B7E70: 104, 0x8B7ED8: 52, 0x8B7F78: 68, 0x8B8080: 96,
    0x8B812C: 72,
}
