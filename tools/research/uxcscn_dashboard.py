#!/usr/bin/env python3
"""Fail-closed validator and maturity scorer for the #uxcscn Phase-0 shard map.

Usage::

    python -m tools.research.uxcscn_dashboard --check --out docs/uxcscn-map
    python -m tools.research.uxcscn_dashboard --out docs/uxcscn-map
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

SCHEMA_VERSION = 1
MATURITY = {"UNMAPPED": 0.0, "LOCATED": 0.25, "DECOMPILED": 0.6, "SPEC_READY": 1.0}
ITEM_KINDS = ("containers", "anchors")

EVIDENCE_PATTERN = re.compile(
    r"^(?:E(?:[1-9]\d{6}|\d{4})"
    r"|map:uxcscn#UXC\d+"
    r"|index:uxcscn_map)$"
)
ADDRESS_PATTERN = re.compile(r"^0x[0-9a-f]{8}$")


class DashboardError(RuntimeError):
    """The shard set does not describe the denominators, or is malformed."""


def _address(value, where: str) -> str:
    if not isinstance(value, str) or not ADDRESS_PATTERN.match(value):
        raise DashboardError(f"{where}: address {value!r} is not 8-digit lowercase hex")
    return value


def _int_field(mapping: dict, key: str, where: str, minimum: int = 0) -> int:
    value = mapping.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        raise DashboardError(f"{where}: {key} must be an integer >= {minimum}, got {value!r}")
    return value


def _evidence(item: dict, where: str) -> None:
    evidence = item.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        raise DashboardError(f"{where}: evidence must be a non-empty list")
    for citation in evidence:
        if not isinstance(citation, str) or not EVIDENCE_PATTERN.match(citation):
            raise DashboardError(f"{where}: malformed evidence citation {citation!r}")
    if len(set(evidence)) != len(evidence):
        raise DashboardError(f"{where}: duplicate evidence citations")


def _state(item: dict, where: str) -> str:
    state = item.get("state")
    if state not in MATURITY:
        raise DashboardError(f"{where}: invalid state {state!r}")
    return state


def load_denominators(out_dir: Path) -> dict:
    path = Path(out_dir) / "denominators.json"
    if not path.is_file():
        raise DashboardError(f"no denominators at {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != SCHEMA_VERSION:
        raise DashboardError(f"{path}: unsupported schema_version {payload.get('schema_version')!r}")
    for key in ("shards", "containers", "anchors", "meta"):
        if key not in payload:
            raise DashboardError(f"{path}: missing {key!r}")
    return payload


def load_shards(out_dir: Path) -> dict[str, dict]:
    shard_dir = Path(out_dir) / "shards"
    if not shard_dir.is_dir():
        raise DashboardError(f"no shard directory at {shard_dir}")
    shards: dict[str, dict] = {}
    for path in sorted(shard_dir.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("schema_version") != SCHEMA_VERSION:
            raise DashboardError(f"{path.name}: unsupported schema_version {payload.get('schema_version')!r}")
        shard_id = payload.get("shard")
        if not isinstance(shard_id, str) or not shard_id:
            raise DashboardError(f"{path.name}: missing shard id")
        if shard_id in shards:
            raise DashboardError(f"shard {shard_id} appears in more than one file")
        shards[shard_id] = payload
    return shards


def _check_shard_header(shard_id: str, shard: dict, shard_ids: set[str]) -> None:
    if shard_id not in shard_ids:
        raise DashboardError(f"unknown shard {shard_id!r}; expected one of {', '.join(sorted(shard_ids))}")
    if not isinstance(shard.get("title"), str) or not shard["title"].strip():
        raise DashboardError(f"{shard_id}: missing title")
    _int_field(shard, "phase", f"{shard_id}/header", minimum=0)
    if shard.get("status") not in MATURITY:
        raise DashboardError(f"{shard_id}: invalid shard status {shard.get('status')!r}")
    for key in ("summary", "deliverable"):
        if not isinstance(shard.get(key), str) or not shard[key].strip():
            raise DashboardError(f"{shard_id}: missing {key}")
    questions = shard.get("questions")
    if not isinstance(questions, list) or not questions:
        raise DashboardError(f"{shard_id}: questions must be a non-empty list")
    for idx, q in enumerate(questions):
        if not isinstance(q, str) or not q.strip():
            raise DashboardError(f"{shard_id}/questions[{idx}]: empty question")


def validate(denominators: dict, shards: dict[str, dict]) -> None:
    shard_ids = set(denominators["shards"])
    if len(shard_ids) != len(denominators["shards"]):
        raise DashboardError("denominators: duplicate shard id")
    missing = shard_ids - set(shards)
    if missing:
        raise DashboardError(f"missing shards: {', '.join(sorted(missing))}")
    extra = set(shards) - shard_ids
    if extra:
        raise DashboardError(f"shards not in denominators: {', '.join(sorted(extra))}")

    seen: dict[str, dict[str, str]] = {kind: {} for kind in ITEM_KINDS}
    for shard_id in sorted(shards):
        shard = shards[shard_id]
        _check_shard_header(shard_id, shard, shard_ids)
        items = shard.get("items")
        if not isinstance(items, dict):
            raise DashboardError(f"{shard_id}: missing items mapping")
        for kind in ITEM_KINDS:
            if not isinstance(items.get(kind), list):
                raise DashboardError(f"{shard_id}: items.{kind} must be a list")

        for idx, item in enumerate(items["containers"]):
            where = f"{shard_id}/containers[{idx}]"
            name = item.get("name")
            if not isinstance(name, str) or not name.endswith(".uxc"):
                raise DashboardError(f"{where}: invalid container name {name!r}")
            if name in seen["containers"]:
                raise DashboardError(f"container {name!r} appears in both {seen['containers'][name]} and {shard_id}")
            _int_field(item, "size", where, minimum=16)
            _int_field(item, "entry_count", where, minimum=0)
            _int_field(item, "valid_entries", where, minimum=0)
            if item.get("magic") not in ("uxc\\x07", "uxd\\x07"):
                raise DashboardError(f"{where}: invalid magic {item.get('magic')!r}")
            _state(item, where)
            _evidence(item, where)
            seen["containers"][name] = shard_id

        for idx, item in enumerate(items["anchors"]):
            where = f"{shard_id}/anchors[{idx}]"
            anchor = item.get("id")
            if not isinstance(anchor, str) or not anchor:
                raise DashboardError(f"{where}: missing id")
            if anchor in seen["anchors"]:
                raise DashboardError(f"anchor {anchor!r} appears in both {seen['anchors'][anchor]} and {shard_id}")
            if not isinstance(item.get("kind"), str) or not item["kind"]:
                raise DashboardError(f"{where}: missing kind")
            state = _state(item, where)
            address = item.get("address")
            if address is None:
                if state != "UNMAPPED":
                    raise DashboardError(f"{where}: state {state} but no address")
            else:
                _address(address, where)
                if state == "UNMAPPED":
                    raise DashboardError(f"{where}: an address-pinned anchor cannot be UNMAPPED")
            if not isinstance(item.get("goal"), str) or not item["goal"].strip():
                raise DashboardError(f"{where}: missing goal")
            _evidence(item, where)
            seen["anchors"][anchor] = shard_id

        scope = shard.get("scope")
        if not isinstance(scope, dict):
            raise DashboardError(f"{shard_id}: missing scope")
        for kind in ITEM_KINDS:
            _int_field(scope, kind, f"{shard_id}/scope")
            if scope[kind] != len(items[kind]):
                raise DashboardError(
                    f"{shard_id}: scope.{kind} is {scope[kind]} but items.{kind} has {len(items[kind])} entries"
                )

    for kind in ITEM_KINDS:
        expected = set(denominators[kind])
        if len(expected) != len(denominators[kind]):
            raise DashboardError(f"denominators/{kind}: duplicate entries")
        missing_items = expected - set(seen[kind])
        if missing_items:
            raise DashboardError(
                f"{kind}: {len(missing_items)} denominator items are in no shard, e.g. {sorted(missing_items)[:3]}"
            )
        extra_items = set(seen[kind]) - expected
        if extra_items:
            raise DashboardError(
                f"{kind}: {len(extra_items)} shard items are not in the denominators, e.g. {sorted(extra_items)[:3]}"
            )


def compute(denominators: dict, shards: dict[str, dict]) -> dict:
    overall_states = {state: 0 for state in MATURITY}
    by_shard = {}
    for shard_id in denominators["shards"]:
        shard = shards[shard_id]
        containers = {state: 0 for state in MATURITY}
        anchors = {state: 0 for state in MATURITY}
        for item in shard["items"]["containers"]:
            containers[item["state"]] += 1
        for item in shard["items"]["anchors"]:
            anchors[item["state"]] += 1
        totals = {state: containers[state] + anchors[state] for state in MATURITY}
        count = sum(totals.values())
        score = sum(MATURITY[s] * v for s, v in totals.items()) / count if count else 0.0
        by_shard[shard_id] = {
            "title": shard["title"],
            "phase": shard["phase"],
            "owner": shard.get("owner", "unassigned"),
            "containers": containers,
            "anchors": anchors,
            "states": totals,
            "objects": count,
            "maturity": score,
            "questions": list(shard["questions"]),
            "deliverable": shard["deliverable"],
        }
        for state in MATURITY:
            overall_states[state] += totals[state]

    objects = sum(overall_states.values())
    score = sum(MATURITY[s] * v for s, v in overall_states.items()) / objects if objects else 0.0
    return {
        "shards": by_shard,
        "overall": {"states": overall_states, "objects": objects, "maturity": score},
        "counts": {
            "containers": len(denominators["containers"]),
            "anchors": len(denominators["anchors"]),
        },
    }


def render(result: dict, denominators: dict) -> str:
    meta = denominators["meta"]
    overall = result["overall"]
    lines = [
        "# #uxcscn shard map progress",
        "",
        f"- corpus: `{meta.get('corpus')}` ({meta.get('container_count')} `.uxc` files: "
        f"{meta.get('uxc_magic_count')} `uxc\\x07` + {meta.get('uxd_magic_count')} `uxd\\x07`)",
        f"- {result['counts']['containers']} containers, {result['counts']['anchors']} anchors",
        f"**Overall maturity: {overall['maturity'] * 100:.2f} %** over "
        f"{overall['objects']} tracked objects "
        f"(`UNMAPPED` 0, `LOCATED` 0.25, `DECOMPILED` 0.6, `SPEC_READY` 1.0)",
        "",
        "| Shard | Phase | Containers | Anchors | UNMAPPED | LOCATED | DECOMPILED | SPEC_READY | Maturity |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for shard_id, entry in result["shards"].items():
        c_cnt = sum(entry["containers"].values())
        a_cnt = sum(entry["anchors"].values())
        st = entry["states"]
        lines.append(
            f"| `{shard_id}` {entry['title']} | {entry['phase']} | {c_cnt} | {a_cnt} | "
            f"{st['UNMAPPED']} | {st['LOCATED']} | {st['DECOMPILED']} | {st['SPEC_READY']} | "
            f"{entry['maturity'] * 100:.2f} % |"
        )
    return "\n".join(lines)


def check(out_dir: Path) -> dict:
    denominators = load_denominators(Path(out_dir))
    shards = load_shards(Path(out_dir))
    validate(denominators, shards)
    return compute(denominators, shards)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=Path("docs/uxcscn-map"))
    parser.add_argument("--check", action="store_true", help="validate the shard set and exit")
    args = parser.parse_args(argv)
    try:
        denominators = load_denominators(args.out)
        shards = load_shards(args.out)
        validate(denominators, shards)
    except (DashboardError, json.JSONDecodeError) as error:
        print(f"uxcscn_dashboard: {error}", file=sys.stderr)
        return 1
    result = compute(denominators, shards)
    if args.check:
        print(
            f"valid: {len(shards)} shards cover {result['counts']['containers']} containers, "
            f"{result['counts']['anchors']} anchors; {result['overall']['objects']} objects at "
            f"{result['overall']['maturity'] * 100:.2f} % maturity"
        )
        return 0
    print(render(result, denominators))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
