#!/usr/bin/env python3
"""Verify E9813 original tag selection branches through their ring writes."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from tools.research import cpmap_shards
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_additional_diagnostic_contracts as additional
from tools.research import libmpr_diagnostic_contracts as ring
from tools.research import libmpr_tag_consumers as tags

EVIDENCE = "E9813"
LEDGER = tags.MAP / "diagnostic-join-contracts.jsonl"
LEDGER_SHA256 = "bad160a6eeeb9571c3eeb8f1d83d5ec73f2acbcc5dc7c0f7fec65038f7e6f66e"
JOIN_WRITERS = {
    0x3E93B4: (1, 0x7CB218),
    0x25BB24: (0, 0x1938BA),
    0x25B9BA: (0, 0x1938BA),
    0x25BA9C: (0, 0x1938BA),
    0x25BBAC: (0, 0x1938BA),
    0x25BC80: (0, 0x1938BA),
}


def run_case(machine: ring.DiagnosticRing, row: dict, start: int, enabled: int) -> dict:
    load, branch, join, va = (int(row[key], 16) for key in ("load", "call", "consumer", "string"))
    argument, writer = JOIN_WRITERS[join]
    pointer = machine.base + va
    arm = machine.arm
    register = arm.UC_ARM_REG_R1 if argument else arm.UC_ARM_REG_R0
    before = (branch, join, writer)
    observed = []

    def observe(cpu, pc, _width, _data):
        site = pc - machine.base
        thumb = cpu.reg_read(arm.UC_ARM_REG_CPSR) & 0x20
        if len(observed) == len(before) and thumb and site == join + 4:
            machine.stop_reason = "returned from original ring writer"
            cpu.emu_stop()
            return
        same_pointer = cpu.reg_read(register) == pointer
        if thumb and same_pointer and len(observed) < len(before) and site == before[len(observed)]:
            if site == writer:
                expected_lr = (machine.base + join + 4) | 1
                if cpu.reg_read(arm.UC_ARM_REG_LR) != expected_lr or (
                        argument and cpu.reg_read(arm.UC_ARM_REG_R0) != ring.CONTEXT):
                    machine.stop_reason = "wrong original ABI at the ring writer"
                    cpu.emu_stop()
                    return
            observed.append(site)
            return
        machine.stop_reason = "unexpected original diagnostic transfer"
        cpu.emu_stop()

    contents = b"\xa5" * ring.CAPACITY
    neighbor = b"\xa5" * 0x400
    machine.uc.mem_write(ring.CONTEXT, machine.context[:8] + bytes((enabled, 0, 0, 0)))
    machine.uc.mem_write(ring.SHARED, ring.packed(0, 0, start, start))
    machine.uc.mem_write(ring.SHARED + 0x10, neighbor)
    machine.uc.mem_write(ring.BUFFER, contents)
    expected = machine.string(pointer) if enabled or not argument else b""
    hooks = []
    for va in (*before, join + 4):
        address = machine.base + va
        hooks.append(machine.uc.hook_add(machine.unicorn.UC_HOOK_CODE, observe, begin=address, end=address))
    try:
        result = machine.run_profile(load, "args-zero", args=(ring.CONTEXT,) if argument else (),
                                     saved_inputs={"r4": ring.CONTEXT} if argument else None)
    finally:
        for hook in hooks:
            machine.uc.hook_del(hook)
    ring_bytes = bytearray(contents)
    for offset, byte in enumerate(expected):
        ring_bytes[(start + offset) % ring.CAPACITY] = byte
    final = ring.packed(0, 0, start, (start + len(expected)) % ring.CAPACITY)
    if (result != "returned from original ring writer" or machine.uc.mem_read(ring.BUFFER, ring.CAPACITY) != ring_bytes
            or machine.uc.mem_read(ring.SHARED + 0x10, 0x400) != neighbor
            or machine.uc.mem_read(ring.SHARED, 16) != final):
        raise ValueError(f"Unexpected original output for {row['tag']} at join {join:#x}: {result}")
    return {"cursor": (start + len(expected)) % ring.CAPACITY, "bytes": len(expected),
            "sha256": hashlib.sha256(expected).hexdigest()}


def prove(tree: Path, inputs: list[dict], reverse: bool = False) -> list[dict]:
    import capstone

    raw, sources = additional.checked_inputs(tree)
    image = xref.Image(raw)
    decoder = xref.FlowDecoder(image)
    context = xref.build_context(image)
    machine = ring.DiagnosticRing(tree)
    disassembler = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    disassembler.detail = True
    for join, (_, writer) in JOIN_WRITERS.items():
        decoded, = disassembler.disasm(image.read(join, 4), join)
        if decoded.id != decoder.A.ARM_INS_BL or decoded.size != 4 or decoded.operands[0].imm != writer:
            raise ValueError(f"The original join at {join:#x} no longer calls its recorded ring writer")
    rows = []
    for original in reversed(inputs) if reverse else inputs:
        tag, domain, prior = (original[key] for key in ("tag", "domain", "prior"))
        source = sources[tag]
        shape = {key: original[key] for key in additional.HANDOFF_KEYS}
        consumers = {pc: index for pc, (index, _) in JOIN_WRITERS.items()}
        if additional.checked_handoff(original, decoder, context, source, consumers=consumers) != "tail-b":
            raise ValueError(f"Unexpected tag selection transfer for {tag}")
        join = int(original["consumer"], 16)
        argument, writer = JOIN_WRITERS[join]
        identifier = (f"[{tag}]").encode()
        if identifier not in machine.string(machine.base + int(original["string"], 16)):
            raise ValueError(f"Selected original literal does not contain {tag}")
        if argument:
            control = run_case(machine, original, 0, 0)
        else:
            empty = ring.ARENA + 0x40
            machine.uc.mem_write(empty, b"\0")
            if not machine.ring_case(writer, empty, 0, 1, b"", ()):
                raise ValueError("The original unconditional ring writer rejected the empty-string control")
            control = {"empty_consumer_bytes": 0}
        rows.append(dict(shape, tag=tag, domain=domain, prior=prior, writer=tags.hexva(writer), control=control,
                         normal=run_case(machine, original, 0, 1),
                         wrapped=run_case(machine, original, ring.CAPACITY - 2, 1)))
    header = {"evidence": EVIDENCE, "schema": "libmpr-diagnostic-joins-v1", "rows": len(rows),
              "image_sha256": additional.IMAGE_SHA256, "xref_sha256": tags.XREF_SHA256,
              "linked_set_sha256": machine.image.set_sha256}
    return [header, *sorted(rows, key=lambda row: row["tag"])]


def apply(rows: list[dict]) -> Counter:
    pending = {row["tag"]: (row["domain"], row["prior"]) for row in rows}
    moves = Counter()
    outputs = {}
    for path in sorted((tags.MAP / "shards").glob("M*.json")):
        shard = json.loads(path.read_bytes())
        if shard["image_sha256"] != additional.IMAGE_SHA256:
            raise ValueError(f"Shard image differs at {path}")
        before = sum(moves.values())
        for item in shard["tags"]:
            if item["tag"] not in pending:
                continue
            domain, prior = pending.pop(item["tag"])
            if shard["domain"] != domain:
                raise ValueError(f"Wrong original shard for {item['tag']}")
            if item["state"] == "SPEC_READY" and EVIDENCE in item["evidence"]:
                continue
            if item["state"] != prior or EVIDENCE in item["evidence"]:
                raise ValueError(f"Wrong original grade for {item['tag']}")
            item["evidence"].append(EVIDENCE)
            item["state"] = "SPEC_READY"
            moves[domain] += 1
        if sum(moves.values()) != before:
            outputs[path] = json.dumps(shard, indent=2) + "\n"
    if pending:
        raise ValueError(f"Unmatched tag receipts: {sorted(pending)}")
    for path, output in outputs.items():
        cpmap_shards.atomic_write(path, output)
    return moves


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("verify", "apply"))
    parser.add_argument("--tree", type=Path, default=tags.DEV)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    raw = LEDGER.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != LEDGER_SHA256:
        raise ValueError("E9813 ledger digest differs")
    header, *rows = [json.loads(line) for line in raw.splitlines()]
    if (header["evidence"] != EVIDENCE or header["rows"] != len(rows)
            or len({row["tag"] for row in rows}) != len(rows)):
        raise ValueError("Invalid E9813 ledger")
    if args.command == "apply":
        print(f"Diagnostic tag grades promoted: {dict(apply(rows))}")
        return 0
    found = prove(args.tree, rows, args.reverse)
    if found != [header, *rows]:
        raise ValueError("Original diagnostic selection and output differ from E9813")
    print(f"Verified {len(rows)} original diagnostic tag selections and {len(rows) * 3} ring cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
