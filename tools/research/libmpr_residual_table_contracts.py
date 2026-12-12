#!/usr/bin/env python3
"""Verify E9814 diagnostic output sourced from original relocated libmpr tables."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path

from tools.research import elf_tag_tables as tables
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_diagnostic_contracts as ring
from tools.research import libmpr_tag_consumers as tags

EVIDENCE = "E9814"
LEDGER = tags.MAP / "residual-table-output-contracts.json"
LEDGER_SHA256 = "57321321462b16d2edf7ef37e07fa6ff7e9bc8a01fcf452227c9dd723c821977"
IMAGE_SHA256 = tags.FILES["libmpr"][1]
LINKED_SHA256 = "ac5c0ea1f1bb1764bb265ccda3a3e76f95a39f0d47a73f188d671c7383414a71"
DATA = ring.ARENA + 0x180
ARGV = ring.ARENA + 0x1C0
TOKEN = ring.ARENA + 0x300
LABEL = b"probe-label"
FILL = b"\xA5"
WRAP = ring.CAPACITY - 2
CATEGORY_TAGS = {
    2: "COMMON", 3: "DUB", 4: "EDIT", 5: "MEDIA", 6: "REC", 7: "PLAY", 9: "SAL",
    10: "HIGHLIGHT", 11: "IMPORT", 12: "FLUSH",
}
LOCATION_TAGS = ("AVI", "LOCATION")
CHAPTER_TAGS = ("CHP", "chp")
EXPECTED_TAGS = set(CATEGORY_TAGS.values()) | set(LOCATION_TAGS) | set(CHAPTER_TAGS) | {"FlushSize"}
ENUMERATION_BUDGET = 2_000_000


def require(condition: bool, detail: str) -> None:
    if not condition:
        raise ValueError(detail)


def ordered(items, reverse):
    return reversed(items) if reverse else items


class TableReplay(ring.DiagnosticRing):
    """Stock linked original and diagnostic ring, with writable fixtures only."""

    def __init__(self, tree: Path) -> None:
        original = (tree / tags.FILES["libmpr"][0]).read_bytes()
        require(hashlib.sha256(original).hexdigest() == IMAGE_SHA256, "original libmpr SHA-256 differs")
        xref_raw = (tags.MAP / "tag-xrefs.jsonl").read_bytes().replace(b"\r\n", b"\n")
        require(hashlib.sha256(xref_raw).hexdigest() == tags.XREF_SHA256, "E2742 xref SHA-256 differs")
        self.sources = {row["tag"]: row for line in xref_raw.splitlines() if (row := json.loads(line)).get("tag")}
        self.original = xref.Image(original)
        self.strings = xref.collect_tag_strings(original, self.original.sections)
        self.tables = {int(row["start"], 16): row for row in tables.read_ledger("libmpr")
                       if row["record"] == "table"}
        super().__init__(tree)
        require(self.image.set_sha256 == LINKED_SHA256, "E2749 linked set SHA-256 differs")
        self.uc.mem_write(DATA, LABEL + b"\0")
        self.uc.mem_write(DATA + 0x20, b"\x01\0")

    def relocated(self, slot: int) -> int:
        value = self.word(slot)
        require(self.original.relocated_value(slot) == ("rel_relative", value - self.base),
                f"original relocation differs at {slot:#x}")
        return value

    def literal(self, slot: int) -> bytes:
        return self.string(self.relocated(slot))

    def verify_table(self, start: int, layout: str, entries: int, loader: int, site: int) -> None:
        row = self.tables[start]
        require(row["entries"] == entries and row["layout"] == layout
                and any((int(ref["function"], 16), int(ref["site"], 16)) == (loader, site)
                        for ref in row["code_refs"]), f"E2756 table/loader differs at {start:#x}")

    def verify_tag(self, tag: str, slot: int, pointer: int) -> None:
        relative = pointer - self.base
        require(not self.sources[tag].get("code_refs") and tag in self.strings.suffix_tags(relative)
                and any((int(ref["addr"], 16), int(ref["target"], 16)) == (slot, relative)
                        for ref in self.sources[tag]["data_refs"]), f"E2742 tag source differs for {tag}")

    def context_gate(self, slot: int, enabled: bool) -> None:
        self.uc.mem_write(ring.CONTEXT, self.context[:8] + bytes((enabled, 0, 0, 0)))
        self.fixture(self.relocated(slot), ring.packed(ring.CONTEXT))

    def reset_output(self, start: int) -> None:
        self.uc.mem_write(ring.SHARED, ring.packed(0, 0, start, start))
        self.uc.mem_write(ring.SHARED + 0x10, FILL * 0x400)
        self.uc.mem_write(ring.BUFFER, FILL * ring.CAPACITY)

    def expect_output(self, start: int, expected: bytes) -> dict:
        require(len(expected) < ring.CAPACITY - 1, "output exceeds replay capacity")
        target = bytearray(FILL * ring.CAPACITY)
        for offset, byte in enumerate(expected):
            target[(start + offset) % ring.CAPACITY] = byte
        require(self.uc.mem_read(ring.BUFFER, ring.CAPACITY) == target and
                self.uc.mem_read(ring.SHARED + 0x10, 0x400) == FILL * 0x400 and
                self.uc.mem_read(ring.SHARED, 16) == ring.packed(0, 0, start, (start + len(expected)) % ring.CAPACITY),
                "exact diagnostic output or ring state differs")
        return {"size": len(expected), "sha256": hashlib.sha256(expected).hexdigest(), "start": start}

    def run(self, entry: int, args: tuple[int, ...], start: int, expected: bytes,
            *, return_value: int | None = None, budget: int = ring.obj.RUN_BUDGET) -> dict:
        self.reset_output(start)
        previous_budget = ring.obj.RUN_BUDGET
        try:
            ring.obj.RUN_BUDGET = budget
            stop = self.run_profile(entry, "args-zero", args=args)
        finally:
            ring.obj.RUN_BUDGET = previous_budget
        require(stop == "R" and (return_value is None or self.reg(0) == return_value),
                f"original entry {entry:#x} did not return as expected: {stop}")
        return self.expect_output(start, expected)

    def reg(self, number: int) -> int:
        return self.uc.reg_read(getattr(self.arm, f"UC_ARM_REG_R{number}"))

    @contextmanager
    def observe(self, hooks):
        installed = [self.uc.hook_add(kind, callback, begin=begin, end=end) for kind, callback, begin, end in hooks]
        try:
            yield
        finally:
            for handle in installed:
                self.uc.hook_del(handle)

    def code(self, site: int, callback):
        return self.unicorn.UC_HOOK_CODE, callback, self.base + site, self.base + site

    def memory(self, start: int, length: int, callback, *, relative: bool = True, write: bool = False):
        address = start + self.base if relative else start
        kind = self.unicorn.UC_HOOK_MEM_READ
        if write:
            kind |= self.unicorn.UC_HOOK_MEM_WRITE
        return kind, callback, address, address + length - 1

    def pc(self) -> int:
        return self.uc.reg_read(self.arm.UC_ARM_REG_PC) - self.base

    def literal_fields(self, record: int, offsets: tuple[int, ...]) -> tuple[int, ...]:
        return tuple(self.relocated(record + offset) if self.word(record + offset) else 0 for offset in offsets)


def categories(machine: TableReplay, reverse: bool) -> dict:
    entry, lookup, table, count = 0x259B3C, 0x259718, 0x967B04, 14
    machine.verify_table(table, "pointers", count, lookup, 0x259720)
    require(machine.relocated(0x25972C) == machine.base + table, "category table literal differs")
    fallback = machine.relocated(0x259730)
    trailer = machine.literal(0x259B74)
    seen, reads = [], []

    def emit(_cpu, _site, _size, _data):
        seen.append((machine.reg(1), machine.reg(0)))

    def read(_cpu, _access, address, size, _value, _data):
        reads.append([address - machine.base, size, machine.pc()])

    runs = []
    indices = list(range(count)) + [14, 15, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF]
    with machine.observe([machine.code(0x259B58, emit), machine.memory(table, 4 * count, read)]):
        for index in ordered(indices, reverse):
            slot = table + 4 * index if index < count else None
            pointer = machine.relocated(slot) if slot is not None else fallback
            tag = CATEGORY_TAGS.get(index)
            if tag is not None:
                machine.verify_tag(tag, slot, pointer)
            output = b"[P]" + machine.string(pointer) + LABEL + trailer + b"\r\n"
            row = {"index": index, "tag": tag, "slot": slot, "target": pointer - machine.base}
            run_cases = (("normal", 0, True), ("wrapped", WRAP, True), ("disabled", 0, False))
            for case, start, enabled in ordered(run_cases, reverse):
                machine.context_gate(0x259B70, enabled)
                seen.clear()
                reads.clear()
                row[case] = machine.run(entry, (index, DATA), start, output if enabled else b"")
                require(seen == [(pointer, ring.CONTEXT)] and reads == ([[slot, 4, 0x259724]] if slot else []),
                        f"category {index} original read or handoff differs")
            runs.append(row)
    return {"entry": entry, "lookup": lookup, "table": table, "rows": sorted(runs, key=lambda row: row["index"])}


def location(machine: TableReplay, reverse: bool) -> dict:
    entry, slot = 0x2E5D08, 0xC1B9F8
    machine.verify_table(slot, "pointers", 1, entry, 0x2E5D18)
    require(machine.relocated(0x2E5D4C) == machine.base + slot, "original location object literal differs")
    pointer = machine.relocated(slot)
    for tag in LOCATION_TAGS:
        machine.verify_tag(tag, slot, pointer)
    output = machine.string(pointer) + LABEL + machine.literal(0x2E5D50)
    require(b"%" not in output, "unsupported location format fixture")
    seen, reads = [], []

    def emit(cpu, _site, _size, _data):
        seen.append((machine.reg(1), machine.reg(0), cpu.reg_read(machine.arm.UC_ARM_REG_LR) - machine.base))

    def read(_cpu, _access, address, size, _value, _data):
        reads.append((address - machine.base, size, machine.pc()))

    result = {}
    run_cases = (("normal", 0, 2, True), ("wrapped", WRAP, 2, True),
                 ("source-mask-off", 0, 1, True), ("stream-gate-off", 0, 2, False))
    with machine.observe([machine.code(0x259A74, emit), machine.memory(slot, 4, read)]):
        for case, start, mask, enabled in ordered(run_cases, reverse):
            machine.context_gate(0x259B24, enabled)
            machine.fixture(machine.relocated(0x259B28), b"\0")
            machine.fixture(machine.relocated(0x19BEA8), ring.packed(mask))
            seen.clear()
            reads.clear()
            result[case] = machine.run(entry, (DATA,), start, output if enabled and mask & 2 else b"")
            result[case].update(mask=mask, enabled=enabled)
            if mask & 2:
                require(len(seen) == 3 and seen[0] == (pointer, 13, 0x2E5D23)
                        and reads == [(slot, 4, 0x2E5D1C)], "original location read or handoff differs")
            else:
                require(not seen and not reads, "original location source gate did not block output")
    return {"entry": entry, "object": slot, "tags": list(LOCATION_TAGS), "target": pointer - machine.base,
            "cases": result}


def chapter(machine: TableReplay, reverse: bool) -> dict:
    entry, table, count = 0x62BB58, 0xA75AE4, 119
    machine.verify_table(table, "records", count, entry, 0x62BB62)
    require(machine.relocated(0x62BB6C) == machine.base + table, "original chapter table literal differs")
    name_ptrs, help_ptrs, fields, sources = [], [], [], {}
    for record in range(table, table + count * 12, 12):
        name, handler, help_ = machine.literal_fields(record, (0, 4, 8))
        require(name and handler & 1, f"invalid original descriptor at {record:#x}")
        name_ptrs.append(name)
        if help_:
            help_ptrs.append(help_)
            sources[record + 8] = help_
        fields.append((machine.string(name), machine.string(help_) if help_ else b""))
    require(not any(machine.word(table + count * 12 + offset) for offset in (0, 4, 8)),
            "original chapter descriptor terminator differs")
    accepted = {}
    for tag in CHAPTER_TAGS:
        matches = []
        for slot, pointer in sources.items():
            if tag in machine.strings.suffix_tags(pointer - machine.base):
                machine.verify_tag(tag, slot, pointer)
                matches.append([slot, pointer - machine.base])
        require(matches, f"{tag}: original chapter tag does not appear")
        accepted[tag] = matches
    padding, separator = machine.literal(0x7CA45C), machine.literal(0x7CA460)
    longest = max(len(name) for name, _ in fields)
    output = (b"\r\n" + b"".join(name + padding * (longest - len(name)) + separator + help_ + b"\r\n"
                                  for name, help_ in fields) + b"\r\n")
    names_seen, help_seen = [], []

    def name_print(_cpu, _site, _size, _data):
        names_seen.append(machine.reg(0))

    def help_print(_cpu, _site, _size, _data):
        help_seen.append(machine.reg(0))

    def prohibit_handler(cpu, _site, _size, _data):
        machine.stop_reason = "unexpected-command-handler"
        cpu.emu_stop()

    runs = {}
    run_cases = (("normal", 0, True), ("wrapped", WRAP, True), ("single-absent", 0, False))
    hooks = [machine.code(0x7CA3EA, name_print), machine.code(0x7CA414, help_print),
             machine.code(0x7CA43E, prohibit_handler)]
    with machine.observe(hooks):
        for case, start, enumerate_all in ordered(run_cases, reverse):
            option = machine.relocated(0x7CA458 if enumerate_all else 0x7CA454)
            argv = (DATA, option, 0) if enumerate_all else (DATA, option, DATA + 0x20, 0)
            machine.uc.mem_write(ARGV, ring.packed(*argv))
            names_seen.clear()
            help_seen.clear()
            runs[case] = machine.run(entry, (len(argv) - 1, ARGV), start,
                                     output if enumerate_all else b"\r\n\r\n", return_value=1,
                                     budget=ENUMERATION_BUDGET)
            require(names_seen == (name_ptrs if enumerate_all else []) and help_seen == (help_ptrs if enumerate_all else []),
                    "original chapter enumeration did not print exact descriptor fields")
            runs[case].update(name_count=len(names_seen), help_count=len(help_seen))
    return {"entry": entry, "table": table, "tags": accepted, "cases": runs}


def flush_size(machine: TableReplay, reverse: bool) -> dict:
    entry, table, slot, count, tag = 0x4A5608, 0xA14F14, 0xA14F3C, 18, "FlushSize"
    machine.verify_table(table, "pointers", count * 2, entry, 0x4A5AB8)
    require(machine.relocated(0x4A5BB4) == machine.base + table, "original usage table literal differs")
    pointer = machine.relocated(slot)
    machine.verify_tag(tag, slot, pointer)
    name_ptrs, fields = [], []
    terminator = table + count * 8
    for record in range(table, terminator, 8):
        name, explanation = machine.literal_fields(record, (0, 4))
        require(name and explanation, f"incomplete usage row at {record:#x}")
        name_ptrs.append(name)
        fields.append((machine.string(name), machine.string(explanation)))
    require(not any(machine.word(terminator + offset) for offset in (0, 4)), "original usage table terminator differs")
    error_code = machine.word(0x4A58B8)
    errors = machine.relocated(0x491DF4) - machine.base
    description = next((machine.relocated(record + 4) for record in range(errors, errors + 0x1C0, 8)
                        if machine.word(record) == error_code and machine.word(record + 4)), None)
    if description is None:
        description = machine.relocated(0x49E8DC)
    status = (machine.literal(0x49E8E0) + machine.string(description) + machine.literal(0x49E8E4)
              + f"{error_code:08X}".encode("ascii") + machine.literal(0x49E8E8))
    intro, separator = machine.literal(0x4A5BB8), machine.literal(0x4A5BBC)
    longest = max(len(name) for name, _ in fields)
    output = (LABEL + b" \r\n" + b"".join(intro + name + b" " * (longest - len(name)) + separator + help_ + b"\r\n"
                                          for name, help_ in fields) + b"\r\n" + status + b"\r\n")
    negative = b"\r\n" + machine.literal(0x49FF78)
    names_seen = []

    def name_print(_cpu, _site, _size, _data):
        names_seen.append(machine.reg(0))

    def prohibit_token_dereference(cpu, _access, _address, _size, _value, _data):
        machine.stop_reason = "opaque-token-dereference"
        cpu.emu_stop()

    result = {}
    run_cases = (("normal", 0, True), ("wrapped", WRAP, True), ("null-activation", 0, False))
    hooks = [machine.code(0x4A5AF4, name_print), machine.memory(TOKEN, 16, prohibit_token_dereference,
                                                                relative=False, write=True)]
    with machine.observe(hooks):
        for case, start, active in ordered(run_cases, reverse):
            machine.fixture(machine.relocated(0x49D9E0), ring.packed(TOKEN if active else 0))
            machine.uc.mem_write(ARGV, ring.packed(DATA, 0))
            names_seen.clear()
            result[case] = machine.run(entry, (1, ARGV), start, output if active else negative, return_value=1,
                                       budget=ENUMERATION_BUDGET)
            require(names_seen == (name_ptrs if active else []), "original usage enumeration did not print exact option names")
            result[case]["name_count"] = len(names_seen)
    return {"entry": entry, "table": table, "slot": slot, "tag": tag, "target": pointer - machine.base,
            "cases": result}


def build(tree: Path, reverse: bool) -> dict:
    machine = TableReplay(tree)
    families = {name: replay(machine, reverse) for name, replay in ordered(
        [("categories", categories), ("location", location), ("chapter", chapter), ("flush_size", flush_size)], reverse
    )}
    evidence = {"evidence": EVIDENCE, "schema": "libmpr-residual-table-output-v1", "image_sha256": IMAGE_SHA256,
                "linked_set_sha256": LINKED_SHA256, "xref_sha256": tags.XREF_SHA256,
                "table_ledger_sha256": tables.LEDGER_SHA256["libmpr"], "families": families}
    require(ledger_tags(evidence) == EXPECTED_TAGS, "unexpected original table tag cohort")
    return evidence


def ledger_tags(ledger: dict) -> set[str]:
    data = ledger["families"]
    return ({row["tag"] for row in data["categories"]["rows"] if row["tag"]}
            | set(data["location"]["tags"]) | set(data["chapter"]["tags"]) | {data["flush_size"]["tag"]})


def checked_ledger(path: Path) -> tuple[dict, bytes]:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    require(hashlib.sha256(raw).hexdigest() == LEDGER_SHA256, "E9814 ledger SHA-256 differs")
    ledger = json.loads(raw)
    require(ledger["evidence"] == EVIDENCE and ledger_tags(ledger) == EXPECTED_TAGS, "E9814 ledger cohort differs")
    return ledger, raw


def plan(ledger: dict, directory: Path) -> dict:
    pending = ledger_tags(ledger)
    seen, moves = set(), []
    for path in sorted(directory.glob("M*.json")):
        shard = json.loads(path.read_bytes())
        require(shard["image_sha256"] == IMAGE_SHA256, f"{path.name}: wrong image")
        for item in shard["tags"]:
            tag = item["tag"]
            if tag not in pending:
                continue
            require(tag not in seen, f"{tag}: duplicate shard entry")
            seen.add(tag)
            if item["state"] == "SPEC_READY" and EVIDENCE in item["evidence"]:
                continue
            require(item["state"] == "LOCATED" and EVIDENCE not in item["evidence"], f"{tag}: unexpected shard state")
            moves.append({"tag": tag, "shard": shard["domain"], "prior": item["state"]})
    require(seen == pending, f"missing E9814 shard tags: {sorted(pending - seen)}")
    return {"evidence": EVIDENCE, "moves": moves, "shards": dict(Counter(row["shard"] for row in moves))}


def serialize(ledger: dict) -> bytes:
    return (json.dumps(ledger, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("verify", "plan"))
    parser.add_argument("--tree", type=Path, default=tags.DEV)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--shards", type=Path, default=tags.MAP / "shards")
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    ledger, raw = checked_ledger(args.ledger)
    if args.command == "plan":
        print(json.dumps(plan(ledger, args.shards), indent=2))
    else:
        require(serialize(build(args.tree, args.reverse)) == raw, "original E9814 replays differ from the ledger")
        print(f"Verified {len(EXPECTED_TAGS)} original table tags across 67 output cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
