#!/usr/bin/env python3
"""Verify E9854 complete original recorder-control application contracts."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

from tools.research import cpmap_shards
from tools.research import elf_linked_specs as linked
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_iflog_contracts as indexed
from tools.research import libmpr_logger_application_fallbacks as fallbacks
from tools.research import libmpr_logger_application_limit as limit
from tools.research import libmpr_logger_application_mixed as mixed
from tools.research import libmpr_logger_application_records as records
from tools.research import libmpr_logger_application_source as source
from tools.research import libmpr_original_logger as original
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9854"
LEDGER = scope.MAP / "logger-application-contracts.jsonl"
LEDGER_SHA256 = "7c539091d61287c8ee6a8bbc74e9f68362c69a77486f06a02df12bd9141a04f8"
SHARD = scope.MAP / "shards/M1B_mprif_feacore_api.json"
PREVIOUS_SPEC = {
    0x530718: "E2908", 0x53079C: "E2908", 0x530820: "E2908",
    0x530924: "E2907", 0x5309B0: "E2907", 0x530F18: "E2913", 0x5311E4: "E2743",
}
RECORD_CORE = records.SELECTORS.keys() | records.LOOP.keys() | {records.OUC, records.ARI}


def digest(value: bytes) -> str:
    return sha256(value).hexdigest()


def encode(value) -> bytes:
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), sort_keys=True).encode("ascii") + b"\n"


def verify_layout(bridge, database: Path, reverse: bool) -> dict:
    proof = {}

    def add(group, rows):
        for row in rows:
            address = row["va"]
            if address in proof:
                raise ValueError(f"{address:#x}: duplicate original function receipt")
            proof[address] = (group, row)

    add("fallback", fallbacks.verify_layout(bridge, database, reverse))
    add("mixed", mixed.verify_layout(bridge, database, reverse))
    families = {outer: (outer, config[1], config[3]) if config[3] in RECORD_CORE else (outer, config[1])
                for outer, config in records.CONFIG.items()}
    regular = {address for family in families.values() for address in family}
    index = indexed.index_rows(bridge.raw, database, regular | set(limit.ROOTS) | set(source.ROOTS),
                               symbol_prefix=("_ZN5MprIf", "_ZN5FeaIf", "_ZN7FeaCore"))
    for outer in sorted(families, reverse=reverse):
        layers = tuple(enumerate(families[outer]))
        if reverse:
            layers = layers[::-1]
        add("record", (records.verify_one(bridge, reverse, outer, index[address], depth)
                       for depth, address in layers))
    for group, module in (("limit", limit), ("source", source)):
        layers = range(len(module.ROOTS))
        if reverse:
            layers = layers[::-1]
        add(group, (module.examine(bridge, reverse, depth, index) for depth in layers))
    return proof


def build(tree: Path, database: Path, reverse: bool = False) -> bytes:
    bases = indexed.PROVIDER_BASES
    states = {int(row["vaddr"], 16): row for row in cpmap_shards.load_shard(SHARD)["exports"]}
    outputs = {}
    raw = None
    for provider_base in reversed(bases) if reverse else bases:
        bridge = mixed.Mixer(tree, provider_base)
        raw = bridge.raw
        outputs[bridge.mpr] = verify_layout(bridge, database, reverse)
    if set(outputs) != set(indexed.EXPECTED_MPR_BASES):
        raise ValueError("The two original libmpr linkage layouts differ")
    left, right = indexed.EXPECTED_MPR_BASES
    if outputs[left].keys() != outputs[right].keys() or raw is None:
        raise ValueError("The original function sets differ across linkage layouts")
    decoder = xref.FlowDecoder(raw)
    prior = linked.recorded_halfwords("libmpr", raw.data, scope.MAP)
    for path in sorted((scope.MAP / "shards").glob("M*.json")):
        for row in cpmap_shards.load_shard(path)["exports"]:
            if row["state"] == "SPEC_READY" and EVIDENCE not in row["evidence"]:
                start = int(row["vaddr"], 16)
                prior.update(range(start, start + row["size"], 2))
    for line in (scope.MAP / "linked-internal-spec-ready.jsonl").read_bytes().splitlines():
        row = json.loads(line)
        start = int(row["va"], 16)
        prior.update(range(start, start + row["index_size"], 2))
    header = {"kind": "meta", "schema": "libmpr-logger-application-v1", "evidence": EVIDENCE,
              "image_sha256": digest(raw.data), "linked_sets": [original.LINKED_SETS_BY_PROVIDER_BASE[base] for base in bases],
              "cases_per_layout": sum(receipt["cases"] for _, receipt in outputs[left].values())}
    ledger = [encode(header)]
    promoted = 0
    claimed = set()
    for va in sorted(outputs[left]):
        group, first = outputs[left][va]
        second_group, second = outputs[right][va]
        if group != second_group or set(first) != set(second):
            raise ValueError(f"{va:#x}: original receipt shape differs across linkage layouts")
        hashes = ("receipt_sha256", "result_sha256")
        shared = {key: value for key, value in first.items() if key not in hashes}
        if shared != {key: value for key, value in second.items() if key not in hashes}:
            raise ValueError(f"{va:#x}: original coverage differs across linkage layouts")
        entry = states.get(va)
        if (entry is None or entry["symbol"] != first["export"] or entry["size"] != first["size"]
                or first["function_shard"] != "M1B"):
            raise ValueError(f"{va:#x}: exact M1B grade ownership differs")
        prior_evidence = PREVIOUS_SPEC.get(va)
        if prior_evidence:
            if entry["state"] != "SPEC_READY" or prior_evidence not in entry["evidence"]:
                raise ValueError(f"{va:#x}: the earlier exact SPEC_READY proof differs")
        else:
            if entry["state"] != "DECOMPILED" and not (entry["state"] == "SPEC_READY" and EVIDENCE in entry["evidence"]):
                raise ValueError(f"{va:#x}: another grade change overlaps this exact address")
            promoted += 1
        flow = decoder.decode(va, va + first["size"], True)
        if not flow.insns or flow.unresolved_tables:
            raise ValueError(f"{va:#x}: exact owned instructions could not be decoded")
        own = {pc for start, ins in flow.insns.items() for pc in range(start, start + ins.size, 2)}
        if own & claimed or (prior_evidence is None and own & prior):
            raise ValueError(f"{va:#x}: this proof overlaps an already graded original function")
        claimed.update(own)
        original_body = b"".join(raw.read(pc, ins.size) for pc, ins in sorted(flow.insns.items()))
        trace_digests = [next(row[key] for key in hashes if key in row) for row in (first, second)]
        ledger.append(encode({"kind": "function", "group": group, **shared, "body_sha256": digest(original_body),
                              "receipt_sha256_by_layout": trace_digests, "prior_spec_evidence": prior_evidence}))
    if promoted != 47 or len(ledger) - 1 != 54:
        raise ValueError("The exact E9854 function census differs")
    return b"".join(ledger)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("verify", "build"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--db", type=Path, default=indexed.DATABASE)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    if (args.action == "build") != (args.out is not None):
        parser.error("--out is required only for build")
    actual = build(args.tree, args.db, args.reverse)
    if args.action == "build":
        with args.out.open("xb") as output:
            output.write(actual)
    else:
        expected = LEDGER.read_bytes()
        if digest(expected) != LEDGER_SHA256 or actual != expected:
            raise SystemExit("E9854 original logger application receipts differ from the pinned ledger")
    print(f"E9854 verified 54 exact original bodies, including 47 M1B grade pairs, SHA-256 {digest(actual)}")


if __name__ == "__main__":
    main()
