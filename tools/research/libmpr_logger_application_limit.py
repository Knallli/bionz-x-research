"""Verify native recording limit-time field copy and diagnostic projections."""
from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
import itertools
import json

from tools.research.libmpr_logger_application_mixed import (
    BUFFER, CAP, CONTROL_CAP, CORE, CTX, FEA, MARKER, OBJECT, PARAMS, SHARED,
)
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_iflog_contracts as prior
from tools.research import libmpr_iflog_oracles as scalar
from tools.research import libmpr_iflog_sequence_oracles as oracle
from tools.research import libmpr_object_family_contracts as monitor

ROOTS = (0x8A5020, 0x54AA8C, 0x5311BC)
FIELDS = (0xA3CEA0, 0xA3CEC0, 0xA3CEDA, 0xA3CEE2, 0xA3CEEC)
COMMAND = 0x1000004E


def cases():
    blobs = (bytes(4), bytes((0, 255, 197, 15)), bytes((0, 17, 56, 125)), bytes((1, 15, 23, 64)), bytes((255, 244, 30, 250)))
    for state, data in itertools.product((0, 2, 3, 4, 5, 0xFFFFFFFF), blobs):
        yield state, False, 0, data
        yield state, False, 1, data
    for state in (0, 3, 4):
        yield state, True, 0, bytes(4)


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
        for state, null, trace, data in reversed(inputs) if reverse else inputs:
            bridge.user.mem_write(OBJECT, MARKER * 0x6800)
            bridge.put(OBJECT, FEA)
            bridge.put(FEA + 4, CORE)
            bridge.put(FEA + 0x94, bridge.mpr + CTX)
            bridge.put(CORE + 0x2BC, state)
            bridge.user.mem_write(PARAMS, data)
            bridge.user.mem_write(bridge.mpr + 0xCEF2DD, bytes((trace,)))
            cursor = CAP - 7 if state & 1 else 19
            bridge.put(SHARED, 0, 0, cursor, cursor)
            bridge.user.mem_write(SHARED + 0x10, MARKER * CONTROL_CAP)
            bridge.user.mem_write(BUFFER, MARKER * CAP)
            result = 10 if state not in (3, 4) else 5 if null else 0
            memory = bytearray(bridge.user.mem_read(OBJECT, 0x6800))
            if result == 0:
                offset = CORE - OBJECT + 0x1AA4
                memory[offset:offset+4] = data
            if depth:
                events = ()
            else:
                group, command = scalar.header(COMMAND, data[0] if not null else 0, synchronous=True)
                fields = () if null else (int.from_bytes(data[1:3], 'big'), data[3])
                events = (scalar.record_words(group, command, *fields), scalar.record_words(group, 0x404E, result))
            args = ((OBJECT, FEA, CORE)[depth], 0 if null else PARAMS, 0, 0)
            _, receipt = bridge.run(va, size, oracle.Input(args, events, result=result), bool(mode), state & 1)
            counts = tuple(bridge.trace[bridge.mpr + entry] for entry in ROOTS[depth:])
            libc = bridge.image.by_name['libc.so.6']
            native_copy = libc.base + libc.defined['memcpy'].value
            copies = bridge.trace[native_copy & ~1]
            if copies != int(result == 0) or counts != (1,) * len(counts) or bridge.user.mem_read(OBJECT, 0x6800) != memory:
                raise ValueError(f'{va:#x}/{state}/{trace}/{mode}: original fields or providers disagree')
            expected_text = b''
            if mode and trace and depth < 2:
                prefix = b'[' + bridge.text(monitor.MONITOR_TAG) + b']'
                labels = map(bridge.text, FIELDS[1:])
                values = data[:1] if data[0] else data
                expected_text = prefix + bridge.text(FIELDS[0]) + b'\r\n'
                expected_text += b''.join(label + str(value).encode('ascii') for label, value in zip(labels, values)) + b'\r\n'
            bridge.text_check(expected_text, cursor)
            native = set(bridge.trace)
            for entry, addresses in expected_code.items():
                coverage[entry].update(pc for pc in addresses if bridge.mpr + pc in native)
            receipts.append((mode, trace, state, null, data.hex(), copies, receipt, sha256(memory).hexdigest(), sha256(expected_text).hexdigest()))
    if coverage != expected_code:
        raise ValueError('Original limit-time ownership coverage differs')
    return {'va':va,'size':size,'export':symbol,'function_shard':shard,'cases':len(receipts),
            'application_coverage':{hex(entry):len(pcs) for entry, pcs in sorted(coverage.items())},
            'receipt_sha256':sha256(json.dumps(sorted(receipts,key=repr),sort_keys=True).encode()).hexdigest()}
