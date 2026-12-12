"""Verify E9838 stock muxer header offers against the closed QEMU clip."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from struct import unpack

from project_paths import PROJECT_ROOT

LEDGER = PROJECT_ROOT / "docs/libmpr-map/stock-xavc-muxer-trace.json"
LEDGER_SHA256 = "9e76d5032ff150d9ad994fff577cb804b0fe2cd544aea33a9d5997ccd473ef40"
BASE = 0x06D00000
WRITE_CALLBACK = 0x837C13
SEEK_CALLBACK = 0x837B55


def reconcile(trace: bytes, clip: bytes) -> dict:
    probes = [row for line in trace.splitlines() if (row := json.loads(line))["type"] == "probe_hit"]
    counts = Counter(row["id"] for row in probes)
    seeks = {row["hit"]: row for row in probes if row["id"] == "header_seek"}
    writes = {row["hit"]: row for row in probes if row["id"] == "header_write"}
    if len(seeks) != counts["header_seek"] or len(writes) != counts["header_write"] or seeks.keys() != writes.keys():
        raise ValueError("Header seek and write probes must pair exactly by occurrence")
    headers = []
    count_only = 0
    for hit, entry in writes.items():
        write = {reg: int(value, 16) for reg, value in entry["regs"].items()}
        seek = {reg: int(value, 16) for reg, value in seeks[hit]["regs"].items()}
        if any(write[reg] != seek[reg] for reg in ("r0", "r1", "r4", "r5", "r6")):
            raise ValueError(f"Header {hit} changed the table, stream, size or box type before the write")
        if not write["r1"]:
            count_only += 1
            continue
        pointers = {int(row["addr"], 16): bytes.fromhex(row["hex"]) for row in entry["deref"]}
        size, = unpack("<Q", pointers[write["sp"]])
        offered = pointers[write["r2"]][:size]
        offset = seek["r2"] + (seek["r3"] << 32)
        callbacks = unpack("<II", pointers[write["r0"] + 8])
        if size not in (8, 16) or len(offered) != size or offered[4:8] != write["r6"].to_bytes(4, "big"):
            raise ValueError(f"Header {hit} disagrees with its original size or type")
        if callbacks != (BASE + WRITE_CALLBACK, BASE + SEEK_CALLBACK):
            raise ValueError(f"Header {hit} did not use the verified native callbacks")
        if clip[offset:offset + size] != offered:
            raise ValueError(f"Header {hit} differs from the closed file at {offset}")
        headers.append({"hit": hit, "file_offset": offset, "header_bytes": size, "box_word": write["r6"],
                        "box_size": (write["r5"] << 32) + write["r4"], "headers_sha256": sha256(offered).hexdigest(),
                        "matches_final": True})
    widths = Counter(row["header_bytes"] for row in headers)
    return {"clip_sha256": sha256(clip).hexdigest(), "trace_sha256": sha256(trace).hexdigest(),
            "probe_counts": dict(counts), "count_only_headers": count_only,
            "stream_callbacks": {"write": WRITE_CALLBACK, "seek": SEEK_CALLBACK}, "with_stream": len(headers),
            "outcomes": [{"matches_final": True, "bytes": width, "count": count}
                         for width, count in sorted(widths.items())], "headers": headers}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("clip", type=Path)
    args = parser.parse_args(argv)
    raw_ledger = LEDGER.read_bytes().replace(b"\r\n", b"\n")
    if sha256(raw_ledger).hexdigest() != LEDGER_SHA256:
        raise ValueError("E9838 trace ledger SHA-256 differs")
    expected = json.loads(raw_ledger)
    trace = args.trace.read_bytes()
    clip = args.clip.read_bytes()
    if sha256(trace).hexdigest() != expected["trace_sha256"] or sha256(clip).hexdigest() != expected["clip_sha256"]:
        raise ValueError("The trace and clip must match the pinned original E9838 observation")
    if reconcile(trace, clip) != expected:
        raise ValueError("The original header and closed-file reconciliation differs from the ledger")
    print(f"E9838: {expected['with_stream']} file-backed headers match, {expected['count_only_headers']} count-only")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
