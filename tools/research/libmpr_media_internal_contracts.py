"""Verify exact original returning functions from the M9R media corpus."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

from tools.research import cpmap_shards
from tools.research import elf_entry_witness_located as entries
from tools.research import elf_leaf_specs as specs
from tools.research import elf_linked_specs as linked
from tools.research import libmpr_export_contracts as proofs
from tools.research import libmpr_m9r_alternate_flow as alt
from tools.research import libmpr_m9r_guarded_tables as tables
from tools.research import libmpr_m9r_pcode as bounded
from tools.research import libmpr_m9r_vtable_entries as vtables
from tools.research import libmpr_object_replay as ob
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9869"
LEDGER = scope.MAP / "media-internal-contracts.jsonl"
LEDGER_SHA256 = "66d7b5390ddde5a27983194897ebdd95ad6494d5ed5aac1b5778e45fd229827c"


def require(check, reason):
    if not check:
        raise ValueError(reason)


def original_grades():
    root = scope.MAP
    _, historical = ob.read_ledger(root)
    earlier = ob.earlier_decompiled_overlays(root, historical)
    original_located = alt.pre_promotion_population(root, historical, earlier)
    update = alt.read_update(root, historical, earlier, original_located)
    known = alt.proven_addresses(root, historical)
    withdrawn = update.owners | tables.withdrawn_addresses(root, "E9827") | tables.withdrawn_addresses(root, "E9828")
    withdrawn |= vtables.withdrawn_addresses(root, "E9827")
    grades = {row[0]: "E0885" for row in historical if row[1] == "D" and row[4] == "T"}
    for evidence, group in earlier.items():
        grades.update(dict.fromkeys(group, evidence))
    for address in withdrawn | known:
        grades.pop(address, None)
    return grades


def build(tree, database, roster, reverse):
    name = linked.TARGETS["libmpr"]
    original = linked.LinkedImage(tree, name)
    images = [linked.LinkedImage(tree, name, target_base=base) for base in proofs.BASES]
    for image in images:
        linked.check_providers(image, scope.MAP)
    index = specs.RowIndex(proofs.LIBRARY, original.target.data, database)
    abi = specs.ElfImage(original.target.data)
    abi.place_set = set(abi.relative_places)
    grades = original_grades()
    permitted = {key for key, row in json.loads((scope.SHARDS / bounded.SHARD).read_bytes())["functions"]["states"].items()
                 if EVIDENCE in row["evidence"]}
    occupied = proofs.known_proof_halfwords(original, scope.SHARDS)
    for key in json.loads((scope.SHARDS / bounded.SHARD).read_bytes())["functions"]["states"].keys() - permitted:
        address = int(key, 16)
        occupied.update(range(address, address + index.extent(address), 2))
    records = []
    for row in sorted(roster, key=lambda value: value["va"], reverse=reverse):
        va, size, witness = row["va"], row["size"], row["witness"]
        require(index.internal(va) and index.domain(va) == "M9R" and index.extent(va) == size
                and grades.get(f"{va:#010x}") == row["origin"], f"{va:#x}: original grade or indexed extent differs")
        entries.check_witness(original, abi, va, witness)
        static = linked.decode_row(original, va, va + size)
        own = {pc + offset for pc, width in static["insns"].items() for offset in range(0, width, 2)}
        require(va in own and not occupied & own, f"{va:#x}: original instructions overlap earlier proof")
        receipt = {}
        for image in reversed(images) if reverse else images:
            result = proofs.replay_symbolic(row, image)
            require(set(result["own_halfwords"]) == own and not result["proof"]["unicorn_itstate_repairs"],
                    f"{va:#x}: original replay coverage or condition-state requirement differs")
            receipt[str(image.target.base)] = {**result["run"], "summary": proofs.symbolic_summary(result)}
        occupied.update(own)
        body = b"".join(original.read(pc, width) for pc, width in sorted(static["insns"].items()))
        records.append({"va": va, "size": size, "origin": row["origin"], "witness": witness,
                        "instructions": len(static["insns"]), "body_sha256": sha256(body).hexdigest(),
                        "layouts": receipt})
    header = {"schema": "libmpr-media-internal-contracts-v1", "evidence": EVIDENCE,
              "image_sha256": original.target.sha256, "count": len(records)}
    return "".join(map(bounded.line, [header, *sorted(records, key=lambda row: row["va"])])).encode("ascii")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("record", "verify"))
    parser.add_argument("--db", type=Path, default=proofs.DATABASE)
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--roster", type=Path)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    if args.action == "record":
        require(args.roster and not args.ledger.exists(), "Use a supplied roster and a new ledger")
        roster = json.loads(args.roster.read_bytes())
    else:
        stored = bounded.read_lf(args.ledger)
        require(sha256(stored).hexdigest() == LEDGER_SHA256, "Unexpected E9869 proof ledger")
        _, *roster = map(json.loads, stored.splitlines())
    require(len(roster) == len({row["va"] for row in roster}) == 19, "Unexpected E9869 function population")
    payload = build(args.tree, args.db, roster, args.reverse)
    if args.action == "record":
        cpmap_shards.atomic_write(args.ledger, payload.decode("ascii"))
    else:
        require(payload == stored, "Original E9869 function results differ")
    print(f"{EVIDENCE}: {len(roster)} exact original bodies at two layouts, SHA-256 {sha256(payload).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
