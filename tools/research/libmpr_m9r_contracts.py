#!/usr/bin/env python3
"""Verify E9808 closed Thumb contracts for individual M9R function entries."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import replace
import hashlib
import json
from pathlib import Path

from tools.research import libmpr_m9r_pcode as bounded
from tools.research import libmpr_m9r_pcode_continuation as continuation
from tools.research.cpmap_shards import atomic_write

MAP = bounded.MAP
EVIDENCE = "E9808"
SCHEMA = "libmpr-m9r-original-contracts-v1"
LEDGER = "original-m9r-contracts.jsonl"
LEDGER_SHA256 = "f3fc65ed2b8ace0e98d5dcb560b050d016256c9f944043f3a6ba1c5d202de19f"
BASES = (0x02000000, 0x06000000)
INITIAL_SPEC_READY = 967


def original_grades(map_dir: Path, historical: list) -> dict[str, str]:
    primary = bounded.graded_addresses(map_dir, historical)
    extra = continuation.graded_addresses(map_dir, historical, primary)
    decompiled = primary | extra
    return {row[0]: "D" if row[0] in decompiled else row[1] for row in historical}


def read_proofs(path: Path, old_grades: dict[str, str]) -> list[dict]:
    raw = bounded.read_lf(path)
    if hashlib.sha256(raw).hexdigest() != LEDGER_SHA256:
        raise SystemExit("Incorrect E9808 record digest")
    header, *rows = map(json.loads, raw.splitlines())
    if (header["evidence"] != EVIDENCE or header["schema"] != SCHEMA
            or header["image_sha256"] != bounded.IMAGE_SHA256 or header["bases"] != list(BASES)
            or header["rows"] != len(rows)):
        raise SystemExit("Incorrect E9808 record header")
    addresses = [row["va"] for row in rows]
    if addresses != sorted(set(addresses)):
        raise SystemExit("Duplicate or unordered E9808 entry addresses")
    for row in rows:
        if old_grades.get(f"{row['va']:#010x}") != row["prior"]:
            raise SystemExit(f"Incorrect original grade at {row['va']:#x}")
    return rows


def promotion_counts(map_dir: Path, historical: list) -> Counter:
    path = map_dir / LEDGER
    if not path.exists():
        return Counter()
    return Counter(row["prior"] for row in read_proofs(path, original_grades(map_dir, historical)))


def replay(tree: Path, database: Path, candidates: set[int], reverse: bool = False) -> list[dict]:
    from tools.research import elf_entry_witness_located as entries
    from tools.research import elf_leaf_specs as specs
    from tools.research import elf_linked_specs as linked
    from tools.research import libmpr_export_contracts as exported
    from tools.research import libmpr_object_replay as history

    leaf = linked.leaf
    limits = linked.dag.DagLimits(max_paths=64, max_steps=4096, max_instructions=960)

    class FixedImageDeriver(linked._LinkedDeriver):
        def _load(self, state, events, insn, address, size, signed=False):
            if address[0] == "c":
                place = address[1]
                region = self.image.region(place, size)
                if region is not None and not region.flags & specs.PF_W:
                    self.literals.add((place, size))
                    value = leaf.const(int.from_bytes(self.image.read(place, size), "little"))
                    return leaf.sx(size * 8, value) if signed else value
            return super()._load(state, events, insn, address, size, signed)

        def _exec_dag(self, state, insn, events):
            if insn.name in ("blx", "bx") and insn.ops[0][0] == "reg" and insn.ops[0][1] != "lr":
                target = self._reg(state, insn, insn.ops[0][1])
                if target[0] == "c":
                    arm_mode = not (target[1] & 1)
                    address = target[1] & (~3 if arm_mode else ~1)
                    if self.image.executable(address, 4 if arm_mode else 2):
                        if insn.name == "bx":
                            state.arm_mode = arm_mode
                            return address, True
                        name = "bl" if arm_mode == state.arm_mode else "blx"
                        insn = replace(insn, name=name, ops=(("imm", address),))
            return super()._exec_dag(state, insn, events)

    image = linked.LinkedImage(tree, linked.TARGETS["libmpr"])
    library = specs.LIBRARIES["libmpr"]
    index = specs.RowIndex(library, image.target.data, database)
    abi = specs.ElfImage(image.target.data)
    abi.place_set = set(abi.relative_places)
    _, cold = history.read_ledger(MAP)
    grades = original_grades(MAP, cold)
    witnesses = {int(row[0], 16): (evidence, row[1]) for evidence in entries.RECORDS
                 for row in entries.read_ledger(MAP, evidence)[1]}
    layouts = [linked.LinkedImage(tree, linked.TARGETS["libmpr"], target_base=base) for base in BASES]
    for layout in layouts:
        linked.check_providers(layout, MAP)
    ordered = sorted(candidates, reverse=reverse)
    novel = set()
    rows = []
    for va in ordered:
        evidence, witness = witnesses[va]
        entries.check_witness(image, abi, va, witness)
        if not index.internal(va) or index.domain(va) != "M9R":
            raise SystemExit(f"Address {va:#x} is outside the internal M9R cohort")
        size = index.extent(va)
        builds = []
        ordered_layouts = reversed(layouts) if reverse else layouts
        for layout in ordered_layouts:
            base = layout.target.base
            start = base + va
            found, deriver = linked.derive_linked(layout, start, start + size, limits,
                                                 deriver_type=FixedImageDeriver)
            contract = found.contract
            slots = {place for _, place, _ in deriver.plt_calls}
            for place, width in contract.literals:
                region = layout.region(place, width)
                if ((place not in slots or width != 4) and (region is None or region.flags & specs.PF_W)):
                    raise leaf.Reject("mutable-image-literal", f"{place:#x}")
            for insn in contract.body.insns.values():
                if layout.relocated(insn.address, insn.size):
                    raise leaf.Reject("relocated-code", f"{insn.address:#x}")
                if start <= insn.address < start + size < insn.end:
                    raise leaf.Reject("row-end-inside-instruction", f"{insn.address:#x}")
            exported.check_image_accesses(layout, contract)
            proof = linked.replay.prove(layout, start, start + size, seed=va,
                                        random_cases=64, limits=limits, contract=contract)
            if proof.receipt["unicorn_itstate_repairs"]:
                raise leaf.Reject("unicorn-state-repair")
            builds.append((base, exported.proof_record(found, proof, layout, start, start + size, [])))
        pairs = sorted(builds)
        first, second = (row for _, row in pairs)
        owned = first["own_halfwords"]
        if (not owned or owned[0] != va or owned[-1] >= va + size
                or owned != second["own_halfwords"] or novel.intersection(owned)):
            raise SystemExit(f"Invalid original instruction ownership at {va:#x}")
        novel.update(owned)
        summary = first["proof"]
        rows.append({"va": va, "size": size, "prior": grades[f"{va:#010x}"], "evidence": evidence,
                     "witness": witness, "contract": summary["contract"], "cases": sum(summary["cases"].values()),
                     "paths": summary["paths"], "own_halfwords": len(owned),
                     "body_sha256": summary["body_sha256"], "accesses_compared": summary["accesses_compared"],
                     "runs": {str(base): result["run"] for base, result in pairs}})
    header = {"evidence": EVIDENCE, "schema": SCHEMA, "image_sha256": bounded.IMAGE_SHA256,
              "bases": list(BASES), "rows": len(rows)}
    return [header, *sorted(rows, key=lambda row: row["va"])]


def apply(map_dir: Path = MAP) -> int:
    from tools.research import libmpr_conversion_contracts as conversions
    from tools.research import libmpr_object_replay as history
    from tools.research import libmpr_xavc_record_callback as callback

    _, historical = history.read_ledger(map_dir)
    counts = promotion_counts(map_dir, historical)
    moved = sum(counts.values())
    path = map_dir / "shards" / bounded.SHARD
    shard = json.loads(path.read_bytes())
    functions = shard["functions"]
    before_later = INITIAL_SPEC_READY + moved
    later = conversions.function_counts(map_dir)[history.SHARD]
    if callback.grade_is_applied(map_dir, historical, functions):
        return 0
    if functions["spec_ready"] in (before_later, before_later + later):
        return 0
    if functions["spec_ready"] != INITIAL_SPEC_READY:
        raise SystemExit("Wrong M9R SPEC_READY baseline")
    if functions["unmapped"] or functions["located"] < counts["L"] or functions["decompiled"] < counts["D"]:
        raise SystemExit("M9R source-grade counts do not cover the original contract proofs")
    functions["located"] -= counts["L"]
    functions["decompiled"] -= counts["D"]
    functions["spec_ready"] += moved
    atomic_write(path, json.dumps(shard, indent=2) + "\n")
    return moved


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for action in ("build", "verify"):
        command = commands.add_parser(action)
        command.add_argument("--db", type=Path, required=True)
        command.add_argument("--tree", type=Path, default=continuation.DEV)
        command.add_argument("--out", type=Path, default=MAP / LEDGER)
        command.add_argument("--reverse", action="store_true")
        if action == "build":
            command.add_argument("--addresses", type=Path, required=True, help="one original virtual address per line")
    commands.add_parser("apply")
    args = parser.parse_args(argv)
    if args.command == "apply":
        print(f"M9R function rows advanced to SPEC_READY: {apply()}")
        return 0
    if args.command == "build":
        candidates = set(int(line, 16) for line in args.addresses.read_text(encoding="utf-8").splitlines())
    else:
        from tools.research import libmpr_object_replay as history

        _, historical = history.read_ledger(MAP)
        candidates = {row["va"] for row in read_proofs(args.out, original_grades(MAP, historical))}
    result = replay(args.tree, args.db, candidates, args.reverse)
    output = "".join(map(bounded.line, result))
    if args.command == "build":
        with args.out.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(output)
    elif output != args.out.read_text(encoding="utf-8"):
        raise SystemExit("Original M9R contract receipts differ from the ledger")
    print(f"Verified {len(result) - 1} original M9R function contracts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
