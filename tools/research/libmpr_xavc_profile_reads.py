"""Join observed XAVC profile read results to the stock MEDIAPRO write history."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from tools.research import cpmap_shards
from tools.research import libmpr_xavc_sidecar_trace as stock

PROOF = "E9884"
TRACE_SHA256 = "40fffbb9df1ce46682f24fccf720f1611e8b33b4fba5dad5ffa3f798d724aba4"
LEDGER = stock.PROJECT_ROOT / "docs/libmpr-map/xavc-profile-read-contract.json"
LEDGER_SHA256 = "2506d0a0dedab7516d59a81fd8fcb059bb326069379dc3dc2e34bd4f05618699"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def returned_bytes(row, length):
    return stock.chunked(row | {"deref": row["deref"][1:]}, "r6", length)


def read_result(events, identity, index, image):
    call, count, returned = events[index:index + 3]
    require(count["id"] == "filesystem_read_count" and returned["id"] == "profile_read_return",
            "Original profile transfer lacks an exact count or return")
    context, handle, owner = identity
    r, word = stock.reg, stock.word
    require((r(call, "r0"), r(call, "r1"), r(call, "r4")) == identity
            and (r(count, "r5"), r(count, "r11")) == (context, handle)
            and r(count, "r2") == word(call) and r(returned, "r4") == owner
            and r(returned, "r6") == r(call, "r2") and word(returned, 8) == handle,
            "The original provider changed the owner, handle, buffer or count pointer")
    length, status, requested = r(count, "r9"), r(returned, "r0"), r(call, "r3")
    require(0 <= length <= requested, "Native profile transfer count is out of range")
    if length:
        require(status == 0, "Nonempty original read did not return zero")
        data = returned_bytes(returned, length)
        position = image.find(data)
        require(position >= 0 and image.find(data, position + 1) == -1,
                "Read payload fails to locate a unique span in the original file revision")
    else:
        previous = events[index - 1]
        require(status == 0x0EF00007 and previous["id"] == "profile_read_return"
                and (r(previous, "r4"), r(previous, "r6")) == (owner, r(returned, "r6"))
                and returned_bytes(previous, 406) == returned_bytes(returned, 406),
                "Original EOF status or preserved buffer bytes differ")
        position, data = None, b""
    return {"trace_index": index, "requested_bytes": requested, "returned_bytes": length,
            "return_status": status, "matched_byte_offset": position, "sha256": stock.digest(data)}


def build(run):
    evidence = stock.check(run)
    require(evidence["trace_sha256"] == TRACE_SHA256, "Unexpected original profile trace identity")
    events = [json.loads(row) for row in (run / "trace.jsonl").read_bytes().splitlines()]
    profiles, active, written = [], {}, bytearray()
    r, word = stock.reg, stock.word
    transfers = iter(evidence["profile"]["transfers"])
    for i, row in enumerate(events):
        event = row["id"]
        if event == "native_open" and stock.cstring(stock.memory(row)) == stock.PROFILE.encode("ascii") and r(row, "r2") == 3:
            returned = events[i + 2]
            owner = r(row, "r0")
            require(returned["id"] == "native_open_return" and r(returned, "r4") == owner and r(returned, "r0") == 0
                    and word(returned, 8) != 0 and owner not in active, "Original profile open did not name a new handle")
            profile = {"open_index": i, "reads": [], "closed_index": None}
            active[owner] = ((word(returned, 4), word(returned, 8), owner), profile)
            profiles.append(profile)
        elif event == "profile_read_call" and r(row, "r4") in active:
            identity, profile = active[r(row, "r4")]
            profile["reads"].append(read_result(events, identity, i, written))
        elif event == "native_close" and r(row, "r0") in active:
            identity, profile = active.pop(r(row, "r0"))
            lower, returned = events[i + 1:i + 3]
            require(lower["id"] == "fs_close" and returned["id"] == "native_close_return"
                    and (r(lower, "r0"), r(lower, "r1"), r(returned, "r4")) == identity
                    and word(row, 8) == identity[1] and r(returned, "r0") == word(returned, 8) == 0,
                    "Original profile close did not clear the same handle")
            profile["closed_index"] = i
        elif event == "profile_backend_write":
            spec = next(transfers)
            data = stock.chunked(row, "r1", spec["bytes"])
            require(stock.digest(data) == spec["sha256"], "Profile revision write differs")
            start = spec["offset"]
            written[start:start + len(data)] = data
    require(len(profiles) == 2 and profiles[0]["closed_index"] is not None and profiles[1]["closed_index"] is None
            and [len(profile["reads"]) for profile in profiles] == [2, 5]
            and stock.digest(written) == evidence["profile"]["sha256"], "Profile lifetimes or final byte image differ")
    return {"evidence": PROOF, "trace_sha256": TRACE_SHA256, "trace_events": evidence["trace_events"],
            "snapshot_sha256": stock.SNAPSHOT, "image_sha256": stock.IMAGE, "profile_sha256": stock.digest(written),
            "profiles": profiles}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("record", "verify"))
    parser.add_argument("run", type=Path)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    args = parser.parse_args(argv)
    result = build(args.run)
    content = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.action == "record":
        require(not args.ledger.exists(), "Recording needs an unused output path")
        cpmap_shards.atomic_write(args.ledger, content)
    else:
        stored = args.ledger.read_bytes().replace(b"\r\n", b"\n")
        require(stock.digest(stored) == LEDGER_SHA256 and stored == content.encode("ascii"),
                "The pinned XAVC read ledger differs")
    print(f"{PROOF}: exact native XML reads, SHA-256 {stock.digest(content.encode('ascii'))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
