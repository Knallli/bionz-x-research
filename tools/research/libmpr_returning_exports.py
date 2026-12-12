"""Verify E9850 complete original returning exports at two pinned layouts."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from tools.research import elf_leaf_specs as specs
from tools.research import elf_linked_specs as linked
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_iflog_contracts as indexed
from tools.research import libmpr_m9r_pcode as bounded
from tools.research import libmpr_object_family_contracts as monitor
from tools.research import libmpr_process_scope as scope
from tools.research import libmpr_returning_enums as enums
from tools.research import libmpr_returning_monitor_flags as flags
from tools.research import libmpr_returning_object_state as state
from tools.research import libmpr_returning_record_config as recorder
from tools.research import libmpr_returning_thumbnail_commands as thumbnail

EVIDENCE = "E9850"
LEDGER = scope.MAP / "returning-export-contracts.jsonl"
LEDGER_SHA256 = "ca667735b7d6cdb8652fa680e243c82547ecd320eb44df91e82b6068e4746228"
ROWS = 28
LIBRARY = specs.LIBRARIES["libmpr"]
ENUMS = enums.AVI.keys() | enums.FLASH.keys() | {enums.SIMPLE_QUALITY, enums.CONTENT_QUALITY, enums.ASPECT, enums.DPOF}
FAMILIES = {"leaf-enum": ENUMS, "record-config": recorder.ENTRIES, "object-state": state.ENTRIES,
            "monitor-flags": flags.COMMANDS.keys(), "thumbnail-command": thumbnail.COMMANDS.keys()}


def direct_providers(image: linked.LinkedImage, index: specs.RowIndex, cfg: dict) -> dict[int, set[int]]:
    providers = {}
    remaining = set(cfg["calls"].values()) | set(cfg["tails"].values())
    if cfg["indirect_calls"] or cfg["plt"]:
        raise ValueError("An object-state row has an indirect or external provider")
    while remaining:
        address = min(remaining)
        remaining.remove(address)
        if address in providers:
            continue
        if address not in index.rows or len(providers) >= 24:
            raise ValueError("An original object-state provider lies outside the bounded index")
        own = linked.decode_row(image, address, address + index.extent(address))
        if own["indirect_calls"] or own["plt"]:
            raise ValueError("An original object-state provider has unknown behavior")
        providers[address] = set(own["insns"])
        remaining.update(own["calls"].values())
        remaining.update(own["tails"].values())
    return providers


def original_rows(image: linked.LinkedImage, database: Path, map_dir: Path) -> tuple[dict, dict]:
    addresses = set().union(*FAMILIES.values())
    original = xref.Image(image.target.data)
    entries = indexed.index_rows(original, database, addresses, symbol_prefix="_Z")
    index = specs.RowIndex(LIBRARY, image.target.data, database)
    export_states = {row["symbol"]: row for path in (map_dir / "shards").glob("M*.json")
                     for row in json.loads(path.read_bytes())["exports"]}
    prior = linked.recorded_halfwords(LIBRARY, image.target.data, map_dir)
    for row in export_states.values():
        if row["state"] == "SPEC_READY" and EVIDENCE not in row["evidence"]:
            start = int(row["vaddr"], 16)
            prior.update(range(start, start + row["size"], 2))
    for line in (map_dir / "linked-internal-spec-ready.jsonl").read_bytes().splitlines():
        row = json.loads(line)
        start = int(row["va"], 16)
        prior.update(range(start, start + row["index_size"], 2))
    bounded_rows = {}
    providers = {}
    claimed = set()
    for va, (size, symbol, domain) in sorted(entries.items()):
        export = export_states[symbol]
        if not (export["state"] == "DECOMPILED" or (export["state"] == "SPEC_READY" and EVIDENCE in export["evidence"])):
            raise ValueError(f"{va:#x}: unexpected prior grade for {symbol}")
        cfg = linked.decode_row(image, va, va + size)
        own = {pc for pc, width in cfg["insns"].items() for pc in range(pc, pc + width, 2)}
        if own.intersection(claimed | prior):
            raise ValueError(f"{va:#x}: original function body overlaps another proof")
        claimed.update(own)
        body = b"".join(image.read(pc, width) for pc, width in sorted(cfg["insns"].items()))
        graph = direct_providers(image, index, cfg) if va in state.ENTRIES else {}
        providers.update(graph)
        bounded_rows[va] = {"va": va, "cfg": cfg, "export": export, "domain": domain, "graph": list(graph),
                            "code_sha256": sha256(body).hexdigest(), "code_halfwords": len(own)}
    return bounded_rows, providers


def replay_layout(tree: Path, rows: dict, providers: dict, base: int, reverse: bool) -> dict[str, dict]:
    results = {}
    image = linked.LinkedImage(tree, linked.TARGETS["libmpr"], target_base=base)
    for family, addresses in FAMILIES.items():
        if family in ("monitor-flags", "thumbnail-command"):
            machine = monitor.Machine(tree, base)
            machine.init_thread_table()
            machine.init_monitor()
            examine = flags.verify_command if family == "monitor-flags" else thumbnail.replay
            results[family] = {va: examine(machine, va, reverse) for va in sorted(addresses, reverse=reverse)}
        else:
            machine = enums.OriginalMachine(image)
            if family == "leaf-enum":
                oracle = enums.Oracles(image)
                results[family] = {va: enums.check(machine, rows[va], oracle, reverse)
                                   for va in sorted(addresses, reverse=reverse)}
            else:
                machine.provider_starts = providers
                examine = recorder.examine if family == "record-config" else state.test_body
                results[family] = {va: examine(machine, rows[va], reverse) for va in sorted(addresses, reverse=reverse)}
    return results


def build(tree: Path, database: Path, map_dir: Path = scope.MAP, *, reverse: bool = False) -> bytes:
    target = linked.LinkedImage(tree, linked.TARGETS["libmpr"])
    rows, providers = original_rows(target, database, map_dir)
    observed = {family: defaultdict(dict) for family in FAMILIES}
    for base in reversed(enums.BASES) if reverse else enums.BASES:
        layout = replay_layout(tree, rows, providers, base, reverse)
        for family, group in layout.items():
            for va, receipt in group.items():
                observed[family][va][f"{base:#x}"] = receipt
    header = {"evidence": EVIDENCE, "schema": "libmpr-returning-export-cohort-v1", "image_sha256": target.target.sha256,
              "new_exports": ROWS, "new_functions": ROWS, "source_receipts": {}, "shards": Counter(),
              "scoped_only": sorted(enums.FLASH), "cases_per_layout": 0}
    ledger = []
    for family, exports in observed.items():
        old_format = json.dumps(exports, sort_keys=True, indent=2) + "\n"
        header["source_receipts"][family] = sha256(old_format.encode()).hexdigest()
        for address, receipts in exports.items():
            if address in enums.FLASH:
                continue
            row = rows[address]
            header["shards"][row["domain"]] += 1
            header["cases_per_layout"] += next(iter(receipts.values()))["cases"]
            ledger.append({"va": address, "export": row["export"]["symbol"], "size": row["export"]["size"],
                           "family": family, "shard": row["domain"], "code_sha256": row["code_sha256"],
                           "code_halfwords": row["code_halfwords"], "layouts": receipts})
    if len(ledger) != ROWS:
        raise ValueError("The uniquely admitted E9850 roster differs")
    return (bounded.line(header) + "".join(map(bounded.line, sorted(ledger, key=lambda row: row["va"])))).encode()


def read_ledger(path: Path = LEDGER) -> tuple[dict, list[dict]]:
    raw = bounded.read_lf(path)
    if sha256(raw).hexdigest() != LEDGER_SHA256:
        raise ValueError(f"Unexpected {EVIDENCE} original export ledger")
    header, *rows = map(json.loads, raw.splitlines())
    return header, rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("verify",))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--db", type=Path, default=indexed.DATABASE)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    header, _rows = read_ledger()
    if build(args.tree, args.db, reverse=args.reverse) != bounded.read_lf(LEDGER):
        raise ValueError("Original E9850 results differ from the compact ledger")
    print(f"{EVIDENCE}: {header['new_exports']} exact exports and {header['cases_per_layout']} original cases per layout verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
