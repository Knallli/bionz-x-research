"""Verify the original FeaCore-to-libmprctrl callback and return chain."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from struct import unpack

from project_paths import PROJECT_ROOT
from tools.research import cpmap_shards
from tools.research import libmpr_fea_stock_lifecycle as fea

EVIDENCE = "E9866"
LEDGER = PROJECT_ROOT / "docs/libmpr-map/fea-stock-callback.json"
LEDGER_SHA256 = "08dac6fcce3971a1942a3aa34acd637f046b60652c207e08d6606551c76e399e"
CONTROL_SHA256 = "c2a2512a8c4f59addb2fbd4c8f658fc74b62a3a7eed0e281ce09d03c20e1bdd9"
CALLBACK = 0x553888
PROVIDER = 0x21672
SITES = {
    "core_reply": 0x51B468, "core_callback_call": 0x51B5F4, "fea_callback": CALLBACK,
    "fea_callback_provider_lookup": 0x51BB80, "fea_callback_call": 0x5538A8,
    "fea_callback_return": 0x5538AA, "fea_callback_exit": 0x5538C2, "core_callback_return": 0x51B5F6,
}


def mapping(path):
    rows = (line.split() for line in path.read_text().splitlines())
    region, = (row for row in rows if len(row) == 6 and row[1:3] == ["r-xp", "00000000"]
               and row[5] == "/usr/lib/libmprctrl.so")
    start, end = (int(value, 16) for value in region[0].split("-"))
    fea.require(start == 0x06CB9000 and start + PROVIDER < end and region[4] == "14184",
                "The saved stock process mapping differs")
    return start


def reconcile(trace: Path, maps: Path, library: Path):
    raw = trace.read_bytes()
    fea.require(sha256(library.read_bytes()).hexdigest() == CONTROL_SHA256, "The original control library differs")
    base = mapping(maps)
    rows = [row for line in raw.splitlines() if (row := json.loads(line)).get("id") in SITES]
    sequence = tuple(SITES)
    fea.require(rows and len(rows) % len(sequence) == 0, "Stock callback trace has an incomplete group")
    api_counts = Counter()
    reg = fea.reg
    for offset in range(0, len(rows), len(sequence)):
        group = rows[offset:offset + len(sequence)]
        fea.require(tuple(row["id"] for row in group) == sequence and
                    all(int(row["va"], 16) == fea.BASE + SITES[row["id"]] for row in group),
                    f"Unexpected original instruction sequence at group {offset // len(sequence)}")
        core, entry, inner, _, outer, *_ = group
        receiver = reg(core, "r0")
        api, payload, size = (reg(core, name) for name in ("r1", "r2", "r3"))
        fea.require(all(tuple(reg(row, name) for name in ("r1", "r2", "r3")) == (api, payload, size)
                        for row in (entry, inner, outer)), "Original callback payload or API changed across dispatch")
        target, initial, context = unpack("<3I", fea.memory(core, receiver, 0x1C)[0x10:])
        fea.require(target == fea.BASE + CALLBACK + 1 and reg(entry, "r6") == target
                    and reg(inner, "lr") == fea.BASE + SITES["core_callback_return"] + 1
                    and reg(entry, "r0") == reg(inner, "r0") == initial
                    and unpack("<I", fea.memory(entry, reg(entry, "sp"), 4))[0] == context,
                    "The core did not use its original registered receiver and context")
        final_context, = unpack("<I", fea.memory(outer, reg(outer, "sp"), 4))
        fea.require(reg(outer, "r5") == base + PROVIDER + 1 and reg(outer, "r0")
                    and context and final_context, "The original outward callback target or context differs")
        if payload and size:
            extent = min(size, 16)
            fea.require(fea.memory(entry, payload, extent) == fea.memory(outer, payload, extent),
                        "Original reply bytes changed in transit")
        api_counts[api] += 1
    return {"trace_sha256": sha256(raw).hexdigest(), "library_sha256": CONTROL_SHA256,
            "library_base": base, "provider_rva": PROVIDER, "inner_rva": CALLBACK,
            "returns": sum(api_counts.values()), "apis": {f"{api:#010x}": count for api, count in api_counts.items()}}


def subscriptions(path: Path, base: int):
    raw = path.read_bytes()
    events = [row for line in raw.splitlines() if (row := json.loads(line)).get("id") in
              ("fea_callback_call", "fea_callback_return", "mprctrl_entry", "mprctrl_matching_handler", "mprctrl_exit")]
    counts = Counter()
    matches = Counter()
    pending = None
    for row in events:
        kind = row["id"]
        if kind == "fea_callback_call":
            fea.require(pending is None, "A new outward call arrived before its original return")
            pending = [row]
        elif kind == "fea_callback_return":
            fea.require(pending is not None, "The outward callback return has no observed call")
            call, start, *rest, end = pending
            api, payload, size = (fea.reg(call, key) for key in ("r1", "r2", "r3"))
            receiver = fea.reg(call, "r0")
            fea.require(start["id"] == "mprctrl_entry" and int(start["va"], 16) == base + PROVIDER
                        and fea.reg(start, "lr") == fea.BASE + SITES["fea_callback_return"] + 1
                        and tuple(fea.reg(start, key) for key in ("r0", "r1", "r2", "r3")) == (receiver, api, payload, size)
                        and end["id"] == "mprctrl_exit" and int(end["va"], 16) == base + 0x216F4,
                        "The original EventSwitcher entry or return differs")
            for match in rest:
                descriptor = fea.memory(match, fea.reg(match, "r1"), 16)
                owner, selector, target, _context = unpack("<4I", descriptor)
                fea.require(match["id"] == "mprctrl_matching_handler" and int(match["va"], 16) == base + 0x216C0
                            and (owner == 0 or owner == receiver) and selector == fea.reg(match, "r2") == api
                            and fea.reg(match, "r3") == payload and target & 1,
                            "An original subscription descriptor or payload differs")
                matches[api] += 1
            counts[api] += 1
            pending = None
        elif pending is not None:
            pending.append(row)
    fea.require(pending is None and counts[0x40000098] == 1 and matches[0x40000098] == 0
                and matches[0x4000000C] == matches[0x40000010] == 2,
                "The stock PreRecStart or recording subscriber controls differ")
    return {"trace_sha256": sha256(raw).hexdigest(),
            "apis": {f"{api:#010x}": {"callbacks": count, "subscriber_calls": matches[api]} for api, count in counts.items()}}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("record", "verify"))
    parser.add_argument("trace", type=Path)
    parser.add_argument("subscriber_trace", type=Path)
    parser.add_argument("maps", type=Path)
    parser.add_argument("library", type=Path)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    args = parser.parse_args(argv)
    if args.action == "record":
        fea.require(not args.ledger.exists(), f"Refusing to overwrite {args.ledger}")
    else:
        stored = args.ledger.read_bytes().replace(b"\r\n", b"\n")
        fea.require(sha256(stored).hexdigest() == LEDGER_SHA256, "Unexpected E9866 receipt")
    result = reconcile(args.trace, args.maps, args.library)
    result["subscriptions"] = subscriptions(args.subscriber_trace, result["library_base"])
    payload = (json.dumps({"evidence": EVIDENCE, **result}, indent=2, sort_keys=True) + "\n").encode("ascii")
    if args.action == "record":
        cpmap_shards.atomic_write(args.ledger, payload.decode("ascii"))
    else:
        fea.require(payload == stored, "Original E9866 callback observation differs")
    print(f"{EVIDENCE}: {result['returns']} complete original callback groups, SHA-256 {sha256(payload).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
