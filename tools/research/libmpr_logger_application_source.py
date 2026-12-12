"""Verify native recording source records, partial updates, and exact diagnostics."""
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

ROOTS = (0x8A5218, 0x54A130, 0x530A34)
LABELS = (0xA3CC21, 0xA3914B, 0x9BD343, 0xA3CC3A, 0xA3CC47, 0xA3CC73, 0xA3CC89, 0xA42EAC, 0x9A79DF, 0xA3CC92)
COMMAND = 0x10000009
RECORDS = tuple((index, index & 1, index + 1, (0, 5, 11, 0xFFFFFFFF, 3, 5, 6, 8), index & 1) for index in range(4))


def cases():
    states = (1, 5, 1, 5)
    for vector in recorder.vectors(recorder.AUDIO):
        state, gate, count, null, _, statuses, _ = vector
        yield state, gate, count, null, statuses, 0, RECORDS
        if 0 <= count <= 4 and (count == 0 or not null):
            yield state, gate, count, null, statuses, 1, RECORDS
    for selector, length, trace in ((2, 1, 1), (0xFFFFFFFF, 1, 1), (0, 0, 1), (1, 8, 1), (1, 9, 0), (1, 0xFFFFFFFF, 0)):
        for position in (0, 1):
            records = list(RECORDS)
            records[position] = (position, selector, length, RECORDS[position][3], 1)
            yield 3, 0, 2, False, states, trace, records
    for choice in (11, 12, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF):
        yield 4, 0, 2, False, states, 1, (RECORDS[0], (1, 1, 8, (1, 2, 3, choice, 6, 7, 8, 11), 0), *RECORDS[2:])


def source_name(slot):
    label = f'guest-input-{slot}'.encode('ascii')
    return label + b'\x00' + (b'\xA7' * (31 - len(label)))


def record_bytes(record):
    slot, selector, length, members, enabled = record
    return struct.pack('<11I', slot, selector, length, *members) + bytes((enabled,)) + source_name(slot) + MARKER*3


def expected(image, state, gate, count, null, statuses, records):
    if state not in (3, 4):
        return 10, (0, 0, 0)
    if gate:
        return 0, (0, 0, 0)
    if not 1 <= count <= 4 or null:
        return 5, (0, 0, 0)
    slot_reads = copies = clears = 0
    for slot, selector, length, members, enabled in records[:count]:
        status = statuses[slot]
        slot_reads += 1 if status == 1 else 2
        if status not in {1, 5}:
            return 10, (slot_reads, copies, clears)
        if selector not in {0, 1}:
            return 5, (slot_reads, copies, clears)
        offset = 0x108 * slot
        recorder.store(image, offset + 0x166C, selector)
        if length > 8:
            return 5, (slot_reads, copies, clears)
        recorder.store(image, offset + 0x1670, length)
        for index, value in enumerate(members[:length]):
            if 11 < value < 0x80000000:
                return 5, (slot_reads, copies, clears)
            recorder.store(image, offset + 0x1674 + 4*index, value)
        start = offset + 0x1695
        image[start:start+32] = source_name(slot) if enabled else bytes(32)
        recorder.store(image, offset + 0x1694, enabled, 1)
        copies += int(bool(enabled))
        clears += int(not enabled)
    return 0, (slot_reads, copies, clears)


def bytes_decimal(number):
    return str(number).encode('ascii')


def expected_text(bridge, records, count):
    head, row, slot_label, selector_label, length_label, length_end, member, member_label, member_end, name_label = map(bridge.text, LABELS)
    prefix = b'[' + bridge.text(monitor.MONITOR_TAG) + b']'
    data = [prefix + head + b'\r\n']
    for number, (slot, selector, length, members, enabled) in enumerate(records[:count]):
        name_pointer = int.from_bytes(bridge.raw.read(0xB2A8A0 + 4*selector, 4), 'little') if selector in {0, 1} else 0xAD01C4
        data.append(row + bytes_decimal(number) + slot_label + bytes_decimal(slot) + selector_label + bridge.text(name_pointer) + b'\r\n')
        data.append(length_label + bytes_decimal(length) + length_end)
        for index, value in enumerate(members[:length]):
            data.append(member + bytes_decimal(index) + member_label + bytes_decimal(value) + member_end)
        data.append(b'\r\n')
        if enabled:
            data.append(name_label + source_name(slot).split(b'\0')[0] + b'\r\n')
    return b''.join(data)


def examine(bridge, reverse, depth, index):
    va = ROOTS[depth]
    size, symbol, shard = index[va]
    decoder = xref.FlowDecoder(bridge.raw)
    expected_code = {entry: set(decoder.decode(entry, entry + index[entry][0], True).insns) for entry in ROOTS[depth:]}
    coverage = defaultdict(set)
    receipts = []
    inputs = tuple(cases())
    for mode in ((1, 0) if reverse else (0, 1)):
        bridge.text_gate(mode)
        for state, gate, count, null, statuses, trace, records in reversed(inputs) if reverse else inputs:
            bridge.user.mem_write(OBJECT, MARKER * 0x6800)
            bridge.put(OBJECT, FEA)
            bridge.put(FEA + 4, CORE)
            bridge.put(FEA + 0x94, bridge.mpr + CTX)
            image = bytearray(MARKER * recorder.EXTENT)
            recorder.store(image, 0x2BC, state)
            for i, status in enumerate(statuses):
                recorder.store(image, 0x108*i + recorder.SLOT_STATUS, status)
            bridge.user.mem_write(CORE, bytes(image))
            bridge.user.mem_write(PARAMS, b''.join(map(record_bytes, records)))
            bridge.user.mem_write(bridge.mpr + 0xCEF2DD, bytes((trace,)))
            bridge.user.mem_write(bridge.mpr + recorder.GATE, bytes((gate,)))
            cursor = CAP - 7 if state & 1 else 19
            bridge.put(SHARED, 0, 0, cursor, cursor)
            bridge.user.mem_write(SHARED + 0x10, MARKER * CONTROL_CAP)
            bridge.user.mem_write(BUFFER, MARKER * CAP)
            result, provider_counts = expected(image, state, gate, count, null, statuses, records)
            memory = bytearray(bridge.user.mem_read(OBJECT, 0x6800))
            memory[CORE-OBJECT:CORE-OBJECT+len(image)] = image
            if depth:
                queue = ()
            else:
                group, command = scalar.header(COMMAND, 0, synchronous=True)
                queue = [scalar.record_words(group, command)] if null else []
                if not null:
                    for i, (slot, selector, *tail) in enumerate(records[:2 if count > 1 else 1]):
                        queue.append(scalar.record_words(*scalar.header(COMMAND, i, synchronous=True), slot, selector))
                queue.append(scalar.record_words(group, 0x4009, result))
                queue = tuple(queue)
            args = ((OBJECT, FEA, CORE)[depth], 0 if null else PARAMS, count, 0)
            _, receipt = bridge.run(va, size, oracle.Input(args, queue, result=result), bool(mode), state & 1)
            entries = tuple(bridge.trace[bridge.mpr + entry] for entry in ROOTS[depth:])
            trampoline = tuple(bridge.trace[bridge.mpr + entry] for entry in (recorder.SLOT_READ, 0x193D88, 0x193D7C))
            if trampoline != provider_counts or entries != (1,) * len(entries) or bridge.user.mem_read(OBJECT, 0x6800) != memory:
                raise ValueError(f'{va:#x}/{state}/{trace}/{mode}: original fields or providers disagree')
            text = expected_text(bridge, records, count) if mode and trace and depth < 2 else b''
            bridge.text_check(text, cursor)
            native = set(bridge.trace)
            for entry, addresses in expected_code.items():
                coverage[entry].update(pc for pc in addresses if bridge.mpr + pc in native)
            receipts.append((mode, trace, state, gate, count, null, statuses, records, provider_counts, receipt,
                             sha256(memory).hexdigest(), sha256(text).hexdigest()))
    if coverage != expected_code:
        raise ValueError('Original source-record ownership coverage differs')
    return {'va':va,'size':size,'export':symbol,'function_shard':shard,'cases':len(receipts),
            'application_coverage':{hex(entry):len(pcs) for entry, pcs in sorted(coverage.items())},
            'receipt_sha256':sha256(json.dumps(sorted(receipts,key=repr),sort_keys=True).encode()).hexdigest()}
