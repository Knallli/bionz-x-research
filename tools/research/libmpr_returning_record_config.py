"""Verify native FeaCore record setters over exact typed record and slot state."""
from __future__ import annotations

from hashlib import sha256
import json
import struct

from tools.research.libmpr_returning_enums import STACK_HIGH
from tools.research import elf_linked_specs as linked

THIS = linked.ARENA_LOW + 0x8000
PARAMS = THIS + linked.OBJECT_SIZE
EXTENT = 0x1C00
GATE = 0xCEF360
SLOT = 0x108
STATE = 0x2BC
SLOT_STATUS = 0x1728
FALLBACK_STATUS = 0xA
BAD_PARAMETER = 5
VALID_SLOT = {1, 5}
SLOT_READ = 0x537BD0
AUDIO = 0x5308A4
FACE = 0x530CD8
SUBSTREAM = 0x530F98
CACHE = 0x531088
MEDIA = 0x531104
ENTRIES = {AUDIO, FACE, SUBSTREAM, CACHE, MEDIA}


def store(buffer, offset, word, width=4):
    buffer[offset:offset + width] = (word & (1 << (8 * width)) - 1).to_bytes(width, "little")


def expected(va, original, records, state, statuses, gate, count, null, prior_indices):
    image = bytearray(original)
    if state not in (3, 4):
        return FALLBACK_STATUS, image, 0
    if va != MEDIA and gate:
        return 0, image, 0
    if null or not 1 <= count <= 4:
        return BAD_PARAMETER, image, 0
    calls = 0
    for row_number, row in enumerate(records[:count]):
        slot = row[0]
        if statuses[slot] not in VALID_SLOT:
            return FALLBACK_STATUS, image, calls + 2
        calls += 1 if statuses[slot] == 1 else 2
        offset = SLOT * slot
        if va == AUDIO:
            store(image, offset + 0x1660, row[1])
        elif va == FACE:
            store(image, offset + 0x16C4, row[1], 1)
            store(image, offset + 0x16C6, row[1] >> 16, 2)
            store(image, offset + 0x16C8, row[2], 2)
        elif va == CACHE:
            store(image, offset + 0x1724, row[1], 1)
        elif va == SUBSTREAM:
            enable = row[1] & 255
            store(image, offset + 0x1700, enable, 1)
            if enable:
                if (row[8] > 5 or row[9] > 3 or row[2] > 0x19 or row[5] > 11
                        or row[5] in (8, 9) or row[6] > 4 or row[7] > 2):
                    return BAD_PARAMETER, image, calls
                for position, field in enumerate((8, 9, 2, 3, 4, 5, 6, 7)):
                    store(image, offset + 0x1704 + 4 * position, row[field])
        else:
            target = row[1]
            current_slot, current_target = prior_indices[row_number]
            if (current_slot == slot and current_target == target) or target not in {0x1234, 0x4321}:
                return BAD_PARAMETER, image, calls
            store(image, offset + 0x1650, target)
            store(image, offset + 0x173C, 1, 1)
    return 0, image, calls


def vectors(va):
    if va == FACE:
        prototype = (0, 0xAAA4478E, 0xD17E5555)
    elif va == SUBSTREAM:
        prototype = (0, 1, 25, 0xDEAD1928, 0xBAD7105, 11, 4, 2, 5, 3)
    elif va == MEDIA:
        prototype = (0, 0x1234)
    else:
        prototype = (0, 0xA1572BD3)
    records = tuple((index, *prototype[1:]) for index in range(4))
    statuses = (1, 5, 1, 5)
    priors = ((7, 0),) * 4
    for state, gate, count, null in ((0, 0, 1, False), (2, 0, 1, False), (5, 0, 1, False),
                                     (3, 1, 1, False), (3, 0, 1, True), (3, 0, 0, False),
                                     (3, 0, 5, False), (3, 0, 0xFFFFFFFF, False),
                                     (3, 0, 1, False), (4, 0, 2, False), (3, 0, 3, False), (4, 0, 4, False)):
        yield state, gate, count, null, records, statuses, priors
    for status in (0, 2, 3, 4, 6, 0xFFFFFFFF):
        for statuses_checked in ((status, *statuses[1:]), (statuses[0], status, *statuses[2:])):
            yield 3, 0, 2, False, records, statuses_checked, priors
    if va == SUBSTREAM:
        for position, values in ((1, (0, 0x100, 0xFF)), (8, (0, 6, 0xFFFFFFFF)), (9, (0, 4, 0xFFFFFFFF)),
                                 (2, (0, 26, 0xFFFFFFFF)), (5, tuple(range(13)) + (0xFFFFFFFF,)),
                                 (6, (0, 5, 0xFFFFFFFF)), (7, (0, 3, 0xFFFFFFFF))):
            for value in values:
                invalid = list(records[1])
                invalid[position] = value
                yield 3, 0, 2, False, (records[0], tuple(invalid), *records[2:]), statuses, priors
    if va == MEDIA:
        yield 3, 0, 4, False, records, statuses, ((0, 0x1234), *priors[1:])
        yield 3, 0, 4, False, records, statuses, ((0, 0x4321), (1, 0x1234), *priors[2:])
        yield 3, 0, 4, False, (records[0], (1, 0x4321), *records[2:]), statuses, priors
        yield 3, 0, 4, False, (records[0], (1, 0xFFFF), *records[2:]), statuses, priors


def examine(machine, row, reverse):
    va = row["va"]
    base = machine.image.target.base
    run_codes = set()
    providers = []
    provider_code = [0x537BD0, 0x537BD4, 0x537BD6, 0x537BD8, 0x537BDC, 0x537BE0, 0x537BE2]

    def trace_provider(_cpu, pc, _width, _data):
        if pc != linked.SENTINEL and not base + va <= pc < base + va + row["export"]["size"]:
            providers.append(pc - base)

    hook = machine.uc.hook_add(machine.unicorn.UC_HOOK_CODE, trace_provider)
    replies = []
    cases = list(vectors(va))
    for state, gate, count, null, records, statuses, priors in reversed(cases) if reverse else cases:
        providers.clear()
        original = bytearray(b"\xA7" * EXTENT)
        store(original, STATE, state)
        for slot, slot_status in enumerate(statuses):
            store(original, SLOT * slot + SLOT_STATUS, slot_status)
            store(original, SLOT * slot + 0x1648, 0x1234)
            store(original, SLOT * slot + 0x164C, 0x4321)
        for number, (current_slot, target) in enumerate(priors):
            store(original, 0x1A60 + 4 * number, current_slot)
            store(original, 0x1A70 + 4 * number, target)
        words = tuple(word for record in records for word in record)
        params = struct.pack(f"<{len(words)}I", *words)
        guard = b"\xD7" * 16
        machine.uc.mem_write(THIS - len(guard), guard + original + guard)
        machine.uc.mem_write(PARAMS - len(guard), guard + params + guard)
        machine.uc.mem_write(base + GATE, bytes((gate,)))
        machine.arguments = [THIS, 0 if null else PARAMS, count, 0xA7A7A7A7, *([0xBC12BC34] * 16)]
        machine.accesses.clear()
        run = machine.run(base + va, base + va + row["export"]["size"], "original-rec-config")
        result, memory, calls = expected(va, original, records, state, statuses, gate, count, null, priors)
        if (run["outcome"] != "return" or int(run["r0_r1"][0], 16) != result or providers != provider_code * calls):
            raise ValueError(f"{va:#x}: original return or provider route differs, {run['outcome']} {run['r0_r1']}, {calls}")
        if bytes(machine.uc.mem_read(THIS - len(guard), EXTENT + 2 * len(guard))) != guard + memory + guard:
            raise ValueError(f"{va:#x}: original object result or neighbor differs")
        if bytes(machine.uc.mem_read(PARAMS - len(guard), len(params) + 2 * len(guard))) != guard + params + guard:
            raise ValueError(f"{va:#x}: original parameter bytes or neighbor differs")
        for kind, address, width, _value in machine.accesses:
            if kind == "W" and not (THIS <= address <= address + width <= THIS + EXTENT
                                    or linked.STACK_LOW <= address <= address + width <= STACK_HIGH):
                raise ValueError(f"{va:#x}: original unexpected write {address:#x}")
        run_codes.update(pc - base for pc in run["own"])
        replies.append([state, gate, count, null, records, statuses, priors, result, calls,
                        sha256(memory).hexdigest(), run["trace_sha256"]])
    required = {int(pc) for pc in row["cfg"]["insns"]}
    if run_codes != required:
        raise ValueError(f"{va:#x}: missing original coverage {[hex(pc) for pc in sorted(required - run_codes)]}")
    machine.uc.hook_del(hook)
    return {"va": va, "cases": len(cases), "owned_instructions": len(run_codes),
            "result_sha256": sha256(json.dumps(sorted(replies)).encode()).hexdigest()}
