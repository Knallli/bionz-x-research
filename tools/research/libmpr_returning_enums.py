"""Check complete original enum and table lookups with independent typed oracles."""
from __future__ import annotations

from hashlib import sha256
import json
import struct

from tools.research import elf_linked_specs as linked
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_export_tables as prior

BASES = (0x02000000, 0x06000000)
UINT_MAX = 0xFFFFFFFF
STACK_HIGH = linked.STACK_LOW + linked.STACK_SIZE
OUT_BYTE = linked.ARENA_LOW + 0x8000
GUARD = b"\xA7" * 32
BOUNDARY = {0, 1, 0x7FFFFFFF, 0x80000000, UINT_MAX}
AVI = {0x1CF884: (0x1CF8A8, 0), 0x1CF8AC: (0x1CF8D8, 1)}
FLASH = {0x34B38C: (0x34B3B0, 1, 1), 0x34B3B4: (0x34B3DC, 3, 0x1F800),
         0x34B3E0: (0x34B408, 2, 0x1F800)}
SIMPLE_QUALITY = 0x72312C
CONTENT_QUALITY = 0x723158
ASPECT = 0x87F5D8
DPOF = 0x798E50
ORDINARY_CONTENT = {6, 8, 0x10, 0x20, 0x80, 0x100, 0x200, 0x800, 0x2000, 0x4000, 0x8000, 0x200000, 0x400000}
SPECIAL_CONTENT = {0x400: (0x723218, 10, 16), 0x1000: (0x72321C, 23, 2),
                   0x10000: (0x723220, 15, 7), 0x20000: (0x723224, 15, 8)}


class OriginalMachine(prior.TableMachine):
    def _clear_itstate(self) -> None:
        # Retain original Thumb conditional state throughout the replay.
        pass


def near(keys):
    return {(key + delta) & UINT_MAX for key in keys for delta in (-1, 0, 1)} | BOUNDARY


class Oracles:
    def __init__(self, linked_image):
        self.image = linked_image
        self.raw = xref.Image(linked_image.target.data)
        self.tables = {}

    def table(self, literal, count, columns, mutable=False):
        identity = literal, count, columns, mutable
        if identity in self.tables:
            return self.tables[identity]
        original = self.raw.relocated_value(literal)
        if original is None or original[0] != "rel_relative":
            raise ValueError(f"Original numeric table at {literal:#x} lacks R_ARM_RELATIVE")
        start = original[1]
        base = self.image.target.base
        if self.image.word(base + literal) != base + start:
            raise ValueError("Linked table pointer differs from the original relocation")
        instruction = struct.Struct(f"<{columns}I")
        size = count * instruction.size
        declared = self.raw.sections[".data" if mutable else ".rodata"]
        if not declared.addr <= start <= start + size <= declared.addr + declared.size:
            raise ValueError("Numeric rows exceed the declared ELF section")
        original_bytes = self.raw.read(start, size)
        if bytes(self.image.read(base + start, size)) != original_bytes:
            raise ValueError("Table data differs after linking")
        if any(self.image.relocated(base + start + offset, 4) for offset in range(0, size, 4)):
            raise ValueError("Relocated data cannot enter the numeric table oracle")
        rows = list(instruction.iter_unpack(original_bytes))
        self.tables[identity] = start, rows
        return start, rows

    def search_cases(self, va):
        if va in AVI:
            literal, key_column = AVI[va]
            count, columns, output_column = 63, 2, 1 - key_column
            default = (lambda key: 0x2116) if key_column == 0 else (lambda key: 8 if key == 0x2116 else 0)
            extra = {0x2116}
            mutable = False
        else:
            literal, output_column, fallback = FLASH[va]
            count, columns, key_column = 39, 4, 0
            default = lambda key: fallback
            extra = {UINT_MAX}
            mutable = True
        start, rows = self.table(literal, count, columns, mutable)
        searchable = rows[:-1] if mutable else rows
        if mutable and (rows[-1][0] != UINT_MAX or any(row[0] == UINT_MAX for row in searchable)):
            raise ValueError("The original sentinel position differs")
        indices = {row[key_column]: index for index, row in enumerate(searchable)}
        if len(indices) != len(searchable):
            raise ValueError("Duplicate table keys require explicit first-match semantics")
        for key in sorted(near(indices.keys() | extra)):
            match = indices.get(key)
            touched = []
            stop = count if match is None else match + 1
            for idx in range(stop):
                cell = start + columns * 4 * idx
                touched.extend((literal, cell + 4 * key_column))
            if match is None:
                result = default(key)
            else:
                touched.append(start + columns * 4 * match + output_column * 4)
                result = rows[match][output_column]
            yield (key, 0xABC123, 0xDEF456, 0), result, touched, None

    def quality_cases(self, va):
        categories = (0,) if va == SIMPLE_QUALITY else sorted(near(ORDINARY_CONTENT | SPECIAL_CONTENT.keys()))
        for category in categories:
            for flag in (0, 1, 0xFFFFFFFF):
                if va == SIMPLE_QUALITY:
                    lookup = (0x723154 if flag else 0x723150, 0, 32)
                elif category in ORDINARY_CONTENT:
                    lookup = (0x723214 if flag else 0x723210, 0, 32)
                else:
                    lookup = SPECIAL_CONTENT.get(category)
                for quality in sorted(set(range(33)) | BOUNDARY):
                    touched = []
                    result = 0xFF
                    if lookup is not None:
                        literal, minimum, count = lookup
                        if minimum <= quality < minimum + count:
                            start, rows = self.table(literal, count, 1)
                            index = quality - minimum
                            result = rows[index][0]
                            touched.extend((literal, start + 4 * index))
                    yield (quality, flag, category, 0xABCD), result, touched, None

    def cases(self, va):
        if va in AVI or va in FLASH:
            yield from self.search_cases(va)
        elif va in (SIMPLE_QUALITY, CONTENT_QUALITY):
            yield from self.quality_cases(va)
        elif va == ASPECT:
            for key in sorted(near({0, 1})):
                yield (key, OUT_BYTE, 0x1122, 0x3344), 1, [], {0: 2, 1: 3}.get(key, 0)
        else:
            for value in (0, 1, 0xABCDEF, UINT_MAX):
                yield (value, value, value, value), 0x31000003, [0x798E6C], None


def check(machine, row, oracle, reverse):
    va = row["va"]
    base = machine.image.target.base
    case_list = list(oracle.cases(va))
    code = set()
    records = []
    for args, result, reads, store in reversed(case_list) if reverse else case_list:
        if store is not None:
            machine.uc.mem_write(OUT_BYTE - 16, GUARD)
        machine.arguments = [*args, *([0xA7A7A7A7] * 16)]
        machine.accesses.clear()
        run = machine.run(base + va, base + va + row["export"]["size"], "original-enum")
        if run["outcome"] != "return" or int(run["r0_r1"][0], 16) != result:
            raise ValueError(f"{va:#x} {args}: original result differs, {run['outcome']} {run['r0_r1']}")
        if run["provider_instructions"]:
            raise ValueError(f"{va:#x}: unexpected native callee in leaf body")
        actual = [(kind, address, width, value) for kind, address, width, value in machine.accesses
                  if not linked.STACK_LOW <= address < STACK_HIGH]
        expected = [("R", base + address, 4, machine.image.word(base + address)) for address in reads]
        if store is not None:
            expected.append(("W", OUT_BYTE, 1, store))
            guarded = GUARD[:16] + bytes((store,)) + GUARD[17:]
            if bytes(machine.uc.mem_read(OUT_BYTE - 16, len(GUARD))) != guarded:
                raise ValueError(f"{va:#x}: aspect result or guard differs")
        if actual != expected:
            raise ValueError(f"{va:#x} {args}: external memory trace differs")
        code.update(pc - base for pc in run["own"])
        records.append([args, result, reads, store, run["instructions"], run["trace_sha256"]])
    complete = {int(pc) for pc in row["cfg"]["insns"]}
    if code != complete:
        raise ValueError(f"{va:#x}: {len(complete - code)} original instructions lack execution coverage")
    return {"va": va, "size": row["export"]["size"], "cases": len(case_list), "code_instructions": len(code),
            "scope": "stock-data-before-initialization" if va in FLASH else "original-immutable-input",
            "vectors_sha256": sha256(json.dumps(sorted(records), separators=(",", ":")).encode()).hexdigest()}
