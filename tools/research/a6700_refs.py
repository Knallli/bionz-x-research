"""Who-calls / who-references index for the a6700 CP image (P-002).

One pass over a flat Thumb-2 image builds a compact index; queries then answer from it in
milliseconds. The pass runs natively (``tools/native/a6700-index``, Rust, std only) or, when
that binary is not built, in pure Python (``build_index_python``). Both write identical bytes;
``tests/test_a6700_refs.py`` checks that on constructed fixtures.

Addresses are Ghidra addresses: file offset + the program's ``file_offset_to_ghidra`` from
``tools.research.a6700_address_map`` (``cpapp-b.bin``: ``0x108000``), the ``--space ghidra``
convention of ``tools.research.a6700_disasm``. Other flat images need ``--base``.

Usage, from the repository root:

    python -m tools.research.a6700_refs who 0x6BB1FC
    python -m tools.research.a6700_refs tree 0xB818B2 --depth 4
    python -m tools.research.a6700_refs vtable 0xD050AC
    python -m tools.research.a6700_refs vcalls --offset 0x64 --class DevCmdSetLineOut
    python -m tools.research.a6700_refs build            # (re)build and time the index
    ... --json, --image PATH --base 0x..., --engine auto|native|python

What is indexed (raw pattern scan at every 2-byte position, words at 4-byte positions;
data that looks like code gives false records, so every record is a lead, not proof):

* EDGE: Thumb-2 BL, BLX (to A32), B.W (T4, tail or long jump) and A32 BL/BLX immediates;
* MOVW: MOVW+MOVT to the same register within 24 bytes whose value lies in the image;
* WORD: aligned words whose value (Thumb bit cleared) lies in the image;
* LDRL: LDR (literal) T1/T2 whose literal word lies in the image;
* VCAL: ``ldr rV,[rObj,#0]; ldr rF,[rV,#off]; blx rF`` (each LDR within 16 bytes before the next);
* VTAB: runs of consecutive Thumb code pointers (>= 3, or >= 1 with RTTI); the word before
  the run is checked as an Itanium typeinfo pointer whose name string starts with ``N`` or a digit;
* PROL/ENTR: function-entry candidates (BL targets, vtable slots, odd MOVW/MOVT values,
  ``push {..,lr}`` prologues; B.W targets are kept but never used to snap a caller site).

Not indexed: register-indirect calls other than the VCAL form, ADR, 16-bit B, B.cond, and
pointers built arithmetically. "No callers" therefore means "no direct or table reference".
"""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import time
from array import array
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

from tools.research import a6700_address_map as amap

REPO_ROOT = Path(__file__).resolve().parents[2]
CRATE_DIR = REPO_ROOT / "tools" / "native" / "a6700-index"
CACHE_DIR = REPO_ROOT / "artifacts" / ".cache" / "a6700_refs"   # git-ignored (.cache/)
DEFAULT_PROGRAM = "cpapp-b.bin"
FORMAT = "v1"
MAGIC = b"A6IDX001"
MOVT_WINDOW = 24
VCALL_WINDOW = 16
NAME_MAX = 256
FAR_ENTRY = 0x10000          # an entry further back than this is reported as "far"
ENTRY_SCAN = 4096
BUILD_HINT = ("cargo build --release --manifest-path tools/native/a6700-index/Cargo.toml")

K_BL, K_BLX, K_BW, K_A32_BL, K_A32_BLX = range(5)
KIND_NAMES = {K_BL: "bl", K_BLX: "blx", K_BW: "b.w", K_A32_BL: "a32-bl", K_A32_BLX: "a32-blx"}
F_BL, F_BW, F_VSLOT, F_PROLOGUE, F_MOVW, F_A32BLX = 1, 2, 4, 8, 16, 32
FLAG_NAMES = ((F_BL, "bl-target"), (F_BW, "b.w-target"), (F_VSLOT, "vtable-slot"),
              (F_PROLOGUE, "prologue"), (F_MOVW, "movw/movt"), (F_A32BLX, "a32-blx-target"))
STRONG = F_BL | F_VSLOT | F_PROLOGUE | F_MOVW | F_A32BLX
SECTIONS = ("EDGE", "MOVW", "WORD", "LDRL", "PROL", "VCAL", "VTAB", "ENTR")


class RefsError(ValueError):
    """A refused image, address or index; the message says why."""


# ---- pure-Python index builder (same contract as src/main.rs) --------------

def _sext(value: int, bits: int) -> int:
    return value - (1 << bits) if value & (1 << (bits - 1)) else value


def _read_name(data: bytes, base: int, addr: int) -> bytes | None:
    off = addr - base
    if off < 0 or off >= len(data):
        return None
    out = bytearray()
    for i in range(NAME_MAX):
        if off + i >= len(data):
            return None
        c = data[off + i]
        if c == 0:
            break
        if not 0x21 <= c <= 0x7E:
            return None
        out.append(c)
        if i + 1 == NAME_MAX:
            return None
    if len(out) < 2:
        return None
    if out[0] == ord("N") or chr(out[0]).isdigit():
        return bytes(out)
    return None


def build_index_python(data: bytes, base: int) -> bytes:
    """Build the index in pure Python; byte-identical to the native builder."""
    n = len(data)
    hi_end = base + n
    hws = array("H")
    hws.frombytes(data[: n & ~1])
    if sys.byteorder != "little":
        hws.byteswap()

    def hw(off: int) -> int:
        return hws[off >> 1]

    def word_at(a: int) -> int | None:
        if a < base or a + 4 > hi_end:
            return None
        return int.from_bytes(data[a - base:a - base + 4], "little")

    def in_img(v: int) -> bool:
        return base <= (v & ~1) < hi_end

    def ldr_imm(p: int, limit: int):
        h = hw(p)
        if (h & 0xF800) == 0x6800 and p + 2 <= limit:
            return h & 7, (h >> 3) & 7, ((h >> 6) & 0x1F) * 4
        if (h & 0xFFF0) == 0xF8D0 and p + 4 <= limit:
            h2 = hw(p + 2)
            return h2 >> 12, h & 0xF, h2 & 0xFFF
        return None

    def back_ldr(end: int, ok):
        d = 2
        while d <= VCALL_WINDOW and d <= end:
            p = end - d
            r = ldr_imm(p, end)
            if r is not None and p + 2 <= n and ok(*r):
                return p, r[2], r[1]
            d += 2
        return None

    edges: list[tuple] = []
    movs: list[tuple] = []
    ldrs: list[tuple] = []
    prologues: list[int] = []
    vcalls: list[tuple] = []

    # Candidate first halfwords by high byte (odd byte index).
    cand = re.compile(rb"[\xf0-\xf7\x48-\x4f\xb5\xe9\x47\xf8]", re.DOTALL)
    for m in cand.finditer(data):
        p = m.start()
        if not p & 1:
            continue
        off = p - 1
        h1 = hw(off)
        top = h1 >> 8
        pc = base + off + 4
        four = off + 4 <= n
        h2 = hw(off + 2) if four else 0
        if four and (h1 & 0xF800) == 0xF000 and (h2 & 0x8000):
            s = (h1 >> 10) & 1
            j1 = (h2 >> 13) & 1
            j2 = (h2 >> 11) & 1
            i1 = (~(j1 ^ s)) & 1
            i2 = (~(j2 ^ s)) & 1
            imm = _sext((s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12)
                        | ((h2 & 0x7FF) << 1), 25)
            op = h2 & 0x5000
            hit = None
            if op == 0x5000:
                hit = (pc + imm, K_BL)
            elif op == 0x4000 and not h2 & 1:
                hit = ((pc & ~3) + imm, K_BLX)
            elif op == 0x1000:
                hit = (pc + imm, K_BW)
            if hit and base <= hit[0] < hi_end:
                edges.append((hit[0], base + off, hit[1]))
        if four and (h1 & 0xFBF0) == 0xF240 and not h2 & 0x8000:
            rd = (h2 >> 8) & 0xF
            lo = ((h1 & 0xF) << 12) | (((h1 >> 10) & 1) << 11) | (((h2 >> 12) & 7) << 8) | (h2 & 0xFF)
            k = 4
            while k <= MOVT_WINDOW and off + k + 4 <= n:
                t1 = hw(off + k)
                t2 = hw(off + k + 2)
                if (t1 & 0xFBF0) == 0xF2C0 and not t2 & 0x8000 and ((t2 >> 8) & 0xF) == rd:
                    hi = ((t1 & 0xF) << 12) | (((t1 >> 10) & 1) << 11) | (((t2 >> 12) & 7) << 8) | (t2 & 0xFF)
                    v = (hi << 16) | lo
                    if in_img(v):
                        movs.append((v, base + off, rd))
                    break
                k += 2
        lit = None
        if (h1 & 0xF800) == 0x4800:
            lit = (((pc & ~3) + (h1 & 0xFF) * 4) & 0xFFFFFFFF, (h1 >> 8) & 7)
        elif four and (h1 & 0xFF7F) == 0xF85F:
            imm = h2 & 0xFFF
            a = (pc & ~3) + imm if (h1 >> 7) & 1 else (pc & ~3) - imm
            lit = (a & 0xFFFFFFFF, h2 >> 12)
        if lit is not None:
            v = word_at(lit[0])
            if v is not None and in_img(v):
                ldrs.append((v, base + off, lit[0], lit[1]))
        if top == 0xB5 or (four and h1 == 0xE92D and (h2 & 0xE000) == 0x4000):
            prologues.append(base + off)
        if (h1 & 0xFF87) == 0x4780:
            rf = (h1 >> 3) & 0xF
            r1 = back_ldr(off, lambda rt, rn, imm: rt == rf)
            if r1 is not None:
                p, voff, rv = r1
                r2 = back_ldr(p, lambda rt, rn, imm: rt == rv and imm == 0)
                if r2 is not None:
                    q, _, robj = r2
                    vcalls.append((voff, base + off, base + p, base + q, (robj << 8) | (rv << 4) | rf))

    words_arr = array("I")
    words_arr.frombytes(data[: n & ~3])
    if sys.byteorder != "little":
        words_arr.byteswap()
    # A32 BL/BLX immediates at word positions.
    for m in re.finditer(rb"[\xeb\xfa\xfb]", data):
        p = m.start()
        if p & 3 != 3:
            continue
        off = p - 3
        w = words_arr[off >> 2]
        apc = base + off + 8
        imm = _sext(w & 0xFFFFFF, 24) << 2
        if (w & 0xFF000000) == 0xEB000000:
            dst, kind = apc + imm, K_A32_BL
        else:
            dst, kind = apc + imm + (((w >> 24) & 1) << 1), K_A32_BLX
        if base <= dst < hi_end:
            edges.append((dst, base + off, kind))

    words: list[tuple] = []
    vtables: list[tuple] = []
    names = bytearray()
    lo_ptr, hi_ptr = base, hi_end
    run_start = None
    nwords = len(words_arr)
    for i in range(nwords + 1):
        if i < nwords:
            v = words_arr[i]
            vc = v & ~1
            inside = lo_ptr <= vc < hi_ptr
            if inside:
                words.append((v, base + 4 * i))
            cp = inside and (v & 1) == 1
        else:
            cp = False
        if cp:
            if run_start is None:
                run_start = 4 * i
            continue
        if run_start is None:
            continue
        s = run_start
        run_start = None
        count = (4 * i - s) // 4
        tinfo, name = 0, None
        if s >= 4:
            t = words_arr[(s >> 2) - 1]
            np_ = word_at((t + 4) & 0xFFFFFFFF)
            if np_ is not None and in_img(t):
                nm = _read_name(data, base, np_)
                if nm is not None:
                    tinfo, name = t, nm
        if count >= 3 or name is not None:
            if name is not None:
                no, nl = len(names), len(name)
                names += name
            else:
                no, nl = 0, 0
            vtables.append((base + s, count, tinfo, no, nl))

    flags: dict[int, int] = {}
    for dst, _src, kind in edges:
        if kind in (K_BLX, K_A32_BL):
            continue
        f = F_BL if kind == K_BL else F_BW if kind == K_BW else F_A32BLX
        flags[dst] = flags.get(dst, 0) | f
    for p in prologues:
        flags[p] = flags.get(p, 0) | F_PROLOGUE
    for v, _site, _rd in movs:
        if v & 1:
            flags[v & ~1] = flags.get(v & ~1, 0) | F_MOVW
    for start, count, *_ in vtables:
        for k in range(count):
            a = word_at(start + 4 * k) & ~1
            flags[a] = flags.get(a, 0) | F_VSLOT
    entries = sorted(flags.items())

    edges.sort()
    movs.sort()
    words.sort()
    ldrs.sort()
    vcalls.sort()
    prologues.sort()

    out = bytearray(MAGIC)
    out += struct.pack("<III", base, n, len(SECTIONS))
    for tag, ncols, rows in (("EDGE", 3, edges), ("MOVW", 3, movs), ("WORD", 2, words),
                             ("LDRL", 4, ldrs), ("PROL", 1, [(p,) for p in prologues]),
                             ("VCAL", 5, vcalls), ("VTAB", 5, vtables), ("ENTR", 2, entries)):
        out += tag.encode() + struct.pack("<II", ncols, len(rows))
        for c in range(ncols):
            col = array("I", (r[c] for r in rows))
            if sys.byteorder != "little":
                col.byteswap()
            out += col.tobytes()
    out += b"NAME" + struct.pack("<I", len(names)) + names
    while len(out) % 4:
        out.append(0)
    return bytes(out)


# ---- index files -------------------------------------------------------------

def native_binary() -> Path | None:
    override = os.environ.get("A6700_INDEX_BIN")
    if override:
        return Path(override) if Path(override).is_file() else None
    exe = "a6700-index.exe" if os.name == "nt" else "a6700-index"
    path = CRATE_DIR / "target" / "release" / exe
    return path if path.is_file() else None


def build_index_native(image: Path, base: int, out: Path, binary: Path | None = None) -> None:
    binary = binary or native_binary()
    if binary is None:
        raise RefsError(f"native indexer not built; run: {BUILD_HINT}")
    out.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run([str(binary), str(image), hex(base), str(out)],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise RefsError(f"native indexer failed ({proc.returncode}): {proc.stderr.strip()}")


def _image_sha(image: Path, cache_dir: Path) -> str:
    st = image.stat()
    stamp = cache_dir / "sha256.json"
    key = str(image.resolve())
    try:
        known = json.loads(stamp.read_text())
    except (OSError, ValueError):
        known = {}
    hit = known.get(key)
    if hit and hit.get("size") == st.st_size and hit.get("mtime_ns") == st.st_mtime_ns:
        return hit["sha256"]
    sha = hashlib.sha256(image.read_bytes()).hexdigest()
    known[key] = {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "sha256": sha}
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        stamp.write_text(json.dumps(known, indent=1))
    except OSError:
        pass
    return sha


def index_path(image: Path, base: int, cache_dir: Path | None = None) -> Path:
    cache_dir = cache_dir or CACHE_DIR
    return cache_dir / f"{_image_sha(image, cache_dir)}-{base:08x}-{FORMAT}.idx"


def ensure_index(image: Path, base: int, engine: str = "auto", *, rebuild: bool = False,
                 cache_dir: Path | None = None) -> tuple[Path, dict]:
    """Return the cached index path, building it first when missing or ``rebuild``."""
    path = index_path(image, base, cache_dir)
    info = {"index": str(path), "built": False}
    if path.is_file() and not rebuild:
        return path, info
    use_native = engine == "native" or (engine == "auto" and native_binary() is not None)
    start = time.perf_counter()
    if use_native:
        build_index_native(image, base, path)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(build_index_python(image.read_bytes(), base))
        tmp.replace(path)
    info.update(built=True, engine="native" if use_native else "python",
                seconds=round(time.perf_counter() - start, 3))
    return path, info


# ---- index reader ------------------------------------------------------------

@dataclass
class Table:
    cols: list
    rows: int

    def range_eq(self, key: int, col: int = 0) -> range:
        c = self.cols[col]
        return range(bisect.bisect_left(c, key), bisect.bisect_right(c, key))

    def row(self, i: int) -> tuple:
        return tuple(c[i] for c in self.cols)


class Index:
    def __init__(self, blob: bytes, data: bytes) -> None:
        if blob[:8] != MAGIC:
            raise RefsError("not an a6700 refs index (bad magic)")
        self.base, self.size, nsec = struct.unpack_from("<III", blob, 8)
        self.data = data
        if len(data) != self.size:
            raise RefsError("index and image sizes differ")
        mv = memoryview(blob)
        pos = 20
        self.t: dict[str, Table] = {}
        for _ in range(nsec):
            tag = bytes(blob[pos:pos + 4]).decode()
            ncols, nrows = struct.unpack_from("<II", blob, pos + 4)
            pos += 12
            cols = []
            for _c in range(ncols):
                cols.append(mv[pos:pos + 4 * nrows].cast("I"))
                pos += 4 * nrows
            self.t[tag] = Table(cols, nrows)
        assert bytes(blob[pos:pos + 4]) == b"NAME"
        (nlen,) = struct.unpack_from("<I", blob, pos + 4)
        self.names = bytes(blob[pos + 8:pos + 8 + nlen])

    @classmethod
    def load(cls, path: Path, image: Path) -> "Index":
        return cls(path.read_bytes(), image.read_bytes())

    # -- primitives
    def word(self, addr: int) -> int | None:
        off = addr - self.base
        if off < 0 or off + 4 > self.size:
            return None
        return int.from_bytes(self.data[off:off + 4], "little")

    def entry_flags(self, addr: int) -> int:
        t = self.t["ENTR"]
        r = t.range_eq(addr)
        return t.cols[1][r.start] if r else 0

    def function_of(self, addr: int, *, accept_self: bool = False) -> dict | None:
        """Nearest strong entry candidate at or before ``addr`` (``addr`` itself when it is
        any entry candidate and ``accept_self``)."""
        t = self.t["ENTR"]
        if accept_self:
            f = self.entry_flags(addr)
            if f:
                return {"entry": addr, "flags": f, "distance": 0}
        i = bisect.bisect_right(t.cols[0], addr) - 1
        stop = max(-1, i - ENTRY_SCAN)
        while i > stop:
            if t.cols[1][i] & STRONG:
                e = t.cols[0][i]
                return {"entry": e, "flags": t.cols[1][i], "distance": addr - e,
                        "far": addr - e > FAR_ENTRY}
            i -= 1
        return None

    def vtable_at(self, addr: int) -> dict | None:
        t = self.t["VTAB"]
        i = bisect.bisect_right(t.cols[0], addr + 8) - 1
        if i < 0:
            return None
        start, count, tinfo, no, nl = t.row(i)
        if not start - 8 <= addr < start + 4 * count:
            return None
        return self._vt(start, count, tinfo, no, nl)

    def _vt(self, start, count, tinfo, no, nl) -> dict:
        raw = self.names[no:no + nl].decode() if nl else None
        return {"base": start, "count": count, "typeinfo": tinfo or None,
                "rtti": raw, "class": demangle(raw) if raw else None}

    def vtables(self) -> Iterable[dict]:
        t = self.t["VTAB"]
        for i in range(t.rows):
            yield self._vt(*t.row(i))

    # -- reference queries
    def refs(self, target: int, *, code: bool = True) -> dict:
        values = sorted({target, target | 1}) if code else [target]
        out: dict[str, list] = {"calls": [], "movw_movt": [], "words": [], "ldr_literal": []}
        e = self.t["EDGE"]
        for i in e.range_eq(target):
            _dst, src, kind = e.row(i)
            out["calls"].append({"site": src, "kind": KIND_NAMES[kind],
                                 "function": self._fn(src)})
        for v in values:
            m = self.t["MOVW"]
            for i in m.range_eq(v):
                val, site, rd = m.row(i)
                out["movw_movt"].append({"site": site, "rd": rd, "value": val,
                                         "function": self._fn(site)})
            w = self.t["WORD"]
            for i in w.range_eq(v):
                val, addr = w.row(i)
                rec = {"addr": addr, "value": val}
                vt = self.vtable_at(addr)
                if vt and addr >= vt["base"]:
                    rec["vtable"] = dict(vt, slot=(addr - vt["base"]) // 4,
                                         slot_offset=addr - vt["base"])
                out["words"].append(rec)
            ld = self.t["LDRL"]
            for i in ld.range_eq(v):
                val, site, lit, rt = ld.row(i)
                out["ldr_literal"].append({"site": site, "literal": lit, "rt": rt, "value": val,
                                           "function": self._fn(site)})
        for k in out:
            out[k].sort(key=lambda r: r.get("site", r.get("addr")))
        return out

    def _fn(self, site: int) -> int | None:
        f = self.function_of(site)
        return f["entry"] if f else None

    def vcalls(self, offset: int) -> list[dict]:
        t = self.t["VCAL"]
        out = []
        for i in t.range_eq(offset):
            off, blx, sl, vl, regs = t.row(i)
            out.append({"blx": blx, "slot_ldr": sl, "vptr_ldr": vl, "offset": off,
                        "obj_reg": regs >> 8, "vptr_reg": (regs >> 4) & 0xF,
                        "fn_reg": regs & 0xF, "function": self._fn(blx)})
        return out

    # -- instruction boundary (F-008)
    def boundary(self, entry: int, addr: int) -> dict:
        if entry == addr:
            return {"status": "entry"}
        if addr - entry > FAR_ENTRY:
            return {"status": "unchecked", "reason": "entry too far back"}
        import capstone
        md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
        lo = entry - self.base
        chunk = self.data[lo:addr - self.base + 4]
        last = entry
        for ins in md.disasm(chunk, entry):
            if ins.address == addr:
                return {"status": "boundary"}
            if ins.address < addr < ins.address + ins.size:
                return {"status": "mid-instruction", "insn": ins.address,
                        "text": f"{ins.mnemonic} {ins.op_str}".strip()}
            if ins.address > addr:
                break
            last = ins.address + ins.size
        return {"status": "undecodable", "decoded_to": last}


def demangle(raw: str) -> str:
    """Minimal Itanium nested-name demangler for typeinfo names (``N3VDF5ClassE``)."""
    s = raw
    nested = s.startswith("N") and s.endswith("E")
    if nested:
        s = s[1:-1]
    parts = []
    i = 0
    while i < len(s):
        m = re.match(r"\d+", s[i:])
        if not m:
            return raw
        ln = int(m.group())
        i += len(m.group())
        if ln == 0 or i + ln > len(s):
            return raw
        parts.append(s[i:i + ln])
        i += ln
    if not parts or (len(parts) > 1 and not nested):
        return raw
    return "::".join(parts)


def flag_names(flags: int) -> list[str]:
    return [name for bit, name in FLAG_NAMES if flags & bit]


# ---- commands ----------------------------------------------------------------

def cmd_who(ix: Index, addr: int, *, data: bool = False) -> dict:
    res: dict = {"query": addr}
    if data:
        res["refs"] = ix.refs(addr, code=False)
        return res
    q = addr & ~1
    fn = ix.function_of(q, accept_self=True)
    res["function"] = fn
    if fn:
        res["boundary"] = ix.boundary(fn["entry"], q)
        res["refs"] = ix.refs(fn["entry"])
        if fn["entry"] != q:
            res["refs_to_query"] = ix.refs(q)
    else:
        res["refs"] = ix.refs(q)
    return res


def _callers(ix: Index, entry: int) -> list[dict]:
    refs = ix.refs(entry)
    out = []
    for c in refs["calls"]:
        out.append({"kind": c["kind"], "site": c["site"], "function": c["function"]})
    for w in refs["words"]:
        if "vtable" in w:
            vt = w["vtable"]
            out.append({"kind": "vtable", "site": w["addr"], "vtable": vt["base"],
                        "slot": vt["slot"], "class": vt["class"], "rtti": vt["rtti"]})
        else:
            out.append({"kind": "word", "site": w["addr"]})
    for m in refs["movw_movt"]:
        out.append({"kind": "movw/movt", "site": m["site"], "function": m["function"]})
    for ld in refs["ldr_literal"]:
        out.append({"kind": "ldr-literal", "site": ld["site"], "function": ld["function"]})
    return out


def cmd_tree(ix: Index, addr: int, depth: int, max_nodes: int = 400) -> dict:
    q = addr & ~1
    root_fn = ix.function_of(q, accept_self=True)
    root = root_fn["entry"] if root_fn else q
    seen = {root}
    budget = [max_nodes]

    def walk(entry: int, d: int) -> dict:
        node = {"function": entry, "flags": flag_names(ix.entry_flags(entry)), "callers": []}
        if d >= depth:
            return node
        for c in _callers(ix, entry):
            fn = c.get("function")
            if c["kind"] in ("bl", "blx", "b.w", "a32-bl", "a32-blx") and fn is not None:
                if fn in seen or budget[0] <= 0:
                    c["seen"] = True
                    node["callers"].append(c)
                    continue
                seen.add(fn)
                budget[0] -= 1
                c["node"] = walk(fn, d + 1)
            node["callers"].append(c)
        return node

    return {"query": addr, "root": root, "boundary": ix.boundary(root, q) if root_fn else None,
            "depth": depth, "tree": walk(root, 0)}


def materializers(ix: Index, base: int) -> dict:
    """MOVW/MOVT, LDR-literal and word references to a vtable address point or to its group
    start ``base - 8`` (offset-to-top word; Itanium constructors often load it and add 8)."""
    out: dict[str, list] = {"movw_movt": [], "ldr_literal": [], "words": []}
    for value in (base - 8, base):
        r = ix.refs(value, code=False)
        for k in out:
            out[k] += r[k]
    return out


def cmd_vtable(ix: Index, addr: int) -> dict:
    vt = ix.vtable_at(addr)
    if vt is None:
        raise RefsError(f"0x{addr:x}: no vtable candidate (run of Thumb code pointers) here")
    slots = []
    for k in range(vt["count"]):
        raw = ix.word(vt["base"] + 4 * k)
        slots.append({"slot": k, "offset": 4 * k, "addr": vt["base"] + 4 * k, "raw": raw,
                      "target": raw & ~1})
    return {"query": addr, "vtable": vt, "slots": slots,
            "materialized_by": materializers(ix, vt["base"])}


def cmd_vcalls(ix: Index, offset: int, cls: str | None, local: bool) -> dict:
    sites = ix.vcalls(offset)
    res: dict = {"offset": offset, "sites": sites}
    if cls:
        classes = []
        local_fns: set[int] = set()
        for vt in ix.vtables():
            label = f"{vt['rtti'] or ''} {vt['class'] or ''}"
            if not vt["rtti"] or cls not in label:
                continue
            slot = offset // 4
            impl = ix.word(vt["base"] + offset) if slot < vt["count"] and offset % 4 == 0 else None
            r = materializers(ix, vt["base"])
            fns = {x["function"] for x in r["movw_movt"] + r["ldr_literal"] if x["function"]}
            local_fns |= fns
            classes.append(dict(vt, impl=(impl & ~1) if impl else None,
                                materializing_functions=sorted(fns)))
        for s in sites:
            s["materializes_class"] = s["function"] in local_fns
        if local:
            res["sites"] = [s for s in sites if s["materializes_class"]]
        res["classes"] = classes
    return res


# ---- text output -------------------------------------------------------------

def _h(v) -> str:
    return "-" if v is None else f"0x{v:X}"


def _fmt_refs(refs: dict, lines: list[str], indent: str = "  ") -> None:
    calls = refs["calls"]
    direct = [c for c in calls if c["kind"] in ("bl", "blx", "a32-bl", "a32-blx")]
    tails = [c for c in calls if c["kind"] == "b.w"]
    lines.append(f"{indent}direct calls: {len(direct)}")
    for c in direct:
        lines.append(f"{indent}  {_h(c['site'])} {c['kind']:<8} in fn {_h(c['function'])}")
    lines.append(f"{indent}b.w (tail call or long jump): {len(tails)}")
    for c in tails:
        lines.append(f"{indent}  {_h(c['site'])} b.w      in fn {_h(c['function'])}")
    lines.append(f"{indent}movw/movt: {len(refs['movw_movt'])}")
    for m in refs["movw_movt"]:
        lines.append(f"{indent}  {_h(m['site'])} r{m['rd']} = {_h(m['value'])} in fn {_h(m['function'])}")
    lines.append(f"{indent}ldr literal: {len(refs['ldr_literal'])}")
    for ld in refs["ldr_literal"]:
        lines.append(f"{indent}  {_h(ld['site'])} r{ld['rt']} <- [{_h(ld['literal'])}] in fn {_h(ld['function'])}")
    lines.append(f"{indent}pointer words: {len(refs['words'])}")
    for w in refs["words"]:
        vt = w.get("vtable")
        if vt:
            name = vt["class"] or "(no RTTI)"
            lines.append(f"{indent}  {_h(w['addr'])} = {_h(w['value'])}  vtable {_h(vt['base'])} "
                         f"slot {vt['slot']} (+0x{vt['slot_offset']:X}) {name}")
        else:
            lines.append(f"{indent}  {_h(w['addr'])} = {_h(w['value'])}")
    if not any(refs.values()):
        lines.append(f"{indent}no direct, tail, constant or table reference found "
                     "(register-indirect calls other than the vcall form are not indexed)")


def format_result(cmd: str, res: dict) -> str:
    lines: list[str] = []
    if cmd == "who":
        lines.append(f"who {_h(res['query'])}")
        fn = res.get("function")
        if fn:
            far = " (far: entry may be wrong)" if fn.get("far") else ""
            lines.append(f"  function entry {_h(fn['entry'])} +0x{fn['distance']:X} "
                         f"[{', '.join(flag_names(fn['flags']))}]{far}")
            b = res["boundary"]
            if b["status"] == "mid-instruction":
                lines.append(f"  WARNING: {_h(res['query'] & ~1)} is mid-instruction; the "
                             f"instruction starts at {_h(b['insn'])} ({b['text']})")
            elif b["status"] in ("undecodable", "unchecked"):
                lines.append(f"  note: instruction boundary {b['status']}")
        elif "function" in res:
            lines.append("  no function-entry candidate before the address")
        lines.append(f"  references to {_h(fn['entry'] if fn else res['query'])}:")
        _fmt_refs(res["refs"], lines, "    ")
        if "refs_to_query" in res:
            lines.append(f"  references to the interior address {_h(res['query'] & ~1)}:")
            _fmt_refs(res["refs_to_query"], lines, "    ")
    elif cmd == "tree":
        b = res.get("boundary")
        lines.append(f"tree {_h(res['query'])} -> fn {_h(res['root'])} depth {res['depth']}"
                     + (f" (query is mid-instruction at {_h(b['insn'])})"
                        if b and b["status"] == "mid-instruction" else ""))

        def emit(node: dict, ind: str) -> None:
            for c in node["callers"]:
                if c["kind"] == "vtable":
                    lines.append(f"{ind}<- vtable {_h(c['vtable'])} slot {c['slot']} "
                                 f"{c['class'] or '(no RTTI)'} [word {_h(c['site'])}]")
                elif c["kind"] in ("word", "movw/movt", "ldr-literal"):
                    lines.append(f"{ind}<- {c['kind']} {_h(c['site'])}"
                                 + (f" in fn {_h(c['function'])}" if c.get("function") else ""))
                else:
                    tag = "tail " if c["kind"] == "b.w" else ""
                    seen = " (seen)" if c.get("seen") else ""
                    lines.append(f"{ind}<- fn {_h(c['function'])} ({tag}{c['kind']} at "
                                 f"{_h(c['site'])}){seen}")
                    if "node" in c:
                        emit(c["node"], ind + "   ")
        lines.append(f"fn {_h(res['root'])} [{', '.join(res['tree']['flags'])}]")
        emit(res["tree"], "  ")
    elif cmd == "vtable":
        vt = res["vtable"]
        lines.append(f"vtable {_h(vt['base'])} ({vt['count']} slots) class "
                     f"{vt['class'] or '(no RTTI)'} rtti {vt['rtti'] or '-'} typeinfo {_h(vt['typeinfo'])}")
        for s in res["slots"]:
            lines.append(f"  [{s['slot']:3}] +0x{s['offset']:03X} {_h(s['addr'])}: {_h(s['raw'])} -> {_h(s['target'])}")
        mb = res["materialized_by"]
        lines.append("  materialized by (constructors):")
        for m in mb["movw_movt"]:
            lines.append(f"    movw/movt {_h(m['site'])} r{m['rd']} = {_h(m['value'])} in fn {_h(m['function'])}")
        for ld in mb["ldr_literal"]:
            lines.append(f"    ldr literal {_h(ld['site'])} r{ld['rt']} in fn {_h(ld['function'])}")
        for w in mb["words"]:
            lines.append(f"    word {_h(w['addr'])}")
    elif cmd == "vcalls":
        lines.append(f"vcalls through slot offset 0x{res['offset']:X}: {len(res['sites'])} site(s)")
        for c in res.get("classes", []):
            lines.append(f"  class {c['class']} vtable {_h(c['base'])} slot impl {_h(c['impl'])} "
                         f"materialized in {', '.join(_h(f) for f in c['materializing_functions']) or '-'}")
        for s in res["sites"]:
            mark = " *class-local" if s.get("materializes_class") else ""
            lines.append(f"  blx {_h(s['blx'])} in fn {_h(s['function'])}: ldr r{s['vptr_reg']},[r{s['obj_reg']}] "
                         f"@{_h(s['vptr_ldr'])}; ldr r{s['fn_reg']},[r{s['vptr_reg']},#0x{s['offset']:X}] "
                         f"@{_h(s['slot_ldr'])}{mark}")
    elif cmd == "build":
        lines.append(json.dumps(res, indent=1))
    return "\n".join(lines)


# ---- CLI ---------------------------------------------------------------------

def _int(text: str) -> int:
    try:
        return int(text, 0)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not an integer: {text!r}") from exc


def resolve_image(image: str | None, base: int | None) -> tuple[Path, int]:
    if image is None:
        prog = amap.resolve(DEFAULT_PROGRAM)
        path = prog.absolute_path()
        if not path.is_file():
            raise RefsError(f"{DEFAULT_PROGRAM}: owner input missing at {prog.path}")
        return path, prog.file_offset_to_ghidra if base is None else base
    path = Path(image)
    if not path.is_file():
        raise RefsError(f"{image}: no such file")
    if base is None:
        try:
            prog = amap.resolve(path.name)
        except Exception as exc:  # noqa: BLE001 - every resolve failure means "pass --base"
            raise RefsError(f"{image}: not a table program; pass --base ({exc})") from exc
        if prog.kind != "flat":
            raise RefsError(f"{image}: only flat images are indexed")
        base = prog.file_offset_to_ghidra
    return path, base


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="a6700_refs", description=__doc__.split("\n\n")[0])
    ap.add_argument("--image", help="flat image (default: cpapp-b.bin from a6700_address_map)")
    ap.add_argument("--base", type=_int, help="Ghidra address of file offset 0")
    ap.add_argument("--engine", choices=("auto", "native", "python"), default="auto")
    ap.add_argument("--cache-dir", type=Path, help=argparse.SUPPRESS)
    ap.add_argument("--json", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("who", help="callers and references of the function containing ADDR")
    p.add_argument("addr", type=_int)
    p.add_argument("--data", action="store_true", help="exact value, no function snapping")
    p = sub.add_parser("tree", help="walk callers upward")
    p.add_argument("addr", type=_int)
    p.add_argument("--depth", type=int, default=3)
    p = sub.add_parser("vtable", help="slots, class and constructors of a vtable candidate")
    p.add_argument("addr", type=_int)
    p = sub.add_parser("vcalls", help="ldr rV,[rObj]; ldr rF,[rV,#off]; blx rF sites")
    p.add_argument("--offset", type=_int, required=True)
    p.add_argument("--class", dest="cls", help="substring of the RTTI or demangled class name")
    p.add_argument("--local", action="store_true",
                   help="with --class: only sites in functions that materialize the vtable")
    p = sub.add_parser("build", help="(re)build the index and report timings")
    args = ap.parse_args(argv)
    try:
        image, base = resolve_image(args.image, args.base)
        t0 = time.perf_counter()
        path, info = ensure_index(image, base, args.engine, rebuild=args.cmd == "build",
                                  cache_dir=args.cache_dir)
        if args.cmd == "build":
            info.pop("index", None)
            ix = Index.load(path, image)
            info["rows"] = {k: v.rows for k, v in ix.t.items()}
            info["bytes"] = path.stat().st_size
            res = info
        else:
            ix = Index.load(path, image)
            if args.cmd == "who":
                res = cmd_who(ix, args.addr, data=args.data)
            elif args.cmd == "tree":
                res = cmd_tree(ix, args.addr, args.depth)
            elif args.cmd == "vtable":
                res = cmd_vtable(ix, args.addr)
            else:
                res = cmd_vcalls(ix, args.offset, args.cls, args.local)
            if info["built"]:
                res["index_build"] = {k: info[k] for k in ("engine", "seconds")}
        res["query_seconds"] = round(time.perf_counter() - t0, 3)
    except (RefsError, amap.AddressError) as exc:
        print(f"a6700_refs: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(res, indent=1))
    else:
        print(format_result(args.cmd, res))
        print(f"({res['query_seconds']} s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
