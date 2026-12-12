#!/usr/bin/env python3
"""Verify E9823 M9R decompilation from original unwind and branch entry witnesses."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct

from tools.research import cpmap_shards
from tools.research import libmpr_m9r_pcode as bounded

EVIDENCE = "E9823"
MAP = bounded.MAP
LEDGER = "bounded-pcode-unwind-entries.jsonl"
LEDGER_SHA256 = "b2ec1ebc287af395fbe8a8cec26c0fc43f2a61c8f280a72bb6bd772f63d754bd"
CFG_SHA256 = "7e538c7942b47f8d4362cb6fcc4a5343b51227416e9ee4722da0de3fb97d0d61"
PCODE_SHA256 = "ccfb580b2c236636c19efab7dc2afea7fc5064a6c202382a79d31a05efe916be"
PRIOR_LOCATED = 6557


def unwind_prefix(data: bytes, sp: int, frame: dict[int, int], memory: dict[int, int]) -> list[int] | None:
    """Undo the supported integer stack operations and match each restored slot."""
    seen = set()
    vsp = sp
    pos = 0
    while pos < len(data):
        op = data[pos]
        pos += 1
        restored = []
        if op == 0xB0:
            if vsp == 0 and 14 in seen and seen.intersection(range(4, 12)):
                return sorted(seen)
            return None
        if op < 0x40:
            vsp += (op + 1) * 4
        elif op < 0x80:
            vsp -= (op - 0x40 + 1) * 4
        elif 0x80 <= op < 0x90 and pos < len(data):
            mask = ((op & 15) << 8) | data[pos]
            pos += 1
            if mask & 0xB00 or not mask:
                return None
            restored = [4 + index for index in range(12) if mask >> index & 1]
        elif 0x90 <= op < 0xA0:
            if op - 0x90 not in frame:
                return None
            vsp = frame[op - 0x90]
        elif 0xA0 <= op < 0xB0:
            restored = list(range(4, 5 + (op & 7)))
            if op & 8:
                restored.append(14)
        elif op == 0xB1 and pos < len(data):
            mask = data[pos]
            pos += 1
            if not 0 < mask < 16:
                return None
            restored = [index for index in range(4) if mask >> index & 1]
        else:
            return None
        for register in restored:
            if memory.get(vsp) != register:
                return None
            seen.add(register)
            vsp += 4
    return None


def check_prologue(image, va, end, md, data, arm, registers):
    """Track only an unconditional prefix with known stack effects."""
    code = image.read(va, min(40, end - va))
    sp, frame, slots = 0, {}, {}
    found = None
    changed = set()
    for ins in md.disasm(code, va, count=10):
        if ins.cc not in (arm.ARM_CC_AL, arm.ARM_CC_INVALID):
            break
        operands = ins.operands
        register_ids = [registers.index(op.reg) for op in operands
                        if op.type == arm.ARM_OP_REG and op.reg in registers]
        mnemonic = ins.mnemonic.split(".")[0]
        if mnemonic == "push":
            saved = register_ids
            if 15 in saved or 13 in saved or len(saved) != len(operands) or changed.intersection(saved):
                break
            sp -= 4 * len(saved)
            slots.update({sp + 4 * index: reg for index, reg in enumerate(saved)})
        elif mnemonic in ("add", "sub") and len(operands) in (2, 3) and operands[-1].type == arm.ARM_OP_IMM:
            if len(operands) == 3 and (operands[1].type != arm.ARM_OP_REG or operands[1].reg != arm.ARM_REG_SP):
                break
            if not register_ids or register_ids[0] not in (7, 11, 13):
                break
            change = operands[-1].imm * (1 if mnemonic == "add" else -1)
            register = register_ids[0]
            if register == 13:
                sp += change
            elif len(operands) == 3:
                frame[register] = sp + change
                changed.add(register)
            else:
                break
        elif mnemonic == "mov" and register_ids in ([7, 13], [11, 13]):
            register = register_ids[0]
            frame[register] = sp
            changed.add(register)
        elif mnemonic in ("mov", "movs", "movw", "movt", "ldr", "ldrb", "ldrh", "adr", "uxtb", "uxth"):
            if not register_ids or operands[0].type != arm.ARM_OP_REG or ins.writeback:
                break
            register = register_ids[0]
            if register in (13,15) or register in frame:
                break
            changed.add(register)
        else:
            break
        if restored := unwind_prefix(data, sp, frame, slots):
            length = ins.address + ins.size - va
            found = length, sp, restored, hashlib.sha256(code[:length]).hexdigest()
    return found


def prefix_edges(decoder, start, end):
    decoded=decoder.decode(start,end,True)
    arm=decoder.A
    todo=[start]
    visited={}
    covered={}
    while todo:
        pc=todo.pop()
        ins=decoded.insns.get(pc)
        if pc in visited or ins is None:
            continue
        visited[pc]=ins
        for half in range(pc,pc+ins.size,2):
            if half in covered:
                return []
            covered[half]=pc
        if ins.insn_id in (arm.ARM_INS_TBB,arm.ARM_INS_TBH):
            # An inferred table bound is insufficient to admit entry witnesses.
            if ins.cc not in (arm.ARM_CC_AL,arm.ARM_CC_INVALID):
                todo.append(pc+ins.size)
        elif ins.insn_id not in (arm.ARM_INS_UDF,arm.ARM_INS_BKPT,arm.ARM_INS_SVC,arm.ARM_INS_HVC,arm.ARM_INS_SMC):
            todo.extend(ins.succs)
    result=[]
    for ins in visited.values():
        if ins.insn_id not in (arm.ARM_INS_B,arm.ARM_INS_BL) or not ins.operands:
            continue
        tag, target=ins.operands[0][:2]
        if tag=='imm' and (ins.insn_id==arm.ARM_INS_BL or not start<=target<end):
            result.append((target,ins.addr,"call" if ins.insn_id==arm.ARM_INS_BL else "tail"))
    return result

def prel31(value: int, place: int) -> int:
    offset = value & 0x7FFFFFFF
    if offset & 0x40000000:
        offset -= 0x80000000
    return (place + offset) & 0xFFFFFFFF


def compact_unwind(image, word: int, place: int) -> tuple[bytes, int] | None:
    if word == 1:
        return None
    value, extab = word, 0
    section = image.sections.get(".ARM.extab")
    if not word & 0x80000000:
        extab = prel31(word, place)
        if section is None or not section.addr <= extab <= section.addr + section.size - 4:
            return None
        value, = struct.unpack("<I", image.read(extab, 4))
    packed = value.to_bytes(4, "big")
    if packed[0] == 0x80:
        return packed[1:] + b"\xb0", extab
    size = packed[1] * 4
    if packed[0] in (0x81, 0x82) and extab and extab + 4 + size <= section.addr + section.size:
        extra = (struct.iter_unpack("<I", image.read(extab + 4, size)) if size else ())
        return packed[2:] + b"".join(word.to_bytes(4, "big") for word, in extra) + b"\xb0", extab
    return None


def unwind_seeds(image, remaining: set[int]) -> dict[int, dict]:
    import capstone
    from capstone import arm as ar

    decoder = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    decoder.detail = True
    registers = [getattr(ar, f"ARM_REG_R{n}") for n in range(13)] + [ar.ARM_REG_SP, ar.ARM_REG_LR, ar.ARM_REG_PC]
    section = image.sections[".ARM.exidx"]
    words = struct.iter_unpack("<II", image.read(section.addr, section.size))
    prior = None
    matches = {}
    for index, (first, second) in enumerate(words):
        place = section.addr + index * 8
        address = prel31(first, place)
        if prior is not None:
            va, entry, unwind = prior
            if va in remaining and va % 4 == 2 and va < address:
                compact = compact_unwind(image, unwind, entry + 4)
                if compact is not None:
                    program, extab = compact
                    frame = check_prologue(image, va, address, decoder, program, ar, registers)
                    if frame is not None:
                        matches[va] = {"va": va, "entry": entry, "unwind": unwind, "extab": extab,
                                       "frame": frame, "alignment": va % 4}
        prior = address, place, second
    return matches


def branch_waves(decoder, index, admitted: set[int], starts: set[int]) -> dict[int, tuple[int, int, str, int]]:
    found = {}
    level = 0
    while starts:
        level += 1
        following = {}
        for caller in sorted(starts):
            if len(decoder._cache) > 1024:
                decoder._cache.clear()
            for target, pc, kind in prefix_edges(decoder, caller, caller + index.extent(caller)):
                if target not in admitted and target in index.rows:
                    following.setdefault(target, (caller, pc, kind, level))
        found.update(following)
        admitted.update(following)
        starts = set(following)
    return found


def remaining_rows(map_dir: Path, historical: list[list]) -> set[str]:
    from tools.research import libmpr_m9r_contracts as proofs

    grades = proofs.original_grades(map_dir, historical)
    remaining = {address for address, prior in grades.items() if prior == "L"}
    ledger = map_dir / proofs.LEDGER
    if ledger.exists():
        remaining.difference_update(f"{row['va']:#010x}" for row in proofs.read_proofs(ledger, grades))
    return remaining


def census(tree: Path, database: Path, out: Path) -> Counter:
    from tools.research import elf_leaf_specs as specs
    from tools.research import elf_linked_specs as linked
    from tools.research import elf_tag_xrefs as xref
    from tools.research import libmpr_object_replay as history
    from tools.research import libmpr_tail_witnesses as tails

    image = linked.LinkedImage(tree, linked.TARGETS["libmpr"])
    raw = image.target.data
    library = specs.LIBRARIES["libmpr"]
    index = specs.RowIndex(library, raw, database)
    _, historical = history.read_ledger(MAP)
    remaining = {int(address, 16) for address in remaining_rows(MAP, historical)}
    decoder = xref.FlowDecoder(xref.Image(raw))
    seeds = unwind_seeds(decoder.image, remaining)
    maps = linked._witness_maps(library, image, index, database, 6)
    branch_witnesses, _ = tails.witness_closure(tree, database, 6, maps=maps)
    witnesses = set(branch_witnesses) | set(maps[0]) | set(maps[1])
    known = {int(address, 16) for address, *_ in historical if int(address, 16) in witnesses}
    known.update(va for va, entry in index.entries.items() if entry.thumb and entry.size)
    known.update(int(row["va"], 16) for row in specs.internal_rows_of(MAP))
    known.intersection_update(index.rows)
    older = branch_waves(decoder, index, known, set(known))
    known.update(seeds)
    discovered = branch_waves(decoder, index, known, set(seeds))
    counts = Counter()
    candidates = set(seeds) | remaining.intersection(older) | remaining.intersection(discovered)
    with out.open("x", encoding="utf-8", newline="\n") as stream:
        for address in sorted(candidates):
            size = index.extent(address)
            try:
                row = linked.decode_row(image, address, address + size)
            except linked.leaf.Reject as error:
                counts[error.reason] += 1
                continue
            if address in seeds:
                kind, witness = "ehabi-halfword", seeds[address]
            elif address in older:
                kind, witness = "prefix-existing-root", older[address]
            else:
                kind, witness = "prefix-ehabi-root", discovered[address]
            body = b"".join(image.read(pc, width) for pc, width in sorted(row["insns"].items()))
            row.update(va=address, size=size, witness=[kind, witness], body_sha256=bounded.sha256(body))
            stream.write(bounded.line(row))
            counts[kind] += 1
    if bounded.sha256(bounded.read_lf(out)) != CFG_SHA256:
        raise ValueError(f"Original EHABI and branch CFG census differs: {dict(counts)}")
    return counts

def ledger_text(cfg: Path, receipts: Path) -> str:
    if bounded.sha256(bounded.read_lf(receipts)) != PCODE_SHA256:
        raise ValueError("The original Ghidra unwind-entry receipts differ")
    outcomes, rows = bounded.records(cfg, receipts, CFG_SHA256)
    header = {"evidence": EVIDENCE, "schema": "libmpr-bounded-pcode-unwind-entries-v1",
              "image_sha256": bounded.IMAGE_SHA256, "cfg_sha256": CFG_SHA256,
              "pcode_sha256": PCODE_SHA256, "rows": len(rows), "verdicts": dict(outcomes)}
    return bounded.line(header) + "".join(map(bounded.line, rows))


def graded_addresses(map_dir: Path, historical: list[list]) -> set[str]:
    path = map_dir / LEDGER
    if not path.exists():
        return set()
    raw = bounded.read_lf(path)
    if bounded.sha256(raw) != LEDGER_SHA256:
        raise ValueError("Incorrect E9823 unwind-entry ledger")
    header, *rows = [json.loads(line) for line in raw.splitlines()]
    addresses = [row[0] for row in rows]
    if (header["evidence"] != EVIDENCE or header["image_sha256"] != bounded.IMAGE_SHA256
            or header["pcode_sha256"] != PCODE_SHA256 or header["cfg_sha256"] != CFG_SHA256
            or addresses != sorted(set(addresses)) or header["rows"] != len(addresses)
            or not remaining_rows(map_dir, historical).issuperset(addresses)):
        raise ValueError("Invalid E9823 source or continuation grade membership")
    return set(addresses)


def apply(map_dir: Path = MAP) -> int:
    from tools.research import libmpr_m9r_entry_chains as entry_chains
    from tools.research import libmpr_m9r_arm_mode as arm_mode
    from tools.research import libmpr_m9r_guarded_tables as guarded_tables
    from tools.research import libmpr_m9r_vtable_entries as vtable_entries
    from tools.research import libmpr_object_replay as history

    _, historical = history.read_ledger(map_dir)
    located = remaining_rows(map_dir, historical)
    added = graded_addresses(map_dir, historical)
    chains = entry_chains.graded_addresses(map_dir, historical)
    alternate_mode = arm_mode.graded_addresses(map_dir, historical)
    tables = guarded_tables.graded_addresses(map_dir, historical)
    typed = vtable_entries.graded_addresses(map_dir, historical)
    if len(located) != PRIOR_LOCATED:
        raise ValueError("Unexpected E9823 pre-promotion baseline")
    path = map_dir / "shards" / bounded.SHARD
    shard = json.loads(path.read_bytes())
    counts = shard["functions"]
    if history.has_current_m9r_amendment(map_dir, historical, counts):
        return 0
    after_unwind = len(located) - len(added)
    verified = {after_unwind, after_unwind - len(chains), after_unwind - len(chains | alternate_mode),
                after_unwind - len(chains | alternate_mode | tables),
                after_unwind - len(chains | alternate_mode | tables | typed)}
    if not counts["unmapped"] and counts["located"] in verified:
        return 0
    if counts["unmapped"] or counts["located"] != len(located):
        raise ValueError("Unexpected M9R pre-promotion grade")
    counts["located"] -= len(added)
    counts["decompiled"] += len(added)
    cpmap_shards.atomic_write(path, json.dumps(shard, indent=2) + "\n")
    return len(added)


def main(argv: list[str] | None = None) -> int:
    from tools.research import libmpr_m9r_pcode_continuation as continuation

    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    scan = commands.add_parser("census")
    scan.add_argument("--tree", type=Path, default=continuation.DEV)
    scan.add_argument("--db", type=Path, required=True)
    scan.add_argument("--out", type=Path, required=True)
    verify = commands.add_parser("verify")
    verify.add_argument("--cfg", type=Path, required=True)
    verify.add_argument("--pcode", type=Path, required=True)
    commands.add_parser("apply")
    args = parser.parse_args(argv)
    if args.command == "census":
        print(dict(census(args.tree, args.db, args.out)))
    elif args.command == "apply":
        print(f"M9R functions advanced to DECOMPILED: {apply()}")
    else:
        text = ledger_text(args.cfg, args.pcode)
        if bounded.sha256(text.encode()) != LEDGER_SHA256 or text.encode() != bounded.read_lf(MAP / LEDGER):
            raise ValueError("Original E9823 decompilation ledger differs")
        print(f"Verified {json.loads(text.splitlines()[0])['rows']} unwind-entry decompilations")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
