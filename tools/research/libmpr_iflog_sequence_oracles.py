"""Typed projections of original structured MprIfLog arguments."""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
import struct

from tools.research import libmpr_iflog_oracles as scalar
from tools.research import libmpr_original_logger as orig

GET_MEDIA_ID = 0x88281A
CALLBACK = 0x88299A
WRITE_STILL = 0x882BD4
ENCODE_STILL = 0x882C74
PLAY_MOVIE = 0x882ABC

# Command ordinal, followed by little-endian fields in recorder payload order.
# I projects the high and low halfwords, and P projects a pointer to presence.
STRUCTURES = {
    0x882A78: (0x40000024, 1, ("H00", "B04", "B05", "H0c")),
    PLAY_MOVIE: (None, 2, ("B00", "H04", "B08", "B1d", "B1e")),
    0x882B58: (0x40000022, 1, (
        "H00", "B04", "H08", "H0c", "B10", "B11", "H12 H14", "H16 H18", "H1c",
    )),
    0x882E04: (0x40000023, 1, ("P08", "H10", "H14", "H18")),
    0x882EA8: (0x4000008B, 1, ("I00", "H04", "I08", "H0c", "I10", "H14", "I18", "I1c")),
    0x882F2C: (0x4000008C, 1, ("I00", "H04", "H06")),
    0x882F6C: (0x40000090, 1, (
        "H00 H04", "H08 H0c", "I20", "H24", "I28", "I2c", "I30", "H34",
        "I38", "I3c", "I40", "I44", "I48", "I4c",
    )),
    0x883044: (0x40000091, 1, (
        "H00 H04", "H08 H0c", "H10 H14", "H18 H1c", "I20", "I24", "I28", "I2c",
    )),
}
ENCODE_STILL_REGIONS = (
    (0, "I00 H04"), (1, "I08 H0c"), (2, "I10"), (3, "B14 B15 B16"),
    (4, "H18 H1a"), (5, "H1c H1e"), (6, "H20 H22"),
    (7, "I24 H28"), (8, "I2c H30"), (9, "I34"),
)
WRITE_STILL_FIELDS = ("H0c H10 H14", "H20 H24", "H02 B04 B05", "B06 B07 B08", "H36 B38 B39", "B3a B3b B3c")
ENCODE_STILL_TABLE = ("H02 B04 B05", "B06 B07 B08")
ENCODE_STILL_META = ("I00 H04", "I08 H0c", "I10", "I14")
ENTRIES = STRUCTURES.keys() | {GET_MEDIA_ID, CALLBACK, WRITE_STILL, ENCODE_STILL}
MEDIA_TABLE_RVA = 0xCEA80C
MEDIA_FIXTURES = (
    (0, 0, 0, 0, 0),
    (0x15, 0x12345678, 0x80000000, 0xFFFFFFFF, 0x19),
    (0, 0x12345678, 0x15, 0x12345678, 0),
)


@dataclass(frozen=True)
class Input:
    registers: tuple[int, ...]
    sequences: tuple[tuple[int, ...], ...]
    records: tuple[bytes, ...] = ()
    table: tuple[int, ...] = MEDIA_FIXTURES[0]
    stack: tuple[int, ...] = ()
    result: int = 0


def diagnostic(api: int, ordinal: int, *values: int) -> tuple[int, ...]:
    return scalar.record_words(*scalar.header(api, ordinal), *values)


def project(data: bytes, shape: str) -> tuple[int, ...]:
    result = []
    for spec in shape.split():
        kind, offset = spec[0], int(spec[1:], 16)
        value, = struct.unpack_from("<" + ("I" if kind == "P" else kind), data, offset)
        if kind == "I":
            result.extend((value >> 16, value & 0xFFFF))
        else:
            result.append(int(bool(value)) if kind == "P" else value)
    return tuple(result)


def fields(data: bytes, api: int, shapes: tuple[str, ...], first: int) -> tuple[tuple[int, ...], ...]:
    return tuple(diagnostic(api, index, *project(data, shape)) for index, shape in enumerate(shapes, first))


def media_id(table: tuple[int, ...], handle: int) -> int:
    return next((slot for slot, stored in enumerate(table) if stored and stored == handle), 0xFFFF)


def sample(seed: int) -> bytes:
    return bytes((seed + 17 * offset) & 0xFF for offset in range(0x50))


def structured(va: int) -> Iterator[Input]:
    configured_api, null_ordinal, shapes = STRUCTURES[va]
    first = 2 if va == 0x882B58 else null_ordinal
    apis = (0, 0x40FFFFFF, 0x41000000, 0xFFFFFFFF) if configured_api is None else (configured_api,)
    for api in apis:
        prefix = (api,) if va == PLAY_MOVIE else ()
        yield Input((*prefix, 0), (diagnostic(api, null_ordinal),))
        for data in (bytes(0x50), sample(0x11), sample(0xA3), bytes([0xFF]) * 0x50):
            yield Input((*prefix, orig.USER_DATA), fields(data, api, shapes, first), (data,))


def media_inputs(va: int) -> Iterator[Input]:
    for table in MEDIA_FIXTURES:
        for handle in (0, 0x15, 0x12345678, 0x80000000, 0xFFFFFFFF, 0x19, 0xFF00A011):
            selected = media_id(table, handle)
            if va == GET_MEDIA_ID:
                yield Input((handle,), (), table=table, result=selected)
            elif va == CALLBACK:
                for api, ordinal, value1, value2 in (
                    (0, 0, 0, 0), (0xCAFEBAD1, 0x2231, 0xABCD5678, 0xFEDC8042),
                    (0xFFFFFFFF, 0xFFFF, 0xFFFF0024, 0x30000000),
                ):
                    command = 0x7000 | (ordinal << 8) | (api & 0xFF)
                    output = scalar.record_words(0xE1, command, value1, value2, selected)
                    yield Input((api, ordinal, value1, value2), (output,), table=table, stack=(handle,))
            else:
                data = sample(handle & 0xFF)
                data = data[:0x18] + struct.pack("<I", handle) + data[0x1C:]
                api = 0x40000012
                output = (diagnostic(api, 0, selected), *fields(data, api, WRITE_STILL_FIELDS, 1))
                yield Input((orig.USER_DATA,), output, (data,), table)
    if va == WRITE_STILL:
        yield Input((0,), (diagnostic(0x40000012, 0),))


def encode_still() -> Iterator[Input]:
    api = 0x4000007C
    pointers = tuple(orig.USER_DATA + index * 0x100 for index in range(4))
    for index in range(4):
        registers = tuple(0 if idx == index else pointer for idx, pointer in enumerate(pointers))
        yield Input(registers, (diagnostic(api, 0),))
    for seed, extra in ((0x81, 0), (0x32, 1), (0xCC, 0xFF)):
        region = sample(seed)
        region = region[:0x17] + bytes([extra]) + region[0x18:]
        table, meta, jpeg = (sample(seed + index) for index in range(1, 4))
        output = [diagnostic(api, i, *project(region, shape)) for i, shape in ENCODE_STILL_REGIONS
                  if extra or not 4 <= i <= 6]
        output.extend(fields(table, api, ENCODE_STILL_TABLE, 10))
        output.extend(fields(meta, api, ENCODE_STILL_META, 12))
        yield Input(pointers, tuple(output), (region, table, meta, jpeg))


def cases(va: int) -> Iterator[Input]:
    if va in STRUCTURES:
        yield from structured(va)
    elif va == ENCODE_STILL:
        yield from encode_still()
    else:
        yield from media_inputs(va)
