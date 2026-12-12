#!/usr/bin/env python3
"""Reproduce the E9803 original-code lazy import contracts and apply their grades."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from tools.research import libmpr_process_scope as scope
from tools.research.cpmap_shards import atomic_write

EVIDENCE = "E9803"
LEDGER = scope.MAP / "lazy-binding-contracts.jsonl"
LEDGER_SHA256 = "9188d89127f2c83be95e47d39f243ad18124d85f8fe6aaee6edaa4dd9f5005cb"
SCOPE_LEDGER_SHA256 = "8b935b779ffe63675f507888a5395c18b624b87dd5082170257fd207f6237e7b"
ROWS = 566
PROMOTIONS = 560


def ledger_text(rows: list[dict]) -> str:
    return "".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n" for row in rows)


def pinned_rows(path: Path, expected_sha256: str) -> list[dict]:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise SystemExit(f"{path.name}: ledger SHA-256 differs from {EVIDENCE}")
    return [json.loads(line) for line in raw.splitlines()]


def promotion_symbols(ledger: Path = LEDGER) -> set[str]:
    header, *rows = pinned_rows(ledger, LEDGER_SHA256)
    if header["evidence"] != EVIDENCE or header["schema"] != "libmpr-lazy-binding-v1" or len(rows) != ROWS:
        raise SystemExit("Incorrect lazy binding contract ledger")
    _, *imports = pinned_rows(scope.LEDGER, SCOPE_LEDGER_SHA256)
    by_index = {item["dynsym"]: item for item in imports}
    seen = set()
    supported = set()
    outcomes = Counter()
    for row in rows:
        item = by_index[row["dynsym"]]
        if (row["dynsym"] in seen or int(item["slot"], 16) != row["got_rva"]
                or item["prov"] != row["provider"]):
            raise SystemExit(f"Lazy binding receipt disagrees with E2752 at slot {row['slot']}")
        seen.add(row["dynsym"])
        if row["provider"] is None:
            if item["bind"] != "GLOBAL" or item["defs"] or row["terminal_status"] != 127:
                raise SystemExit(f"Unverified missing-symbol outcome at slot {row['slot']}")
            outcomes["fatal"] += 1
        else:
            outcomes["bound"] += 1
        # A mixed row also represents data relocations that this replay did not exercise.
        if not item["rel_dyn"]:
            supported.add(item["sym"])
    if outcomes != {"bound": 279, "fatal": 287} or len(supported) != PROMOTIONS:
        raise SystemExit("Unexpected cohort in the lazy binding contract ledger")
    return supported


def apply(ledger: Path = LEDGER, shard_dir: Path = scope.SHARDS) -> int:
    missing = promotion_symbols(ledger)
    updates = {}
    promoted = 0
    for path in sorted(shard_dir.glob("M*.json")):
        shard = json.loads(path.read_bytes())
        changed = False
        for item in shard["imports"]:
            if item["symbol"] not in missing:
                continue
            missing.remove(item["symbol"])
            if item["state"] == "SPEC_READY" and EVIDENCE in item["evidence"]:
                continue
            if item["state"] not in ("LOCATED", "DECOMPILED") or not item["evidence"] or EVIDENCE in item["evidence"]:
                raise SystemExit(f"{path.name}: unexpected prior grade for {item['symbol']}")
            item["state"] = "SPEC_READY"
            item["evidence"].append(EVIDENCE)
            promoted += 1
            changed = True
        if changed:
            updates[path] = json.dumps(shard, indent=2) + "\n"
    if missing:
        raise SystemExit(f"Replayed imports are missing from the shards: {sorted(missing)}")
    for path, output in updates.items():
        atomic_write(path, output)
    return promoted


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "verify", "apply"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--out", type=Path, default=LEDGER)
    parser.add_argument("--reverse", action="store_true", help="replay the slots in reverse order")
    args = parser.parse_args(argv)
    if args.command == "apply":
        print(f"Lazy-only import grades promoted: {apply(args.out)}")
        return 0

    from tools.research import libmpr_binding_replay

    rows = libmpr_binding_replay.build(args.tree, reverse=args.reverse)
    output = ledger_text(rows)
    if args.command == "build":
        with args.out.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(output)
    elif args.out.read_text(encoding="utf-8") != output:
        raise SystemExit("Reproduced lazy binding contracts differ from the ledger")
    print(f"Verified {len(rows) - 1} original lazy slot replays")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
