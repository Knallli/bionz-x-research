#!/usr/bin/env python3
"""Deterministic off-function prologue sweep for the CP static census (``cpapp-b.bin``).

The census walks the function extents that the analysed Ghidra program knows. Code that
Ghidra never turned into a function is invisible to it. This module looks only at the *gap
regions* (file bytes outside every Ghidra extent ``[entry, last listed instruction + size)``),
removes conservative *data* regions, and discovers code with strict function-prologue
heuristics:

* Thumb-2: ``push {..., lr}`` (T1), ``push.w``/``stmdb sp!, {..., lr}`` (T2) and
  ``str lr, [sp, #-4]!`` (T3);
* ARM: ``stmdb sp!, {..., lr}`` (also written ``push``) and ``str lr, [sp, #-4]!``.

From each prologue the code is decoded forward by recursive descent in the prologue's mode
(conditional branches fork, unconditional branches and returns end a path, ``BL`` falls
through, Thumb IT blocks are tracked by hand because random-access decoding has no ITSTATE).
A candidate is accepted as a *synthetic function* only when every reached instruction decodes
and is not in the reject set (``udf``, ``bkpt``, coprocessor loads/stores, ...), every direct
branch target lies inside the image and is aligned, no path enters a data region, a literal
word or an instruction of another claimed function, the span is within ``MAX_SPAN`` bytes,
the decoded bytes fill at least ``MIN_DENSITY`` of the span and (ARM) not more than 60 % of
the instructions are conditional. A path that runs off into data or an undecodable word right
after a ``BL`` is treated as a no-return call and ends there (flag ``noreturn-tail``).

Data regions (never a prologue start, never executed): NUL-terminated printable-string runs of at least 10
bytes with 4 letters, zero runs of at least 16 bytes, runs of at least 4 words that all point
into the image (not when at least 75 % of the words start with a Thumb-2 32-bit halfword
``0xE800..0xFFFF``: ``movt rd,#small`` words are code), and runs of at least 8 words that all lie in the
device window (not when more than 1/8 of them are not 4-byte aligned: Thumb-2 ``ldr.w`` words are code, a
register-address table is aligned). Literal pools
that sit in a gap are not masked; the descent simply never executes a word that a ``ldr
Rd,[pc,#]`` of the same candidate reads.

Everything produced here is a *static candidate*: a synthetic function is never merged into a
Ghidra function, carries ``source = "sweep"`` and a ``confidence`` flag:

* ``high``   - the prologue's register list is restored by a ``pop {..., pc}`` and the entry is
  the target of a direct branch/call or an image pointer;
* ``medium`` - one of the two above and at least 4 instructions;
* ``low``    - neither (valid code shape only).
"""
from __future__ import annotations

from array import array
from dataclasses import dataclass, field
import re
import struct

from capstone import CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB, Cs
from capstone import arm as A

MAX_SPAN = 0x4000          # bytes from the entry to the last decoded byte
MIN_INSTRUCTIONS = 4
SEED_MIN_INSTRUCTIONS = 3  # entries without a prologue (call-target seeds)
MIN_DENSITY = 0.5          # decoded bytes / span
MAX_ARM_CONDITIONAL = 0.6  # fraction of conditional ARM instructions
ASCII_MIN = 10
ZERO_MIN = 16
IMAGE_PTR_RUN = 4
DEVICE_PTR_RUN = 8

_ASCII = re.compile(rb"[\x20-\x7e\t\r\n]{%d,}(?=\x00)" % ASCII_MIN)
_ZEROS = re.compile(rb"\x00{%d,}" % ZERO_MIN)

_REJECT = {A.ARM_INS_UDF, A.ARM_INS_BKPT, A.ARM_INS_CDP, A.ARM_INS_CDP2, A.ARM_INS_LDC, A.ARM_INS_LDC2,
           A.ARM_INS_LDC2L, A.ARM_INS_LDCL, A.ARM_INS_STC, A.ARM_INS_STC2, A.ARM_INS_STC2L, A.ARM_INS_STCL,
           A.ARM_INS_SWP, A.ARM_INS_SWPB, A.ARM_INS_RFEDA, A.ARM_INS_RFEDB, A.ARM_INS_RFEIA, A.ARM_INS_RFEIB,
           A.ARM_INS_SRSDA, A.ARM_INS_SRSDB, A.ARM_INS_SRSIA, A.ARM_INS_SRSIB, A.ARM_INS_HVC, A.ARM_INS_SMC}
_RETURN_REG_INS = {A.ARM_INS_BX, A.ARM_INS_BXJ}
_LOADMULTI = {A.ARM_INS_POP, A.ARM_INS_LDM, A.ARM_INS_LDMDB, A.ARM_INS_LDMDA, A.ARM_INS_LDMIB}
_COND_BRANCH_FORK = {A.ARM_INS_CBZ, A.ARM_INS_CBNZ}
_TABLE_BRANCH = {A.ARM_INS_TBB, A.ARM_INS_TBH}
_CALLS = {A.ARM_INS_BL, A.ARM_INS_BLX}
CONF_RANK = {"low": 0, "medium": 1, "high": 2}


@dataclass
class SweepStats:
    gap_regions: int = 0
    gap_bytes: int = 0
    data_masked_bytes: int = 0
    candidates_thumb: int = 0
    candidates_arm: int = 0
    accepted_thumb: int = 0
    accepted_arm: int = 0
    seeds: int = 0
    accepted_seeds: int = 0
    accepted_by_confidence: dict = field(default_factory=lambda: {"high": 0, "medium": 0, "low": 0})
    rejected_by_reason: dict = field(default_factory=dict)
    chained_seeds: int = 0
    adjacent_seeds: int = 0


def _reject(stats: SweepStats, why: str) -> None:
    stats.rejected_by_reason[why] = stats.rejected_by_reason.get(why, 0) + 1


# --------------------------------------------------------------------------- masks


def last_insn_size(data: bytes | None, va: int, mode: str, base: int) -> int:
    """Size in bytes of the instruction at ``va``: 4 for ARM, 2 or 4 for Thumb-2 (from the first halfword)."""
    if mode != "thumb":
        return 4
    if data is None:
        return 4  # conservative upper bound without the image
    off = va - base
    if off < 0 or off + 2 > len(data):
        return 4
    return 4 if (data[off] | (data[off + 1] << 8)) >> 11 >= 0x1D else 2


def extent_end(r: dict, data: bytes | None, base: int) -> int:
    """First byte after the last listed instruction of a function (its real size, not a fixed 4)."""
    last = r["ins"][-1]
    return last + last_insn_size(data, last, r.get("mode", "thumb"), base)


def extent_mask(funcs: list[dict], size: int, base: int, data: bytes | None = None) -> bytearray:
    """1 for every byte inside a Ghidra extent ``[entry, last listed instruction + its size)``.

    With ``data`` the last instruction has its real size (a 2-byte Thumb ``pop {..,pc}`` no longer hides
    the first halfword of the next function: fn 0x007945C0 lost its ``push {..,lr}`` that way). Without
    ``data`` a conservative 4 bytes is used.
    """
    ext = bytearray(size)
    for r in funcs:
        if not r["ins"]:
            continue
        lo = r["va"] - base
        hi = min(size, extent_end(r, data, base) - base)
        if hi > lo:
            ext[lo:hi] = b"" * (hi - lo)
    return ext


def _thumb32_like(words, i: int, j: int) -> bool:
    """At least 75 % of the words start with a Thumb-2 32-bit instruction halfword (``0xE800..0xFFFF``): the
    words ``movt rd,#imm16`` with a small immediate (``0x00F3F2C0``) lie inside the image range but are code."""
    n = j - i
    return sum(1 for w in words[i:j] if (w & 0xFFFF) >= 0xE800) * 4 >= n * 3


def data_mask(data: bytes, base: int) -> bytearray:
    """Conservative data regions of the whole image (see the module docstring)."""
    size = len(data)
    m = bytearray(size)
    for rx in (_ASCII, _ZEROS):
        for mt in rx.finditer(data):
            s, e = mt.span()
            if rx is _ASCII and sum(1 for c in data[s:e] if (65 <= c <= 90 or 97 <= c <= 122)) < 4:
                continue
            m[s:e] = b"\x01" * (e - s)
    words = array("I")
    words.frombytes(data[: size & ~3])
    img_lo, img_hi = base, base + size + 1
    n = len(words)
    i = 0
    while i < n:
        w = words[i]
        kind = 1 if img_lo <= w <= img_hi else (2 if 0xF0000000 <= w else 0)
        if not kind:
            i += 1
            continue
        j = i + 1
        while j < n:
            v = words[j]
            if (img_lo <= v <= img_hi) if kind == 1 else (v >= 0xF0000000):
                j += 1
            else:
                break
        if j - i >= (IMAGE_PTR_RUN if kind == 1 else DEVICE_PTR_RUN):
            if kind == 1 and _thumb32_like(words, i, j):
                i = j  # a run of ``movt rd,#small`` (low halfword F2Cx) is code, not a pointer table
                continue
            if kind == 2 and sum(1 for w in words[i:j] if w & 3) * 8 > (j - i):
                i = j  # device words that are mostly not 4-byte aligned are Thumb-2 code, not register addresses
                continue
            m[i * 4:j * 4] = b"\x01" * ((j - i) * 4)
        i = j
    return m


def pointer_seeds(data: bytes, base: int, ext: bytearray, dmask: bytearray) -> dict[int, str]:
    """Thumb entries named by image words with bit 0 set (function-pointer idiom) that point into a gap.

    Returns ``{entry_va: "table" | "single"}``: ``table`` when the word sits in a run of at least 3
    consecutive in-image words (a function-pointer table), ``single`` otherwise. ARM entries named
    only by pointers are not seeded (an even in-image word is far too often a plain constant).
    """
    size = len(data)
    words = array("I")
    words.frombytes(data[: size & ~3])
    lo, hi = base, base + size
    inimg = [lo <= w < hi + 1 for w in words]
    out: dict[int, str] = {}
    n = len(words)
    for i, w in enumerate(words):
        if not (w & 1) or not inimg[i]:
            continue
        t = w - 1
        off = t - base
        if off < 0 or off + 4 > size or ext[off] or dmask[off]:
            continue
        run = 1
        j = i - 1
        while j >= 0 and inimg[j] and run < 3:
            run += 1
            j -= 1
        j = i + 1
        while j < n and inimg[j] and run < 3:
            run += 1
            j += 1
        kind = "table" if run >= 3 else "single"
        if out.get(t) != "table":
            out[t] = kind
    return out


def gap_regions(ext: bytearray) -> list[tuple[int, int]]:
    out = []
    i, n = 0, len(ext)
    while i < n:
        if ext[i]:
            i += 1
            continue
        j = ext.find(b"\x01", i)
        j = n if j < 0 else j
        out.append((i, j))
        i = j
    return out


# --------------------------------------------------------------------------- candidates


def thumb_prologue(data: bytes, off: int) -> bool:
    hw = data[off] | (data[off + 1] << 8)
    if hw & 0xFF00 == 0xB500:
        return True
    if off + 4 > len(data):
        return False
    hw2 = data[off + 2] | (data[off + 3] << 8)
    if hw == 0xE92D and hw2 & 0xE000 == 0x4000:
        return True
    return hw == 0xF84D and hw2 == 0xED04


def arm_prologue(data: bytes, off: int) -> bool:
    if off + 4 > len(data):
        return False
    w = struct.unpack_from("<I", data, off)[0]
    return w & 0xFFFFC000 == 0xE92D4000 or w == 0xE52DE004


def candidates(data: bytes, gaps: list[tuple[int, int]], dmask: bytearray, base: int) -> list[tuple[int, str]]:
    """Prologue starts inside the gaps, outside the data mask, ascending by offset (Thumb first)."""
    out: list[tuple[int, str]] = []
    for lo, hi in gaps:
        for off in range((lo + 1) & ~1, hi - 1, 2):
            if dmask[off]:
                continue
            if (base + off) & 3 == 0 and off + 4 <= hi and arm_prologue(data, off):
                out.append((off, "arm"))
            if thumb_prologue(data, off):
                out.append((off, "thumb"))
    out.sort(key=lambda t: (t[0], 0 if t[1] == "thumb" else 1))
    return out


# --------------------------------------------------------------------------- descent


_DECODED: dict = {}  # (mode, address) -> _Facts | None; descents overlap, so each address is decoded once
_DECODED_OWNER = None  # the ``data`` object the memo belongs to (held, so its identity cannot be reused)


class _Facts:
    """Everything ``_descend`` reads from one decoded instruction (independent of the walk state)."""
    __slots__ = ("ins", "size", "iid", "cc_al", "imms", "regs", "pools", "it_len", "post")

    def __init__(self, ins, a: int, mode: str):
        self.ins = ins
        self.size = ins.size
        self.iid = ins.id
        self.cc_al = ins.cc in (A.ARM_CC_AL, A.ARM_CC_INVALID)
        ops = ins.operands
        self.imms = tuple(o.imm for o in ops if o.type == A.ARM_OP_IMM)
        self.regs = tuple(o.reg for o in ops if o.type == A.ARM_OP_REG)
        pools = []
        for o in ops:
            if o.type == A.ARM_OP_MEM and o.mem.base == A.ARM_REG_PC and o.mem.index == 0:
                pc = (a + 8) if mode == "arm" else ((a + 4) & ~3)
                pools.append(pc + o.mem.disp)
        self.pools = tuple(pools)
        self.it_len = len(ins.mnemonic) - 1 if self.iid == A.ARM_INS_IT else 0


class _Reject(Exception):
    pass


def _regmask(ops) -> int:
    m = 0
    for r in ops:
        m |= 1 << (r - A.ARM_REG_R0) if A.ARM_REG_R0 <= r <= A.ARM_REG_R12 else 0
        if r == A.ARM_REG_LR:
            m |= 1 << 14
        if r == A.ARM_REG_PC:
            m |= 1 << 15
        if r == A.ARM_REG_SP:
            m |= 1 << 13
    return m


def _descend(data: bytes, base: int, va: int, mode: str, md: Cs, ext: bytearray, dmask: bytearray,
             claimed: bytearray, stats: SweepStats, seed: bool = False) -> dict:
    global _DECODED_OWNER
    if _DECODED_OWNER is not data:
        _DECODED.clear()
        _DECODED_OWNER = data
    size = len(data)
    step = 2 if mode == "thumb" else 4
    align = 1 if mode == "thumb" else 3
    visited: dict[int, object] = {}
    pools: set[int] = set()
    work = [va]
    ret_masks: list[int] = []
    flags: set[str] = set()
    push_mask = 0
    calls: set[int] = set()
    call_modes: dict[int, str] = {}
    cond_ins = 0
    last_end = va

    def blocked(a: int) -> str | None:
        off = a - base
        if off < 0 or off + 2 > size:
            return "out-of-image"
        if ext[off]:
            return "known"
        if claimed[off]:
            return "claimed"
        if dmask[off]:
            return "data"
        return None

    def in_image(a: int) -> bool:
        return base <= a < base + size

    while work:
        a = work.pop()
        it_left = 0
        prev_call = False
        while True:
            if a in visited:
                break
            why = blocked(a)
            if why is not None:
                if why in ("known", "claimed") or prev_call:
                    if prev_call and why in ("data", "out-of-image"):
                        flags.add("noreturn-tail")
                    break
                err = _Reject("path-into-" + why)
                err.addr = a
                raise err
            off = a - base
            key = (mode, a)
            if key in _DECODED:
                fx = _DECODED[key]
            else:
                ins = next(md.disasm(data[off:off + 4], a, 1), None)  # pure in (mode, address)
                fx = _DECODED[key] = _Facts(ins, a, mode) if ins is not None else None
            if fx is None:
                if prev_call:
                    flags.add("noreturn-tail")
                    break
                raise _Reject("undecodable")
            ins = fx.ins
            iid = fx.iid
            if iid in _REJECT or iid == 0:
                if prev_call:
                    flags.add("noreturn-tail")
                    break
                raise _Reject("reject-instruction")
            if a == va and not seed:
                if iid in (A.ARM_INS_PUSH, A.ARM_INS_STMDB) or iid == A.ARM_INS_STR:
                    push_mask = _regmask([r for r in fx.regs if r != A.ARM_REG_SP])
                else:
                    raise _Reject("not-a-prologue")
            visited[a] = ins
            isize = fx.size
            last_end = max(last_end, a + isize)
            cc_al = fx.cc_al
            conditional = (not cc_al) or it_left > 0
            if mode == "arm" and not cc_al:
                cond_ins += 1
            if iid == A.ARM_INS_IT:
                it_left = fx.it_len  # instructions covered by this IT block
                a += isize
                prev_call = False
                continue
            if it_left > 0:
                it_left -= 1
            elif not cc_al:
                conditional = True
            imms = fx.imms
            regs_ops = fx.regs
            # literal pool reads: never execute them
            for t in fx.pools:
                if not in_image(t):
                    raise _Reject("pool-outside-image")
                pools.add(t)
            prev_call = False
            nxt = a + isize
            if iid in _CALLS:
                if imms:
                    t = imms[-1]
                    if not in_image(t) or t & 1:
                        raise _Reject("branch-target-bad")
                    calls.add(t)
                    call_modes[t] = mode if iid == A.ARM_INS_BL else ("arm" if mode == "thumb" else "thumb")
                prev_call = True
                a = nxt
                continue
            if iid in (A.ARM_INS_B, *_COND_BRANCH_FORK) and imms:
                t = imms[-1]
                if not in_image(t) or t & align:
                    raise _Reject("branch-target-bad")
                inside = va <= t < va + MAX_SPAN and ext[t - base] == 0
                if conditional or iid in _COND_BRANCH_FORK:
                    if inside:
                        work.append(t)
                    else:
                        calls.add(t)
                        call_modes[t] = mode
                    a = nxt
                    continue
                if inside:
                    work.append(t)
                else:
                    calls.add(t)  # tail call
                    call_modes[t] = mode
                break
            if iid in _TABLE_BRANCH:
                flags.add("jump-table")
                break
            returns = False
            if iid in _LOADMULTI and A.ARM_REG_PC in regs_ops:
                returns = True
                if not conditional:
                    ret_masks.append(_regmask(regs_ops))
            elif iid in _RETURN_REG_INS and regs_ops:
                returns = True
                if not conditional:
                    ret_masks.append(0)
            elif iid in (A.ARM_INS_MOV, A.ARM_INS_LDR) and regs_ops and regs_ops[0] == A.ARM_REG_PC:
                returns = True
                if not conditional:
                    ret_masks.append(0)
            if returns:
                if conditional:
                    a = nxt
                    continue
                break
            a = nxt
    if not visited:
        raise _Reject("empty")
    for p in pools:
        if p in visited:
            raise _Reject("executes-literal-word")
    n = len(visited)
    span = last_end - va
    if span > MAX_SPAN:
        raise _Reject("span-too-large")
    if n < (SEED_MIN_INSTRUCTIONS if seed else MIN_INSTRUCTIONS):
        raise _Reject("too-few-instructions")
    decoded = sum(i.size for i in visited.values())
    if decoded / span < MIN_DENSITY:
        raise _Reject("low-density")
    if mode == "arm" and cond_ins / n > MAX_ARM_CONDITIONAL:
        raise _Reject("too-conditional")
    want = (push_mask & ~(1 << 14)) | (1 << 15)
    epi_ok = any(m == want for m in ret_masks)
    return {"visited": visited, "pools": pools, "calls": calls, "call_modes": call_modes, "epilogue_match": epi_ok, "flags": sorted(flags),
            "end": last_end, "returns": len(ret_masks)}


# --------------------------------------------------------------------------- driver


def sweep(data: bytes, funcs: list[dict], base: int, known_targets: dict[int, str] | None = None,
          stats: SweepStats | None = None) -> list[dict]:
    """Return synthetic function records (``va``, ``mode``, ``ins``, ``n``, ``source``, ``confidence``).

    ``known_targets`` maps direct branch/call targets seen in the Ghidra code to the instruction set
    of the target. A target in a gap that is not a prologue is tried as a *call-target seed* (same
    validation, at least ``SEED_MIN_INSTRUCTIONS`` instructions, confidence at most ``medium``):
    this finds leaf accessors that have no ``push {lr}``. Targets, image pointer words and the calls
    of other sweep functions also decide the confidence flag.
    """
    stats = stats if stats is not None else SweepStats()
    known_targets = known_targets or {}
    size = len(data)
    ext = extent_mask(funcs, size, base, data)
    dmask = data_mask(data, base)
    gaps = gap_regions(ext)
    stats.gap_regions = len(gaps)
    stats.gap_bytes = sum(j - i for i, j in gaps)
    stats.data_masked_bytes = sum(dmask[i:j].count(1) for i, j in gaps)
    mds = {}
    for name, mode in (("arm", CS_MODE_ARM), ("thumb", CS_MODE_THUMB)):
        md = Cs(CS_ARCH_ARM, mode)
        md.detail = True
        mds[name] = md
    claimed = bytearray(size)
    cands = [(off, mode, False) for off, mode in candidates(data, gaps, dmask, base)]
    stats.candidates_thumb = sum(1 for _, m, _s in cands if m == "thumb")
    stats.candidates_arm = sum(1 for _, m, _s in cands if m == "arm")
    have = {(off, mode) for off, mode, _ in cands}
    for t, mode in known_targets.items():
        off = t - base
        if 0 <= off < size - 3 and not ext[off] and not dmask[off] and (off, mode) not in have                 and not (t & (3 if mode == "arm" else 1)):
            cands.append((off, mode, True))
    pseeds = pointer_seeds(data, base, ext, dmask)
    seed_keys = {(o, m) for o, m, sd in cands if sd}  # kept in step with ``cands`` below (was rebuilt per seed)
    for t in pseeds:
        off = t - base
        if (off, "thumb") not in have and (off, "thumb") not in seed_keys:
            cands.append((off, "thumb", True))
            seed_keys.add((off, "thumb"))
    stats.seeds = sum(1 for c in cands if c[2])
    cands.sort(key=lambda c: (c[0], 0 if c[1] == "thumb" else 1, c[2]))
    found: list[dict] = []
    queued = {(off, mode) for off, mode, _ in cands}
    stats.chained_seeds = 0
    stats.adjacent_seeds = 0

    def add_adjacent(end: int, tm: str, pools: set[int] = frozenset()) -> None:
        """Seed the code that follows a function directly (packed leaf accessors without a prologue)."""
        near = [p + 4 for p in pools if end <= p < end + 64]
        a = max([end] + near)
        a = (a + 3) & ~3 if tm == "arm" else (a + 1) & ~1
        o = a - base
        if (0 <= o < size - 3 and not ext[o] and not dmask[o] and not claimed[o] and (o, tm) not in queued
                and tm in ("arm", "thumb")):
            queued.add((o, tm))
            cands.append((o, tm, "adjacent"))
            stats.seeds += 1
            stats.adjacent_seeds += 1

    for g in funcs:
        if g["ins"] and g.get("mode") in ("arm", "thumb"):
            add_adjacent(extent_end(g, data, base), g["mode"])
    i = 0
    while i < len(cands):
        off, mode, seed = cands[i]
        i += 1
        if claimed[off]:
            continue
        va = base + off
        try:
            r = _descend(data, base, va, mode, mds[mode], ext, dmask, claimed, stats, seed)
        except _Reject as e:
            _reject(stats, ("seed:" if seed else "") + str(e))
            continue
        if seed == "adjacent" and (r["returns"] == 0 or len(r["visited"]) < MIN_INSTRUCTIONS):
            _reject(stats, "seed:adjacent-weak")  # a pool word or padding that happens to decode
            continue
        ins = sorted(r["visited"])
        for a in ins:
            o = a - base
            claimed[o:o + r["visited"][a].size] = b"" * r["visited"][a].size
        found.append({"va": va, "mode": mode, "ins": ins, "n": len(ins), "source": "sweep",
                      "entry": ("adjacent" if seed == "adjacent" else
                                "pointer" if (va in pseeds and va not in known_targets) else "call-target") if seed else "prologue",
                      "calls": sorted(r["calls"]), "epilogue_match": r["epilogue_match"],
                      "returns": r["returns"], "flags": r["flags"]})
        if mode == "thumb":
            stats.accepted_thumb += 1
        else:
            stats.accepted_arm += 1
        if seed:
            stats.accepted_seeds += 1
        # call targets of a sweep function are seeds too (leaf accessors without a prologue that only
        # other off-function code calls); the queue is processed in discovery order, so the result stays
        # deterministic
        for t, tm in sorted(r["call_modes"].items()):
            o = t - base
            if (0 <= o < size - 3 and not ext[o] and not dmask[o] and not claimed[o] and (o, tm) not in queued
                    and not t & (3 if tm == "arm" else 1)):
                queued.add((o, tm))
                cands.append((o, tm, True))
                stats.seeds += 1
                stats.chained_seeds += 1
        add_adjacent(r["end"], mode, r["pools"])
    # ---- confidence: incoming direct references and image pointers to the entries
    entry_thumb = {f["va"] for f in found if f["mode"] == "thumb"}
    entry_arm = {f["va"] for f in found if f["mode"] == "arm"}
    incoming: set[int] = set(known_targets)
    for f in found:
        incoming.update(f["calls"])
    words = array("I")
    words.frombytes(data[: size & ~3])
    for w in words:
        if w & 1 and (w - 1) in entry_thumb:
            incoming.add(w - 1)
        elif not w & 1 and w in entry_arm:
            incoming.add(w)
    for f in found:
        has_in = f["va"] in incoming
        if f["entry"] == "pointer":
            conf = "medium" if (pseeds.get(f["va"]) == "table" and f["returns"] and f["n"] >= MIN_INSTRUCTIONS) else "low"
        elif f["entry"] == "adjacent":
            conf = "medium" if (f["returns"] and f["n"] >= MIN_INSTRUCTIONS and has_in) else "low"
        elif f["entry"] == "call-target":
            conf = "medium" if f["returns"] and f["n"] >= MIN_INSTRUCTIONS else "low"
        elif f["epilogue_match"] and has_in and f["n"] >= MIN_INSTRUCTIONS + 2:
            conf = "high"
        elif (f["epilogue_match"] or has_in) and f["n"] >= MIN_INSTRUCTIONS:
            conf = "medium"
        else:
            conf = "low"
        if "noreturn-tail" in f["flags"] and conf == "high":
            conf = "medium"
        f["confidence"] = conf
        f["incoming"] = has_in
        stats.accepted_by_confidence[conf] += 1
        del f["calls"]
    found.sort(key=lambda f: f["va"])
    return found


def diagnose(data: bytes, base: int, ext: bytearray, dmask: bytearray, va: int, mode: str,
             known: set[int] | None = None) -> str:
    """Why an address is (not) a sweep entry: ``in-ghidra-extent``, ``data-region``, ``no-prologue``
    or the rejection reason of the descent (``accepted`` when it is valid)."""
    off = va - base
    if not (0 <= off < len(data) - 3):
        return "outside-image"
    if ext[off]:
        return "in-ghidra-extent"
    if dmask[off]:
        return "data-region"
    pro = thumb_prologue(data, off) if mode == "thumb" else arm_prologue(data, off)
    seed = False
    if not pro:
        if known is not None and va in known:
            seed = True
        else:
            return "no-prologue"
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB if mode == "thumb" else CS_MODE_ARM)
    md.detail = True
    try:
        _descend(data, base, va, mode, md, ext, dmask, bytearray(len(data)), SweepStats(), seed)
    except _Reject as e:
        return str(e)
    return "accepted"
