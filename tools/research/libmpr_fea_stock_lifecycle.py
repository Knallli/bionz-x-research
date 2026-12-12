"""Reconcile original FeaCore recording requests and replies in stock QEMU traces."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from struct import unpack_from

from project_paths import PROJECT_ROOT
from tools.research import cpmap_shards

EVIDENCE = "E9861"
LEDGER = PROJECT_ROOT / "docs/libmpr-map/fea-stock-lifecycle.json"
LEDGER_SHA256 = "4cb127d9e49571afca29cd8d1e8ea4f1865fc4d6aba9e3e7e0cbbbf961b5514b"
BASE = 0x06D00000
IMAGE = "40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12"
API = {"enter": 0x4000000C, "pre": 0x40000098, "start": 0x40000010, "stop": 0x40000011}
SITES = {
    "m_enter": 0x8A1304, "m_pre": 0x89BCE8, "if_enter": 0x5533D8, "if_pre": 0x552DAC,
    "accept": 0x51B158, "post": 0x51B108, "prefilter": 0x51D9A8, "dispatch": 0x51C54C,
    "core_reply": 0x51B468, "pre_handler": 0x532A30, "proc_send": 0x35AED4, "codec_receive": 0x35B890,
}
TEARDOWN = {"m_exit0", "m_exit", "m_post", "if_exit0", "if_exit", "if_post", "delete_core"}


def require(check, reason):
    if not check:
        raise ValueError(reason)


def reg(event, key):
    return int(event["regs"][key], 16)


def memory(event, address, size):
    available = [bytes.fromhex(read["hex"]) for read in event.get("deref", ())
                 if int(read["addr"], 16) == address]
    require(len(available) == 1 and len(available[0]) >= size,
            f"{event['id']}: missing original {size} bytes at {address:#x}")
    return available[0][:size]


def facade_call(rows, label):
    (index, facade), = [(i, row) for i, row in enumerate(rows) if row["id"] == "m_" + label]
    call = rows[index + 1]
    require(call["id"] == "if_" + label and reg(facade, "r1") == reg(call, "r1")
            and reg(facade, "lr") == reg(call, "lr"), f"Original {label} facade or parameter changed")
    return call


def preprocessor(rows, receiver, source):
    handler, = (row for row in rows if row["id"] == "pre_handler")
    require(reg(handler, "r0") == receiver and memory(handler, reg(handler, "r1"), 20) == source,
            "The original PreRecStart handler input differs from the original façade")
    requests = [row for row in rows if row["id"] == "proc_send"]
    require([(reg(row, "r0"), reg(row, "r1"), reg(row, "r2")) for row in requests] == [(0x210, 0x8001, 0x20)],
            "The original pre-processing request differs")
    replies = [unpack_from("<I", memory(row, reg(row, "r0"), 4))[0] for row in rows if row["id"] == "codec_receive"]
    require(replies == [0x60030000, 0x60040000], "PreRecStart codec reply order differs")
    return replies


def reconcile_request(rows, label, api):
    def events(name):
        return [(i, row) for i, row in enumerate(rows) if row["id"] == name and reg(row, "r1") == api]

    (post_idx, post), = events("post")
    receiver = reg(post, "r0")
    require(reg(post, "r3") == 4 and memory(post, reg(post, "r2"), 4) == bytes(4),
            f"{label}: original queued request has a different size or status")
    vtable, = unpack_from("<I", memory(post, receiver, 4))
    accept = rows[post_idx - 1]
    require(vtable == BASE + 0xA35E18 and reg(accept, "r0") == receiver
            and accept["id"] == "accept" and reg(accept, "r1") == api,
            f"{label}: original provider or accept operation differs")
    (dispatch_idx, dispatch), = events("dispatch")
    prefilter = rows[dispatch_idx - 1]
    require(post_idx < dispatch_idx and prefilter["id"] == "prefilter"
            and reg(dispatch, "r0") == receiver and reg(dispatch, "r3") == 4
            and all(reg(prefilter, key) == reg(dispatch, key) for key in ("r0", "r1", "r2", "r3"))
            and reg(dispatch, "lr") == BASE + 0x51BFD7, f"{label}: queued dispatch ownership or size differs")
    replies = events("core_reply")
    require(len(replies) <= 1, f"{label}: repeated same-ID reply")
    result = {"api": api, "receive_vtable": vtable - BASE, "queue_size": 4,
              "dispatch_caller": reg(dispatch, "lr") - BASE, "reply": None}
    if label in ("enter", "pre"):
        facade = facade_call(rows, label)
        if label == "enter":
            member, = unpack_from("<I", memory(facade, reg(facade, "r0"), 8), 4)
            require(member == receiver and reg(facade, "r2") == 1, "Original FeaIf core pointer or count differs")
        result["input_size"] = 20 if label == "pre" else 40
        source = memory(facade, reg(facade, "r1"), result["input_size"])
        result["input_sha256"] = sha256(source).hexdigest()
    if replies:
        (reply_idx, reply), = replies
        require(reply_idx > dispatch_idx and reg(reply, "r0") == receiver, f"{label}: original reply ownership differs")
        size = reg(reply, "r3")
        status, = unpack_from("<I", memory(reply, reg(reply, "r2"), 4))
        result["reply"] = {"bytes": size, "status": status, "caller": reg(reply, "lr") - BASE}
    if label != "stop":
        expected = {"enter": 0x80, "pre": 4, "start": 0x38}[label]
        require(result["reply"] is not None and size == expected and status == 0,
                f"{label}: original reply shape or status differs")
    if label == "pre":
        result["codec_replies"] = preprocessor(rows[dispatch_idx:reply_idx], receiver, source)
    return receiver, result


def observe(flow):
    raw = flow.read_bytes()
    rows = [row for line in raw.splitlines() if (row := json.loads(line))["type"] == "probe_hit"]
    counts = Counter(row["id"] for row in rows)
    for row in rows:
        site = SITES.get(row["id"])
        if site is not None:
            require(int(row["va"], 16) == BASE + site, f"{row['id']}: original PC differs")
    require(not TEARDOWN.intersection(counts), "Unexpected teardown activity requires its own reconciliation")
    results = {label: reconcile_request(rows, label, api) for label, api in API.items()}
    require(len({receiver for receiver, _ in results.values()}) == 1, "Stock requests changed the FeaCore object")
    return {"trace_sha256": sha256(raw).hexdigest(), "probe_counts": dict(counts),
            "contracts": {label: result for label, (_, result) in results.items()}}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("record", "verify"))
    parser.add_argument("trace", nargs=2, type=Path)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    args = parser.parse_args(argv)
    if args.action == "record":
        require(not args.ledger.exists(), f"Refusing to overwrite {args.ledger}")
    else:
        stored = args.ledger.read_bytes().replace(b"\r\n", b"\n")
        require(sha256(stored).hexdigest() == LEDGER_SHA256, "Unexpected E9861 receipt")
    captures = sorted((observe(flow) for flow in args.trace), key=lambda result: result["trace_sha256"])
    require(captures[0]["trace_sha256"] != captures[1]["trace_sha256"], "Two independent captures are required")
    result = {"evidence": EVIDENCE, "schema": "libmpr-stock-fea-lifecycle-v1", "libmpr_sha256": IMAGE,
              "mapping_base": BASE, "captures": captures}
    payload = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode("ascii")
    if args.action == "record":
        cpmap_shards.atomic_write(args.ledger, payload.decode("ascii"))
    else:
        require(payload == stored, "Original E9861 observations differ")
    print(f"{EVIDENCE}: {len(captures)} original recordings, SHA-256 {sha256(payload).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
