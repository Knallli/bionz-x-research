"""Verify original bounded object and still-size state transitions with exact guards."""
from __future__ import annotations

from hashlib import sha256
import json
import struct

from tools.research.libmpr_returning_enums import STACK_HIGH
from tools.research import elf_linked_specs as linked

OBJECT = linked.ARENA_LOW + 0x1000
PARAMS = linked.ARENA_LOW + linked.OBJECT_SIZE + 0x1000
SECOND = PARAMS + 0x1000
GUARD = b"\xD7" * 16
INDEX = 0x3A07DC
CLEAR = 0x7C9ECC
RESTORE = 0x7C9FA0
SET_SUPPORT = 0x874270
SET_STILL = 0x874394
GET_STILL = 0x874430
TARGET = 0x8D4E24
ENTRIES = {INDEX, CLEAR, RESTORE, SET_SUPPORT, SET_STILL, GET_STILL, TARGET}
STILL_FIELDS = (0xCEDF74, 0xCEDF80, 0xCEDF8C)
RESTORE_SPECIAL = 0x4FFC00


def put(data, offset, *words):
    raw = struct.pack(f"<{len(words)}I", *words)
    data[offset:offset + len(raw)] = raw


def packed(*words):
    return struct.pack(f"<{len(words)}I", *words)


def index_cases():
    entries = b"".join(packed(*[(number << 16) | tag for tag in range(6)]) for number in range(32))
    buffers = b"".join(packed(*[(tag << 16) | number for tag in range(4)]) for number in range(32))
    for count in (0, 1, 2, 15, 31, 32, 33, 0x80000000, 0xFFFFFFFF):
        start = b"\xA7" * 0x8C10
        end = bytearray(start)
        invalid = count > 32
        if not invalid:
            end[0x8680:0x8680 + count * 24] = entries[:count * 24]
            end[0x8A00:0x8A00 + count * 16] = buffers[:count * 16]
            put(end, 0x8C00, count)
        yield (OBJECT, PARAMS, SECOND, count), {OBJECT: (start, bytes(end)), PARAMS: (entries, entries),
                                               SECOND: (buffers, buffers)}, {}, 0x1C000001 if invalid else 0


def restore_cases(clear):
    fixtures = ((), (1,), (1, 2, 4), (RESTORE_SPECIAL,), (1, 2, 4, 8, 16, 32, 64, 128))
    for items in fixtures:
        mask = 0
        for item in items:
            mask |= item
        kind = (1 if RESTORE_SPECIAL in items else 2) if items else 0
        for content in (0, 1, 2, 4, 128, 256, RESTORE_SPECIAL, 0xFFFFFFFF):
            start = bytearray(b"\xA7" * 0x40)
            put(start, 0xC, len(items), mask, kind, *items, *([0] * (8 - len(items))))
            end = bytearray(start)
            if clear:
                remainder = list(items)
                if content in items:
                    remainder.remove(content)
                    put(end, 0xC, len(remainder), mask & ~content,
                        kind if remainder else 0, *remainder, *([0] * (8 - len(remainder))))
                elif not items:
                    put(end, 0x14, 0)
                # The void original passage does not promise a scalar return.
                status = None
            else:
                proposed = 1 if content == RESTORE_SPECIAL else 2
                if not content & mask and (kind == proposed or kind != 2):
                    if kind == 1 and proposed != kind:
                        put(end, 8, *([0] * 12))
                        current, current_mask = [], 0
                    else:
                        current, current_mask = list(items), mask
                    if len(current) < 8:
                        current.append(content)
                        put(end, 0xC, len(current), current_mask | content, proposed, *current)
                status = None
            yield (OBJECT, content, 0xA6, 0x16), {OBJECT: (bytes(start), bytes(end))}, {}, status


def target_cases():
    rows = ((1, 0x123, 6, 3, 0x70652), (2, 0x456, 8, 5, 0x17269), (1, 0x789, 16, 9, 0x4869))
    raw = b"".join(packed(*row) for row in rows)
    for length in (0, 1, 2, 3):
        for kind in (0, 1, 2, 3, 0xFFFFFFFF):
            for selection in (0, 2, 3, 4, 5, 0xFFFF, 0x10000, 0xFFFFFFFF):
                start = bytearray(b"\xA7" * 0x500)
                put(start, 0x4E0, PARAMS, 0xAB6, length)
                end = bytearray(start)
                match = next((index for index in range(length) if rows[index][0] == kind), None)
                status = 1
                if match is not None and (selection == 0xFFFF or selection < rows[match][3]):
                    put(end, 0x4E4, PARAMS + 20 * match)
                    put(end, 0x4D4, selection)
                    status = 0
                yield ((OBJECT, kind, selection, 0x16), {OBJECT: (bytes(start), bytes(end)), PARAMS: (raw, raw)}, {}, status)


def global_cases(va):
    if va == SET_SUPPORT:
        flag, selection = 0xCEDF90, 0xCEDF14
        for mask in (0, 0x40, 0xFE12, 0xFFFFFFFF):
            for item in (0, 1, 2, 0xFFFFFFFF):
                start = {flag: mask, selection: 0xA7A7A7A7}
                if item in (0, 1):
                    end = {flag: (mask if item else 8) | 0xB5, selection: item}
                    status = 0
                else:
                    end, status = start, 5
                yield (item, 0xA7, 0x77, 0xBB), {}, {key: (start[key], end[key]) for key in start}, status
    elif va == SET_STILL:
        ptr, length, gate = STILL_FIELDS
        for mode in (0, 1, 0x10):
            for memory in (0, OBJECT):
                for size in (0, 1, 32, 0xFFFFFFFF):
                    status = 10 if mode else 5 if not memory or not size else 0
                    yield (memory, size, 0xA7, 0xB9), {}, {
                        ptr: (0xA712, memory if status == 0 else 0xA712),
                        length: (3, size if status == 0 else 3), gate: (mode, mode),
                    }, status
    else:
        ptr, length, _gate = STILL_FIELDS
        for memory in (0, OBJECT):
            for size in (0, 1, 32, 0xFFFFFFFF):
                for result_pointer in (0, PARAMS):
                    for count_pointer in (0, SECOND):
                        status = 5 if not result_pointer or not count_pointer else 10 if not memory or not size else 0
                        yield (result_pointer, count_pointer, 0xA7, 0xB9), {
                            PARAMS: (b"\xA7" * 4, packed(memory) if not status else b"\xA7" * 4),
                            SECOND: (b"\xA7" * 4, packed(size) if not status else b"\xA7" * 4),
                        }, {ptr: (memory, memory), length: (size, size)}, status


def test_body(machine, row, reverse):
    va = row["va"]
    base = machine.image.target.base
    cases = list(index_cases() if va == INDEX else restore_cases(va == CLEAR) if va in (CLEAR, RESTORE)
                 else target_cases() if va == TARGET else global_cases(va))
    coverage = set()
    records = []
    cfg_providers = {pc for entry in row["graph"] if entry != va
                     for pc in machine.provider_starts[entry]}
    seen_provider = set()

    def trace_provider(_cpu, pc, _width, _data):
        if pc != linked.SENTINEL and not base + va <= pc < base + va + row["export"]["size"]:
            seen_provider.add(pc - base)

    hook = machine.uc.hook_add(machine.unicorn.UC_HOOK_CODE, trace_provider)
    for args, fields, globals_, result in reversed(cases) if reverse else cases:
        for address, (before, _after) in fields.items():
            machine.uc.mem_write(address - len(GUARD), GUARD + before + GUARD)
        for address, (before, _after) in globals_.items():
            machine.uc.mem_write(base + address, packed(before))
        machine.arguments = [*args, *([0xA7A7A7A7] * 16)]
        machine.accesses.clear()
        run = machine.run(base + va, base + va + row["export"]["size"], "original-object-state")
        if run["outcome"] != "return" or (result is not None and int(run["r0_r1"][0], 16) != result):
            raise ValueError(f"{va:#x}: original status differs for {args}, {run['outcome']} {run['r0_r1']}")
        for address, (_before, after) in fields.items():
            observed = machine.uc.mem_read(address - len(GUARD), len(after) + 2 * len(GUARD))
            if bytes(observed) != GUARD + after + GUARD:
                raise ValueError(f"{va:#x}: original guarded state differs for {args}")
        observed_global = {base + address: before for address, (before, _after) in globals_.items()}
        for kind, address, width, value in machine.accesses:
            if kind != "W" or linked.STACK_LOW <= address <= address + width <= STACK_HIGH:
                continue
            if address in observed_global and width == 4:
                observed_global[address] = value
            elif not any(home <= address <= address + width <= home + len(pair[0]) for home, pair in fields.items()):
                raise ValueError(f"{va:#x}: original write leaves the typed field scope at {address:#x}")
        if observed_global != {base + address: after for address, (_before, after) in globals_.items()}:
            raise ValueError(f"{va:#x}: original mutable global prediction differs for {args}")
        coverage.update(pc - base for pc in run["own"])
        records.append([args, result, sha256(repr(fields).encode()).hexdigest(), globals_, run["trace_sha256"]])
    machine.uc.hook_del(hook)
    required = {int(pc) for pc in row["cfg"]["insns"]}
    if coverage != required or seen_provider != cfg_providers:
        raise ValueError(f"{va:#x}: original instruction coverage differs: "
                         f"{[hex(pc) for pc in sorted(required-coverage)]} / {[hex(pc) for pc in sorted(cfg_providers-seen_provider)]}")
    return {"va": va, "cases": len(cases), "owned_instructions": len(coverage), "provider_instructions": len(seen_provider),
            "result_sha256": sha256(json.dumps(sorted(records, key=repr), sort_keys=True).encode()).hexdigest()}
