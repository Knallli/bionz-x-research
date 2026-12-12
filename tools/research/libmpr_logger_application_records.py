"""Verify native record setters with both stock loggers and exact field outcomes."""
from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
import json
import struct

from tools.research.libmpr_logger_application_mixed import (
    BUFFER, CAP, CONTROL_CAP, CORE, CTX, FEA, MARKER, OBJECT, PARAMS, SHARED,
)
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_iflog_contracts as prior
from tools.research import libmpr_iflog_oracles as scalar
from tools.research import libmpr_iflog_sequence_oracles as oracle
from tools.research import libmpr_object_family_contracts as monitor
from tools.research import libmpr_returning_record_config as recorder

CONFIG = {
    0x8A5300: (0x10000006, 0x549F2C, 0x549FD8, recorder.AUDIO, 0x530924, (0xA3CBB7, 0xA3914B, 0x9BD343, 0xA3C27E)),
    0x8A5110: (0x1000000D, 0x54A3E0, 0x54A4B8, recorder.FACE, 0x530D58, (0xA3CD08, 0xA3914B, 0x9BD343, 0xA3CD2D, 0xB3E5C8, 0xB3E5DC)),
    0x8A4FD4: (0x1000006D, 0x54ACF0, 0x54AD90, recorder.CACHE, 0x531104, (0xA3CF64, 0xA3914B, 0x9BD343, 0xA3CF81)),
    0x8A52B4: (0x10000007, 0x549FD8, 0x54A084, 0x530924, 0x5309B0, (0xA3CBD3, 0xA3914B, 0x9BD343, 0xA3CBEC)),
    0x8A5268: (0x10000008, 0x54A084, 0x54A130, 0x5309B0, 0x530A34, (0xA3CBF6, 0xA3914B, 0x9BD343, 0xA3CC13)),
    0x8A4F04: (0x1000005F, 0x549D28, 0x549DD4, 0x530718, 0x53079C, (0xA3CB38, 0xA3914B, 0x9BD343, 0xA3CB56)),
    0x8A4EB8: (0x10000060, 0x549DD4, 0x549E80, 0x53079C, 0x530820, (0xA3CB65, 0xA3914B, 0x9BD343, 0xA3CB85)),
    0x8A534C: (0x10000005, 0x549E80, 0x549F2C, 0x530820, 0x5308A4, (0xA3CB92, 0xA3914B, 0x9BD343, 0xA3CBAC)),
    0x8A3098: (0x1000005A, 0x54A810, 0x54A8AC, 0x5326C8, 0x53279C, (0xA3CE1B, 0xA3914B, 0x9BD343, 0xA39155)),
    0x8A3038: (0x1000005B, 0x54A8AC, 0x54A94C, 0x53279C, 0x532878, (0xA3CE39, 0xA3914B, 0x9BD343, 0xA39189)),
    0x8A2FD8: (0x1000005C, 0x54A94C, 0x54A9EC, 0x532878, 0x532954, (0xA3CE5E, 0xA3914B, 0x9BD343, 0xA391BE)),
    0x8A540C: (0x1000005D, 0x54A9EC, 0x54AA8C, 0x532954, 0x532A30, (0xA3CE7F, 0xA3914B, 0x9BD343, 0xA391EF)),
    0x8A4F50: (0x1000004F, 0x54A6AC, 0x54A768, 0x530F18, 0x530F98, (0xA3CDAD, 0xA3914B, 0x9BD343, 0xA3CDCB, 0xA3CDE2)),
    0x8A33D4: (0x1000000F, 0x54A558, 0x54A5D8, 0x530E04, 0x530E8C, (0xA3CD70, 0xA3914B, 0x9BD343)),
    0x8A5060: (0x10000011, 0x54A768, 0x54A810, recorder.MEDIA, 0x5311BC, (0xA3CDFD, 0xA3914B, 0x9BD343, 0xA38F00)),
}
SELECTORS = {
    0x530924: (0x1664, {0, 1, 3, 5}, 0xB2A9A0, 3),
    0x5309B0: (0x1668, set(range(13)), 0xB2A820, 12),
    0x530718: (0x16FC, set(range(5)), 0xB2E0C8, 4),
    0x53079C: (0x16F8, set(range(3)), 0xB2E08C, 2),
    0x530820: (0x165C, set(range(32)), 0xB2E0EC, 31),
}
LOOP = {
    0x5326C8: (0x16E8, 4, 0xA3912F),
    0x53279C: (0x16EC, 4, 0xA39166),
    0x532878: (0x16F0, 4, 0xA3919F),
    0x532954: (0x16F4, 1, 0xA391D0),
}
LOOP_MODE = 0x5326C8
RESTART = 0x532954
QUALITY = 0x530820
OUC = 0x530F18
ARI = 0x530E04
ARI_SOURCE = PARAMS + 0x100
TRACE = 0xCEF2DD


def decimal(value):
    return str(value).encode('ascii')


def as_word(bridge, va):
    return struct.unpack('<I', bridge.raw.read(va, 4))[0]


def textual_body(bridge, root, labels, records, count, table=oracle.MEDIA_FIXTURES[0]):
    prefix = b'[' + bridge.text(monitor.MONITOR_TAG) + b']'
    head, line, slot, *fields = map(bridge.text, labels)
    expected = [prefix + head + b'\r\n']
    for ordinal, row in enumerate(records[:count]):
        section = line + decimal(ordinal) + slot + decimal(row[0])
        if root == ARI:
            expected.append(section + b'\r\n')
            continue
        kind, *tail = fields
        section += kind
        if root == recorder.AUDIO or root in SELECTORS:
            index = row[1]
            table, upper = SELECTORS[root][2:] if root in SELECTORS else (0xB2E098, 9)
            text = as_word(bridge, table + 4 * index) if index <= upper else 0xAD01C4
            section += bridge.text(text)
        elif root == recorder.FACE:
            section += bridge.text(0xB7E6DB if row[1] & 255 else 0xB20571)
            section += tail[0] + decimal(row[1] >> 16) + tail[1] + decimal(row[2] & 65535)
        elif root == LOOP_MODE:
            section += f'{row[1]:08X}'.encode('ascii')
        elif root == recorder.MEDIA:
            section += f'{row[1]:08X}'.encode('ascii')
            index = oracle.media_id(table, row[1])
            section += bridge.text(0xB3BC73)
            section += bridge.text(0xAAF1D1) if index == 0xFFFF else decimal(index)
            section += bridge.text(0xB319F8)
        elif root == OUC:
            section += decimal(row[1] & 255) + tail[0] + decimal(row[1] >> 16)
        else:
            section += decimal(row[1] if root in LOOP and root != RESTART else row[1] & 255)
        expected.append(section + b'\r\n')
    return b''.join(expected)


def queue_entries(api, core, records, count, null, returned, table):
    result = []
    if null:
        result.append(scalar.record_words(*scalar.header(api, 0, synchronous=True)))
    elif core == OUC:
        # Both diagnostic ordinals read record one, while application processes each slot normally.
        slot, value = records[0]
        for n in range(2 if count > 1 else 1):
            result.append(scalar.record_words(*scalar.header(api, 2*n, synchronous=True), slot, value & 255))
            result.append(scalar.record_words(*scalar.header(api, 2*n + 1, synchronous=True), value >> 16, 0))
    else:
        ordinal = 0
        for row in records[:2 if count > 1 else 1]:
            if core in LOOP and core != RESTART:
                payload = row[0], row[1] >> 16, row[1] & 65535
            elif core == ARI:
                payload = row[0], int(bool(row[1]))
            elif core == recorder.MEDIA:
                payload = row[0], oracle.media_id(table, row[1])
            else:
                # Restart takes the second slot from record two and repeats record one's byte.
                value = records[0][1] if core == RESTART else row[1]
                if core in {recorder.CACHE, recorder.FACE, RESTART}:
                    value &= 255
                payload = row[0], value
            result.append(scalar.record_words(*scalar.header(api, ordinal, synchronous=True), *payload))
            ordinal += 1
            if core == recorder.FACE:
                result.append(scalar.record_words(*scalar.header(api, ordinal, synchronous=True), row[1] >> 16, row[2]))
                ordinal += 1
    group, _ = scalar.header(api, 0, synchronous=True)
    result.append(scalar.record_words(group, 0x4000 | api & 255, returned))
    return tuple(result)


def cases(core):
    for vector in recorder.vectors(recorder.AUDIO if core in SELECTORS or core in LOOP or core in {OUC, ARI} else core):
        if core in SELECTORS:
            state, gate, count, null, records, statuses, priors = vector
            records = tuple((slot, 1) for slot, selector in records)
            vector = state, gate, count, null, records, statuses, priors
        if core == ARI:
            state, gate, count, null, records, statuses, priors = vector
            records = tuple((slot, ARI_SOURCE + 0x20 * slot) for slot, selector in records)
            vector = state, gate, count, null, records, statuses, priors
        yield 0, vector
        _, _, count, null, *_ = vector
        if 0 <= count <= 4 and (count == 0 or not null):
            yield 1, vector
    if core in {recorder.AUDIO, recorder.FACE}:
        for selector in ((*range(11), 0xFFFFFFFF) if core == recorder.AUDIO else (0, 1, 0x0100, 0xFFFFFFFF)):
            yield 1, (3, 0, 1, False, ((0, selector, 0x1234),) if core == recorder.FACE else ((0, selector),), (1, 5, 1, 5), ((7, 0),)*4)
    if core in SELECTORS:
        _, allowed, _, text_limit = SELECTORS[core]
        for selector in (*range(max(text_limit, max(allowed)) + 2), 0x80000000, 0xFFFFFFFF):
            for position in (0, 1) if selector not in allowed else (0,):
                records = tuple((slot, selector if slot == position else 1) for slot in range(4))
                yield 1, (4, 0, 2, False, records, (1, 5, 1, 5), ((7, 0),) * 4)
    if core in LOOP or core == OUC:
        for value in (0, 1, 0xFF, 0x100, 0x12345678, 0x80000000, 0xFFFFFFFF):
            yield 1, (4, 0, 2, False, ((0, value), (1, 0xBAD7105)), (1, 5, 1, 5), ((7, 0),) * 4)
    if core == ARI:
        for missing in range(3):
            records = tuple((slot, 0 if slot == missing else ARI_SOURCE + 0x20 * slot) for slot in range(4))
            yield 1, (4, 0, 4, False, records, (1, 5, 1, 5), ((7, 0),) * 4)


def predicted(core, original, records, state, statuses, gate, count, null, priors, copies):
    if core not in SELECTORS and core not in LOOP and core not in {OUC, ARI}:
        return recorder.expected(core, original, records, state, statuses, gate, count, null, priors)
    image = bytearray(original)
    if state not in (3, 4):
        return 10, image, 0
    if gate:
        return 0, image, 0
    if null or not 1 <= count <= 4:
        return 5, image, 0
    if core == ARI:
        offset, width, allowed = 0x16D5, 16, None
    elif core == OUC:
        offset, width, allowed = 0x16E5, 1, None
    elif core in LOOP:
        offset, width, _ = LOOP[core]
        allowed = None
    else:
        offset, allowed, *_ = SELECTORS[core]
        width = 4
    calls = 0
    for slot, selector in records[:count]:
        slot_state = statuses[slot]
        calls += 1 if slot_state == 1 else 2
        if slot_state not in {1, 5}:
            return 10, image, calls
        if allowed is not None and selector not in allowed:
            return 5, image, calls
        if core == ARI:
            if not selector:
                return 5, image, calls
            location = offset + recorder.SLOT * slot
            image[location:location + width] = copies[selector]
            continue
        recorder.store(image, offset + recorder.SLOT * slot, selector, width)
        if core == OUC:
            recorder.store(image, offset + 1 + recorder.SLOT * slot, selector >> 16, 2)
    return 0, image, calls


def verify_one(bridge, reverse, outer, row, depth):
    size, symbol, shard = row
    api, fea, fea_end, core, core_end, labels = CONFIG[outer]
    va = (outer, fea, core)[depth]
    command_offset = {recorder.FACE: 108, QUALITY: 100, RESTART: 88, OUC: 128, recorder.MEDIA: 96}.get(core, 92 if core in LOOP else 72)
    if as_word(bridge, outer + command_offset) != api:
        raise ValueError(f'{outer:#x}: fixed original recorder command differs')
    decoder = xref.FlowDecoder(bridge.raw)
    layers = ((outer, outer + command_offset + 4), (fea, fea_end), (core, core_end),
              (recorder.SLOT_READ, recorder.SLOT_READ + 20))
    if layers[depth] != (va, va + size):
        raise ValueError(f'{va:#x}: expected original extent differs from pinned index')
    required = {address: set(decoder.decode(address, ending, True).insns) for address, ending in layers[depth:]}
    seen = defaultdict(set)
    inputs = [(trace, values, 0, 0) for trace, values in cases(core)]
    if va == outer and core in {QUALITY, OUC}:
        for override in (1, 0x80):
            for value in (0, 31, 32, 0xFFFFFFFF):
                for count in (0, 1, 4):
                    vector = (3, 0, count, False, tuple((slot, 7) for slot in range(4)), (1, 5, 1, 5), ((7, 0),)*4)
                    inputs.append((1, vector, override, value))
    if core == recorder.MEDIA:
        records = ((0, 0x1234), (1, 0x4321), (2, 0), (3, 0xFFFFFFFF))
        for index in range(5):
            vector = (3, 0, 4, False, records, (1, 5, 1, 5), ((7, 0),) * 4)
            inputs.append((1, vector, 0, index + 1))
    receipts = []
    for mode in ((1, 0) if reverse else (0, 1)):
        bridge.text_gate(mode)
        for number, (trace, values, override, override_selector) in enumerate(reversed(inputs) if reverse else inputs):
            state, gate, count, null, records, statuses, priors = values
            # The outer diagnostic logs up to two records before the application count check.
            # Keep those two declared even for one-record switch-table vectors.
            records = (*records, *((1, 0, 0),) * (4 - len(records))) if core == recorder.FACE else (*records, *((1, 0),) * (4 - len(records)))
            bridge.user.mem_write(OBJECT, MARKER * 0x6800)
            bridge.put(OBJECT, FEA)
            bridge.user.mem_write(OBJECT + 0xC, bytes((override,)))
            bridge.put(OBJECT + 0x10, override_selector)
            if core == OUC:
                override_fields = (override_selector & 0xFFFF0000) | ((override_selector & 255) << 8) | override
                bridge.put(OBJECT + 0x14, override_fields)
            bridge.put(FEA + 4, CORE)
            bridge.put(FEA + 0x94, bridge.mpr + CTX)
            original = bytearray(MARKER * recorder.EXTENT)
            recorder.store(original, recorder.STATE, state)
            if core in LOOP:
                recorder.store(original, 4, bridge.mpr + CTX)
            for i, status in enumerate(statuses):
                recorder.store(original, recorder.SLOT * i + recorder.SLOT_STATUS, status)
                if core == recorder.MEDIA:
                    recorder.store(original, recorder.SLOT*i + 0x1648, 0x1234)
                    recorder.store(original, recorder.SLOT*i + 0x164C, 0x4321)
            if core == recorder.MEDIA:
                for index, (slot, target) in enumerate(priors):
                    recorder.store(original, 0x1A60 + 4*index, slot)
                    recorder.store(original, 0x1A70 + 4*index, target)
            bridge.user.mem_write(CORE, bytes(original))
            raw = b''.join(struct.pack(f'<{len(record)}I', *record) for record in records)
            bridge.user.mem_write(PARAMS, raw)
            copies = {}
            if core == ARI:
                for slot, source in records:
                    if source:
                        payload = bytes((0xB9 + state + 13*slot + 17*index) & 255 for index in range(16))
                        copies[source] = payload
                        bridge.user.mem_write(source, payload)
            bridge.user.mem_write(bridge.mpr + recorder.GATE, bytes((gate,)))
            bridge.user.mem_write(bridge.mpr + TRACE, bytes((trace,)))
            if override and core == OUC:
                # The supplied mid-byte remains untouched by the original override.
                records = tuple((row[0], (override_selector & 0xFFFF00FF) | (row[1] & 0xFF00)) if i < count else row
                                for i, row in enumerate(records))
            elif override:
                records = tuple((row[0], override_selector if i < count else row[1]) for i, row in enumerate(records))
            status, state_after, slot_calls = predicted(core, original, records, state, statuses, gate, count, null, priors, copies)
            before = bytearray(bridge.user.mem_read(OBJECT, 0x6800))
            before[CORE-OBJECT:CORE-OBJECT+len(state_after)] = state_after
            for i in range(count) if override else ():
                recorder.store(before, PARAMS - OBJECT + 8*i + 4, records[i][1])
            table = oracle.MEDIA_FIXTURES[0]
            if core == recorder.MEDIA and override_selector:
                index = override_selector - 1
                slots = [0] * 5
                slots[index] = 0x1234
                slots[(index + 1) % 5] = 0x4321
                table = tuple(slots)
            queue = () if depth else queue_entries(api, core, records, count, null, status, table)
            args = ((OBJECT, FEA, CORE)[depth], 0 if null else PARAMS, count, 0)
            cursor = CAP - 7 if count & 1 else 19
            bridge.put(SHARED, 0, 0, cursor, cursor)
            bridge.user.mem_write(SHARED + 0x10, MARKER * CONTROL_CAP)
            bridge.user.mem_write(BUFFER, MARKER * CAP)
            entry_count = (int(depth < 2), 1, slot_calls)
            text = textual_body(bridge, core, labels, records, count, table) if mode and trace and depth < 2 else b''
            if core in LOOP and mode and state in (3, 4) and not gate and not null and 1 <= count <= 4:
                valid_count = 0
                for slot, selector in records[:count]:
                    if statuses[slot] not in {1, 5}:
                        break
                    valid_count += 1
                text += textual_body(bridge, core, (LOOP[core][2], *labels[1:]), records, valid_count)
            try:
                _, receipt = bridge.run(va, size, oracle.Input(args, queue, table=table, result=status), bool(mode), count & 1)
                counts = tuple(bridge.trace[bridge.mpr + entry] for entry in (fea, core, recorder.SLOT_READ))
                if counts != entry_count or bridge.user.mem_read(OBJECT, 0x6800) != before:
                    raise ValueError(f'Original provider entries or protected field state differ: {counts} versus {entry_count}')
                if core == ARI:
                    expected_copies = 0
                    if state in (3, 4) and not gate and not null and 1 <= count <= 4:
                        for slot, source in records[:count]:
                            if statuses[slot] not in {1, 5} or not source:
                                break
                            expected_copies += 1
                    libc = bridge.image.by_name['libc.so.6']
                    native_copy = (libc.base + libc.defined['memcpy'].value) & ~1
                    if bridge.trace[native_copy] != expected_copies:
                        raise ValueError('Original libc copy count differs')
                bridge.text_check(text, cursor)
            except Exception as error:
                raise ValueError(f'{va:#x}/{mode}/{trace}/{number}/{count}/{state}/{null}: {error}') from error
            native = set(bridge.trace)
            for entry, addresses in required.items():
                seen[entry].update(pc for pc in addresses if bridge.mpr + pc in native)
            receipts.append([mode, trace, values, override, override_selector, entry_count, receipt, sha256(text).hexdigest(), sha256(before).hexdigest()])
    if seen != required:
        absent = {hex(start): [hex(pc) for pc in sorted(wanted - seen[start])] for start, wanted in required.items() if wanted != seen[start]}
        raise ValueError(f'{va:#x}: native recorder coverage differs: {absent}')
    return {'va':va,'export':symbol,'function_shard':shard,'size':size,'cases':len(receipts),
            'application_coverage':{hex(entry):len(pcs) for entry, pcs in sorted(seen.items())},
            'receipt_sha256':sha256(json.dumps(sorted(receipts,key=repr),sort_keys=True).encode()).hexdigest()}
