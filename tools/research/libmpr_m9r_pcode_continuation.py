#!/usr/bin/env python3
"""Reproduce the additional original Thumb-2 decompilation cohort for M9R."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from tools.research import libmpr_m9r_pcode as bounded
from tools.research.cpmap_shards import atomic_write

EVIDENCE = "E9807"
LEDGER = "bounded-pcode-continuation.jsonl"
LEDGER_SHA256 = "86137567617a5c59cab5e41b8e2b397c0e0a092534112842ea6729fc2c089f21"
CFG_SHA256 = "a822e229c625b7955b89cc4711afca9bf39b4facfd4712e3432a36fd0101712e"
PRIOR_INDEX_SHA256 = "a6dfed917bac000e318ede158b5415fe4ea18baca50d36cc0d59b326fbcd9d30"
MAP = bounded.MAP
DEV = MAP.parents[1] / "firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev"


def census(tree: Path, database: Path, out: Path, jobs: int) -> None:
    from tools.research import elf_entry_witness_located as entries
    from tools.research import elf_leaf_specs as specs
    from tools.research import elf_linked_specs as linked
    from tools.research import libmpr_object_replay as history
    from tools.research import libmpr_tail_witnesses as tails

    image = linked.LinkedImage(tree, linked.TARGETS["libmpr"])
    library = specs.LIBRARIES["libmpr"]
    index = specs.RowIndex(library, image.target.data, database)
    abi = specs.ElfImage(image.target.data)
    abi.place_set = set(abi.relative_places)
    maps = linked._witness_maps(library, image, index, database, jobs)
    branches, _stats = tails.witness_closure(tree, database, jobs, maps=maps)
    witness = {va: tails.witness_text(item) for va, item in branches.items()} | maps[1] | maps[0]
    _, cold = history.read_ledger(MAP)
    prior = bounded.graded_addresses(MAP, cold)
    with out.open("x", encoding="utf-8", newline="\n") as stream:
        for address, grade, *_ in cold:
            va = int(address, 16)
            if grade != "L" or address in prior or va not in witness:
                continue
            entries.check_witness(image, abi, va, witness[va])
            size = index.extent(va)
            try:
                info = linked.decode_row(image, va, va + size)
            except linked.leaf.Reject:
                continue
            body = b"".join(image.read(pc, n) for pc, n in sorted(info["insns"].items()))
            info.update(va=va, size=size, witness=witness[va], body_sha256=bounded.sha256(body))
            stream.write(bounded.line(info))
    if bounded.sha256(bounded.read_lf(out)) != CFG_SHA256:
        raise SystemExit("Additional M9R control-flow census differs from the evidence")


def ledger_text(cfg: Path, receipts: Path) -> str:
    verdicts, rows = bounded.records(cfg, receipts, CFG_SHA256)
    header = {"evidence": EVIDENCE, "schema": "libmpr-bounded-pcode-continuation-v1",
              "cfg_sha256": CFG_SHA256, "image_sha256": bounded.IMAGE_SHA256, "rows": len(rows),
              "prior_index_sha256": PRIOR_INDEX_SHA256, "verdicts": dict(verdicts)}
    return bounded.line(header) + "".join(map(bounded.line, rows))


def graded_addresses(map_dir: Path, historical_rows: list, prior: set[str]) -> set[str]:
    path = map_dir / LEDGER
    if not path.exists():
        return set()
    raw = bounded.read_lf(path)
    if bounded.sha256(raw) != LEDGER_SHA256:
        raise SystemExit("Unexpected additional M9R decompilation ledger")
    header, *rows = map(json.loads, raw.splitlines())
    old_index = bounded.sha256(bounded.read_lf(map_dir / bounded.INDEX))
    if (header["evidence"] != EVIDENCE or header["cfg_sha256"] != CFG_SHA256
            or header["image_sha256"] != bounded.IMAGE_SHA256
            or header["prior_index_sha256"] != old_index or old_index != PRIOR_INDEX_SHA256
            or header["rows"] != 1066):
        raise SystemExit("Incorrect M9R decompilation continuation identity")
    remaining = {row[0] for row in historical_rows if row[1] == "L"} - prior
    addresses = [row[0] for row in rows]
    if (len(addresses) != header["rows"] or addresses != sorted(set(addresses))
            or not remaining.issuperset(addresses)):
        raise SystemExit("Additional p-code rows are outside the remaining M9R addresses")
    return set(addresses)


def apply(map_dir: Path = MAP) -> int:
    from tools.research import libmpr_object_replay as history
    from tools.research import libmpr_m9r_contracts as proofs
    from tools.research import libmpr_m9r_unwind_entries as unwind_entries
    from tools.research import libmpr_m9r_entry_chains as entry_chains
    from tools.research import libmpr_m9r_arm_mode as arm_mode
    from tools.research import libmpr_m9r_guarded_tables as guarded_tables
    from tools.research import libmpr_m9r_vtable_entries as vtable_entries

    header, cold = history.read_ledger(map_dir)
    prior = bounded.graded_addresses(map_dir, cold)
    added = graded_addresses(map_dir, cold, prior)
    spec_ready = proofs.promotion_counts(map_dir, cold)
    unwind = len(unwind_entries.graded_addresses(map_dir, cold))
    chains = len(entry_chains.graded_addresses(map_dir, cold))
    alternate_mode = len(arm_mode.graded_addresses(map_dir, cold))
    tables = len(guarded_tables.graded_addresses(map_dir, cold))
    typed = len(vtable_entries.graded_addresses(map_dir, cold))
    before = header["totals"]["LOCATED"] - len(prior)
    path = map_dir / "shards" / bounded.SHARD
    shard = json.loads(path.read_bytes())
    block = shard["functions"]
    if history.has_current_m9r_amendment(map_dir, cold, block):
        return 0
    if block["located"] in (before - len(added) - spec_ready["L"],
                            before - len(added) - spec_ready["L"] - unwind,
                            before - len(added) - spec_ready["L"] - unwind - chains,
                            before - len(added) - spec_ready["L"] - unwind - chains - alternate_mode,
                            before - len(added) - spec_ready["L"] - unwind - chains - alternate_mode - tables,
                            before - len(added) - spec_ready["L"] - unwind - chains - alternate_mode - tables - typed):
        return 0
    if block["unmapped"] or block["located"] != before:
        raise SystemExit("M9R grade does not agree with the prior p-code overlay")
    block["located"] -= len(added)
    block["decompiled"] += len(added)
    atomic_write(path, json.dumps(shard, indent=2) + "\n")
    return len(added)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    scan = commands.add_parser("census")
    scan.add_argument("--db", type=Path, required=True)
    scan.add_argument("--tree", type=Path, default=DEV)
    scan.add_argument("--out", type=Path, required=True)
    scan.add_argument("--jobs", type=int, default=4)
    for action in ("build", "verify"):
        command = commands.add_parser(action)
        command.add_argument("--cfg", type=Path, required=True)
        command.add_argument("--receipts", type=Path, required=True)
        command.add_argument("--out", type=Path, default=MAP / LEDGER)
    commands.add_parser("apply")
    args = parser.parse_args(argv)
    if args.command == "census":
        census(args.tree, args.db, args.out, args.jobs)
    elif args.command == "apply":
        print(f"M9R function rows advanced to DECOMPILED: {apply()}")
    else:
        output = ledger_text(args.cfg, args.receipts)
        if args.command == "build":
            with args.out.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(output)
        elif output != args.out.read_text(encoding="utf-8"):
            raise SystemExit("Additional M9R decompilation receipts differ from the ledger")
        print(json.loads(output.splitlines()[0]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
