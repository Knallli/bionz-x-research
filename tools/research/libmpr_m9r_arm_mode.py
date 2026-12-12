"""Verify E9828 Thumb entry witnesses by bounded A32 exclusion and original unwind frames."""
from __future__ import annotations

import argparse
from collections import Counter
from functools import lru_cache
import json
from pathlib import Path
import struct

from tools.research import cpmap_shards
from tools.research import elf_leaf_specs as specs
from tools.research import elf_linked_specs as linked
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_m9r_entry_chains as chains
from tools.research import libmpr_m9r_pcode as bounded
from tools.research import libmpr_m9r_unwind_entries as unwind
from tools.research import libmpr_object_replay as history
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9828"
SCHEMA = "libmpr-m9r-arm-mode-control-v1"
LEDGER = bounded.MAP / "bounded-pcode-arm-mode-control.jsonl"
CFG_SHA256 = "a51bdd877eb2b354755c1d2ccf7caaae7846d36250df1ec00493be8c42d205a5"
PCODE_SHA256 = "b45639b44f69cb16aa72ddae44208ff78c389e9b65ea17fac6ef6b30bdfb0680"
LEDGER_SHA256 = "d883853faab48bdee990a1c9d69f416cf84b3eeb526a6e60f925907adee829ec"
MAX_A32_WORDS = 12


def condition_passes(condition: int, flags: int) -> bool:
    negative, zero, carry, overflow = (bool(flags & mask) for mask in (8, 4, 2, 1))
    return (zero, not zero, carry, not carry, negative, not negative, overflow, not overflow,
            carry and not zero, not carry or zero, negative == overflow, negative != overflow,
            not zero and negative == overflow, zero or negative != overflow, True, True)[condition]


class ArmPrefix:
    """Use only fallthrough with known unchanged condition flags before a refused A32 word."""

    def __init__(self, image: xref.Image) -> None:
        import capstone
        from capstone import arm as encodings
        import unicorn
        from unicorn import arm_const

        self.image = image
        self.encodings = encodings
        self.unicorn = unicorn
        self.arm = arm_const
        self.decoder = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_ARM)
        self.decoder.detail = True
        self.integer_ops = frozenset(getattr(encodings, "ARM_INS_" + name) for name in (
            "AND", "EOR", "ORR", "BIC", "ADD", "SUB", "RSB", "ADC", "SBC", "RSC", "MOV", "MVN",
            "MOVT", "MOVW", "ASR", "LSL", "LSR", "ROR", "UXTB", "UXTH", "SXTB", "SXTH", "NOP",
        ))
        self.forbidden_regs = {encodings.ARM_REG_PC, encodings.ARM_REG_CPSR, encodings.ARM_REG_SPSR}
        self.cpu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_ARM)
        self.cpu.ctl_set_cpu_model(arm_const.UC_CPU_ARM_CORTEX_A9)
        text = image.sections[".text"]
        first = text.addr & ~0xFFF
        limit = (text.addr + text.size + 0xFFF) & ~0xFFF
        self.cpu.mem_map(first, limit - first, unicorn.UC_PROT_READ | unicorn.UC_PROT_EXEC)
        self.cpu.mem_write(text.addr, image.read(text.addr, text.size))

    @lru_cache(maxsize=16384)
    def classify(self, pc: int) -> tuple[int, str]:
        raw = self.image.read(pc, 4)
        condition = raw[3] >> 4
        insn = next(self.decoder.disasm(raw, pc, count=1), None)
        if insn is None:
            return condition, "invalid"
        arm = self.encodings
        if (insn.id in self.integer_ops and not insn.update_flags and not insn.writeback
                and all(operand.type in (arm.ARM_OP_IMM, arm.ARM_OP_REG)
                        and (operand.type != arm.ARM_OP_REG or operand.reg not in self.forbidden_regs)
                        for operand in insn.operands)):
            return condition, "integer"
        return condition, "boundary"

    @lru_cache(maxsize=16384)
    def refuses(self, pc: int, flags: int) -> bool:
        self.cpu.reg_write(self.arm.UC_ARM_REG_CPSR, 0x10 | (flags << 28))
        try:
            self.cpu.emu_start(pc, pc + 4, count=1)
        except self.unicorn.UcError as error:
            return error.errno == self.unicorn.UC_ERR_INSN_INVALID and self.cpu.reg_read(self.arm.UC_ARM_REG_PC) == pc
        return False

    def first_invalid(self, va: int, end: int, flags: int) -> int | None:
        for pc in range(va, min(end - 3, va + 4 * MAX_A32_WORDS), 4):
            condition, kind = self.classify(pc)
            if not condition_passes(condition, flags):
                continue
            if kind == "invalid":
                return pc if self.refuses(pc, flags) else None
            if kind != "integer":
                break
        return None


def thumb_frames(image: xref.Image, remaining: set[int]):
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    from capstone import arm

    decoder = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    decoder.detail = True
    registers = [getattr(arm, f"ARM_REG_R{number}") for number in range(13)]
    registers.extend((arm.ARM_REG_SP, arm.ARM_REG_LR, arm.ARM_REG_PC))
    exidx = image.sections[".ARM.exidx"]
    raw = struct.iter_unpack("<II", image.read(exidx.addr, exidx.size))
    entries = [(unwind.prel31(offset, exidx.addr + number * 8), exidx.addr + number * 8, word)
               for number, (offset, word) in enumerate(raw)]
    for (va, entry, word), (end, _, _) in zip(entries, entries[1:]):
        if va % 4 or va not in remaining or va >= end:
            continue
        compact = unwind.compact_unwind(image, word, entry + 4)
        if compact is None:
            continue
        program, extab = compact
        frame = unwind.check_prologue(image, va, end, decoder, program, arm, registers)
        if frame is not None:
            yield va, {"va": va, "thumb_frame": frame, "entry": entry, "extab": extab}


def ownership_refusals(path: Path) -> set[int]:
    receipt = bounded.read_lf(path)
    if bounded.sha256(receipt) != chains.OWNERSHIP_SHA256:
        raise ValueError("The E9827 indexed ownership exclusions differ")
    return {json.loads(line)["va"] for line in receipt.splitlines()}


def census(tree: Path, database: Path, ownership: Path, out: Path) -> dict:
    _, historical = history.read_ledger(bounded.MAP)
    population = {int(address, 16) for address in chains.remaining_rows(bounded.MAP, historical)}
    already = {int(address, 16) for address in chains.recorded_addresses(bounded.MAP, historical)}
    conflicts = ownership_refusals(ownership)
    image = linked.LinkedImage(tree, linked.TARGETS["libmpr"])
    if image.target.sha256 != chains.LIBRARY.image_sha256:
        raise ValueError("The pinned original libmpr image differs")
    index = specs.RowIndex(chains.LIBRARY, image.target.data, database)
    original = xref.Image(image.target.data)
    a32 = ArmPrefix(original)
    counts = Counter()
    with out.open("x", encoding="utf-8", newline="\n") as stream:
        for va, witness in thumb_frames(original, population):
            counts["thumb_frame_matches"] += 1
            end = va + index.extent(va)
            stops = [a32.first_invalid(va, end, flags) for flags in range(16)]
            if not all(pc is not None for pc in stops):
                continue
            counts["all_a32_flags_refused"] += 1
            if va in already:
                counts["already_decompiled"] += 1
                continue
            if va in conflicts:
                counts["conflicting_ownership"] += 1
                continue
            try:
                row = linked.decode_row(image, va, end)
            except linked.leaf.Reject as error:
                counts[error.reason] += 1
                continue
            body = b"".join(image.read(pc, width) for pc, width in sorted(row["insns"].items()))
            witness["arm_first_invalid"] = stops
            row.update(va=va, size=end - va, witness=["ehabi-a32-prefix-control", witness],
                       body_sha256=bounded.sha256(body))
            stream.write(bounded.line(row))
            counts["bounded"] += 1
    if bounded.sha256(bounded.read_lf(out)) != CFG_SHA256:
        raise ValueError("The original alternate-mode and Thumb CFG census differs")
    return dict(counts)


def remaining_rows(map_dir: Path, historical: list[list]) -> set[str]:
    return chains.remaining_rows(map_dir, historical) - chains.graded_addresses(map_dir, historical)


def recorded_addresses(map_dir: Path, historical: list[list]) -> set[str]:
    path = map_dir / LEDGER.name
    if not path.exists():
        return set()
    raw = bounded.read_lf(path)
    if bounded.sha256(raw) != LEDGER_SHA256:
        raise ValueError("The original alternate-mode proof ledger differs")
    header, *rows = [json.loads(line) for line in raw.splitlines()]
    addresses = [row[0] for row in rows]
    if (header["evidence"] != EVIDENCE or header["schema"] != SCHEMA
            or header["image_sha256"] != chains.LIBRARY.image_sha256
            or header["cfg_sha256"] != CFG_SHA256 or header["pcode_sha256"] != PCODE_SHA256
            or header["rows"] != len(addresses)
            or addresses != sorted(set(addresses)) or not (chains.remaining_rows(map_dir, historical)
                    - chains.recorded_addresses(map_dir, historical)).issuperset(addresses)):
        raise ValueError("Invalid E9828 original grade membership")
    return set(addresses)


def graded_addresses(map_dir: Path, historical: list[list]) -> set[str]:
    from tools.research import libmpr_m9r_guarded_tables as guarded_tables
    from tools.research import libmpr_m9r_vtable_entries as vtable_entries

    addresses = recorded_addresses(map_dir, historical)
    withdrawn = guarded_tables.withdrawn_addresses(map_dir, EVIDENCE)
    if not withdrawn <= addresses:
        raise ValueError("The E9833 withdrawal is outside the original ARM-control cohort")
    return addresses - withdrawn


def apply(map_dir: Path = bounded.MAP) -> int:
    from tools.research import libmpr_m9r_guarded_tables as guarded_tables
    from tools.research import libmpr_m9r_vtable_entries as vtable_entries

    _, historical = history.read_ledger(map_dir)
    before = len(remaining_rows(map_dir, historical))
    moved = len(graded_addresses(map_dir, historical))
    tables = len(guarded_tables.graded_addresses(map_dir, historical))
    typed = len(vtable_entries.graded_addresses(map_dir, historical))
    path = map_dir / "shards" / bounded.SHARD
    shard = json.loads(path.read_bytes())
    functions = shard["functions"]
    if history.has_current_m9r_amendment(map_dir, historical, functions):
        return 0
    if not functions["unmapped"] and functions["located"] in (before - moved, before - moved - tables,
                                                               before - moved - tables - typed):
        return 0
    if functions["unmapped"] or functions["located"] != before:
        raise ValueError("The M9R pre-promotion grades differ from the E9828 census")
    functions["located"] -= moved
    functions["decompiled"] += moved
    cpmap_shards.atomic_write(path, json.dumps(shard, indent=2) + "\n")
    return moved


def ledger_text(cfg: Path, pcode: Path) -> bytes:
    if bounded.sha256(bounded.read_lf(pcode)) != PCODE_SHA256:
        raise ValueError("The original alternate-mode Ghidra receipt differs")
    outcomes, rows = bounded.records(cfg, pcode, CFG_SHA256)
    header = {"evidence": EVIDENCE, "schema": SCHEMA, "image_sha256": chains.LIBRARY.image_sha256,
              "cfg_sha256": CFG_SHA256, "pcode_sha256": PCODE_SHA256,
              "rows": len(rows), "verdicts": dict(outcomes)}
    return (bounded.line(header) + "".join(map(bounded.line, rows))).encode("utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    scan = sub.add_parser("census")
    scan.add_argument("--tree", type=Path, default=scope.DEV)
    scan.add_argument("--db", type=Path, default=chains.DATABASE)
    scan.add_argument("--ownership", type=Path, required=True)
    scan.add_argument("--out", type=Path, required=True)
    for action in ("record", "verify"):
        child = sub.add_parser(action)
        child.add_argument("--cfg", type=Path, required=True)
        child.add_argument("--pcode", type=Path, required=True)
        child.add_argument("--ledger", type=Path, default=LEDGER)
    sub.add_parser("apply")
    args = parser.parse_args(argv)
    if args.command == "census":
        print(json.dumps(census(args.tree, args.db, args.ownership, args.out), sort_keys=True))
    elif args.command == "apply":
        print(f"{EVIDENCE}: {apply()} additional rows advanced to DECOMPILED")
    else:
        generated = ledger_text(args.cfg, args.pcode)
        digest = bounded.sha256(generated)
        if args.command == "verify":
            if digest != LEDGER_SHA256 or bounded.read_lf(args.ledger) != generated:
                raise ValueError("The original alternate-mode decompilation records differ")
        else:
            with args.ledger.open("xb") as stream:
                stream.write(generated)
        print(f"{EVIDENCE}: verified original alternate-mode decompilations, sha256 {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
