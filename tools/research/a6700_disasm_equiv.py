"""Equivalence and timing check: ``a6700_disasm`` fast xrefs engine vs the Capstone sweep.

Runs ``find_xrefs`` with both engines on the same file, target and ``--max-bytes`` and
requires identical results (matches, scanned bytes, truncation). Read-only.

    python -m tools.research.a6700_disasm_equiv <file> <target> [<target> ...] \\
        [--arch thumb] [--base 0x108000] [--space ghidra] [--max-bytes N]

Targets are in the chosen address space. The fast engine is timed on the same scan.
Exit 0 when every target matches, 1 on any difference, 2 on a refusal.
"""
from __future__ import annotations

import argparse
import sys
import time
from typing import Sequence

from tools.research import a6700_disasm as dis


def compare(path: str, target: int, *, arch: str | None, base: int | None, space: str | None,
            max_bytes: int | None) -> dict:
    """Run both engines; return timings and whether the results are identical."""
    cap_limit = max_bytes if max_bytes is not None else dis.DEFAULT_MAX_BYTES
    t0 = time.perf_counter()
    slow = dis.find_xrefs(path, target, space=space, arch=arch, base=base,
                          max_bytes=cap_limit, engine="capstone")
    t1 = time.perf_counter()
    fast = dis.find_xrefs(path, target, space=space, arch=arch, base=base,
                          max_bytes=cap_limit, engine="fast")
    t2 = time.perf_counter()
    return {
        "target": target,
        "matches": len(slow["matches"]),
        "identical": slow == fast,
        "capstone_s": t1 - t0,
        "fast_s": t2 - t1,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.research.a6700_disasm_equiv",
                                     description=__doc__.splitlines()[0])
    parser.add_argument("file")
    parser.add_argument("targets", nargs="+", type=lambda t: int(t, 0))
    parser.add_argument("--arch", choices=dis.ARCHES)
    parser.add_argument("--base", type=lambda t: int(t, 0))
    parser.add_argument("--space", choices=dis.SPACES)
    parser.add_argument("--max-bytes", type=lambda t: int(t, 0), default=None,
                        help="scan limit for both engines (default 8 MiB)")
    args = parser.parse_args(argv)
    failed = False
    for target in args.targets:
        try:
            row = compare(args.file, target, arch=args.arch, base=args.base,
                          space=args.space, max_bytes=args.max_bytes)
        except dis.DisasmError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        failed |= not row["identical"]
        print(f"0x{target:x}: {row['matches']} matches, "
              f"{'IDENTICAL' if row['identical'] else 'DIFFERENT'}, "
              f"capstone {row['capstone_s']:.2f}s, fast {row['fast_s']:.2f}s, "
              f"x{row['capstone_s'] / max(row['fast_s'], 1e-9):.0f}")
    return 1 if failed else 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
