"""Build and check the E9651 overlay for bounded libmpr M9R decompilation."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

from project_paths import PROJECT_ROOT
from tools.research.cpmap_shards import atomic_write

MAP = PROJECT_ROOT / "docs/libmpr-map"
INDEX = "bounded-pcode-index.json"
EVIDENCE = "E9651"
IMAGE_SHA256 = "40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12"
CFG_SHA256 = "31a3b0dba6dc102e7ac5fe3985e2235351ca692aeef9b906431af15a2d302772"
PART_ROWS = 4096
SHARD = "M9R_residue.json"
ALIAS_WARNING = "WARNING: Globals starting with '_' overlap smaller symbols at the same address"
CALL = {"CALL", "CALLIND"}
REFUSED = {"BRANCHIND", "CALLOTHER"}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_lf(path: Path) -> bytes:
    return path.read_bytes().replace(b"\r\n", b"\n")


def line(row: dict | list) -> str:
    return json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n"


def census(tree: Path, database: Path, out: Path) -> Counter:
    """Independently verify entry witnesses and decode the exact original row extents."""
    from tools.research import elf_entry_witness_located as entry
    from tools.research import elf_leaf_specs as specs
    from tools.research import elf_linked_specs as linked
    from tools.research import libmpr_object_replay as history

    image = linked.LinkedImage(tree, linked.TARGETS["libmpr"])
    library = specs.LIBRARIES["libmpr"]
    index = specs.RowIndex(library, image.target.data, database)
    elf = specs.ElfImage(image.target.data)
    elf.place_set = set(elf.relative_places)
    _, cold = history.read_ledger(MAP)
    witnesses = {}
    for evidence in entry.RECORDS:
        _, rows = entry.read_ledger(MAP, evidence)
        for address, detail, shard in rows:
            va = int(address, 16)
            if shard != "M9R" or va in witnesses:
                raise SystemExit(f"Incorrect or duplicate witness for {address}")
            witnesses[va] = evidence, detail

    totals = Counter()
    with out.open("x", encoding="utf-8", newline="\n") as stream:
        for old in cold:
            if old[1] != "L":
                continue
            va = int(old[0], 16)
            if va not in witnesses:
                totals["missing-witness"] += 1
                continue
            evidence, witness = witnesses[va]
            entry.check_witness(image, elf, va, witness)
            size = index.extent(va)
            try:
                decoded = linked.decode_row(image, va, va + size)
            except linked.leaf.Reject as reject:
                totals[reject.reason] += 1
                continue
            body = b"".join(image.read(pc, n) for pc, n in sorted(decoded["insns"].items()))
            decoded.update(va=va, size=size, witness=witness, witness_evidence=evidence,
                           old_profiles=old[-1], body_sha256=sha256(body))
            stream.write(line(decoded))
            totals["decoded"] += 1
    if sha256(read_lf(out)) != CFG_SHA256:
        raise SystemExit(f"The independently decoded cohort differs: {out}")
    return totals


def admit(expected: dict, result: dict) -> str:
    """Require both decoders and an explicit high p-code representation of the boundaries."""
    if result['stop'] != 'decompiled':
        return result['stop']
    if result['body_sha256'] != expected['body_sha256']:
        return 'original-instruction-digest'
    if result['warning']:
        return 'decompiler-diagnostic'
    c = result['c'].replace(ALIAS_WARNING, '')
    if any(fragment in c for fragment in ('WARNING:', 'halt_baddata', 'unaff_', 'in_FIQ_', 'in_IRQ_')):
        return 'incomplete-c'
    flow = result['flows']
    for key, edge in (('calls', 'call'), ('plt', 'call'), ('branches', 'jump'), ('tails', 'jump')):
        for site, target in expected[key].items():
            record = flow.get(site, {})
            if not record.get(edge) or record.get('targets') != [target]:
                return f'raw-{key}'
    for site in expected['indirect_calls']:
        record = flow.get(str(site), {})
        if not record.get('call') or not record.get('computed'):
            return 'raw-indirect-calls'
    for site in expected['returns']:
        record = flow.get(str(site), {})
        if not (record.get('terminal') or record.get('computed')):
            return 'raw-returns'
    insns = {int(pc) for pc in expected['insns']}
    blocks = {block['index'] for block in result['blocks']}
    for block in result['blocks']:
        if block['start'] not in insns or not blocks.issuperset(block['successors']):
            return 'unknown-pcode-block'
    operations = defaultdict(set)
    op_ids = {(op['pc'], op['sequence']) for op in result['ops']}
    for op in result['ops']:
        if op['pc'] not in insns or op['block'] not in blocks or op['op'] in REFUSED:
            return 'unsupported-pcode-coordinate-or-op'
        for node in op['in']:
            if len(node) not in (3, 5) or node[2] <= 0 or (len(node) == 5 and tuple(node[3:]) not in op_ids):
                return 'unknown-pcode-definition'
        operations[op['pc']].add(op['op'])
    sites = {*map(int, expected['calls']), *map(int, expected['plt']), *map(int, expected['tails']),
             *expected['indirect_calls']}
    if any(not operations[site] & CALL for site in sites):
        return 'pcode-call-cut'
    if any('CBRANCH' not in operations[int(site)] for site in expected['branches']
           if int(site) in expected['conditional']):
        return 'pcode-conditional-cut'
    if any('RETURN' not in operations[site] for site in expected['returns']):
        return 'pcode-return-cut'
    if not any('RETURN' in ops for ops in operations.values()):
        return 'pcode-no-return'
    return 'accepted'


def records(cfg: Path, receipts: Path, cfg_sha256: str = CFG_SHA256) -> tuple[Counter, list[list]]:
    raw = read_lf(cfg)
    if sha256(raw) != cfg_sha256:
        raise SystemExit(f"Incorrect CFG cohort: {cfg}")
    expected = {row["va"]: row for row in map(json.loads, raw.splitlines())}
    counts = Counter()
    accepted = []
    with receipts.open(encoding="utf-8") as stream:
        for text in stream:
            result = json.loads(text)
            va = result["va"]
            if va not in expected:
                raise SystemExit(f"Unexpected or duplicate receipt at {va:#x}")
            row = expected.pop(va)
            verdict = admit(row, result)
            counts[verdict] += 1
            if verdict != "accepted":
                continue
            ops = Counter(op["op"] for op in result["ops"])
            payload = line([result["blocks"], result["ops"]])
            accepted.append([f"0x{va:08x}", row["body_sha256"], sha256(payload.encode()),
                             len(result["blocks"]), len(result["ops"]), ops["LOAD"], ops["STORE"],
                             ops["CALL"] + ops["CALLIND"], ops["CBRANCH"], ops["RETURN"]])
    if expected:
        raise SystemExit(f"Missing {len(expected)} decompilation receipts")
    return counts, sorted(accepted)


def render(counts: Counter, rows: list[list], map_dir: Path) -> dict[str, str]:
    parts = {}
    index = {"schema": "libmpr-bounded-pcode-v1", "evidence": EVIDENCE,
             "image_sha256": IMAGE_SHA256, "cfg_sha256": CFG_SHA256,
             "object_index_sha256": sha256(read_lf(map_dir / "linked-internal-object-index.json")),
             "rows": len(rows), "verdicts": dict(counts), "state": "DECOMPILED", "parts": []}
    for n, start in enumerate(range(0, len(rows), PART_ROWS), 1):
        entries = rows[start:start + PART_ROWS]
        name = f"bounded-pcode-M9R-{n:02d}.jsonl"
        parts[name] = "".join(map(line, entries))
        index["parts"].append({"file": name, "sha256": sha256(parts[name].encode()),
                               "rows": len(entries), "first": entries[0][0], "last": entries[-1][0]})
    return {**parts, INDEX: json.dumps(index, indent=2, sort_keys=True) + "\n"}


def graded_addresses(map_dir: Path, historical_rows: list[list]) -> set[str]:
    """Validate tracked overlay identity, address membership, and absence of duplicate rows."""
    path = map_dir / INDEX
    if not path.exists():
        return set()
    index = json.loads(path.read_bytes())
    if (index["schema"] != "libmpr-bounded-pcode-v1" or index["evidence"] != EVIDENCE
            or index["image_sha256"] != IMAGE_SHA256 or index["cfg_sha256"] != CFG_SHA256
            or index["state"] != "DECOMPILED"
            or index["object_index_sha256"] != sha256(read_lf(map_dir / "linked-internal-object-index.json"))):
        raise SystemExit("Incorrect M9R decompilation overlay identity")
    located = {row[0] for row in historical_rows if row[1] == "L"}
    vas = []
    for part in index["parts"]:
        name = part["file"]
        if name != Path(name).name or not name.startswith("bounded-pcode-M9R-"):
            raise SystemExit(f"Unexpected overlay filename: {name}")
        raw = read_lf(map_dir / name)
        if sha256(raw) != part["sha256"] or len(raw) >= 2 * 1024 * 1024:
            raise SystemExit(f"Incorrect overlay part: {name}")
        entries = [json.loads(text)[0] for text in raw.splitlines()]
        if len(entries) != part["rows"] or entries[:1] != [part["first"]] or entries[-1:] != [part["last"]]:
            raise SystemExit(f"Incorrect overlay row count or bounds: {name}")
        vas.extend(entries)
    if vas != sorted(set(vas)) or len(vas) != index["rows"] or not located.issuperset(vas):
        raise SystemExit("Overlay addresses do not form a unique subset of historical LOCATED rows")
    return set(vas)


def apply(map_dir: Path) -> int:
    from tools.research import libmpr_object_replay as history
    from tools.research import libmpr_m9r_pcode_continuation as continuation
    from tools.research import libmpr_m9r_contracts as proofs
    from tools.research import libmpr_m9r_unwind_entries as unwind_entries
    from tools.research import libmpr_m9r_entry_chains as entry_chains
    from tools.research import libmpr_m9r_arm_mode as arm_mode
    from tools.research import libmpr_m9r_guarded_tables as guarded_tables
    from tools.research import libmpr_m9r_vtable_entries as vtable_entries

    _, historical_rows = history.read_ledger(map_dir)
    addresses = graded_addresses(map_dir, historical_rows)
    count = len(addresses)
    additional = len(continuation.graded_addresses(map_dir, historical_rows, addresses))
    spec_ready = proofs.promotion_counts(map_dir, historical_rows)
    unwind = len(unwind_entries.graded_addresses(map_dir, historical_rows))
    chains = len(entry_chains.graded_addresses(map_dir, historical_rows))
    alternate_mode = len(arm_mode.graded_addresses(map_dir, historical_rows))
    tables = len(guarded_tables.graded_addresses(map_dir, historical_rows))
    typed = len(vtable_entries.graded_addresses(map_dir, historical_rows))
    baseline = sum(row[1] == "L" for row in historical_rows)
    shard = map_dir / "shards" / SHARD
    data = json.loads(shard.read_bytes())
    functions = data["functions"]
    if history.has_current_m9r_amendment(map_dir, historical_rows, functions):
        return 0
    if functions["unmapped"] != 0:
        raise SystemExit("Expected the E0885 zero-unmapped M9R baseline")
    if functions["located"] in (baseline - count, baseline - count - additional - spec_ready["L"],
                                baseline - count - additional - spec_ready["L"] - unwind,
                                baseline - count - additional - spec_ready["L"] - unwind - chains,
                                baseline - count - additional - spec_ready["L"] - unwind - chains - alternate_mode,
                                baseline - count - additional - spec_ready["L"] - unwind - chains - alternate_mode - tables,
                                baseline - count - additional - spec_ready["L"] - unwind - chains - alternate_mode - tables - typed):
        return 0
    if functions["located"] != baseline:
        raise SystemExit("M9R LOCATED count matches neither original nor overlay state")
    functions["located"] -= count
    functions["decompiled"] += count
    atomic_write(shard, json.dumps(data, indent=2) + "\n")
    return count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    scan = sub.add_parser("census")
    scan.add_argument("--tree", type=Path, required=True)
    scan.add_argument("--db", type=Path, required=True)
    scan.add_argument("--out", type=Path, required=True)
    for command in ("emit", "verify"):
        child = sub.add_parser(command)
        child.add_argument("--cfg", type=Path, required=True)
        child.add_argument("--receipts", type=Path, required=True)
    sub.add_parser("apply")
    args = parser.parse_args(argv)
    if args.command == "census":
        print(dict(census(args.tree, args.db, args.out)))
    elif args.command == "apply":
        print(f"M9R functions promoted: {apply(MAP)}")
    else:
        counts, rows = records(args.cfg, args.receipts)
        for name, output in render(counts, rows, MAP).items():
            path = MAP / name
            if args.command == "emit" and not path.exists():
                atomic_write(path, output)
            elif path.read_text(encoding="utf-8") != output:
                raise SystemExit(f"Overlay differs from reconstructed rows: {path}")
        print(dict(counts))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
