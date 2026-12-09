"""Cached code index of the ILCE-6700 AP rootfs for ``a6700_trace modules`` (item 5 of the 2026-12-09 tool
batch).

``a6700_trace modules`` maps executed AP user blocks to rootfs ELF files by their code bytes. It read the
whole rootfs (about 540 MiB, minutes over ``/mnt/c``) and searched the joined executable segments once per
block. This module builds a one-time index of the executable segments (Rust, ``tools/native/a6700-binsearch``
``rootfs-index``) and answers a query by looking up only the executed blocks (``rootfs-modules``).

    python -m tools.research.a6700_rootfs_index build [--root DIR]     # one-time; also done on first use
    python -m tools.research.a6700_rootfs_index status [--root DIR]

API: ``resolve_modules(blocks, root)`` returns the ``procs`` mapping of ``a6700_trace.resolve_modules``
for ``blocks`` = ``[(vaddr, size, proc, code), ...]``. One difference, in both engines: only occurrences
whose ELF VA equals the block VA modulo 4 count toward the 64-hit cap (only those can give the page-aligned
load bias that is kept anyway); the old search also counted unaligned byte matches.

Index: ``artifacts/.host-state/a6700-rootfs-index/<rootfs name>/`` (git-ignored, not synced; rebuilt when
the rootfs file list, sizes or mtimes change): ``code.bin`` (executable PT_LOAD bytes), ``index.bin``
(``A6RFX001``: files, PT_LOADs, segments, positions sorted by their first 8 bytes), ``manifest.json``.

Inputs and setup: the extracted AP rootfs (``a6700_trace.rootfs_dir``: ``usr_full`` or ``A6700_ROOTFS``);
``cargo`` for the native engine (``ensure_ready()`` builds the crate and the index). Without cargo the
pure-Python engine reads the rootfs directly (slow, same result).
"""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from project_paths import PROJECT_ROOT
from tools.research import a6700_binsearch as bs

INDEX_ROOT = PROJECT_ROOT / "artifacts" / ".host-state" / "a6700-rootfs-index"
INDEX_FORMAT = "A6RFX001"
BLOCKS_MAGIC = b"A6RFB001"
MANIFEST = "manifest.json"
AP_USER_TOP = 1 << 48          # a6700_trace.AP_USER_TOP
CODE_BYTES = 16                # a6700_trace.resolve_modules compares the first 16 code bytes
PF_X = 1
CAP = 64


class IndexError_(Exception):
    """A missing input or a refused index (named message)."""


def say(msg: str) -> None:
    print(f"a6700_rootfs_index: {msg}", file=sys.stderr, flush=True)


# ---- index build and freshness ------------------------------------------------------------------

def fingerprint(root: Path) -> str:
    """SHA-256 over (path, size, mtime seconds) of every regular file under ``root`` (stat only)."""
    rows = []
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            p = Path(dirpath) / name
            if p.is_symlink():
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            rows.append(f"{p.relative_to(root).as_posix()}\t{st.st_size}\t{int(st.st_mtime)}")
    return hashlib.sha256("\n".join(sorted(rows)).encode()).hexdigest()


def index_dir(root: Path, environ=None) -> Path:
    environ = os.environ if environ is None else environ
    base = Path(environ["A6700_ROOTFS_INDEX"]) if environ.get("A6700_ROOTFS_INDEX") else INDEX_ROOT
    return base / Path(root).name


def ensure_ready(root: Path, environ=None, rebuild: bool = False) -> Optional[Path]:
    """The index directory for ``root``, built (once) by the Rust engine; None when cargo is absent."""
    root = Path(root)
    if not root.is_dir():
        raise IndexError_(f"AP rootfs missing: {root}. Extract the ILCE-6700 usr partition there "
                          "(docs/A6700_SESSION_SETUP.md section 2.10, usr_full) or set A6700_ROOTFS")
    binary = bs.ensure_ready(environ)
    if binary is None:
        return None
    out = index_dir(root, environ)
    fp = fingerprint(root)
    man = out / MANIFEST
    if not rebuild and man.is_file():
        try:
            data = json.loads(man.read_text(encoding="utf-8"))
        except ValueError:
            data = {}
        if data.get("format") == INDEX_FORMAT and data.get("fingerprint") == fp:
            return out
    say(f"building the code index of {root} into {out} (one-time)")
    proc = subprocess.run([str(binary), "rootfs-index", str(root), str(out)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise IndexError_(f"index build failed: {binary} rootfs-index {root} {out}: {proc.stderr.strip()}")
    stats = json.loads(proc.stdout)
    man.write_text(json.dumps({"format": INDEX_FORMAT, "fingerprint": fp, "root": root.name, **stats},
                              indent=1), encoding="utf-8")
    return out


# ---- query ----------------------------------------------------------------------------------------

def user_blocks(blocks: Sequence[Tuple[int, int, int, bytes]]) -> List[Tuple[int, int, int, bytes]]:
    return [(va, size, proc, bytes(code[:min(size, CODE_BYTES)])) for va, size, proc, code in blocks
            if va < AP_USER_TOP]


def write_blocks(path: Path, blocks: Sequence[Tuple[int, int, int, bytes]]) -> None:
    with open(path, "wb") as fh:
        fh.write(BLOCKS_MAGIC + struct.pack("<Q", len(blocks)))
        for va, size, proc, code in blocks:
            fh.write(struct.pack("<QIQB", va, size, proc, len(code)) + code)


def resolve_modules(blocks: Sequence[Tuple[int, int, int, bytes]], root: Path, environ=None,
                    engine: str = "auto") -> dict:
    """``procs`` of ``a6700_trace.resolve_modules`` (see the module doc for the cap rule)."""
    ub = user_blocks(blocks)
    if engine != "python":
        d = ensure_ready(Path(root), environ)
        if d is not None:
            with tempfile.TemporaryDirectory() as tmp:
                bf = Path(tmp) / "blocks.bin"
                write_blocks(bf, ub)
                binary = bs.ensure_ready(environ)
                proc = subprocess.run([str(binary), "rootfs-modules", str(d), str(bf)],
                                      capture_output=True, text=True)
            if proc.returncode != 0:
                raise IndexError_(f"rootfs-modules failed: {proc.stderr.strip()}")
            return json.loads(proc.stdout)
        if engine == "native":
            raise IndexError_("native engine not available: cargo build --release --manifest-path "
                              f"{bs.CRATE_DIR / 'Cargo.toml'}")
    return resolve_python(ub, DirRootfs(Path(root)))


class DirRootfs:
    """Pure-Python engine: the executable PT_LOAD bytes of every ELF under ``root``, read directly."""

    def __init__(self, root: Path):
        from tools.research.a6700_trace import elf_loads
        self.loads: Dict[str, list] = {}
        self.segs: List[Tuple[int, int, str, int]] = []      # (blob start, length, relpath, vaddr)
        self.exec: Dict[Tuple[str, int], int] = {}            # (relpath, load vaddr) -> blob start
        parts, pos = [], 0
        for p in sorted(bs.elf_files(Path(root))):
            data = p.read_bytes()
            loads = elf_loads(data)
            if not loads:
                continue
            rel = p.relative_to(root).as_posix()
            self.loads[rel] = loads
            for va, off, fsz, _msz, flags in loads:
                if flags & PF_X and fsz:
                    seg = data[off:off + fsz]
                    self.segs.append((pos, len(seg), rel, va))
                    self.exec.setdefault((rel, va), pos)
                    parts.append(seg)
                    pos += len(seg)
        self.blob = b"".join(parts)
        self.starts = [s[0] for s in self.segs]

    def find(self, code: bytes, cls: int) -> List[Tuple[str, int]]:
        out = []
        i = self.blob.find(code)
        while i >= 0:
            start, ln, rel, va = self.segs[bisect.bisect_right(self.starts, i) - 1]
            eva = va + i - start
            if i + len(code) <= start + ln and eva % 4 == cls:
                out.append((rel, eva))
                if len(out) > CAP:
                    return []
            i = self.blob.find(code, i + 1)
        return out

    def bytes_at(self, rel: str, va: int, n: int) -> bytes:
        for sva, _off, fsz, _msz, flags in self.loads[rel]:
            if sva <= va < sva + fsz:
                if not flags & PF_X or (rel, sva) not in self.exec:
                    return b""
                start = self.exec[(rel, sva)]
                seg_end = next(s + ln for s, ln, r, v in self.segs if s == start)
                o = start + va - sva
                return self.blob[o:min(o + min(n, sva + fsz - va), seg_end)]
        return b""


def resolve_python(blocks: Sequence[Tuple[int, int, int, bytes]], fs: DirRootfs) -> dict:
    """The algorithm of ``a6700_trace.resolve_modules`` with the aligned cap (the native engine's twin)."""
    by_proc: Dict[int, list] = {}
    for va, size, proc, code in blocks:
        by_proc.setdefault(proc, []).append((va, size, code))
    procs = {}
    for proc, tbs in sorted(by_proc.items()):
        tbs.sort()
        vas = [t[0] for t in tbs]
        done = [False] * len(tbs)
        mods = []

        def matches(rel, bias, idx):
            va, _s, code = tbs[idx]
            return bool(code) and va - bias >= 0 and fs.bytes_at(rel, va - bias, len(code)) == code

        def members(rel, bias):
            got = []
            for sva, _off, fsz, msz, flags in fs.loads[rel]:
                if not flags & PF_X:
                    continue
                lo, hi = bias + sva, bias + sva + max(fsz, msz)
                for idx in range(bisect.bisect_left(vas, lo), bisect.bisect_left(vas, hi)):
                    if not done[idx] and matches(rel, bias, idx):
                        got.append(idx)
            return got

        for i, (va, _size, code) in enumerate(tbs):
            if done[i] or len(code) < 8:
                continue
            cands = {(rel, va - eva) for rel, eva in fs.find(code, va % 4) if (va - eva) % 0x1000 == 0}
            if not cands:
                continue
            best = max(sorted(cands), key=lambda c: len(members(*c)))
            got = members(*best)
            for idx in got:
                done[idx] = True
            rel, bias = best
            mods.append({"path": rel, "bias": bias, "tbs": len(got),
                         "segments": [[bias + sva, bias + sva + msz, off, flags]
                                      for sva, off, _fsz, msz, flags in fs.loads[rel]]})
        mods.sort(key=lambda m: m["segments"][0][0])
        procs[f"0x{proc:x}"] = {"tbs": len(tbs), "unmatched": done.count(False), "modules": mods}
    return procs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("build", "status"))
    ap.add_argument("--root", type=Path, help="rootfs (default: a6700_trace.rootfs_dir())")
    args = ap.parse_args(argv)
    try:
        if args.root is None:
            from tools.research import a6700_trace
            args.root = a6700_trace.rootfs_dir()
        if args.cmd == "build":
            d = ensure_ready(args.root, rebuild=True)
            if d is None:
                raise IndexError_("cargo not found: install Rust (https://rustup.rs) to build the index")
        d = index_dir(args.root)
        print((d / MANIFEST).read_text(encoding="utf-8") if (d / MANIFEST).is_file() else f"no index in {d}")
    except (IndexError_, bs.BinsearchError) as exc:
        print(f"a6700_rootfs_index: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
