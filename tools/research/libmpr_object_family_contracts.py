#!/usr/bin/env python3
"""Verify E9812 metadata converters and monitor commands with original code."""
from __future__ import annotations

import argparse
from collections.abc import Iterator
from dataclasses import dataclass, replace
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import struct

from src.a6400.execution.guest_kuser import extract_kuser_template
from tools.research import cpmap_shards
from tools.research import elf_leaf_specs as specs
from tools.research import elf_linked_specs as linked
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_diagnostic_contracts as diag
from tools.research.libmpr_binding_replay import KERNEL_PATH, KERNEL_SHA256
from tools.research import libmpr_object_family_oracles as oracle
from tools.research import libmpr_object_replay as runner
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9812"
SCHEMA = "libmpr-object-family-contracts-v1"
LEDGER = scope.MAP / "object-family-contracts.jsonl"
LEDGER_SHA256 = "41533259494dcfcb56d62cfca2ac465ba388b7b8a497a8518b0c1689235006ea"
DATABASE = scope.ROOT / "artifacts/analysis/libmpr-map/libmpr_map.sqlite"
BASES = (0x02000000, 0x06000000)
CONTEXT = diag.CONTEXT
PAYLOAD = oracle.PAYLOAD
OUT = oracle.OUT
MONITOR = 0xCEF49C
MONITOR_INIT = 0x894778
MONITOR_GATE = 0x7CB0B8
MONITOR_VTABLE = 0xB2E070
MONITOR_TAG = 0xB3C05B
MXF_CTOR = 0x8ADD98
MXF_VTABLE = 0xB45038
MXF_TAG = 0xB4506B
MXF_SLOT = 0xCF1084
NPTL_TABLE = 0x17E1C
NPTL_TABLE_BYTES = 0xD4
PTHREAD_CALLBACKS = 0xF9298
PTHREAD_ACTIVE = 0xF9294
CLEANUP_ORIGINAL = (("libc.so.6", 0x5698A), ("libpthread.so.0", 0xA98C),
                    ("libc.so.6", 0x56966), ("libpthread.so.0", 0xA9F0))
ARGV = PAYLOAD + 0x100
ARG_ONE = PAYLOAD + 0x200
ARG_TWO = PAYLOAD + 0x300
FIELDS = 0xCF0814
ARG_COUNTS = (0, 1, 2, 3, 0xFFFFFFFF, 0x80000000, 0x7FFFFFFF)
MONITOR_TABLES = {
    0x893F78: (1, 21, 0xB3C730, 0xB3BC66),
    0x893FA0: (0, 13, 0xB3B7D4, 0xB3BC66),
    0x893FC8: (0, 4, 0xB3B754, 0xA97D7E),
    0x893FF0: (0, 4, 0xB3B764, 0xA97D7E),
}
DEBUG_FLAGS = {
    0x883C40: (0xCEDF84, 0xB32D25, 0xB32D44, 0xB32CFF),
    0x883CA0: (0xCEDECC, 0xB32D86, 0xB32DA1, 0xB32D64),
    0x883D00: (0xCEDF78, 0xB32DDC, 0xB32DF6, 0xB32DBD),
    0x883D60: (0xCEDF08, 0xB32E36, 0xB32E54, 0xB32E11),
}
MONITOR_ENTRIES = {
    0x881588: 24, 0x89397C: 48, 0x8847E8: 60, 0x884824: 104, 0x88488C: 100,
    **{va: 40 for va in MONITOR_TABLES}, **{va: 96 for va in DEBUG_FLAGS},
}
ENTRIES = oracle.MXF_ENTRIES | MONITOR_ENTRIES


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def json_bytes(data) -> bytes:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


class OracleMismatch(ValueError):
    """Original output differs from an independent typed prediction."""


@dataclass(frozen=True)
class Case:
    key: str
    args: tuple[int, ...]
    stack: tuple[int, ...]
    fields: tuple[tuple[int, bytes], ...]
    text: bytes
    returned: int | None = None


def signed(word: int) -> int:
    return word if word < 0x80000000 else word - 0x100000000


def number(text: bytes, radix: int) -> int:
    expression = rb"[0-9]+" if radix == 10 else rb"[0-9A-Fa-f]+"
    match = re.match(expression, text)
    return int(match[0], radix) & oracle.MASK if match else 0


class Machine(diag.DiagnosticRing):
    """Independent expected bytes check over the original initialized guest."""

    def __init__(self, tree: Path, base: int) -> None:
        self.capture_writes: dict[int, bytearray] = {}
        self.kuser_ready = False
        self.fault = ""
        super().__init__(tree, target_base=base)
        self.raw_elf = xref.Image(self.image.target.data)
        self.decoder = xref.FlowDecoder(self.raw_elf)
        self.own: set[int] = set()
        self.bounds = (0, 0)
        self.last = 0
        self.fault = ""
        self.called: list[int] = []
        self.cpu_modules = self.image.by_name
        self.callback_entries = tuple(self.cpu_modules[soname].base + va for soname, va in CLEANUP_ORIGINAL)
        self.tcb_low = runner.TLS_LOW - 4096
        self.uc.mem_map(self.tcb_low, 4096, self.unicorn.UC_PROT_READ | self.unicorn.UC_PROT_WRITE)
        self.uc.hook_add(self.unicorn.UC_HOOK_CODE, self.observe)
        template = extract_kuser_template(tree / KERNEL_PATH, KERNEL_SHA256)
        self.kuser_digest = digest(template)
        self.uc.mem_write(linked.KUSER_LOW, template)
        self.kuser_ready = True

    def stop_at_helper(self, cpu, pc, size, data) -> None:
        # libc locking needs the original memory barrier and compare/exchange.
        # The base fixture refuses every helper until the pinned image is installed.
        helper = 0xFFFF0FA0 <= pc < 0xFFFF0FA8 or 0xFFFF0FC0 <= pc < 0xFFFF0FE0
        if not (self.kuser_ready and helper and size == 4 and pc % 4 == 0):
            super().stop_at_helper(cpu, pc, size, data)

    def observe(self, _uc, pc, _size, _context) -> None:
        self.last = pc
        if self.bounds[0] <= pc < self.bounds[1]:
            self.own.add(pc - self.base)
        if pc in self.callback_entries:
            self.called.append(pc)

    def _on_write(self, uc, access, address, size, value, user) -> None:
        super()._on_write(uc, access, address, size, value, user)
        for start, data in self.capture_writes.items():
            first = max(address, start)
            last = min(address + size, start + len(data))
            if first >= last:
                continue
            if size > 8:
                self.stop_reason = "write-outcome-too-large"
                uc.emu_stop()
                return
            raw = (value & ((1 << (size * 8)) - 1)).to_bytes(size, "little")
            data[first - start:last - start] = raw[first - address:last - address]

    def _on_invalid(self, uc, access, address, size, value, user) -> bool:
        self.fault = f"{self.image.where(uc.reg_read(self.arm.UC_ARM_REG_PC))}: access {access} at {address:#x}, size {size}"
        return super()._on_invalid(uc, access, address, size, value, user)

    def invoke(self, address: int, inputs=(), stack=(), ranges=()) -> tuple[int, dict[int, bytes]]:
        self.capture_writes = {at: bytearray(self.uc.mem_read(at, size)) for at, size in ranges
                               if self.image.region(at, size) is not None}
        self.uc.mem_write(self.tcb_low, bytes(4096))
        self.called.clear()
        self.fault = ""
        try:
            status = self.run_profile(address - self.base, "args-zero", args=inputs, stack_args=stack)
            if status != "R":
                raise ValueError(f"{self.image.where(address)}: {status} at "
                                 f"{self.image.where(self.last)} ({self.fault})")
            result = {}
            for at, size in ranges:
                if at in self.capture_writes:
                    result[at] = bytes(self.capture_writes[at])
                else:
                    result[at] = bytes(self.uc.mem_read(at, size))
            return self.uc.reg_read(self.arm.UC_ARM_REG_R0), result
        finally:
            self.capture_writes = {}

    def init_thread_table(self) -> dict:
        libc = self.cpu_modules["libc.so.6"]
        pthread = self.cpu_modules["libpthread.so.0"]
        destination = libc.base + PTHREAD_CALLBACKS
        ready = libc.base + PTHREAD_ACTIVE
        source = pthread.base + NPTL_TABLE
        table = self.image.read(source, NPTL_TABLE_BYTES)
        if (table[0xB8:0xC0] != diag.packed(pthread.base + 0xA98D, pthread.base + 0xA9F1)
                or self.image.read(destination, NPTL_TABLE_BYTES) != bytes(NPTL_TABLE_BYTES)
                or self.image.word(ready) != 0):
            raise ValueError("Original NPTL callback source or uninitialized destination differs")
        flush = libc.base + 0x56B50
        cold, _report = self.invoke(flush)
        if cold != 0 or self.called:
            raise ValueError("Cold original empty-stream control reached a callback")
        _ret, result = self.invoke(libc.base + 0xAAC68,
                                   (pthread.base + 0x1A1EC, pthread.base + 0x46F1, source),
                                   ranges=((destination, NPTL_TABLE_BYTES), (ready, 4)))
        if result != {destination: table, ready: diag.packed(1)}:
            raise ValueError("Original libc initializer copy differs from immutable pthread table")
        for address, data in result.items():
            self.fixture(address, data)
        warm, _report = self.invoke(flush)
        if warm != 0 or tuple(self.called) != self.callback_entries:
            raise ValueError("Warm original empty-stream control did not visit both stock callbacks")
        return {"source_table_sha256": digest(table), "bytes": NPTL_TABLE_BYTES,
                "kuser_sha256": self.kuser_digest,
                "cold_return": cold, "warm_return": warm,
                "warm_callbacks": list(CLEANUP_ORIGINAL)}

    def init_monitor(self) -> dict:
        section = self.raw_elf.sections[".init_array"]
        slots = [va for va in range(section.addr, section.addr + section.size, 4)
                 if self.image.word(self.base + va) == (self.base + MONITOR_INIT) | 1]
        if len(slots) != 1:
            raise ValueError(f"Original monitor initializer slot count differs: {slots}")
        object_address = self.base + MONITOR
        _ret, state = self.invoke(self.base + MONITOR_INIT, ranges=((object_address, 12),))
        expected = diag.packed(self.base + MONITOR_VTABLE, self.base + MONITOR_TAG, 1)
        if state[object_address] != expected:
            raise ValueError("Original monitor initializer did not create its expected object")
        self.fixture(object_address, state[object_address])
        return {"slot": slots[0], "object": MONITOR, "vtable": MONITOR_VTABLE, "gate": 1}

    def gate(self, family: str, enabled: int) -> None:
        if family == "mxf":
            self.invoke(self.base + MXF_CTOR, (CONTEXT, self.base + MXF_TAG, enabled))
            want = diag.packed(self.base + MXF_VTABLE, self.base + MXF_TAG, enabled)
            if self.uc.mem_read(CONTEXT, 12) != want:
                raise ValueError("Original MXF subclass constructor produced a different object")
            self.fixture(self.base + MXF_SLOT, diag.packed(CONTEXT))
            return
        address = self.base + MONITOR
        _ret, state = self.invoke(self.base + MONITOR_GATE, (address, enabled), ranges=((address, 12),))
        want = diag.packed(self.base + MONITOR_VTABLE, self.base + MONITOR_TAG, enabled)
        if state[address] != want:
            raise ValueError("Original monitor gate operation changed the object layout")
        self.fixture(address, state[address])

    def rom_text(self, va: int) -> bytes:
        section = self.raw_elf.sections[".rodata"]
        if not section.addr <= va < section.addr + section.size:
            raise ValueError(f"Expected immutable libmpr diagnostic text at {va:#x}")
        data = self.raw_elf.read(va, min(256, section.addr + section.size - va))
        zero = data.find(b"\0")
        if zero < 0:
            raise ValueError(f"No bounded NUL terminator at {va:#x}")
        return data[:zero]

    def string_pointer(self, va: int) -> int:
        address = self.base + va
        rel = self.image.places.get(address, {})
        pointer = self.image.word(address)
        source = self.raw_elf.sections[".rodata"]
        if not (source.addr <= va < source.addr + source.size and rel.get("type") == linked.R_ARM_RELATIVE
                and rel.get("applied") and rel.get("module") == "libmpr.so"):
            raise ValueError(f"Expected immutable relocated pointer cell at {va:#x}")
        return pointer - self.base

    def mxf_text(self, rows: tuple[oracle.LogLine, ...]) -> bytes:
        rom = self.rom_text
        prefix = b"[" + rom(MXF_TAG) + b"]"
        records = []
        for record in rows:
            if len(record) == 1:
                records.append(prefix + rom(record[0]) + b"\r\n")
                continue
            label, line, value, *decimal = record
            header = prefix + rom(0xAD3478) + str(line).encode() + rom(0xB319F8) + rom(label)
            suffix = (rom(0xB51228) + str(value).encode() if decimal
                      else rom(0xB47C31) + f"{value:08X}".encode())
            records.append(header + suffix + b"\r\n")
        return b"".join(records)

    def mxf_cases(self, va: int, enabled: int) -> Iterator[Case]:
        for case in oracle.mxf_cases(self.raw_elf, va):
            fields = tuple((address, data + oracle.MARKER[len(data):])
                           for address, data in zip((OUT, OUT + 0x100), case.fields, strict=True))
            text = self.mxf_text(case.lines) if enabled else b""
            key = ",".join(f"{word:x}" for word in case.key)
            yield Case(key, case.args, case.stack, fields, text)

    def argv(self, first: bytes = b"", second: bytes = b"") -> None:
        self.uc.mem_write(ARGV, diag.packed(ARG_TWO, ARG_ONE, ARG_TWO, 0))
        self.uc.mem_write(ARG_ONE, first + b"\0")
        self.uc.mem_write(ARG_TWO, second + b"\0")

    def monitor_cases(self, va: int, enabled: int) -> Iterator[Case]:
        rom = self.rom_text
        monitor = self.base + MONITOR
        if va in MONITOR_TABLES:
            lo, count, table, fallback = MONITOR_TABLES[va]
            keys = {*range(lo, lo + count), (lo - 1) & oracle.MASK, lo + count, lo + count + 1,
                    0x7FFFFFFF, 0x80000000, oracle.MASK}
            for x in sorted(keys):
                i = (x - lo) & oracle.MASK
                ptr = self.string_pointer(table + 4 * i) if i < count else fallback
                yield Case(str(x), (x, monitor), (), (), rom(ptr) if enabled else b"")
            return
        if va in (0x881588, 0x89397C):
            if va == 0x881588:
                text = rom(0xB31955) + rom(0xA14712) + 2 * rom(0xA0F19B)
            else:
                text = rom(0xB3BB6C) + rom(self.string_pointer(0xAD4620)) + b"\r\n" if enabled else b""
            for argc in ARG_COUNTS:
                yield Case(str(argc), (argc, ARGV), (), (), text, 1)
            return
        prefix = b"[" + rom(MONITOR_TAG) + b"]"
        for key, argc, slot, value, diagnostic in self.config_cases(va):
            text = prefix + diagnostic + b"\r\n" if enabled else b""
            yield Case(key, (argc, ARGV), (), ((self.base + slot, value),), text, 1)

    def config_cases(self, va: int) -> Iterator[tuple[str, int, int, bytes, bytes]]:
        rom = self.rom_text
        if va in DEBUG_FLAGS:
            slot, on, off, usage = DEBUG_FLAGS[va]
            enable_word, disable_word = rom(0x9A3E87), rom(0xA117E5)
            choices = ((0, enable_word), (1, disable_word), (2, enable_word), (2, enable_word.upper()),
                       (2, disable_word.capitalize()), (2, disable_word.upper()), (2, b"junk"),
                       (2, enable_word + b"X"), (2, b""), (3, enable_word), (0xFFFFFFFF, enable_word))
            for argc, text in choices:
                self.argv(text)
                before = self.image.read(self.base + slot, 1)[0]
                value, label = before, usage
                if argc == 2:
                    expected_choices = {enable_word.upper(): (1, on), disable_word.upper(): (0, off)}
                    value, label = expected_choices.get(text.upper(), (before, usage))
                yield f"{argc}/{text!r}", argc, slot, bytes((value,)), rom(label)
            return
        if va == 0x8847E8:
            slot = FIELDS + 0x30
            for argc, text in ((0, b"73"), (1, b"86"), (2, b"129"), (3, b"479x"), (2, b""), (2, b"-29"),
                               (2, b"4294967296"), (2, b"4294967295"), (0xFFFFFFFF, b"17")):
                self.argv(text)
                value = number(text, 10) if signed(argc) > 1 else self.image.word(self.base + slot)
                yield f"{argc}/{text!r}", argc, slot, diag.packed(value), rom(0xB33439) + str(value).encode()
            return
        if va == 0x884824:
            slot = FIELDS + 0x20
            for argc, first, second in ((1, b"1280", b"720"), (2, b"1920", b"1080"), (3, b"3840", b"2160"),
                                        (3, b"12a", b"0"), (4, b"20", b"37"), (0xFFFFFFFF, b"720", b"576")):
                self.argv(first, second)
                if signed(argc) > 2:
                    width, height = number(first, 10), number(second, 10)
                    value = diag.packed(width, height)
                    text = rom(0xB33467) + str(width).encode() + rom(0xB33487) + str(height).encode()
                else:
                    value = self.image.read(self.base + slot, 8)
                    text = rom(0xB33493)
                yield f"{argc}/{first!r}/{second!r}", argc, slot, value, text
            return
        if va != 0x88488C:
            raise ValueError(f"Missing typed command contract at {va:#x}")
        slot = FIELDS + 0x18
        null_word = rom(0x99A804)
        options = ((0, b"ff"), (1, b"ffff"), (2, null_word), (2, null_word.lower()),
                   (2, b"af3"), (2, b"01Fz"), (2, b"FFFFFFFF"), (0xFFFFFFFF, b"11"))
        for argc, text in options:
            self.argv(text)
            if signed(argc) > 1:
                value = 0 if text.upper() == null_word.upper() else number(text, 16)
                diagnostic = rom(0xB334B4) + str(value).encode()
            else:
                value = self.image.word(self.base + slot)
                diagnostic = rom(0xB334D4)
            yield f"{argc}/{text!r}", argc, slot, diag.packed(value), diagnostic

    def verify_case(self, va: int, case: Case, start: int) -> list:
        cap = diag.CAPACITY
        self.uc.mem_write(diag.SHARED, diag.packed(0, 0, start, start))
        self.uc.mem_write(diag.SHARED + 0x10, b"\xA5" * 0x400)
        self.uc.mem_write(diag.BUFFER, b"\xA5" * cap)
        for output in (OUT, OUT + 0x100):
            self.uc.mem_write(output, oracle.MARKER)
        ranges = tuple((at, len(expected)) for at, expected in case.fields)
        returned, observed = self.invoke(self.base + va, case.args, case.stack, ranges)
        if (case.returned is not None and returned != case.returned) or observed != dict(case.fields):
            raise OracleMismatch(f"{va:#x}/{case.key}: typed field or return value differs")
        expected_ring = bytearray(b"\xA5" * cap)
        for i, byte in enumerate(case.text):
            expected_ring[(start + i) % cap] = byte
        head = diag.packed(0, 0, start, (start + len(case.text)) % cap)
        if (self.uc.mem_read(diag.SHARED, 16) != head
                or self.uc.mem_read(diag.BUFFER, cap) != expected_ring
                or self.uc.mem_read(diag.SHARED + 0x10, 0x400) != b"\xA5" * 0x400):
            raise OracleMismatch(f"{va:#x}/{case.key}: unmodified ring body or indices differ from the oracle")
        return [case.key, returned, [digest(data) for data in observed.values()], digest(case.text), len(case.text)]

    def verify_export(self, va: int, size: int) -> dict:
        flow = self.decoder.decode(va, va + size, True)
        if flow.unresolved_tables:
            raise ValueError(f"{va:#x}: recursive decoder refused a table")
        self.bounds = self.base + va, self.base + va + size
        family = "mxf" if va in oracle.MXF_ENTRIES else "monitor"
        generate = self.mxf_cases if family == "mxf" else self.monitor_cases
        states = {}
        for enabled in (0, 1):
            self.gate(family, enabled)
            self.own.clear()
            vectors = []
            for i, case in enumerate(generate(va, enabled)):
                cursor = diag.CAPACITY - 3 if i & 1 else 23
                if i == 0:
                    mutant = replace(case, text=case.text + b"\xFF")
                    try:
                        self.verify_case(va, mutant, cursor)
                    except OracleMismatch:
                        pass
                    else:
                        raise ValueError(f"{va:#x}: incorrect diagnostic oracle was accepted")
                vectors.append(self.verify_case(va, case, cursor))
            if set(flow.insns) != self.own:
                missing = sorted(set(flow.insns) - self.own)
                stray = sorted(self.own - set(flow.insns))
                raise ValueError(f"{va:#x}/{enabled}: own CFG differs ({missing=}, {stray=})")
            states[str(enabled)] = {"cases": len(vectors), "results_sha256": digest(json_bytes(vectors))}
        body = b"".join(self.raw_elf.read(pc, ins.size) for pc, ins in sorted(flow.insns.items()))
        return {"va": va, "size": size, "family": family, "own_instructions": len(flow.insns),
                "body_sha256": digest(body), "gate_modes": states}


def index_entries(tree: Path, database: Path) -> dict[int, dict]:
    image_file = tree / "nflasha15_unpacked/lib/libmpr.so"
    library = specs.LIBRARIES["libmpr"]
    data = specs.load_image(library, image_file)
    found = {entry.va: entry for entry in specs.exported_entries(data)}
    with sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True) as db:
        if dict(db.execute("SELECT key, value FROM meta"))["image_sha256"] != library.image_sha256:
            raise ValueError("The SQLite index has a different image identity")
        rows = {}
        for va, size in sorted(ENTRIES.items()):
            entry = found[va]
            export, = entry.symbols
            name, domain = db.execute("SELECT name, domain FROM functions WHERE vaddr = ?", (va,)).fetchone()
            indexed, indexed_domain = db.execute("SELECT size, domain FROM exports WHERE symbol = ? AND vaddr = ?",
                                                 (export, va)).fetchone()
            later = db.execute("SELECT COUNT(*) FROM functions WHERE vaddr > ? AND vaddr < ?",
                               (va, va + size)).fetchone()[0]
            earlier = db.execute("SELECT COUNT(*) FROM exports WHERE vaddr < ? AND vaddr + size > ?",
                                 (va, va)).fetchone()[0]
            if (entry.size != size or indexed != size or not entry.thumb or domain != indexed_domain
                    or name != export or later or earlier):
                raise ValueError(f"{va:#x}: export identity or size differs from the ELF and indexed function")
            rows[va] = {"symbols": [export], "function_shard": domain}
    return rows


def build(tree: Path, database: Path, *, reverse_bases: bool = False) -> tuple[dict, list[dict]]:
    entries = index_entries(tree, database)
    runs = {}
    out = None
    for target_base in reversed(BASES) if reverse_bases else BASES:
        machine = Machine(tree, target_base)
        control = machine.init_thread_table()
        monitor = machine.init_monitor()
        rows = [machine.verify_export(va, size) | entries[va] for va, size in sorted(ENTRIES.items())]
        if out is not None and out != rows:
            changes = [f"{old['va']:#x}" for old, new in zip(out, rows, strict=True) if old != new]
            raise ValueError(f"Observed contracts differ after rebasing ({', '.join(changes)})")
        out = rows
        runs[str(target_base)] = {"linked_set_sha256": machine.image.set_sha256,
                                  "nptl_control": control, "monitor_control": monitor}
    header = {"schema": SCHEMA, "evidence": EVIDENCE, "image_sha256": specs.LIBRARIES["libmpr"].image_sha256,
              "rows": len(out), "runs": runs}
    return header, out


def ledger_bytes(header: dict, rows: list[dict]) -> bytes:
    return b"\n".join(json_bytes(record) for record in [header, *rows]) + b"\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("verify", "record"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--db", type=Path, default=DATABASE)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--reverse-bases", action="store_true")
    opts = parser.parse_args(argv)
    if opts.command == "record" and opts.ledger.exists():
        raise ValueError(f"Refusing to overwrite an existing receipt at {opts.ledger}")
    if opts.command == "verify":
        recorded = opts.ledger.read_bytes().replace(b"\r\n", b"\n")
        if digest(recorded) != LEDGER_SHA256:
            raise ValueError(f"Unexpected {EVIDENCE} ledger SHA-256")
    header, rows = build(opts.tree, opts.db, reverse_bases=opts.reverse_bases)
    generated = ledger_bytes(header, rows)
    if opts.command == "verify":
        if generated != recorded:
            raise ValueError(f"The original replay did not reproduce the {EVIDENCE} ledger")
    else:
        cpmap_shards.atomic_write(opts.ledger, generated.decode("ascii"))
    cases = sum(sum(mode["cases"] for mode in row["gate_modes"].values()) for row in rows)
    print(f"{EVIDENCE}: {len(rows)} exact exports, {cases} cases per base, sha256 {digest(generated)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
