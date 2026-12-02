#!/usr/bin/env python3
"""Export the Ghidra function/instruction listing of the CP program (read-only HTTP).

The ILCE-6700 CP image is mixed AArch32 ARM and Thumb-2. Function extents and the
instruction set of each function are taken from the analysed Ghidra program on the
``ghidra-cp`` server (port 8091) instead of being guessed from raw bytes:

* ``find_functions`` lists every function entry (paged);
* ``disassemble_function`` lists the instruction addresses of one function (the
  instructions Ghidra decoded in that function; literal pools and other data inside
  the extent are not listed);
* the ARM/Thumb mode of a function is decided by decoding its listed instruction
  addresses with Capstone in both modes and comparing the mnemonics with Ghidra's.

Only GET requests are issued, one sequential client (one connection). Nothing is
written to the Ghidra project. The export is stored under ``artifacts/analysis/cpmap``
(git-ignored) with the program identity, so :mod:`cpmap_scan` can pin it.

    python -m tools.research.cpmap_ghidra export cpapp-b.bin --out artifacts/analysis/cpmap
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import sys
import time

from capstone import CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB, Cs

IMAGE_SHA256 = "61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559"
IMAGE_BYTES = 17_892_024
IMAGE_BASE = 0x108000
SCHEMA = "cpmap-ghidra-functions-v1"
FILENAME = "ghidra_functions.jsonl"
MN_SAMPLE = 24  # leading mnemonics kept per function for the mode decision


class ExportError(RuntimeError):
    pass


def _base_mn(text: str) -> str:
    """Mnemonic of a Ghidra or Capstone instruction text without suffix noise."""
    mn = text.strip().split(None, 1)[0].lower() if text.strip() else ""
    mn = re.sub(r"\.(w|n)$", "", mn)
    return mn


def _norm(mn: str) -> str:
    """Normalize a mnemonic enough to compare Ghidra and Capstone spellings."""
    mn = _base_mn(mn)
    mn = re.sub(r"\.(w|n)$", "", mn)
    # Ghidra drops/keeps the S suffix and condition differently from Capstone.
    mn = re.sub(r"(eq|ne|cs|hs|cc|lo|mi|pl|vs|vc|hi|ls|ge|lt|gt|le)$", "", mn) if len(mn) > 3 else mn
    mn = mn.rstrip("s") if len(mn) > 3 else mn
    return mn


def decide_mode(data: bytes, base: int, addrs: list[int], mnemonics: list[str]) -> tuple[str, int, int]:
    """Return ``(mode, arm_score, thumb_score)`` for one function.

    The score counts the listed instruction addresses whose Capstone decode in that
    mode has the same normalized mnemonic as Ghidra, plus the instruction-boundary
    agreement. Ties and all-zero scores are reported as ``ambiguous``.
    """
    scores = {}
    for name, mode in (("arm", CS_MODE_ARM), ("thumb", CS_MODE_THUMB)):
        md = Cs(CS_ARCH_ARM, mode)
        score = 0
        for a, mn in zip(addrs, mnemonics):
            off = a - base
            if off < 0 or off + 2 > len(data):
                continue
            if name == "arm" and (a & 3):
                continue
            ins = next(md.disasm(data[off:off + 4], a, 1), None)
            if ins is None:
                continue
            if _norm(ins.mnemonic) == _norm(mn):
                score += 1
        scores[name] = score
    a, t = scores["arm"], scores["thumb"]
    if a == t:
        # Instruction-address parity: an odd 2-aligned address cannot be ARM.
        if any(x & 3 for x in addrs):
            return "thumb", a, t
        return "ambiguous", a, t
    return ("arm" if a > t else "thumb"), a, t


class _Client:
    def __init__(self, port: int):
        self.conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)

    def get_instructions(self, path: str, stop_at: int, max_bytes: int = 6_000_000) -> tuple[list[tuple[int, str]], bool]:
        """Stream a ``disassemble_function`` response and stop once an instruction at or
        above ``stop_at`` appears (bodies that swallow other functions are huge).

        Returns ``(instructions, complete)``; ``complete`` is False when the stream was cut
        at ``max_bytes`` before reaching ``stop_at`` or the end of the listing.
        """
        pat = re.compile(rb'\{"address":"([0-9a-f]+)","instruction":"([^"]*)"\}')
        for attempt in range(3):
            try:
                self.conn.request("GET", path)
                r = self.conn.getresponse()
                buf = b""
                out: list[tuple[int, str]] = []
                pos = 0
                total = 0
                finished = False
                while True:
                    chunk = r.read(65536)
                    if not chunk:
                        finished = True
                        break
                    total += len(chunk)
                    buf += chunk
                    last = 0
                    for m in pat.finditer(buf, pos):
                        out.append((int(m.group(1), 16), m.group(2).decode("ascii", "replace")))
                        last = m.end()
                    if last:
                        buf = buf[last:]
                        pos = 0
                    if out and out[-1][0] >= stop_at:
                        break
                    if total >= max_bytes:
                        break
                if not finished:
                    self.conn.close()  # abandon the rest of the oversized body
                    self.conn = http.client.HTTPConnection("127.0.0.1", self.conn.port, timeout=60)
                    return out, bool(out and out[-1][0] >= stop_at)
                return out, True
            except (http.client.HTTPException, OSError):
                self.conn.close()
                self.conn = http.client.HTTPConnection("127.0.0.1", self.conn.port, timeout=60)
                time.sleep(0.5 * (attempt + 1))
        raise ExportError(f"GET failed: {path}")

    def get(self, path: str) -> dict:
        for attempt in range(3):
            try:
                self.conn.request("GET", path)
                r = self.conn.getresponse()
                body = r.read()
                return json.loads(body)
            except (http.client.HTTPException, OSError, json.JSONDecodeError):
                self.conn.close()
                time.sleep(0.5 * (attempt + 1))
        raise ExportError(f"GET failed: {path}")


def export(image: Path, out_dir: Path, port: int, program: str, limit: int | None = None) -> Path:
    data = image.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    if sha != IMAGE_SHA256 or len(data) != IMAGE_BYTES:
        raise ExportError(f"image identity mismatch: {sha} / {len(data)}")
    cl = _Client(port)
    q = f"program={program}"
    meta = cl.get(f"/get_metadata?{q}")
    if meta.get("base_address") != "00108000" or meta.get("total_memory_size") != IMAGE_BYTES \
            or meta.get("language") != "ARM:LE:32:v7":
        raise ExportError(f"unexpected Ghidra program: {meta}")
    starts: list[int] = []
    offset = 0
    while True:
        page = cl.get(f"/find_functions?{q}&limit=2000&offset={offset}")
        fs = page["functions"]
        starts.extend(int(f["address"], 16) for f in fs)
        offset += len(fs)
        if not fs or offset >= page["total"]:
            break
    starts = sorted(set(starts))
    if limit:
        starts = starts[:limit]
    out_dir.mkdir(parents=True, exist_ok=True)
    partial = out_dir / (FILENAME + ".partial")
    done: dict[int, str] = {}
    if partial.exists():
        for line in partial.read_text(encoding="utf-8").splitlines()[1:]:
            try:
                done[json.loads(line)["va"]] = line
            except Exception:
                pass
    header = {
        "schema": SCHEMA, "image_sha256": sha, "image_bytes": len(data), "image_base": IMAGE_BASE,
        "ghidra": {"port": port, "program": program, "language": meta["language"],
                   "function_count": meta["function_count"], "base_address": meta["base_address"]},
        "functions": len(starts),
    }
    t0 = time.time()
    with partial.open("w", encoding="utf-8") as fh:
        fh.write(json.dumps(header, sort_keys=True) + "\n")
        for k, va in enumerate(starts):
            line = done.get(va)
            if line is None:
                nxt = starts[k + 1] if k + 1 < len(starts) else IMAGE_BASE + IMAGE_BYTES
                listing, complete = cl.get_instructions(
                    f"/disassemble_function?{q}&function=0x{va:x}", nxt)
                # Extent rule: only instructions in [va, next function entry) belong to the
                # function; Ghidra bodies that swallow other functions are clipped here.
                listing = [(a, t) for a, t in listing if va <= a < nxt]
                addrs = [a for a, _ in listing]
                mns = [_base_mn(t) for _, t in listing]
                mode, a, t = decide_mode(data, IMAGE_BASE, addrs[:MN_SAMPLE], mns[:MN_SAMPLE])
                rec = {"va": va, "mode": mode, "arm_score": a, "thumb_score": t,
                       "n": len(addrs), "ins": addrs, "complete": complete}
                line = json.dumps(rec, sort_keys=True, separators=(",", ":"))
            fh.write(line + "\n")
            if k % 2000 == 0:
                fh.flush()
                print(f"{k}/{len(starts)} {time.time() - t0:.0f}s", file=sys.stderr, flush=True)
    final = out_dir / FILENAME
    os.replace(partial, final)
    return final


def load(path: Path) -> tuple[dict, list[dict]]:
    with path.open("r", encoding="utf-8") as fh:
        header = json.loads(fh.readline())
        funcs = [json.loads(line) for line in fh]
    if header.get("schema") != SCHEMA or header.get("image_sha256") != IMAGE_SHA256:
        raise ExportError("function export identity mismatch")
    return header, funcs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Export the Ghidra CP function/instruction listing (read-only).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("image")
    e.add_argument("--out", required=True)
    e.add_argument("--port", type=int, default=8091)
    e.add_argument("--program", default="/cpapp-b.bin")
    e.add_argument("--limit", type=int, default=0)
    args = ap.parse_args(argv)
    p = export(Path(args.image), Path(args.out), args.port, args.program, args.limit or None)
    print(f"wrote {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
