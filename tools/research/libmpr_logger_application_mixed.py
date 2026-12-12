"""Verify native application wrappers that use the stock binary and text loggers together."""
from __future__ import annotations

from hashlib import sha256
import json
import struct

from src.a6400.execution.guest_kuser import extract_kuser_template
from tools.research import elf_linked_specs as linked
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_iflog_contracts as prior
from tools.research import libmpr_iflog_oracles as scalar
from tools.research import libmpr_iflog_sequence_contracts as original
from tools.research import libmpr_iflog_sequence_oracles as oracle
from tools.research import libmpr_object_family_contracts as monitor
from tools.research import libmpr_original_logger as orig

SCENARIO = 0x89CEB8
STOP_MODE = 0x89BCB8
ROOTS = {SCENARIO, STOP_MODE}
FAST_REC = 0x8A32A8
STOP_FEA = 0x54AD90
STOP_CORE = 0x5311E4
COMMAND = {SCENARIO: 0x10000058, STOP_MODE: 0x10000064}
PROVIDERS = {
    STOP_MODE: {0x54AD90: 0x54ADEC, 0x5311E4: 0x531208, 0x876C0C: 0x876C3C},
    SCENARIO: {0x54B71E: 0x54B72C, 0x525088: 0x5250BC, 0x526C9C: 0x526CB8, 0x4B3780: 0x4B3788},
}
TEXT = 0x55000000
SHARED = TEXT + 0x1000
RING = TEXT + 0x1400
BUFFER = TEXT + 0x10000
CAP = 0x7BF0
CONTROL_CAP = 0x400
CTX = monitor.MONITOR
OBJECT = TEXT + 0x4000
FEA = TEXT + 0x4400
CORE = TEXT + 0x5000
LINK = TEXT + 0x9000
PARAMS = TEXT + 0xA000
MARKER = b"\xD7"


def pack(*words):
    return struct.pack(f"<{len(words)}I", *words)


class Mixer(original.SequenceBridge):
    def __init__(self, tree, provider):
        super().__init__(tree, provider)
        self.user.mem_map(TEXT, 0x18000, orig.RW)
        stock_start = self.user.emu_start

        def bounded_start(begin, until, timeout=0, count=0):
            return stock_start(begin, until, timeout=timeout, count=120_000 if count == 5_000 else count)

        self.user.emu_start = bounded_start
        self.raw = xref.Image(self.image.by_name["libmpr.so"].data)
        self.user.mem_map(0xFFFF0000, 0x1000, orig.UC_PROT_READ | orig.UC_PROT_EXEC)
        template = extract_kuser_template(tree / monitor.KERNEL_PATH, monitor.KERNEL_SHA256)
        self.user.mem_write(linked.KUSER_LOW, template)
        self.call(self.mpr + monitor.MONITOR_INIT | 1)
        if self.words(self.mpr + CTX, 3) != [self.mpr + monitor.MONITOR_VTABLE, self.mpr + monitor.MONITOR_TAG, 1]:
            raise ValueError("The complete original monitor initializer differs")
        for descriptor, read, write, start, capacity in ((RING, SHARED, SHARED + 4, SHARED + 0x10, CONTROL_CAP),
                                                        (RING + 0x10, SHARED + 8, SHARED + 12, BUFFER, CAP)):
            self.put(self.stack_top, capacity)
            self.call(self.mpr + 0x7CCF68 | 1, descriptor, read, write, start)
            if self.words(descriptor, 4) != [read, write, start, capacity]:
                raise ValueError("The original text ring descriptor differs")
        for field, selected in ((0xCEC3C4, SHARED), (0xCEC3C8, RING), (0xCEC3CC, RING + 0x10),
                                (0xCEC910, 0xFFFFFFFF)):
            self.put(self.mpr + field, selected)
        pointer, = self.words(self.mpr + 0x7CBD7C, 1)
        self.user.mem_write(pointer, bytes(1))

    def _on_code(self, cpu, address, size, data):
        helper = 0xFFFF0FA0 <= address < 0xFFFF0FA8 or 0xFFFF0FC0 <= address < 0xFFFF0FE0
        if helper and size == 4 and address % 4 == 0:
            self.trace[address] += 1
            return
        super()._on_code(cpu, address, size, data)

    def text(self, va):
        section = self.raw.sections[".rodata"]
        if not section.addr <= va < section.addr + section.size:
            raise ValueError("The expected text falls outside original read-only data")
        raw = self.raw.read(va, min(256, section.addr + section.size - va))
        end = raw.find(b"\0")
        if end < 0:
            raise ValueError("The original text has no in-bound terminator")
        return raw[:end]

    def text_gate(self, enabled):
        self.call(self.mpr + monitor.MONITOR_GATE | 1, self.mpr + CTX, enabled)
        if self.words(self.mpr + CTX, 3) != [self.mpr + monitor.MONITOR_VTABLE, self.mpr + monitor.MONITOR_TAG, enabled]:
            raise ValueError("The original text monitor gate differs")

    def text_check(self, text, cursor):
        result = bytearray(MARKER * CAP)
        for index, value in enumerate(text):
            result[(cursor + index) % CAP] = value
        if (self.user.mem_read(BUFFER, CAP) != result
                or self.words(SHARED, 4) != [0, 0, cursor, (cursor + len(text)) % CAP]
                or self.user.mem_read(SHARED + 0x10, CONTROL_CAP) != MARKER * CONTROL_CAP):
            measured = (self.words(SHARED, 4)[3] - cursor) % CAP
            raise ValueError(f"Original text ring body or guards differ: expected {len(text)}, observed {measured}")


def scenario_cases(machine):
    kind, = struct.unpack("<I", machine.raw.read(0x5250B8, 4))
    for mode in (0, kind, kind ^ 1, 0xFFFFFFFF):
        for link in (0, LINK):
            for trace in (0, 1):
                num = 2 if mode == kind and link else 1
                yield ((OBJECT, 0, 0, 0), 0, 0, num, trace, mode, link, 0, [])


def stop_cases():
    for state in (2, 3, 4, 5, 0xFFFFFFFF):
        for trace in (0, 1):
            for selector in (0, 1, 255, 0x12340002, 0xFFFFFFFF):
                for params in ((PARAMS,) if trace else (0, PARAMS)):
                    result = 10 if state not in (3, 4) else 5 if params == 0 else 0
                    expected = [(CORE + 0x1AA8, selector)] if result == 0 else []
                    yield ((OBJECT, params, 0, 0), selector, result, trace, trace, state, 0, params, expected)


def verify_layout(bridge, database, reverse):
    decoder = xref.FlowDecoder(bridge.raw)
    roots = ROOTS | {STOP_FEA, STOP_CORE}
    index = prior.index_rows(bridge.raw, database, roots,
                            symbol_prefix=("_ZN5MprIf", "_ZN5FeaIf", "_ZN7FeaCore"))
    result = []
    for va in sorted(roots, reverse=reverse):
        size, symbol, shard = index[va]
        required = set(decoder.decode(va, va + size, True).insns)
        is_scenario = va == SCENARIO
        provider = {} if va == STOP_CORE else PROVIDERS[SCENARIO if is_scenario else STOP_MODE]
        if va == STOP_FEA:
            provider = {start: end for start, end in provider.items() if start != STOP_FEA}
        provider_required = {pc for start, end in provider.items() for pc in decoder.decode(start, end, True).insns}
        inputs = list(scenario_cases(bridge) if va == SCENARIO else stop_cases())
        covered = set()
        provider_covered = set()
        receipts = []
        for mode in ((1, 0) if reverse else (0, 1)):
            bridge.text_gate(mode)
            for args, selector, status, sections, trace, state, link, params, outputs in reversed(inputs) if reverse else inputs:
                bridge.user.mem_write(OBJECT, MARKER * 0x6800)
                bridge.put(OBJECT, FEA)
                bridge.put(FEA + 4, CORE)
                bridge.put(FEA + 0x94, bridge.mpr + CTX)
                bridge.put(CORE + 4, bridge.mpr + CTX)
                bridge.put(CORE + 0x20, state)
                bridge.put(CORE + 0x2BC, state)
                bridge.put(CORE + 0x37BC, link)
                bridge.put(LINK + 0x90, bridge.mpr + CTX)
                bridge.put(PARAMS, selector)
                bridge.user.mem_write(bridge.mpr + 0xCEF2DD, bytes((trace,)))
                before = bytearray(bridge.user.mem_read(OBJECT, 0x6800))
                for address, word in outputs:
                    offset = address - OBJECT
                    before[offset:offset+4] = pack(word)
                cursor = CAP - 7 if state & 1 else 19
                bridge.put(SHARED, 0, 0, cursor, cursor)
                bridge.user.mem_write(SHARED + 0x10, MARKER * CONTROL_CAP)
                bridge.user.mem_write(BUFFER, MARKER * CAP)
                if va in ROOTS:
                    api = COMMAND[va]
                    group, command = scalar.header(api, selector & 0xFFFF if va == STOP_MODE and params else 0, synchronous=True)
                    entries = (scalar.record_words(group, command), scalar.record_words(group, 0x4000 | api & 255, status))
                else:
                    args = (FEA if va == STOP_FEA else CORE, *args[1:])
                    entries = ()
                seen, receipt = bridge.run(va, size, oracle.Input(args, entries, result=status), bool(mode), state & 1)
                if is_scenario:
                    native_branch = state == 0x40000097
                    alternate = int(bool(native_branch and link))
                    expected_entries = (1, 1, alternate, int(native_branch) + alternate)
                elif va == STOP_FEA:
                    expected_entries = (1, trace)
                elif va == STOP_CORE:
                    expected_entries = ()
                else:
                    expected_entries = (1, 1, trace)
                entries_seen = tuple(bridge.trace[bridge.mpr + pc] for pc in provider)
                if entries_seen != expected_entries:
                    raise ValueError(f"{va:#x}: original provider route differs")
                provider_covered.update(pc - bridge.mpr for pc in bridge.trace if pc - bridge.mpr in provider_required)
                actual = bytes(bridge.user.mem_read(OBJECT, 0x6800))
                if actual != before:
                    raise ValueError(f"{va:#x}: original object state differs")
                prefix = b"[" + bridge.text(monitor.MONITOR_TAG) + b"]"
                text = b""
                if mode:
                    if va == SCENARIO:
                        text = (prefix + bridge.text(0xA36DA9) + b"\r\n") * sections
                    elif trace and va != STOP_CORE:
                        label = {0:0xB2B9FF, 1:0xB2BA28, 255:0xB2B9D4}.get(selector, 0xB1565D)
                        text = prefix + bridge.text(0xA3CF95) + b"\r\n" + bridge.text(0xA3CFC1) + bridge.text(label) + b"\r\n"
                try:
                    bridge.text_check(text, cursor)
                except ValueError as error:
                    raise ValueError(f"{va:#x}/{mode}/{trace}/{state}/{selector}/{link}: {error}") from error
                covered.update(seen)
                receipts.append([mode, trace, args, state, link, selector, entries_seen, receipt, sha256(text).hexdigest(), sha256(before).hexdigest()])
        if covered != required or provider_covered != provider_required:
            missing = sorted((required - covered) | (provider_required - provider_covered))
            raise ValueError(f"{va:#x}: complete original coverage differs at {[hex(pc) for pc in missing]}")
        result.append({"va":va,"export":symbol,"function_shard":shard,"size":size,"cases":len(receipts),
                       "own_instructions":len(covered),"application_provider_instructions":len(provider_covered),
                       "receipt_sha256":sha256(json.dumps(sorted(receipts,key=repr),sort_keys=True).encode()).hexdigest()})
    result.append(verify_fast(bridge, database, reverse))
    return result


def verify_fast(bridge, database, reverse):
    """The native fast-record wrapper reports typed bytes and returns zero."""
    row = prior.index_rows(bridge.raw, database, {FAST_REC}, symbol_prefix="_ZN5MprIf")[FAST_REC]
    size, symbol, shard = row
    api, text_source = struct.unpack("<II", bridge.raw.read(0x8A32F8, 8))
    if (api, text_source) != (0x1000000B, 0xB4115D) or 0x8A32FC not in bridge.raw.relocs:
        raise ValueError("The original fast-record diagnostic literals differ")
    decoder = xref.FlowDecoder(bridge.raw)
    required = set(decoder.decode(FAST_REC, FAST_REC + size, True).insns)
    values = (0, 0x0CDEFA, 0xFFFF, 0x80000000, 0xFFFFFFFF)
    cases = [(count, null, value) for count in (0, 1, 2, 4, 0xFFFFFFFF)
             for null in (False, True) for value in values]
    coverage = set()
    receipts = []
    text = bridge.text(text_source)
    for mode in ((1, 0) if reverse else (0, 1)):
        bridge.text_gate(mode)
        for count, null, value in reversed(cases) if reverse else cases:
            records = ((value, (value ^ 0x56493FD4)), (value ^ 0x8439710D, ~value & 0xFFFFFFFF))
            raw = b"".join(pack(*record) for record in records)
            memory = b"\xD7" * 8 + raw + b"\xD7" * 8
            bridge.user.mem_write(PARAMS - 8, memory)
            cursor = CAP - 7 if value & 1 else 19
            bridge.put(SHARED, 0, 0, cursor, cursor)
            bridge.user.mem_write(SHARED + 0x10, MARKER * CONTROL_CAP)
            bridge.user.mem_write(BUFFER, MARKER * CAP)
            group, command = scalar.header(api, 0, synchronous=True)
            if null:
                queue = [scalar.record_words(group, command)]
            else:
                queue = [scalar.record_words(*scalar.header(api, i, synchronous=True), slot, packed & 255, (packed >> 8) & 255)
                         for i, (slot, packed) in enumerate(records[:2 if count > 1 else 1])]
            queue.append(scalar.record_words(group, 0x400B, 0))
            args = (0, 0 if null else PARAMS, count, 0)
            visited, receipt = bridge.run(FAST_REC, size, oracle.Input(args, tuple(queue)), bool(mode), count & 1)
            if (bridge.trace[bridge.mpr + 0x1938BA] != 1 or bridge.trace[bridge.mpr + 0x7CCE48] != 1
                    or bridge.user.mem_read(PARAMS - 8, len(memory)) != memory):
                raise ValueError("The original fast-record diagnostic path or input guards differ")
            bridge.text_check(text, cursor)
            coverage.update(visited)
            receipts.append((mode, count, null, value, receipt, sha256(memory).hexdigest(), sha256(text).hexdigest()))
    if coverage != required:
        raise ValueError("The complete original fast-record wrapper coverage differs")
    return {"va": FAST_REC, "export": symbol, "function_shard": shard, "size": size, "cases": len(receipts),
            "own_instructions": len(coverage), "receipt_sha256": sha256(json.dumps(sorted(receipts, key=repr), sort_keys=True).encode()).hexdigest()}
