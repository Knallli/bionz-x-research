#!/usr/bin/env python3
"""Verify E9819 original diagnostic wrappers and formatted label output."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct

from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_additional_diagnostic_contracts as additional
from tools.research import libmpr_diagnostic_contracts as ring
from tools.research import libmpr_diagnostic_formats as formats
from tools.research import libmpr_residual_table_contracts as table
from tools.research import libmpr_tag_consumers as tags

EVIDENCE = "E9819"
LEDGER = tags.MAP / "diagnostic-wrapper-contracts.jsonl"
LEDGER_SHA256 = "9cdd5fde748d73d40f9deacb1418485ca0eef5e83ad4fd0288ab0dfb1324b490"
WRAPPERS = {0x1CBE0C: 0, 0x4E7738: 0, 0x41C300: 1, 0x259A74: 3, 0x1A223C: 3}
SOURCE_START = {0x1E03E0: 0x1E03D6, 0x1E03FA: 0x1E03F0, 0x1E1790: 0x1E1780}
OBJECT = ring.SOURCE_ARENA + 0x200
LABEL = ring.SOURCE_ARENA + 0x400


def wrapper(machine: table.TableReplay, row: dict, start: int, enabled: int, alternate: bool) -> dict:
    entry, string = (int(row[key], 16) for key in ("consumer", "string"))
    pointer = machine.base + string
    token = machine.string(pointer)
    context = machine.context[:8] + bytes((enabled, 0, 0, 0))
    stack = ()
    if entry == 0x1CBE0C:
        value = 0xABCD9876 if alternate else 45
        machine.fixture(machine.relocated(0x1CBE68), bytes((enabled,)))
        machine.fixture(machine.relocated(0x19BEA8), ring.packed(enabled))
        machine.fixture(machine.relocated(0x259A5C), b"\0")
        machine.context_gate(0x259A60, bool(enabled))
        format_text = machine.literal(0x1CBE70)
        table.require(b"%" not in token and format_text.count(b"%08lX") == 1,
                      "Unexpected original wrapper format")
        expected = machine.literal(0x1CBE6C) + token + (format_text.replace(b"%08lX", b"%08X") % value)
        args = pointer, value
    elif entry == 0x4E7738:
        machine.fixture(machine.relocated(0x4E774C), context)
        args = pointer, int(alternate), enabled, int(alternate)
        expected = (b"[P]" if alternate else b"") + token + (b"\r\n" if alternate else b"")
    elif entry == 0x41C300:
        for slot in (0x41C358, 0x41C35C, 0x41C360):
            machine.fixture(machine.relocated(slot), bytes((enabled,)))
        args = (7 if alternate else 0), pointer, int(alternate), ring.ARENA + 0x70
        stack = 0, 0, int(alternate)
        expected = token
        if alternate:
            expected += (machine.literal(0x41C2CC) + machine.string(ring.ARENA + 0x70)
                         + machine.literal(0x41C2D0) + b"\r\n")
    else:
        raise ValueError(f"Unsupported original diagnostic wrapper {entry:#x}")
    machine.reset_output(start)
    result = machine.run_profile(entry, "args-zero", args=args, stack_args=stack)
    table.require(result == "R", f"Original wrapper {entry:#x} did not return for {row['tag']}: {result}")
    return machine.expect_output(start, expected if enabled else b"")


def format_words(machine: table.TableReplay, literal: bytes, words: tuple[int, ...]) -> bytes:
    parts = []
    last = 0
    arguments = iter(words)
    for match in formats.FORM.finditer(literal):
        before = literal[last:match.start()]
        table.require(b"%" not in before, "Unsupported format before witnessed conversion")
        parts.append(before)
        last = match.end()
        spelling = match.group()
        if spelling == b"%%":
            parts.append(b"%")
            continue
        value = next(arguments, None)
        table.require(value is not None and b"ll" not in spelling, "Unsupported original variadic word")
        if spelling == b"%s":
            parts.append(machine.string(value))
            continue
        if spelling[-1:] in b"di":
            value = struct.unpack("<i", struct.pack("<I", value))[0]
        parts.append(spelling.replace(b"l", b"") % value)
    table.require(b"%" not in literal[last:], "Unsupported trailing original conversion")
    parts.append(literal[last:])
    return b"".join(parts)


def source_format(machine: table.TableReplay, row: dict, start: int, enabled: int, alternate: bool) -> dict:
    load, call, join, va = (int(row[key], 16) for key in ("load", "call", "consumer", "string"))
    writer = 0x2599B4 if join == 0x1A223C else join
    return_va = (join if writer != join else call) + 4
    source = SOURCE_START.get(load, load - 6)
    machine.context_gate(0x259A60 if writer == 0x2599B4 else 0x259B24, bool(enabled))
    machine.fixture(machine.relocated(0x259A5C if writer == 0x2599B4 else 0x259B28), b"\0")
    machine.uc.mem_write(ring.SOURCE_ARENA, bytes(ring.SOURCE_SIZE))
    value = 42 if alternate else 27
    machine.uc.mem_write(LABEL, b"alpha\0")
    machine.uc.mem_write(LABEL + 0x20, b"Z9\0")
    machine.uc.mem_write(OBJECT - 0x66, struct.pack("<H", value))
    machine.uc.mem_write(OBJECT + 4, ring.packed(value))
    machine.reset_output(start)
    observed = {}

    def writer_entry(cpu, _pc, _width, _data):
        category, formatter, first, token = (machine.reg(index) for index in range(4))
        table.require(category == 13 and token == machine.base + va, "Wrong original source-format arguments")
        stack = cpu.reg_read(machine.arm.UC_ARM_REG_SP)
        words = (first, token, *struct.unpack("<III", cpu.mem_read(stack, 12)))
        observed["format"] = formatter - machine.base
        observed["expected"] = format_words(machine, machine.string(formatter), words)

    def format_plt(_cpu, _pc, _width, _data):
        observed["format_entered"] = (machine.reg(1), machine.reg(2) - machine.base)

    def returned(cpu, _pc, _width, _data):
        machine.stop_reason = "returned from original formatted output"
        cpu.emu_stop()

    handlers = [machine.code(writer, writer_entry), machine.code(0x192210, format_plt), machine.code(return_va, returned)]
    with machine.observe(handlers):
        result = machine.run_profile(source, "args-zero", args=(OBJECT, OBJECT, 0, 0),
                                     saved_inputs={"r4": LABEL + (0x20 if alternate else 0),
                                                   "r6": OBJECT + 4, "r10": 0},
                                     stack_args=(value, LABEL))
    table.require(result == "returned from original formatted output" and "expected" in observed,
                  f"Original source-format branch did not complete for {row['tag']}")
    table.require(f"[{row['tag']}]".encode() in observed["expected"], "The original format omitted its indexed tag")
    if enabled or writer == 0x2599B4:
        table.require(observed.get("format_entered") == (0x400, observed["format"]),
                      "Wrong original vsnprintf handoff")
    else:
        table.require("format_entered" not in observed, "Original gated writer formatted despite the disabled context")
    receipt = machine.expect_output(start, observed["expected"] if enabled else b"")
    return dict(receipt, source_start=source, writer=writer, format_va=observed["format"], return_va=return_va)


def prove(tree: Path, inputs: list[dict], reverse: bool = False) -> list[dict]:
    raw, sources = additional.checked_inputs(tree)
    machine = table.TableReplay(tree)
    image = xref.Image(raw)
    decoder = xref.FlowDecoder(image)
    context = xref.build_context(image)
    rows = []
    for original in reversed(inputs) if reverse else inputs:
        tag, domain, prior = (original[key] for key in ("tag", "domain", "prior"))
        handoff = {key: original[key] for key in additional.HANDOFF_KEYS}
        transfer = additional.checked_handoff(original, decoder, context, sources[tag], consumers=WRAPPERS)
        saved = ring.source_live_ins(decoder, context, original, machine.base)
        proof = additional.replay_handoff(machine, original, saved, transfer)
        entry = int(original["consumer"], 16)
        va = int(original["string"], 16)
        table.require(tag in machine.strings.suffix_tags(va), "Indexed tag differs at original handoff")
        operation = source_format if entry in (0x259A74, 0x1A223C) else wrapper
        cases = (("normal", 0, 1, False), ("wrapped", ring.CAPACITY - 2, 1, True), ("off", 0, 0, False))
        receipts = {name: operation(machine, original, start, enabled, alternate)
                    for name, start, enabled, alternate in table.ordered(cases, reverse)}
        rows.append(dict(handoff, tag=tag, domain=domain, prior=prior, source_replay=proof, cases=receipts))
    header = {"evidence": EVIDENCE, "schema": "libmpr-diagnostic-wrapper-v1", "rows": len(rows),
              "image_sha256": additional.IMAGE_SHA256, "xref_sha256": tags.XREF_SHA256,
              "linked_set_sha256": machine.image.set_sha256}
    return [header, *sorted(rows, key=lambda row: row["tag"])]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tree", type=Path, default=tags.DEV)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    raw = LEDGER.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != LEDGER_SHA256:
        raise ValueError("E9819 ledger digest differs")
    header, *rows = [json.loads(line) for line in raw.splitlines()]
    if header["evidence"] != EVIDENCE or header["rows"] != len(rows):
        raise ValueError("Invalid E9819 receipt ledger")
    if prove(args.tree, rows, args.reverse) != [header, *rows]:
        raise ValueError("Original diagnostic wrapper or ring output differs from E9819")
    print(f"Verified {len(rows)} original wrapper tag handoffs and {3 * len(rows)} output cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
