"""Verify M9R Thumb entry witnesses through original non-indexed direct branch targets."""
from __future__ import annotations

import argparse
from bisect import bisect_right
from collections import Counter
import json
from pathlib import Path
import struct
import sys

from tools.research import elf_leaf_specs as specs
from tools.research import elf_linked_specs as linked
from tools.research import elf_tag_xrefs as xref
from tools.research.cpmap_shards import atomic_write
from tools.research import libmpr_m9r_pcode as bounded
from tools.research import libmpr_m9r_unwind_entries as unwind
from tools.research import libmpr_object_replay as history
from tools.research import libmpr_process_scope as scope
from tools.research import libmpr_tail_witnesses as tails

EVIDENCE = "E9827"
SCHEMA = "libmpr-m9r-entry-chains-v1"
LEDGER = bounded.MAP / "bounded-pcode-entry-chains.jsonl"
LEDGER_SHA256 = "043705bdf28a9bc3dec7c61d39cef0ed792160be4df9fe6c186076573ec252da"
CFG_SHA256 = "8af91f96007d81a60012f3f779ab226919071a16fbc9cdbcae85059ed820fcb2"
CHAIN_SHA256 = "69416c5f1ed33cbf1821e52118dc6320a2d7d9b3be77036e7ae850f5565e80b4"
PCODE_SHA256 = "1df393258bf1ac25de1506411f76be5db8320d513888b00152857f07f7364fec"
OWNERSHIP_SHA256 = "8a2ee808986ba5f1860172f41d9972e79a02dd36262c0b6d7713b81082a37bf0"
DATABASE = scope.ROOT / "artifacts/analysis/libmpr-map/libmpr_map.sqlite"
LIBRARY = specs.LIBRARIES["libmpr"]


def signed(value: int, bits: int) -> int:
    top = 1 << (bits - 1)
    return (value ^ top) - top


def decode_transfer(original: xref.Image, pc: int, width: int) -> tuple[str, int] | None:
    """Decode original Thumb immediate B and BL using their encoded halfwords."""
    words = struct.unpack(f"<{width // 2}H", original.read(pc, width))
    first = words[0]
    if width == 2:
        if first & 0xF800 == 0xE000:
            return "tail", pc + 4 + signed((first & 0x7FF) << 1, 12)
        if first & 0xF000 == 0xD000 and first & 0xF00 < 0xE00:
            return "tail", pc + 4 + signed((first & 0xFF) << 1, 9)
        return None
    if first & 0xF800 != 0xF000:
        return None
    second = words[1]
    form = second & 0xD000
    sign = (first >> 10) & 1
    j1 = (second >> 13) & 1
    j2 = (second >> 11) & 1
    if form == 0x8000 and first & 0x3C0 < 0x380:
        displacement = (sign << 20) | (j2 << 19) | (j1 << 18) | ((first & 0x3F) << 12)
        displacement |= (second & 0x7FF) << 1
        return "tail", pc + 4 + signed(displacement, 21)
    if form in (0x9000, 0xD000):
        i1, i2 = 1 ^ (j1 ^ sign), 1 ^ (j2 ^ sign)
        displacement = (sign << 24) | (i1 << 23) | (i2 << 22) | ((first & 0x3FF) << 12)
        displacement |= (second & 0x7FF) << 1
        return ("call" if form == 0xD000 else "tail"), pc + 4 + signed(displacement, 25)
    return None


def source_edges(decoder: xref.FlowDecoder, start: int, end: int) -> list[tuple[int, int, str]]:
    """Follow only independent, bounded direct flow from an already witnessed entry."""
    flow = decoder.decode(start, end, True)
    arm = decoder.A
    todo = [start]
    visited = set()
    occupied = set()
    edges = []
    while todo:
        pc = todo.pop()
        ins = flow.insns.get(pc)
        if pc in visited or ins is None:
            continue
        visited.add(pc)
        halfwords = set(range(pc, pc + ins.size, 2))
        if occupied.intersection(halfwords):
            return []
        occupied.update(halfwords)
        if ins.insn_id in (arm.ARM_INS_TBB, arm.ARM_INS_TBH):
            if ins.cc not in (arm.ARM_CC_AL, arm.ARM_CC_INVALID):
                todo.append(pc + ins.size)
            continue
        if ins.insn_id in (arm.ARM_INS_UDF, arm.ARM_INS_BKPT, arm.ARM_INS_SVC, arm.ARM_INS_HVC, arm.ARM_INS_SMC):
            continue
        todo.extend(ins.succs)
        if ins.insn_id not in (arm.ARM_INS_BL, arm.ARM_INS_B) or not ins.operands:
            continue
        tag, target = ins.operands[0][:2]
        if tag != "imm":
            continue
        kind = "call" if ins.insn_id == arm.ARM_INS_BL else "tail"
        if decode_transfer(decoder.image, pc, ins.size) != (kind, target):
            raise ValueError(f"{pc:#x}: raw original branch and Capstone do not agree")
        if kind == "call" or not start <= target < end:
            edges.append((target, pc, kind))
    return sorted(edges)


def image_roots(image: linked.LinkedImage, index: specs.RowIndex, tree: Path,
                database: Path, prior: list[list], jobs: int) -> dict[int, list]:
    original = xref.Image(image.target.data)
    maps = linked._witness_maps(LIBRARY, image, index, database, jobs)
    proved, _ = tails.witness_closure(tree, database, jobs, maps=maps)
    witness = {va: tails.witness_text(item) for va, item in proved.items()} | maps[1] | maps[0]
    historical = {int(row[0], 16) for row in prior}
    roots = {va: ["established", proof] for va, proof in witness.items() if va in historical}
    roots.update({va: ["export", entry.size] for va, entry in index.entries.items() if entry.thumb and entry.size})
    roots.update({int(row["va"], 16): ["internal-leaf", row["entry_witness"]]
                  for row in specs.internal_rows_of(bounded.MAP)})
    roots.update({int(va, 16): ["E9823", va] for va in unwind.graded_addresses(bounded.MAP, prior)})
    for name in (".init_array", ".fini_array"):
        section = original.sections[name]
        for offset in range(0, section.size, 4):
            cell = section.addr + offset
            result = original.relocated_value(cell)
            if result is None or result[0] != "rel_relative" or result[1] & 1 == 0:
                raise ValueError(f"{name} has a missing original Thumb relocation at {cell:#x}")
            roots[result[1] & ~1] = [name, cell]
    return {va: proof for va, proof in roots.items() if index.text_low <= va < index.text_high}


def closure(decoder: xref.FlowDecoder, index: specs.RowIndex, roots: dict[int, list],
            remaining: set[int], final_bounds: list[int] | None = None) -> dict[int, list]:
    known = dict(roots)
    pending = set(roots)
    phase = "fixed" if final_bounds is not None else "discover"
    final_starts = set(final_bounds or ())
    wave = 0
    while pending:
        wave += 1
        boundary = final_bounds or sorted({*index.starts, *known, index.text_high})
        incoming = {}
        for start in sorted(pending):
            if len(decoder._cache) > 1024:
                decoder._cache.clear()
            end = boundary[bisect_right(boundary, start)]
            for dest, site, kind in source_edges(decoder, start, end):
                if not index.text_low <= dest < index.text_high or dest & 1 or dest in known:
                    continue
                if final_bounds is not None and dest not in final_starts:
                    continue
                incoming.setdefault(dest, [kind, start, site])
        known.update(incoming)
        print(f"{phase} {wave}: {len(pending)} sources, {len(incoming)} targets, "
              f"{len(remaining.intersection(incoming))} new remaining rows", file=sys.stderr, flush=True)
        pending = set(incoming)
    return known


def remaining_rows(map_dir: Path, historical: list[list]) -> set[str]:
    return unwind.remaining_rows(map_dir, historical) - unwind.graded_addresses(map_dir, historical)


def recorded_addresses(map_dir: Path, historical: list[list]) -> set[str]:
    ledger = map_dir / LEDGER.name
    if not ledger.exists():
        return set()
    raw = bounded.read_lf(ledger)
    if bounded.sha256(raw) != LEDGER_SHA256:
        raise ValueError("Unexpected E9827 decompilation ledger")
    header, *rows = map(json.loads, raw.splitlines())
    addresses = [row[0] for row in rows]
    if (header["evidence"] != EVIDENCE or header["schema"] != SCHEMA
            or header["image_sha256"] != LIBRARY.image_sha256 or header["rows"] != 964
            or len(addresses) != header["rows"] or addresses != sorted(set(addresses))
            or not remaining_rows(map_dir, historical).issuperset(addresses)):
        raise ValueError("Invalid E9827 decompilation grade membership")
    return set(addresses)


def graded_addresses(map_dir: Path, historical: list[list]) -> set[str]:
    from tools.research import libmpr_m9r_guarded_tables as guarded_tables

    addresses = recorded_addresses(map_dir, historical)
    from tools.research import libmpr_m9r_vtable_entries as vtable_entries

    withdrawn = (guarded_tables.withdrawn_addresses(map_dir, EVIDENCE)
                 | vtable_entries.withdrawn_addresses(map_dir, EVIDENCE))
    if not withdrawn <= addresses:
        raise ValueError("The E9833 withdrawal is outside the original direct-chain cohort")
    return addresses - withdrawn


def population(map_dir: Path = bounded.MAP) -> set[int]:
    _, historical = history.read_ledger(map_dir)
    return {int(address, 16) for address in remaining_rows(map_dir, historical)}


def apply(map_dir: Path = bounded.MAP) -> int:
    from tools.research import libmpr_m9r_arm_mode as arm_mode
    from tools.research import libmpr_m9r_guarded_tables as guarded_tables
    from tools.research import libmpr_m9r_vtable_entries as vtable_entries

    _, historical = history.read_ledger(map_dir)
    before = len(remaining_rows(map_dir, historical))
    moved = len(graded_addresses(map_dir, historical))
    later = len(arm_mode.graded_addresses(map_dir, historical))
    tables = len(guarded_tables.graded_addresses(map_dir, historical))
    typed = len(vtable_entries.graded_addresses(map_dir, historical))
    path = map_dir / "shards" / bounded.SHARD
    shard = json.loads(path.read_bytes())
    functions = shard["functions"]
    if history.has_current_m9r_amendment(map_dir, historical, functions):
        return 0
    if not functions["unmapped"] and functions["located"] in (before - moved, before - moved - later,
                                                               before - moved - later - tables,
                                                               before - moved - later - tables - typed):
        return 0
    if functions["unmapped"] or functions["located"] != before:
        raise ValueError("The M9R pre-promotion grades differ from the E9827 census")
    functions["located"] -= moved
    functions["decompiled"] += moved
    atomic_write(path, json.dumps(shard, indent=2) + "\n")
    return moved


def census(tree: Path, database: Path, cfg: Path, chain: Path, jobs: int,
           ownership: Path | None = None) -> dict:
    if cfg.exists() or chain.exists() or (ownership is not None and ownership.exists()):
        raise ValueError("Choose new output paths for the original CFG and ancestry receipts")
    _, prior = history.read_ledger(bounded.MAP)
    remaining = {int(address, 16) for address in remaining_rows(bounded.MAP, prior)}
    image = linked.LinkedImage(tree, linked.TARGETS["libmpr"])
    if image.target.sha256 != LIBRARY.image_sha256:
        raise ValueError("The libmpr linked target has the wrong identity")
    index = specs.RowIndex(LIBRARY, image.target.data, database)
    original = xref.Image(image.target.data)
    decoder = xref.FlowDecoder(original)
    roots = image_roots(image, index, tree, database, prior, jobs)
    discovered = closure(decoder, index, roots, remaining)
    partition = sorted({*index.starts, *discovered, index.text_high})
    proven = closure(decoder, index, roots, remaining, partition)
    counts = Counter({"root": len(roots), "remaining": len(remaining), "all-witnessed": len(proven),
                      "remaining-independent": len(remaining.intersection(proven)),
                      "remaining-original-roots": len(remaining.intersection(roots)),
                      "remaining-new-direct": len(remaining.intersection(proven).difference(roots))})
    witness_lines = []
    ownership_refusals = []
    with cfg.open("x", encoding="utf-8", newline="\n") as stream:
        for va in sorted(remaining.intersection(proven)):
            # Exclude original indexed roots whose grade proof has already been attempted.
            if roots.get(va, [None])[0] not in (None, ".init_array", ".fini_array"):
                continue
            ancestry = []
            at = va
            while at not in roots:
                kind, source, site = proven[at]
                ancestry.append([at, kind, source, site])
                at = source
            ancestry.append([at, *roots[at]])
            ancestry.reverse()
            extent = index.extent(va)
            interior = partition[bisect_right(partition, va)]
            if extent != interior - va:
                if interior in index.rows or interior not in proven:
                    raise ValueError(f"{va:#x}: the refused extent lacks a verified interior entry")
                ownership_refusals.append({"va": va, "end": va + extent,
                                           "interior_entry": interior, "proof": proven[interior]})
                counts["candidate-containing-intermediate-entry"] += 1
                continue
            try:
                row = linked.decode_row(image, va, va + extent)
            except linked.leaf.Reject as reject:
                counts[reject.reason] += 1
                continue
            body = b"".join(original.read(pc, length) for pc, length in sorted(row["insns"].items()))
            intermediate = sum(address not in index.rows for address, *_ in ancestry[:-1])
            row.update(va=va, size=extent, witness=ancestry, body_sha256=bounded.sha256(body))
            stream.write(bounded.line(row))
            counts["candidate-decoded-via-intermediate" if intermediate else "candidate-decoded-direct-only"] += 1
            witness_lines.append({"va": va, "intermediate": intermediate, "chain": ancestry})
    with chain.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(bounded.line({"counts": counts, "witnesses": witness_lines}))
    if bounded.sha256(bounded.read_lf(cfg)) != CFG_SHA256 or bounded.sha256(bounded.read_lf(chain)) != CHAIN_SHA256:
        raise ValueError("The original Thumb control-flow census differs from the E9827 pins")
    if ownership is not None:
        receipt = "".join(map(bounded.line, ownership_refusals)).encode("utf-8")
        if bounded.sha256(receipt) != OWNERSHIP_SHA256:
            raise ValueError("The original ownership refusal receipt differs from the E9827 pin")
        with ownership.open("xb") as stream:
            stream.write(receipt)
    return dict(counts)


def read_compact(cfg: Path, pcode: Path, chain: Path) -> bytes:
    if bounded.sha256(bounded.read_lf(pcode)) != PCODE_SHA256:
        raise ValueError("Unexpected original Ghidra high-p-code receipt")
    raw_chains = bounded.read_lf(chain)
    if bounded.sha256(raw_chains) != CHAIN_SHA256:
        raise ValueError("Unexpected original Thumb ancestry receipt")
    outcomes, rows = bounded.records(cfg, pcode, CFG_SHA256)
    chains = json.loads(raw_chains)
    witness = {row["va"]: row for row in chains["witnesses"]}
    accepted = {int(row[0], 16) for row in rows}
    if len(accepted) != 964 or not accepted <= population():
        raise ValueError("Accepted decompilations differ from the E9823-disjoint cohort")
    if any(witness[address]["intermediate"] < 1 for address in accepted):
        raise ValueError("A grade lacks the expected non-indexed direct ancestor")
    header = {"evidence": EVIDENCE, "schema": SCHEMA, "image_sha256": LIBRARY.image_sha256,
              "cfg_sha256": CFG_SHA256, "chain_sha256": CHAIN_SHA256, "pcode_sha256": PCODE_SHA256,
              "rows": len(rows), "verdicts": outcomes, "census": chains["counts"]}
    result = [bounded.line(header)]
    for row in rows:
        ancestry = witness[int(row[0], 16)]
        chain_digest = bounded.sha256(bounded.line(ancestry["chain"]).encode("utf-8"))
        result.append(bounded.line([*row, chain_digest, ancestry["intermediate"]]))
    return "".join(result).encode("utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("apply")
    scan = commands.add_parser("census")
    scan.add_argument("--cfg", type=Path, required=True)
    scan.add_argument("--chain", type=Path, required=True)
    scan.add_argument("--ownership", type=Path)
    scan.add_argument("--database", type=Path, default=DATABASE)
    scan.add_argument("--tree", type=Path, default=scope.DEV)
    scan.add_argument("--jobs", type=int, default=6)
    for action in ("record", "verify"):
        command = commands.add_parser(action)
        command.add_argument("--cfg", type=Path, required=True)
        command.add_argument("--pcode", type=Path, required=True)
        command.add_argument("--chain", type=Path, required=True)
        command.add_argument("--ledger", type=Path, default=LEDGER)
    args = parser.parse_args(argv)
    if args.command == "apply":
        print(f"E9827: {apply()} additional rows advanced to DECOMPILED")
    elif args.command == "census":
        print(json.dumps(census(args.tree, args.database, args.cfg, args.chain, args.jobs, args.ownership),
                         sort_keys=True))
    else:
        generated = read_compact(args.cfg, args.pcode, args.chain)
        if args.command == "verify":
            if bounded.sha256(generated) != LEDGER_SHA256 or bounded.read_lf(args.ledger) != generated:
                raise ValueError("The compact ledger differs from the pinned E9827 original proofs")
        else:
            with args.ledger.open("xb") as stream:
                stream.write(generated)
        print(f"E9827: 964 decompiled M9R rows, sha256 {bounded.sha256(generated)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
