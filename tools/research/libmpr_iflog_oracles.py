"""Scalar and structured MprIfLog payload oracles for the original recorder."""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
import struct

from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_original_logger as orig

# Analyzed signature projection. h projects a 32-bit argument to a low halfword,
# t and s are unsigned and signed ABI halfwords, p is pointer presence,
# H splits a 32-bit argument into high and low halfwords, and b is an ABI bool.
ASYNC = {
    0x8827BE: "", 0x882A14: "ttt", 0x882A48: "t", 0x882B2A: "tt", 0x882DD4: "p",
    0x8A3420: "tp", 0x8A5490: "tss", 0x8A5526: "ppp", 0x8A5648: "thh",
    0x8A5750: "hht", 0x8A5B32: "ttb", 0x8A5C06: "pp", 0x8A5C8C: "tth",
    0x8A61C4: "thb", 0x8A6296: "tH",
}
SYNC = {
    0x8827EC: "", 0x8A1464: "t", 0x8A2ED0: "ttt", 0x8A3326: "tp", 0x8A4366: "tt",
    0x8A53DA: "tbh", 0x8A55B8: "p", 0x8A5898: "hhh", 0x8A5A96: "htt", 0x8A5FC4: "tth",
    0x8A60D8: "thb",
}
SPECIAL = (0x8826B8, 0x8826D4, 0x882708, 0x882782, 0x8827A0, 0x882908, 0x8829F2, 0x89D620)
ENTRIES = ASYNC.keys() | SYNC.keys() | set(SPECIAL)


@dataclass(frozen=True)
class Input:
    registers: tuple[int, ...]
    stack: tuple[int, ...]
    words: tuple[int, ...]
    guest_words: tuple[int, ...] = ()


def record_words(group: int, command: int, *args: int) -> tuple[int, ...]:
    words = (group, command, *args, *([0] * (3 - len(args))))
    payload = tuple(word & 0xFFFF for word in words)
    return (*payload, sum(payload) & 0xFFFF)


def header(api: int, ordinal: int, synchronous: bool = False) -> tuple[int, int]:
    limit = 0x20000000 if synchronous else 0x41000000
    mask = 0x3000 if synchronous else 0x1000
    return (0xE2 if api >= limit else 0xE1), (ordinal << 8) | (api & 0xFF) | mask


def abi_word(form: str, value: int, vector: int, position: int) -> int:
    if form == "b":
        return value & 1
    if form == "t":
        return value & 0xFFFF
    if form == "s":
        halfword = value & 0xFFFF
        return halfword | 0xFFFF0000 if halfword & 0x8000 else halfword
    if form == "p":
        null_pointer = vector == 0 or (vector == 3 and position % 2 == 0) or (vector == 4 and position == 2)
        return 0 if null_pointer else orig.USER_DATA + 0x100 + position * 0x20
    return value


def cases(raw: xref.Image, va: int) -> Iterator[Input]:
    if va in ASYNC or va in SYNC:
        asynchronous = va in ASYNC
        signature = (ASYNC if asynchronous else SYNC)[va]
        limit = 0x41000000 if asynchronous else 0x20000000
        for index, api in enumerate((0, limit - 1, limit, limit + 0x87, 0xFFFFFFFF)):
            incoming = [api, (0, 0x233, 0xFF00, 0xFFFF, 0x1957)[index]]
            value_options = (
                (0, 0, 0), (0x231A, 0x876B, 0xAB11), (0xFFFFFFFF, 0xFFFF8094, 0x52),
                (0xABC12345, 0x19CA5654, 0xFFFFFE22), (0x8B0012C0, 0xDEADBEEF, 0),
            )
            expected = []
            for position, form in enumerate(signature):
                value = abi_word(form, value_options[index][position], index, position)
                incoming.append(value)
                if form == "p":
                    expected.append(int(value != 0))
                elif form == "H":
                    expected.extend((value >> 16, value & 0xFFFF))
                else:
                    expected.append(value & 0xFFFF)
            group, command = header(api, incoming[1], not asynchronous)
            yield Input(tuple(incoming[:4]), tuple(incoming[4:]), record_words(group, command, *expected))
        return
    if va == 0x8826B8:
        for definition in (0, 1, 0x7FFF, 0xFFFF):
            yield Input((definition,), (), record_words(0xE1, 0x10, definition))
    elif va == 0x8826D4:
        cells, = struct.unpack("<I", raw.read(0x882704, 4))
        if cells != 0xB321C4:
            raise ValueError("Original area selector table pointer differs")
        table = struct.unpack("<33I", raw.read(cells, 132))
        for index in (0, 0x1F, *range(0x20, 0x41), 0x41, 0xFFFFFFFF):
            region_start = 0x7812AD55 ^ index
            size = 0xFED3CC44 ^ index
            command = table[index - 0x20] if 0x20 <= index <= 0x40 else 0
            yield Input((index, region_start, size), (),
                        record_words(0xE1, command, region_start >> 16, region_start, size >> 10))
    elif va == 0x882708:
        for media in (*range(16), 0x80000000, 0xFFFFFFFF):
            choice = next((index + 1 for index in range(4) if media & (1 << index)), 0)
            yield Input((media,), (), record_words(0xE1, 0x50 + choice))
    elif va in (0x882782, 0x8827A0):
        base = 0x200 if va == 0x882782 else 0x300
        for code in (0, 0x74, 0x100, 0xFAE0, 0xFFFFFFFF):
            yield Input((code,), (), record_words(0xE1, base | (code & 0xFF)))
    elif va == 0x882908:
        for api in (0, 0x41007FFE, 0x41007FFF, 0x41008000, 0xFFFFFFFF):
            reason = api ^ 0x983AAC55
            yield Input((api, reason), (),
                        record_words(0xE1 if api <= 0x41007FFF else 0xE2, 0x5000 | (api & 0xFF), reason))
    elif va == 0x8829F2:
        for command in (0, 1, 0xFFFF):
            for mask in range(8):
                flags = tuple((mask >> index) & 1 for index in range(3))
                yield Input((command, *flags), (), record_words(0xE1, (command & 0x0FFF) | 0xA000, *flags))
    elif va == 0x89D620:
        for api in (0x41000000 - 1, 0x41000000, 0xFFFFFFFF):
            for slot in (0, orig.USER_DATA + 0x210):
                entry = (0x37781223 ^ api, slot, 0x6719CAD2 ^ api, 0x9977C22A ^ api)
                group, command = header(api, 0x2351)
                words = record_words(group, command, (entry[0] << 8) | int(slot != 0), *entry[2:])
                yield Input((api, 0x2351, orig.USER_DATA), (), words, entry)
