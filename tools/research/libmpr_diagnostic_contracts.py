#!/usr/bin/env python3
"""Verify E9802 diagnostic tag output and gating against original linked code."""
from __future__ import annotations

import argparse
import bisect
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import struct

from tools.research.cpmap_shards import atomic_write
from tools.research import elf_linked_specs as linked
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_object_replay as obj
from tools.research import libmpr_tag_consumers as tags

EVIDENCE = "E9802"
LEDGER = "diagnostic-tag-output-contracts.jsonl"
LEDGER_SHA256 = "7fc5a6ff79ec6c4278e07669a732be736e5e3d4a446587ebcaa4e694485ecdfc"
SOURCE_PINS = {tags.LEDGER: tags.BASELINE_LEDGER_SHA256,
               tags.EXTENDED_LEDGER: "042fec157bd4d5f80e03087b2328a45e16de500c3efdbae1e78dca151d4cb665"}
ARENA = 0x08100000
CONTEXT = ARENA + 0x60
RING = ARENA + 0x200
SHARED = ARENA + 0x1000
BUFFER = SHARED + 0x410
CAPACITY = 0x7BF0
SOURCE_ARENA = ARENA + 0x10000
SOURCE_SIZE = 0x8000
PREFIX_ARGUMENTS = {0x3D8E58, 0x4B5D94, 0x4CEBEC, 0x874968}
FIXED_CONTEXTS = {0x611F34: 0x611F8C, 0x61236C: 0x6123C4, 0x61260C: 0x612664,
                  0x6CDA8C: 0x6CDA9C, 0x6CDD4C: 0x6CDD5C}
CONTEXT_SLOTS = {0x638324: 0x638338, 0x6383E0: 0x6383F4, 0x8F8CB8: 0x8F8CCC}
ENABLE_LITERALS = {0x339C3C: 0x33988C, 0x33FC0C: 0x33F5B8, 0x39B3C8: 0x39B3E4,
                   0x39B3E8: 0x39B404, 0x39B408: 0x39B424, 0x39B428: 0x39B444,
                   0x6F248C: 0x6E2218, 0x714564: 0x714554, 0x8E0E08: 0x8E0E24}
REGISTER_GATES = {0x34E80E, 0x4EAD1C, 0x7870BC, 0x7CCE48, 0x8CBFA6}
FORMATTERS = {0x339C3C, 0x33FC0C, 0x6F248C, 0x714564}
LINE_ENDING = {0x339C3C, 0x33FC0C, 0x39B3C8, 0x39B3E8, 0x39B408, 0x39B428,
               0x611F34, 0x61236C, 0x61260C, 0x6383E0, 0x6CDA8C, 0x6CDD4C,
               0x6F248C, 0x7871F2, 0x8E0E08}
PREFIX_LITERALS = {0x3D8E58: 0x3D8E88, 0x4B5D94: 0x4B5DC4}
FIELD_LITERALS = {0x611F34: 0x611F90, 0x61236C: 0x6123C8, 0x61260C: 0x612668}
SUPPORTED_DIRECT_FORMAT = re.compile(rb"(%[sd])")


def packed(*values: int) -> bytes:
    return struct.pack(f"<{len(values)}I", *values)


class DiagnosticRing(obj.ObjectMachine):
    """Use an empty guest ring and the original linked logger and ring initializers."""

    def __init__(self, tree: Path, *, target_base: int = linked.RUN_BASE) -> None:
        image = linked.LinkedImage(tree, linked.TARGETS["libmpr"], target_base=target_base)
        linked.check_providers(image, tags.MAP)
        super().__init__(image)
        self.base = image.target.base
        self.uc.mem_map(ARENA, 0x9000, self.unicorn.UC_PROT_READ | self.unicorn.UC_PROT_WRITE)
        self.uc.mem_map(SOURCE_ARENA, SOURCE_SIZE, self.unicorn.UC_PROT_READ | self.unicorn.UC_PROT_WRITE)
        self.uc.mem_write(ARENA + 0x50, b"P\0")
        self.uc.mem_write(ARENA + 0x70, b"alpha\0")
        self.uc.mem_write(ARENA + 0x80, b"Z9\0")
        self.construct(0x7CB0A4, (CONTEXT, ARENA + 0x50, 1))
        self.context = bytes(self.uc.mem_read(CONTEXT, 12))
        self.construct(0x7CCF68, (RING, SHARED, SHARED + 4, SHARED + 0x10), (0x400,))
        self.construct(0x7CCF68, (RING + 0x10, SHARED + 8, SHARED + 12, BUFFER), (CAPACITY,))
        if self.uc.mem_read(RING, 32) != packed(SHARED, SHARED + 4, SHARED + 0x10, 0x400,
                                               SHARED + 8, SHARED + 12, BUFFER, CAPACITY):
            raise SystemExit("Original diagnostic ring descriptor disagrees with the decoded layout")
        self.fixture(self.word(0x7CBD7C), bytes(1))
        for va, value in ((0xCEC3C4, SHARED), (0xCEC3C8, RING), (0xCEC3CC, RING + 0x10),
                          (0xCEC910, 0xFFFFFFFF)):
            self.fixture(self.base + va, packed(value))
        self.uc.hook_add(self.unicorn.UC_HOOK_CODE, self.stop_at_helper,
                         begin=linked.KUSER_LOW, end=linked.KUSER_HIGH - 1)

    def _clear_itstate(self) -> None:
        # Preserve condition state throughout this replay.
        pass

    def stop_at_helper(self, cpu, _pc, _size, _data) -> None:
        self.stop_reason = "helper-boundary"
        cpu.emu_stop()

    def construct(self, va: int, inputs: tuple[int, ...], stack: tuple[int, ...] = ()) -> None:
        if self.run_profile(va, "args-zero", args=inputs, stack_args=stack) != "R":
            raise SystemExit(f"Original diagnostic initializer did not return at {va:#x}")

    def word(self, va: int) -> int:
        return struct.unpack("<I", self.uc.mem_read(self.base + va, 4))[0]

    def string(self, address: int) -> bytes:
        data = bytes(self.uc.mem_read(address, 512))
        end = data.find(b"\0")
        if end < 0:
            raise SystemExit(f"No string terminator within the fixture bound at {address:#x}")
        return data[:end]

    def fixture(self, address: int, data: bytes) -> None:
        region = self.image.region(address, len(data))
        page, offset = divmod(address, 4096)
        if region is None or not region.flags & linked.specs.PF_W or offset + len(data) > 4096:
            raise SystemExit(f"Fixture write is outside the declared writable ELF range at {address:#x}")
        self.uc.mem_write(address, data)
        self.image.mem[page][offset:offset + len(data)] = data

    def expected(self, entry: int, payload: bytes, alternate: bool) -> tuple[bytes, tuple[int, ...]] | None:
        prefix = b""
        if entry in PREFIX_ARGUMENTS:
            prefix = b"[P]"
            if entry in PREFIX_LITERALS:
                prefix += self.string(self.word(PREFIX_LITERALS[entry]))
            elif entry == 0x4CEBEC:
                prefix += b" "
        if entry in FIELD_LITERALS:
            start = FIELD_LITERALS[entry]
            a, b, c, d, e = (self.string(self.word(start + offset)) for offset in range(0, 20, 4))
            prefix = b"[P]" + a + b + b"1" + c + d + b"0" + e
        suffix = b"\r\n" if entry in LINE_ENDING else b""
        if entry not in FORMATTERS:
            return prefix + payload + suffix, ()
        parts = SUPPORTED_DIRECT_FORMAT.split(payload)
        if any(b"%" in part for part in parts[::2]):
            return None
        inputs = []
        for i in range(1, len(parts), 2):
            if parts[i] == b"%s":
                address = ARENA + (0x80 if alternate else 0x70)
                inputs.append(address)
                parts[i] = self.string(address)
            else:
                number = 23 if alternate else 17
                inputs.append(number)
                parts[i] = str(number).encode("ascii")
        return prefix + b"".join(parts) + suffix, tuple(inputs)

    def ring_case(self, entry: int, pointer: int, start: int, enabled: int,
                  output: bytes, variadic: tuple[int, ...]) -> bool:
        context = self.context[:8] + bytes((enabled, 0, 0, 0))
        self.uc.mem_write(CONTEXT, context)
        if entry in FIXED_CONTEXTS:
            self.fixture(self.word(FIXED_CONTEXTS[entry]), context)
        if entry in CONTEXT_SLOTS:
            self.fixture(self.word(CONTEXT_SLOTS[entry]), packed(CONTEXT))
        if entry in ENABLE_LITERALS:
            self.fixture(self.word(ENABLE_LITERALS[entry]), bytes((enabled,)))
        self.uc.mem_write(SHARED, packed(0, 0, start, start))
        self.uc.mem_write(SHARED + 0x10, b"\xa5" * 0x400)
        self.uc.mem_write(BUFFER, b"\xa5" * CAPACITY)

        args = (pointer, enabled if entry in REGISTER_GATES else 1, 0, 0)
        if entry in FORMATTERS:
            args = ((enabled, 0, pointer) if entry == 0x714564 else (pointer,)) + variadic
        elif entry in PREFIX_ARGUMENTS or entry == 0x7CB218:
            args = (CONTEXT, pointer, 0, 0)
        elif entry == 0x4E7700:
            args = (pointer, 0, 0, CONTEXT)
        elif entry == 0x7871F2:
            self.uc.mem_write(CONTEXT + 4, bytes(4))
            args = (CONTEXT, pointer, enabled, 0)
        result = self.run_profile(entry, "args-zero", args=args[:4], stack_args=args[4:])
        expected = bytearray(b"\xa5" * CAPACITY)
        for offset, byte in enumerate(output):
            expected[(start + offset) % CAPACITY] = byte
        return (result == "R" and self.uc.mem_read(BUFFER, CAPACITY) == expected
                and self.uc.mem_read(SHARED + 0x10, 0x400) == b"\xa5" * 0x400
                and self.uc.mem_read(SHARED, 16) == packed(0, 0, start, (start + len(output)) % CAPACITY))


def source_live_ins(decoder: xref.FlowDecoder, context: xref.Context, row: dict,
                    base: int) -> dict[str, int]:
    """Supply only callee-saved memory bases used in the original bounded source slice."""
    load, call, function = (int(row[key], 16) for key in ("load", "call", "function"))
    end = context.boundaries[bisect.bisect_right(context.boundaries, load)]
    flow = decoder.decode(function, end, True)
    memory_bases = {operand[1] for pc, instruction in flow.insns.items() if load <= pc < call
                    for operand in instruction.operands if operand[0] == "mem" and 4 <= operand[1] <= 11}
    memory_bases.update(instruction.operands[0][1] for pc, instruction in flow.insns.items()
                        if load <= pc < call and instruction.mnemonic.startswith(("ldm", "stm"))
                        and 4 <= instruction.operands[0][1] <= 11)
    inputs = {}
    for register in sorted(memory_bases):
        value = SOURCE_ARENA + (register - 4) * 0x1000 + 0x200
        definitions = decoder.reaching(flow, register).get(load, ())
        if len(definitions) == 1:
            setter = flow.insns.get(next(iter(definitions)))
            if setter is not None and setter.insn_id == decoder.A.ARM_INS_LDR:
                operand = setter.operands[1]
                if operand[:3] == ("mem", 15, -1):
                    slot = ((setter.addr + 4) & ~3) + operand[3]
                    relocation = context.image.relocated_value(slot)
                    if relocation is not None and relocation[0] == "rel_relative":
                        value = base + relocation[1]
        inputs[f"r{register}"] = value
    return inputs


def replay_source(machine: DiagnosticRing, row: dict, live_ins: dict[str, int]) -> dict | None:
    load, call, pointer = (int(row[key], 16) for key in ("load", "call", "string"))
    result_register = getattr(machine.arm, f"UC_ARM_REG_R{row['argument']}")

    def observe(cpu, _address, _size, _data) -> None:
        if cpu.reg_read(result_register) == machine.base + pointer:
            machine.stop_reason = "tag-input"
        else:
            machine.stop_reason = "wrong-tag-input"
        cpu.emu_stop()

    pc = machine.base + call
    hook = machine.uc.hook_add(machine.unicorn.UC_HOOK_CODE, observe, begin=pc, end=pc)
    try:
        for profile in ("args-zero", "obj-zero", "obj-self"):
            if machine.run_profile(load, profile) == "tag-input":
                return {"profile": profile}
        if live_ins:
            for profile in ("args-zero", "obj-zero"):
                machine.uc.mem_write(SOURCE_ARENA, bytes(SOURCE_SIZE))
                if machine.run_profile(load, profile, saved_inputs=live_ins) == "tag-input":
                    return {"profile": profile, "saved_inputs": live_ins}
    finally:
        machine.uc.hook_del(hook)
    return None


def build(tree: Path) -> list[dict]:
    raw_image = (tree / tags.FILES["libmpr"][0]).read_bytes()
    image_sha = hashlib.sha256(raw_image).hexdigest()
    if image_sha != tags.FILES["libmpr"][1]:
        raise SystemExit("Incorrect updater image")
    image = xref.Image(raw_image)
    context = xref.build_context(image)
    decoder = xref.FlowDecoder(image)
    machine = DiagnosticRing(tree)
    rows = []
    reasons = Counter()
    for name, pin in SOURCE_PINS.items():
        raw = (tags.MAP / name).read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(raw).hexdigest() != pin:
            raise SystemExit(f"Incorrect upstream diagnostic handoff ledger: {name}")
        for row in map(json.loads, raw.splitlines()[1:]):
            entry = int(row["consumer"], 16)
            pointer = machine.base + int(row["string"], 16)
            literal = machine.string(pointer)
            normal = machine.expected(entry, literal, False)
            wrapped = machine.expected(entry, literal, True)
            if normal is None or wrapped is None:
                reasons["unsupported-format"] += 1
                continue
            if not (machine.ring_case(entry, pointer, 0, 1, *normal)
                    and machine.ring_case(entry, pointer, CAPACITY - 2, 1, *wrapped)):
                reasons["output-disagrees"] += 1
                continue
            if entry == 0x1938BA:
                machine.uc.mem_write(ARENA + 0x40, bytes(1))
                negative = machine.ring_case(entry, ARENA + 0x40, 0, 1, b"", ())
            else:
                negative = machine.ring_case(entry, pointer, 0, 0, b"", normal[1])
            if not negative:
                reasons["negative-control-disagrees"] += 1
                continue
            live_ins = source_live_ins(decoder, context, row, machine.base)
            source = replay_source(machine, row, live_ins)
            if source is None:
                reasons["source-boundary"] += 1
                continue
            rows.append({**row, "source_replay": source, "normal_bytes": len(normal[0]),
                         "normal_sha256": hashlib.sha256(normal[0]).hexdigest(),
                         "wrap_bytes": len(wrapped[0]), "wrap_sha256": hashlib.sha256(wrapped[0]).hexdigest()})
    header = {"schema": "libmpr-diagnostic-tag-output-v1", "evidence": EVIDENCE, "image_sha256": image_sha,
              "linked_set_sha256": machine.image.set_sha256, "sources": SOURCE_PINS,
              "rows": len(rows), "rejected": dict(reasons)}
    return [header, *rows]


def apply(path: Path) -> int:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != LEDGER_SHA256:
        raise SystemExit("The tag-output ledger differs from E9802")
    header, *rows = [json.loads(line) for line in raw.splitlines()]
    supported = {row["tag"] for row in rows}
    if (header["evidence"] != EVIDENCE or header["sources"] != SOURCE_PINS
            or header["image_sha256"] != tags.FILES["libmpr"][1] or len(rows) != len(supported)
            or header["rows"] != len(rows)):
        raise SystemExit("Incorrect diagnostic output contract ledger")
    shard = tags.MAP / "shards" / tags.SHARD
    contents = json.loads(shard.read_bytes())
    edited = 0
    for row in contents["tags"]:
        if row["tag"] not in supported:
            continue
        supported.remove(row["tag"])
        if EVIDENCE in row["evidence"] and row["state"] == "SPEC_READY":
            continue
        if row["state"] != "DECOMPILED" or not {tags.EVIDENCE, tags.EXTENDED_EVIDENCE}.intersection(row["evidence"]):
            raise SystemExit(f"Incorrect source grade for {row['tag']}")
        row["state"] = "SPEC_READY"
        row["evidence"].append(EVIDENCE)
        edited += 1
    if supported:
        raise SystemExit("A replayed tag is missing from M9R")
    if edited:
        atomic_write(shard, json.dumps(contents, indent=2) + "\n")
    return edited


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "verify", "apply"))
    parser.add_argument("--tree", type=Path, default=tags.DEV)
    parser.add_argument("--out", type=Path, default=tags.MAP / LEDGER)
    args = parser.parse_args(argv)
    if args.command == "apply":
        print(f"M9R diagnostic tags promoted: {apply(args.out)}")
        return 0
    rows = build(args.tree)
    output = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    if args.command == "build":
        with args.out.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(output)
    elif args.out.read_text(encoding="utf-8") != output:
        raise SystemExit("Reproduced tag-output contracts differ from the ledger")
    print(rows[0])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
