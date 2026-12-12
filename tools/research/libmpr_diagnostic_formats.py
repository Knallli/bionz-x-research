#!/usr/bin/env python3
"""Verify E9815 original tagged format output through the stock snprintf provider."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re

from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_additional_diagnostic_contracts as additional
from tools.research import libmpr_diagnostic_contracts as ring
from tools.research import libmpr_object_replay as execution
from tools.research import libmpr_tag_consumers as tags

EVIDENCE = "E9815"
LEDGER = tags.MAP / "diagnostic-format-contracts.jsonl"
LEDGER_SHA256 = "faffd1c7a8548eaa6ccbf5913f56be61b1bc2e0776e531fa984e8b97f04961e0"
SNPRINTF_PLT = 0x192BE0
FORM = re.compile(rb"%(?:%|s|[0-9]*(?:ll|l)?[diuxX])")


def expected_format(text: bytes, alternate: bool) -> tuple[bytes, tuple[int, ...]]:
    """Interpret the witnessed conversion subset with ILP32 AAPCS argument words."""
    words = []
    parts = []
    last = 0
    for token in FORM.finditer(text):
        part = text[last:token.start()]
        if b"%" in part:
            raise ValueError("unsupported format conversion in original literal")
        parts.append(part)
        last = token.end()
        spelling = token.group()
        if spelling == b"%%":
            parts.append(b"%")
            continue
        if spelling == b"%s":
            words.append(ring.ARENA + (0x80 if alternate else 0x70))
            parts.append(b"Z9" if alternate else b"alpha")
            continue
        signed = spelling[-1:] in b"di"
        long_long = b"ll" in spelling
        value = (-19 if alternate else 57) if signed else (0x4141 if alternate else 0x202)
        if long_long:
            # Three fixed arguments occupy r0-r2. A 64-bit input starts on an even word slot.
            if len(words) % 2 == 0:
                words.append(0x9898)
            if not signed:
                value |= 0x1234 << 32
        words.append(value & 0xFFFFFFFF)
        if long_long:
            words.append((value >> 32) & 0xFFFFFFFF)
        parts.append(spelling.replace(b"l", b"") % value)
    if b"%" in text[last:] or len(words) > 14:
        raise ValueError("unsupported format conversion or argument count in original literal")
    parts.append(text[last:])
    return b"".join(parts), tuple(words)


def output(machine: ring.DiagnosticRing, row: dict, provider: int, mode: int) -> dict:
    call, string = (int(row[key], 16) for key in ("call", "string"))
    pointer = machine.base + string
    expected, words = expected_format(machine.string(pointer), mode != 0)
    capacity = (len(expected) + 3, 9, 0)[mode]
    destination = ring.ARENA + 0x2000
    initial = b"\xa7" * 512
    uc, arm = machine.uc, machine.arm
    uc.mem_write(destination - 16, initial)
    observed = False

    def observe(cpu, pc, _width, _data):
        nonlocal observed
        if pc == provider & ~1:
            observed = (cpu.reg_read(arm.UC_ARM_REG_R2), cpu.reg_read(arm.UC_ARM_REG_R1)) == (pointer, capacity)
            return
        if observed:
            machine.stop_reason = "returned from original snprintf"
        cpu.emu_stop()

    locations = (provider & ~1, machine.base + call + 4)
    hooks = [uc.hook_add(machine.unicorn.UC_HOOK_CODE, observe, begin=pc, end=pc) for pc in locations]
    arguments = destination, capacity, pointer, *words
    try:
        result = machine.run_profile(call, "args-zero", args=arguments[:4], stack_args=arguments[4:])
    finally:
        for hook in hooks:
            uc.hook_del(hook)
    written = expected[:capacity - 1] + b"\0" if capacity else b""
    wanted = initial[:16] + written + initial[16 + len(written):]
    preserved = all(uc.reg_read(getattr(arm, f"UC_ARM_REG_{name.upper()}")) == value
                    for name, value in execution.MARKERS.items())
    if (result != "returned from original snprintf" or uc.mem_read(destination - 16, len(initial)) != wanted
            or uc.reg_read(arm.UC_ARM_REG_R0) != len(expected) or not preserved
            or uc.reg_read(arm.UC_ARM_REG_SP) != execution.STACK_INIT):
        raise ValueError(f"Unexpected original snprintf return or bytes for {row['tag']} in case {mode}")
    return {"capacity": capacity, "return": len(expected), "written": len(written),
            "sha256": hashlib.sha256(written).hexdigest()}


def prove(tree: Path, inputs: list[dict], reverse: bool = False) -> list[dict]:
    raw, sources = additional.checked_inputs(tree)
    image = xref.Image(raw)
    decoder = xref.FlowDecoder(image)
    context = xref.build_context(image)
    machine = additional.AdditionalRing(tree)
    libc = machine.image.by_name["libc.so.6"]
    provider, = {symbol.value for symbol in libc.symbols if symbol.name == "snprintf" and symbol.value}
    rows = []
    ordered = reversed(inputs) if reverse else inputs
    for original in ordered:
        tag, domain, prior = (original[key] for key in ("tag", "domain", "prior"))
        source = sources[tag]
        shape = {key: original[key] for key in additional.HANDOFF_KEYS}
        consumers = {SNPRINTF_PLT: 2}
        if additional.checked_handoff(original, decoder, context, source,
                                      consumers=consumers, allow_blx=True) != "blx":
            raise ValueError(f"Expected a witnessed interworking call for {tag}")
        text = machine.string(machine.base + int(original["string"], 16))
        if f"[{tag}]".encode() not in text:
            raise ValueError(f"Original format is missing {tag}")
        saved = ring.source_live_ins(decoder, context, original, machine.base)
        handoff = additional.replay_handoff(machine, original, saved, "blx")
        modes = (2, 1, 0) if reverse else (0, 1, 2)
        output_cases = {mode: output(machine, original, libc.base + provider, mode) for mode in modes}
        rows.append(dict(shape, tag=tag, domain=domain, prior=prior, handoff=handoff,
                         cases=[output_cases[mode] for mode in (0, 1, 2)]))
    header = {"evidence": EVIDENCE, "schema": "libmpr-diagnostic-snprintf-v1", "rows": len(rows),
              "image_sha256": additional.IMAGE_SHA256, "xref_sha256": tags.XREF_SHA256,
              "linked_set_sha256": machine.image.set_sha256, "provider_va": provider}
    return [header, *sorted(rows, key=lambda row: row["tag"])]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tree", type=Path, default=tags.DEV)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    raw = LEDGER.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != LEDGER_SHA256:
        raise ValueError("E9815 ledger digest differs")
    header, *rows = [json.loads(line) for line in raw.splitlines()]
    if (header["evidence"] != EVIDENCE or header["rows"] != len(rows)
            or len({row["tag"] for row in rows}) != len(rows)):
        raise ValueError("Invalid E9815 ledger")
    if prove(args.tree, rows, args.reverse) != [header, *rows]:
        raise ValueError("Original diagnostic format handoff or output differs from E9815")
    print(f"Verified {len(rows)} original format handoffs and {3 * len(rows)} bounded output cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
