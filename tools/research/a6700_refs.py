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
    python -m tools.research.a6700_refs vtable 0xD06060 --disasm 8   # slots, entry records, code
    python -m tools.research.a6700_refs writes --offset 0x5C --base-from [--in FUNC] [--width 4]
    python -m tools.research.a6700_refs writes --offset 0x5C --via-slot 0xB0 --value 3
    python -m tools.research.a6700_refs reads --offset 0x5C --base-from
    python -m tools.research.a6700_refs writes --offset 0x5C --base-field 8 [--summary]
    python -m tools.research.a6700_refs chain ADDR [ADDR...] --depth 5 [--disasm 20]
    python -m tools.research.a6700_refs switch 0x1BC13A [--case 0x19]   # TBB/TBH cases
    python -m tools.research.a6700_refs strings 0x591F04  # strings a function references
    python -m tools.research.a6700_refs check 0x6BB230 0x6CEF27         # entry / boundary
    python -m tools.research.a6700_refs mmio 0xD4E3EC     # offsets through a base or table
    python -m tools.research.a6700_refs mmio --census --prefix 0xF541 --pages
    python -m tools.research.a6700_refs find 'dmm_module'  # strings by regex + references
    python -m tools.research.a6700_refs build            # (re)build and time the index
    ... --json, --image PATH --base 0x..., --engine auto|native|python

What is indexed (raw pattern scan at every 2-byte position, words at 4-byte positions), then a
boundary sweep by Thumb instruction length from prologue anchors that skips literal pools,
inline ADR strings and TBB/TBH tables; each code-site record carries its decode confidence
(``conf``), only ``decoded`` records make entry candidates, and queries list only decoded calls
that also pass a Capstone decode from their function entry (``--all`` shows the rest):

* EDGE: Thumb-2 BL, BLX (to A32), B.W (T4, tail or long jump), A32 BL/BLX immediates, and the
  case targets of TBB/TBH [pc, rm] tables (site = the TBB/TBH, table base = site + 4, F-045);
* MOVW: MOVW+MOVT to the same register within 24 bytes whose value lies in the image;
* WORD: aligned words whose value (Thumb bit cleared) lies in the image;
* LDRL: LDR (literal) T1/T2 whose literal word lies in the image;
* VCAL: ``ldr rV,[rObj,#0]; ldr rF,[rV,#off]; blx rF`` (each LDR within 16 bytes before the next);
* VTAB: runs of consecutive Thumb code pointers (>= 3, or >= 1 with RTTI); the word before
  the run is checked as an Itanium typeinfo pointer whose name string starts with ``N`` or a digit;
* PROL/ENTR: function-entry candidates (decoded BL targets, RTTI vtable slots, decoded odd
  MOVW/MOVT values, ``push {..,lr}`` prologues on a boundary; B.W targets and slots of runs
  without RTTI are kept but never used to snap a caller site);
* DATA: literal pool / inline string and branch table ranges found by the sweep.
* FACC: field accesses at every sweep instruction start: immediate-offset loads and stores
  (16-bit, .w, pre-indexed, strd/ldrd per word, stm/ldm ia per register; not sp/pc based),
  keyed by offset, for ``writes``/``reads --offset`` (F-027).

Not indexed: register-indirect calls other than the VCAL form, ADR, 16-bit B, B.cond, and
pointers built arithmetically. "No callers" therefore means "no direct or table reference".
``strings`` (per function, includes ADR), ``switch``, ``check`` and ``mmio`` decode with Capstone
on demand; ``find`` and ``mmio --census`` reuse the raw scanner of ``cp_image_index`` (this is
the one static-query entry point, F-030).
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

from project_paths import PROJECT_ROOT
from tools.research import a6700_address_map as amap

REPO_ROOT = Path(__file__).resolve().parents[2]
CRATE_DIR = REPO_ROOT / "tools" / "native" / "a6700-index"
CACHE_DIR = REPO_ROOT / "artifacts" / ".cache" / "a6700_refs"   # git-ignored (.cache/)
DEFAULT_PROGRAM = "cpapp-b.bin"
FORMAT = "v5"
MAGIC = b"A6IDX005"
MOVT_WINDOW = 24
VCALL_WINDOW = 16
NAME_MAX = 256
FAR_ENTRY = 0x10000          # an entry further back than this is reported as "far"
ENTRY_SCAN = 4096
STRING_MAX = 256             # longest inline ADR string marked as data
TBB_WINDOW = 16              # bytes searched backwards from TBB/TBH for `cmp rM,#imm8`
BUILD_HINT = ("cargo build --release --manifest-path tools/native/a6700-index/Cargo.toml")

K_BL, K_BLX, K_BW, K_A32_BL, K_A32_BLX, K_TBB, K_TBH = range(7)
KIND_NAMES = {K_BL: "bl", K_BLX: "blx", K_BW: "b.w", K_A32_BL: "a32-bl", K_A32_BLX: "a32-blx",
              K_TBB: "tbb-case", K_TBH: "tbh-case"}
F_BL, F_BW, F_VSLOT, F_PROLOGUE, F_MOVW, F_VSLOT_ANON = 1, 2, 4, 8, 16, 64
FLAG_NAMES = ((F_BL, "bl-target"), (F_BW, "b.w-target"), (F_VSLOT, "vtable-slot"),
              (F_PROLOGUE, "prologue"), (F_MOVW, "movw/movt"),
              (F_VSLOT_ANON, "slot-of-run-without-rtti"))
STRONG = F_BL | F_VSLOT | F_PROLOGUE | F_MOVW
# Decode confidence of a record's site (column "conf"), from the boundary sweep.
CONF_MID, CONF_DATA, CONF_UNANCHORED, CONF_DECODED = 0, 1, 2, 3
CONF_NAMES = {CONF_MID: "mid-instruction", CONF_DATA: "in-literal-pool/table",
              CONF_UNANCHORED: "unanchored", CONF_DECODED: "decoded"}
DATA_POOL, DATA_TABLE = 1, 2
SECTIONS = ("EDGE", "MOVW", "WORD", "LDRL", "PROL", "VCAL", "VTAB", "ENTR", "DATA", "FACC")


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


# Field accesses (FACC rows: offset, site, info, conf). info = family | rn << 4 | rt << 8 |
# width << 12 | writeback << 16 | form << 18. One row per accessed word for strd/ldrd and
# stm/ldm ia (register i at offset 4*i). sp- and pc-based accesses are not recorded.
FAM_NAMES = ("str", "strb", "strh", "ldr", "ldrb", "ldrh", "ldrsb", "ldrsh", "strd", "ldrd",
             "stm", "ldm")
FAM_STORE = frozenset((0, 1, 2, 8, 10))
FORM_NAMES = ("imm5", "imm12", "imm8", "dual", "multiple", "post")
_FAM_WIDTH = (4, 1, 2, 4, 1, 2, 1, 2, 4, 4, 4, 4)
_T16_MEM = {0x0C: (0, 4), 0x0D: (3, 4), 0x0E: (1, 1), 0x0F: (4, 1), 0x10: (2, 2), 0x11: (5, 2)}
_T32_IMM12 = {0xF8C0: 0, 0xF880: 1, 0xF8A0: 2, 0xF8D0: 3, 0xF890: 4, 0xF8B0: 5, 0xF990: 6,
              0xF9B0: 7}
_T32_IMM8 = {0xF840: 0, 0xF800: 1, 0xF820: 2, 0xF850: 3, 0xF810: 4, 0xF830: 5, 0xF910: 6,
             0xF930: 7}


def _facc(fam: int, rn: int, rt: int, wb: int, form: int) -> int:
    return fam | rn << 4 | rt << 8 | _FAM_WIDTH[fam] << 12 | wb << 16 | form << 18


def field_rows(h: int, h2: int, ln: int) -> list[tuple[int, int]]:
    """(offset, info) rows of one Thumb instruction (``h2`` used only when ``ln == 4``)."""
    if ln == 2:
        t = h >> 11
        e = _T16_MEM.get(t)
        if e is not None:
            return [(((h >> 6) & 31) * e[1], _facc(e[0], (h >> 3) & 7, h & 7, 0, 0))]
        if t in (0x18, 0x19):
            rn = (h >> 8) & 7
            regs = [r for r in range(8) if h >> r & 1]
            fam = 10 if t == 0x18 else 11
            wb = 1 if fam == 10 or rn not in regs else 0
            return [(4 * i, _facc(fam, rn, r, wb, 4)) for i, r in enumerate(regs)]
        return []
    rn = h & 0xF
    if rn == 15 or rn == 13:
        return []
    top = h & 0xFFF0
    fam = _T32_IMM12.get(top)
    if fam is not None:
        return [(h2 & 0xFFF, _facc(fam, rn, h2 >> 12, 0, 1))]
    fam = _T32_IMM8.get(top)
    if fam is not None:
        if (h2 & 0x0E00) == 0x0E00:
            return [(h2 & 0xFF, _facc(fam, rn, h2 >> 12, (h2 >> 8) & 1, 2))]
        if (h2 & 0x0D00) == 0x0900:          # F-096: post-indexed `[rN],#+-imm` accesses offset 0
            return [(0, _facc(fam, rn, h2 >> 12, 1, 5))]
        return []
    if (h & 0xFF70) in (0xE860, 0xE870):    # F-096: strd/ldrd post-indexed `[rN],#+-imm`
        fam = 8 if (h & 0xFF70) == 0xE860 else 9
        return [(0, _facc(fam, rn, h2 >> 12, 1, 5)), (4, _facc(fam, rn, (h2 >> 8) & 0xF, 1, 5))]
    m = h & 0xFFD0
    if m in (0xE9C0, 0xE9D0):
        fam = 8 if m == 0xE9C0 else 9
        imm = (h2 & 0xFF) * 4
        wb = (h >> 5) & 1
        return [(imm, _facc(fam, rn, h2 >> 12, wb, 3)),
                (imm + 4, _facc(fam, rn, (h2 >> 8) & 0xF, wb, 3))]
    if m in (0xE880, 0xE890):
        fam = 10 if m == 0xE880 else 11
        wb = (h >> 5) & 1
        return [(4 * i, _facc(fam, rn, r, wb, 4))
                for i, r in enumerate(r for r in range(16) if h2 >> r & 1)]
    return []


def _thumb_lens(data: bytes) -> bytes:
    """Instruction length (2 or 4) of the Thumb instruction starting at each halfword."""
    table = bytes(4 if b >= 0xE8 else 2 for b in range(256))
    return data[1:len(data) & ~1:2].translate(table)


def build_index_python(data: bytes, base: int) -> bytes:
    """Build the index in pure Python; byte-identical to the native builder."""
    n = len(data)
    hi_end = base + n
    hws = array("H")
    hws.frombytes(data[: n & ~1])
    if sys.byteorder != "little":
        hws.byteswap()
    nh = len(hws)

    def hw(off: int) -> int:
        return hws[off >> 1]

    def word_at(a: int) -> int | None:
        if a < base or a + 4 > hi_end:
            return None
        return int.from_bytes(data[a - base:a - base + 4], "little")

    def in_img(v: int) -> bool:
        return base <= (v & ~1) < hi_end

    # ---- pass 1: raw candidates at every halfword
    raw_edges: list[tuple] = []          # dst, src off, kind
    raw_movs: list[tuple] = []           # value, movw off, rd, movt off
    raw_ldrs: list[tuple] = []           # value, off, lit, rt
    prologues: list[int] = []            # offsets
    blx_regs: list[int] = []             # offsets of `blx rN`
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
                raw_edges.append((hit[0], off, hit[1]))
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
                        raw_movs.append((v, off, rd, off + k))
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
                raw_ldrs.append((v, off, lit[0], lit[1]))
        if top == 0xB5 or (four and h1 == 0xE92D and (h2 & 0xE000) == 0x4000):
            prologues.append(off)
        if (h1 & 0xFF87) == 0x4780:
            blx_regs.append(off)
    prologues.sort()

    # ---- pass 2: boundary sweep (instruction starts, literal pools, branch tables)
    blt = bytearray(nh)                  # raw BL target halfwords (restart confirmation)
    for dst, _o, kind in raw_edges:
        if kind == K_BL:
            blt[(dst - base) >> 1] = 1
    lens = _thumb_lens(data)
    bnd = bytearray(nh)                  # CONF_UNANCHORED / CONF_DECODED at instruction starts
    dat = bytearray(nh)                  # DATA_POOL / DATA_TABLE
    pos = 0
    last_anchor = -FAR_ENTRY - 1
    ai, na = 0, len(prologues)
    next_a = prologues[0] if na else n + 1
    abase = base & 3
    tables: list[tuple] = []             # TBB/TBH offset, case count, is TBH
    faccs: list[tuple] = []              # offset, site, info, conf

    def mark_string(pos: int, a: int) -> None:
        # ADR to a printable NUL-terminated string ahead: inline data up to the next word
        if not pos < a < n:
            return
        k = 0
        while k < STRING_MAX and a + k < n:
            c = data[a + k]
            if c == 0:
                break
            if not (0x20 <= c <= 0x7E or c in (9, 10, 13)):
                return
            k += 1
        if k == 0 or k == STRING_MAX or a + k >= n:
            return
        end = min(n & ~1, ((a + k + 1 + abase + 3) & ~3) - abase)
        t = a & ~1
        while t < end:
            dat[t >> 1] = DATA_POOL
            t += 2

    while pos + 2 <= n:
        if pos >= next_a:
            while ai < na and prologues[ai] <= pos:
                a = prologues[ai]
                ai += 1
                if a == pos:
                    last_anchor = a
                elif blt[a >> 1]:            # covered by the previous instruction: resync
                    pos = a
                    last_anchor = a
            next_a = prologues[ai] if ai < na else n + 1
        i = pos >> 1
        if dat[i]:
            pos += 2
            continue
        bnd[i] = CONF_DECODED if pos - last_anchor <= FAR_ENTRY else CONF_UNANCHORED
        h = hws[i]
        ln = lens[i]
        if ln == 4 and pos + 4 > n:
            break
        t5 = h >> 11
        if 0x0C <= t5 <= 0x11 or t5 in (0x18, 0x19) or (ln == 4 and (h >> 9) in (0x74, 0x7C)):
            for fo, info in field_rows(h, hws[i + 1] if ln == 4 else 0, ln):
                faccs.append((fo, base + pos, info, bnd[i]))
        if (h & 0xF800) == 0x4800:
            a = ((pos + 4 + abase) & ~3) - abase + (h & 0xFF) * 4
            if pos < a and a + 4 <= n:
                dat[a >> 1] = dat[(a >> 1) + 1] = DATA_POOL
        elif (h & 0xF800) == 0xA000:
            mark_string(pos, ((pos + 4 + abase) & ~3) - abase + (h & 0xFF) * 4)
        elif ln == 4 and (h & 0xFBFF) == 0xF20F and not hws[i + 1] & 0x8000:
            h2 = hws[i + 1]
            mark_string(pos, ((pos + 4 + abase) & ~3) - abase
                        + ((((h >> 10) & 1) << 11) | (((h2 >> 12) & 7) << 8) | (h2 & 0xFF)))
        elif ln == 4:
            h2 = hws[i + 1]
            if (h & 0xFF7F) == 0xF85F and h & 0x80:
                a = ((pos + 4 + abase) & ~3) - abase + (h2 & 0xFFF)
                if pos < a and a + 4 <= n:
                    dat[a >> 1] = dat[(a >> 1) + 1] = DATA_POOL
            elif h == 0xE8DF and (h2 & 0xFFE0) == 0xF000:
                rm = h2 & 0xF
                count = 0
                d = 2
                while d <= TBB_WINDOW and d <= pos:
                    q = pos - d
                    if bnd[q >> 1] and (hws[q >> 1] & 0xFF00) == (0x2800 | (rm << 8)):
                        count = (hws[q >> 1] & 0xFF) + 1
                        break
                    d += 2
                if count:
                    tables.append((pos, count, bool(h2 & 0x10)))
                    tlen = count * (2 if h2 & 0x10 else 1)
                    t = pos + 4
                    stop = min(n & ~1, t + ((tlen + 1) & ~1))
                    while t < stop:
                        dat[t >> 1] = DATA_TABLE
                        t += 2
        pos += ln

    def conf(off: int) -> int:
        i = off >> 1
        if dat[i]:
            return CONF_DATA
        return bnd[i]

    # ---- records with their decode confidence
    edges = [(dst, base + off, kind, conf(off)) for dst, off, kind in raw_edges]
    movs = [(v, base + off, rd, min(conf(off), conf(mt))) for v, off, rd, mt in raw_movs]
    ldrs = [(v, base + off, lit, rt, conf(off)) for v, off, lit, rt in raw_ldrs]
    prol = [(base + p, conf(p)) for p in prologues]

    def back_ldr(end: int, ok):
        d = 2
        while d <= VCALL_WINDOW and d <= end:
            p = end - d
            if bnd[p >> 1] and not dat[p >> 1]:
                h = hws[p >> 1]
                r = None
                if (h & 0xF800) == 0x6800:
                    r = (h & 7, (h >> 3) & 7, ((h >> 6) & 0x1F) * 4)
                elif (h & 0xFFF0) == 0xF8D0 and p + 4 <= end:
                    h2 = hws[(p >> 1) + 1]
                    r = (h2 >> 12, h & 0xF, h2 & 0xFFF)
                if r is not None and ok(*r):
                    return p, r[2], r[1]
            d += 2
        return None

    vcalls: list[tuple] = []
    for off in blx_regs:
        if not bnd[off >> 1] or dat[off >> 1]:
            continue
        rf = (hw(off) >> 3) & 0xF
        r1 = back_ldr(off, lambda rt, rn, imm: rt == rf)
        if r1 is None:
            continue
        p, voff, rv = r1
        r2 = back_ldr(p, lambda rt, rn, imm: rt == rv and imm == 0)
        if r2 is None:
            continue
        q, _, robj = r2
        vcalls.append((voff, base + off, base + p, base + q, (robj << 8) | (rv << 4) | rf,
                       min(bnd[off >> 1], bnd[p >> 1], bnd[q >> 1])))

    # TBB/TBH case targets: table base = instruction + 4 (F-045), target = base + 2 * entry.
    for tpos, count, tbh in tables:
        tb = tpos + 4
        for k in range(count):
            if tbh:
                if tb + 2 * k + 2 > n:
                    break
                e = hw(tb + 2 * k)
            else:
                if tb + k + 1 > n:
                    break
                e = data[tb + k]
            t = tb + 2 * e
            if t < n:
                edges.append((base + t, base + tpos, K_TBH if tbh else K_TBB, bnd[tpos >> 1]))

    words_arr = array("I")
    words_arr.frombytes(data[: n & ~3])
    if sys.byteorder != "little":
        words_arr.byteswap()
    # A32 BL/BLX immediates at word positions (never decoded: the sweep is Thumb only).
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
            edges.append((dst, base + off, kind,
                          CONF_DATA if dat[off >> 1] else CONF_UNANCHORED))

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

    # Function-entry candidates come only from decoded records (CONF_DECODED edges and
    # MOVW pairs, prologues on an instruction boundary) and from vtable slots; a slot of a run
    # without RTTI is a weak flag (such runs are often instruction bytes).
    flags: dict[int, int] = {}
    for dst, _src, kind, c in edges:
        if c != CONF_DECODED or kind not in (K_BL, K_BW):
            continue
        flags[dst] = flags.get(dst, 0) | (F_BL if kind == K_BL else F_BW)
    for p, c in prol:
        if c >= CONF_UNANCHORED:
            flags[p] = flags.get(p, 0) | F_PROLOGUE
    for v, _site, _rd, c in movs:
        if v & 1 and c == CONF_DECODED:
            flags[v & ~1] = flags.get(v & ~1, 0) | F_MOVW
    for start, count, _t, _no, nl in vtables:
        bit = F_VSLOT if nl else F_VSLOT_ANON
        for k in range(count):
            a = word_at(start + 4 * k) & ~1
            flags[a] = flags.get(a, 0) | bit
    entries = sorted(flags.items())

    ranges: list[tuple] = []
    i = 0
    while i < nh:
        k = dat[i]
        if not k:
            i += 1
            continue
        j = i
        while j < nh and dat[j] == k:
            j += 1
        ranges.append((base + 2 * i, base + 2 * j, k))
        i = j

    edges = sorted(set(edges))
    movs.sort()
    words.sort()
    ldrs.sort()
    vcalls.sort()
    faccs.sort()

    out = bytearray(MAGIC)
    out += struct.pack("<III", base, n, len(SECTIONS))
    for tag, ncols, rows in (("EDGE", 4, edges), ("MOVW", 4, movs), ("WORD", 2, words),
                             ("LDRL", 5, ldrs), ("PROL", 2, prol), ("VCAL", 6, vcalls),
                             ("VTAB", 5, vtables), ("ENTR", 2, entries), ("DATA", 3, ranges),
                             ("FACC", 4, faccs)):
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
    size = image.stat().st_size
    if path.is_file() and not rebuild:
        problem = index_problem(path, base, size)
        if problem is None:
            return path, info
        # F-050: a stale or incompatible cache heals itself instead of failing every query.
        print(f"a6700_refs: notice: cached index {path.name} is unusable ({problem}); "
              "rebuilding", file=sys.stderr)
        info["stale"] = problem
    use_native = engine == "native" or (engine == "auto" and native_binary() is not None)
    start = time.perf_counter()
    if use_native:
        build_index_native(image, base, path)
        problem = index_problem(path, base, size)
        if problem is not None:
            if engine == "native":
                raise RefsError(f"native indexer wrote an unusable index ({problem}); "
                                f"rebuild it: {BUILD_HINT}")
            # F-050: a native binary built before a format change writes the old magic.
            print(f"a6700_refs: notice: native indexer output is unusable ({problem}); "
                  f"falling back to the Python builder (rebuild the binary: {BUILD_HINT})",
                  file=sys.stderr)
            use_native = False
    if not use_native:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(build_index_python(image.read_bytes(), base))
        tmp.replace(path)
    info.update(built=True, engine="native" if use_native else "python",
                seconds=round(time.perf_counter() - start, 3))
    return path, info


def index_problem(path: Path, base: int, size: int) -> str | None:
    """Return why the index file at ``path`` cannot serve ``base``/``size``, or None."""
    try:
        with path.open("rb") as fh:
            head = fh.read(20)
    except OSError as exc:
        return f"unreadable: {exc}"
    if len(head) < 20:
        return "truncated header"
    if head[:8] != MAGIC:
        return f"magic {head[:8]!r}, expected {MAGIC!r}"
    got_base, got_size, _n = struct.unpack_from("<III", head, 8)
    if got_base != base or got_size != size:
        return f"base/size 0x{got_base:x}/{got_size}, expected 0x{base:x}/{size}"
    return None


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
            raise RefsError(f"not an a6700 refs index (magic {bytes(blob[:8])!r}, expected {MAGIC!r})")
        self.base, self.size, nsec = struct.unpack_from("<III", blob, 8)
        self.data = data
        self.image: Path | None = None   # set by load(); the native field scan reads it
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
        ix = cls(path.read_bytes(), image.read_bytes())
        ix.image = image
        return ix

    # -- primitives
    def word(self, addr: int) -> int | None:
        off = addr - self.base
        if off < 0 or off + 4 > self.size:
            return None
        return int.from_bytes(self.data[off:off + 4], "little")

    def name_at(self, addr: int) -> str | None:
        """The Itanium RTTI name string at ``addr`` (NUL-terminated, printable), or None."""
        raw = _read_name(self.data, self.base, addr) if addr else None
        return raw.decode() if raw is not None else None

    def entry_flags(self, addr: int) -> int:
        t = self.t["ENTR"]
        r = t.range_eq(addr)
        return t.cols[1][r.start] if r else 0

    def in_image(self, addr: int) -> bool:
        return self.base <= addr < self.base + self.size

    def data_range(self, addr: int) -> tuple | None:
        """(start, end, kind) of the literal pool or branch table holding ``addr``."""
        t = self.t["DATA"]
        i = bisect.bisect_right(t.cols[0], addr) - 1
        if i >= 0 and addr < t.cols[1][i]:
            return t.row(i)
        return None

    def function_of(self, addr: int, *, accept_self: bool = False) -> dict | None:
        """Nearest strong entry candidate at or before ``addr`` (``addr`` itself when it is
        any entry candidate and ``accept_self``). Entry candidates come only from decoded
        records, so the snap never lands on a target of a misdecoded BL or of a code-byte
        "vtable"; ``after_pool`` names the end of a literal pool crossed on the way back."""
        t = self.t["ENTR"]
        if accept_self:
            f = self.entry_flags(addr)
            if f:
                return {"entry": addr, "flags": f, "distance": 0}
        i = bisect.bisect_right(t.cols[0], addr) - 1
        stop = max(-1, i - ENTRY_SCAN)
        found = None
        while i > stop:
            if t.cols[1][i] & STRONG:
                e = t.cols[0][i]
                found = {"entry": e, "flags": t.cols[1][i], "distance": addr - e,
                         "far": addr - e > FAR_ENTRY}
                break
            i -= 1
        if found is None:
            return None
        # Literal pools between the entry and addr: the sweep kept its instruction boundaries
        # across them (they are skipped as data), but a pool usually ends a function, so the
        # address may belong to a leaf function without prologue that starts after the pool.
        d = self.t["DATA"]
        j = bisect.bisect_right(d.cols[1], addr) - 1      # last data range ending <= addr
        while j >= 0 and d.cols[1][j] > found["entry"]:
            if d.cols[2][j] == DATA_POOL:
                found["after_pool"] = d.cols[1][j]
                break
            j -= 1
        return found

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
    def refs(self, target: int, *, code: bool = True, all_conf: bool = False) -> dict:
        """References to ``target``. Code-site records (calls, movw/movt, ldr literal) are
        kept only when their site is ``decoded`` (an instruction boundary of the sweep from a
        prologue anchor) unless ``all_conf``; the dropped ones are counted in ``hidden``."""
        values = sorted({target, target | 1}) if code else [target]
        out: dict = {"calls": [], "movw_movt": [], "words": [], "ldr_literal": []}
        hidden = {"calls": 0, "calls_failed_capstone": 0, "movw_movt": 0, "ldr_literal": 0}

        def keep(key: str, c: int) -> bool:
            if c == CONF_DECODED or all_conf:
                return True
            hidden[key] += 1
            return False

        e = self.t["EDGE"]
        for i in e.range_eq(target):
            _dst, src, kind, c = e.row(i)
            if not keep("calls", c):
                continue
            fn = self._fn(src)
            check = None if kind in (K_TBB, K_TBH) else "unchecked"
            if kind in (K_BL, K_BLX, K_BW) and fn is not None:
                # second, independent check: Capstone decode from the snapped entry
                b = self.boundary(fn, src)
                check = b["status"]
                if check == "boundary" and not b["text"].split()[0].startswith(("bl", "b.w", "b ")):
                    check = "not-a-branch"
                if check not in ("boundary", "entry", "unchecked"):
                    if not all_conf:
                        hidden["calls_failed_capstone"] += 1
                        continue
            out["calls"].append({"site": src, "kind": KIND_NAMES[kind], "conf": CONF_NAMES[c],
                                 "capstone": check, "function": fn})
        for v in values:
            m = self.t["MOVW"]
            for i in m.range_eq(v):
                val, site, rd, c = m.row(i)
                if keep("movw_movt", c):
                    out["movw_movt"].append({"site": site, "rd": rd, "value": val,
                                             "conf": CONF_NAMES[c], "function": self._fn(site)})
            w = self.t["WORD"]
            for i in w.range_eq(v):
                val, addr = w.row(i)
                rec = {"addr": addr, "value": val}
                vt = self.vtable_at(addr)
                if vt and addr >= vt["base"]:
                    rec["vtable"] = dict(vt, slot=(addr - vt["base"]) // 4,
                                         slot_offset=addr - vt["base"])
                dr = self.data_range(addr)
                if dr:
                    rec["in_data"] = "literal pool" if dr[2] == DATA_POOL else "branch table"
                out["words"].append(rec)
            ld = self.t["LDRL"]
            for i in ld.range_eq(v):
                val, site, lit, rt, c = ld.row(i)
                if keep("ldr_literal", c):
                    out["ldr_literal"].append({"site": site, "literal": lit, "rt": rt,
                                               "value": val, "conf": CONF_NAMES[c],
                                               "function": self._fn(site)})
        for k in ("calls", "movw_movt", "words", "ldr_literal"):
            out[k].sort(key=lambda r: r.get("site", r.get("addr")))
        out["hidden"] = hidden
        return out

    def _fn(self, site: int) -> int | None:
        f = self.function_of(site)
        return f["entry"] if f else None

    def vcalls(self, offset: int, *, all_conf: bool = False) -> list[dict]:
        t = self.t["VCAL"]
        out = []
        for i in t.range_eq(offset):
            off, blx, sl, vl, regs, c = t.row(i)
            if c != CONF_DECODED and not all_conf:
                continue
            out.append({"blx": blx, "slot_ldr": sl, "vptr_ldr": vl, "offset": off,
                        "obj_reg": regs >> 8, "vptr_reg": (regs >> 4) & 0xF,
                        "fn_reg": regs & 0xF, "conf": CONF_NAMES[c], "function": self._fn(blx)})
        return out

    # -- instruction boundary (F-008)
    def boundary(self, entry: int, addr: int) -> dict:
        """Capstone forward decode from ``entry`` to ``addr``, jumping over the literal pools
        and branch tables of the index: ``boundary``, ``mid-instruction`` (with the covering
        instruction), ``in-data``, ``undecodable`` (bytes Capstone rejects: usually data) or
        ``unchecked`` (entry further back than FAR_ENTRY)."""
        if entry == addr:
            return {"status": "entry"}
        if not 0 < addr - entry <= FAR_ENTRY:
            return {"status": "unchecked", "reason": "entry too far back"}
        dr = self.data_range(addr)
        if dr:
            return {"status": "in-data", "start": dr[0], "end": dr[1]}
        import capstone
        md = getattr(self, "_md", None)
        if md is None:
            md = self._md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
        d = self.t["DATA"]
        j = bisect.bisect_right(d.cols[1], entry)       # first data range ending after entry
        pos = entry
        while True:
            stop = addr + 4
            nxt = None
            if j < d.rows and d.cols[0][j] < addr:
                nxt = (max(d.cols[0][j], pos), d.cols[1][j])
                stop = nxt[0]
            last = pos
            for ins in md.disasm(self.data[pos - self.base:stop - self.base], pos):
                if ins.address == addr:
                    return {"status": "boundary", "text": f"{ins.mnemonic} {ins.op_str}".strip()}
                if ins.address < addr < ins.address + ins.size:
                    return {"status": "mid-instruction", "insn": ins.address,
                            "text": f"{ins.mnemonic} {ins.op_str}".strip()}
                last = ins.address + ins.size
            if nxt is None or last < nxt[0]:
                return {"status": "undecodable", "decoded_to": last}
            if last > nxt[0]:                           # an instruction ran into the data
                return {"status": "mid-instruction", "insn": last - 4,
                        "text": "instruction overlaps a literal pool"}
            pos = nxt[1]
            j += 1

    # -- object-pointer source of a virtual call (F-037)
    def obj_source(self, entry: int | None, upto: int, reg: int) -> str:
        """Static description of ``r<reg>`` just before ``upto``, from a forward decode of the
        function from ``entry``: ``arg r0`` (incoming argument; ``this`` of a method), ``0xV``
        (constant), ``[X+0xI]`` (load from X), ``ret(fn 0xT)`` (result of a call)."""
        if entry is None or not 0 <= upto - entry <= OBJ_WINDOW:
            return "unknown (no function entry within 4 KiB)"
        import capstone
        from capstone import arm
        md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
        md.detail = True
        insns = [i for i in md.disasm(self.data[entry - self.base:upto - self.base], entry)
                 if i.address < upto]
        if not insns or insns[-1].address + insns[-1].size != upto:
            return "unknown (decode does not reach the vptr load)"
        idreg = {getattr(arm, f"ARM_REG_R{k}"): k for k in range(9)}
        idreg.update({arm.ARM_REG_SB: 9, arm.ARM_REG_SL: 10, arm.ARM_REG_FP: 11,
                      arm.ARM_REG_IP: 12})

        def writes(ins) -> set[int]:
            try:
                _r, w = ins.regs_access()
            except capstone.CsError:
                return set()
            return {idreg[x] for x in w if x in idreg}

        def desc(r: int, j: int, depth: int) -> str:
            if depth > 4:
                return "..."
            while j > 0:
                j -= 1
                ins = insns[j]
                mn = ins.mnemonic.split(".")[0]
                ops = ins.operands
                if mn in ("bl", "blx") and r in (0, 1, 2, 3, 12):
                    if r != 0:
                        return f"clobbered by call at 0x{ins.address:X}"
                    if ops and ops[0].type == arm.ARM_OP_IMM:
                        return f"ret(fn 0x{ops[0].imm & ~1:X})"
                    return "ret(indirect call)"
                if r not in writes(ins):
                    continue
                if mn == "ldr" and len(ops) == 2 and ops[1].type == arm.ARM_OP_MEM:
                    mem = ops[1].mem
                    if mem.base == arm.ARM_REG_PC:
                        v = self.word(((ins.address + 4) & ~3) + mem.disp)
                        return "unknown literal" if v is None else f"0x{v:X}"
                    if mem.index:
                        return f"[indexed at 0x{ins.address:X}]"
                    b = idreg.get(mem.base)
                    inner = desc(b, j, depth + 1) if b is not None else "?"
                    return f"[{inner}+0x{mem.disp & 0xFFFFFFFF:X}]"
                if mn == "movt" and len(ops) == 2:
                    for k in range(j - 1, max(-1, j - 8), -1):
                        p = insns[k]
                        if p.mnemonic.split(".")[0] == "movw" and p.operands[0].reg == ops[0].reg:
                            return f"0x{((ops[1].imm & 0xFFFF) << 16) | (p.operands[1].imm & 0xFFFF):X}"
                    return f"<movt at 0x{ins.address:X}>"
                if mn in ("mov", "movs") and len(ops) == 2:
                    if ops[1].type == arm.ARM_OP_REG and ops[1].reg in idreg:
                        return desc(idreg[ops[1].reg], j, depth + 1)
                    if ops[1].type == arm.ARM_OP_IMM:
                        return f"0x{ops[1].imm & 0xFFFFFFFF:X}"
                if mn in ("add", "adds") and len(ops) == 3 and ops[2].type == arm.ARM_OP_IMM \
                        and ops[1].type == arm.ARM_OP_REG and ops[1].reg in idreg:
                    return f"{desc(idreg[ops[1].reg], j, depth + 1)}+0x{ops[2].imm:X}"
                return f"<{ins.mnemonic} at 0x{ins.address:X}>"
            return f"arg r{r}" if r <= 3 else f"r{r} at function entry"

        return desc(reg, len(insns), 0)


OBJ_WINDOW = 4096


def obj_kind(desc: str) -> str:
    """Coarse class of an ``obj_source`` description, by its innermost value."""
    inner = desc.lstrip("[")
    if inner.startswith("arg r0"):
        return "this/arg0"
    if inner.startswith("arg"):
        return "argument"
    if inner.startswith("0x"):
        return "global"
    if inner.startswith("ret("):
        return "call-result"
    return "other"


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

GATE_HINT = ("the index covers the flat image only; an address outside it is .bss/RAM (CP RAM globals, "
             "task wait objects, object tables) with no file bytes, so who/refs cannot see how code "
             "builds it. Find the movw/movt (and literal) construction sites with "
             "`python -m tools.research.a6700_binsearch consts ADDR --cp --only-hits`. Read it at run time "
             "with a deref= gate on the code that uses it (a6700_gate_run, "
             "docs/A6700_SESSION_SETUP.md section 3.2).")


def _outside(ix: Index, addr: int) -> dict:
    return {"query": addr, "outside_image": {"lo": ix.base, "hi": ix.base + ix.size},
            "hint": GATE_HINT}


def word_table(ix: Index, addr: int, limit: int = 512) -> dict | None:
    """F-182: the run of consecutive in-image Thumb code pointers (odd words) around the word at
    ``addr``: ``{"base", "slot", "count"}``. Covers handler tables that are not vtables."""
    def ok(a: int) -> bool:
        w = ix.word(a)
        return w is not None and (w & 1) == 1 and ix.in_image(w & ~1)
    if addr % 4 or not ok(addr):
        return None
    lo = addr
    while lo - 4 >= ix.base and addr - lo < 4 * limit and ok(lo - 4):
        lo -= 4
    hi = addr
    while hi + 4 < ix.base + ix.size and hi - addr < 4 * limit and ok(hi + 4):
        hi += 4
    return {"base": lo, "slot": (addr - lo) // 4, "count": (hi - lo) // 4 + 1}


def _annotate_word_tables(ix: Index, refs: dict) -> None:
    for w in refs.get("words", ()):
        if not w.get("vtable"):
            t = word_table(ix, w["addr"])
            if t:
                w["table"] = t


def cmd_who(ix: Index, addr: int, *, data: bool = False, all_conf: bool = False) -> dict:
    res = _who(ix, addr, data=data, all_conf=all_conf)
    for key in ("refs", "refs_to_query"):
        if key in res:
            _annotate_word_tables(ix, res[key])
    return res


def _who(ix: Index, addr: int, *, data: bool = False, all_conf: bool = False) -> dict:
    if not ix.in_image(addr & ~1):
        return _outside(ix, addr)
    res: dict = {"query": addr}
    if data:
        res["refs"] = ix.refs(addr, code=False, all_conf=all_conf)
        return res
    q = addr & ~1
    dr = ix.data_range(q)
    if dr:
        res["in_data"] = {"start": dr[0], "end": dr[1],
                          "kind": "literal pool" if dr[2] == DATA_POOL else "branch table"}
    fn = ix.function_of(q, accept_self=True)
    res["function"] = fn
    if fn:
        res["boundary"] = ix.boundary(fn["entry"], q)
        res["refs"] = ix.refs(fn["entry"], all_conf=all_conf)
        if fn["entry"] != q:
            res["refs_to_query"] = ix.refs(q, all_conf=all_conf)
    else:
        res["refs"] = ix.refs(q, all_conf=all_conf)
    return res


def _callers(ix: Index, entry: int, all_conf: bool) -> list[dict]:
    refs = ix.refs(entry, all_conf=all_conf)
    out = []
    for c in refs["calls"]:
        out.append({"kind": c["kind"], "site": c["site"], "function": c["function"],
                    "conf": c["conf"], "capstone": c["capstone"]})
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


def cmd_tree(ix: Index, addr: int, depth: int, max_nodes: int = 400,
             all_conf: bool = False) -> dict:
    if not ix.in_image(addr & ~1):
        return _outside(ix, addr)
    q = addr & ~1
    root_fn = ix.function_of(q, accept_self=True)
    root = root_fn["entry"] if root_fn else q
    seen = {root}
    budget = [max_nodes]

    def walk(entry: int, d: int) -> dict:
        node = {"function": entry, "flags": flag_names(ix.entry_flags(entry)), "callers": []}
        if d >= depth:
            return node
        for c in _callers(ix, entry, all_conf):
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


def cmd_vtable(ix: Index, addr: int, disasm: int = 0) -> dict:
    """Slots of the vtable at ``addr``: target, whether the index has a function-entry
    record there (F-038: Ghidra often has none for vtable-only methods), and with ``disasm``
    the first instructions of each target."""
    if not ix.in_image(addr):
        return _outside(ix, addr)
    vt = ix.vtable_at(addr)
    if vt is None:
        raise RefsError(f"0x{addr:x}: no vtable candidate (run of Thumb code pointers) here")
    slots = []
    for k in range(vt["count"]):
        raw = ix.word(vt["base"] + 4 * k)
        rec = {"slot": k, "offset": 4 * k, "addr": vt["base"] + 4 * k, "raw": raw,
               "target": raw & ~1, "entry": flag_names(ix.entry_flags(raw & ~1))}
        if disasm:
            rec["insns"] = []
            for ins in decode_plain(ix, raw & ~1, min(ix.base + ix.size, (raw & ~1) + 4 * disasm)):
                if len(rec["insns"]) >= disasm:
                    break
                rec["insns"].append(f"0x{ins.address:X}: {ins.mnemonic} {ins.op_str}".strip())
        slots.append(rec)
    return {"query": addr, "vtable": vt, "slots": slots,
            "materialized_by": materializers(ix, vt["base"])}


VCALL_LIMITS = ("static narrowing types a site's object only when it is the result of a call "
                "to a function that materializes the class vtable (constructor or factory) or "
                "`this` of a method in that vtable. Objects passed as arguments, or loaded from "
                "globals and fields that hold a base-class pointer, cannot be typed statically: "
                "gate the method entry in a run instead (a6700_gate_run, section 3.2).")


def cmd_vcalls(ix: Index, offset: int, cls: str | None, local: bool, *,
               in_function: int | None = None, obj: str | None = None,
               narrow: bool = False, all_conf: bool = False, arg1: int | None = None) -> dict:
    sites = ix.vcalls(offset, all_conf=all_conf)
    total = len(sites)
    if in_function is not None:
        f = ix.function_of(in_function & ~1, accept_self=True)
        want = f["entry"] if f else None
        sites = [s for s in sites if s["function"] == want]
    for s in sites:
        s["obj_source"] = ix.obj_source(s["function"], s["vptr_ldr"], s["obj_reg"])
        s["obj_kind"] = obj_kind(s["obj_source"])
        s["arg1"] = ix.obj_source(s["function"], s["blx"], 1)   # F-037: r1 (tag) at the blx
    if arg1 is not None:
        sites = [s for s in sites if s["arg1"] == f"0x{arg1:X}"]
    if obj:
        sites = [s for s in sites if obj == s["obj_kind"] or obj in s["obj_source"]]
    res: dict = {"offset": offset, "total_sites": total, "limits": VCALL_LIMITS}
    if cls:
        classes = []
        local_fns: set[int] = set()
        method_fns: set[int] = set()
        for vt in ix.vtables():
            label = f"{vt['rtti'] or ''} {vt['class'] or ''}"
            if not vt["rtti"] or cls not in label:
                continue
            slot = offset // 4
            impl = ix.word(vt["base"] + offset) if slot < vt["count"] and offset % 4 == 0 else None
            r = materializers(ix, vt["base"])
            fns = {x["function"] for x in r["movw_movt"] + r["ldr_literal"] if x["function"]}
            local_fns |= fns
            method_fns |= {ix.word(vt["base"] + 4 * k) & ~1 for k in range(vt["count"])}
            classes.append(dict(vt, impl=(impl & ~1) if impl else None,
                                materializing_functions=sorted(fns)))
        for s in sites:
            s["materializes_class"] = s["function"] in local_fns
            m = re.match(r"ret\(fn 0x([0-9A-F]+)\)$", s["obj_source"])
            s["object_constructed_by_class_fn"] = bool(m and int(m.group(1), 16) in local_fns)
            s["this_of_class_method"] = (s["obj_source"] == "arg r0"
                                         and s["function"] in method_fns)
        if local:
            sites = [s for s in sites if s["materializes_class"]]
        if narrow:
            sites = [s for s in sites if s["object_constructed_by_class_fn"]
                     or s["this_of_class_method"]]
        res["classes"] = classes
        if not local and not narrow:
            # F-180: --class alone only annotates the sites; say so instead of looking like a filter
            print("note: --class does not filter the site list; add --local or --narrow", file=sys.stderr)
    groups: dict = {}
    kinds: dict = {}
    for s in sites:
        groups[s["function"]] = groups.get(s["function"], 0) + 1
        kinds[s["obj_kind"]] = kinds.get(s["obj_kind"], 0) + 1
    res["by_function"] = sorted(([fn, k] for fn, k in groups.items()),
                                key=lambda x: (-x[1], x[0] or 0))
    res["by_obj_kind"] = kinds
    res["sites"] = sites
    return res


# ---- decoding helpers (switch, strings, check, mmio) --------------------------------

STR_MIN = 2
STR_SHOW = 120


def _cs(detail: bool = True):
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    md.detail = detail
    return md


def fn_end(ix: Index, entry: int) -> int:
    """End of the function at ``entry``: the next strong entry candidate (at most FAR_ENTRY)."""
    t = ix.t["ENTR"]
    i = bisect.bisect_right(t.cols[0], entry)
    while i < t.rows:
        if t.cols[1][i] & STRONG:
            return min(t.cols[0][i], entry + FAR_ENTRY, ix.base + ix.size)
        i += 1
    return min(entry + FAR_ENTRY, ix.base + ix.size)


def decode(ix: Index, start: int, end: int):
    """Capstone instructions in [start, end), jumping over the index's literal pools and
    branch tables; stops at the first undecodable bytes."""
    md = _cs()
    d = ix.t["DATA"]
    j = bisect.bisect_right(d.cols[1], start)
    pos = start
    while pos < end:
        stop = end
        nxt = None
        if j < d.rows and d.cols[0][j] < end:
            nxt = (max(d.cols[0][j], pos), d.cols[1][j])
            stop = nxt[0]
        last = pos
        for ins in md.disasm(ix.data[pos - ix.base:stop - ix.base], pos):
            yield ins
            last = ins.address + ins.size
        if nxt is None or last < nxt[0]:
            return
        pos = nxt[1]
        j += 1


def read_cstr(ix: Index, addr: int) -> str | None:
    """Printable NUL-terminated string of at least STR_MIN characters at ``addr``."""
    off = addr - ix.base
    if off < 0 or off >= ix.size:
        return None
    end = ix.data.find(b"\0", off, off + 1024)
    if end < 0 or end - off < STR_MIN:
        return None
    raw = ix.data[off:end]
    if any(not (0x20 <= c < 0x7F or c in (9, 10, 13)) for c in raw):
        return None
    return raw.decode("ascii")


def _sign(op) -> int:
    disp = op.mem.disp
    return -disp if getattr(op, "subtracted", False) and disp > 0 else disp


def pc_values(ins) -> tuple[str, int, int | None] | None:
    """(kind, value, literal address) for a PC-relative ADR/ADDW/SUBW/LDR literal."""
    from capstone import arm
    mn = ins.mnemonic.split(".")[0]
    ops = ins.operands
    pc4 = (ins.address + 4) & ~3
    if mn == "adr" and len(ops) == 2 and ops[1].type == arm.ARM_OP_IMM:
        return "adr", (pc4 + ops[1].imm) & 0xFFFFFFFF, None
    if mn in ("addw", "subw", "add", "sub") and len(ops) == 3 \
            and ops[1].type == arm.ARM_OP_REG and ops[1].reg == arm.ARM_REG_PC \
            and ops[2].type == arm.ARM_OP_IMM:
        v = pc4 + ops[2].imm if mn.startswith("add") else pc4 - ops[2].imm
        return "adr", v & 0xFFFFFFFF, None
    if mn == "ldr" and len(ops) == 2 and ops[1].type == arm.ARM_OP_MEM \
            and ops[1].mem.base == arm.ARM_REG_PC and not ops[1].mem.index:
        lit = pc4 + _sign(ops[1])
        return "ldr-literal", None, lit
    return None


def cmd_strings(ix: Index, addr: int) -> dict:
    """Strings a function references through LDR literals, MOVW/MOVT pairs and ADR."""
    if not ix.in_image(addr & ~1):
        return _outside(ix, addr)
    q = addr & ~1
    fn = ix.function_of(q, accept_self=True)
    entry = fn["entry"] if fn else q
    end = fn_end(ix, entry)
    from capstone import arm
    out = []
    movw: dict[int, tuple[int, int]] = {}
    count = 0
    last = entry
    for ins in decode(ix, entry, end):
        count += 1
        last = ins.address + ins.size
        mn = ins.mnemonic.split(".")[0]
        hit = None
        site = ins.address
        pv = pc_values(ins)
        if pv:
            kind, val, lit = pv
            if lit is not None:
                val = ix.word(lit)
            if val is not None:
                hit = (kind, val, lit)
        elif mn == "movw" and len(ins.operands) == 2 and ins.operands[1].type == arm.ARM_OP_IMM:
            movw[ins.operands[0].reg] = (ins.operands[1].imm & 0xFFFF, ins.address)
        elif mn == "movt" and len(ins.operands) == 2 and ins.operands[0].reg in movw:
            lo, site = movw.pop(ins.operands[0].reg)
            hit = ("movw/movt", ((ins.operands[1].imm & 0xFFFF) << 16) | lo, None)
        if hit is None:
            continue
        kind, val, lit = hit
        s = read_cstr(ix, val)
        via = None
        if s is None:                    # one level of indirection: a pointer to a string
            p = ix.word(val) if val % 4 == 0 else None
            if p is not None:
                s = read_cstr(ix, p)
                via = p if s is not None else None
        if s is None:
            continue
        rec = {"site": site, "kind": kind, "addr": val, "string": s}
        if lit is not None:
            rec["literal"] = lit
        if via is not None:
            rec["via_pointer"] = via
        out.append(rec)
    return {"query": addr, "function": fn, "entry": entry, "end": end, "decoded_to": last,
            "instructions": count, "strings": out}


def cmd_check(ix: Index, addrs: Sequence[int]) -> dict:
    """Instruction-boundary check (F-008) for each address: function entry, instruction
    start, mid-instruction (with the covering instruction), in data, or outside the image."""
    rows = []
    for a in addrs:
        q = a & ~1
        row: dict = {"query": a, "addr": q, "thumb_bit": bool(a & 1)}
        if not ix.in_image(q):
            row.update(status="outside-image")
            rows.append(row)
            continue
        dr = ix.data_range(q)
        if dr:
            row.update(status="in-data", data={"start": dr[0], "end": dr[1],
                       "kind": "literal pool" if dr[2] == DATA_POOL else "branch table"})
            rows.append(row)
            continue
        flags = ix.entry_flags(q)
        fn = ix.function_of(q, accept_self=True)
        row["function"] = fn
        if fn is None:
            row.update(status="unknown", reason="no function-entry candidate before it")
        elif fn["distance"] == 0:
            row.update(status="function-entry", flags=flag_names(flags),
                       weak=not flags & STRONG)
        else:
            b = ix.boundary(fn["entry"], q)
            row["boundary"] = b
            row["status"] = {"boundary": "instruction-start"}.get(b["status"], b["status"])
        rows.append(row)
    return {"checks": rows}


def cmd_chain(ix: Index, addrs: Sequence[int], depth: int = 5, disasm: int = 0,
              all_conf: bool = False) -> dict:
    """F-097: per address the check row, the caller tree (vtable slots included) and optionally
    the first ``disasm`` instructions from the address."""
    out = []
    for a in addrs:
        block: dict = {"query": a, "check": cmd_check(ix, [a])["checks"][0],
                       "tree": cmd_tree(ix, a, depth, all_conf=all_conf)}
        if disasm and ix.in_image(a & ~1):
            q = a & ~1
            block["disasm"] = [{"addr": i.address, "text": f"{i.mnemonic} {i.op_str}".strip()}
                               for _k, i in zip(range(disasm), decode_plain(ix, q, q + 4 * disasm))]
        out.append(block)
    return {"chains": out, "depth": depth}


def find_tbb(ix: Index, addr: int) -> dict | None:
    """The TBB/TBH [pc, rm] at ``addr``: cases, targets, case count source, default."""
    off = addr - ix.base
    if off < 0 or off + 4 > ix.size:
        return None
    h1, h2 = struct.unpack_from("<HH", ix.data, off)
    if h1 != 0xE8DF or (h2 & 0xFFE0) != 0xF000:
        return None
    tbh = bool(h2 & 0x10)
    rm = h2 & 0xF
    table = addr + 4
    count, source, default = None, None, None
    fn = ix.function_of(addr)
    if fn and fn["entry"] < addr:
        insns = list(decode(ix, fn["entry"], addr + 4))
        from capstone import arm
        regname = f"r{rm}" if rm < 13 else None
        for k in range(len(insns) - 1, max(-1, len(insns) - 10), -1):
            ins = insns[k]
            mn = ins.mnemonic.split(".")[0]
            ops = ins.operands
            if mn.startswith("b") and len(mn) >= 3 and mn[1:] in ("hi", "hs", "cs", "gt", "ge") \
                    and ops and ops[0].type == arm.ARM_OP_IMM and default is None:
                default = ops[0].imm
            if mn == "cmp" and len(ops) == 2 and ops[1].type == arm.ARM_OP_IMM \
                    and ins.op_str.split(",")[0].strip() == regname:
                count = ops[1].imm + 1
                source = f"cmp {regname}, #0x{ops[1].imm:X} at 0x{ins.address:X}"
                break
    if count is None:
        dr = ix.data_range(table)
        if dr and dr[2] == DATA_TABLE and dr[0] == table:
            count = (dr[1] - dr[0]) // (2 if tbh else 1)
            source = "index branch-table range (upper bound; may include padding)"
    return {"insn": addr, "kind": "tbh" if tbh else "tbb", "rm": rm, "table": table,
            "count": count, "count_source": source, "default": default}


def case_ranges(ks: Sequence[int]) -> str:
    """[0x19, 0x1A, 0x1B, 0x38] -> '0x19-0x1B, 0x38'."""
    out, i = [], 0
    while i < len(ks):
        j = i
        while j + 1 < len(ks) and ks[j + 1] == ks[j] + 1:
            j += 1
        out.append(f"0x{ks[i]:X}" if i == j else f"0x{ks[i]:X}-0x{ks[j]:X}")
        i = j + 1
    return ", ".join(out)


def cmd_switch(ix: Index, addr: int, count: int | None = None,
               case: int | None = None) -> dict:
    """Decode the TBB/TBH jump table at ``addr`` (table base = instruction + 4); for any other
    address, every TBB/TBH in its function."""
    if not ix.in_image(addr & ~1):
        return _outside(ix, addr)
    q = addr & ~1
    sw = find_tbb(ix, q)
    tables = []
    if sw is None:
        fn = ix.function_of(q, accept_self=True)
        if fn is None:
            raise RefsError(f"0x{q:x}: not a TBB/TBH and no function around it")
        for ins in decode(ix, fn["entry"], fn_end(ix, fn["entry"])):
            if ins.mnemonic in ("tbb", "tbh") and "[pc," in ins.op_str:
                t = find_tbb(ix, ins.address)
                if t:
                    tables.append(t)
        if not tables:
            raise RefsError(f"0x{q:x}: no TBB/TBH [pc, rm] at the address or in fn "
                            f"0x{fn['entry']:x}")
    else:
        tables.append(sw)
    for t in tables:
        n = count if count is not None and len(tables) == 1 else t["count"]
        if n is None:
            t["error"] = "case count unknown (no cmp rm,#imm before it); pass --count"
            t["cases"] = []
            continue
        if count is not None:
            t["count"], t["count_source"] = n, "--count"
        cases = []
        for k in range(n):
            if t["kind"] == "tbh":
                w = ix.data[t["table"] - ix.base + 2 * k:t["table"] - ix.base + 2 * k + 2]
                if len(w) < 2:
                    break
                e = int.from_bytes(w, "little")
            else:
                if t["table"] - ix.base + k >= ix.size:
                    break
                e = ix.data[t["table"] - ix.base + k]
            cases.append({"case": k, "entry": e, "target": t["table"] + 2 * e})
        t["cases"] = cases
    return {"query": addr, "case": case, "tables": tables}


# MMIO access map (F-014) ------------------------------------------------------------

_LOAD_SIZES = {"ldr": 4, "ldrb": 1, "ldrh": 2, "ldrsb": 1, "ldrsh": 2, "ldrd": 8, "ldrex": 4}
_STORE_SIZES = {"str": 4, "strb": 1, "strh": 2, "strd": 8, "strex": 4}


def _value_sites(ix: Index, value: int) -> list[dict]:
    """MOVW/MOVT and LDR-literal sites that put ``value`` in a register (``rd`` known)."""
    sites = []
    if ix.in_image(value & ~1):
        r = ix.refs(value, code=False)
        for m in r["movw_movt"]:
            sites.append({"site": m["site"], "kind": "movw/movt", "reg": m["rd"]})
        for ld in r["ldr_literal"]:
            sites.append({"site": ld["site"], "kind": "ldr-literal", "reg": ld["rt"]})
    else:
        from tools.research.cp_image_index import Image
        img = getattr(ix, "_raw_image", None)
        if img is None:
            img = ix._raw_image = Image(ix.data, ix.base)
        for ref in img.xrefs(value):
            if ref.mode != "thumb" or ref.kind not in ("movw/movt", "ldr"):
                continue
            off = ref.addr - ix.base
            h1, h2 = struct.unpack_from("<HH", ix.data + b"\0\0", off)
            if ref.kind == "ldr":
                reg = (h1 >> 8) & 7 if (h1 & 0xF800) == 0x4800 else h2 >> 12
            else:
                reg = (h2 >> 8) & 0xF
            sites.append({"site": ref.addr, "kind": "movw/movt" if ref.kind != "ldr"
                          else "ldr-literal", "reg": reg})
    sites.sort(key=lambda s: s["site"])
    return sites


def trace_base(ix: Index, site: dict, value: int, table: bool, max_insns: int = 160) -> dict:
    """Linear decode from a materializing site: accesses ``[rB, #off]`` through registers
    that hold ``value`` (+ a constant), or, with ``table``, through registers loaded from it."""
    from capstone import arm, CsError
    fn = ix.function_of(site["site"])
    end = fn_end(ix, fn["entry"]) if fn else site["site"] + 0x400
    idreg = {getattr(arm, f"ARM_REG_R{k}"): k for k in range(9)}
    idreg.update({arm.ARM_REG_SB: 9, arm.ARM_REG_SL: 10, arm.ARM_REG_FP: 11,
                  arm.ARM_REG_IP: 12, arm.ARM_REG_LR: 14})
    held: dict[int, tuple[str, int]] = {}     # reg -> ("base"|"unit", delta)
    started = False
    accesses, args = [], []
    pending_movt = site["kind"] == "movw/movt"
    lo = fn["entry"] if fn else site["site"]
    for ins, followed in _follow(ix, site["site"], lo, end, max_insns):
        mn = ins.mnemonic.split(".")[0]
        ops = ins.operands
        if not started:
            if pending_movt:
                if mn == "movt" and ops and idreg.get(ops[0].reg) == site["reg"]:
                    held[site["reg"]] = ("base", 0)
                    started = True
                continue
            held[site["reg"]] = ("base", 0)
            started = True
            continue
        if mn in ("bl", "blx"):
            for r in (0, 1, 2, 3):
                if r in held and ops and ops[0].type == arm.ARM_OP_IMM:
                    args.append({"site": ins.address, "reg": r, "fn": ops[0].imm & ~1,
                                 "held": held[r][0], "delta": held[r][1]})
            for r in (0, 1, 2, 3, 12, 14):
                held.pop(r, None)
            continue
        size = _LOAD_SIZES.get(mn) or _STORE_SIZES.get(mn)
        mem = next((o for o in ops if o.type == arm.ARM_OP_MEM), None)
        if size and mem is not None and idreg.get(mem.mem.base) in held:
            kind, delta = held[idreg[mem.mem.base]]
            rec = {"site": ins.address, "dir": "read" if mn in _LOAD_SIZES else "write",
                   "size": size, "via": kind, "text": f"{ins.mnemonic} {ins.op_str}"}
            if mem.mem.index:
                rec["offset"] = None
                rec["index"] = f"r{idreg.get(mem.mem.index, '?')}"
                rec["delta"] = delta
            else:
                rec["offset"] = delta + _sign(mem)
            accesses.append(rec)
            dst = idreg.get(ops[0].reg) if ops and ops[0].type == arm.ARM_OP_REG else None
            if table and kind == "base" and mn == "ldr" and dst is not None:
                held[dst] = ("unit", 0)
                continue
        try:
            _r, w = ins.regs_access()
        except CsError:
            w = []
        written = {idreg[x] for x in w if x in idreg}
        if mn in ("add", "adds", "sub", "subs", "addw", "subw") and len(ops) in (2, 3) \
                and ops[-1].type == arm.ARM_OP_IMM and ops[-2].type == arm.ARM_OP_REG \
                and idreg.get(ops[-2].reg) in held and idreg.get(ops[0].reg) is not None:
            kind, delta = held[idreg[ops[-2].reg]]
            imm = ops[-1].imm if mn.startswith("add") else -ops[-1].imm
            held[idreg[ops[0].reg]] = (kind, delta + imm)
            continue
        if mn in ("mov", "movs") and len(ops) == 2 and ops[1].type == arm.ARM_OP_REG \
                and idreg.get(ops[1].reg) in held and idreg.get(ops[0].reg) is not None:
            held[idreg[ops[0].reg]] = held[idreg[ops[1].reg]]
            continue
        for r in written:
            held.pop(r, None)
        if mn == "bx" or (mn == "b" and not followed):
            break
        if mn == "pop" and "pc" in ins.op_str:
            break
        if not held:
            break
    return {"site": site["site"], "kind": site["kind"], "reg": site["reg"],
            "function": fn["entry"] if fn else None, "accesses": accesses, "args": args}


def _follow(ix: Index, start: int, lo: int, hi: int, max_insns: int, max_jumps: int = 4):
    """Linear decode from ``start`` that follows unconditional ``b`` to a target inside
    [lo, hi) (at most ``max_jumps`` times, never into decoded code). Yields
    ``(instruction, followed)``; ``followed`` is True for a ``b`` the walk continues at."""
    from capstone import arm
    pos, jumps, n, seen = start, 0, 0, set()
    while True:
        nxt = None
        for ins in decode(ix, pos, hi):
            n += 1
            if n > max_insns or ins.address in seen:
                return
            seen.add(ins.address)
            mn = ins.mnemonic.split(".")[0]
            if mn == "b" and ins.operands and ins.operands[0].type == arm.ARM_OP_IMM:
                t = ins.operands[0].imm
                if jumps < max_jumps and lo <= t < hi and t not in seen:
                    yield ins, True
                    nxt = t
                    break
            yield ins, False
        if nxt is None:
            return
        pos, jumps = nxt, jumps + 1


def cmd_mmio(ix: Index, value: int, table: bool | None = None) -> dict:
    """Offsets accessed through a base value (an MMIO base constant, or with ``table`` a table
    of unit bases in the image), split into reads and writes."""
    if table is None:
        table = ix.in_image(value)
    sites = _value_sites(ix, value)
    traces = [trace_base(ix, s, value, table) for s in sites]
    offs: dict = {}
    indexed = []
    args = []
    for t in traces:
        for a in t["accesses"]:
            if table and a["via"] == "base":
                continue                  # the table load itself
            if a["offset"] is None:
                indexed.append(dict(a, function=t["function"]))
                continue
            o = offs.setdefault(a["offset"], {"read": [], "write": []})
            o[a["dir"]].append({"site": a["site"], "size": a["size"], "function": t["function"]})
        for g in t["args"]:
            args.append(dict(g, function=t["function"]))
    rows = [{"offset": k, "reads": v["read"], "writes": v["write"]}
            for k, v in sorted(offs.items())]
    return {"value": value, "table": table, "sites": len(sites),
            "sites_without_access": [t["site"] for t in traces if not t["accesses"]],
            "offsets": rows, "indexed": indexed, "passed_as_argument": args,
            "limits": MMIO_LIMITS}


MMIO_LIMITS = ("linear decode from each site that materializes the value, within its function; "
               "a register is followed through mov and add/sub #imm and dropped when written or "
               "clobbered by a call. Accessors that take the base as an argument are listed under "
               "'passed as argument' (their own accesses are not traced). Unconditional b is "
               "followed up to 4 times; conditional branches are not.")


# ---- field accesses: writes / reads --offset (F-027) ----------------------------------

FIELD_LIMITS = ("direct accesses with an immediate offset (FACC index rows): 16-bit and .w "
                "str/ldr (b/h/sb/sh), pre-indexed `[rN,#imm]!`, strd/ldrd (either word), stm/ldm "
                "ia (register i at 4*i); sp- and pc-based accesses are not indexed. "
                "Post-indexed `[rN],#imm` forms (str/ldr and strd/ldrd) are rows at offset 0 "
                "(form 'post'); a plain `[rN]` is the immediate form with offset 0. Register-offset "
                "forms and a base advanced by add before the access are not matched here (the register-built list below covers them when a6700-xref is built, F-198). Listed sites are decoded by the boundary sweep and "
                "pass a Capstone decode from their function entry. Base provenance looks back "
                "within the basic block only (direct branch and table targets, branches, calls).")


def _popcount_list(mask: int) -> list[int]:
    return [r for r in range(16) if mask >> r & 1]


def _hi5(ix: "Index", site: int) -> int:
    return ix.data[site - ix.base + 1] >> 3


def field_accesses(ix: "Index", offset: int, store: bool) -> list[dict]:
    """FACC index rows at ``offset`` for stores or loads."""
    t = ix.t["FACC"]
    out = []
    for i in t.range_eq(offset):
        _o, site, info, conf = t.row(i)
        fam = info & 0xF
        if (fam in FAM_STORE) != store:
            continue
        form = (info >> 18) & 7
        out.append({"site": site, "family": FAM_NAMES[fam], "form": FORM_NAMES[form],
                    "width": (info >> 12) & 0xF, "size": 2 if form == 0 or (form == 4 and _hi5(ix, site) in (0x18, 0x19)) else 4,
                    "rn": (info >> 4) & 0xF, "rt": (info >> 8) & 0xF,
                    "writeback": bool(info >> 16 & 1), "sweep_conf": conf})
    out.sort(key=lambda r: r["site"])
    return out


def _reg_ids():
    from capstone import arm
    ids = {getattr(arm, f"ARM_REG_R{k}"): k for k in range(9)}
    ids.update({arm.ARM_REG_SB: 9, arm.ARM_REG_SL: 10, arm.ARM_REG_FP: 11,
                arm.ARM_REG_IP: 12, arm.ARM_REG_SP: 13, arm.ARM_REG_LR: 14, arm.ARM_REG_PC: 15})
    return ids


_FLOW = ("b", "bx", "cbz", "cbnz", "tbb", "tbh")


def _is_flow(ins) -> bool:
    mn = ins.mnemonic.split(".")[0]
    if mn in _FLOW or (mn.startswith("b") and len(mn) == 3 and mn not in ("bic", "bfi", "bfc")):
        return True
    if mn in ("pop", "ldm", "ldmia") and "pc" in ins.op_str:
        return True
    return mn == "ldr" and ins.op_str.startswith("pc,")


def block_reg_source(ix: "Index", insns: list, j: int, reg: int, entry: int | None,
                     labels: frozenset | set = frozenset(), depth: int = 0) -> str:
    """Description of ``r<reg>`` just before ``insns[j]``, looking back within the basic block:
    ``[X+0xK]`` (load from X), ``0xV`` (constant), ``X+0xI``, ``ret(fn 0xT)``, ``arg rN``
    (function entry reached), ``rN`` (live into the block) or ``<insn at addr>``."""
    from capstone import arm
    import capstone
    ids = _reg_ids()
    if depth > 3:
        return "..."
    k = j
    while k > 0:
        if insns[k].address in labels or _table_target(ix, insns[k].address):
            return f"r{reg}"
        k -= 1
        ins = insns[k]
        mn = ins.mnemonic.split(".")[0]
        if mn in ("bl", "blx"):
            if reg in (0, 1, 2, 3, 12):
                ops = ins.operands
                if reg == 0 and ops and ops[0].type == arm.ARM_OP_IMM:
                    return f"ret(fn 0x{ops[0].imm & ~1:X})"
                return f"clobbered by call at 0x{ins.address:X}"
            continue
        if _is_flow(ins):
            return f"r{reg}"
        try:
            _r, w = ins.regs_access()
        except capstone.CsError:
            w = ()
        if reg not in {ids[x] for x in w if x in ids}:
            continue
        ops = ins.operands
        if mn.startswith("ldr") and len(ops) >= 2 and ops[-1].type == arm.ARM_OP_MEM \
                and ops[0].type == arm.ARM_OP_REG and ids.get(ops[0].reg) == reg:
            mem = ops[-1].mem
            if mem.base == arm.ARM_REG_PC:
                v = ix.word(((ins.address + 4) & ~3) + mem.disp)
                return "literal ?" if v is None else f"0x{v:X}"
            if mem.index:
                return f"[indexed at 0x{ins.address:X}]"
            b = ids.get(mem.base)
            inner = block_reg_source(ix, insns, k, b, entry, labels, depth + 1) if b is not None else "?"
            disp = _sign(ops[-1])
            return f"[{inner}{'+' if disp >= 0 else '-'}0x{abs(disp):X}]"
        if mn == "movt" and len(ops) == 2:
            for p in range(k - 1, max(-1, k - 8), -1):
                q = insns[p]
                if q.mnemonic.split(".")[0] == "movw" and q.operands[0].reg == ops[0].reg:
                    return f"0x{((ops[1].imm & 0xFFFF) << 16) | (q.operands[1].imm & 0xFFFF):X}"
            return f"<movt at 0x{ins.address:X}>"
        if mn in ("mov", "movs", "movw") and len(ops) == 2:
            if ops[1].type == arm.ARM_OP_REG and ops[1].reg in ids:
                return block_reg_source(ix, insns, k, ids[ops[1].reg], entry, labels, depth + 1)
            if ops[1].type == arm.ARM_OP_IMM:
                return f"0x{ops[1].imm & 0xFFFFFFFF:X}"
        if mn in ("add", "adds", "addw") and len(ops) == 3 and ops[2].type == arm.ARM_OP_IMM \
                and ops[1].type == arm.ARM_OP_REG and ops[1].reg in ids:
            inner = block_reg_source(ix, insns, k, ids[ops[1].reg], entry, labels, depth + 1)
            return f"{inner}+0x{ops[2].imm:X}"
        return f"<{ins.mnemonic} at 0x{ins.address:X}>"
    if entry is not None and insns and insns[0].address == entry:
        return f"arg r{reg}" if reg <= 3 else f"r{reg} at entry"
    return f"r{reg}"


_BR_TARGET = re.compile(r"#(0x[0-9a-f]+)$")


def _branch_labels(insns) -> set[int]:
    """Direct branch targets (b, b<cc>, cbz, cbnz) of a decode without Capstone detail."""
    out = set()
    for ins in insns:
        mn = ins.mnemonic.split(".")[0]
        if mn in ("b", "cbz", "cbnz") or (mn.startswith("b") and len(mn) == 3
                                           and mn not in ("bic", "bfi", "bfc", "blx")):
            m = _BR_TARGET.search(ins.op_str)
            if m:
                out.add(int(m.group(1), 16))
    return out


def _table_target(ix: "Index", addr: int) -> bool:
    """True when ``addr`` is a TBB/TBH case target of the index (a basic-block start)."""
    e = ix.t["EDGE"]
    return any(e.cols[2][i] in (K_TBB, K_TBH) for i in e.range_eq(addr))


PROV_WINDOW = 512


OFFSET0_NOTE = ("offset 0: a plain `[rN]` access is indexed (16-bit and .w immediate forms with offset 0, "
                "stm/ldm register 0, post-indexed `[rN],#imm` as form 'post'); register-offset `[rN, rM]`, "
                "sp-based stores and stores through a helper (memset/memcpy, a setter) are not, so 0 sites "
                "is no proof that word 0 is never written (F-096)")

_OUTER_DISP = re.compile(r"([+-])0x([0-9A-F]+)\]$")


def base_loaded_from(base_src: str | None, field: int) -> bool:
    """F-095: whether a ``block_reg_source`` text says the base was loaded from ``[rX,#field]``
    (the outermost load: ``[[arg r0+0x8]+0x4]`` was loaded from +0x4)."""
    if not base_src or not base_src.startswith("[") or not base_src.endswith("]"):
        return False
    m = _OUTER_DISP.search(base_src)
    if m is None:
        return field == 0 and base_src.count("+") == 0
    disp = int(m.group(2), 16) * (-1 if m.group(1) == "-" else 1)
    return disp == field


BUILT_WINDOW = 12      # instructions after the add/movw that may hold the access


def _thumb_expand(i: int, imm3: int, imm8: int) -> int:
    """ThumbExpandImm for the modified-immediate form (i:imm3:imm8)."""
    sel = (i << 3) | imm3
    if sel < 4:
        return (imm8, imm8 | imm8 << 16, (imm8 << 8) | (imm8 << 24), imm8 * 0x01010101)[sel]
    rot = (sel << 1) | (imm8 >> 7)
    val = (imm8 & 0x7F) | 0x80
    return ((val >> rot) | (val << (32 - rot))) & 0xFFFFFFFF


def _add_imm_sites(ix: "Index", max_imm: int):
    """Yield ``(site, rd, rn, imm)`` for 32-bit Thumb ``add{s}.w``/``addw rd, rn, #imm`` and
    ``movw rd, #imm`` (rn None) with ``imm <= max_imm``, by a raw halfword prefilter. Hits
    in literal pools are removed later by the function and decode check."""
    data = ix.data
    for m in re.finditer(rb"[\x00-\xff][\xf1\xf2\xf5\xf6]", data, re.S):
        p = m.start()
        if p & 1:
            continue
        h1, h2 = struct.unpack_from("<HH", data + b"\0\0", p)
        if h2 & 0x8000:
            continue
        i, imm3, imm8 = (h1 >> 10) & 1, (h2 >> 12) & 7, h2 & 0xFF
        rd, rn = (h2 >> 8) & 0xF, h1 & 0xF
        if (h1 & 0xFBE0) == 0xF100 and rn != 15 and rd != 15:
            imm = _thumb_expand(i, imm3, imm8)
        elif (h1 & 0xFBF0) == 0xF200 and rn != 15 and rd != 15:
            imm = (i << 11) | (imm3 << 8) | imm8
        elif (h1 & 0xFBF0) == 0xF240 and rd != 15:
            imm, rn = (((h1 & 0xF) << 12) | (i << 11) | (imm3 << 8) | imm8), None
        else:
            continue
        if 0 < imm <= max_imm:
            yield ix.base + p, rd, rn, imm


XREF_CRATE = REPO_ROOT / "tools" / "native" / "a6700-xref"
XREF_BUILD_HINT = "cargo build --release --manifest-path tools/native/a6700-xref/Cargo.toml"
_XREF_FIELD = re.compile(r"^\s+0x([0-9A-Fa-f]+)\s+field 0x([0-9A-Fa-f]+) (\S+) (store|load) (\d+) 0x([0-9A-Fa-f]+)$")


def xref_binary() -> Path | None:
    override = os.environ.get("A6700_XREF_BIN")
    if override:
        return Path(override) if Path(override).is_file() else None
    exe = "a6700-xref.exe" if os.name == "nt" else "a6700-xref"
    path = XREF_CRATE / "target" / "release" / exe
    return path if path.is_file() else None


def native_field_pairs(ix: "Index", offset: int, store: bool, window: int = BUILT_WINDOW) -> list[dict] | None:
    """F-198: builder/access pairs from ``a6700-xref field`` (Rust, whole image in milliseconds), or
    None when the binary is not built or the index has no image file."""
    binary = xref_binary()
    if binary is None or ix.image is None:
        return None
    proc = subprocess.run([str(binary), "field", "--image", str(ix.image), "--base", hex(ix.base),
                           "--offset", hex(offset), "--window", str(window)],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise RefsError(f"a6700-xref field failed ({proc.returncode}): {proc.stderr.strip()}")
    out = []
    for line in proc.stdout.splitlines():
        m = _XREF_FIELD.match(line)
        if m and (m.group(4) == "store") == store:
            out.append({"site": int(m.group(1), 16), "built_at": int(m.group(2), 16),
                        "kind": m.group(3), "width": int(m.group(5)), "imm": int(m.group(6), 16)})
    return out


def _verify_built_pair(ix: "Index", ids: dict, pair: dict) -> dict | None:
    """Confirm one native pair with a Capstone decode from the builder: both addresses are
    instruction starts of one function, no branch or call between them, and the built register
    is not rewritten before the access."""
    from capstone import arm, CsError
    f = ix.function_of(pair["built_at"])
    if f is None or f.get("far"):
        return None
    insns = list(decode(ix, pair["built_at"], pair["site"] + 4))
    if len(insns) < 2 or insns[0].address != pair["built_at"] or insns[-1].address != pair["site"]:
        return None
    first, ins = insns[0], insns[-1]
    if len(first.operands) < 2 or first.operands[0].type != arm.ARM_OP_REG:
        return None
    rd = ids.get(first.operands[0].reg)
    for mid in insns[1:-1]:
        if _is_flow(mid) or mid.mnemonic.split(".")[0] in ("bl", "blx"):
            return None
        try:
            _r, w = mid.regs_access()
        except CsError:
            w = ()
        if rd in {ids[x] for x in w if x in ids}:
            return None
    mem = next((o for o in ins.operands if o.type == arm.ARM_OP_MEM), None)
    if mem is None:
        return None
    if pair["kind"] == "movw-index":
        if not mem.mem.index or ids.get(mem.mem.index) != rd or mem.mem.lshift:
            return None
        rec = {"kind": "movw-index"}
    else:
        if mem.mem.index or ids.get(mem.mem.base) != rd:
            return None
        rn = ids.get(first.operands[1].reg) if first.operands[1].type == arm.ARM_OP_REG else None
        rec = {"kind": "add", "add_imm": pair["imm"], "base_reg": f"r{rn}" if rn is not None else "?"}
    rec.update(site=ins.address, built_at=pair["built_at"], function=f["entry"], width=pair["width"],
               insn=f"{ins.mnemonic} {ins.op_str}", engine="native")
    return rec


BUILT_BUDGET = 120.0   # F-225: default seconds for the --built pass; 0 = unlimited


def register_built_accesses(ix: "Index", offset: int, store: bool, budget: float = BUILT_BUDGET,
                            stats: dict | None = None) -> list[dict]:
    """F-172: accesses at ``offset`` whose displacement is assembled in registers, found within
    ``BUILT_WINDOW`` instructions of the building instruction and before the register is rewritten:
    ``add rD, rN, #K`` then ``[rD, #offset-K]`` (kind ``add``), or ``movw rX, #offset`` then
    ``[rB, rX]`` with no shift (kind ``movw-index``). A leads-only [I] pass: no data flow past
    the window or a branch, and a bare ``[rD]`` (displacement 0) counts as ``offset == K``."""
    from capstone import arm, CsError
    ids = _reg_ids()
    pairs = native_field_pairs(ix, offset, store)
    if pairs is not None:   # F-198: the Rust scan finds the pairs, Capstone confirms each
        if stats is not None:
            stats.update(total=len(pairs), done=len(pairs), truncated=False, engine="native")
        seen, found = set(), []
        for pair in pairs:
            rec = _verify_built_pair(ix, ids, pair)
            if rec is not None and (rec["site"], rec["built_at"]) not in seen:
                seen.add((rec["site"], rec["built_at"]))
                found.append(rec)
        found.sort(key=lambda r: r["site"])
        return found
    sizes = _STORE_SIZES if store else _LOAD_SIZES
    out = []
    t0 = time.perf_counter()
    cands = [c for c in _add_imm_sites(ix, offset) if c[2] is not None or c[3] == offset]
    stats = stats if stats is not None else {}
    stats.update(total=len(cands), done=0, truncated=False)
    for n, (site, rd, rn, imm) in enumerate(cands):
        if budget and time.perf_counter() - t0 > budget:
            stats["truncated"] = True
            break
        stats["done"] = n + 1
        if n and n % 500 == 0:
            print(f"a6700_refs: --built {n}/{len(cands)} candidates, {len(out)} hit(s), "
                  f"{time.perf_counter() - t0:.0f} s", file=sys.stderr, flush=True)
        movw = rn is None
        f = ix.function_of(site)
        if f is None or f.get("far"):
            continue
        end = min(site + 4 * BUILT_WINDOW, fn_end(ix, f["entry"]))
        insns = list(decode(ix, site, end))
        if not insns or insns[0].address != site:
            continue
        for ins in insns[1:BUILT_WINDOW + 1]:
            mn = ins.mnemonic.split(".")[0]
            if _is_flow(ins) or mn in ("bl", "blx"):
                break
            mem = next((o for o in ins.operands if o.type == arm.ARM_OP_MEM), None)
            if mem is not None and mn in sizes:
                if movw and mem.mem.index and ids.get(mem.mem.index) == rd \
                        and not mem.mem.lshift and mem.mem.scale == 1 \
                        and ids.get(mem.mem.base) != rd:
                    out.append({"site": ins.address, "built_at": site, "kind": "movw-index",
                                "function": f["entry"], "width": sizes[mn],
                                "insn": f"{ins.mnemonic} {ins.op_str}"})
                    break
                if not movw and not mem.mem.index and ids.get(mem.mem.base) == rd \
                        and imm + mem.mem.disp == offset:
                    out.append({"site": ins.address, "built_at": site, "kind": "add",
                                "function": f["entry"], "width": sizes[mn],
                                "base_reg": f"r{rn}", "add_imm": imm,
                                "insn": f"{ins.mnemonic} {ins.op_str}"})
                    break
            try:
                _r, w = ins.regs_access()
            except CsError:
                w = ()
            if rd in {ids[x] for x in w if x in ids}:
                break
    out.sort(key=lambda r: r["site"])
    return out


def cmd_fields(ix: "Index", offset: int, *, store: bool, width: int | None = None,
               in_function: int | None = None, base_from: bool = False,
               value: int | None = None, via_slot: int | None = None,
               all_conf: bool = False, base_field: int | None = None,
               summary: bool = False, built: bool = False,
               built_budget: float = BUILT_BUDGET) -> dict:
    """Direct loads or stores at immediate ``offset`` (and, for stores with ``via_slot``,
    virtual setter calls through that vtable slot offset)."""
    cands = field_accesses(ix, offset, store)
    if width:
        cands = [c for c in cands if c["width"] == width]
    want_fn = None
    if in_function is not None:
        f = ix.function_of(in_function & ~1, accept_self=True)
        want_fn = f["entry"] if f else -1
    hidden = {"no-entry": 0, "far-entry": 0, "not-decoded": 0}
    by_fn: dict = {}
    for c in cands:
        f = ix.function_of(c["site"])
        if f is None:
            hidden["no-entry"] += 1
            continue
        if f.get("far"):
            hidden["far-entry"] += 1
            continue
        c["function"] = f["entry"]
        if want_fn is not None and f["entry"] != want_fn:
            continue
        by_fn.setdefault(f["entry"], []).append(c)
    need_ctx = base_from or value is not None or base_field is not None
    sites = []
    for entry, cs in sorted(by_fn.items()):
        last = max(c["site"] for c in cs) + 4
        fast = list(decode_plain(ix, entry, last))
        labels = (_branch_labels(decode_plain(ix, entry, max(last, fn_end(ix, entry))))
                  if need_ctx else set())
        starts = {i.address: k for k, i in enumerate(fast)}
        for c in cs:
            k = starts.get(c["site"])
            ok = k is not None and fast[k].mnemonic.startswith(c["family"][:3])
            if not ok:
                hidden["not-decoded"] += 1
                if all_conf:
                    sites.append(dict(c, conf="not-decoded", insn=None))
                continue
            ins = fast[k]
            rec = dict(c, conf="decoded", insn=f"{ins.mnemonic} {ins.op_str}".strip())
            if need_ctx:
                lo = k
                while lo > 0 and fast[lo - 1].address >= c["site"] - PROV_WINDOW:
                    lo -= 1
                det = [i for i in decode(ix, fast[lo].address, c["site"] + c["size"])]
                jj = len(det) - 1
                if det and det[jj].address == c["site"]:
                    ent = entry if fast[lo].address == entry else None
                    rec["base_src"] = block_reg_source(ix, det, jj, c["rn"], ent, labels)
                    rec["value_src"] = block_reg_source(ix, det, jj, c["rt"], ent, labels)
            sites.append(rec)
    for s_ in sites:   # F-212: structured constant next to the text form
        m_ = re.fullmatch(r"0x([0-9A-Fa-f]+)", s_.get("value_src") or "")
        if m_:
            s_["value"] = int(m_.group(1), 16)
    if value is not None:
        sites = [s for s in sites if s.get("value_src") == f"0x{value:X}"]
    if base_field is not None:
        sites = [s for s in sites if base_loaded_from(s.get("base_src"), base_field)]
    res: dict = {"offset": offset, "dir": "write" if store else "read", "width": width,
                 "candidates": len(cands), "sites": sites, "hidden": hidden,
                 "limits": FIELD_LIMITS}
    if base_field is not None:
        res["base_field"] = base_field
    if offset == 0:
        res["note"] = OFFSET0_NOTE
    if built:
        bstats: dict = {}
        bs = register_built_accesses(ix, offset, store, built_budget, bstats)
        res["built_progress"] = bstats
        if width:
            bs = [b for b in bs if b["width"] == width]
        if want_fn is not None:
            bs = [b for b in bs if b["function"] == want_fn]
        res["built"] = bs
    if summary:
        counts: dict = {}
        for s_ in sites:
            counts[s_.get("function")] = counts.get(s_.get("function"), 0) + 1
        res["summary"] = [{"function": f, "sites": n}
                          for f, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0] or 0))]
    if via_slot is not None and store:
        vs = ix.vcalls(via_slot, all_conf=all_conf)
        if want_fn is not None:
            vs = [s for s in vs if s["function"] == want_fn]
        for s in vs:
            s["obj_source"] = ix.obj_source(s["function"], s["vptr_ldr"], s["obj_reg"])
            s["arg1"] = ix.obj_source(s["function"], s["blx"], 1)
        if value is not None:
            vs = [s for s in vs if s["arg1"] == f"0x{value:X}"]
        res["via_slot"] = {"offset": via_slot, "sites": vs}
    return res


def decode_plain(ix: "Index", start: int, end: int):
    """``decode`` without Capstone detail (boundaries and text only; fast)."""
    md = getattr(ix, "_md_plain", None)
    if md is None:
        md = ix._md_plain = _cs(detail=False)
    d = ix.t["DATA"]
    j = bisect.bisect_right(d.cols[1], start)
    pos = start
    while pos < end:
        stop = end
        nxt = None
        if j < d.rows and d.cols[0][j] < end:
            nxt = (max(d.cols[0][j], pos), d.cols[1][j])
            stop = nxt[0]
        last = pos
        for ins in md.disasm(ix.data[pos - ix.base:stop - ix.base], pos):
            yield ins
            last = ins.address + ins.size
        if nxt is None or last < nxt[0]:
            return
        pos = nxt[1]
        j += 1


def cmd_find(ix: Index, pattern: str, limit: int = 40) -> dict:
    """Strings matching ``pattern`` and their references (MOVW/MOVT, LDR literal, pointer
    words; ADR is found per function by ``strings``)."""
    from tools.research.cp_image_index import Image
    img = Image(ix.data, ix.base)
    hits = img.strings(pattern)
    out = []
    for va, text in hits[:limit]:
        r = ix.refs(va, code=False)
        out.append({"addr": va, "string": text[:STR_SHOW], "refs": {
            "movw_movt": [{"site": m["site"], "function": m["function"]} for m in r["movw_movt"]],
            "ldr_literal": [{"site": x["site"], "function": x["function"]} for x in r["ldr_literal"]],
            "words": [w["addr"] for w in r["words"]]}})
    return {"pattern": pattern, "total": len(hits), "shown": len(out), "strings": out}


def cmd_mmio_census(ix: Index, prefix: str | None, pages: bool) -> dict:
    """MMIO constants (0xF0000000..0xF3FFFFFF or ``prefix``) referenced by Thumb code."""
    from tools.research import cp_image_index as cpi
    img = cpi.Image(ix.data, ix.base)
    lo, hi = cpi.MMIO_LO, cpi.MMIO_HI
    if prefix:
        digits = len(prefix.lower().removeprefix("0x"))
        lo = int(prefix, 16) << (32 - 4 * digits)
        hi = lo | ((1 << (32 - 4 * digits)) - 1)
    groups: dict[int, list] = {}
    for v, rs in img.by_value().items():
        if lo <= v <= hi:
            rs = [r for r in rs if r.mode == "thumb"]
            if rs:
                groups.setdefault(v >> 12 << 12 if pages else v, []).extend(rs)
    rows = []
    for k in sorted(groups):
        rs = sorted(groups[k])
        fns = {ix._fn(r.addr) for r in rs}
        rows.append({"key": k, "refs": len(rs), "functions": len(fns),
                     "sites": [] if pages else [{"site": r.addr, "kind": r.kind,
                                                 "function": ix._fn(r.addr)} for r in rs]})
    return {"lo": lo, "hi": hi, "pages": pages, "rows": rows}


# ---- text output -------------------------------------------------------------

def _h(v) -> str:
    return "-" if v is None else f"0x{v:X}"


# Ledger names (docs/map/annotations, `annotations export cp`) shown next to addresses in
# who/tree/check/chain. Set by main() when the image is the ledger's image; None = off.
_LEDGER_NAME = None


def _nm(v) -> str:
    """``_h`` plus the ledger name of the address, ``0x1F8884 <DevPanelCmdOutv::execute>``."""
    name = _LEDGER_NAME(v) if _LEDGER_NAME is not None and v is not None else None
    return _h(v) + (f" <{name}>" if name else "")


def ledger_name_lookup(image: Path):
    """addr -> ledger name for the ledger program whose image is ``image``, else None."""
    from tools.research import annotations
    try:
        resolved = Path(image).resolve()
        for ledger in annotations.ledger_programs(PROJECT_ROOT):
            data = annotations.load_ledger(annotations.ledger_path(PROJECT_ROOT, ledger))
            for qname, pdata in annotations.programs_in(data, ledger):
                if (PROJECT_ROOT / pdata.get("image", "")).resolve() == resolved:
                    return annotations.name_lookup(qname, PROJECT_ROOT)
    except (OSError, ValueError):
        return None
    return None


def _conf(rec: dict) -> str:
    c = rec.get("conf")
    out = "" if c in (None, "decoded") else f" [{c}]"
    k = rec.get("capstone")
    if k == "unchecked":
        out += " [capstone: unchecked, entry far]"
    elif k not in (None, "boundary", "entry"):
        out += f" [capstone: {k}]"
    return out


def _fmt_refs(refs: dict, lines: list[str], indent: str = "  ") -> None:
    calls = refs["calls"]
    direct = [c for c in calls if c["kind"] in ("bl", "blx", "a32-bl", "a32-blx")]
    tails = [c for c in calls if c["kind"] == "b.w"]
    lines.append(f"{indent}direct calls: {len(direct)}")
    for c in direct:
        lines.append(f"{indent}  {_h(c['site'])} {c['kind']:<8} in fn {_nm(c['function'])}{_conf(c)}")
    lines.append(f"{indent}b.w (tail call or long jump): {len(tails)}")
    for c in tails:
        lines.append(f"{indent}  {_h(c['site'])} b.w      in fn {_nm(c['function'])}{_conf(c)}")
    cases = [c for c in calls if c["kind"] in ("tbb-case", "tbh-case")]
    if cases:
        lines.append(f"{indent}switch cases (TBB/TBH table targets): {len(cases)}")
        for c in cases:
            lines.append(f"{indent}  {_h(c['site'])} {c['kind']:<8} in fn {_nm(c['function'])}"
                         f"{_conf(c)}  (`switch {_h(c['site'])}` for the case numbers)")
    lines.append(f"{indent}movw/movt: {len(refs['movw_movt'])}")
    for m in refs["movw_movt"]:
        lines.append(f"{indent}  {_h(m['site'])} r{m['rd']} = {_h(m['value'])} "
                     f"in fn {_nm(m['function'])}{_conf(m)}")
    lines.append(f"{indent}ldr literal: {len(refs['ldr_literal'])}")
    for ld in refs["ldr_literal"]:
        lines.append(f"{indent}  {_h(ld['site'])} r{ld['rt']} <- [{_h(ld['literal'])}] "
                     f"in fn {_nm(ld['function'])}{_conf(ld)}")
    lines.append(f"{indent}pointer words: {len(refs['words'])}")
    for w in refs["words"]:
        vt = w.get("vtable")
        note = f" (in a {w['in_data']})" if w.get("in_data") else ""
        if vt:
            name = vt["class"] or "(no RTTI: may be instruction bytes)"
            lines.append(f"{indent}  {_h(w['addr'])} = {_h(w['value'])}  vtable {_h(vt['base'])} "
                         f"slot {vt['slot']} (+0x{vt['slot_offset']:X}) {name}{note}")
        else:
            t = w.get("table")
            tab = (f"  code-pointer table {_h(t['base'])} slot {t['slot']} of {t['count']} "
                   f"(+0x{4 * t['slot']:X}; not a vtable)") if t else ""
            lines.append(f"{indent}  {_h(w['addr'])} = {_h(w['value'])}{note}{tab}")
    hid = refs.get("hidden", {})
    if any(hid.values()):
        lines.append(f"{indent}hidden (not on a decoded instruction boundary, or failed the Capstone check; --all lists "
                     "them): " + ", ".join(f"{k} {v}" for k, v in hid.items() if v))
    if not any(refs[k] for k in ("calls", "movw_movt", "words", "ldr_literal")):
        lines.append(f"{indent}no direct, tail, constant or table reference found "
                     "(register-indirect calls other than the vcall form are not indexed)")


def _fmt_fn(fn: dict) -> str:
    far = " (far: entry may be wrong)" if fn.get("far") else ""
    s = (f"function entry {_nm(fn['entry'])} +0x{fn['distance']:X} "
         f"[{', '.join(flag_names(fn['flags']))}]{far}")
    if "after_pool" in fn:
        s += (f"\n  note: a literal pool ends at {_h(fn['after_pool'])} between the entry and the "
              "address; if that pool ends the function, the address belongs to a function "
              f"without prologue starting at or after {_h(fn['after_pool'])}")
    return s


def format_result(cmd: str, res: dict) -> str:
    lines: list[str] = []
    if "multi" in res:
        return "\n".join(format_result(cmd, r) for r in res["multi"])
    if cmd == "chain":
        for block in res["chains"]:
            lines.append(f"=== chain {_nm(block['query'])}")
            lines.append(format_result("check", {"checks": [block["check"]]}))
            lines.append(format_result("tree", block["tree"]))
            for d in block.get("disasm", []):
                lines.append(f"  {_h(d['addr'])}  {d['text']}")
        lines.append("tip: `switch ADDR` decodes the TBB/TBH case-to-target tables of a function (F-181)")
        return "\n".join(lines)
    if "outside_image" in res:
        o = res["outside_image"]
        return (f"{cmd} {_nm(res['query'])}: outside the image ({_h(o['lo'])}..{_h(o['hi'])}), "
                f"no static answer.\n  {res['hint']}")
    if cmd == "who":
        lines.append(f"who {_nm(res['query'])}")
        if res.get("in_data"):
            d = res["in_data"]
            lines.append(f"  WARNING: the address lies in a {d['kind']} "
                         f"{_h(d['start'])}..{_h(d['end'])}, not in code")
        fn = res.get("function")
        if fn:
            lines.append("  " + _fmt_fn(fn))
            b = res["boundary"]
            if b["status"] == "mid-instruction":
                lines.append(f"  WARNING: {_h(res['query'] & ~1)} is mid-instruction; the "
                             f"instruction starts at {_h(b['insn'])} ({b['text']})")
            elif b["status"] in ("undecodable", "unchecked"):
                lines.append(f"  note: instruction boundary {b['status']}")
        elif "function" in res:
            lines.append("  no function-entry candidate before the address")
        lines.append(f"  references to {_nm(fn['entry'] if fn else res['query'])}:")
        _fmt_refs(res["refs"], lines, "    ")
        if "refs_to_query" in res:
            lines.append(f"  references to the interior address {_h(res['query'] & ~1)}:")
            _fmt_refs(res["refs_to_query"], lines, "    ")
        if fn:
            lines.append(f"  tip: `switch {_h(fn['entry'])}` decodes the TBB/TBH case-to-target tables of this "
                         "function (do not decode them by hand, F-181)")
    elif cmd == "tree":
        b = res.get("boundary")
        lines.append(f"tree {_nm(res['query'])} -> fn {_nm(res['root'])} depth {res['depth']}"
                     + (f" (query is mid-instruction at {_h(b['insn'])})"
                        if b and b["status"] == "mid-instruction" else ""))

        def emit(node: dict, ind: str) -> None:
            for c in node["callers"]:
                if c["kind"] == "vtable":
                    lines.append(f"{ind}<- vtable {_h(c['vtable'])} slot {c['slot']} "
                                 f"{c['class'] or '(no RTTI)'} [word {_h(c['site'])}]")
                elif c["kind"] in ("word", "movw/movt", "ldr-literal"):
                    lines.append(f"{ind}<- {c['kind']} {_h(c['site'])}"
                                 + (f" in fn {_nm(c['function'])}" if c.get("function") else ""))
                else:
                    tag = "tail " if c["kind"] == "b.w" else ""
                    seen = " (seen)" if c.get("seen") else ""
                    lines.append(f"{ind}<- fn {_nm(c['function'])} ({tag}{c['kind']} at "
                                 f"{_h(c['site'])}){_conf(c)}{seen}")
                    if "node" in c:
                        emit(c["node"], ind + "   ")
        lines.append(f"fn {_nm(res['root'])} [{', '.join(res['tree']['flags'])}]")
        emit(res["tree"], "  ")
    elif cmd == "vtable":
        vt = res["vtable"]
        lines.append(f"vtable {_h(vt['base'])} ({vt['count']} slots) class "
                     f"{vt['class'] or '(no RTTI)'} rtti {vt['rtti'] or '-'} "
                     f"typeinfo {_h(vt['typeinfo'])}")
        for s in res["slots"]:
            other = [f for f in s.get("entry", ()) if f != "vtable-slot"]
            ent = (", ".join(other) if other else
                   "no function record: vtable slot only, no call or prologue (F-038)")
            lines.append(f"  [{s['slot']:3}] +0x{s['offset']:03X} {_h(s['addr'])}: "
                         f"{_h(s['raw'])} -> {_h(s['target'])}  ({ent})")
            for t in s.get("insns", ()):
                lines.append(f"        {t}")
        mb = res["materialized_by"]
        lines.append("  materialized by (constructors):")
        for m in mb["movw_movt"]:
            lines.append(f"    movw/movt {_h(m['site'])} r{m['rd']} = {_h(m['value'])} "
                         f"in fn {_nm(m['function'])}")
        for ld in mb["ldr_literal"]:
            lines.append(f"    ldr literal {_h(ld['site'])} r{ld['rt']} in fn {_nm(ld['function'])}")
        for w in mb["words"]:
            lines.append(f"    word {_h(w['addr'])}")
    elif cmd in ("writes", "reads"):
        lines.append(f"{cmd} at +0x{res['offset']:X}"
                     + (f" width {res['width']}" if res["width"] else "")
                     + f": {len(res['sites'])} site(s) ({res['candidates']} index rows; "
                     f"hidden {', '.join(f'{k} {v}' for k, v in res['hidden'].items() if v) or '-'})")
        if "base_field" in res:
            lines.append(f"  only bases loaded from [rX,#0x{res['base_field']:X}]")
        if res.get("note"):
            lines.append("  note: " + res["note"])
        if "summary" in res:
            for row in res["summary"]:
                lines.append(f"  fn {_h(row['function'])}  {row['sites']} site(s)")
        for s in ([] if "summary" in res else res["sites"]):
            extra = ""
            if "base_src" in s:
                extra = f"  base r{s['rn']}={s['base_src']}"
                if cmd == "writes":
                    extra += f"  val r{s['rt']}={s['value_src']}"
            lines.append(f"  {_h(s['site'])}  fn {_h(s.get('function'))}  "
                         f"{s['insn'] or s['family'] + ' (' + s['conf'] + ')'}{extra}")
        if "built" in res:
            bp = res.get("built_progress", {})
            if bp.get("truncated"):
                lines.append(f"  WARNING: --built stopped at its time budget after {bp['done']} of "
                             f"{bp['total']} candidates; the list is partial (raise --budget, "
                             "0 = unlimited, or narrow with --in/--width)")
            lines.append(f"  register-built [I] ({len(res['built'])}; add/movw within "
                         f"{BUILT_WINDOW} insns, leads only):")
            for b in res["built"]:
                lines.append(f"  {_h(b['site'])}  fn {_h(b['function'])}  {b['kind']} built at "
                             f"{_h(b['built_at'])}  {b['insn']}")
        vs = res.get("via_slot")
        if vs is not None:
            lines.append(f"  via vtable slot +0x{vs['offset']:X} (setter calls): {len(vs['sites'])}")
            for s in vs["sites"]:
                lines.append(f"  {_h(s['blx'])}  fn {_h(s['function'])}  blx r{s['fn_reg']}  "
                             f"obj r{s['obj_reg']}={s['obj_source']}  r1={s['arg1']}")
        lines.append("  limits: " + res["limits"])
    elif cmd == "vcalls":
        lines.append(f"vcalls through slot offset 0x{res['offset']:X}: {len(res['sites'])} "
                     f"site(s) shown of {res['total_sites']} decoded")
        for c in res.get("classes", []):
            lines.append(f"  class {c['class']} vtable {_h(c['base'])} slot impl {_h(c['impl'])} "
                         f"materialized in "
                         f"{', '.join(_h(f) for f in c['materializing_functions']) or '-'}")
        lines.append("  object pointer source: " + (", ".join(
            f"{k} {v}" for k, v in sorted(res["by_obj_kind"].items(), key=lambda x: -x[1]))
            or "-"))
        lines.append(f"  functions: {len(res['by_function'])} (sites per function, most first)")
        by_fn: dict = {}
        for s in res["sites"]:
            by_fn.setdefault(s["function"], []).append(s)
        for fn, cnt in res["by_function"]:
            lines.append(f"  fn {_h(fn)}: {cnt}")
            for s in by_fn[fn]:
                marks = [m for m, k in (("*class-local", "materializes_class"),
                                        ("*object-from-class-ctor", "object_constructed_by_class_fn"),
                                        ("*this-of-class-method", "this_of_class_method"))
                         if s.get(k)]
                lines.append(f"    blx {_h(s['blx'])} obj r{s['obj_reg']} = {s['obj_source']}"
                             f" r1 = {s.get('arg1', '?')}{_conf(s)}{' ' + ' '.join(marks) if marks else ''}")
        lines.append("  limits: " + res["limits"])
    elif cmd == "switch":
        for t in res["tables"]:
            lines.append(f"{t['kind']} [pc, r{t['rm']}] at {_h(t['insn'])}: table {_h(t['table'])} "
                         f"(instruction + 4), {t['count'] if t['count'] is not None else '?'} "
                         f"cases ({t['count_source'] or '-'})"
                         + (f", default {_h(t['default'])}" if t.get("default") else ""))
            if t.get("error"):
                lines.append(f"  {t['error']}")
            if res.get("case") is not None:
                for c in t["cases"]:
                    if c["case"] == res["case"]:
                        lines.append(f"  case 0x{c['case']:X} ({c['case']}): {_h(c['target'])}")
                continue
            by_t: dict = {}
            for c in t["cases"]:
                by_t.setdefault(c["target"], []).append(c["case"])
            for tgt, ks in sorted(by_t.items(), key=lambda kv: kv[1][0]):
                lines.append(f"  {_h(tgt)}: case{'s' if len(ks) > 1 else ''} {case_ranges(ks)}")
    elif cmd == "strings":
        fn = res.get("function")
        lines.append(f"strings of fn {_h(res['entry'])} (to {_h(res['end'])}, "
                     f"{res['instructions']} instructions decoded to {_h(res['decoded_to'])})")
        if fn and fn["distance"]:
            lines.append("  " + _fmt_fn(fn))
        for r in res["strings"]:
            via = f" via *{_h(r['via_pointer'])}" if "via_pointer" in r else ""
            lit = f" [{_h(r['literal'])}]" if "literal" in r else ""
            text = r["string"] if len(r["string"]) <= STR_SHOW else r["string"][:STR_SHOW] + "..."
            lines.append(f"  {_h(r['site'])} {r['kind']:<11}{lit} {_h(r['addr'])}{via} {text!r}")
        if not res["strings"]:
            lines.append("  no string references (LDR literal, MOVW/MOVT, ADR) in the decoded range")
    elif cmd == "check":
        for r in res["checks"]:
            q = f"{_nm(r['query'])}" + (" (Thumb bit stripped)" if r["thumb_bit"] else "")
            st = r["status"]
            if st == "function-entry":
                d = f"function entry [{', '.join(r['flags']) or '-'}]" + \
                    (" (weak: no decoded call, prologue or RTTI slot)" if r["weak"] else "")
            elif st == "instruction-start":
                d = (f"instruction start ({r['boundary']['text']}) in fn "
                     f"{_nm(r['function']['entry'])} +0x{r['function']['distance']:X}")
            elif st == "mid-instruction":
                b = r["boundary"]
                d = (f"MID-INSTRUCTION: inside {_h(b['insn'])} ({b['text']}) in fn "
                     f"{_nm(r['function']['entry'])}")
            elif st == "in-data":
                d = (f"in a {r['data']['kind']} {_h(r['data']['start'])}..{_h(r['data']['end'])}, "
                     "not code")
            elif st == "outside-image":
                d = "outside the image (RAM or MMIO; a6700_ram reads RAM at a rung)"
            else:
                d = f"{st}" + (f" from fn {_nm(r['function']['entry'])}" if r.get("function") else "")
            lines.append(f"{q}: {d}")
    elif cmd == "mmio":
        lines.append(f"mmio {_h(res['value'])} ({'table of unit bases' if res['table'] else 'base'}"
                     f"): {res['sites']} materializing site(s), {len(res['offsets'])} offset(s)")
        for o in res["offsets"]:
            def _ls(xs):
                return ", ".join(f"{_h(x['site'])}/{x['size']}" for x in xs[:6]) + \
                    (f" +{len(xs) - 6}" if len(xs) > 6 else "")
            lines.append(f"  +0x{o['offset'] & 0xFFFFFFFF:03X}  R {len(o['reads']):3} "
                         f"{_ls(o['reads']):<40} W {len(o['writes']):3} {_ls(o['writes'])}")
        for a in res["indexed"]:
            lines.append(f"  indexed {a['dir']:<5} {_h(a['site'])} {a['text']} in fn "
                         f"{_h(a['function'])}")
        for g in res["passed_as_argument"]:
            lines.append(f"  passed as r{g['reg']} ({g['held']}+0x{g['delta']:X}) to fn "
                         f"{_h(g['fn'])} at {_h(g['site'])}")
        if res["sites_without_access"]:
            lines.append("  sites with no decoded access: " +
                         ", ".join(_h(x) for x in res["sites_without_access"][:20]))
        lines.append("  limits: " + res["limits"])
    elif cmd == "find":
        lines.append(f"find {res['pattern']!r}: {res['total']} string(s), {res['shown']} shown")
        for s_ in res["strings"]:
            r = s_["refs"]
            lines.append(f"  {_h(s_['addr'])} {s_['string']!r}")
            for m in r["movw_movt"]:
                lines.append(f"    movw/movt {_h(m['site'])} in fn {_h(m['function'])}")
            for m in r["ldr_literal"]:
                lines.append(f"    ldr literal {_h(m['site'])} in fn {_h(m['function'])}")
            for w in r["words"]:
                lines.append(f"    pointer word {_h(w)}")
        lines.append("  (ADR references are per function: `strings <fn>`)")
    elif cmd == "census":
        for r in res["rows"]:
            label = f"page {_h(r['key'])}" if res["pages"] else _h(r["key"])
            lines.append(f"{label}: {r['refs']} refs, {r['functions']} functions")
            for x in r["sites"]:
                lines.append(f"  {_h(x['site'])} {x['kind']:<9} in fn {_h(x['function'])}")
    elif cmd == "build":
        lines.append(json.dumps(res, indent=1))
    return "\n".join(lines)


# ---- CLI ---------------------------------------------------------------------

def _multi(cmd: str, addrs: Sequence[int], fn) -> dict:
    """F-195: one call for several addresses; a single address keeps the old result shape."""
    if len(addrs) == 1:
        return fn(addrs[0])
    return {"multi": [fn(a) for a in addrs]}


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
    ap.add_argument("--no-ledger-names", action="store_true",
                    help="who/tree/check/chain: do not print annotation-ledger names next to addresses")
    ap.add_argument("--all", dest="all_conf", action="store_true",
                    help="also list records whose site is not a decoded instruction boundary")
    # F-042: the same flags are accepted after the subcommand; SUPPRESS keeps a global value.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    common.add_argument("--all", dest="all_conf", action="store_true", default=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("who", parents=[common],
                       help="callers and references of the function containing ADDR")
    p.add_argument("addr", type=_int, nargs="+", help="one or more addresses (F-195)")
    p.add_argument("--data", action="store_true", help="exact value, no function snapping")
    p = sub.add_parser("tree", parents=[common], help="walk callers upward")
    p.add_argument("addr", type=_int)
    p.add_argument("--depth", type=int, default=3)
    p = sub.add_parser("vtable", parents=[common],
                       help="slots, class and constructors of a vtable candidate")
    p.add_argument("addr", type=_int)
    p.add_argument("--disasm", type=int, default=0, metavar="N",
                   help="first N instructions of each slot target")
    for name, hlp in (("writes", "direct stores into a field at byte offset OFF (F-027)"),
                      ("reads", "direct loads from a field at byte offset OFF")):
        p = sub.add_parser(name, parents=[common], help=hlp)
        p.add_argument("--offset", type=_int, required=True)
        p.add_argument("--width", type=int, choices=(1, 2, 4), help="access width in bytes")
        p.add_argument("--in", dest="in_fn", type=_int, metavar="FUNC",
                       help="only sites in the function containing FUNC")
        p.add_argument("--base-from", action="store_true",
                       help="how the base (and stored value) register was loaded, within the "
                            "basic block: [rX+0xK], constant, arg rN or rN (live in)")
        p.add_argument("--base-field", type=_int, metavar="N",
                       help="only sites whose base register was loaded from [rX,#N] (F-095)")
        p.add_argument("--summary", action="store_true",
                       help="site counts per function instead of the site list")
        p.add_argument("--budget", type=float, default=BUILT_BUDGET, metavar="SECONDS",
                       help="time limit of the --built pass, 0 = unlimited (default 120)")
        p.add_argument("--no-built", action="store_true",
                       help="skip the register-built pass that is on by default when "
                            "a6700-xref is built (F-198)")
        p.add_argument("--built", action="store_true",
                       help="also list accesses whose offset is built in registers: add rD,rN,#K "
                            "then [rD,#OFF-K], or movw rX,#OFF then [rB,rX] (F-172, [I] leads)")
        if name == "writes":
            p.add_argument("--value", type=_int,
                           help="only stores (and setter calls) whose value is this constant")
            p.add_argument("--via-slot", type=_int, metavar="SLOT_OFF",
                           help="also list virtual setter calls through this vtable slot "
                                "offset, with their r1 argument")
    p = sub.add_parser("vcalls", parents=[common],
                       help="ldr rV,[rObj]; ldr rF,[rV,#off]; blx rF sites")
    p.add_argument("--offset", type=_int, required=True)
    p.add_argument("--class", dest="cls", help="substring of the RTTI or demangled class name")
    p.add_argument("--local", action="store_true",
                   help="with --class: only sites in functions that materialize the vtable")
    p.add_argument("--narrow", action="store_true",
                   help="with --class: only sites whose object is statically of the class "
                        "(returned by a materializing function, or `this` of a class method)")
    p.add_argument("--in-function", type=_int, help="only sites in the function containing ADDR")
    p.add_argument("--arg1", type=_int, help="only sites whose r1 at the blx is this constant (tag)")
    p.add_argument("--obj", help="object source: a kind (this/arg0, argument, global, "
                                 "call-result, other) or a substring such as 0x1A79BE0 or +0x1C]")
    p = sub.add_parser("switch", parents=[common],
                       help="TBB/TBH jump table at ADDR (or every table in its function)")
    p.add_argument("addr", type=_int)
    p.add_argument("--count", type=_int, help="case count when no cmp precedes the table")
    p.add_argument("--case", type=_int, help="print only this case index")
    p = sub.add_parser("strings", parents=[common],
                       help="strings referenced by the function containing ADDR")
    p.add_argument("addr", type=_int, nargs="+", help="one or more addresses (F-195)")
    p = sub.add_parser("chain", parents=[common],
                       help="per address: check line, caller tree with vtable slots, optional disasm (F-097)")
    p.add_argument("addrs", type=_int, nargs="+")
    p.add_argument("--depth", type=int, default=5)
    p.add_argument("--disasm", type=int, default=0, metavar="K",
                   help="first K instructions from each address")
    p = sub.add_parser("check", parents=[common],
                       help="function entry / instruction start / mid-instruction per address")
    p.add_argument("addrs", type=_int, nargs="+")
    p = sub.add_parser("mmio", parents=[common],
                       help="offsets read and written through a base (or a table of bases)")
    p.add_argument("value", type=_int, nargs="?")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--table", dest="table", action="store_true", default=None,
                   help="VALUE is a table of unit bases (default when VALUE is in the image)")
    g.add_argument("--direct", dest="table", action="store_false",
                   help="VALUE is the base itself (default when VALUE is outside the image)")
    p.add_argument("--census", action="store_true",
                   help="list MMIO constants referenced by code (cp_image_index mmio)")
    p.add_argument("--prefix", help="with --census: hex prefix such as 0xF541")
    p.add_argument("--pages", action="store_true", help="with --census: counts per 4 KiB page")
    p = sub.add_parser("find", parents=[common],
                       help="strings matching a regex and their references")
    p.add_argument("pattern")
    p.add_argument("--limit", type=int, default=40)
    sub.add_parser("build", parents=[common], help="(re)build the index and report timings")
    args = ap.parse_args(argv)
    if args.cmd != "build":
        # F-108: check/chain/disasm decode with capstone; fail with one line, not a traceback.
        try:
            import capstone  # noqa: F401
        except ImportError:
            print("a6700_refs: capstone is not importable by this Python; run it with the "
                  "repository venv (venv/Scripts/python.exe or venv/bin/python)", file=sys.stderr)
            return 2
    try:
        image, base = resolve_image(args.image, args.base)
        global _LEDGER_NAME
        if not args.no_ledger_names and args.cmd in ("who", "tree", "check", "chain"):
            _LEDGER_NAME = ledger_name_lookup(image)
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
                res = _multi("who", args.addr, lambda a: cmd_who(
                    ix, a, data=args.data, all_conf=args.all_conf))
            elif args.cmd == "tree":
                res = cmd_tree(ix, args.addr, args.depth, all_conf=args.all_conf)
            elif args.cmd == "vtable":
                res = cmd_vtable(ix, args.addr, args.disasm)
            elif args.cmd in ("writes", "reads"):
                res = cmd_fields(ix, args.offset, store=args.cmd == "writes", width=args.width,
                                 in_function=args.in_fn,
                                 base_from=args.base_from or args.json,   # F-212
                                 value=getattr(args, "value", None),
                                 via_slot=getattr(args, "via_slot", None),
                                 all_conf=args.all_conf, base_field=args.base_field,
                                 summary=args.summary,
                                 built=args.built or (xref_binary() is not None and not args.no_built),
                                 built_budget=args.budget)
            elif args.cmd == "chain":
                res = cmd_chain(ix, args.addrs, args.depth, args.disasm, all_conf=args.all_conf)
            elif args.cmd == "switch":
                res = cmd_switch(ix, args.addr, args.count, args.case)
            elif args.cmd == "strings":
                res = _multi("strings", args.addr, lambda a: cmd_strings(ix, a))
            elif args.cmd == "check":
                res = cmd_check(ix, args.addrs)
            elif args.cmd == "find":
                res = cmd_find(ix, args.pattern, args.limit)
            elif args.cmd == "mmio":
                if args.census:
                    res = cmd_mmio_census(ix, args.prefix, args.pages)
                    args.cmd = "census"
                elif args.value is None:
                    raise RefsError("mmio needs VALUE, or --census")
                else:
                    res = cmd_mmio(ix, args.value, args.table)
            else:
                res = cmd_vcalls(ix, args.offset, args.cls, args.local,
                                 in_function=args.in_function, obj=args.obj,
                                 narrow=args.narrow, all_conf=args.all_conf, arg1=args.arg1)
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
