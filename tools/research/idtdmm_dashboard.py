#!/usr/bin/env python3
"""Check and report the Phase-0 IDT_CAM / DMM research shards.

The dashboard is the only place where a percentage exists. It reads the
measured denominators that ``idtdmm_indexer`` exported, reads every shard a
researcher owns, and checks that the two agree. A shard item is one research
target; its state is the work done on it:

================  ========  ==================================================
State             Maturity  Meaning
================  ========  ==================================================
``UNMAPPED``      0.0       measured, no address or meaning pinned by evidence
``LOCATED``       0.25      an evidence record pins the address/offset/unit id
``DECOMPILED``    0.6       the owner has read the original instructions
``SPEC_READY``    1.0       a written contract is reviewable
================  ========  ==================================================

``--check`` fails closed: a bad state, a bad evidence reference, a shard whose
stored summary disagrees with its items, or a count that disagrees with the
index denominators exits non-zero and lists every problem. Without
``--check`` the same data is rendered as progress, which is derived and never
stored in the shard.

Usage::

    python -m tools.research.idtdmm_dashboard --check --out docs/idtdmm-map
    python -m tools.research.idtdmm_dashboard --out docs/idtdmm-map
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

try:  # imported as tools.research.idtdmm_dashboard
    from tools.research import idtdmm_indexer as indexer
except ImportError:  # imported with tools/research on sys.path
    import idtdmm_indexer as indexer  # type: ignore

STATES = ("UNMAPPED", "LOCATED", "DECOMPILED", "SPEC_READY")
MATURITY = {"UNMAPPED": 0.0, "LOCATED": 0.25, "DECOMPILED": 0.6, "SPEC_READY": 1.0}
SHARDS = {
    "D1A": "D1A_idt_header_directory.json",
    "D1B": "D1B_idt_mode_geometry.json",
    "D1C": "D1C_idt_init_boundary.json",
    "D2A": "D2A_dmm_extent_map.json",
    "D2B": "D2B_dmm_opengate_budgets.json",
    "D2C": "D2C_dmm_handle_abi.json",
    "D9R": "D9R_residue.json",
}
EVIDENCE = re.compile(r"^E(?:[1-9]\d{6}|\d{4})(:[A-Za-z0-9._-]+)?$")
REQUIRED = ("schema_version", "domain", "slug", "title", "phase", "owner",
            "status", "scope_open", "item_set_complete", "denominators",
            "items", "summary")


class DashboardError(RuntimeError):
    """The docs tree cannot be read at all."""


def load(docs_dir: Path) -> tuple[dict, dict[str, dict]]:
    denominators_path = docs_dir / "denominators.json"
    if not denominators_path.exists():
        raise DashboardError(f"missing {denominators_path}")
    denominators = json.loads(denominators_path.read_text(encoding="utf-8"))
    shards = {}
    for domain, name in SHARDS.items():
        path = docs_dir / "shards" / name
        if not path.exists():
            raise DashboardError(f"missing {path}")
        shards[domain] = json.loads(path.read_text(encoding="utf-8"))
    return denominators, shards


def _check_item(domain: str, item: dict, seen: set[str]) -> list[str]:
    problems = []
    label = f"{domain}:{item.get('id', '<no id>')}"
    if not isinstance(item.get("id"), str) or not item["id"]:
        problems.append(f"{domain}: item without an id")
        return problems
    if item["id"] in seen:
        problems.append(f"{label}: duplicate item id")
    seen.add(item["id"])
    if item.get("state") not in STATES:
        problems.append(f"{label}: bad state {item.get('state')!r}")
    evidence = item.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        problems.append(f"{label}: no evidence citation")
    else:
        for reference in evidence:
            if not isinstance(reference, str) or not EVIDENCE.match(reference):
                problems.append(f"{label}: bad evidence reference {reference!r}")
    if not (item.get("goal") or item.get("note")):
        problems.append(f"{label}: no goal or note")
    return problems


def check(docs_dir: Path) -> list[str]:
    """Return every problem in the docs tree; an empty list means pass."""
    try:
        denominators, shards = load(docs_dir)
    except (DashboardError, json.JSONDecodeError) as error:
        return [str(error)]

    problems = []
    if denominators.get("schema_version") != 1:
        problems.append("denominators.json: schema_version is not 1")
    meta = denominators.get("meta") or {}
    for key, expected in (("idt", indexer.IDT_SHA256),
                          ("dmm", indexer.DMM_SHA256),
                          ("avcam", indexer.AVCAM_SHA256)):
        actual = (meta.get(key) or {}).get("sha256")
        if actual != expected:
            problems.append(
                f"denominators.json: {key} sha256 {actual!r} is not {expected}")

    total_items = 0
    for domain, shard in shards.items():
        for key in REQUIRED:
            if key not in shard:
                problems.append(f"{domain}: missing {key}")
        if shard.get("schema_version") != 1:
            problems.append(f"{domain}: schema_version is not 1")
        if shard.get("domain") != domain:
            problems.append(f"{domain}: domain field is {shard.get('domain')!r}")
        items = shard.get("items")
        if not isinstance(items, list):
            problems.append(f"{domain}: items is not a list")
            continue
        seen: set[str] = set()
        counts = {state: 0 for state in STATES}
        for item in items:
            problems.extend(_check_item(domain, item, seen))
            if item.get("state") in counts:
                counts[item["state"]] += 1
        summary = shard.get("summary") or {}
        for field in ("total", "unmapped", "located", "decompiled", "spec_ready"):
            if not isinstance(summary.get(field), int):
                problems.append(f"{domain}: summary.{field} missing")
        if summary.get("total") != len(items):
            problems.append(
                f"{domain}: summary.total {summary.get('total')} != {len(items)} items")
        for field, state in (("unmapped", "UNMAPPED"), ("located", "LOCATED"),
                             ("decompiled", "DECOMPILED"),
                             ("spec_ready", "SPEC_READY")):
            if summary.get(field) != counts[state]:
                problems.append(
                    f"{domain}: summary.{field} {summary.get(field)} != {counts[state]}")
        if (summary.get("unmapped", 0) + summary.get("located", 0)
                + summary.get("decompiled", 0) + summary.get("spec_ready", 0)
                != summary.get("total", -1)):
            problems.append(f"{domain}: state counts do not conserve the total")
        if shard.get("item_set_complete"):
            expected = (shard.get("denominators") or {}).get("item_total")
            if expected is None:
                problems.append(f"{domain}: complete set without denominators.item_total")
            elif expected != len(items):
                problems.append(
                    f"{domain}: {len(items)} items, denominator expects {expected}")
        total_items += len(items)

    if total_items == 0:
        problems.append("no seeded items in any shard")

    dmm = denominators.get("dmm") or {}
    idt = denominators.get("idt") or {}
    avcam = denominators.get("avcam") or {}
    cross = (
        ("D1A", "directory_entries", idt.get("directory_entries")),
        ("D1A", "directory_used", idt.get("directory_used")),
        ("D2A", "extent_headers", dmm.get("extent_headers")),
        ("D2C", "unit_rows", dmm.get("unit_rows")),
        ("D9R", "avcam_functions", avcam.get("functions")),
        ("D9R", "avcam_commands", avcam.get("commands")),
        ("D9R", "avcam_tags", avcam.get("tags")),
        ("D9R", "avcam_mmio_pages", avcam.get("mmio_pages")),
    )
    for domain, field, expected in cross:
        actual = (shards[domain].get("denominators") or {}).get(field)
        if actual != expected:
            problems.append(
                f"{domain}: denominator {field} {actual!r} != index {expected!r}")
    d2b = shards["D2B"].get("denominators") or {}
    if d2b.get("unit_rows") != dmm.get("unit_rows"):
        problems.append(
            f"D2B: denominator unit_rows {d2b.get('unit_rows')!r} != "
            f"index {dmm.get('unit_rows')!r}")
    if d2b.get("item_total") != dmm.get("unit_rows"):
        problems.append(
            f"D2B: denominator item_total {d2b.get('item_total')!r} != "
            f"index {dmm.get('unit_rows')!r}")
    if shards["D2B"].get("item_set_complete") and len(shards["D2B"].get("items", [])) != dmm.get("unit_rows"):
        problems.append("D2B: complete set does not enumerate every unit row")
    return problems


def progress(docs_dir: Path) -> dict:
    """Return derived per-shard and overall progress (never stored)."""
    _, shards = load(docs_dir)
    rows = {}
    grand = {state: 0 for state in STATES}
    grand_items = 0
    for domain, name in SHARDS.items():
        shard = shards[domain]
        counts = {state: 0 for state in STATES}
        maturity = 0.0
        for item in shard.get("items", []):
            state = item.get("state")
            if state in counts:
                counts[state] += 1
                maturity += MATURITY[state]
        total = len(shard.get("items", []))
        rows[domain] = {
            "title": shard.get("title", ""),
            "phase": shard.get("phase"),
            "scope_open": bool(shard.get("scope_open")),
            "total": total,
            "counts": counts,
            "maturity": (maturity / total) if total else 0.0,
        }
        grand = {state: grand[state] + counts[state] for state in STATES}
        grand_items += total
    return {
        "shards": rows,
        "total": grand_items,
        "counts": grand,
        "maturity": (sum(MATURITY[state] * grand[state] for state in STATES)
                     / grand_items) if grand_items else 0.0,
    }


def format_progress(docs_dir: Path) -> str:
    report = progress(docs_dir)
    lines = [
        "IDT_CAM / DMM Phase-0 research progress (derived from shard states)",
        f"{'shard':5} {'items':>6} {'unm':>5} {'loc':>5} {'dec':>5} "
        f"{'spec':>5} {'maturity':>9}  title",
    ]
    for domain, row in report["shards"].items():
        counts = row["counts"]
        lines.append(
            f"{domain:5} {row['total']:6} {counts['UNMAPPED']:5} "
            f"{counts['LOCATED']:5} {counts['DECOMPILED']:5} "
            f"{counts['SPEC_READY']:5} {row['maturity'] * 100:8.2f}%  "
            f"{row['title']}{' [scope open]' if row['scope_open'] else ''}")
    counts = report["counts"]
    lines.append(
        f"{'ALL':5} {report['total']:6} {counts['UNMAPPED']:5} "
        f"{counts['LOCATED']:5} {counts['DECOMPILED']:5} "
        f"{counts['SPEC_READY']:5} {report['maturity'] * 100:8.2f}%")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="docs/idtdmm-map",
                        help="directory holding denominators.json and shards/")
    parser.add_argument("--check", action="store_true",
                        help="validate and exit non-zero on any problem")
    args = parser.parse_args(argv)
    docs_dir = Path(args.out)
    if args.check:
        problems = check(docs_dir)
        if problems:
            print(f"FAIL: {len(problems)} problem(s) in {docs_dir}")
            for problem in problems:
                print(f"  - {problem}")
            return 1
        print(f"OK: {docs_dir} denominators and shard states agree")
        return 0
    print(format_progress(docs_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
