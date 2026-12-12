#!/usr/bin/env python3
"""Verify the E9805 export replays and preview their map promotions."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sqlite3

from tools.research import elf_leaf_specs as specs
from tools.research import elf_linked_specs as linked
from tools.research import libmpr_export_tables as tables
from tools.research import libmpr_process_scope as scope
from tools.research import thumb_dag_contract as dag
from tools.research import thumb_leaf_contract as leaf
from tools.research import thumb_leaf_replay as replay

EVIDENCE = "E9805"
SCHEMA = "libmpr-export-contracts-v1"
BASES = (0x02000000, 0x06000000)
DATABASE = scope.ROOT / "artifacts/analysis/libmpr-map/libmpr_map.sqlite"
LEDGER = scope.MAP / "export-contracts.jsonl"
LEDGER_SHA256 = "2e17a171276ff4be2380703e5d0dd3f97f57d0918954275e3181c97aa0ecc186"
LIBRARY = specs.LIBRARIES["libmpr"]
LIMITS = dag.DagLimits(max_paths=160, max_events=512, max_expression_nodes=480)
SYMBOLIC = "symbolic-independent-original-replay"
TABLE = "bounded-immutable-table-projection"
FUNCTIONS = 68
EXPORTS = 72


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def read_ledger(path: Path = LEDGER) -> tuple[dict, list[dict]]:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if digest(raw) != LEDGER_SHA256:
        raise ValueError(f"{path.name}: ledger SHA-256 differs from {EVIDENCE}")
    header, *rows = [json.loads(line) for line in raw.splitlines()]
    if (header["evidence"], header["schema"], header["image_sha256"]) != (
        EVIDENCE, SCHEMA, LIBRARY.image_sha256,
    ):
        raise ValueError("invalid export contract header")
    if len(rows) != FUNCTIONS or sum(len(row["symbols"]) for row in rows) != EXPORTS:
        raise ValueError("invalid export contract population")
    if sorted({row["va"] for row in rows}) != [row["va"] for row in rows]:
        raise ValueError("export start addresses must be unique and sorted")
    return header, rows


def check_index(database: Path, header: dict, rows: list[dict],
                data: bytes | None = None) -> dict[str, str]:
    with sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True) as db:
        meta = dict(db.execute("SELECT key, value FROM meta"))
        if meta["image_sha256"] != header["image_sha256"]:
            raise ValueError("the map index has a different image identity")
        functions = dict(
            (va, (name, shard))
            for va, name, shard in db.execute("SELECT vaddr, name, domain FROM functions")
        )
        exports = dict(
            (symbol, (va, size, shard))
            for symbol, va, size, shard in db.execute("SELECT symbol, vaddr, size, domain FROM exports")
        )
    entries = {entry.va: entry for entry in specs.exported_entries(data)} if data is not None else None
    declared_symbols = {symbol for row in rows for symbol in row["symbols"]}
    if len(declared_symbols) != EXPORTS:
        raise ValueError("a symbol is owned by multiple functions")
    for row in rows:
        va, size = row["va"], row["size"]
        name, shard = functions[va]
        if name not in row["symbols"] or shard != row["function_shard"]:
            raise ValueError(f"function ownership differs at {va:#x}")
        indexed = {(exports[symbol][0], exports[symbol][1]) for symbol in row["symbols"]}
        if indexed != {(va, size)}:
            raise ValueError(f"export size or address differs at {va:#x}")
        if entries is not None:
            entry = entries[va]
            if not entry.thumb or entry.size != size or list(entry.symbols) != row["symbols"]:
                raise ValueError(f"ELF export aliases differ at {va:#x}")
    return {symbol: exports[symbol][2] for symbol in declared_symbols}


def check_relative_literals(image: linked.LinkedImage, deriver, contract) -> list:
    """Admit only linked, immutable R_ARM_RELATIVE pointer words."""
    normalized = []
    slots = {place for _entry, place, _name in deriver.plt_calls}
    for insn in contract.body.insns.values():
        if insn.address in deriver.stub_insns:
            continue
        if specs._reads_pc_value(insn):
            raise leaf.Reject("load-base-dependent", f"{insn.address:#x} {insn.text}")
        if image.relocated(insn.address, insn.size):
            raise leaf.Reject("relocated-code", f"{insn.address:#x}")
    for address, size in contract.literals:
        if address in slots and size == 4:
            continue
        home = image.region(address, size)
        if home is None or home.flags & specs.PF_W:
            raise leaf.Reject("literal-outside-read-only-segment", f"{address:#x}")
        if not image.relocated(address, size):
            continue
        reloc = image.places.get(address, {})
        value = reloc.get("value", 0)
        pointed = image.region(value)
        if not (size == 4 and address % 4 == 0
                and reloc.get("applied") is True
                and reloc.get("type") == linked.R_ARM_RELATIVE
                and reloc.get("module") == image.target.soname
                and pointed is not None
                and pointed.module == home.module == image.target.soname
                and not (pointed.flags & specs.PF_W)):
            raise leaf.Reject("non-immutable-relative-literal", f"{address:#x}")
        normalized.append((image.where(address), image.where(value)))
    return normalized


def check_image_accesses(image: linked.LinkedImage, contract) -> None:
    """The symbolic fixture generator may materialise caller data only."""
    def region_constant(expr):
        if not isinstance(expr, tuple):
            return False
        if expr[0] in ("c", "sum") and image.region(expr[1]) is not None:
            return True
        if expr[0] == "sum":
            return any(region_constant(term) for term, _coefficient in expr[2])
        return any(region_constant(point) for point in expr[1:])

    pending = [contract.tree]
    while pending:
        segment = pending.pop()
        for event in segment.events:
            if not event.frame and region_constant(event.address):
                raise leaf.Reject("fixed-image-address-needs-oracle", f"{event.address!r}")
        if isinstance(segment.end, leaf.Branch):
            pending.extend(side for side in (segment.end.if_true, segment.end.if_false)
                           if side is not leaf.PRUNED)


def replay_symbolic(row: dict, image: linked.LinkedImage) -> dict:
    va = row["va"]
    start = image.target.base + va
    end = start + row["size"]
    found, deriver = linked.derive_linked(image, start, end, LIMITS)
    contract = found.contract
    literals = check_relative_literals(image, deriver, contract)
    check_image_accesses(image, contract)
    proof = replay.prove(image, start, end, seed=va, limits=LIMITS, contract=contract)
    return proof_record(found, proof, image, start, end, literals)


def proof_record(found: dag.DagContract, proof: replay.Proof, image: linked.LinkedImage,
                 start: int, end: int, relative_literals: list) -> dict:
    """Collect original-code ownership and the exact replay digest."""
    return {
        "relative_literals": relative_literals,
        "callee_entries": [image.where(callee) for callee in found.callees],
        "own_halfwords": sorted({
            word - image.target.base
            for insn in found.contract.body.insns.values() if start <= insn.address < end
            for word in range(insn.address, insn.end, 2)
        }),
        "proof": proof.receipt,
        "run": {
            "linked_set_sha256": image.set_sha256,
            "proof_sha256": proof.receipt_sha256,
        },
    }


def symbolic_summary(result: dict) -> dict:
    """Keep enough information to restate the result and regenerate its full receipt."""
    proof = result["proof"]
    return {
        "contract": proof["contract"],
        "body_sha256": proof["body_sha256"],
        "paths": proof["paths"],
        "cases": sum(proof["cases"].values()),
        "accesses_compared": proof["accesses_compared"],
        "callee_entries": result["callee_entries"],
        "relative_literals": [list(pair) for pair in result["relative_literals"]],
    }


def check_replay(row: dict, result: dict, base: int) -> None:
    va = row["va"]
    if row["method"] == TABLE:
        common = {key: result[key] for key in ("contract", "code_coverage", "body_sha256")}
    else:
        common = symbolic_summary(result)
        if base != BASES[0]:
            # Rendered addresses are layout-specific. The complete rebased contract,
            # including every actual value, is pinned by its run digest.
            del common["contract"]
    for key, value in common.items():
        if row[key] != value:
            raise ValueError(f"{va:#x}: replay changed {key} at base {base:#x}")
    if row["own_halfwords"] != result["own_halfwords"]:
        raise ValueError(f"{va:#x}: instruction ownership changed")
    if row["runs"][str(base)] != result["run"]:
        raise ValueError(f"{va:#x}: replay receipt changed at base {base:#x}")


def known_proof_halfwords(image: linked.LinkedImage, shards: Path) -> set[int]:
    """Previously graded instruction ownership, excluding this cohort."""
    occupied = linked.recorded_halfwords(LIBRARY, image.target.data, scope.MAP)
    for path in sorted(shards.glob("M*.json")):
        shard = json.loads(path.read_bytes())
        for row in shard["exports"]:
            if row["state"] == "SPEC_READY" and EVIDENCE not in row["evidence"]:
                va = int(row["vaddr"], 16)
                occupied.update(range(va, va + row["size"], 2))
    internal = scope.MAP / "linked-internal-spec-ready.jsonl"
    for line in internal.read_bytes().splitlines():
        proof = json.loads(line)
        va = int(proof["va"], 16)
        occupied.update(range(va, va + proof["index_size"], 2))
    return occupied


def verify(tree: Path, database: Path, ledger: Path, shards: Path, *, reverse: bool = False) -> dict:
    header, rows = read_ledger(ledger)
    counts = Counter()
    for base in reversed(BASES) if reverse else BASES:
        image = linked.LinkedImage(tree, "libmpr.so", target_base=base)
        if header["linked_sets"][str(base)] != image.set_sha256:
            raise ValueError("the relocated image differs from the E9805 linked set")
        linked.check_providers(image, scope.MAP)
        check_index(database, header, rows, image.target.data)
        occupied = known_proof_halfwords(image, shards)
        machine = tables.TableMachine(image)
        negative_control = True
        for row in reversed(rows) if reverse else rows:
            if row["method"] == SYMBOLIC:
                result = replay_symbolic(row, image)
            elif row["method"] == TABLE:
                result = tables.replay_table(machine, row, reverse=reverse,
                                             negative_control=negative_control)
                negative_control = False
            else:
                raise ValueError(f"{row['va']:#x}: unknown replay method")
            check_replay(row, result, base)
            halves = set(row["own_halfwords"])
            if not halves or min(halves) != row["va"] or max(halves) >= row["va"] + row["size"]:
                raise ValueError(f"{row['va']:#x}: invalid instruction ownership")
            if occupied & halves:
                raise ValueError(f"{row['va']:#x}: overlaps another proof")
            occupied.update(halves)
            counts[row["method"]] += 1
    return dict(counts)


def plan(ledger: Path, database: Path, shards: Path, preview_dir: Path | None = None) -> dict:
    header, rows = read_ledger(ledger)
    domains = check_index(database, header, rows)
    by_symbol = {symbol: row for row in rows for symbol in row["symbols"]}
    pending, applied = set(), set()
    seen = set()
    proposed = {}
    updates = {}
    for path in sorted(shards.glob("M*.json")):
        shard = json.loads(path.read_bytes())
        if shard["image_sha256"] != header["image_sha256"]:
            raise ValueError(f"{path.name}: wrong image")
        proposed[shard["domain"]] = (path.name, shard)
        promoted = []
        for item in shard["exports"]:
            name = item["symbol"]
            if name not in by_symbol:
                continue
            row = by_symbol[name]
            if (name in seen or int(item["vaddr"], 16) != row["va"]
                    or item["size"] != row["size"] or domains[name] != shard["domain"]):
                raise ValueError(f"{path.name}: export identity differs for {name}")
            seen.add(name)
            if item["state"] == "SPEC_READY" and EVIDENCE in item["evidence"]:
                applied.add(row["va"])
                continue
            if (item["state"] != "DECOMPILED" or not item["evidence"]
                    or EVIDENCE in item["evidence"]):
                raise ValueError(f"{path.name}: unexpected prior grade for {name}")
            pending.add(row["va"])
            promoted.append(name)
            item["state"] = "SPEC_READY"
            item["evidence"].append(EVIDENCE)
        if promoted:
            updates[shard["domain"]] = {"exports": sorted(promoted)}
    if seen != by_symbol.keys():
        raise ValueError("an E9805 export is absent from the shard data")
    if pending & applied:
        raise ValueError("same-address aliases have inconsistent prior grades")
    pending_rows = Counter(row["function_shard"] for row in rows if row["va"] in pending)
    applied_shards = {row["function_shard"] for row in rows if row["va"] in applied}
    if pending_rows.keys() & applied_shards:
        raise ValueError("function promotions are incomplete within a shard")
    for domain, size in sorted(pending_rows.items()):
        functions = proposed[domain][1]["functions"]
        if functions["decompiled"] < size:
            raise ValueError(f"{domain}: insufficient DECOMPILED function rows")
        before = {key: functions[key] for key in ("decompiled", "spec_ready")}
        functions["decompiled"] -= size
        functions["spec_ready"] += size
        after = {key: functions[key] for key in before}
        updates.setdefault(domain, {})["functions"] = {
            "before": before, "after": after,
            "vas": [f"{row['va']:#010x}" for row in rows
                    if row["va"] in pending and row["function_shard"] == domain],
        }
    if preview_dir is not None:
        preview_dir.mkdir()
        for filename, shard in proposed.values():
            (preview_dir / filename).write_text(
                json.dumps(shard, indent=2) + "\n", encoding="utf-8", newline="\n"
            )
    return {
        "evidence": EVIDENCE,
        "exports": sum(len(details.get("exports", ())) for details in updates.values()),
        "functions": len(pending),
        "shards": dict(sorted(updates.items())),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("verify", "plan"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--db", type=Path, default=DATABASE)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--shards", type=Path, default=scope.SHARDS)
    parser.add_argument("--reverse", action="store_true", help="replay in reverse order")
    parser.add_argument("--preview-dir", type=Path, help="write proposed copies in a new directory")
    args = parser.parse_args(argv)
    if args.command == "plan":
        print(json.dumps(plan(args.ledger, args.db, args.shards, args.preview_dir), indent=2))
    else:
        if args.preview_dir is not None:
            parser.error("--preview-dir is only valid for plan")
        counts = verify(args.tree, args.db, args.ledger, args.shards, reverse=args.reverse)
        print(f"Verified {EXPORTS} exports at {FUNCTIONS} addresses at each of {len(BASES)} bases")
        print(counts)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
