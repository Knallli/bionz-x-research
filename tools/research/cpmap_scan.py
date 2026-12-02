#!/usr/bin/env python3
"""Deterministic register-level static census of the ILCE-6700 CP image (``cpapp-b.bin``).

Input identity is pinned: ``cpapp-b.bin`` must be 17,892,024 bytes with SHA-256
``61b7fe5c...3559``; any other image stops the scan. The CP VA is the file offset plus
``0x108000``; the code is mixed AArch32 ARM and Thumb-2.

Extents and mode. Function entries, the decoded instruction addresses of each function
and its ARM/Thumb mode come from the analysed Ghidra program (``cpmap_ghidra`` export,
read-only HTTP, pinned by program identity). The scanner never decodes data as code: it
walks only the instruction addresses Ghidra listed inside ``[entry, next entry)``, with
the function's own mode. Literal pools inside an extent are therefore never walked.

Constant propagation. Per function, a bounded constant propagation tracks registers and
``sp``-relative spill slots: ``MOVW``/``MOVT``, ``MOV``/``MVN`` immediates, ``LDR Rd,[pc,#]``
literal loads, ``ADD``/``SUB``/``ORR``/``EOR``/``AND``/``BIC``/``RSB``/shifts on known
operands (immediate or known register, so ``base + offset`` forms resolve), and word loads
from the image itself (a pointer table in rodata/data, labelled ``via-pointer-table``).
``BL``/``BLX`` clobber ``r0..r3``, ``r12`` and ``lr``; a conditional definition makes its
destination unknown. At an intra-function branch target a register keeps its value unless it is
redefined between the earliest branch source and the target (forward edge) or between the target
and the latest source (back edge); after an unconditional terminator that is not a branch target
only registers defined exactly once in the extent keep their value.

Every load or store whose effective address is known and lies in a declared device
window (:mod:`cpmap_domains`) is a *site*: function, site address, page, offset, kind
(R/W/RMW), access width, base origin (``movw/movt``, ``literal`` or ``via-pointer-table``)
and the stored constant when known. Everything here is a static candidate: the single-
assignment join rule can drop a real value (missed site), and a mis-bounded Ghidra extent
can keep a stale one (false site). Nothing claims a register is accessed at runtime.
"""
from __future__ import annotations

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
import hashlib
import os
from pathlib import Path
import struct

from capstone import CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB, Cs
from capstone import arm as A

try:
    from tools.research import cpmap_domains as domains
except ImportError:  # pragma: no cover
    import cpmap_domains as domains  # type: ignore

IMAGE_SHA256 = "61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559"
IMAGE_BYTES = 17_892_024
IMAGE_BASE = 0x108000
MASK = 0xFFFFFFFF

INTNO_BASE = 0x00E8B658
INTNO_STRIDE = 0x1C
INTNO_SLOTS = 195  # 194 INTIDs + the null terminator slot
INTNO_NAME_TABLE = 0x00E8CB98  # name pointer = word[INTNO_NAME_TABLE + intid*4]
TASK_ID0_RECORD = 0x00E8E0D4  # static record of task id 0 (null); record(id) = base + id*0x28
TASK_STRIDE = 0x28
TASK_MAX_ID = 280

# ``path-join``: the value is the one that reaches a branch target along the *fall-through* path while
# another incoming path redefines the register (join conflict) or the target is a loop head (first
# iteration). It is a static candidate that holds on at least that path, never on all paths.
ORIGIN_RANK = {"movw/movt": 0, "literal": 1, "via-pointer-table": 2, "path-join": 3}
POLL_LOOKAHEAD = 10


class ScanError(RuntimeError):
    """Inputs do not match the pinned identity."""


def check_identity(data: bytes) -> str:
    sha = hashlib.sha256(data).hexdigest()
    if len(data) != IMAGE_BYTES or sha != IMAGE_SHA256:
        raise ScanError(f"cpapp-b.bin identity mismatch: {len(data)} bytes, sha256 {sha}")
    return sha


# --------------------------------------------------------------------------- records


@dataclass(frozen=True)
class Site:
    function_va: int
    site_va: int
    address: int
    kind: str  # R | W | RMW
    width: int
    origin: str
    value: int | None
    conditional: bool
    source: str = "ghidra"  # extent source of the function: ghidra | sweep

    @property
    def page(self) -> int:
        return domains.page_of(self.address)

    @property
    def offset(self) -> int:
        return self.address & 0xFFF


@dataclass(frozen=True)
class Poll:
    function_va: int
    site_va: int
    address: int
    branch_va: int
    test: str  # tst | cmp | none


@dataclass
class ScanStats:
    functions: int = 0
    functions_arm: int = 0
    functions_thumb: int = 0
    functions_ambiguous_skipped: int = 0
    functions_empty: int = 0
    instructions: int = 0
    decode_fallbacks: int = 0
    undecodable: int = 0
    lead_bases: int = 0
    mask_like_bases_dropped: int = 0
    sweep_functions: int = 0


@dataclass
class ScanResult:
    sites: list[Site] = field(default_factory=list)
    polls: list[Poll] = field(default_factory=list)
    bases: list[tuple[int, int, int, str]] = field(default_factory=list)  # (fn, site, address, origin)
    stats: ScanStats = field(default_factory=ScanStats)
    branch_targets: dict[int, str] = field(default_factory=dict)  # call/branch target -> mode of the target


# --------------------------------------------------------------------------- helpers

_LOADS = {A.ARM_INS_LDR: 4, A.ARM_INS_LDRB: 1, A.ARM_INS_LDRH: 2,
          A.ARM_INS_LDRSB: 1, A.ARM_INS_LDRSH: 2, A.ARM_INS_LDREX: 4}
_STORES = {A.ARM_INS_STR: 4, A.ARM_INS_STRB: 1, A.ARM_INS_STRH: 2}
_PAIR_LOAD = {A.ARM_INS_LDRD}
_PAIR_STORE = {A.ARM_INS_STRD}
_MULTI = {  # id -> (is_store, first-address rule)
    A.ARM_INS_LDM: (False, "ia"), A.ARM_INS_STM: (True, "ia"),
    A.ARM_INS_LDMDB: (False, "db"), A.ARM_INS_STMDB: (True, "db"),
    A.ARM_INS_LDMDA: (False, "da"), A.ARM_INS_STMDA: (True, "da"),
    A.ARM_INS_LDMIB: (False, "ib"), A.ARM_INS_STMIB: (True, "ib"),
}
_BRANCH_IDS = {A.ARM_INS_B, A.ARM_INS_CBZ, A.ARM_INS_CBNZ}
_CALL = {A.ARM_INS_BL, A.ARM_INS_BLX}
_CLOBBER_ON_CALL = (A.ARM_REG_R0, A.ARM_REG_R1, A.ARM_REG_R2, A.ARM_REG_R3, A.ARM_REG_R12, A.ARM_REG_LR)
_TEST_IDS = {A.ARM_INS_TST: "tst", A.ARM_INS_CMP: "cmp", A.ARM_INS_CMN: "cmp", A.ARM_INS_TEQ: "tst"}
_DP2 = {  # data-processing: id -> function(v_rn, v_op2)
    A.ARM_INS_ADD: lambda a, b: a + b, A.ARM_INS_ADDW: lambda a, b: a + b,
    A.ARM_INS_SUB: lambda a, b: a - b, A.ARM_INS_SUBW: lambda a, b: a - b,
    A.ARM_INS_RSB: lambda a, b: b - a,
    A.ARM_INS_ORR: lambda a, b: a | b, A.ARM_INS_EOR: lambda a, b: a ^ b,
    A.ARM_INS_AND: lambda a, b: a & b, A.ARM_INS_BIC: lambda a, b: a & ~b,
}
_SHIFTS = {A.ARM_INS_LSL: lambda a, n: a << (n & 31), A.ARM_INS_LSR: lambda a, n: a >> (n & 31)}


def _cc_conditional(ins) -> bool:
    return ins.cc not in (A.ARM_CC_AL, A.ARM_CC_INVALID)


def _reg_ops(ins):
    return [op.reg for op in ins.operands if op.type == A.ARM_OP_REG]


def _imm_ops(ins):
    return [op.imm for op in ins.operands if op.type == A.ARM_OP_IMM]


def _mem_op(ins):
    for op in ins.operands:
        if op.type == A.ARM_OP_MEM:
            return op
    return None


def _written_regs(ins) -> set[int]:
    try:
        _, written = ins.regs_access()
    except Exception:  # pragma: no cover - capstone detail failure
        return set()
    return set(written)


def _rank(a: str, b: str) -> str:
    return a if ORIGIN_RANK[a] >= ORIGIN_RANK[b] else b


def _sp_change(ins) -> int:
    if ins.id == A.ARM_INS_PUSH:
        return -4 * len(ins.operands)
    if ins.id == A.ARM_INS_POP:
        return 4 * len(ins.operands)
    regs = _reg_ops(ins)
    imms = _imm_ops(ins)
    if regs and regs[0] == A.ARM_REG_SP and imms:
        if ins.id in (A.ARM_INS_SUB, A.ARM_INS_SUBW):
            return -imms[-1]
        if ins.id in (A.ARM_INS_ADD, A.ARM_INS_ADDW):
            return imms[-1]
    return 0


def _make_decoders() -> dict[str, Cs]:
    out = {}
    for name, mode in (("arm", CS_MODE_ARM), ("thumb", CS_MODE_THUMB)):
        md = Cs(CS_ARCH_ARM, mode)
        md.detail = True
        out[name] = md
    return out


def decode_function(data: bytes, base: int, mode: str, addrs: list[int], md: Cs,
                    stats: ScanStats) -> list:
    """Decode exactly the Ghidra-listed instruction addresses, in run order."""
    want = set(addrs)
    got: dict[int, object] = {}
    i = 0
    n = len(addrs)
    while i < n:
        j = i
        while j + 1 < n and addrs[j + 1] - addrs[j] in (2, 4):
            j += 1
        start, last = addrs[i], addrs[j]
        off = start - base
        end = min(len(data), last - base + 4)
        for ins in md.disasm(data[off:end], start):
            if ins.address in want:
                got[ins.address] = ins
        i = j + 1
    out = []
    for a in addrs:
        ins = got.get(a)
        if ins is None:
            off = a - base
            ins = next(md.disasm(data[off:off + 4], a, 1), None)
            stats.decode_fallbacks += 1
            if ins is None:
                stats.undecodable += 1
                continue
        out.append(ins)
    return out


# --------------------------------------------------------------------------- function scan


class _Scan:
    def __init__(self, data: bytes, base: int, fva: int, mode: str, insns: list, stats: ScanStats,
                 source: str = "ghidra"):
        self.data, self.base, self.fva, self.mode = data, base, fva, mode
        self.source = source
        self.branch_targets: dict[int, str] = {}
        self.insns = insns
        self.stats = stats
        self.sites: list[Site] = []
        self.bases: list[tuple[int, int, int, str]] = []
        self.end = (insns[-1].address + insns[-1].size) if insns else fva
        self.in_image = lambda a: base <= a <= base + len(data) - 4

    def _pc_literal(self, ins) -> tuple[int, int] | None:
        mem = _mem_op(ins)
        if mem is None or mem.mem.base != A.ARM_REG_PC or mem.mem.index != 0:
            return None
        pc = (ins.address + 8) if self.mode == "arm" else ((ins.address + 4) & ~3)
        target = pc + mem.mem.disp
        if self.in_image(target):
            return target, struct.unpack_from("<I", self.data, target - self.base)[0]
        return None

    def _prepass(self):
        targets: dict[int, list[int]] = {}
        for ins in self.insns:
            if ins.id in _BRANCH_IDS:
                imms = _imm_ops(ins)
                if imms and self.fva <= imms[-1] < self.end:
                    targets.setdefault(imms[-1], []).append(ins.address)
        defs: Counter = Counter()
        self.def_addrs: dict[int, list[int]] = {}
        slot_defs: Counter = Counter()
        sp_delta = 0
        for ins in self.insns:
            for r in _written_regs(ins):
                defs[r] += 1
                self.def_addrs.setdefault(r, []).append(ins.address)
            if ins.id in _STORES:
                mem = _mem_op(ins)
                if mem is not None and mem.mem.base == A.ARM_REG_SP and mem.mem.index == 0:
                    slot_defs[sp_delta + mem.mem.disp] += 1
            sp_delta += _sp_change(ins)
        return targets, defs, slot_defs

    def run(self) -> list[Site]:
        targets, defs, slot_defs = self._prepass()
        regs: dict[int, tuple[int, str]] = {}
        slots: dict[int, tuple[int, str]] = {}
        sp_delta = 0
        after_terminator = False
        derefs: set[int] = set()
        base_cands: dict[int, tuple[int, str]] = {}

        def join(at: int, fell: bool = False) -> None:
            """Merge point. At a known branch target keep a register unless it is redefined
            between the earliest branch source and the target (forward) or the target and the
            latest source (back edge); elsewhere (code after a terminator reached by a table or
            an unknown branch) keep it only when defined exactly once in the extent.

            A register that a conflicting path redefines is not dropped when the previous instruction
            falls through into the target (``fell``): it keeps the fall-through value with origin
            ``path-join`` (loop heads: the first-iteration value). Values that depend on it are dropped
            again after a backward branch, so code behind a loop never sees a first-iteration value."""
            srcs = targets.get(at)
            for r in list(regs):
                if srcs:
                    lo, hi = min(srcs + [at]), max(srcs + [at])
                    if any(lo <= d <= hi for d in self.def_addrs.get(r, ())):
                        if fell:
                            regs[r] = (regs[r][0], "path-join")
                        else:
                            del regs[r]
                elif defs[r] != 1:
                    del regs[r]
            for s in list(slots):
                if slot_defs[s] != 1:
                    del slots[s]

        def in_dev(a: int) -> bool:
            return domains.in_device_window(a)

        def record(ins, addr, kind, width, org, value, cond):
            if in_dev(addr & MASK):
                self.sites.append(Site(self.fva, ins.address, addr & MASK, kind, width, org, value, cond, self.source))

        def note_base(val: int, org: str, site: int):
            if in_dev(val) and val < 0xFFFF0000:
                base_cands.setdefault(val, (site, org))

        in_flow = False  # the previous listed instruction is the straight-line predecessor
        prev_end = -1
        for ins in self.insns:
            self.stats.instructions += 1
            in_flow = ins.address == prev_end
            prev_end = ins.address + ins.size
            if ins.address in targets or after_terminator:
                join(ins.address, fell=not after_terminator and in_flow)
                after_terminator = False
            cond = _cc_conditional(ins)
            iid = ins.id
            rops = _reg_ops(ins)
            imms = _imm_ops(ins)
            mem = _mem_op(ins)
            dest: int | None = None
            newv: tuple[int, str] | None = None

            if iid in _LOADS or iid in _STORES:
                rt = rops[0] if rops else None
                lit = self._pc_literal(ins) if iid in _LOADS else None
                if lit is not None:
                    dest, newv = rt, (lit[1], "literal")
                    note_base(lit[1], "literal", ins.address)
                elif mem is not None:
                    rn = mem.mem.base
                    post = bool(getattr(ins, "post_index", False))
                    disp = mem.mem.disp
                    idx = mem.mem.index
                    if rn == A.ARM_REG_SP and idx == 0:
                        slot = sp_delta + disp
                        if iid in _STORES:
                            if rt in regs and not cond:
                                slots[slot] = regs[rt]
                            else:
                                slots.pop(slot, None)
                        else:
                            dest = rt
                            newv = slots.get(slot) if not cond else None
                    elif rn in regs and (idx == 0 or idx in regs):
                        bval, borg = regs[rn]
                        if idx:
                            ival, iorg = regs[idx]
                            sh = mem.mem.lshift or 0
                            off = (ival << sh) * (-1 if mem.mem.scale < 0 else 1)
                            borg = _rank(borg, iorg)
                        else:
                            off = disp
                        addr = (bval + (0 if post else off)) & MASK
                        derefs.add(bval)
                        width = _LOADS.get(iid) or _STORES.get(iid) or 4
                        if iid in _STORES:
                            sv = regs.get(rt)
                            record(ins, addr, "W", width, borg, sv[0] if sv else None, cond)
                            if sv and in_dev(sv[0]):
                                note_base(sv[0], sv[1], ins.address)
                        else:
                            record(ins, addr, "R", width, borg, None, cond)
                            dest = rt
                            if width == 4 and not cond and self.in_image(addr):
                                newv = (struct.unpack_from("<I", self.data, addr - self.base)[0],
                                        _rank(borg, "via-pointer-table"))
                        if getattr(ins, "writeback", False):
                            step = off
                            if post:
                                step = imms[-1] if imms else 0
                            regs[rn] = ((bval + step) & MASK, borg)
                    elif iid in _STORES and rt in regs and in_dev(regs[rt][0]):
                        note_base(regs[rt][0], regs[rt][1], ins.address)
            elif iid in _PAIR_LOAD or iid in _PAIR_STORE:
                if mem is not None and mem.mem.index == 0 and mem.mem.base in regs:
                    bval, borg = regs[mem.mem.base]
                    addr = (bval + mem.mem.disp) & MASK
                    derefs.add(bval)
                    store = iid in _PAIR_STORE
                    for k, rt in enumerate(rops[:2]):
                        sv = regs.get(rt) if store else None
                        record(ins, addr + 4 * k, "W" if store else "R", 4, borg,
                               sv[0] if sv else None, cond)
            elif iid in _MULTI:
                is_store, rule = _MULTI[iid]
                if rops and rops[0] in regs:
                    bval, borg = regs[rops[0]]
                    derefs.add(bval)
                    lst = rops[1:]
                    n = len(lst)
                    first = {"ia": bval, "db": bval - 4 * n, "da": bval - 4 * (n - 1), "ib": bval + 4}[rule]
                    for k, rt in enumerate(lst):
                        sv = regs.get(rt) if is_store else None
                        record(ins, first + 4 * k, "W" if is_store else "R", 4, borg,
                               sv[0] if sv else None, cond)
            elif iid in (A.ARM_INS_MOV, A.ARM_INS_MOVS, A.ARM_INS_MOVW) and rops:
                if imms:
                    dest, newv = rops[0], (imms[-1] & MASK, "movw/movt")
                elif len(rops) == 2 and rops[1] in regs:
                    dest, newv = rops[0], regs[rops[1]]
                else:
                    dest = rops[0]
            elif iid == A.ARM_INS_MOVT and rops and imms:
                dest = rops[0]
                if rops[0] in regs:
                    v, o = regs[rops[0]]
                    newv = ((v & 0xFFFF) | ((imms[-1] & 0xFFFF) << 16), _rank(o, "movw/movt"))
            elif iid == A.ARM_INS_MVN and rops and imms:
                dest, newv = rops[0], ((~imms[-1]) & MASK, "movw/movt")
            elif iid in _DP2 and rops:
                rd = rops[0]
                dest = rd
                if imms:
                    rn = rops[1] if len(rops) > 1 else rd
                    if rn in regs and rn != A.ARM_REG_PC:
                        v, o = regs[rn]
                        newv = (_DP2[iid](v, imms[-1] & MASK) & MASK, o)
                else:
                    if len(rops) == 2:
                        rn, rm = rd, rops[1]
                    elif len(rops) >= 3:
                        rn, rm = rops[1], rops[2]
                    else:
                        rn = rm = None
                    shop = next((op for op in ins.operands if op.type == A.ARM_OP_REG
                                 and op.shift.type != 0), None)
                    if rn in regs and rm in regs and rn != A.ARM_REG_PC and rm != A.ARM_REG_PC:
                        v1, o1 = regs[rn]
                        v2, o2 = regs[rm]
                        ok = True
                        if shop is not None:
                            if shop.shift.type == A.ARM_SFT_LSL:
                                v2 = (v2 << shop.shift.value) & MASK
                            elif shop.shift.type == A.ARM_SFT_LSR:
                                v2 = v2 >> shop.shift.value
                            else:
                                ok = False
                        if ok:
                            newv = (_DP2[iid](v1, v2) & MASK, _rank(o1, o2))
            elif iid in _SHIFTS and rops:
                rd = rops[0]
                rn = rops[1] if len(rops) > 1 else rd
                dest = rd
                if rn in regs and imms:
                    v, o = regs[rn]
                    newv = (_SHIFTS[iid](v, imms[-1]) & MASK, o)
            elif iid in _CALL:
                for r in (A.ARM_REG_R0, A.ARM_REG_R1, A.ARM_REG_R2, A.ARM_REG_R3):
                    if r in regs and in_dev(regs[r][0]):
                        note_base(regs[r][0], regs[r][1], ins.address)
                for r in _CLOBBER_ON_CALL:
                    regs.pop(r, None)
            if iid in _CALL or iid == A.ARM_INS_B:
                if imms and not (self.fva <= imms[-1] < self.end):
                    flip = iid == A.ARM_INS_BLX
                    self.branch_targets[imms[-1]] = ("arm" if self.mode == "thumb" else "thumb") if flip else self.mode
            if iid in _BRANCH_IDS and imms and self.fva <= imms[-1] <= ins.address:
                for r in [r for r, v in regs.items() if v[1] == "path-join"]:
                    del regs[r]  # behind a loop the first-iteration values are not valid
            if iid in (A.ARM_INS_B, A.ARM_INS_BX) and not cond:
                if iid == A.ARM_INS_B and imms and not (self.fva <= imms[-1] < self.end):
                    for r in (A.ARM_REG_R0, A.ARM_REG_R1, A.ARM_REG_R2, A.ARM_REG_R3):
                        if r in regs and in_dev(regs[r][0]):
                            note_base(regs[r][0], regs[r][1], ins.address)
                after_terminator = True
            if iid in (A.ARM_INS_POP, A.ARM_INS_LDM) and A.ARM_REG_PC in rops and not cond:
                after_terminator = True
            if iid in (A.ARM_INS_MOV, A.ARM_INS_LDR) and rops and rops[0] == A.ARM_REG_PC and not cond:
                after_terminator = True

            for r in _written_regs(ins):
                if r in (A.ARM_REG_SP, A.ARM_REG_PC):
                    continue
                if r == dest and not cond and newv is not None:
                    regs[r] = newv
                elif mem is not None and getattr(ins, "writeback", False) and r == mem.mem.base and r in regs:
                    continue
                elif iid in _MULTI and rops and r == rops[0] and r in regs:
                    v, o = regs[r]
                    regs[r] = ((v + 4 * (len(rops) - 1)) & MASK, o)
                else:
                    regs.pop(r, None)
            sp_delta += _sp_change(ins)

        for value, (site, org) in base_cands.items():
            if value not in derefs:
                self.bases.append((self.fva, site, value, org))
        self._mark_rmw()
        return self.sites

    def _mark_rmw(self) -> None:
        """A write to an address that the same function read within the preceding 12 sites
        (no intervening call is tracked) becomes ``RMW``, as does the matching read."""
        sites = self.sites
        last_read: dict[int, int] = {}
        for k, s in enumerate(sites):
            if s.kind == "R":
                last_read[s.address] = k
            elif s.kind == "W":
                r = last_read.get(s.address)
                if r is not None and k - r <= 12 and sites[r].kind == "R":
                    sites[r] = Site(**{**sites[r].__dict__, "kind": "RMW"})
                    sites[k] = Site(**{**s.__dict__, "kind": "RMW"})

    def polls(self, sites: list[Site]) -> list[Poll]:
        """A load from a device register followed within a few instructions by a backward
        conditional branch that re-enters at or before the load is a poll candidate."""
        out: list[Poll] = []
        if not sites:
            return out
        by_site: dict[int, list[Site]] = {}
        for s in sites:
            if s.kind in ("R", "RMW"):
                by_site.setdefault(s.site_va, []).append(s)
        pos = {ins.address: k for k, ins in enumerate(self.insns)}
        for va, ss in by_site.items():
            k = pos.get(va)
            if k is None:
                continue
            test = "none"
            for ins in self.insns[k + 1:k + 1 + POLL_LOOKAHEAD]:
                if ins.id in _TEST_IDS:
                    test = _TEST_IDS[ins.id]
                if ins.id in (A.ARM_INS_B, A.ARM_INS_CBZ, A.ARM_INS_CBNZ):
                    imms = _imm_ops(ins)
                    if imms and self.fva <= imms[-1] <= va and (_cc_conditional(ins) or ins.id != A.ARM_INS_B):
                        for s in ss:
                            out.append(Poll(self.fva, va, s.address, ins.address, test))
                        break
                    if not imms or imms[-1] > va:
                        continue
        return out


# --------------------------------------------------------------------------- driver


def _scan_serial(data: bytes, funcs: list[dict], base: int = IMAGE_BASE) -> ScanResult:
    """Single-process scan of function records (the reference engine)."""
    dec = _make_decoders()
    res = ScanResult()
    st = res.stats
    for rec in funcs:
        mode = rec["mode"]
        addrs = rec["ins"]
        st.functions += 1
        if not addrs:
            st.functions_empty += 1
            continue
        if mode not in ("arm", "thumb"):
            st.functions_ambiguous_skipped += 1
            continue
        if mode == "arm":
            st.functions_arm += 1
        else:
            st.functions_thumb += 1
        insns = decode_function(data, base, mode, addrs, dec[mode], st)
        sc = _Scan(data, base, rec["va"], mode, insns, st, rec.get("source", "ghidra"))
        sites = sc.run()
        res.branch_targets.update(sc.branch_targets)
        res.sites.extend(sites)
        res.polls.extend(sc.polls(sites))
        res.bases.extend(sc.bases)
    res.sites.sort(key=lambda s: (s.function_va, s.site_va, s.address, s.kind))
    res.polls.sort(key=lambda p: (p.function_va, p.site_va, p.address))
    res.bases.sort()
    st.lead_bases = len(res.bases)
    return res


_POOL_DATA: bytes = b""
_POOL_BASE: int = IMAGE_BASE
PARALLEL_MIN_FUNCTIONS = 300  # below this the pool start-up costs more than it saves
_CHUNKS_PER_WORKER = 8


def _pool_init(data: bytes, base: int) -> None:  # pragma: no cover - runs in worker processes
    global _POOL_DATA, _POOL_BASE
    _POOL_DATA, _POOL_BASE = data, base


def _pool_scan(funcs: list[dict]) -> ScanResult:  # pragma: no cover - runs in worker processes
    res = _scan_serial(_POOL_DATA, funcs, _POOL_BASE)
    return res


def default_workers() -> int:
    """Worker processes for ``scan_functions``: ``CPMAP_WORKERS`` or the CPU count (at most 16)."""
    env = os.environ.get("CPMAP_WORKERS")
    if env:
        return max(1, int(env))
    return max(1, min(16, os.cpu_count() or 1))


def scan_functions(data: bytes, funcs: list[dict], base: int = IMAGE_BASE,
                   workers: int | None = None) -> ScanResult:
    """Scan Ghidra function records (``va``, ``mode``, ``ins``) and return device-space sites.

    Functions are independent, so large lists are scanned by a process pool in contiguous chunks and
    the chunk results are merged in input order (sites, polls and bases are sorted afterwards exactly
    as in the single-process engine, ties keep input order, ``branch_targets`` later-wins). The result
    equals ``_scan_serial``; ``workers=1`` (or ``CPMAP_WORKERS=1``) selects that reference engine.
    """
    workers = default_workers() if workers is None else workers
    if workers <= 1 or len(funcs) < PARALLEL_MIN_FUNCTIONS:
        return _scan_serial(data, funcs, base)
    size = max(1, -(-len(funcs) // (workers * _CHUNKS_PER_WORKER)))
    chunks = [funcs[i:i + size] for i in range(0, len(funcs), size)]
    res = ScanResult()
    st = res.stats
    with ProcessPoolExecutor(max_workers=workers, initializer=_pool_init, initargs=(data, base)) as pool:
        parts = list(pool.map(_pool_scan, chunks))
    for part in parts:
        res.branch_targets.update(part.branch_targets)
        res.sites.extend(part.sites)
        res.polls.extend(part.polls)
        res.bases.extend(part.bases)
        for name in ("functions", "functions_arm", "functions_thumb", "functions_ambiguous_skipped",
                     "functions_empty", "instructions", "decode_fallbacks", "undecodable"):
            setattr(st, name, getattr(st, name) + getattr(part.stats, name))
    res.sites.sort(key=lambda s: (s.function_va, s.site_va, s.address, s.kind))
    res.polls.sort(key=lambda p: (p.function_va, p.site_va, p.address))
    res.bases.sort()
    st.lead_bases = len(res.bases)
    return res


CACHE_DIR = Path("artifacts") / "cache" / "cpmap"


def _cache_key(data: bytes, funcs: list[dict], base: int) -> str:
    """SHA-256 over the image, the function list and the code of the engines that produce the result."""
    h = hashlib.sha256()
    h.update(hashlib.sha256(data).digest())
    h.update(hashlib.sha256(repr([(f["va"], f.get("mode"), f.get("ins"), f.get("source")) for f in funcs])
                            .encode()).digest())
    here = Path(__file__).resolve().parent
    for name in ("cpmap_scan.py", "cpmap_sweep.py", "cpmap_domains.py"):
        h.update(hashlib.sha256((here / name).read_bytes()).digest())
    h.update(str(base).encode())
    return h.hexdigest()


def scan_with_sweep(data: bytes, funcs: list[dict], base: int = IMAGE_BASE, sweep: bool = True,
                    cache: bool | None = None):
    """Cached front end of :func:`_scan_with_sweep` (``CPMAP_NO_CACHE=1`` or ``cache=False`` bypasses).

    The cache file is ``artifacts/cache/cpmap/scan-<key>.pkl`` (git-ignored), keyed by the SHA-256 of the
    image, the function list and the source of the scan, sweep and domain modules, so any change to
    the inputs or the engines misses. A damaged cache file is ignored and rebuilt.
    """
    use = (os.environ.get("CPMAP_NO_CACHE") != "1") if cache is None else cache
    if not use or not sweep:
        return _scan_with_sweep(data, funcs, base, sweep)
    import pickle
    root = Path(__file__).resolve().parents[2]
    path = root / CACHE_DIR / f"scan-{_cache_key(data, funcs, base)}.pkl"
    try:
        with path.open("rb") as fh:
            return pickle.load(fh)
    except (OSError, pickle.UnpicklingError, EOFError, AttributeError, ImportError):
        pass
    result = _scan_with_sweep(data, funcs, base, sweep)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        with tmp.open("wb") as fh:
            pickle.dump(result, fh, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp, path)
    except OSError:
        pass  # the cache is an optimisation only
    return result


def _scan_with_sweep(data: bytes, funcs: list[dict], base: int = IMAGE_BASE, sweep: bool = True):
    """Scan the Ghidra functions, then the synthetic functions of the off-function sweep.

    Returns ``(ScanResult, sweep_functions, SweepStats | None)``. The two sources are scanned by the
    same engine, never merged: every site carries ``source`` = ``ghidra`` or ``sweep``.
    Sweep functions are discovered in the gap regions only (see :mod:`cpmap_sweep`).
    """
    res = scan_functions(data, funcs, base)
    if not sweep:
        return res, [], None
    try:
        from tools.research import cpmap_sweep as sw
    except ImportError:  # pragma: no cover
        import cpmap_sweep as sw  # type: ignore
    sstats = sw.SweepStats()
    synth = sw.sweep(data, funcs, base, res.branch_targets, sstats)
    extra = scan_functions(data, synth, base)
    res.stats.sweep_functions = len(synth)
    res.sites = sorted(res.sites + extra.sites, key=lambda s: (s.function_va, s.site_va, s.address, s.kind))
    res.polls = sorted(res.polls + extra.polls, key=lambda p: (p.function_va, p.site_va, p.address))
    res.bases = sorted(res.bases + extra.bases)
    res.stats.lead_bases = len(res.bases)
    res.stats.instructions += extra.stats.instructions
    res.stats.decode_fallbacks += extra.stats.decode_fallbacks
    res.stats.undecodable += extra.stats.undecodable
    return res, synth, sstats


# --------------------------------------------------------------------------- tables


@dataclass(frozen=True)
class IntnoSlot:
    slot: int
    va: int
    intid: int
    handler: int
    mode: str
    name_ptr: int
    word0: int
    flags: tuple[int, int, int]  # words at +0x04, +0x08, +0x18 (meaning unknown)


def read_intno_table(data: bytes, base: int = IMAGE_BASE) -> list[IntnoSlot]:
    """The INTNO table: ``INTNO_SLOTS`` records of ``0x1C`` bytes; the last one is a null terminator.

    Record layout (E9510/E9470/E9503): ``+0x0C`` INTID, ``+0x14`` handler (bit 0 = Thumb);
    ``+0x04/+0x08/+0x18`` have unknown meaning. The name pointer is ``word[0x00E8CB98 + intid*4]``.
    """
    out = []
    for k in range(INTNO_SLOTS):
        va = INTNO_BASE + k * INTNO_STRIDE
        w = struct.unpack_from("<7I", data, va - base)
        intid, handler_raw = w[3], w[5]
        if k == INTNO_SLOTS - 1 and intid == 0 and handler_raw == 0:
            continue  # null terminator
        name_ptr = struct.unpack_from("<I", data, INTNO_NAME_TABLE + intid * 4 - base)[0]
        out.append(IntnoSlot(k, va, intid, handler_raw & ~1, "thumb" if handler_raw & 1 else "arm",
                             name_ptr, w[0], (w[1], w[2], w[6])))
    return out


@dataclass(frozen=True)
class TaskRecord:
    task_id: int
    rec: int
    entry: int
    mode: str
    prio: int
    stack_size: int
    stack_addr: int
    words: tuple[int, ...]


def read_task_table(data: bytes, base: int = IMAGE_BASE) -> list[TaskRecord]:
    """Static RTOS task records ``record(id) = 0x00E8E0D4 + id*0x28``, ids ``1..280``.

    Words: entry|thumb, priority, stack size, stack base, then six words of unknown meaning.
    (``0x00E9049C`` is the record of task ``0xE5``, not the table base.)
    """
    out = []
    for tid in range(1, TASK_MAX_ID + 1):
        rec = TASK_ID0_RECORD + tid * TASK_STRIDE
        w = struct.unpack_from("<10I", data, rec - base)
        out.append(TaskRecord(tid, rec, w[0] & ~1, "thumb" if w[0] & 1 else "arm",
                              w[1] - (1 << 32) if w[1] >= 1 << 31 else w[1], w[2], w[3], tuple(w)))
    return out


# --------------------------------------------------------------------------- cli


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - thin wrapper
    import argparse
    import json
    try:
        from tools.research import cpmap_ghidra as gh
    except ImportError:
        import cpmap_ghidra as gh  # type: ignore
    ap = argparse.ArgumentParser(description="Scan the CP image for device-space register sites.")
    ap.add_argument("image")
    ap.add_argument("--functions", required=True, help="cpmap_ghidra export (jsonl)")
    args = ap.parse_args(argv)
    data = Path(args.image).read_bytes()
    check_identity(data)
    _, funcs = gh.load(Path(args.functions))
    res = scan_functions(data, funcs)
    print(json.dumps({"sites": len(res.sites), "polls": len(res.polls), **res.stats.__dict__}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
