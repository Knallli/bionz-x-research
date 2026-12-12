"""Verify native MprIf roots with the original logger and bounded application returns."""
from __future__ import annotations

from hashlib import sha256
import json
import struct

from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_iflog_contracts as prior
from tools.research import libmpr_iflog_oracles as scalar
from tools.research import libmpr_iflog_sequence_contracts as original
from tools.research import libmpr_iflog_sequence_oracles as oracle
from tools.research import libmpr_original_logger as orig

DVD = 0x89D064
MARK = 0x8A2F04
ROOTS = {DVD, MARK}
COMMANDS = {DVD: 0x89D090, MARK: 0x8A2F2C}
EXPECTED_IDS = {DVD: 0x20000001, MARK: 0x10000045}
THIS = orig.USER_DATA + 0x100
HANDLE = orig.USER_DATA + 0x280
OUTPUT = orig.USER_DATA + 0x300
PAYLOAD = orig.USER_DATA + 0x380
WORDS = (0, 1, 0xFFFF, 0xABCD0245, 0x5555DD72, 0x80000000, 0xFFFFFFFF)


def input_cases(va):
    if va == DVD:
        for opaque in (0, HANDLE):
            for params in (0, PAYLOAD):
                for destination in (0, OUTPUT):
                    yield opaque, (THIS, params, destination, 0xC0FFEE), (), 5
    else:
        for index, key in enumerate(WORDS):
            for owner in (0, THIS):
                args = (key, WORDS[(index + 2) % len(WORDS)], WORDS[(index + 4) % len(WORDS)])
                yield 0, (owner, *args), args, 0


def verify_layout(bridge, database, reverse):
    image = xref.Image(bridge.image.by_name["libmpr.so"].data)
    decoder = xref.FlowDecoder(image)
    rows = prior.index_rows(image, database, ROOTS, symbol_prefix="_ZN5MprIf")
    findings = []
    for va in sorted(rows, reverse=reverse):
        size, symbol, shard = rows[va]
        api, = struct.unpack("<I", image.read(COMMANDS[va], 4))
        if api != EXPECTED_IDS[va] or COMMANDS[va] in image.relocs:
            raise ValueError(f"{va:#x}: fixed original recorder command differs: {api:#x}")
        expected_own = set(decoder.decode(va, va + size, True).insns)
        touched = set()
        receipts = []
        cases = tuple(input_cases(va))
        for enabled in ((1, 0) if reverse else (0, 1)):
            for pointer, registers, entries, returned in reversed(cases) if reverse else cases:
                self_image = struct.pack("<I", pointer) + b"\xD7" * 28
                untouched = b"\x93" * 32
                bridge.user.mem_write(THIS, self_image)
                bridge.user.mem_write(OUTPUT, untouched)
                bridge.user.mem_write(PAYLOAD, untouched)
                group, command = scalar.header(api, 0, synchronous=True)
                start = scalar.record_words(group, command, *entries)
                finish = scalar.record_words(group, 0x4000 | (api & 255), returned)
                vector = oracle.Input(registers, (start, finish), result=returned)
                seen, receipt = bridge.run(va, size, vector, bool(enabled), registers[1] & 1 if va == MARK else (registers[1] != 0))
                if (bridge.user.mem_read(THIS, len(self_image)) != self_image
                        or bridge.user.mem_read(OUTPUT, len(untouched)) != untouched
                        or bridge.user.mem_read(PAYLOAD, len(untouched)) != untouched):
                    raise ValueError(f"{va:#x}: original protected state differs")
                if va == DVD and any(bridge.trace[bridge.mpr + target] != 1 for target in (0x5423CC, 0x7A992C)):
                    raise ValueError("The two original DVD fallback providers did not execute")
                touched.update(seen)
                receipts.append([enabled, pointer, registers, receipt])
        if touched != expected_own:
            raise ValueError(f"{va:#x}: original instruction coverage differs")
        finding = {"va": va, "export": symbol, "function_shard": shard, "size": size, "cases": len(receipts),
                   "owned_instructions": len(touched), "provider_calls": 2 if va == DVD else 0,
                   "result_sha256": sha256(json.dumps(sorted(receipts, key=repr), sort_keys=True).encode()).hexdigest()}
        findings.append(finding)
    return findings
