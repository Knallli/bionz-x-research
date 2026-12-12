"""Reproduce and apply the E9844 original alternate-mode and direct-entry cohort."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path

from tools.research import elf_linked_specs as linked
from tools.research import libmpr_m9r_contracts as proofs
from tools.research import libmpr_m9r_pcode as bounded
from tools.research.cpmap_shards import atomic_write

EVIDENCE = "E9844"
LEDGER = "bounded-pcode-alternate-flow.jsonl"
OWNERSHIP = "alternate-flow-earlier-ownership.json"
LEDGER_SHA = "4cb4b11782ec0b9999485308ae11f6fb7408571006fa16a606c6fcf23ecc37f6"
OWNERSHIP_SHA = "65695c01a40fb44ea7951ce1078071dd6daa61b14369b943eec46deba0b8b5a2"
POPULATION_SHA = "4f82ef4868e92922891f75ab3cb64a7150a0124dcfc1c4845cba637b08595043"
ANCESTRY_SHA = "e6177a7bb034e330c92c6fad58b3d9800f166fa975d191b3f0b8518624f320be"
RECEIPTS = {
    "alternate": ("final", "repeat", "4fb4325a8e04bfc80603e01b78f3d0b607594346672670436e130f98f75f3f0f",
                  "9fbbfea0eb41eab97107ca9150cdc825964698dbfeb7a9d8ef96816cd95a903a", 282),
    "direct": ("closure", "closure-repeat", "ca21fcd315dec818bb7521baab4b88724828c81559fdf8df262cf92e5e4035c0",
               "b699d8eb68ced22a5127ab333d51262235ebd930aac633155bc0ad5e25ba8d86", 54),
}


@dataclass(frozen=True)
class GradeUpdate:
    promoted: frozenset[str] = frozenset()
    owners: frozenset[str] = frozenset()
    withdrawn: frozenset[str] = frozenset()

    @property
    def net(self) -> int:
        return len(self.promoted) - len(self.withdrawn)


def pin(path: Path, identity: str) -> bytes:
    raw = bounded.read_lf(path)
    if bounded.sha256(raw) != identity:
        raise ValueError(f"{EVIDENCE}: wrong identity for {path.name}")
    return raw


def has_update(map_dir: Path) -> bool:
    ledger = (map_dir / LEDGER).exists()
    ownership = (map_dir / OWNERSHIP).exists()
    if ledger != ownership:
        raise ValueError(f"{EVIDENCE}: grade ledger and ownership audit must be present together")
    return ledger


def proven_addresses(map_dir: Path, historical: list[list]) -> set[str]:
    path = map_dir / proofs.LEDGER
    if not path.exists():
        return set()
    return {f"{row['va']:#010x}" for row in proofs.read_proofs(path, proofs.original_grades(map_dir, historical))}


def pre_promotion_population(map_dir: Path, historical: list[list], earlier: dict[str, set[str]]) -> set[str]:
    located = {row[0] for row in historical if row[1] == "L"}
    return located.difference(*earlier.values(), proven_addresses(map_dir, historical))


def read_update(map_dir: Path, historical: list[list], earlier: dict[str, set[str]],
                original_located: set[str]) -> GradeUpdate:
    """Verify E9844 membership, including the source grade and evidence of every split owner."""
    if not has_update(map_dir):
        return GradeUpdate()
    header, *rows = map(json.loads, pin(map_dir / LEDGER, LEDGER_SHA).splitlines())
    ownership = json.loads(pin(map_dir / OWNERSHIP, OWNERSHIP_SHA))
    population = bounded.line(sorted(int(address, 16) for address in original_located)).encode()
    addresses = [row[0] for row in rows]
    cohorts = Counter(row[-2] for row in rows)
    if (header["evidence"] != EVIDENCE or header["schema"] != "libmpr-m9r-alternate-mode-closure-v1"
            or header["image_sha256"] != bounded.IMAGE_SHA256 or header["prior_located_sha256"] != POPULATION_SHA
            or bounded.sha256(population) != POPULATION_SHA or header["ownership_sha256"] != OWNERSHIP_SHA
            or addresses != sorted(set(addresses)) or not original_located.issuperset(addresses)
            or cohorts != {name: data[-1] for name, data in RECEIPTS.items()}):
        raise ValueError(f"{EVIDENCE}: grade membership or original roster differs")

    _, early_linked = linked.read_internal_ledger(map_dir)
    prior = {row[0]: (row[1], "E2751") for row in early_linked}
    prior.update({row[0]: (row[1], "E0885") for row in historical})
    for evidence, group in earlier.items():
        prior.update(dict.fromkeys(group, ("D", evidence)))
    prior.update(dict.fromkeys(proven_addresses(map_dir, historical), ("S", "E9808")))
    owners = set()
    withdrawn = set()
    entries = set()
    roots = {row[0] for row in rows if row[-2] == "alternate"}
    for owner in ownership["owners"]:
        address = f"{owner['owner']:#010x}"
        state = owner["old_state"]
        if (address in owners or address in addresses or state not in {"D", "L"}
                or prior.get(address) != (state, owner["old_grade_evidence"])):
            raise ValueError(f"{EVIDENCE}: incorrect prior grade or ownership at {address}")
        owners.add(address)
        if state == "D":
            withdrawn.add(address)
        for entry in owner["entries"]:
            interior = entry["interior_entry"]
            chain = entry["ancestry"]
            if (not owner["owner"] < interior < owner["end"] or entry["owner"] != owner["owner"]
                    or entry["end"] != owner["end"] or interior in entries or chain[-1][0] != interior
                    or f"{chain[0][0]:#010x}" not in roots):
                raise ValueError(f"{EVIDENCE}: incorrect interior entry in {address}")
            entries.add(interior)
    amendment = GradeUpdate(frozenset(addresses), frozenset(owners), frozenset(withdrawn))
    if (ownership["image_sha256"] != bounded.IMAGE_SHA256 or ownership["ancestry_sha256"] != ANCESTRY_SHA
            or (len(entries), len(owners), len(withdrawn), amendment.net) != (62, 45, 40, 296)):
        raise ValueError(f"{EVIDENCE}: ownership scope or net promotion differs")
    return amendment


def verify_receipts(map_dir: Path, directory: Path) -> None:
    """Rebuild each compact row from two independently reproduced CFG and p-code receipts."""
    _, *tracked = map(json.loads, pin(map_dir / LEDGER, LEDGER_SHA).splitlines())
    rebuilt = []
    for mode, (first, repeat, cfg_sha, pcode_sha, count) in RECEIPTS.items():
        cfg = directory / f"cfg-{first}.jsonl"
        pcode = directory / f"pcode-{first}.jsonl"
        original = pin(cfg, cfg_sha)
        pin(directory / f"cfg-{repeat}.jsonl", cfg_sha)
        pin(pcode, pcode_sha)
        pin(directory / f"pcode-{repeat}.jsonl", pcode_sha)
        _, accepted = bounded.records(cfg, pcode, cfg_sha)
        if len(accepted) != count:
            raise ValueError(f"{EVIDENCE}: Ghidra admission differs for {mode}")
        witnesses = {row["va"]: row["witness"] for row in map(json.loads, original.splitlines())}
        for row in accepted:
            ancestry = bounded.line(witnesses[int(row[0], 16)]).encode()
            rebuilt.append([*row, mode, bounded.sha256(ancestry)])
    audit = json.loads(pin(map_dir / OWNERSHIP, OWNERSHIP_SHA))
    original = json.loads(pin(directory / "ancestry-closure.json", ANCESTRY_SHA))
    pin(directory / "ancestry-closure-repeat.json", ANCESTRY_SHA)
    entries = [entry for owner in audit["owners"] for entry in owner["entries"]]
    if sorted(rebuilt) != tracked or sorted(entries, key=lambda row: row["interior_entry"]) != original["ownership"]:
        raise ValueError(f"{EVIDENCE}: pinned compact proof differs from recovered original receipts")


def apply(map_dir: Path = bounded.MAP) -> int:
    from tools.research import libmpr_object_replay as history

    _, historical = history.read_ledger(map_dir)
    earlier = history.earlier_decompiled_overlays(map_dir, historical)
    population = pre_promotion_population(map_dir, historical, earlier)
    amendment = read_update(map_dir, historical, earlier, population)
    if not amendment.promoted:
        raise ValueError(f"{EVIDENCE}: pinned grade and ownership ledgers are required")
    path = map_dir / "shards" / bounded.SHARD
    shard = json.loads(path.read_bytes())
    functions = shard["functions"]
    counts = functions["unmapped"], functions["located"], functions["decompiled"]
    before = 0, len(population), 30_014
    after = 0, before[1] - amendment.net, before[2] + amendment.net
    if counts == after:
        return 0
    if counts[:2] == after[:2]:
        from tools.research import libmpr_xavc_record_callback as callback

        if callback.grade_is_applied(map_dir, historical, functions):
            return 0
    if counts != before:
        raise ValueError(f"{EVIDENCE}: shard counts {counts} differ from the original {before} or applied {after}")
    functions["located"], functions["decompiled"] = after[1:]
    atomic_write(path, json.dumps(shard, indent=2) + "\n")
    return amendment.net


def main(argv: list[str] | None = None) -> int:
    from tools.research import libmpr_m9r_a32_flow as census

    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    verify = actions.add_parser("verify")
    verify.add_argument("--receipts", type=Path, required=True)
    actions.add_parser("apply")
    census.arguments(actions)
    args = parser.parse_args(argv)
    if args.action == "verify":
        verify_receipts(bounded.MAP, args.receipts)
        print(f"{EVIDENCE}: both original-code CFG and Ghidra receipt pairs match")
    elif args.action == "apply":
        print(f"{EVIDENCE}: net {apply()} additional DECOMPILED rows")
    else:
        census.run(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
