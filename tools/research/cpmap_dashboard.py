#!/usr/bin/env python3
"""Merge the CP static census domain shards into a fail-closed progress dashboard.

``--check`` exits nonzero when the shards drift from ``denominators.json`` or violate the
item schema: wrong counts, duplicate or missing keys, a non-UNMAPPED item without
evidence, DECODED/CONTRACT without evidence beyond the scan tool, RESIDUE without a valid
reason, ``needs-runtime`` without a complete probe spec, a CONTRACT without a model
status, an invalid verifier mark, a changed weight, or a different image identity.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path

try:
    from tools.research import cpmap_domains as domains
    from tools.research import cpmap_shards as shards
except ImportError:  # pragma: no cover
    import cpmap_domains as domains  # type: ignore
    import cpmap_shards as shards  # type: ignore

WEIGHTS = shards.WEIGHTS
LABELS = shards.LABELS
IMAGE_SHA256 = "61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559"


class DashboardError(RuntimeError):
    """The shard set does not match ``denominators.json``."""


def load_denominators(map_dir: Path) -> dict:
    p = map_dir / "denominators.json"
    if not p.exists():
        raise DashboardError(f"missing {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def load_shards(map_dir: Path) -> list[dict]:
    shard_dir = map_dir / "shards"
    if not shard_dir.is_dir():
        raise DashboardError(f"missing shard directory at {shard_dir}")
    loaded = []
    for d in domains.DOMAINS:
        p = shard_dir / d.filename
        if not p.exists():
            raise DashboardError(f"missing shard {p}")
        data = json.loads(p.read_text(encoding="utf-8"))
        if data.get("domain") != d.id:
            raise DashboardError(f"{p}: domain mismatch ({data.get('domain')} != {d.id})")
        loaded.append(data)
    return loaded


def compute_summary(map_dir: Path) -> dict:
    denom = load_denominators(map_dir)
    if denom.get("image_sha256") != IMAGE_SHA256:
        raise DashboardError("denominators.json image_sha256 is not the pinned cpapp-b.bin")
    if denom.get("weights") != {m: w for m, w in WEIGHTS}:
        raise DashboardError("denominators.json weights differ from the dashboard weights")
    loaded = load_shards(map_dir)
    seen = {m: set() for m in shards.METRICS}
    scores = Counter({m: 0.0 for m in shards.METRICS})
    states = {m: Counter() for m in shards.METRICS}
    verifier = {m: Counter() for m in shards.METRICS}
    by_source = {m: {} for m in shards.METRICS}  # metric -> source -> [count, score]
    domain_rows = []
    for s in loaded:
        dom = s["domain"]
        if s.get("image_sha256") != denom["image_sha256"]:
            raise DashboardError(f"{dom}: image_sha256 differs from denominators.json")
        exp = denom["domains"].get(dom)
        if exp is None:
            raise DashboardError(f"unexpected domain {dom}")
        row = {"id": dom, "phase": s["phase"], "milestone": s["milestone"], "title": s["title"]}
        dom_items = 0
        dom_score = 0.0
        dom_states: Counter = Counter()
        for metric, field, key in shards.METRIC_FIELDS:
            items = s.get(field, [])
            if len(items) != int(exp[metric]):
                raise DashboardError(f"{dom}: {metric} count mismatch ({len(items)} != {exp[metric]})")
            for it in items:
                k = it.get(key)
                if k is None or str(k) in seen[metric]:
                    raise DashboardError(f"duplicate or missing {metric} key: {k!r}")
                seen[metric].add(str(k))
                errs = shards.item_errors(metric, it)
                if errs:
                    raise DashboardError("; ".join(errs))
                m = shards.maturity_of(it)
                scores[metric] += m
                dom_score += m
                st = it["state"] + (" (needs-runtime)" if it.get("runtime") == shards.NEEDS_RUNTIME else "")
                states[metric][st] += 1
                dom_states[st] += 1
                verifier[metric][it.get("verifier", "unverified")] += 1
                cs = by_source[metric].setdefault(it.get("source", "ghidra"), [0, 0.0])
                cs[0] += 1
                cs[1] += m
            dom_items += len(items)
            row[metric] = len(items)
        row["maturity_pct"] = (100.0 * dom_score / dom_items) if dom_items else 0.0
        row["states"] = dict(sorted(dom_states.items()))
        domain_rows.append(row)
    metrics = {}
    overall = 0.0
    for metric, w in WEIGHTS:
        n = int(denom[f"{metric}_count"])
        if len(seen[metric]) != n:
            raise DashboardError(f"{metric} count mismatch ({len(seen[metric])} != {n})")
        pct = (100.0 * scores[metric] / n) if n else 0.0
        overall += w * pct
        metrics[metric] = {"weight": w, "denominator": n, "maturity_pct": pct,
                           "states": dict(sorted(states[metric].items())),
                           "verifier": dict(sorted(verifier[metric].items())),
                           "sources": {k: {"count": v[0], "maturity_pct": (100.0 * v[1] / v[0]) if v[0] else 0.0}
                                       for k, v in sorted(by_source[metric].items())}}
        declared = denom.get("sources", {}).get("total", {}).get(metric)
        if declared is not None and declared != {k: v[0] for k, v in sorted(by_source[metric].items())}:
            raise DashboardError(f"{metric} source counts differ from denominators.json: "
                                 f"{ {k: v[0] for k, v in sorted(by_source[metric].items())} } != {declared}")
    return {"image_sha256": denom["image_sha256"], "image_bytes": denom["image_bytes"],
            "overall_pct": overall, "metrics": metrics, "domains": domain_rows}


def render_markdown(summary: dict) -> str:
    lines = [
        "# CP static census progress", "",
        f"- image `cpapp-b.bin` (`{summary['image_bytes']:,}` B)",
        f"- sha256 `{summary['image_sha256']}`", "",
        f"**Overall maturity: {summary['overall_pct']:.2f} %**", "",
        "| Metric | Weight | Maturity | Denominator | States |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for metric, _ in WEIGHTS:
        m = summary["metrics"][metric]
        st = ", ".join(f"{k} {v:,}" for k, v in m["states"].items())
        lines.append(f"| {LABELS[metric]} | {int(round(m['weight'] * 100))}% | {m['maturity_pct']:.2f} % | "
                     f"{m['denominator']:,} | {st} |")
    lines += ["", "## Origin of the items (ghidra = in a Ghidra function; sweep = off-function prologue sweep; "
              "table-indirect = declared table/formula page; table = INTNO/task tables and curated contracts)", "",
              "| Metric | ghidra | sweep | table-indirect | table | audit |", "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for metric, _ in WEIGHTS:
        sc = summary["metrics"][metric].get("sources", {})
        lines.append(f"| {LABELS[metric]} | " + " | ".join(
            f"{sc[k]['count']:,}" if k in sc else "0" for k in shards.SOURCES) + " |")
    lines += ["", "## Verifier marks", "", "| Metric | PASS | FAIL | unverified |", "| --- | ---: | ---: | ---: |"]
    for metric, _ in WEIGHTS:
        v = summary["metrics"][metric]["verifier"]
        lines.append(f"| {LABELS[metric]} | {v.get('PASS', 0):,} | {v.get('FAIL', 0):,} | {v.get('unverified', 0):,} |")
    lines += ["", "## Domains", "",
              "| Domain | Phase | Contracts | Pages | Registers | Functions | INTIDs | Tasks | Maturity |",
              "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for d in summary["domains"]:
        lines.append(f"| {d['id']} {d['title']} | {d['phase']} | {d['contracts']} | {d['pages']:,} | "
                     f"{d['registers']:,} | {d['functions']:,} | {d['intids']} | {d['tasks']} | "
                     f"{d['maturity_pct']:.2f} % |")
    return "\n".join(lines) + "\n"


def write(map_dir: Path) -> dict:
    summary = compute_summary(map_dir)
    shards.atomic_write(map_dir / "cpmap_progress.json", json.dumps(summary, indent=2, sort_keys=True) + "\n")
    shards.atomic_write(map_dir / "cpmap_progress.md", render_markdown(summary))
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Validate and summarize the CP static census shards.")
    ap.add_argument(
        "--map-dir", "--out", dest="map_dir", default="docs/a6700-cp/cp-map",
        help="tracked map directory (--out is the spelling of the other maps' dashboards)",
    )
    ap.add_argument("--check", action="store_true", help="validate only; exit nonzero on drift")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--markdown", action="store_true")
    args = ap.parse_args(argv)
    map_dir = Path(args.map_dir)
    try:
        if args.check:
            s = compute_summary(map_dir)
            d = {k: s["metrics"][k]["denominator"] for k, _ in WEIGHTS}
            print(f"cpmap shards ok: {d}, overall {s['overall_pct']:.2f} %")
            return 0
        if args.json:
            print(json.dumps(compute_summary(map_dir), indent=2, sort_keys=True))
            return 0
        if args.markdown:
            print(render_markdown(compute_summary(map_dir)), end="")
            return 0
        s = write(map_dir)
    except (DashboardError, shards.ShardError) as e:
        print(f"cpmap dashboard FAIL: {e}")
        return 1
    print(f"overall maturity {s['overall_pct']:.2f} % -> {map_dir / 'cpmap_progress.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
