#!/usr/bin/env python3
"""Address -> decompile-dump index for the A6700 ``.c`` dumps under the analysis tree.

  python -m tools.research.a6700_dump_index build
  python -m tools.research.a6700_dump_index lookup 0x00b44e46

A Ghidra dump is named ``<ADDR8>-<name>.c`` (for example ``00B44E46-FUN_00b44e46.c``); the address
is read from that prefix and nothing inside the file is trusted for it. Files under ``sony-gpl/``
are kernel source, not decompile output, and are counted but not indexed by address.

Identity check: each dump address is looked up in the ``functions`` table of every built
``ghidra__*.sqlite`` strmap. ``in_strmap`` lists the strmap files whose program has a function
starting at that address. A dump directory name alone does not identify the program; this
membership is the evidence, and a dump in no strmap is recorded as ``none`` rather than guessed.

Output: ``artifacts/a6700-boot/analysis/dump-index/decompile_dumps.sqlite`` (new file; an existing
index is never replaced). Tables: ``meta``, ``dumps`` (path, address, name, sha256, bytes, lines,
in_strmap), with an index on ``address``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

from project_paths import PROJECT_ROOT

TOOL_VERSION = "a6700_dump_index/1"
ANALYSIS_REL = Path("artifacts") / "a6700-boot" / "analysis"
STRMAP_DIR = ANALYSIS_REL / "strmap"
DEFAULT_OUT = ANALYSIS_REL / "dump-index" / "decompile_dumps.sqlite"
DUMP_RE = re.compile(r"^([0-9A-Fa-f]{8})-(.+)\.c$")
SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE dumps (path TEXT PRIMARY KEY, dir TEXT NOT NULL, address INTEGER NOT NULL, name TEXT NOT NULL,
                    sha256 TEXT NOT NULL, bytes INTEGER NOT NULL, lines INTEGER NOT NULL, in_strmap TEXT NOT NULL);
CREATE INDEX dumps_address ON dumps(address);
"""


class DumpIndexError(RuntimeError):
    """The index cannot be built safely; nothing is written."""


def scan(root: Path) -> tuple[list[dict], dict]:
    """Decompile dumps and a count of the other ``.c`` files, relative to ``root``."""
    dumps: list[dict] = []
    other = {"kernel_source_sony_gpl": 0, "other_c_unindexed": 0}
    for dirpath, _, files in os.walk(root):
        for name in sorted(files):
            if not name.endswith(".c"):
                continue
            path = Path(dirpath) / name
            rel = path.relative_to(root).as_posix()
            if rel.startswith("sony-gpl/"):
                other["kernel_source_sony_gpl"] += 1
                continue
            match = DUMP_RE.match(name)
            if not match:
                other["other_c_unindexed"] += 1
                continue
            data = path.read_bytes()
            dumps.append({"path": rel, "dir": path.parent.relative_to(root).as_posix(),
                          "address": int(match.group(1), 16), "name": match.group(2),
                          "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
                          "lines": data.count(b"\n") + (0 if data.endswith(b"\n") or not data else 1)})
    dumps.sort(key=lambda d: (d["address"], d["path"]))
    return dumps, other


def strmap_functions(strmap_dir: Path) -> dict[str, set[int]]:
    """Function start addresses per built ghidra__ strmap (read-only; stored VA decoded to 64-bit)."""
    result: dict[str, set[int]] = {}
    for path in sorted(strmap_dir.glob("ghidra__*.sqlite")):
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            starts = {int(value) & ((1 << 64) - 1) for (value,) in connection.execute("SELECT start FROM functions")}
        finally:
            connection.close()
        result[path.name] = starts
    return result


def annotate(dumps: list[dict], strmaps: dict[str, set[int]]) -> None:
    for dump in dumps:
        hits = sorted(name for name, starts in strmaps.items() if dump["address"] in starts)
        dump["in_strmap"] = ",".join(hits) if hits else "none"


def build(root: Path, out: Path, strmap_dir: Path) -> dict:
    if out.exists():
        raise DumpIndexError(f"refusing to overwrite existing index {out}")
    dumps, other = scan(root)
    strmaps = strmap_functions(strmap_dir)
    annotate(dumps, strmaps)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".sqlite.tmp")
    if tmp.exists():
        tmp.unlink()
    connection = sqlite3.connect(tmp)
    try:
        connection.executescript(SCHEMA)
        meta = {"tool": "a6700_dump_index", "tool_version": TOOL_VERSION,
                "built_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "root": str(root), "strmaps_checked": json.dumps(sorted(strmaps)),
                "dumps": str(len(dumps)), "other": json.dumps(other, sort_keys=True)}
        connection.executemany("INSERT INTO meta VALUES (?, ?)", sorted(meta.items()))
        connection.executemany(
            "INSERT INTO dumps VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [(d["path"], d["dir"], d["address"], d["name"], d["sha256"], d["bytes"], d["lines"],
              d["in_strmap"]) for d in dumps])
        connection.commit()
    finally:
        connection.close()
    os.replace(tmp, out)
    checked = sum(1 for d in dumps if d["in_strmap"] != "none")
    return {"out": str(out), "dumps": len(dumps), "in_some_strmap": checked, "other": other,
            "strmaps_checked": sorted(strmaps)}


def lookup(out: Path, address: int) -> list[tuple]:
    connection = sqlite3.connect(f"file:{out}?mode=ro", uri=True)
    try:
        return connection.execute("SELECT path, name, sha256, lines, in_strmap FROM dumps WHERE address = ? ORDER BY path",
                                  (address,)).fetchall()
    finally:
        connection.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="tools.research.a6700_dump_index", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--root", type=Path, default=PROJECT_ROOT / ANALYSIS_REL)
    b.add_argument("--strmap-dir", type=Path, default=PROJECT_ROOT / STRMAP_DIR)
    b.add_argument("--out", type=Path, default=PROJECT_ROOT / DEFAULT_OUT)
    lk = sub.add_parser("lookup")
    lk.add_argument("address")
    lk.add_argument("--out", type=Path, default=PROJECT_ROOT / DEFAULT_OUT)
    args = parser.parse_args(argv)
    try:
        if args.cmd == "build":
            print(json.dumps(build(args.root, args.out, args.strmap_dir), indent=1, sort_keys=True))
        else:
            for path, name, digest, lines, in_strmap in lookup(args.out, int(args.address, 16)):
                print(f"{path}\t{name}\tlines={lines}\tsha256={digest[:16]}\tin_strmap={in_strmap}")
    except DumpIndexError as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
