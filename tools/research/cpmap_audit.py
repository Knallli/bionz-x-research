#!/usr/bin/env python3
"""Brute-force recall audit of the CP static census (``cpapp-b.bin``), independent of function extents.

The census (:mod:`cpmap_scan`) walks Ghidra function extents and the synthetic functions of the
off-function sweep. This audit never uses a function boundary. It looks for every *code construction of
a device-space address followed by a dereference* in a short straight-line window, in both ARM and
Thumb-2, over **all** bytes of the image:

* seeds (cheap raw-encoding scans): ``movt rd,#hi`` with ``hi >= 0xF000``; ``ldr rd,[pc,#]`` whose literal
  word is a device address; ``mov``/``mvn``/``orr``/``add`` ... with a modified immediate >= ``0xF0000000``;
  ``lsl rd,rm,#n`` with ``n >= 20`` (``movs rd,#0xF5`` + ``lsls rd,rd,#24``);
* each seed is decoded forward from several start offsets so that the seed is a decoded instruction
  boundary (Thumb-2 has no random access), a small independent constant propagator (``movw``/``movt``/
  ``mov``/``mvn``/literal loads/``add``/``sub``/``orr``/``eor``/``and``/``bic``/``rsb``/shifts, ``mov`` with a
  shifted register, ``ldr`` from the image) runs over at most ``WINDOW`` instructions and every memory
  operand whose base resolves into ``0xF0000000..0xFFFFFFFF`` is reported (a site);
* sites are compared with the census ledger (``access-sites.jsonl``) and with the Ghidra and sweep extents
  and classified by cause.

A site found here is a *static candidate*: the window can start in data. ``clean`` marks windows whose
neighbourhood decodes without an invalid or rejected instruction (the spot checks use it).

    python -m tools.research.cpmap_audit find artifacts/a6700-boot/cp-fw/cpapp-b.bin --out artifacts/analysis/cpmap/audit
    python -m tools.research.cpmap_audit compare --out artifacts/analysis/cpmap/audit
"""
from __future__ import annotations

from array import array
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
import json
import os
import random
from pathlib import Path
import struct

from capstone import CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB, Cs
from capstone import arm as A

try:
    from tools.research import cpmap_ghidra as ghidra
    from tools.research import cpmap_scan as scan
    from tools.research import cpmap_sweep as sweep
except ImportError:  # pragma: no cover
    import cpmap_ghidra as ghidra  # type: ignore
    import cpmap_scan as scan  # type: ignore
    import cpmap_sweep as sweep  # type: ignore

IMAGE_BASE = scan.IMAGE_BASE
MASK = 0xFFFFFFFF
DEV_LO = 0xF0000000
WINDOW = 48
BACK_THUMB = 16  # start offsets tried before a seed (2-byte steps)
BACK_ARM = 8     # (4-byte steps)

_MEM_LOAD = {A.ARM_INS_LDR, A.ARM_INS_LDRB, A.ARM_INS_LDRH, A.ARM_INS_LDRSB, A.ARM_INS_LDRSH, A.ARM_INS_LDREX,
             A.ARM_INS_LDRD, A.ARM_INS_LDM, A.ARM_INS_LDMDB, A.ARM_INS_LDMDA, A.ARM_INS_LDMIB,
             A.ARM_INS_LDREXB, A.ARM_INS_LDREXH, A.ARM_INS_LDRT, A.ARM_INS_LDRBT}
_DP2 = scan._DP2
_STOP_IDS = {A.ARM_INS_BX, A.ARM_INS_BXJ, A.ARM_INS_TBB, A.ARM_INS_TBH}
_REJECT = {A.ARM_INS_UDF, A.ARM_INS_BKPT, A.ARM_INS_CDP, A.ARM_INS_CDP2, A.ARM_INS_SWP, A.ARM_INS_SWPB,
           A.ARM_INS_HVC, A.ARM_INS_SMC}


# --------------------------------------------------------------------------- seeds


def _thumb_expand(i: int, imm3: int, imm8: int) -> int:
    """Thumb-2 modified immediate."""
    top = (i << 3) | imm3
    if top < 4:
        return [imm8, imm8 << 16 | imm8, (imm8 << 24) | (imm8 << 8), imm8 * 0x01010101][top] & MASK
    val = 0x80 | (imm8 & 0x7F)
    rot = (top << 1) | (imm8 >> 7)
    return ((val >> rot) | (val << (32 - rot))) & MASK


def _arm_expand(word: int) -> int:
    imm8, rot = word & 0xFF, (word >> 8) & 0xF
    r = rot * 2
    return ((imm8 >> r) | (imm8 << (32 - r))) & MASK if r else imm8


def find_seeds(data: bytes, base: int = IMAGE_BASE) -> dict[tuple[int, str], set[str]]:
    """``{(offset, mode): {seed kinds}}`` from raw-encoding scans of the whole image."""
    n = len(data)
    out: dict[tuple[int, str], set[str]] = defaultdict(set)
    hws = array("H")
    hws.frombytes(data[: n & ~1])
    words = array("I")
    words.frombytes(data[: n & ~3])

    def lit_is_dev(target_off: int) -> bool:
        return 0 <= target_off <= n - 4 and struct.unpack_from("<I", data, target_off)[0] >= DEV_LO

    # ---- Thumb: every halfword offset
    for k in range(len(hws) - 1):
        hw = hws[k]
        off = k * 2
        top = hw >> 11
        if top == 9:  # ldr rt,[pc,#imm8*4]
            t = ((base + off + 4) & ~3) + ((hw & 0xFF) << 2) - base
            if lit_is_dev(t):
                out[(off, "thumb")].add("literal")
            continue
        if top == 0 and ((hw >> 6) & 31) >= 20:  # lsls rd,rm,#n>=20 after movs rm,#imm8
            if k and hws[k - 1] >> 11 == 4 and (hws[k - 1] >> 8) & 7 == (hw >> 3) & 7                     and (((hws[k - 1] & 0xFF) << ((hw >> 6) & 31)) & MASK) >= DEV_LO:
                out[(off, "thumb")].add("shift")
            continue
        if top < 0x1D:
            continue
        hw2 = hws[k + 1]
        if hw & 0xFBF0 == 0xF2C0 and hw & 0xF == 0xF:
            out[(off, "thumb")].add("movt")
        elif hw & 0xFF7F == 0xF85F and hw2 >> 12 != 0xF:  # ldr.w rt,[pc,#+-imm12]
            t = ((base + off + 4) & ~3) + ((hw2 & 0xFFF) if hw & 0x80 else -(hw2 & 0xFFF)) - base
            if lit_is_dev(t):
                out[(off, "thumb")].add("literal")
        elif hw & 0xFA00 == 0xF000 and not hw2 & 0x8000 and (hw >> 5) & 0xF in (2, 3, 8)                 and (hw & 0xF != 0xF or (hw >> 5) & 0xF == 2 or (hw >> 5) & 0xF == 3):  # orr/mov/mvn/add imm
            val = _thumb_expand((hw >> 10) & 1, (hw2 >> 12) & 7, hw2 & 0xFF)
            if (hw >> 5) & 0xF == 3 and hw & 0xF == 0xF:  # mvn
                val = ~val & MASK
            if val >= DEV_LO:
                out[(off, "thumb")].add("modimm")

    # ---- ARM: every word offset
    for k in range(len(words)):
        w = words[k]
        off = k * 4
        if w >> 28 == 0xF:  # unconditional space: skip (blx imm, pld, ...)
            continue
        if w & 0x0FF00000 == 0x03400000 and (w >> 16) & 0xF == 0xF:
            out[(off, "arm")].add("movt")
        elif w & 0x0F7F0000 == 0x051F0000:
            t = base + off + 8 + ((w & 0xFFF) if w & 0x00800000 else -(w & 0xFFF)) - base
            if lit_is_dev(t):
                out[(off, "arm")].add("literal")
        elif w & 0x0E000000 == 0x02000000 and (w >> 21) & 0xF in (0xD, 0xF, 0xC, 0x4):
            val = _arm_expand(w)
            if (w >> 21) & 0xF == 0xF:  # mvn
                val = ~val & MASK
            if val >= DEV_LO:
                out[(off, "arm")].add("modimm")
        elif w & 0x0FEF0070 == 0x01A00000 and ((w >> 7) & 31) >= 20 and k:
            pw = words[k - 1]
            if pw & 0x0FFF0000 == 0x03A00000 and (pw >> 12) & 0xF == (w >> 12) & 0xF == w & 0xF                     and ((_arm_expand(pw) << ((w >> 7) & 31)) & MASK) >= DEV_LO:
                out[(off, "arm")].add("shift")
    return out


# --------------------------------------------------------------------------- window propagation


def _mk(mode: int) -> Cs:
    md = Cs(CS_ARCH_ARM, mode)
    md.detail = True
    return md


def _val_of(regs: dict, reg: int):
    return regs.get(reg)


def propagate(insns: list, data: bytes, mode: str, base: int = IMAGE_BASE):
    """Run the independent propagator over one decoded window. Returns ``[(site_va, address, kind, how)]``."""
    regs: dict[int, int] = {}
    how: dict[int, str] = {}
    found = []
    pcoff = (lambda a: a + 8) if mode == "arm" else (lambda a: (a + 4) & ~3)
    for ins in insns:
        iid = ins.id
        ops = ins.operands
        rops = [o.reg for o in ops if o.type == A.ARM_OP_REG]
        imms = [o.imm for o in ops if o.type == A.ARM_OP_IMM]
        mem = next((o for o in ops if o.type == A.ARM_OP_MEM), None)
        cond = ins.cc not in (A.ARM_CC_AL, A.ARM_CC_INVALID)
        dest = None
        newv = None
        nh = ""
        if mem is not None:
            m = mem.mem
            if m.base == A.ARM_REG_PC and m.index == 0:
                t = pcoff(ins.address) + m.disp
                if base <= t <= base + len(data) - 4 and iid == A.ARM_INS_LDR and rops:
                    dest, newv, nh = rops[0], struct.unpack_from("<I", data, t - base)[0], "literal"
            elif m.base in regs and (m.index == 0 or m.index in regs):
                off = m.disp
                bh = how.get(m.base, "")
                if m.index:
                    off = (regs[m.index] << (m.lshift or 0)) * (-1 if m.scale < 0 else 1)
                post = bool(getattr(ins, "post_index", False))
                addr = (regs[m.base] + (0 if post else off)) & MASK
                if addr >= DEV_LO and not (addr >= 0xFFFF0000 and False):
                    found.append((ins.address, addr, "R" if iid in _MEM_LOAD else "W", bh))
                if getattr(ins, "writeback", False):
                    step = off if not post else (imms[-1] if imms else 0)
                    regs[m.base] = (regs[m.base] + step) & MASK
                if iid in _MEM_LOAD and rops and iid != A.ARM_INS_LDM and not cond and \
                        base <= addr <= base + len(data) - 4 and iid == A.ARM_INS_LDR:
                    dest, newv, nh = rops[0], struct.unpack_from("<I", data, addr - base)[0], "table"
            elif m.base == A.ARM_REG_SP or m.base not in regs:
                pass
        elif iid in (A.ARM_INS_LDM, A.ARM_INS_STM, A.ARM_INS_LDMDB, A.ARM_INS_STMDB, A.ARM_INS_LDMDA,
                     A.ARM_INS_STMDA, A.ARM_INS_LDMIB, A.ARM_INS_STMIB) and rops and rops[0] in regs:
            n = len(rops) - 1
            b = regs[rops[0]]
            first = {A.ARM_INS_LDM: b, A.ARM_INS_STM: b, A.ARM_INS_LDMDB: b - 4 * n, A.ARM_INS_STMDB: b - 4 * n,
                     A.ARM_INS_LDMDA: b - 4 * (n - 1), A.ARM_INS_STMDA: b - 4 * (n - 1),
                     A.ARM_INS_LDMIB: b + 4, A.ARM_INS_STMIB: b + 4}[iid]
            for k in range(n):
                a = (first + 4 * k) & MASK
                if a >= DEV_LO:
                    found.append((ins.address, a, "R" if iid in _MEM_LOAD else "W", how.get(rops[0], "")))
        elif iid in (A.ARM_INS_MOV, A.ARM_INS_MOVS, A.ARM_INS_MOVW) and rops:
            if imms:
                dest, newv, nh = rops[0], imms[-1] & MASK, "imm"
            elif len(rops) == 2 and rops[1] in regs:
                v = regs[rops[1]]
                sh = next((o for o in ops if o.type == A.ARM_OP_REG and o.shift.type != 0), None)
                if sh is not None and sh.shift.type == A.ARM_SFT_LSL:
                    v = (v << sh.shift.value) & MASK
                elif sh is not None and sh.shift.type == A.ARM_SFT_LSR:
                    v >>= sh.shift.value
                elif sh is not None:
                    v = None
                if v is not None:
                    dest, newv, nh = rops[0], v, how.get(rops[1], "")
        elif iid == A.ARM_INS_MVN and rops and imms:
            dest, newv, nh = rops[0], (~imms[-1]) & MASK, "imm"
        elif iid == A.ARM_INS_MOVT and rops and imms and rops[0] in regs:
            dest, newv, nh = rops[0], (regs[rops[0]] & 0xFFFF) | ((imms[-1] & 0xFFFF) << 16), "movw/movt"
        elif iid in _DP2 and rops:
            rd = rops[0]
            if imms:
                rn = rops[1] if len(rops) > 1 else rd
                if rn in regs:
                    dest, newv, nh = rd, _DP2[iid](regs[rn], imms[-1] & MASK) & MASK, how.get(rn, "")
            else:
                rn, rm = (rd, rops[1]) if len(rops) == 2 else ((rops[1], rops[2]) if len(rops) >= 3 else (None, None))
                if rn in regs and rm in regs:
                    v2 = regs[rm]
                    sh = next((o for o in ops if o.type == A.ARM_OP_REG and o.shift.type != 0), None)
                    ok = True
                    if sh is not None:
                        if sh.shift.type == A.ARM_SFT_LSL:
                            v2 = (v2 << sh.shift.value) & MASK
                        elif sh.shift.type == A.ARM_SFT_LSR:
                            v2 >>= sh.shift.value
                        else:
                            ok = False
                    if ok:
                        dest, newv, nh = rd, _DP2[iid](regs[rn], v2) & MASK, how.get(rn, "")
        elif iid in scan._SHIFTS and rops:
            rd = rops[0]
            rn = rops[1] if len(rops) > 1 else rd
            if rn in regs and imms:
                dest, newv, nh = rd, scan._SHIFTS[iid](regs[rn], imms[-1]) & MASK, how.get(rn, "")
        elif iid in (A.ARM_INS_BL, A.ARM_INS_BLX):
            for r in scan._CLOBBER_ON_CALL:
                regs.pop(r, None)
        # ---- apply writes
        written = scan._written_regs(ins)
        for r in written:
            if r == dest and newv is not None and not cond:
                regs[r] = newv
                how[r] = nh
            elif r in (A.ARM_REG_SP, A.ARM_REG_PC):
                continue
            elif mem is not None and getattr(ins, "writeback", False) and r == mem.mem.base:
                continue
            else:
                regs.pop(r, None)
    return found


def _stops(ins, mode) -> bool:
    iid = ins.id
    cond = ins.cc not in (A.ARM_CC_AL, A.ARM_CC_INVALID)
    if cond:
        return False
    rops = [o.reg for o in ins.operands if o.type == A.ARM_OP_REG]
    if iid in (A.ARM_INS_B,) or iid in _STOP_IDS:
        return True
    if iid in (A.ARM_INS_POP, A.ARM_INS_LDM) and A.ARM_REG_PC in rops:
        return True
    return iid in (A.ARM_INS_MOV, A.ARM_INS_LDR) and bool(rops) and rops[0] == A.ARM_REG_PC


def decode_window(data: bytes, base: int, start: int, mode: str, md: Cs, count: int = WINDOW) -> list:
    off = start - base
    chunk = data[max(0, off):off + count * 4 + 4]
    out = []
    for ins in md.disasm(chunk, start, count):
        out.append(ins)
    return out


def _vote_stream(data: bytes, base: int, seed_va: int, mode: str, md: Cs):
    """Pick the instruction alignment before a seed: decode forward from every start up to ``BACK`` steps
    before the seed, keep the streams that reach the seed as an instruction boundary and let the boundary
    set of the 12 bytes before the seed vote (Thumb-2 resynchronises quickly, a start inside a 32-bit
    instruction does not). Returns ``(start, full instruction list)`` of the farthest start of the winner."""
    step = 2 if mode == "thumb" else 4
    nback = BACK_THUMB if mode == "thumb" else BACK_ARM
    groups: dict[tuple, list[int]] = {}
    for k in range(nback, -1, -1):
        start = seed_va - k * step
        if start < base:
            continue
        ins = decode_window(data, base, start, mode, md, nback + 2)
        addrs = [i.address for i in ins]
        if seed_va not in addrs:
            continue
        sig = tuple(a for a in addrs if seed_va - 12 <= a <= seed_va)
        groups.setdefault(sig, []).append(start)
    if not groups:
        return None
    sig, starts = max(groups.items(), key=lambda kv: (len(kv[1]), -min(kv[1])))
    start = min(starts)
    return start, decode_window(data, base, start, mode, md, WINDOW)


def audit_windows(data: bytes, base: int = IMAGE_BASE, progress=None):
    """Return ``{(site_va, address): record}`` over all seeds."""
    seeds = find_seeds(data, base)
    mds = {"arm": _mk(CS_MODE_ARM), "thumb": _mk(CS_MODE_THUMB)}
    sites: dict[tuple[int, int], dict] = {}
    done = 0
    for (off, mode), kinds in sorted(seeds.items()):
        seed_va = base + off
        got = _vote_stream(data, base, seed_va, mode, mds[mode])
        done += 1
        if progress and done % 5000 == 0:
            progress(done, len(seeds), len(sites))
        if got is None:
            continue
        start, ins = got
        addrs = [i.address for i in ins]
        if seed_va not in addrs:
            continue
        si = addrs.index(seed_va)
        lo = 0
        for j in range(si - 1, -1, -1):  # code before an unconditional terminator is another path
            if _stops(ins[j], mode):
                lo = j + 1
                break
        cut = len(ins)
        for j in range(si, len(ins)):
            if _stops(ins[j], mode):
                cut = j + 1
                break
        ins = ins[lo:cut]
        addrs = [i.address for i in ins]
        for site_va, addr, kind, how in propagate(ins, data, mode, base):
            rec = sites.get((site_va, addr))
            if rec is None:
                sites[(site_va, addr)] = {"site": site_va, "address": addr, "kind": kind, "mode": mode,
                                          "seed": seed_va, "seed_kinds": sorted(kinds), "how": how,
                                          "start": start, "n_before": addrs.index(site_va),
                                          "entry": addrs[0], "entry_after_terminator": lo > 0}
            elif rec["mode"] != mode:
                rec.setdefault("also", []).append(mode)
    return seeds, sites


def clean(data: bytes, base: int, site_va: int, mode: str) -> bool:
    """The neighbourhood decodes: 6 instructions before and 2 after, none rejected, none undecodable."""
    md = _mk(CS_MODE_THUMB if mode == "thumb" else CS_MODE_ARM)
    step = 2 if mode == "thumb" else 4
    for k in range(12 if mode == "thumb" else 6, -1, -1):
        start = site_va - k * step
        ins = decode_window(data, base, start, mode, md, 12)
        addrs = [i.address for i in ins]
        if site_va not in addrs:
            continue
        j = addrs.index(site_va)
        if j < 4 or j + 2 >= len(ins):
            continue
        near = ins[max(0, j - 6):j + 3]
        if len(near) >= 7 and all(i.id not in _REJECT and i.id != 0 for i in near):
            # a contiguous decode: addresses must advance by instruction size
            return all(near[x + 1].address == near[x].address + near[x].size for x in range(len(near) - 1))
    return False


# --------------------------------------------------------------------------- comparison


def load_extents(functions_path: Path, sweep_path: Path | None, data: bytes | None = None, base: int = IMAGE_BASE):
    """Ghidra and sweep extents ``(va, end, source, mode, listed instructions)``; the end uses the real size of
    the last instruction when the image is given."""
    _, funcs = ghidra.load(functions_path)
    ext = []
    for f in funcs:
        if f["ins"]:
            ext.append((f["va"], sweep.extent_end(f, data, base), "ghidra", f["mode"], set(f["ins"])))
    if sweep_path is not None and sweep_path.exists():
        with sweep_path.open() as fh:
            for line in fh:
                f = json.loads(line)
                if "ins" in f and f["ins"]:
                    ext.append((f["va"], sweep.extent_end(f, data, base), f.get("source", "sweep"), f["mode"], set(f["ins"])))
    ext.sort(key=lambda e: e[0])
    return ext


def _containing(ext, starts, va):
    k = bisect_right(starts, va) - 1
    # extents may overlap in the sorted list only through Ghidra bodies; scan back a few entries
    for j in range(k, max(-1, k - 4), -1):
        if ext[j][0] <= va < ext[j][1]:
            return ext[j]
    return None


def classify(sites: dict, ledger_sites: set[tuple[int, int]], ledger_regs: set[int], ext,
             dmask: bytearray | None = None, base: int = IMAGE_BASE) -> list[dict]:
    """Cause per audit site: ``found``; ``data-region`` (the window lies in a masked data region: strings,
    pointer runs; an audit false positive); ``no-function`` (gap code outside every extent);
    ``address-mismatch`` (same site in the census, other address: an audit artifact);
    ``in-extent-not-listed`` / ``phantom-decode`` (the audit's instruction stream is not Ghidra's or the
    sweep's: the seed or the site is not a listed instruction, an audit artifact); ``propagation-limit`` /
    ``base-pattern-unsupported`` (a real instruction stream, the census missed the base)."""
    starts = [e[0] for e in ext]
    ledger_site_va = {sv for sv, _a in ledger_sites}
    out = []
    for (site_va, addr), rec in sorted(sites.items()):
        in_ledger = (site_va, addr) in ledger_sites
        c = _containing(ext, starts, site_va)
        row = dict(rec)
        row["in_ledger"] = in_ledger
        row["reg_in_ledger"] = addr in ledger_regs
        row["page"] = addr & ~0xFFF
        if c is not None:
            row["fn"] = c[0]
            row["fn_source"] = c[2]
            row["site_listed"] = site_va in c[4]
        else:
            row["fn"] = None
            row["fn_source"] = None
            row["site_listed"] = False
        if in_ledger:
            row["cause"] = "found"
        elif site_va in ledger_site_va:
            row["cause"] = "address-mismatch"  # the census holds this site with another address: the audit's own
            # window had a partial constant (the window began between a movw and its movt)
        elif c is None:
            off = site_va - base
            row["cause"] = "data-region" if dmask is not None and 0 <= off < len(dmask) and dmask[off] else "no-function"
        elif not row["site_listed"]:
            row["cause"] = "in-extent-not-listed"
        elif rec["seed"] not in c[4]:
            row["cause"] = "phantom-decode"
        elif rec["how"] in ("movw/movt", "literal", "imm", "table"):
            row["cause"] = "propagation-limit"
        else:
            row["cause"] = "base-pattern-unsupported"
        out.append(row)
    return out


def refine(rows: list[dict], data: bytes, funcs: dict[int, dict], base: int = IMAGE_BASE) -> None:
    """Add ``clean`` (neighbourhood decodes) and, for in-function misses, ``sub`` (why the census dropped it)."""
    mds = {"arm": _mk(CS_MODE_ARM), "thumb": _mk(CS_MODE_THUMB)}
    for r in rows:
        if r["cause"] == "found":
            continue
        r["clean"] = clean(data, base, r["site"], r["mode"])
        if r["cause"] != "propagation-limit":
            continue
        f = funcs.get(r["fn"])
        sub = "other"
        if f is not None:
            if f["mode"] != r["mode"]:
                sub = "mode-mismatch"
            else:
                st = scan.ScanStats()
                ins = scan.decode_function(data, base, f["mode"], f["ins"], mds[f["mode"]], st)
                tg = [i.operands[-1].imm for i in ins
                      if i.id in scan._BRANCH_IDS and i.operands and i.operands[-1].type == A.ARM_OP_IMM]
                lo, hi = r["seed"], r["site"]
                if any(lo < t <= hi for t in tg):
                    sub = "branch-target-join"
                elif any(i.id in (A.ARM_INS_PUSH,) for i in ins if lo <= i.address <= hi):
                    sub = "other"
                else:
                    sub = "straight-line-unexplained"
        r["sub"] = sub


# --------------------------------------------------------------------------- cli


def _read(path: Path) -> bytes:
    data = path.read_bytes()
    scan.check_identity(data)
    return data


def census(data: bytes, functions_path: Path, out: Path) -> dict:
    """Run the current census engine (Ghidra scan + sweep) in memory and write its sites and sweep functions.
    Nothing of the shards or of the live database is touched."""
    _, funcs = ghidra.load(functions_path)
    res, synth, st = scan.scan_with_sweep(data, funcs)
    with (out / "census-sites.jsonl").open("w") as fh:
        for s in res.sites:
            fh.write(json.dumps({"fn": s.function_va, "site": s.site_va, "address": s.address, "kind": s.kind,
                                 "origin": s.origin, "source": s.source}, sort_keys=True) + "\n")
    with (out / "census-sweep.jsonl").open("w") as fh:
        for f in synth:
            fh.write(json.dumps(f, sort_keys=True) + "\n")
    return {"sites": len(res.sites), "sweep_functions": len(synth), "sweep": st.__dict__}


def build_audit_functions(data: bytes, funcs: list[dict], rows: list[dict], base: int = IMAGE_BASE,
                          max_back: int = 0x3000) -> tuple[list[dict], Counter]:
    """Synthetic functions (``source = audit``) for the audit sites that no Ghidra or sweep function holds.

    For every ``no-function`` row with a clean neighbourhood the entry is the nearest preceding prologue in the
    same gap (at most ``max_back`` = 0x3000 bytes, no extent or data region crossed) or, without one, the first
    instruction of the audit window when the window starts right behind an unconditional terminator (a packed
    leaf accessor). The entry must pass the sweep's full descent validation (``cpmap_sweep._descend``) *and* the
    audit site must be one of the instructions the descent reached; otherwise the row stays a plain miss."""
    size = len(data)
    ext = sweep.extent_mask(funcs, size, base, data)
    dmask = sweep.data_mask(data, base)
    claimed = bytearray(size)
    mds = {"arm": _mk(CS_MODE_ARM), "thumb": _mk(CS_MODE_THUMB)}
    why: Counter = Counter()
    out: list[dict] = []
    todo = sorted((r for r in rows if r["cause"] == "no-function" and r.get("clean")),
                  key=lambda r: (r["site"], r["address"]))
    for r in todo:
        mode = r["mode"]
        if claimed[r["site"] - base]:
            why["covered-by-earlier-audit-function"] += 1
            continue
        step = 2 if mode == "thumb" else 4
        entry = None
        for back in range(0, max_back, step):
            o = r["site"] - back - base
            if o < 0 or ext[o] or dmask[o]:
                break
            if sweep.thumb_prologue(data, o) if mode == "thumb" else sweep.arm_prologue(data, o):
                entry = ("audit-prologue", base + o, False)
                break
        if entry is None and r.get("entry_after_terminator"):
            o = r["entry"] - base
            if 0 <= o < size - 3 and not ext[o] and not dmask[o] and r["entry"] <= r["site"]:
                entry = ("audit-window", r["entry"], True)
        if entry is None:
            why["no-entry"] += 1
            continue
        kind, va, seed = entry
        if claimed[va - base]:
            why["entry-claimed"] += 1
            continue
        try:
            d = sweep._descend(data, base, va, mode, mds[mode], ext, dmask, claimed, sweep.SweepStats(), seed)
        except sweep._Reject as e:
            why["rejected:" + str(e)] += 1
            continue
        if r["site"] not in d["visited"]:
            why["site-not-reached"] += 1
            continue
        ins = sorted(d["visited"])
        for a in ins:
            n = d["visited"][a].size
            claimed[a - base:a - base + n] = b"\x01" * n
        conf = "medium" if (d["returns"] and d["epilogue_match"] and len(ins) >= sweep.MIN_INSTRUCTIONS) else "low"
        out.append({"va": va, "mode": mode, "ins": ins, "n": len(ins), "source": "audit", "entry": kind,
                    "epilogue_match": d["epilogue_match"], "returns": d["returns"], "flags": d["flags"],
                    "confidence": conf, "incoming": False})
        why["accepted"] += 1
    out.sort(key=lambda f: f["va"])
    return out, why


def check_preserved(backup_dir: Path, map_dir: Path) -> dict:
    """Merge-preservation check of an audit build: every item of the backed-up shards must exist in the new
    shards with the same research marks, the counts of ``DECODED`` / ``CONTRACT`` / ``RESIDUE`` items and the
    verifier marks over the old keys must be equal, and every new item must be ``LOCATED`` with
    ``source = audit``. Returns a report; ``problems`` is empty when the build preserved everything."""
    try:
        from tools.research import cpmap_shards as shards
    except ImportError:  # pragma: no cover
        import cpmap_shards as shards  # type: ignore
    marks = ("state", "evidence", "verifier", "verifier_note", "note", "reason", "runtime", "probe", "model_contract")

    def load_items(d: Path) -> dict[tuple[str, str], dict]:
        out: dict[tuple[str, str], dict] = {}
        for sh in shards.load_all(d).values():
            for m, f, k in shards.METRIC_FIELDS:
                for it in sh.get(f, []):
                    out[(m, str(it[k]))] = it
        return out

    old, new = load_items(backup_dir), load_items(map_dir)
    problems: list[str] = []
    for key, it in old.items():
        cur = new.get(key)
        if cur is None:
            problems.append(f"missing {key}")
            continue
        for f in marks:
            if cur.get(f) != it.get(f):
                problems.append(f"{key} {f}: {it.get(f)!r} -> {cur.get(f)!r}")
    added = [k for k in new if k not in old]
    for key in added:
        it = new[key]
        if it["state"] != "LOCATED" or it.get("source") != "audit":
            problems.append(f"new item {key} is {it['state']}/{it.get('source')}")

    def tally(items, keys):
        c: Counter = Counter()
        for k in keys:
            it = items[k]
            c[(k[0], it["state"] + (" (needs-runtime)" if it.get("runtime") else ""))] += 1
            c[(k[0], "verifier:" + it.get("verifier", "unverified"))] += 1
        return c

    t_old, t_new = tally(old, list(old)), tally(new, list(old))
    if t_old != t_new:
        problems.append(f"counts over the old keys differ: {dict(t_old - t_new)} / {dict(t_new - t_old)}")
    researched = ("DECODED", "CONTRACT", "RESIDUE")
    all_old = Counter(it["state"] for it in old.values() if it["state"] in researched)
    all_new = Counter(it["state"] for it in new.values() if it["state"] in researched)
    if all_old != all_new:
        problems.append(f"DECODED/CONTRACT/RESIDUE totals differ: {dict(all_old)} -> {dict(all_new)}")
    return {"old_items": len(old), "new_items": len(new), "added": len(added),
            "added_by_metric": dict(sorted(Counter(k[0] for k in added).items())),
            "researched_totals": dict(sorted(all_new.items())),
            "verifier_marks_old_keys": {f"{m}:{n}": v for (m, n), v in sorted(t_new.items()) if n.startswith("verifier:")},
            "problems": problems}


def main(argv=None) -> int:  # pragma: no cover - thin wrapper
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("find")
    f.add_argument("image")
    f.add_argument("--out", required=True)
    c0 = sub.add_parser("census", help="run the current scan + sweep in memory (no shard or database write)")
    c0.add_argument("--out", required=True)
    c0.add_argument("--image", default="artifacts/a6700-boot/cp-fw/cpapp-b.bin")
    c0.add_argument("--functions", default="artifacts/analysis/cpmap/ghidra_functions.jsonl")
    c = sub.add_parser("compare")
    c.add_argument("--out", required=True)
    c.add_argument("--image", default="artifacts/a6700-boot/cp-fw/cpapp-b.bin")
    c.add_argument("--functions", default="artifacts/analysis/cpmap/ghidra_functions.jsonl")
    c.add_argument("--sample", type=int, default=20)
    fn = sub.add_parser("functions", help="audit functions for the remaining no-function sites")
    fn.add_argument("--out", required=True)
    fn.add_argument("--image", default="artifacts/a6700-boot/cp-fw/cpapp-b.bin")
    fn.add_argument("--functions", default="artifacts/analysis/cpmap/ghidra_functions.jsonl")
    pr = sub.add_parser("preserved", help="check that an audit build kept every researched mark of a backup")
    pr.add_argument("--backup", default="artifacts/analysis/cpmap/backup-pre-audit")
    pr.add_argument("--map-dir", default="docs/a6700-cp/cp-map")
    a = ap.parse_args(argv)
    if a.cmd == "preserved":
        rep = check_preserved(Path(a.backup), Path(a.map_dir))
        print(json.dumps(rep, indent=1, sort_keys=True))
        return 1 if rep["problems"] else 0
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.cmd == "find":
        data = _read(Path(a.image))
        seeds, sites = audit_windows(data, progress=lambda d, n, s: print(f"{d}/{n} seeds, {s} sites", flush=True))
        with (out / "audit-sites-raw.jsonl").open("w") as fh:
            for k in sorted(sites):
                fh.write(json.dumps(sites[k], sort_keys=True) + "\n")
        print(json.dumps({"seeds": len(seeds), "sites": len(sites)}))
        return 0
    data = _read(Path(a.image))
    if a.cmd == "census":
        print(json.dumps(census(data, Path(a.functions), out), sort_keys=True))
        return 0
    raw = {}
    with (out / "audit-sites-raw.jsonl").open() as fh:
        for line in fh:
            r = json.loads(line)
            raw[(r["site"], r["address"])] = r
    ledger_sites, ledger_regs = set(), set()
    with (out / "census-sites.jsonl").open() as fh:
        for line in fh:
            r = json.loads(line)
            ledger_sites.add((r["site"], r["address"]))
            ledger_regs.add(r["address"])
    ext = load_extents(Path(a.functions), out / "census-sweep.jsonl", data)
    dmask = sweep.data_mask(data, IMAGE_BASE)
    rows = classify(raw, ledger_sites, ledger_regs, ext, dmask)
    _, gfuncs = ghidra.load(Path(a.functions))
    sweep_funcs = [json.loads(x) for x in (out / "census-sweep.jsonl").read_text().splitlines() if x]
    fmap = {e[0]: {"mode": e[3], "ins": sorted(e[4])} for e in ext}
    refine(rows, data, fmap)
    if a.cmd == "functions":
        afuncs, why = build_audit_functions(data, gfuncs + sweep_funcs, rows)
        with (out / "audit-functions.jsonl").open("w") as fh:
            for f_ in afuncs:
                fh.write(json.dumps(f_, sort_keys=True) + "\n")
        print(json.dumps({"audit_functions": len(afuncs), "why": dict(sorted(why.items()))}, sort_keys=True))
        return 0
    with (out / "audit-classified.jsonl").open("w") as fh:
        for r in rows:
            fh.write(json.dumps(r, sort_keys=True) + "\n")
    miss = [r for r in rows if r["cause"] != "found"]
    real = ("no-function", "propagation-limit", "base-pattern-unsupported")
    report = {
        "audit_sites": len(rows), "by_cause": dict(sorted(Counter(r["cause"] for r in rows).items())),
        "misses_clean_by_cause": dict(sorted(Counter(r["cause"] for r in miss if r.get("clean")).items())),
        "propagation_sub": dict(sorted(Counter(r.get("sub") for r in miss if r["cause"] == "propagation-limit").items(),
                                       key=lambda kv: str(kv[0]))),
        "census_pages": len({r["page"] for r in rows if r["cause"] == "found"}),
        "miss_pages_clean": len({r["page"] for r in miss if r.get("clean") and r["cause"] in real}),
        "miss_registers_clean": len({r["address"] for r in miss if r.get("clean") and r["cause"] in real}),
    }
    lists: dict[str, set[str]] = {}
    for r in miss:
        if r.get("clean") and r["cause"] in real:
            lists.setdefault(hex(r["page"]), set()).add(hex(r["address"]))
    report["miss_pages"] = {pg: sorted(regs) for pg, regs in sorted(lists.items())}
    rnd = random.Random(20261203)
    pool = [r for r in miss if r.get("clean") and r["cause"] in ("no-function", "propagation-limit")]
    spot = rnd.sample(pool, min(a.sample, len(pool)))
    (out / "audit-report.json").write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    (out / "audit-spot.json").write_text(json.dumps(spot, indent=1, sort_keys=True) + "\n")
    print(json.dumps(report["by_cause"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
