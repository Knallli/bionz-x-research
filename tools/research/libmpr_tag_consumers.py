#!/usr/bin/env python3
"""Verify tag-pointer handoffs to the ILCE-6400 diagnostic text consumers (E9650)."""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
from pathlib import Path
import struct

from project_paths import PROJECT_ROOT
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_abi_replay as abi
from tools.research.libmpr_process_scope import DEV, FILES

MAP = PROJECT_ROOT / "docs/libmpr-map"
SHARD = "M9R_residue.json"
EVIDENCE = "E9650"
LEDGER = "diagnostic-tag-consumers.jsonl"
EXTENDED_EVIDENCE = "E9652"
EXTENDED_LEDGER = "diagnostic-tag-consumers-linked.jsonl"
XREF_SHA256 = "edf7dbe837fecc68edee1f540a416093dd241831723c1f283721edc0c9b894d5"
BASELINE_LEDGER_SHA256 = "b481bb657dfdc134f0027e0bcc63293ff1f35733fca8234a413885e8cddfdd37"

# Entry VA -> AAPCS argument register. See E9650 for the consumers and gates.
CONSUMERS = {
    0x1938BA: 0,
    0x339C3C: 0,
    0x33FC0C: 0,
    0x34E80E: 0,
    0x4EAD1C: 0,
    0x638324: 0,
    0x6CDA8C: 0,
    0x7CB218: 1,
    0x7CCE48: 0,
}
LINKED_CONSUMERS = {
    0x39B3C8: 0, 0x39B3E8: 0, 0x39B408: 0, 0x39B428: 0,
    0x3D8E58: 1, 0x4B5D94: 1, 0x4CEBEC: 1, 0x4E7700: 0,
    0x611F34: 0, 0x61236C: 0, 0x61260C: 0, 0x6383E0: 0, 0x6CDD4C: 0,
    0x6F248C: 0, 0x714564: 2, 0x7870BC: 0, 0x7871F2: 1, 0x874968: 1,
    0x8CBFA6: 0, 0x8E0E08: 0, 0x8F8CB8: 0,
}
MAX_SPAN = 48


def hexva(address: int) -> str:
    return f"0x{address:08x}"


def handoff(decoder: xref.FlowDecoder, flow: xref.Flow, load: xref.Insn,
            consumers: dict[int, int], *, cross_calls: bool = False,
            allow_tail: bool = False, allow_blx: bool = False) -> tuple | None:
    """Follow register copies along a fallthrough path to a decoded consumer."""
    arm = decoder.A
    unconditional = (arm.ARM_CC_AL, arm.ARM_CC_INVALID)
    if load.cc not in unconditional:
        return None
    carrying = {load.operands[0][1]}
    pc = load.addr + load.size
    while carrying:
        insn = flow.insns.get(pc)
        if (insn is None or insn.cc not in unconditional or insn.insn_id == arm.ARM_INS_IT
                or insn.mnemonic in ("svc", "bkpt", "udf", "hvc", "smc")):
            break
        ops = insn.operands
        is_call = insn.insn_id in (arm.ARM_INS_BL, arm.ARM_INS_BLX)
        direct_transfer = (insn.insn_id == arm.ARM_INS_BL
                           or (allow_blx and insn.insn_id == arm.ARM_INS_BLX)
                           or (allow_tail and insn.insn_id == arm.ARM_INS_B))
        if direct_transfer and ops[0][0] == "imm":
            consumer = ops[0][1]
            arg = consumers.get(consumer)
            if arg in carrying:
                return pc, consumer, arg
        if is_call and not cross_calls:
            break
        next_pc = pc + insn.size
        if insn.succs != (next_pc,) or next_pc - load.addr > MAX_SPAN * (2 if cross_calls else 1):
            break
        copied = (insn.insn_id == arm.ARM_INS_MOV and len(ops) == 2
                  and ops[0][0] == ops[1][0] == "reg" and ops[1][1] in carrying
                  and insn.op_str.count(",") == 1)
        carrying.difference_update(insn.writes)
        if copied:
            carrying.add(ops[0][1])
        pc = next_pc
    return None


def witness(decoder: xref.FlowDecoder, context: xref.Context, ref: list,
            consumers: dict[int, int], *, cross_calls: bool = False,
            allow_tail: bool = False, allow_blx: bool = False) -> dict | None:
    site, kind, load, movt, target, owner, *_ = ref
    if kind != "thumb_ldr_literal_reloc" or site != load or movt is not None:
        return None
    address, function, string = (int(value, 16) for value in (site, owner, target))
    boundary = bisect.bisect_right(context.boundaries, address)
    if boundary >= len(context.boundaries):
        return None
    flow = decoder.decode(function, context.boundaries[boundary], True)
    insn = flow.insns.get(address)
    if insn is None or insn.insn_id != decoder.A.ARM_INS_LDR or len(insn.operands) != 2:
        return None
    reg = insn.operands[0][1]
    checked = xref.verify(decoder, context, xref.Candidate(kind, address, address, reg, string))
    if not checked["verified"] or checked["function"] != owner:
        return None
    transfer = handoff(decoder, flow, insn, consumers, cross_calls=cross_calls,
                       allow_tail=allow_tail, allow_blx=allow_blx)
    if transfer is None:
        return None
    call, consumer, arg = transfer
    literal = ((address + 4) & ~3) + insn.operands[1][3]
    return {"function": owner, "load": site, "literal": hexva(literal), "string": target,
            "call": hexva(call), "consumer": hexva(consumer), "argument": arg}


def build(tree: Path, map_dir: Path, *, extended: bool = False) -> list[dict]:
    rel_path, expected_sha = FILES["libmpr"]
    data = (tree / rel_path).read_bytes()
    ledger = (map_dir / "tag-xrefs.jsonl").read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != expected_sha:
        raise SystemExit("The input is not the pinned ILCE-6400 updater libmpr.so")
    if hashlib.sha256(ledger).hexdigest() != XREF_SHA256:
        raise SystemExit("The input is not the pinned E2742 cross-reference ledger")
    entries = [json.loads(line) for line in ledger.splitlines()]
    if entries[0]["code_ref_columns"] != list(xref.CODE_REF_COLUMNS):
        raise SystemExit("Unexpected cross-reference columns")
    shard = json.loads((map_dir / "shards" / SHARD).read_bytes())
    tags = {entry["tag"] for entry in shard["tags"]}
    consumers = CONSUMERS
    evidence = EVIDENCE
    if extended:
        baseline = (map_dir / LEDGER).read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(baseline).hexdigest() != BASELINE_LEDGER_SHA256:
            raise SystemExit("The first diagnostic ledger differs from E9650")
        tags.difference_update(json.loads(record)["tag"] for record in baseline.splitlines()[1:])
        consumers = CONSUMERS | LINKED_CONSUMERS
        evidence = EXTENDED_EVIDENCE
    image = xref.Image(data)
    context = xref.build_context(image)
    decoder = xref.FlowDecoder(image)
    strings = xref.collect_tag_strings(data, image.sections)
    rows = []
    for entry in entries[1:]:
        tag = entry["tag"]
        if tag not in tags:
            continue
        for ref in entry.get("code_refs", []):
            if tag not in strings.suffix_tags(int(ref[4], 16)):
                raise SystemExit(f"Tag at {ref[4]} differs from the E2742 ledger")
            found = witness(decoder, context, ref, consumers, cross_calls=extended)
            if found is not None:
                rows.append({"tag": tag, **found})
                break
    header = {"schema": "libmpr-diagnostic-tag-consumers-v1", "evidence": evidence,
              "image_sha256": expected_sha, "xref_sha256": XREF_SHA256, "rows": len(rows)}
    return [header, *rows]


def replay(tree: Path) -> int:
    """Reach the first input-byte read with no serviced imports or synthetic returns."""
    rel_path, expected_sha = FILES["libmpr"]
    lib = abi.load_lib(tree / rel_path)
    if hashlib.sha256(lib.data).hexdigest() != expected_sha:
        raise SystemExit("The input is not the pinned ILCE-6400 updater libmpr.so")
    for entry, arg in CONSUMERS.items():
        stop, byte_reg, pointer_reg, advance = {
            0x33FC0C: (0x33FBEA, 0, 5, 0),
            0x339C3C: (0x339A70, 0, 4, 0),
        }.get(entry, (0x7CBF52, 4, 5, 1))
        for value in (0x41, 0x7A):
            machine = abi.Machine(lib)
            string = machine.put(bytes((value, 0)))
            obj = machine.alloc(20)
            if entry == 0x638324:
                machine.w32(machine.r32(0x638338), obj)
            if entry == 0x6CDA8C:
                obj = machine.r32(0x6CDA9C)
            machine.uc.mem_write(obj + 8, b"\x01")
            if entry in (0x33FC0C, 0x339C3C):
                flag_literal = 0x33F5B8 if entry == 0x33FC0C else 0x33988C
                machine.uc.mem_write(machine.r32(flag_literal), b"\x01")
            machine.add_internal_stop(stop, "first-byte-read")
            args = [obj, string] if arg == 1 else [string, 1]
            result = machine.call(entry, args, limit=128)
            if (result["stop"] != "internal-stop-stop:first-byte-read" or result["fault"]
                    or result["constructed"] or len(result["events"]) != 1
                    or machine.reg(byte_reg) != value or machine.reg(pointer_reg) != string + advance):
                raise SystemExit(f"Consumer replay failed at {entry:#x}: {result}")
    return 2 * len(CONSUMERS)


def replay_linked(tree: Path) -> int:
    """Run the format and logger wrappers with real linked providers and opt-in fixture data."""
    from tools.research import elf_linked_specs as linked
    from tools.research.libmpr_object_replay import ObjectMachine

    image = linked.LinkedImage(tree, linked.TARGETS["libmpr"], target_base=linked.RUN_BASE)
    linked.check_providers(image, MAP)
    base = image.target.base
    arena = 0x08100000
    obj = arena + 0x60
    ring = arena + 0x200
    shared = arena + 0x1000
    read_prefix = {0x3D8E58, 0x4B5D94, 0x4CEBEC, 0x874968}
    fixed_contexts = {0x611F34: 0x611F8C, 0x61236C: 0x6123C4,
                      0x61260C: 0x612664, 0x6CDD4C: 0x6CDD5C}
    context_slots = {0x6383E0: 0x6383F4, 0x8F8CB8: 0x8F8CCC}
    enable_literals = {0x39B3C8: 0x39B3E4, 0x39B3E8: 0x39B404, 0x39B408: 0x39B424,
                       0x39B428: 0x39B444, 0x6F248C: 0x6E2218, 0x714564: 0x714554,
                       0x8E0E08: 0x8E0E24}
    for entry in LINKED_CONSUMERS:
        for value in (0x41, 0x7A):
            machine = ObjectMachine(image)
            uc = machine.uc
            uc.mem_map(arena, 0x9000, machine.unicorn.UC_PROT_READ | machine.unicorn.UC_PROT_WRITE)
            string, prefix = arena + 0x40, arena + 0x50
            uc.mem_write(string, bytes((value, 0)))
            uc.mem_write(prefix, b"P\0")

            def word(va: int) -> int:
                return struct.unpack("<I", uc.mem_read(base + va, 4))[0]

            def setup(va: int, inputs: tuple, stack: tuple = ()) -> None:
                status = machine.run_profile(va, "args-zero", args=inputs, stack_args=stack)
                if status != "R":
                    raise SystemExit(f"Original diagnostic constructor stopped: {va:#x} {status}")

            setup(0x7CB0A4, (obj, prefix, 1))
            if entry in read_prefix or entry in fixed_contexts:
                setup(0x7CCF68, (ring, shared, shared + 4, shared + 0x10), (0x400,))
                setup(0x7CCF68, (ring + 0x10, shared + 8, shared + 12, shared + 0x410), (0x7BF0,))
                for slot, pointer in ((0xCEC3C4, shared), (0xCEC3C8, ring),
                                      (0xCEC3CC, ring + 0x10), (0xCEC910, 0xFFFFFFFF)):
                    uc.mem_write(base + slot, struct.pack("<I", pointer))
            if entry in fixed_contexts:
                uc.mem_write(word(fixed_contexts[entry]), bytes(uc.mem_read(obj, 12)))
            if entry in context_slots:
                uc.mem_write(word(context_slots[entry]), struct.pack("<I", obj))
            if entry in enable_literals:
                uc.mem_write(word(enable_literals[entry]), b"\x01")

            inputs = (string, 1, 0, 0)
            if entry in read_prefix:
                inputs = (obj, string, 0)
            if entry == 0x4E7700:
                inputs = (string, 0, 0, obj)
            if entry == 0x7871F2:
                uc.mem_write(obj + 4, bytes(4))
                inputs = (obj, string, 1)
            if entry == 0x714564:
                inputs = (1, 0, string, 0)

            stop, byte_reg, pointer_reg, advance = {
                0x6F248C: (0x6F2420, 0, 4, 0),
                0x714564: (0x714534, 0, 5, 0),
            }.get(entry, (0x7CBF52, 4, 5, 1))

            def reg(number: int) -> int:
                return uc.reg_read(getattr(machine.arm, f"UC_ARM_REG_R{number}"))

            def observe(cpu, _address, _size, _data) -> None:
                if reg(pointer_reg) == string + advance:
                    machine.stop_reason = "first-input-byte"
                    cpu.emu_stop()

            uc.hook_add(machine.unicorn.UC_HOOK_CODE, observe, begin=base + stop, end=base + stop)
            result = machine.run_profile(entry, "args-zero", args=inputs)
            if result != "first-input-byte" or reg(byte_reg) != value:
                raise SystemExit(f"Linked consumer replay stopped at {entry:#x}: {result}")
    return 2 * len(LINKED_CONSUMERS)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "verify", "replay"))
    parser.add_argument("--tree", type=Path, default=DEV)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--extended", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "replay":
        execute = replay_linked if args.extended else replay
        print(f"replay: {execute(args.tree)} original-code consumer boundary cases")
        return 0
    out = args.out or MAP / (EXTENDED_LEDGER if args.extended else LEDGER)
    rows = build(args.tree, MAP, extended=args.extended)
    output = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    if args.command == "build":
        out.write_text(output, encoding="utf-8")
    elif out.read_text(encoding="utf-8") != output:
        raise SystemExit(f"Reconstructed rows differ from {out}")
    print(f"{args.command}: {len(rows) - 1} diagnostic tag handoffs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
