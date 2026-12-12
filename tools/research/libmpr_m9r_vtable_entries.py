"""Cross-check E9835 original typed vtable ancestry and bounded Ghidra receipts."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from tools.research.cpmap_shards import atomic_write
from tools.research import libmpr_m9r_arm_mode as arm_mode
from tools.research import libmpr_m9r_entry_chains as direct
from tools.research import libmpr_m9r_guarded_tables as guarded_tables
from tools.research import libmpr_m9r_pcode as bounded
from tools.research import libmpr_object_replay as history

EVIDENCE = "E9835"
SCHEMA = "libmpr-m9r-vtable-entries-v1"
LEDGER = bounded.MAP / "bounded-pcode-vtable-entries.jsonl"
LEDGER_SHA256 = "5b10ceb29a2e2dc8142848941912bd1017b7d8c15cdf153b0f12b1653cd5de0a"
ROOTS_SHA256 = "899c87455d1f9ccf49a5c97d1747acff142350560910e3056b55132098a25506"
CLOSURE_SHA256 = "2099a4d7f0b226265c4fba616cd8522007b54191490ba74cae7a82864ea76dfc"
CFG_SHA256 = "ad390cb6e44bf328c0ae674ad05ce7f618c5a241a6114296dcfa0dcc8e63160a"
PCODE_SHA256 = "01deae1628209dc773bd8772c64535e1785d6246f3e2bca9e9b47bb186fa304d"
OFFINDEX_SHA256 = "a769ef249696749c1d789f245d02923e0cba06c60130ad793d358accc696f11e"
ROWS = 101
OWNER = 0x7D5920
INTERIOR = 0x7D5A18
PRIOR_LEDGERS = ("bounded-pcode-entry-chains.jsonl", "bounded-pcode-arm-mode-control.jsonl",
                 "bounded-pcode-guarded-tables.jsonl")


def prior_rows(map_dir: Path, prior: list[list]) -> set[str]:
    earlier = set()
    for name in PRIOR_LEDGERS:
        file = map_dir / name
        if not file.exists():
            raise ValueError(f"Missing prior graded rows at {file}")
        earlier.update(row[0] for row in map(json.loads, bounded.read_lf(file).splitlines()[1:]))
    return direct.remaining_rows(map_dir, prior) - earlier


def graded_addresses(map_dir: Path, prior: list[list]) -> set[str]:
    path = map_dir / LEDGER.name
    if not path.exists():
        return set()
    raw = bounded.read_lf(path)
    if bounded.sha256(raw) != LEDGER_SHA256:
        raise ValueError("Unexpected E9835 typed vtable ledger")
    header, *rows = map(json.loads, raw.splitlines())
    addresses = [row[0] for row in rows]
    if (header["evidence"] != EVIDENCE or header["schema"] != SCHEMA
            or header["image_sha256"] != direct.LIBRARY.image_sha256 or header["rows"] != ROWS
            or len(addresses) != ROWS or addresses != sorted(set(addresses))
            or not prior_rows(map_dir, prior).issuperset(addresses)):
        raise ValueError("The accepted rows differ from the E9835-disjoint holdouts")
    return set(addresses)


def withdrawn_addresses(map_dir: Path, evidence: str) -> set[str]:
    path = map_dir / LEDGER.name
    if not path.exists():
        return set()
    header = json.loads(pin(path, LEDGER_SHA256).splitlines()[0])
    conflict = header["superseded_ownership"]
    if (conflict["owner"], conflict["interior_entry"], conflict["old_evidence"]) != (OWNER, INTERIOR, "E9827"):
        raise ValueError("The original typed vtable ownership proof differs")
    return {f"{OWNER:#010x}"} if evidence == conflict["old_evidence"] else set()


def apply(map_dir: Path = bounded.MAP) -> int:
    _, prior = history.read_ledger(map_dir)
    before = len(arm_mode.remaining_rows(map_dir, prior) - arm_mode.graded_addresses(map_dir, prior)
                 - guarded_tables.graded_addresses(map_dir, prior))
    moved = len(graded_addresses(map_dir, prior))
    withdrawn = len(withdrawn_addresses(map_dir, direct.EVIDENCE))
    path = map_dir / "shards" / bounded.SHARD
    shard = json.loads(path.read_bytes())
    functions = shard["functions"]
    if history.has_current_m9r_amendment(map_dir, prior, functions):
        return 0
    if not functions["unmapped"] and functions["located"] == before - moved:
        return 0
    if functions["unmapped"] or functions["located"] not in (before, before - withdrawn):
        raise ValueError("The M9R pre-promotion grades differ from the typed vtable census")
    advanced = functions["located"] - (before - moved)
    functions["located"] -= advanced
    functions["decompiled"] += advanced
    atomic_write(path, json.dumps(shard, indent=2) + "\n")
    return advanced


def pin(path: Path, identity: str) -> bytes:
    raw = bounded.read_lf(path)
    if bounded.sha256(raw) != identity:
        raise ValueError(f"Unexpected original E9835 evidence at {path}")
    return raw


def compact(cfg: Path, roots: Path, closure: Path, pcode: Path, offindex: Path) -> bytes:
    pin(pcode, PCODE_SHA256)
    seed_packet = json.loads(pin(roots, ROOTS_SHA256))
    chains = json.loads(pin(closure, CLOSURE_SHA256))
    entries = [json.loads(row) for row in pin(offindex, OFFINDEX_SHA256).splitlines()]
    outcomes, rows = bounded.records(cfg, pcode, CFG_SHA256)
    _, prior = history.read_ledger(bounded.MAP)
    addresses = {row[0] for row in rows}
    if len(addresses) != ROWS or not addresses <= prior_rows(bounded.MAP, prior):
        raise ValueError("The accepted rows differ from the E9835-disjoint holdouts")
    old, = chains["overlaps"]
    if (old["owner"], old["interior_entry"], old["old_evidence"]) != (OWNER, INTERIOR, "E9827"):
        raise ValueError("The precise earlier extent supersession differs")
    conflicts = [item for item in entries if item["owner"] == OWNER and item["interior_entry"] == INTERIOR]
    if len(conflicts) != 1 or conflicts[0]["chain"] != old["chain"]:
        raise ValueError("The full original mode inventory differs from the precise ownership claim")
    typed_roots = set(seed_packet["new_offindex_targets"])
    verified_tables = set(seed_packet["tables_with_call"])
    ancestry = {row["va"]: row["chain"] for row in chains["witnesses"]}
    used_slots, used_tables = set(), set()
    output = []
    for row in rows:
        path = ancestry[int(row[0], 16)]
        first, kind, table, _slot = path[0]
        if first not in typed_roots or table not in verified_tables or kind != "typed-vtable-slot":
            raise ValueError(f"{row[0]} does not depend on a verified typed slot")
        used_slots.add(first)
        used_tables.add(table)
        output.append(bounded.line([*row, bounded.sha256(bounded.line(path).encode("utf-8"))]))
    if len(used_slots) != 58 or len(used_tables) != 8:
        raise ValueError("The accepted original vtable cohort differs")
    header = {"evidence": EVIDENCE, "schema": SCHEMA, "image_sha256": direct.LIBRARY.image_sha256,
              "cfg_sha256": CFG_SHA256, "roots_sha256": ROOTS_SHA256, "closure_sha256": CLOSURE_SHA256,
              "pcode_sha256": PCODE_SHA256, "offindex_sha256": OFFINDEX_SHA256,
              "rows": ROWS, "typed_slots": len(used_slots), "typed_tables": len(used_tables),
              "superseded_ownership": old, "verdicts": outcomes, "census": chains["counts"]}
    return (bounded.line(header) + "".join(output)).encode("utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("record", "verify", "apply"))
    parser.add_argument("--cfg", type=Path)
    parser.add_argument("--roots", type=Path)
    parser.add_argument("--closure", type=Path)
    parser.add_argument("--offindex", type=Path)
    parser.add_argument("--pcode", type=Path)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    args = parser.parse_args(argv)
    if args.command == "apply":
        print(f"{EVIDENCE}: net {apply()} additional DECOMPILED rows")
        return 0
    if not all((args.cfg, args.roots, args.closure, args.pcode, args.offindex)):
        parser.error("record and verify require --cfg, --roots, --closure, --pcode and --offindex")
    result = compact(args.cfg, args.roots, args.closure, args.pcode, args.offindex)
    if args.command == "record":
        with args.ledger.open("xb") as stream:
            stream.write(result)
    elif bounded.sha256(result) != LEDGER_SHA256 or bounded.read_lf(args.ledger) != result:
        raise ValueError("The compact ledger differs from the pinned original E9835 proof")
    print(f"{EVIDENCE}: {ROWS} exact rows, sha256 {bounded.sha256(result)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
