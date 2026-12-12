#!/usr/bin/env python3
"""Merge the ``vcd_firmware.bin`` shards into the Phase-0 progress view.

The dashboard is the only place where a percentage exists. It reads the shard
files and the denominators (from a SQLite index when one is present, otherwise
from ``denominators.json``), checks that they agree exactly, and computes five
weighted metrics:

================  ======  ======================================================
Metric            Weight  Denominator
================  ======  ======================================================
anchors           15 %    E0815/address-pinned anchors in the image
containers        20 %    every magic-bearing ZIMA SABIN container
questions         15 %    the Phase-0 research questions
functions         30 %    every candidate MIPS32 function
strings           20 %    every NUL-terminated printable string
================  ======  ======================================================

Maturity of one item: ``UNMAPPED`` 0, ``LOCATED`` 0.25, ``DECOMPILED`` 0.6,
``SPEC_READY`` 1.0. An item may be ``LOCATED`` only when a record pins its exact
address; a container or a question therefore stays ``UNMAPPED`` in Phase 0.

Validation is fail-closed. A shard that adds, drops, duplicates or renames an
item, whose item counts disagree with its ``scope``, whose function/string
counts do not conserve state, or that cites no evidence makes the command exit
non-zero with every problem listed instead of printing a percentage over a
wrong base.

Usage::

    python -m tools.research.vcdcodec_dashboard --check --out docs/vcdcodec-map
    python -m tools.research.vcdcodec_dashboard --out docs/vcdcodec-map
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sqlite3
import sys

try:  # imported as tools.research.vcdcodec_dashboard
    from tools.research import vcdcodec_indexer as indexer
except ImportError:  # imported with tools/research on sys.path
    import vcdcodec_indexer as indexer  # type: ignore

SCHEMA_VERSION = 1
MATURITY = {"UNMAPPED": 0.0, "LOCATED": 0.25, "DECOMPILED": 0.6, "SPEC_READY": 1.0}
WEIGHTS = (("anchors", 0.15), ("containers", 0.20), ("questions", 0.15),
           ("functions", 0.30), ("strings", 0.20))
ENUM_KINDS = ("anchors", "containers", "questions")
COVERAGE_KINDS = ("functions", "strings")
STATE_FIELDS = ("unmapped", "located", "decompiled", "spec_ready")
ADDRESS_RE = re.compile(r"0x[0-9a-fA-F]{8}")
SHA256_RE = re.compile(r"[0-9a-f]{64}")
EVIDENCE_TAGS = set(indexer.EVIDENCE_TAGS)


class DashboardError(RuntimeError):
    """The shard set does not describe the denominators."""


def _connect(db: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True)


def _denominators_from_db(db: Path) -> dict:
    connection = _connect(db)
    try:
        meta = dict(connection.execute("SELECT key, value FROM meta"))
        anchors = [row[0] for row in connection.execute("SELECT id FROM anchor")]
        containers = [row[0] for row in connection.execute("SELECT filename FROM sabin")]
        questions = [row[0] for row in connection.execute("SELECT id FROM question")]
    finally:
        connection.close()
    return {
        "schema_version": SCHEMA_VERSION,
        "image": {
            "path": meta.get("image_path", ""),
            "sha256": meta.get("image_sha256", ""),
            "size": int(meta.get("image_size", 0)),
            "base": meta.get("image_base", ""),
            "format": meta.get("image_format", ""),
            "version": meta.get("image_version", ""),
        },
        "sabin": {
            "total_files": int(meta.get("sabin_total_files", 0)),
            "magic": int(meta.get("sabin_magic", 0)),
            "header_valid": int(meta.get("sabin_header_valid", 0)),
            "parse_fail": int(meta.get("sabin_parse_fail", 0)),
            "zma": int(meta.get("sabin_zma", 0)),
            "sa_avc": int(meta.get("sabin_sa_avc", 0)),
        },
        "denominators": {
            "anchors": len(anchors),
            "containers": len(containers),
            "questions": len(questions),
            "functions": int(meta.get("function_count", 0)),
            "strings": int(meta.get("string_count", 0)),
        },
        "items": {"anchors": anchors, "containers": containers, "questions": questions},
        "shards": {shard.id: {"title": shard.title, "phase": shard.phase,
                              "milestone": shard.milestone}
                   for shard in indexer.SHARDS},
    }


def load_denominators(map_dir: Path) -> dict:
    map_dir = Path(map_dir)
    db = map_dir / "vcdcodec_map.sqlite"
    if db.is_file():
        return _denominators_from_db(db)
    path = map_dir / "denominators.json"
    if not path.is_file():
        raise DashboardError(f"neither {db} nor {path} exists")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != SCHEMA_VERSION:
        raise DashboardError(f"{path}: unsupported denominators schema_version")
    return payload


def load_shards(map_dir: Path) -> dict[str, dict]:
    shard_dir = Path(map_dir) / "shards"
    if not shard_dir.is_dir():
        raise DashboardError(f"no shard directory at {shard_dir}; seed the docs shards first")
    shards: dict[str, dict] = {}
    for path in sorted(shard_dir.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("schema_version") != SCHEMA_VERSION:
            raise DashboardError(f"{path.name}: unsupported schema_version")
        shard_id = payload.get("shard")
        if shard_id not in indexer.SHARD_BY_ID:
            raise DashboardError(f"{path.name}: unknown shard {shard_id!r}")
        if shard_id in shards:
            raise DashboardError(f"shard {shard_id} has more than one file")
        shards[shard_id] = payload
    missing = set(indexer.SHARD_IDS) - set(shards)
    if missing:
        raise DashboardError(f"missing shards: {', '.join(sorted(missing))}")
    return shards


def _is_evidence(value: object) -> bool:
    return isinstance(value, str) and (value in EVIDENCE_TAGS or re.fullmatch(r"E(?:[1-9]\d{6}|\d{4})", value)
                                       is not None)


def _check_item(kind: str, item: object, where: str, problems: list[str]) -> None:
    if not isinstance(item, dict):
        problems.append(f"{where}: item is not an object")
        return
    item_id = item.get("id")
    if not isinstance(item_id, str) or not item_id:
        problems.append(f"{where}: missing item id")
        return
    if item.get("kind") != ("question" if kind == "questions" else
                            "container" if kind == "containers" else item.get("kind")):
        if kind != "anchors":
            problems.append(f"{where}: kind {item.get('kind')!r} does not match collection {kind}")
    state = item.get("state")
    if state not in MATURITY:
        problems.append(f"{where}: invalid state {state!r}")
    sources = item.get("source")
    if not isinstance(sources, list) or not sources or not all(_is_evidence(s) for s in sources):
        problems.append(f"{where}: source must be a non-empty list of known evidence tags")
    address = item.get("address")
    if address is not None:
        if not isinstance(address, str) or not ADDRESS_RE.fullmatch(address):
            problems.append(f"{where}: malformed address {address!r}")
    if state != "UNMAPPED" and address is None:
        problems.append(f"{where}: state {state} requires an exact pinned address (got none)")


def _check_coverage(kind: str, block: object, where: str, problems: list[str]) -> None:
    if not isinstance(block, dict):
        problems.append(f"{where}: coverage.{kind} is not an object")
        return
    total = block.get("total")
    if not isinstance(total, int) or total < 0:
        problems.append(f"{where}: coverage.{kind}.total is not a non-negative integer")
        return
    values = [block.get(field) for field in STATE_FIELDS]
    if any(not isinstance(value, int) or value < 0 for value in values):
        problems.append(f"{where}: coverage.{kind} state counts are not non-negative integers")
        return
    if sum(values) != total:
        problems.append(f"{where}: coverage.{kind} states sum to {sum(values)}, total is {total}")


def problems(shards: dict[str, dict], base: dict) -> list[str]:
    """Return every schema/cover/conservation problem instead of raising."""
    found: list[str] = []
    if base.get("schema_version") != SCHEMA_VERSION:
        found.append("denominators: unsupported schema_version")
    image = base.get("image", {})
    if not isinstance(image.get("sha256"), str) or not SHA256_RE.fullmatch(image["sha256"]):
        found.append("denominators: image.sha256 is not a 64-hex digest")
    if any(shard_id not in shards for shard_id in indexer.SHARD_IDS):
        found.append("shards: not every declared shard is present")

    seen: dict[str, dict[str, str]] = {kind: {} for kind in ENUM_KINDS}
    for shard_id in indexer.SHARD_IDS:
        shard = shards.get(shard_id)
        if shard is None:
            continue
        where = shard_id
        if shard.get("shard") != shard_id:
            found.append(f"{where}: shard field {shard.get('shard')!r} disagrees with its id")
        if not isinstance(shard.get("title"), str) or not shard["title"]:
            found.append(f"{where}: missing title")
        items = shard.get("items")
        if not isinstance(items, dict):
            found.append(f"{where}: missing items object")
            items = {}
        scope = shard.get("scope")
        if not isinstance(scope, dict):
            found.append(f"{where}: missing scope object")
            scope = {}
        for kind in ENUM_KINDS:
            collection = items.get(kind)
            if not isinstance(collection, list):
                found.append(f"{where}: items.{kind} is not a list")
                continue
            counted = scope.get(kind) if isinstance(scope.get(kind), int) else None
            if counted is None or counted < 0:
                found.append(f"{where}: scope.{kind} is not a non-negative integer")
            elif counted != len(collection):
                found.append(f"{where}: scope.{kind} is {counted}, list has {len(collection)}")
            for index, item in enumerate(collection):
                item_where = f"{where}/{kind}[{index}]"
                _check_item(kind, item, item_where, found)
                if isinstance(item, dict) and isinstance(item.get("id"), str):
                    item_id = item["id"]
                    if item_id in seen[kind]:
                        found.append(f"{kind} {item_id!r} appears in both "
                                     f"{seen[kind][item_id]} and {where}")
                    else:
                        seen[kind][item_id] = where
        coverage = shard.get("coverage")
        if not isinstance(coverage, dict):
            found.append(f"{where}: missing coverage object")
            coverage = {}
        for kind in COVERAGE_KINDS:
            _check_coverage(kind, coverage.get(kind), where, found)

    declared = base.get("items", {})
    for kind in ENUM_KINDS:
        expected = set(declared.get(kind, []))
        present = set(seen[kind])
        missing = expected - present
        extra = present - expected
        if missing:
            found.append(f"{kind}: {len(missing)} denominator items are in no shard, "
                         f"e.g. {sorted(missing)[:3]}")
        if extra:
            found.append(f"{kind}: {len(extra)} shard items are not in the denominators, "
                         f"e.g. {sorted(extra)[:3]}")
        wanted = base.get("denominators", {}).get(kind)
        if isinstance(wanted, int) and wanted != len(expected):
            found.append(f"{kind}: denominators count {wanted}, id list has {len(expected)}")

    for kind in COVERAGE_KINDS:
        total = 0
        for shard_id in indexer.SHARD_IDS:
            shard = shards.get(shard_id, {})
            block = shard.get("coverage", {}).get(kind, {})
            if isinstance(block.get("total"), int):
                total += block["total"]
        wanted = base.get("denominators", {}).get(kind)
        if not isinstance(wanted, int):
            found.append(f"denominators: {kind} count is not an integer")
        elif total != wanted:
            found.append(f"{kind}: shard totals sum to {total}, denominators say {wanted}")
    return found


def validate(shards: dict[str, dict], base: dict) -> None:
    found = problems(shards, base)
    if found:
        raise DashboardError("; ".join(found))


def _counter_for(shard: dict, kind: str) -> Counter:
    if kind in ENUM_KINDS:
        return Counter(item.get("state") for item in shard.get("items", {}).get(kind, []))
    block = shard.get("coverage", {}).get(kind, {})
    return Counter({"UNMAPPED": block.get("unmapped", 0),
                    "LOCATED": block.get("located", 0),
                    "DECOMPILED": block.get("decompiled", 0),
                    "SPEC_READY": block.get("spec_ready", 0)})


def _score(counter: Counter) -> tuple[float, int]:
    total = sum(counter.values())
    if not total:
        return 0.0, 0
    numerator = sum(MATURITY[state] * count for state, count in counter.items())
    return numerator / total, total


def compute(shards: dict[str, dict]) -> dict:
    metrics: dict[str, dict] = {}
    for kind, weight in WEIGHTS:
        aggregate: Counter = Counter()
        for shard_id in indexer.SHARD_IDS:
            aggregate.update(_counter_for(shards[shard_id], kind))
        score, total = _score(aggregate)
        metrics[kind] = {"weight": weight, "score": score, "total": total,
                         "states": dict(aggregate)}
    overall = sum(metrics[kind]["weight"] * metrics[kind]["score"] for kind, _ in WEIGHTS)
    per_shard = []
    for shard_id in indexer.SHARD_IDS:
        shard = shards[shard_id]
        counts: Counter = Counter()
        total = 0
        for kind, _weight in WEIGHTS:
            counter = _counter_for(shard, kind)
            counts.update(counter)
            total += sum(counter.values())
        maturity = _score(counts)[0] if total else 0.0
        per_shard.append({
            "shard": shard_id,
            "title": shard.get("title", ""),
            "phase": shard.get("phase", ""),
            "milestone": shard.get("milestone", ""),
            "owner": shard.get("owner", "unassigned"),
            "status": shard.get("status", "UNMAPPED"),
            "maturity": maturity,
            "items": {kind: dict(_counter_for(shard, kind)) for kind in ENUM_KINDS},
            "coverage": {kind: dict(_counter_for(shard, kind)) for kind in COVERAGE_KINDS},
        })
    return {"metrics": metrics, "overall": overall, "shards": per_shard}


def render(result: dict, base: dict) -> str:
    image = base.get("image", {})
    sabin = base.get("sabin", {})
    lines = [
        "# vcd_firmware.bin research progress (Phase 0)",
        "",
        f"- image `{Path(image.get('path', '?')).name}`",
        f"- sha256 `{image.get('sha256')}`",
        f"- {image.get('format')} base `{image.get('base')}`, version `{image.get('version')}`",
        f"- SABIN: {sabin.get('magic')} magic of {sabin.get('total_files')} files, "
        f"{sabin.get('zma')} zma-named, {sabin.get('sa_avc')} sa_avc*, "
        f"{sabin.get('header_valid')} header-valid, {sabin.get('parse_fail')} parse failures",
        "",
        f"**Overall maturity: {result['overall'] * 100:.2f} %** "
        f"(infrastructure complete, evidence pending)",
        "",
        "| Metric | Weight | Maturity | Denominator | States |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    labels = {
        "anchors": "address-pinned anchors",
        "containers": "ZIMA SABIN containers",
        "questions": "Phase-0 research questions",
        "functions": "candidate MIPS32 functions",
        "strings": "NUL-terminated strings",
    }
    for kind, weight in WEIGHTS:
        metric = result["metrics"][kind]
        states = ", ".join(f"{state}: {count:,}"
                           for state, count in sorted(metric["states"].items()))
        lines.append(f"| {labels[kind]} | {weight:.0%} | {metric['score'] * 100:.2f} % "
                     f"| {metric['total']:,} | {states} |")
    lines += [
        "",
        "Formula: `0.15*A + 0.20*C + 0.15*Q + 0.30*F + 0.20*S`; an item is "
        "`UNMAPPED` 0, `LOCATED` 0.25, `DECOMPILED` 0.6, `SPEC_READY` 1.0. Only an "
        "address a record pins exactly may be `LOCATED`; containers and questions stay "
        "`UNMAPPED` in Phase 0.",
        "",
        "## Shards",
        "",
        "| Shard | Phase | Milestone | Anchors | Containers | Questions | Functions | Strings | Maturity |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for shard in result["shards"]:
        items = shard["items"]
        coverage = shard["coverage"]
        lines.append(
            f"| {shard['shard']} {shard['title']} | {shard['phase']} | "
            f"{shard['milestone']} | {sum(items['anchors'].values()):,} | "
            f"{sum(items['containers'].values()):,} | {sum(items['questions'].values()):,} | "
            f"{sum(coverage['functions'].values()):,} | "
            f"{sum(coverage['strings'].values()):,} | {shard['maturity'] * 100:.2f} % |")
    lines += [
        "",
        "A shard's maturity counts its own item states and its function/string coverage; it "
        "is a reading aid, not part of the five weighted metrics.",
        "",
        "## What a zero means",
        "",
        "The skeleton fills every denominator and leaves containers, questions and the "
        "unattributed function/string corpus `UNMAPPED`. Only anchors with an address pinned "
        "by E0815 are `LOCATED`, so the number is small by design: the denominators are "
        "measured, the numerators are not.",
        "",
    ]
    return "\n".join(lines)


def write(map_dir: Path, progress_out: Path) -> dict:
    base = load_denominators(map_dir)
    shards = load_shards(map_dir)
    validate(shards, base)
    result = compute(shards)
    progress_out = Path(progress_out)
    progress_out.mkdir(parents=True, exist_ok=True)
    (progress_out / "vcdcodec_progress.md").write_text(render(result, base), encoding="utf-8")
    payload = {
        "schema_version": SCHEMA_VERSION,
        "image": base.get("image"),
        "sabin": base.get("sabin"),
        "weights": dict(WEIGHTS),
        "overall": round(result["overall"], 6),
        "metrics": result["metrics"],
        "shards": result["shards"],
    }
    (progress_out / "vcdcodec_progress.json").write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"overall maturity {result['overall'] * 100:.2f} % -> "
          f"{progress_out / 'vcdcodec_progress.md'}")
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=Path("docs/vcdcodec-map"))
    parser.add_argument("--progress-out", type=Path,
                        default=Path("artifacts/analysis/vcdcodec-map"))
    parser.add_argument("--check", action="store_true",
                        help="validate the shard set without writing a dashboard")
    args = parser.parse_args(argv)
    try:
        base = load_denominators(Path(args.out))
        shards = load_shards(Path(args.out))
    except DashboardError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if args.check:
        found = problems(shards, base)
        if found:
            print(f"{len(found)} shard problem(s):", file=sys.stderr)
            for problem in found:
                print(f"- {problem}", file=sys.stderr)
            return 1
        print(f"shards cover {len(base['items']['anchors'])} anchors, "
              f"{len(base['items']['containers'])} SABIN containers, "
              f"{len(base['items']['questions'])} questions, "
              f"{base['denominators']['functions']} functions and "
              f"{base['denominators']['strings']} strings")
        return 0
    try:
        validate(shards, base)
    except DashboardError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    write(Path(args.out), Path(args.progress_out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
