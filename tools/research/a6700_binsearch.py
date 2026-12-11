"""Whole-tree searches over the ILCE-6700 AP module tree (F-120, F-121, F-129).

    python -m tools.research.a6700_binsearch importers u_osal_reg_sync_msg_queue_cb [--root DIR]
    python -m tools.research.a6700_binsearch qid 0x003E014D [--root DIR] [--window 8]
    python -m tools.research.a6700_binsearch consts 0x19DA1B8 --cp          # movw/movt in cpapp-b.bin
    python -m tools.research.a6700_binsearch consts 0x19DA1B8 --file X.ko   # movz/movk or movw/movt
    python -m tools.research.a6700_binsearch consts 0x19DA1B8 [--root DIR]  # every ELF of the tree

``importers`` lists every ELF file under ``--root`` (default: ``usr_full``, see
``a6700_address_map.USR_FULL``) whose dynamic symbol table imports (undefined) or exports the symbol.
Files are pre-filtered by the ELF magic and a byte search for the name, so only candidates are parsed;
the Grep tool and a whole-tree ``grep -a`` miss names in binaries or run past the foreground limit.

``qid`` finds a 32-bit queue id in AArch64 ELF code three ways: the little-endian literal anywhere in the
file, a ``movz``/``movk`` pair that builds it in one register (low half ``hw=0``, high half ``hw=1``,
within ``--window`` instructions), and a lone ``movz``/``movk`` of the low half (listed separately as
weaker candidates). Ids built from tables or at run time are not found; the report says so.

``consts`` finds the code that builds a constant (F-129): AArch64 ``movz``/``movk`` chains (every non-zero
16-bit half in one register within ``--window`` instructions), Thumb-2 and A32 pairs (low half by ``movw``,
Thumb ``movs rd,#imm8``, Thumb ``mov.w rd,#modified-imm`` or A32 ``mov rd,#rotated-imm8``; high half by
``movt`` of the same register; F-163, F-167), and the little-endian literal. ELF files are scanned in their
executable sections (AArch64: movz/movk; ARM: Thumb and A32); a raw image needs ``--arch`` and ``--base``
(``--cp`` is ``cpapp-b.bin``, ARM and Thumb, base ``0x108000``). The scan reads the raw encodings at every
halfword (Thumb) or word (A32), never a linear sweep, so data blocks cannot hide a site; for the same
reason a hit may sit inside another instruction: confirm it with ``a6700_disasm``. An anchor without its
other half is listed under ``partial``: a low half without the MOVT, and a MOVT of the high half whose low
half is not built by a move in the window (marked ``(MOVT)``; its ``implied`` value is the constant it
forms with the nearest low half). That MOVT-only list is the census to use when the low half is loaded
or computed. A sweep-based census (Capstone over the image) silently misses sites after a data block.

Cost and mode (F-216, F-212): ``--cp`` or ``--file`` scans one image and answers in seconds; use it for
``cpapp-b.bin`` constants. A whole-tree scan (no ``--file``/``--cp``) reads every file of the tree once on
all cores (``--jobs N`` to limit; native engine): about 1 s with a warm file cache and tens of seconds cold
on the 50k-file ``usr_full`` tree. The pure-Python engine takes minutes: run it in the background. Progress
lines go to stderr every 5 s. Partial rows are only counted per file unless ``--partial`` is
given (F-179); ``--within LO:HI`` restricts sites to address ranges (e.g. one function) so a common small
immediate does not flood. The tree mode scans ELF files only; ``cpapp-b.bin``, ``av-cam.bin`` and other
raw images need ``--cp`` or ``--file ... --arch``.

Engines: the Rust crate ``tools/native/a6700-binsearch`` (built on first use, ``--engine auto``) and the
pure-Python functions here (``--engine python``), which give the same JSON.

Inputs and setup: the extracted module tree under ``artifacts/a6700-boot/analysis/usr_full`` (created by
the ILCE-6700 rootfs extraction, docs/A6700_SESSION_SETUP.md) or ``--root``; for ``--cp`` the CP image from
``a6700_address_map``; ``cargo`` for the native engine (``ensure_ready()`` builds it; without cargo the
Python engine runs); ``pyelftools`` from ``requirements.txt`` for the fallback.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
from array import array
from pathlib import Path
from typing import Iterator, List, Optional, Sequence

from project_paths import PROJECT_ROOT

DEFAULT_ROOT = PROJECT_ROOT / "artifacts" / "a6700-boot" / "analysis" / "usr_full"
ELF_MAGIC = b"\x7fELF"
CRATE_DIR = PROJECT_ROOT / "tools" / "native" / "a6700-binsearch"
BIN_ENV = "A6700_BINSEARCH_BIN"
CP_BASE = 0x108000
ENGINES = ("auto", "native", "python")
PARTIAL_LINES = 25   # partial rows printed per file in text mode; --json has all of them


class BinsearchError(Exception):
    pass


# ---- native engine -------------------------------------------------------------------------------

def native_binary(environ=None) -> Path:
    environ = os.environ if environ is None else environ
    if environ.get(BIN_ENV):
        return Path(environ[BIN_ENV])
    return CRATE_DIR / "target" / "release" / ("a6700-binsearch.exe" if os.name == "nt" else "a6700-binsearch")


def ensure_ready(environ=None, quiet: bool = True) -> Optional[Path]:
    """Build the Rust engine when it is missing or older than its sources; None when cargo is absent
    or the build fails (the Python engine runs then)."""
    environ = os.environ if environ is None else environ
    binary = native_binary(environ)
    if environ.get(BIN_ENV):
        return binary if binary.is_file() else None
    srcs = [CRATE_DIR / "Cargo.toml", *sorted((CRATE_DIR / "src").glob("*.rs"))]
    if binary.is_file() and binary.stat().st_mtime >= max(p.stat().st_mtime for p in srcs):
        return binary
    cargo = shutil.which("cargo")
    if not cargo:
        if not quiet:
            print("a6700_binsearch: cargo not found (https://rustup.rs); using the Python engine", file=sys.stderr)
        return None
    print(f"a6700_binsearch: building: cargo build --release --manifest-path {CRATE_DIR / 'Cargo.toml'}",
          file=sys.stderr)
    proc = subprocess.run([cargo, "build", "--release", "--manifest-path", str(CRATE_DIR / "Cargo.toml")],
                          capture_output=True, text=True)
    if proc.returncode != 0 or not binary.is_file():
        print(f"a6700_binsearch: native build failed, using the Python engine: {proc.stderr.strip()[-400:]}",
              file=sys.stderr)
        return None
    return binary


def run_native(args: Sequence[str], engine: str = "auto", progress: bool = False):
    """Parsed JSON of the Rust engine, or None when ``engine`` allows the Python fallback and it is absent.
    ``progress``: the engine's stderr progress lines (whole-tree scans, F-212) are forwarded as they come."""
    if engine == "python":
        return None
    binary = ensure_ready(quiet=engine != "native")
    if binary is None:
        if engine == "native":
            raise BinsearchError(f"native engine not available: cargo build --release --manifest-path "
                                 f"{CRATE_DIR / 'Cargo.toml'}")
        return None
    if progress:
        proc = subprocess.Popen([str(binary), *map(str, args)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        err_lines: List[str] = []

        def pump():
            for line in proc.stderr:
                err_lines.append(line)
                if "files," in line:
                    print(line.rstrip(), file=sys.stderr, flush=True)
        t = threading.Thread(target=pump, daemon=True)
        t.start()
        out = proc.stdout.read()
        proc.wait()
        t.join()
        if proc.returncode != 0:
            msg = "".join(l for l in err_lines if "files," not in l).strip()
            raise BinsearchError(msg or f"{binary} exited {proc.returncode}")
        return json.loads(out)
    proc = subprocess.run([str(binary), *map(str, args)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise BinsearchError(proc.stderr.strip() or f"{binary} exited {proc.returncode}")
    return json.loads(proc.stdout)


def elf_files(root: Path) -> Iterator[Path]:
    if not root.is_dir():
        raise BinsearchError(f"module tree {root} missing: extract the ILCE-6700 rootfs into it "
                             "(docs/A6700_SESSION_SETUP.md) or pass --root")
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            path = Path(dirpath) / name
            if path.is_symlink():
                continue
            try:
                with open(path, "rb") as fh:
                    if fh.read(4) != ELF_MAGIC:
                        continue
            except OSError:
                continue
            yield path


def dynsym_role(data: bytes, symbol: str) -> Optional[str]:
    """``import`` / ``export`` when the ELF's .dynsym holds ``symbol``, else None."""
    from io import BytesIO

    from elftools.common.exceptions import ELFError
    from elftools.elf.elffile import ELFFile
    try:
        elf = ELFFile(BytesIO(data))
        sec = elf.get_section_by_name(".dynsym") or elf.get_section_by_name(".symtab")
        if sec is None:
            return None
        for sym in sec.iter_symbols():
            if sym.name == symbol:
                return "import" if sym["st_shndx"] == "SHN_UNDEF" else "export"
    except (ELFError, struct.error, ValueError):
        return None
    return None


def importers(symbol: str, root: Path, engine: str = "python") -> List[dict]:
    native = run_native(["importers", symbol, root], engine) if Path(root).is_dir() else None
    if native is not None:
        return native
    needle = symbol.encode()
    out = []
    for path in elf_files(root):
        data = path.read_bytes()
        if needle not in data:
            continue
        role = dynsym_role(data, symbol)
        out.append({"file": path.relative_to(root).as_posix(), "role": role or "string only"})
    return sorted(out, key=lambda r: (r["role"] != "import", r["file"]))


def _movw(word: int):
    """(kind, hw, imm16, rd) for an AArch64 MOVZ/MOVK (32- or 64-bit), else None."""
    op = word & 0x7F800000
    if op == 0x52800000:
        kind = "movz"
    elif op == 0x72800000:
        kind = "movk"
    else:
        return None
    return kind, (word >> 21) & 3, (word >> 5) & 0xFFFF, word & 31


def exec_ranges(data: bytes) -> List[tuple]:
    """(file offset, size, vaddr) of executable sections; the whole file when the ELF does not parse."""
    from io import BytesIO

    from elftools.common.exceptions import ELFError
    from elftools.elf.elffile import ELFFile
    try:
        elf = ELFFile(BytesIO(data))
        if elf["e_machine"] != "EM_AARCH64":
            return []
        return [(s["sh_offset"], s["sh_size"], s["sh_addr"]) for s in elf.iter_sections()
                if s["sh_flags"] & 0x4 and s["sh_type"] == "SHT_PROGBITS"]
    except (ELFError, struct.error, ValueError):
        return []


def scan_qid(data: bytes, qid: int, window: int = 8) -> dict:
    lo, hi = qid & 0xFFFF, (qid >> 16) & 0xFFFF
    lit = struct.pack("<I", qid)
    literals, start = [], 0
    while (i := data.find(lit, start)) >= 0:
        literals.append(i)
        start = i + 1
    pairs, lone = [], []
    for off, size, vaddr in exec_ranges(data):
        words = struct.unpack_from(f"<{size // 4}I", data, off)
        decoded = [_movw(w) for w in words]
        for i, d in enumerate(decoded):
            if not d or d[1] != 0 or d[2] != lo:
                continue
            rd = d[3]
            hit = None
            for j in range(max(0, i - window), min(len(decoded), i + window + 1)):
                e = decoded[j]
                if j != i and e and e[0] == "movk" and e[1] == 1 and e[2] == hi and e[3] == rd:
                    hit = j
                    break
            site = vaddr + 4 * i
            if hit is not None:
                pairs.append({"va": f"0x{site:X}", "high_va": f"0x{vaddr + 4 * hit:X}", "reg": rd})
            elif lo:
                lone.append({"va": f"0x{site:X}", "reg": rd})
    return {"literal_offsets": [f"0x{x:X}" for x in literals], "movz_movk_pairs": pairs, "low_half_only": lone}


def low_half_regex(lo: int) -> "re.Pattern[bytes]":
    """Byte pattern of every MOVZ/MOVK (w or x, any Rd, hw=0) whose imm16 is ``lo``: a C-speed pre-filter."""
    words = {struct.pack("<I", base | (lo << 5) | rd)
             for base in (0x52800000, 0x72800000, 0xD2800000, 0xF2800000) for rd in range(32)}
    return re.compile(b"|".join(re.escape(w) for w in sorted(words)))


def qid_search(qid: int, root: Path, window: int = 8, engine: str = "python") -> List[dict]:
    native = run_native(["qid", hex(qid), root, window], engine) if Path(root).is_dir() else None
    if native is not None:
        return sorted(native, key=lambda r: r["file"])
    lit = struct.pack("<I", qid)
    low = low_half_regex(qid & 0xFFFF)
    out = []
    for path in elf_files(root):
        data = path.read_bytes()
        if lit not in data and not low.search(data):
            continue
        res = scan_qid(data, qid, window)
        if res["literal_offsets"] or res["movz_movk_pairs"] or res["low_half_only"]:
            out.append({"file": path.relative_to(root).as_posix(), **res})
    return sorted(out, key=lambda r: r["file"])


# ---- consts (F-129) --------------------------------------------------------------------------------

def const_ranges(data: bytes) -> List[tuple]:
    """(file offset, size, address, arch, section) per executable PROGBITS section and arch to decode."""
    from io import BytesIO

    from elftools.common.exceptions import ELFError
    from elftools.elf.elffile import ELFFile
    try:
        elf = ELFFile(BytesIO(data))
        arches = {"EM_AARCH64": ("a64",), "EM_ARM": ("thumb", "arm")}.get(elf["e_machine"], ())
        return [(s["sh_offset"], s["sh_size"], s["sh_addr"], a, s.name) for s in elf.iter_sections()
                if s["sh_flags"] & 0x4 and s["sh_type"] == "SHT_PROGBITS" for a in arches]
    except (ELFError, struct.error, ValueError):
        return []


def _ror32(v: int, n: int) -> int:
    n &= 31
    return ((v >> n) | (v << (32 - n))) & 0xFFFFFFFF if n else v


def _thumb_expand(imm12: int) -> int:
    imm8 = imm12 & 0xFF
    if imm12 >> 10 == 0:
        return [imm8, (imm8 << 16) | imm8, (imm8 << 24) | (imm8 << 8), imm8 * 0x01010101][(imm12 >> 8) & 3]
    return _ror32(0x80 | (imm8 & 0x7F), (imm12 >> 7) & 0x1F)


def _thumb_dec(h1: int, h2: Optional[int]):
    """(is_movt, value, rd) of what a Thumb halfword starts: MOVT (value = imm16) or a low-half builder
    (value = the register it sets): MOVW T3, ``movs rd,#imm8`` T1, ``mov.w rd,#modified-imm`` T2 (F-163)."""
    if h1 & 0xF800 == 0x2000:
        return False, h1 & 0xFF, (h1 >> 8) & 7
    if h2 is None or h2 & 0x8000:
        return None
    rd = (h2 >> 8) & 0xF
    if h1 & 0xFBEF == 0xF04F:
        return False, _thumb_expand((((h1 >> 10) & 1) << 11) | (((h2 >> 12) & 7) << 8) | (h2 & 0xFF)), rd
    k = h1 & 0xFBF0
    if k not in (0xF240, 0xF2C0):
        return None
    imm = ((h1 & 0xF) << 12) | (((h1 >> 10) & 1) << 11) | (((h2 >> 12) & 7) << 8) | (h2 & 0xFF)
    return k == 0xF2C0, imm, rd


def _arm_dec(w: int):
    """A32 MOVT, MOVW and ``mov rd,#rotated-imm8`` as (is_movt, value, rd) (F-163)."""
    if w >> 28 == 0xF:
        return None
    rd = (w >> 12) & 0xF
    if w & 0x0FEF0000 == 0x03A00000:
        return False, _ror32(w & 0xFF, 2 * ((w >> 8) & 0xF)), rd
    k = w & 0x0FF00000
    if k not in (0x03000000, 0x03400000):
        return None
    return k == 0x03400000, (((w >> 16) & 0xF) << 12) | (w & 0xFFF), rd


def _thumb_anchor_halfwords(lo: int, hi: int) -> set:
    """Every halfword that can start a low-half builder of ``lo`` or the MOVT of ``hi``: a fast filter
    so the Python fallback decodes only candidates."""
    def mov16(op, imm):
        return op | ((imm >> 12) & 0xF) | (((imm >> 11) & 1) << 10)
    out = {mov16(0xF240, lo)}
    if hi:
        out.add(mov16(0xF2C0, hi))
    if lo < 256:
        out |= {0x2000 | (rd << 8) | lo for rd in range(8)}
    out |= {0xF04F | (i << 10) | (s << 4) for i in (0, 1) for s in (0, 1)}
    return out


def scan_consts(data: bytes, value: int, window: int, ranges: Sequence[tuple]) -> dict:
    """``matches`` (every part found) and ``partial`` (one anchor only) of one file; see the module doc."""
    full, partial = [], []

    def site(va, parts, rd, arch, sec):
        return {"va": f"0x{va:X}", "parts": [f"0x{p:X}" for p in parts], "reg": rd, "arch": arch, "section": sec}

    def short(va, rd, arch, sec):
        return {"va": f"0x{va:X}", "reg": rd, "arch": arch, "section": sec}

    for off, size, addr, arch, sec in ranges:
        end = min(off + size, len(data))
        code = data[min(off, end):end]
        if arch == "a64":
            need = [k for k in range(4) if (value >> (16 * k)) & 0xFFFF]
            half = [(value >> (16 * k)) & 0xFFFF for k in range(4)]
            words = array("I", code[:len(code) // 4 * 4])
            if sys.byteorder != "little":
                words.byteswap()
            dec = [_movw(w) for w in words]
            for i, d in enumerate(dec):
                if not d or d[1] != need[0] or d[2] != half[d[1]]:
                    continue
                rd, parts = d[3], []
                for k in need[1:]:
                    for j in range(max(0, i - window), min(len(dec), i + window + 1)):
                        e = dec[j]
                        if j != i and e and e[1] == k and e[2] == half[k] and e[3] == rd:
                            parts.append(addr + 4 * j)
                            break
                va = addr + 4 * i
                if len(parts) == len(need) - 1 and (len(need) > 1 or d[0] == "movz"):
                    full.append(site(va, parts, rd, arch, sec))
                else:
                    partial.append(short(va, rd, arch, sec))
        elif arch in ("thumb", "arm"):
            lo, hi = value & 0xFFFF, (value >> 16) & 0xFFFF
            if arch == "thumb":
                units = array("H", code[:len(code) // 2 * 2])
                step = 2
            else:
                units = array("I", code[:len(code) // 4 * 4])
                step = 4
            if sys.byteorder != "little":
                units.byteswap()
            n = len(units)

            def dec(k):
                if arch == "thumb":
                    return _thumb_dec(units[k], units[k + 1] if k + 1 < n else None)
                return _arm_dec(units[k])
            span = window * (4 // step)

            def near(i):
                return range(max(0, i - span), min(n, i + span + 1))

            def low_ok(v):
                return v & 0xFFFF == lo and (hi != 0 or v == lo)
            if arch == "thumb":
                anchors = _thumb_anchor_halfwords(lo, hi)
                cand = (k for k, h in enumerate(units) if h in anchors)
            else:
                cand = (k for k, w in enumerate(units) if w >> 28 != 0xF and (w >> 20) & 0xFF in (0x30, 0x34, 0x3A, 0x3B))
            for i in cand:
                d = dec(i)
                if not d:
                    continue
                is_movt, v, rd = d
                va = addr + i * step
                if not is_movt and low_ok(v):
                    if not hi:
                        full.append(site(va, [], rd, arch, sec))
                        continue
                    hit = next((j for j in near(i)
                                if j != i and (e := dec(j)) and e[0] and e[1] == hi and e[2] == rd), None)
                    if hit is None:
                        # F-159: the nearest MOVT on the same register names the address this half builds.
                        other = next(((j, e[1]) for j in near(i)
                                      if j != i and (e := dec(j)) and e[0] and e[2] == rd), None)
                        row = short(va, rd, arch, sec)
                        row["companion"] = f"0x{addr + other[0] * step:X}" if other else None
                        row["implied"] = f"0x{(other[1] << 16) | lo:X}" if other else None
                        partial.append(row)
                    else:
                        full.append(site(va, [addr + hit * step], rd, arch, sec))
                elif is_movt and hi and v == hi:
                    # F-163: a MOVT of the high half whose low half no movw/movs/mov builds in the window.
                    if any(j != i and (e := dec(j)) and not e[0] and e[2] == rd and e[1] & 0xFFFF == lo
                           for j in near(i)):
                        continue
                    other = next(((j, e[1] & 0xFFFF) for j in near(i)
                                  if j != i and (e := dec(j)) and not e[0] and e[2] == rd), None)
                    row = short(va, rd, arch, sec)
                    row["companion"] = f"0x{addr + other[0] * step:X}" if other else None
                    row["implied"] = f"0x{(hi << 16) | other[1]:X}" if other else None
                    row["anchor"] = "high"
                    partial.append(row)
    return {"matches": full, "partial": partial}


def _partial_note(p: dict, value: int) -> str:
    """F-159: the full address a partial's companion half implies, and whether it is the query."""
    if "implied" not in p:
        return "one half found (companion not decoded for this arch)"
    if p["implied"] is None:
        if p.get("anchor") == "high":
            return ("MOVT only: no movw/movs/mov low half on this register in the window "
                    "(loaded, computed or a different constant)")
        return "no MOVT on this register in the window; half of a different value"
    same = int(p["implied"], 16) == value
    return (f"companion {p['companion']} implies {p['implied']}"
            + ("" if same else f" != queried 0x{value:X} (cannot form it)"))


def consts_row(name: str, data: bytes, value: int, window: int, ranges: Sequence[tuple]) -> Optional[dict]:
    lit = struct.pack("<I", value) if value < 1 << 32 else struct.pack("<Q", value)
    literals, start = [], 0
    while (i := data.find(lit, start)) >= 0:
        literals.append(i)
        start = i + 1
    res = scan_consts(data, value, window, ranges)
    if not (literals or res["matches"] or res["partial"]):
        return None
    return {"file": name, "literal_offsets": [f"0x{x:X}" for x in literals], **res}


RAW_HINT = ("a raw image needs --arch a64|thumb|arm|arm+thumb: consts VALUE --file {path} --arch ARCH "
            "[--base ADDR] (the CP image is --cp)")
TREE_STATS: Optional[tuple] = None   # (ELF count, non-ELF count) of the last native tree scan


def consts_search(value: int, *, root: Optional[Path] = None, file: Optional[Path] = None,
                  base: int = 0, arch: Optional[str] = None, window: int = 8,
                  engine: str = "python", jobs: int = 0, progress: bool = False) -> List[dict]:
    global TREE_STATS
    TREE_STATS = None
    if value <= 0 or value >= 1 << 64:
        raise BinsearchError("consts needs a value in 1..2^64-1")
    if file is not None and not Path(file).is_file():
        raise BinsearchError(f"{file}: no such file")
    if file is not None and not arch:
        with open(file, "rb") as fh:
            if fh.read(4) != ELF_MAGIC:       # fail before any scan (F-212)
                raise BinsearchError(RAW_HINT.format(path=file))
    args = ["consts", hex(value), window] + (["--file", file, "--base", hex(base)] + (["--arch", arch] if arch else [])
                                             if file else ["--root", root])
    if file is None and not Path(root).is_dir():
        list(elf_files(Path(root)))           # raises the named error
    stats_path = None
    if file is None and engine != "python":
        fd, stats_path = tempfile.mkstemp(prefix="binsearch-stats-")
        os.close(fd)
        args += ["--stats", stats_path] + (["--jobs", jobs] if jobs else []) + (["--progress"] if progress else [])
    try:
        native = run_native(args, engine, progress=progress and file is None)
        if native is not None and stats_path:
            try:
                n_elf, n_other = Path(stats_path).read_text().split()
                TREE_STATS = (int(n_elf), int(n_other))
            except (OSError, ValueError):
                pass
    finally:
        if stats_path:
            try:
                os.unlink(stats_path)
            except OSError:
                pass
    if native is not None:
        return sorted(native, key=lambda r: r["file"])
    rows = []
    if file is not None:
        data = Path(file).read_bytes()
        if data[:4] == ELF_MAGIC:
            ranges = const_ranges(data)
        elif arch in ("a64", "thumb", "arm", "arm+thumb"):
            ranges = [(0, len(data), base, a, "") for a in (("thumb", "arm") if arch == "arm+thumb" else (arch,))]
        else:
            raise BinsearchError(RAW_HINT.format(path=file))
        if value >> 32 and any(r[3] != "a64" for r in ranges):
            raise BinsearchError("movw/movt build 32-bit values only")
        row = consts_row(Path(file).name, data, value, window, ranges)
        rows += [row] if row else []
    else:
        for path in sorted(elf_files(Path(root))):
            data = path.read_bytes()
            ranges = [r for r in const_ranges(data) if not value >> 32 or r[3] == "a64"]
            row = consts_row(path.relative_to(root).as_posix(), data, value, window, ranges)
            rows += [row] if row else []
    return sorted(rows, key=lambda r: r["file"])


def tree_file_stats(root: Path) -> tuple:
    """(ELF count, non-ELF count) under root: the tree mode scans ELFs only, so a raw image in the
    tree would be silently skipped (a false-negative class); the summary line reports the skips."""
    n_elf = n_other = 0
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            p = Path(dirpath) / name
            if p.is_symlink():
                continue
            try:
                with open(p, "rb") as fh:
                    is_elf = fh.read(4) == ELF_MAGIC
            except OSError:
                continue
            if is_elf:
                n_elf += 1
            else:
                n_other += 1
    return n_elf, n_other


def parse_within(text: str) -> List[tuple]:
    """F-179: ``LO:HI[,LO:HI...]`` address ranges (hex or decimal, HI exclusive)."""
    out = []
    for part in text.split(","):
        lo, sep, hi = part.strip().partition(":")
        if not sep:
            raise BinsearchError(f"--within {part!r}: expected LO:HI")
        try:
            out.append((int(lo, 0), int(hi, 0)))
        except ValueError:
            raise BinsearchError(f"--within {part!r}: LO and HI must be integers") from None
    return out


def filter_within(rows: list, ranges: Sequence[tuple]) -> list:
    """Keep only matches and partials whose address lies in a range; literals (file offsets) are
    dropped because they have no code address. Rows left empty are removed."""
    def inside(va: str) -> bool:
        v = int(va, 16)
        return any(lo <= v < hi for lo, hi in ranges)
    out = []
    for r in rows:
        m = [x for x in r["matches"] if inside(x["va"])]
        pt = [x for x in r["partial"] if inside(x["va"])]
        if m or pt:
            out.append({**r, "matches": m, "partial": pt, "literal_offsets": []})
    return out


def only_hits(rows: list, cmd: str) -> list:
    """Rows with at least one real hit (F-173): consts = construction site or literal; qid = literal or pair."""
    if cmd == "consts":
        return [r for r in rows if r["matches"] or r["literal_offsets"]]
    return [r for r in rows if r["literal_offsets"] or r["movz_movk_pairs"]]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("importers", help="ELF files whose dynsym imports or exports SYMBOL")
    p.add_argument("symbol")
    q = sub.add_parser("qid", help="literal and movz/movk sites of a 32-bit queue id")
    q.add_argument("qid", type=lambda s: int(s, 0))
    q.add_argument("--window", type=int, default=8)
    c = sub.add_parser("consts", help="movz/movk and movw/movt sites (and the literal) of a constant; --cp/--file: seconds, "
                      "whole tree: seconds to a few minutes (I/O bound, parallel; progress on stderr)")
    c.add_argument("value", type=lambda s: int(s, 0))
    c.add_argument("path", nargs="?", help=argparse.SUPPRESS)   # misuse hint only: the spelling is --file PATH
    c.add_argument("--jobs", type=int, default=0, help="whole-tree scan: worker threads (default: all cores; "
                   "native engine only)")
    c.add_argument("--window", type=int, default=8, help="instructions between the halves (default 8)")
    c.add_argument("--file", type=Path, help="one ELF or raw image instead of the tree")
    c.add_argument("--base", type=lambda s: int(s, 0), default=0, help="raw image: address of offset 0")
    c.add_argument("--arch", choices=("a64", "thumb", "arm", "arm+thumb"), help="raw image: instruction set")
    c.add_argument("--cp", action="store_true",
                   help="the CP image cpapp-b.bin (ARM with Thumb functions: --arch arm+thumb, base 0x108000)")
    c.add_argument("--partial", action="store_true",
                   help="list the partial rows (one half only); default: one count per file (F-179)")
    c.add_argument("--within", help="LO:HI[,LO:HI...] keep only sites inside these address ranges, e.g. a "
                   "function's bounds; drops literal offsets (F-179)")
    for x in (q, c):
        x.add_argument("--only-hits", action="store_true",
                       help="drop files without a hit (partial / low-half-only rows count as no hit)")
    for x in (p, q, c):
        x.add_argument("--root", type=Path, default=DEFAULT_ROOT)
        x.add_argument("--json", action="store_true")
        x.add_argument("--engine", choices=ENGINES, default="auto",
                       help="auto: Rust when it builds, else Python; native; python (reference)")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "consts":
            if args.path:
                raise BinsearchError(f"a file is not positional: use consts {args.value:#x} --file {args.path} "
                                     "--arch a64|thumb|arm|arm+thumb (--arch only for a raw image; ELF needs none)")
            if args.cp:
                from tools.research import a6700_address_map as amap
                args.file, args.base = PROJECT_ROOT / amap.resolve("cpapp-b.bin").path, CP_BASE
                args.arch = args.arch or "arm+thumb"
            rows = consts_search(args.value, root=args.root, file=args.file, base=args.base, arch=args.arch,
                                 window=args.window, engine=args.engine, jobs=args.jobs,
                                 progress=True)
            if args.within:
                rows = filter_within(rows, parse_within(args.within))
            if args.only_hits:
                rows = only_hits(rows, "consts")
            if args.json:
                print(json.dumps(rows, indent=1))
            else:
                for r in rows:
                    for m in r["matches"]:
                        tail = f" + {', '.join(m['parts'])}" if m["parts"] else ""
                        print(f"{r['file']}: {m['arch']:<5} {m['section'] or '-'} {m['va']}{tail} r{m['reg']}")
                    if r["literal_offsets"]:
                        print(f"{r['file']}: literal at file offsets {', '.join(r['literal_offsets'][:8])}"
                              + (" ..." if len(r["literal_offsets"]) > 8 else ""))
                    if r["partial"] and not args.only_hits and not args.partial:
                        print(f"{r['file']}: {len(r['partial'])} partial (one half only) not listed; "
                              "--partial lists them")
                    elif r["partial"] and not args.only_hits:
                        print(f"{r['file']}: {len(r['partial'])} partial (one half only; none builds "
                              f"0x{args.value:X}):")
                        for p in r["partial"][:PARTIAL_LINES]:
                            half = " (MOVT)" if p.get("anchor") == "high" else ""
                            print(f"  {p['va']} r{p['reg']}{half}: {_partial_note(p, args.value)}")
                        if len(r["partial"]) > PARTIAL_LINES:
                            print(f"  ... {len(r['partial']) - PARTIAL_LINES} more (--json lists all)")
                print(f"{len(rows)} file(s), {sum(len(r['matches']) for r in rows)} construction site(s) of "
                      f"0x{args.value:X}. Not searched: adrp/add, literal pools of other widths, arithmetic.")
                if not args.file and not args.cp:
                    n_elf, n_other = TREE_STATS or tree_file_stats(args.root)
                    print(f"tree: {n_elf} ELF file(s) scanned, {n_other} non-ELF file(s) skipped "
                          f"(a raw image outside ELF needs --file PATH --arch a64|thumb|arm|arm+thumb).")
            return 0
        if args.cmd == "importers":
            rows = importers(args.symbol, args.root, args.engine)
            if args.json:
                print(json.dumps(rows, indent=1))
            else:
                for r in rows:
                    print(f"{r['role']:<12} {r['file']}")
                print(f"{sum(r['role'] == 'import' for r in rows)} importer(s), "
                      f"{sum(r['role'] == 'export' for r in rows)} exporter(s) of {args.symbol}")
        else:
            rows = qid_search(args.qid, args.root, args.window, args.engine)
            if args.only_hits:
                rows = only_hits(rows, "qid")
            if args.json:
                print(json.dumps(rows, indent=1))
            else:
                for r in rows:
                    print(f"{r['file']}: literal {len(r['literal_offsets'])}, movz/movk pairs "
                          f"{[p['va'] for p in r['movz_movk_pairs']]}, low half only {len(r['low_half_only'])}")
                print(f"{len(rows)} file(s). Not searched: ids built from tables, arithmetic or run-time "
                      "values (F-121); a lone low half is a weak candidate only.")
    except BinsearchError as exc:
        print(f"a6700_binsearch: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
