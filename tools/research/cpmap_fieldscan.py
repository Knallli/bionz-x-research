#!/usr/bin/env python3
"""Deterministic semantic classifier for the accessor functions of the CP static census.

For every function that has a device-register site in the census ledger
(``artifacts/analysis/cpmap/access-sites.jsonl`` plus ``cpmap.sqlite``), the classifier decodes the
function (Ghidra extent: the instruction list of the ``cpmap_ghidra`` export; sweep extent: the
recursive descent of :mod:`cpmap_sweep`, only for confidence ``high``/``medium``), runs a *bit-exact
symbolic evaluation* and emits a structured, auditable semantic (``cpmap-fieldscan-v1``).

Value model. Every register holds a vector of 32 bit sources: the constants ``0``/``1``, a variable
bit ``("x", source, j)`` (bit ``j`` of an entry argument ``arg<n>``, of a device load ``ld@<addr>@<va>``,
of a RAM load) or ``"u"`` (not representable: arithmetic on variables, inversion of a variable bit,
two different variables on one bit). A store whose value vector keeps bit ``i`` of the *latest load of
the same address* is a read-modify-write; the kept/forced-0/forced-1/variable bits give the template
exactly. An unrepresentable bit that reaches a device store, an address or a return value makes the
access ``partial``; there is no guessing and no default.

Control flow handled exactly: straight-line code, push/pop/stack-pointer adjustment, one final
return, and counted/uncounted *poll loops* (a single device load, a flag test of its bits and a backward
conditional branch, no register carried around the loop). Everything else (calls, forward branches,
predicated instructions and IT blocks, stack slots, multi-word transfers to device registers, loops
that are not recognised) leaves the function ``unclassified`` with a reason. Only ``exact`` functions
and registers whose every ledger site is exact reach the worker files.

Usage (repository root)::

    python -m tools.research.cpmap_fieldscan run            # real database -> fieldscan.jsonl + workers
    python -m tools.research.cpmap_fieldscan run --no-workers
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import sqlite3
import time

from capstone import CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB, Cs
from capstone import arm as A

try:
    from tools.research import cpmap_domains as domains
    from tools.research import cpmap_ghidra as ghidra
    from tools.research import cpmap_scan as scan
    from tools.research import cpmap_shards as shards
except ImportError:  # pragma: no cover
    import cpmap_domains as domains  # type: ignore
    import cpmap_ghidra as ghidra  # type: ignore
    import cpmap_scan as scan  # type: ignore
    import cpmap_shards as shards  # type: ignore

SCHEMA = "cpmap-fieldscan-v1"
MASK32 = 0xFFFFFFFF
MAX_INSTRUCTIONS = 400
MAX_ACCESSES = 64
EVIDENCE_CAP = 10
TEMPLATES = ("field-set", "field-replace", "field-clear", "field-read", "const-write", "read-modify-write",
             "poll-until-set", "poll-until-clear", "readback-check", "block-copy", "reg-write", "composite",
             "other")

U = "u"
ZERO_VEC = (0,) * 32

_REGNAME: dict[int, int] = {}
for _n in range(13):
    _REGNAME[getattr(A, f"ARM_REG_R{_n}")] = _n
_REGNAME.update({A.ARM_REG_SP: 13, A.ARM_REG_LR: 14, A.ARM_REG_PC: 15, A.ARM_REG_SB: 9, A.ARM_REG_SL: 10,
                 A.ARM_REG_FP: 11, A.ARM_REG_IP: 12})


class Reject(Exception):
    """The function leaves the exactly modelled subset (reason in ``args[0]``)."""


# --------------------------------------------------------------------------- bit algebra


def const_vec(c: int):
    c &= MASK32
    return tuple((c >> i) & 1 for i in range(32))


def vec_const(v) -> int | None:
    out = 0
    for i, b in enumerate(v):
        if b == 1:
            out |= 1 << i
        elif b != 0:
            return None
    return out


def var_vec(src, width: int = 32):
    return tuple(("x", src, j) if j < width else 0 for j in range(32))


def _tokens(*bits) -> set:
    return {b[1] for b in bits if isinstance(b, tuple)}


class Alg:
    """Bit algebra with taint tracking: a token that disappears into ``u`` is recorded as consumed."""

    def __init__(self) -> None:
        self.taint: set = set()

    def u(self, *bits):
        self.taint |= _tokens(*bits)
        return U

    def b_and(self, a, b):
        if a == 0 or b == 0:
            return 0
        if a == 1:
            return b
        if b == 1:
            return a
        if a == b and a != U:
            return a
        return self.u(a, b)

    def b_or(self, a, b):
        if a == 1 or b == 1:
            return 1
        if a == 0:
            return b
        if b == 0:
            return a
        if a == b and a != U:
            return a
        return self.u(a, b)

    def b_xor(self, a, b):
        if a == 0:
            return b
        if b == 0:
            return a
        if a in (0, 1) and b in (0, 1):
            return a ^ b
        if a == b and a != U:
            return 0
        return self.u(a, b)

    def v_map2(self, f, x, y):
        return tuple(f(a, b) for a, b in zip(x, y))

    def v_not(self, x):
        return tuple((1 - b) if b in (0, 1) else self.u(b) for b in x)

    def v_unknown(self, *vecs):
        for v in vecs:
            self.taint |= _tokens(*v)
        return (U,) * 32

    def shl(self, x, n):
        if n >= 32:
            return ZERO_VEC
        return (0,) * n + tuple(x[:32 - n])

    def lsr(self, x, n):
        if n >= 32:
            return ZERO_VEC
        return tuple(x[n:]) + (0,) * n

    def asr(self, x, n):
        n = min(n, 31)
        return tuple(x[n:]) + (x[31],) * n

    def ror(self, x, n):
        n %= 32
        return tuple(x[n:]) + tuple(x[:n])

    def arith(self, f, x, y):
        cx, cy = vec_const(x), vec_const(y)
        if cx is not None and cy is not None:
            return const_vec(f(cx, cy))
        return self.v_unknown(x, y)


# --------------------------------------------------------------------------- decode


def make_decoders() -> dict[str, Cs]:
    return scan._make_decoders()


def sweep_instructions(data: bytes, base: int, va: int, mode: str, entry: str, last: int, count: int,
                       ext, dmask, md) -> list[int] | None:
    """Instruction addresses of a sweep function by re-running its recursive descent, clipped to its extent."""
    try:
        from tools.research import cpmap_sweep as sw
    except ImportError:  # pragma: no cover
        import cpmap_sweep as sw  # type: ignore
    try:
        r = sw._descend(data, base, va, mode, md, ext, dmask, bytearray(len(data)), sw.SweepStats(), entry != "prologue")
    except sw._Reject:
        return None
    ins = sorted(a for a in r["visited"] if a <= last)
    return ins if len(ins) == count else None


# --------------------------------------------------------------------------- the evaluator


class _Ev:
    """One device access seen by the evaluator."""

    __slots__ = ("kind", "addr", "site", "width", "vec", "src", "prov", "keep_src", "idx", "loop", "poll",
                 "addr_prov", "after_store", "ret_bits", "consumed")

    def __init__(self, **kw):
        for k in self.__slots__:
            setattr(self, k, kw.get(k))
        self.consumed = None


_SIZE = {A.ARM_INS_LDR: 4, A.ARM_INS_LDRB: 1, A.ARM_INS_LDRH: 2, A.ARM_INS_LDRSB: 1, A.ARM_INS_LDRSH: 2,
         A.ARM_INS_STR: 4, A.ARM_INS_STRB: 1, A.ARM_INS_STRH: 2}
_LOADS = {A.ARM_INS_LDR, A.ARM_INS_LDRB, A.ARM_INS_LDRH, A.ARM_INS_LDRSB, A.ARM_INS_LDRSH}
_STORES = {A.ARM_INS_STR, A.ARM_INS_STRB, A.ARM_INS_STRH}
_SIGNED = {A.ARM_INS_LDRSB, A.ARM_INS_LDRSH}
_NOP = {A.ARM_INS_NOP, A.ARM_INS_DMB, A.ARM_INS_DSB, A.ARM_INS_ISB, A.ARM_INS_PLD, A.ARM_INS_PLDW, A.ARM_INS_PLI}
_PURE_UNKNOWN = {A.ARM_INS_MUL, A.ARM_INS_MLA, A.ARM_INS_MLS, A.ARM_INS_CLZ, A.ARM_INS_REV, A.ARM_INS_REV16,
                 A.ARM_INS_REVSH, A.ARM_INS_SXTB, A.ARM_INS_SXTH, A.ARM_INS_SBFX, A.ARM_INS_RBIT, A.ARM_INS_UDIV,
                 A.ARM_INS_SDIV, A.ARM_INS_UMULL, A.ARM_INS_SMULL, A.ARM_INS_UMLAL, A.ARM_INS_SMLAL,
                 A.ARM_INS_USAT, A.ARM_INS_SSAT}
_DP = {A.ARM_INS_AND, A.ARM_INS_ORR, A.ARM_INS_EOR, A.ARM_INS_BIC, A.ARM_INS_ORN,
       A.ARM_INS_ADD, A.ARM_INS_ADDW, A.ARM_INS_SUB, A.ARM_INS_SUBW, A.ARM_INS_RSB, A.ARM_INS_ADC,
       A.ARM_INS_SBC, A.ARM_INS_RSC}
_SHIFT_INS = {A.ARM_INS_LSL, A.ARM_INS_LSR, A.ARM_INS_ASR, A.ARM_INS_ROR}
_RET_REG = {A.ARM_INS_BX, A.ARM_INS_BXJ}
_BAD_STACK = "stack-slot"
_CC_NAMES = {A.ARM_CC_EQ: "eq", A.ARM_CC_NE: "ne", A.ARM_CC_MI: "mi", A.ARM_CC_PL: "pl"}


def _cond(ins) -> bool:
    return ins.cc not in (A.ARM_CC_AL, A.ARM_CC_INVALID)


def _gpr(regs) -> set[int]:
    return {_REGNAME[r] for r in regs if r in _REGNAME}


class Evaluator:
    """Symbolic evaluation of one function; fills ``events`` and ``ret``."""

    def __init__(self, data: bytes, base: int, va: int, mode: str, insns: list):
        self.data, self.base, self.va, self.mode, self.insns = data, base, va, mode, insns
        self.alg = Alg()
        self.regs: list = []
        for n in range(16):
            if n < 4:
                src = ("arg", n)
            else:
                src = ("in", n)
            self.regs.append((var_vec(src), frozenset()))
        self.flags = None  # ("v", vec, prov) | ("cmp", vec, const, prov)
        self.events: list[_Ev] = []
        self.ret = None
        self.ret_vec = None
        self.ret_prov = frozenset()
        self.last_ld: dict[int, tuple] = {}  # addr -> (src, event index)
        self.last_st: dict[int, int] = {}
        self.flag_tokens: set = set()
        self.ram_tokens: set = set()
        self.ram_idx: list[int] = []
        self.ram_stores: list[dict] = []
        self.dynamic_ptr = False
        self.slots: dict[int, tuple] = {}
        self.sp = 0
        self.loops: list[dict] = []
        self.sp_adjust = 0
        self.in_image = lambda a: base <= a <= base + len(data) - 4

    # ---- operand helpers
    def _reg(self, r: int):
        n = _REGNAME.get(r)
        if n is None:
            raise Reject("unmodelled-register")
        if n == 15:
            raise Reject("pc-operand")
        return self.regs[n]

    def _set(self, r: int, vec, prov) -> None:
        n = _REGNAME.get(r)
        if n is None:
            raise Reject("unmodelled-register")
        if n in (13, 15):
            raise Reject("sp-or-pc-write")
        self.regs[n] = (vec, frozenset(prov))

    def _shifted(self, op, ins):
        vec, prov = self._reg(op.reg)
        t = op.shift.type
        if t == 0:
            return vec, prov
        n = op.shift.value
        if t == A.ARM_SFT_LSL:
            return self.alg.shl(vec, n), prov
        if t == A.ARM_SFT_LSR:
            return self.alg.lsr(vec, n), prov
        if t == A.ARM_SFT_ASR:
            return self.alg.asr(vec, n), prov
        if t == A.ARM_SFT_ROR:
            return self.alg.ror(vec, n), prov
        return self.alg.v_unknown(vec), prov  # register-specified shifts, RRX

    def _op2(self, op, ins):
        if op.type == A.ARM_OP_IMM:
            return const_vec(op.imm), frozenset()
        if op.type == A.ARM_OP_REG:
            return self._shifted(op, ins)
        raise Reject("operand-kind")

    # ---- address resolution
    def _mem_addr(self, ins, mem):
        """Return (address|None, base-prov, new base value|None) for a memory operand."""
        m = mem.mem
        if m.base in (A.ARM_REG_SP,) or m.index == A.ARM_REG_SP:
            raise Reject(_BAD_STACK)
        if m.base == A.ARM_REG_PC:
            return None
        bvec, bprov = self._reg(m.base)
        bc = vec_const(bvec)
        if bc is None:
            return (None, bprov, None)
        disp = m.disp
        prov = bprov
        if m.index:
            ivec, iprov = self._reg(m.index)
            ic = vec_const(ivec)
            if ic is None:
                return (None, bprov | iprov, None)
            sh = m.lshift or 0
            disp = (ic << sh) * (-1 if m.scale < 0 else 1)
            prov = bprov | iprov
        post = bool(getattr(ins, "post_index", False))
        return (bc if post else (bc + disp) & MASK32, prov, (bc, disp, post))

    def _writeback(self, ins, mem, info, ev_prov):
        if info is None or not getattr(ins, "writeback", False):
            return
        bc, disp, post = info
        step = disp
        if post:
            imms = [o.imm for o in ins.operands if o.type == A.ARM_OP_IMM]
            regs = [o for o in ins.operands if o.type == A.ARM_OP_REG]
            if imms:
                step = imms[-1]
            elif len(regs) >= 2 and ins.id in _LOADS | _STORES:
                raise Reject("post-index-register")
            else:
                step = disp
        n = _REGNAME[mem.mem.base]
        self.regs[n] = (const_vec(bc + step), frozenset(ev_prov) | {ins.address})

    # ---- loads and stores
    def _mem_ins(self, ins, idx: int, loop):
        mem = next((o for o in ins.operands if o.type == A.ARM_OP_MEM), None)
        rops = [o for o in ins.operands if o.type == A.ARM_OP_REG]
        if mem is None or not rops:
            raise Reject("memory-operand")
        rt = rops[0].reg
        iid = ins.id
        width = _SIZE[iid]
        is_load = iid in _LOADS
        if mem.mem.base == A.ARM_REG_PC:
            if not is_load or iid != A.ARM_INS_LDR:
                raise Reject("pc-relative-non-word")
            pc = (ins.address + 8) if self.mode == "arm" else ((ins.address + 4) & ~3)
            target = pc + mem.mem.disp
            if not self.in_image(target):
                raise Reject("literal-outside-image")
            word = int.from_bytes(self.data[target - self.base:target - self.base + 4], "little")
            if _REGNAME.get(rt) == 15:
                raise Reject("pc-load")
            self._set(rt, const_vec(word), {ins.address})
            return
        if mem.mem.base == A.ARM_REG_SP:
            self._stack_slot(ins, mem, rt, is_load, width)
            return
        res = self._mem_addr(ins, mem)
        addr, aprov, info = res
        if addr is not None and domains.in_device_window(addr & MASK32):
            self._device_access(ins, idx, loop, rt, rops, is_load, addr & MASK32, width, aprov)
        else:
            self._ram_access(ins, rt, is_load, width, idx, mem)
        self._writeback(ins, mem, info, aprov)

    def _device_access(self, ins, idx, loop, rt, rops, is_load, addr, width, aprov):
        if getattr(ins, "post_index", False) or getattr(ins, "writeback", False):
            raise Reject("device-access-with-writeback")
        if _REGNAME.get(rt) == 15:
            raise Reject("pc-transfer")
        if is_load:
            src = f"ld@{addr:#010x}@{ins.address:#010x}"
            vec = var_vec(src, width * 8)
            if ins.id in _SIGNED:
                vec = vec[:width * 8] + (U,) * (32 - width * 8)
            ev = _Ev(kind="R", addr=addr, site=ins.address, width=width, src=src, prov=frozenset({ins.address}),
                     idx=idx, loop=loop, addr_prov=aprov)
            self.events.append(ev)
            self.last_ld[addr] = (src, len(self.events) - 1)
            self._set(rt, vec, {ins.address})
        else:
            vec, prov = self._reg(rt)
            keep = None
            ld = self.last_ld.get(addr)
            if ld is not None and ld[1] > self.last_st.get(addr, -1):
                keep = ld[0]
            ev = _Ev(kind="W", addr=addr, site=ins.address, width=width, vec=vec, prov=frozenset(prov) | {ins.address},
                     keep_src=keep, idx=idx, loop=loop, addr_prov=aprov,
                     after_store=self.last_st.get(addr))
            self.events.append(ev)
            self.last_st[addr] = len(self.events) - 1

    def _stack_slot(self, ins, mem, rt, is_load, width) -> None:
        """Word-sized spill slots of the function's own frame (exact; anything else is rejected)."""
        if width != 4 or mem.mem.index or getattr(ins, "writeback", False) or getattr(ins, "post_index", False)                 or _REGNAME.get(rt) in (13, 15):
            raise Reject(_BAD_STACK)
        key = self.sp + mem.mem.disp
        if is_load:
            if key not in self.slots:
                raise Reject("stack-argument-read")
            vec, prov = self.slots[key]
            self._set(rt, vec, set(prov) | {ins.address})
        else:
            vec, prov = self._reg(rt)
            self.slots[key] = (vec, frozenset(prov) | {ins.address})

    def _ram_src_name(self, ins, mem) -> str:
        """Name of the value loaded from RAM at ``ins``: ``*arg<N>+<off>`` (a field of an argument object),
        ``*[<src>]+<off>`` (a field behind another loaded pointer), ``*<addr>`` (a constant address) or
        ``*[<reg>]+<off>`` (anything else). The text after ``#`` is the load site: it keeps two loads of the
        same field distinct values internally and is dropped from every printed name (:func:`_src_name`).
        """
        site = f"#{ins.address:x}"
        if mem is None:
            return f"*[?]{site}"
        m = mem.mem
        if m.base == A.ARM_REG_PC:
            return f"*[pc]{m.disp:+#x}{site}"
        if m.index:
            return f"*[{ins.reg_name(m.base)}+{ins.reg_name(m.index)}]{site}"
        bvec, _bp = self._reg(m.base)
        bsrc = {b[1] for b in bvec if isinstance(b, tuple)}
        off = f"{m.disp:+#x}"
        if len(bsrc) == 1 and all(isinstance(b, tuple) and b[2] == i for i, b in enumerate(bvec)):
            name = _src_name(next(iter(bsrc)))
            if name.startswith("arg"):
                return f"*{name}{off}{site}"
            return f"*[{name}]{off}{site}"
        c = vec_const(bvec)
        if c is not None:
            return f"*{(c + m.disp) & MASK32:#010x}{site}"
        return f"*[{ins.reg_name(m.base)}]{off}{site}"

    def _ram_access(self, ins, rt, is_load, width, idx=-1, mem=None):
        self.ram_idx.append(idx)
        if _REGNAME.get(rt) == 15:
            raise Reject("pc-transfer")
        if mem is not None and mem.mem.base != A.ARM_REG_PC:
            used = [self._reg(mem.mem.base)[0]] + ([self._reg(mem.mem.index)[0]] if mem.mem.index else [])
            if any(isinstance(b, tuple) and isinstance(b[1], str) and b[1][:1] in ("*", "l")
                   for v in used for b in v):
                self.dynamic_ptr = True
        if is_load:
            src = self._ram_src_name(ins, mem)
            vec = var_vec(src, width * 8)
            if ins.id in _SIGNED:
                vec = vec[:width * 8] + (U,) * (32 - width * 8)
            self._set(rt, vec, {ins.address})
        else:
            vec, prov = self._reg(rt)
            self.ram_tokens |= _tokens(*vec)
            dest = None
            if mem is not None and mem.mem.base != A.ARM_REG_PC and not mem.mem.index:
                bvec, _bp = self._reg(mem.mem.base)
                bsrc = {b[1] for b in bvec if isinstance(b, tuple)}
                if len(bsrc) == 1 and all(isinstance(b, tuple) and b[2] == i for i, b in enumerate(bvec)):
                    dest = f"{_src_name(next(iter(bsrc)))}{mem.mem.disp:+#x}"
                elif vec_const(bvec) is not None:
                    dest = f"@{(vec_const(bvec) + mem.mem.disp) & MASK32:#010x}"
            self.ram_stores.append({"site": ins.address, "vec": vec, "dest": dest, "width": width,
                                    "prov": frozenset(prov) | {ins.address}})

    def _dword(self, ins, idx: int) -> None:
        mem = next((o for o in ins.operands if o.type == A.ARM_OP_MEM), None)
        regs = [o.reg for o in ins.operands if o.type == A.ARM_OP_REG][:2]
        if mem is None or len(regs) != 2 or mem.mem.base in (A.ARM_REG_SP, A.ARM_REG_PC)                 or getattr(ins, "writeback", False) or getattr(ins, "post_index", False):
            raise Reject("doubleword-form")
        addr, _prov, _info = self._mem_addr(ins, mem)
        if addr is not None and domains.in_device_window(addr & MASK32):
            raise Reject("doubleword-device-access")
        self.ram_idx.append(idx)
        if ins.id == A.ARM_INS_STRD:
            for r in regs:
                self.alg.taint |= _tokens(*self._reg(r)[0])
        else:
            for r in regs:
                self._set(r, (U,) * 32, {ins.address})

    # ---- data processing
    def _dp(self, ins):
        ops = ins.operands
        regs = [o for o in ops if o.type == A.ARM_OP_REG]
        if not regs:
            raise Reject("dp-operands")
        rd = ops[0].reg
        if len(ops) == 2:
            rn_vec, rn_prov = self._reg(rd)
            o2 = ops[1]
        elif len(ops) == 3:
            if ops[1].type != A.ARM_OP_REG:
                raise Reject("dp-operands")
            rn_vec, rn_prov = self._reg(ops[1].reg)
            o2 = ops[2]
        else:
            raise Reject("dp-operands")
        v2, p2 = self._op2(o2, ins)
        prov = set(rn_prov) | set(p2) | {ins.address}
        iid = ins.id
        al = self.alg
        if iid == A.ARM_INS_AND:
            res = al.v_map2(al.b_and, rn_vec, v2)
        elif iid == A.ARM_INS_ORR:
            res = al.v_map2(al.b_or, rn_vec, v2)
        elif iid == A.ARM_INS_EOR:
            res = al.v_map2(al.b_xor, rn_vec, v2)
        elif iid == A.ARM_INS_BIC:
            res = al.v_map2(al.b_and, rn_vec, al.v_not(v2))
        elif iid == A.ARM_INS_ORN:
            res = al.v_map2(al.b_or, rn_vec, al.v_not(v2))
        else:
            f = {A.ARM_INS_ADD: lambda a, b: a + b, A.ARM_INS_ADDW: lambda a, b: a + b,
                 A.ARM_INS_SUB: lambda a, b: a - b, A.ARM_INS_SUBW: lambda a, b: a - b,
                 A.ARM_INS_RSB: lambda a, b: b - a}.get(iid)
            if f is None:  # carry-in forms
                res = al.v_unknown(rn_vec, v2)
            elif vec_const(rn_vec) == 0 and iid in (A.ARM_INS_ADD, A.ARM_INS_ADDW):
                res = v2
            elif vec_const(v2) == 0 and iid in (A.ARM_INS_ADD, A.ARM_INS_ADDW, A.ARM_INS_SUB, A.ARM_INS_SUBW):
                res = rn_vec
            else:
                res = al.arith(f, rn_vec, v2)
        self._set(rd, res, prov)
        if ins.update_flags:
            self._flags_v(res, prov)

    def _flags_v(self, vec, prov) -> None:
        self.flags = ("v", vec, frozenset(prov))
        self.flag_tokens |= _tokens(*vec)

    def _mov(self, ins):
        ops = ins.operands
        if len(ops) != 2 or ops[0].type != A.ARM_OP_REG:
            raise Reject("mov-operands")
        v, p = self._op2(ops[1], ins)
        iid = ins.id
        if iid == A.ARM_INS_MVN:
            v = self.alg.v_not(v)
        self._set(ops[0].reg, v, set(p) | {ins.address})
        if ins.update_flags:
            self._flags_v(v, set(p) | {ins.address})

    def _shift(self, ins):
        ops = ins.operands
        if len(ops) == 2 and ops[1].type == A.ARM_OP_REG and ops[1].shift.type != 0:
            # ARM-mode form: ``lsr rd, rm, #n`` carries the shift on the second operand
            res, p2 = self._shifted(ops[1], ins)
            self._set(ops[0].reg, res, set(p2) | {ins.address})
            if ins.update_flags:
                self._flags_v(res, set(p2) | {ins.address})
            return
        if len(ops) == 2:
            rn = ops[0].reg
            amt = ops[1]
        elif len(ops) == 3:
            rn = ops[1].reg
            amt = ops[2]
        else:
            raise Reject("shift-operands")
        vec, prov = self._reg(rn)
        if amt.type == A.ARM_OP_IMM:
            n = amt.imm
            f = {A.ARM_INS_LSL: self.alg.shl, A.ARM_INS_LSR: self.alg.lsr, A.ARM_INS_ASR: self.alg.asr,
                 A.ARM_INS_ROR: self.alg.ror}[ins.id]
            res = f(vec, n)
            p2 = set(prov)
        else:
            nv, np_ = self._reg(amt.reg)
            res = self.alg.v_unknown(vec, nv)
            p2 = set(prov) | set(np_)
        self._set(ops[0].reg, res, p2 | {ins.address})
        if ins.update_flags:
            self._flags_v(res, set(p2) | {ins.address})

    def _test(self, ins):
        ops = ins.operands
        if len(ops) != 2:
            raise Reject("test-operands")
        v1, p1 = self._reg(ops[0].reg)
        v2, p2 = self._op2(ops[1], ins)
        al = self.alg
        iid = ins.id
        prov = frozenset(p1) | frozenset(p2) | {ins.address}
        if iid == A.ARM_INS_TST:
            self.flags = ("v", al.v_map2(al.b_and, v1, v2), prov)
        elif iid == A.ARM_INS_CMP and vec_const(v2) == 0:
            self.flags = ("v", v1, prov)
        elif iid in (A.ARM_INS_CMP, A.ARM_INS_TEQ) and vec_const(v2) is not None:
            self.flags = ("cmp", v1, vec_const(v2), prov)
        else:
            self.flags = None
        # the tokens that flowed into the flags are consumed by them
        if self.flags is not None:
            self.flag_tokens |= _tokens(*self.flags[1])
        else:
            self.flag_tokens |= _tokens(*v1) | _tokens(*v2)

    def _bitfield(self, ins):
        ops = ins.operands
        iid = ins.id
        al = self.alg
        if iid == A.ARM_INS_UBFX:
            rd, rn, lsb, w = ops[0].reg, ops[1].reg, ops[2].imm, ops[3].imm
            vec, prov = self._reg(rn)
            res = al.lsr(vec, lsb)
            res = tuple(res[i] if i < w else 0 for i in range(32))
            self._set(rd, res, set(prov) | {ins.address})
        elif iid == A.ARM_INS_BFC:
            rd, lsb, w = ops[0].reg, ops[1].imm, ops[2].imm
            vec, prov = self._reg(rd)
            res = tuple(0 if lsb <= i < lsb + w else vec[i] for i in range(32))
            self._set(rd, res, set(prov) | {ins.address})
        elif iid == A.ARM_INS_BFI:
            rd, rn, lsb, w = ops[0].reg, ops[1].reg, ops[2].imm, ops[3].imm
            dv, dp = self._reg(rd)
            sv, sp = self._reg(rn)
            res = tuple(sv[i - lsb] if lsb <= i < lsb + w else dv[i] for i in range(32))
            self._set(rd, res, set(dp) | set(sp) | {ins.address})
        elif iid in (A.ARM_INS_UXTB, A.ARM_INS_UXTH):
            rd = ops[0].reg
            vec, prov = self._reg(ops[1].reg)
            if ops[1].shift.type != 0:
                vec = al.v_unknown(vec)
            w = 8 if iid == A.ARM_INS_UXTB else 16
            res = tuple(vec[i] if i < w else 0 for i in range(32))
            self._set(rd, res, set(prov) | {ins.address})

    # ---- stack and returns
    def _stack(self, ins) -> bool:
        iid = ins.id
        ops = ins.operands
        if iid == A.ARM_INS_PUSH:
            self.sp -= 4 * len(ops)
            return True
        if iid in (A.ARM_INS_STMDB,) and ops and ops[0].reg == A.ARM_REG_SP and getattr(ins, "writeback", False):
            self.sp -= 4 * (len(ops) - 1)
            return True
        if iid in (A.ARM_INS_SUB, A.ARM_INS_ADD, A.ARM_INS_SUBW, A.ARM_INS_ADDW) and ops and ops[0].type == A.ARM_OP_REG \
                and ops[0].reg == A.ARM_REG_SP:
            if len(ops) in (2, 3) and ops[-1].type == A.ARM_OP_IMM and (len(ops) == 2 or ops[1].reg == A.ARM_REG_SP):
                self.sp += ops[-1].imm if iid in (A.ARM_INS_ADD, A.ARM_INS_ADDW) else -ops[-1].imm
                return True
            raise Reject(_BAD_STACK)
        if iid == A.ARM_INS_STR and any(o.type == A.ARM_OP_MEM and o.mem.base == A.ARM_REG_SP for o in ops):
            mem = next(o for o in ops if o.type == A.ARM_OP_MEM)
            if mem.mem.disp == -4 and getattr(ins, "writeback", False):
                self.sp -= 4
                return True
        return False

    def _is_return(self, ins) -> bool:
        iid = ins.id
        ops = ins.operands
        regs = [o.reg for o in ops if o.type == A.ARM_OP_REG]
        if iid == A.ARM_INS_BX and regs == [A.ARM_REG_LR]:
            return True
        if iid in (A.ARM_INS_POP, A.ARM_INS_LDM) and A.ARM_REG_PC in regs:
            if iid == A.ARM_INS_LDM and regs[0] != A.ARM_REG_SP:
                return False
            return True
        if iid == A.ARM_INS_MOV and len(regs) == 2 and regs == [A.ARM_REG_PC, A.ARM_REG_LR]:
            return True
        if iid == A.ARM_INS_LDR and regs and regs[0] == A.ARM_REG_PC:
            mem = next((o for o in ops if o.type == A.ARM_OP_MEM), None)
            if mem is not None and mem.mem.base == A.ARM_REG_SP:
                return True
        return False

    def _pop(self, ins) -> None:
        if ins.id == A.ARM_INS_POP or (ins.id == A.ARM_INS_LDM and ins.operands[0].reg == A.ARM_REG_SP):
            lst = [o.reg for o in ins.operands if o.type == A.ARM_OP_REG]
            if ins.id == A.ARM_INS_LDM:
                lst = lst[1:]
            for r in lst:
                n = _REGNAME.get(r)
                if n is not None and n < 13:
                    self.regs[n] = ((U,) * 32, frozenset({ins.address}))

    # ---- driver
    def run(self) -> None:
        insns = self.insns
        n = len(insns)
        if n == 0:
            raise Reject("empty")
        if n > MAX_INSTRUCTIONS:
            raise Reject("too-long")
        pos = {i.address: k for k, i in enumerate(insns)}
        loop_start: dict[int, int] = {}
        event_mark: dict[int, int] = {}
        returned = False
        for k, ins in enumerate(insns):
            if returned:
                raise Reject("code-after-return")
            event_mark[k] = len(self.events)
            iid = ins.id
            if iid == A.ARM_INS_IT:
                raise Reject("it-block")
            if iid in (A.ARM_INS_BL, A.ARM_INS_BLX):
                raise Reject("call")
            if iid in (A.ARM_INS_B, A.ARM_INS_CBZ, A.ARM_INS_CBNZ):
                imms = [o.imm for o in ins.operands if o.type == A.ARM_OP_IMM]
                if iid != A.ARM_INS_B or not imms or not _cond(ins):
                    raise Reject("unconditional-or-forward-branch" if iid != A.ARM_INS_B or not _cond(ins)
                                 else "branch-operand")
                t = imms[-1]
                if t > ins.address:
                    raise Reject("forward-branch")
                if t not in pos:
                    raise Reject("branch-target-outside")
                self._loop(ins, k, pos[t], event_mark)
                continue
            if self._is_return(ins):
                if _cond(ins):
                    raise Reject("predicated")
                if ins.id in (A.ARM_INS_POP, A.ARM_INS_LDM):
                    self._pop(ins)
                if k != n - 1:
                    raise Reject("code-after-return")
                self.ret_vec, self.ret_prov = self._reg(A.ARM_REG_R0)
                returned = True
                continue
            if _cond(ins):
                raise Reject("predicated")
            if iid in _NOP:
                continue
            if self._stack(ins):
                continue
            if iid in _LOADS or iid in _STORES:
                self._mem_ins(ins, k, None)
            elif iid in (A.ARM_INS_MOV, A.ARM_INS_MOVS, A.ARM_INS_MOVW, A.ARM_INS_MVN):
                self._mov(ins)
            elif iid == A.ARM_INS_MOVT:
                ops = ins.operands
                vec, prov = self._reg(ops[0].reg)
                hi = ops[1].imm & 0xFFFF
                res = vec[:16] + const_vec(hi << 16)[16:]
                self._set(ops[0].reg, res, set(prov) | {ins.address})
            elif iid in _DP:
                self._dp(ins)
            elif iid in _SHIFT_INS:
                self._shift(ins)
            elif iid in (A.ARM_INS_TST, A.ARM_INS_CMP, A.ARM_INS_CMN, A.ARM_INS_TEQ):
                self._test(ins)
            elif iid in (A.ARM_INS_UBFX, A.ARM_INS_BFC, A.ARM_INS_BFI, A.ARM_INS_UXTB, A.ARM_INS_UXTH):
                self._bitfield(ins)
            elif iid in (A.ARM_INS_PKHBT, A.ARM_INS_PKHTB):
                ops = ins.operands
                rn, pn = self._reg(ops[1].reg)
                rm, pm = self._op2(ops[2], ins)
                if iid == A.ARM_INS_PKHBT:
                    res = rn[:16] + rm[16:]
                else:
                    res = rm[:16] + rn[16:]
                self._set(ops[0].reg, res, set(pn) | set(pm) | {ins.address})
            elif iid in (A.ARM_INS_LDRD, A.ARM_INS_STRD):
                self._dword(ins, k)
            elif iid in _PURE_UNKNOWN:
                reads, writes = ins.regs_access()
                in_vecs = [self.regs[x][0] for x in _gpr(reads) if x != 15]
                for r in _gpr(writes):
                    if r in (13, 15):
                        raise Reject("sp-or-pc-write")
                    self.regs[r] = (self.alg.v_unknown(*in_vecs), frozenset({ins.address}))
                self.flags = None
            else:
                raise Reject(f"unmodelled:{ins.mnemonic}")
        if not returned:
            raise Reject("no-return")

    # ---- loops
    def _loop(self, br, k: int, t: int, event_mark: dict[int, int]) -> None:
        body = self.insns[t:k + 1]
        ev0, ev1 = event_mark[t], len(self.events)
        body_ev = self.events[ev0:ev1]
        loads = [e for e in body_ev if e.kind == "R"]
        if any(e.kind == "W" for e in body_ev):
            raise Reject("store-in-loop")
        if len(loads) != 1:
            raise Reject("loop-without-single-device-load")
        if any(t <= i <= k for i in self.ram_idx):
            raise Reject("ram-access-in-loop")
        # nothing but modelled, call-free instructions in the body (guaranteed by the walk); no carried register
        written: set[int] = set()
        exposed: set[int] = set()
        for ins in body[:-1]:
            try:
                rd, wr = ins.regs_access()
            except Exception:  # pragma: no cover - capstone detail failure
                raise Reject("regs-access-unavailable")
            for r in _gpr(rd) - written:
                exposed.add(r)
            written |= _gpr(wr)
        if exposed & written:
            raise Reject("loop-carried-register")
        if self.flags is None:
            raise Reject("poll-flags-unknown")
        cc = _CC_NAMES.get(br.cc)
        if cc is None:
            raise Reject("poll-condition")
        ld = loads[0]
        fl = self.flags
        if fl[0] != "v":
            raise Reject("poll-compare")
        vec = fl[1]
        bits: list[int] = []
        for i, b in enumerate(vec):
            if b == 0:
                continue
            if isinstance(b, tuple) and b[1] == ld.src and b[2] == i:
                bits.append(i)
            elif isinstance(b, tuple) and b[1] == ld.src:
                bits.append(b[2])  # bit moved by a shift before the test: still a bit of the polled word
            else:
                raise Reject("poll-flag-source")
        if cc in ("eq", "ne"):
            mask_bits = sorted(set(b[2] for b in vec if isinstance(b, tuple)))
        else:
            b31 = vec[31]
            if not (isinstance(b31, tuple) and b31[1] == ld.src):
                raise Reject("poll-flag-source")
            mask_bits = [b31[2]]
        if not mask_bits:
            raise Reject("poll-empty-mask")
        if cc in ("eq", "ne"):
            # continues while the tested bits are all zero (eq) or while any is set (ne)
            template = "poll-until-set" if cc == "eq" else "poll-until-clear"
        else:
            template = "poll-until-clear" if cc == "mi" else "poll-until-set"
        mask = 0
        for i in mask_bits:
            mask |= 1 << i
        flag_prov = fl[2] if fl[0] == "v" else frozenset()
        ld.poll = {"template": template, "mask": mask, "branch": br.address, "loop_head": body[0].address,
                   "flag_prov": sorted(flag_prov), "cc": cc, "timeout_counter": False, "multi_bit": len(mask_bits) > 1}
        ld.consumed = "poll"
        self.flag_tokens.discard(ld.src)
        self.flags = None
        self.loops.append({"head": body[0].address, "branch": br.address})


# --------------------------------------------------------------------------- classification


def _hx(v: int) -> str:
    return f"0x{v & MASK32:08x}"


def _runs(bits: list[int]) -> list[list[int]]:
    out: list[list[int]] = []
    for b in sorted(bits):
        if out and out[-1][1] == b - 1:
            out[-1][1] = b
        else:
            out.append([b, b])
    return out


def _mask_of(bits) -> int:
    m = 0
    for b in bits:
        m |= 1 << b
    return m


def _shift_of(mask: int) -> int:
    return (mask & -mask).bit_length() - 1 if mask else 0


def _src_name(src) -> str:
    if isinstance(src, tuple):
        return f"{src[0]}{src[1]}" if src[0] in ("arg", "in") else str(src)
    return str(src).split("#", 1)[0]


def _classify_store(ev: _Ev) -> dict:
    w = ev.width * 8
    zero, one, keep, var, unk = [], [], [], [], []
    var_map: list[tuple[int, object, int]] = []
    for i in range(w):
        b = ev.vec[i]
        if b == 0:
            zero.append(i)
        elif b == 1:
            one.append(i)
        elif b == U:
            unk.append(i)
        elif b[1] == ev.keep_src and b[2] == i and ev.keep_src is not None:
            keep.append(i)
        else:
            var.append(i)
            var_map.append((i, b[1], b[2]))
    acc = {"site": _hx(ev.site), "address": _hx(ev.addr), "width": ev.width, "kind": "W"}
    if unk:
        acc.update(template="other", confidence="partial", reason="unknown-bits-in-stored-value",
                   unknown_mask=_hx(_mask_of(unk)))
        return acc
    if var:
        runs: list[dict] = []
        for dst, src, sj in var_map:
            if runs and runs[-1]["_raw"] == src and runs[-1]["dst_hi"] == dst - 1 and runs[-1]["src_hi"] == sj - 1:
                runs[-1]["dst_hi"], runs[-1]["src_hi"] = dst, sj
            else:
                runs.append({"src": _src_name(src), "_raw": src, "dst_lo": dst, "dst_hi": dst, "src_lo": sj, "src_hi": sj})
        for r in runs:
            del r["_raw"]
        acc["variable"] = runs
    forced = _mask_of(zero) | _mask_of(one)
    if not keep:
        if not var:
            acc.update(template="const-write", confidence="exact", value=_hx(_mask_of(one)),
                       mask=_hx((1 << w) - 1 if w < 32 else MASK32), direction="write")
        else:
            acc.update(template="reg-write", confidence="exact", mask=_hx(_mask_of(var) | forced), direction="write",
                       const_value=_hx(_mask_of(one)), const_mask=_hx(forced))
        return acc
    keep_mask = _mask_of(keep)
    acc["keep_mask"] = _hx(keep_mask)
    acc["direction"] = "rmw"
    changed = (1 << w) - 1 if w < 32 else MASK32
    changed &= ~keep_mask
    if changed == 0:
        acc.update(template="other", confidence="partial", reason="write-back-unchanged")
        return acc
    if var:
        tpl = "field-replace" if not forced else "read-modify-write"
    elif one and not zero:
        tpl = "field-set"
    elif zero and not one:
        tpl = "field-clear"
    else:
        tpl = "field-replace"
    acc.update(template=tpl, confidence="exact", mask=_hx(changed), shift=_shift_of(changed))
    if not var:
        acc["value"] = _hx(_mask_of(one))
    else:
        acc["const_value"] = _hx(_mask_of(one))
        acc["const_mask"] = _hx(forced)
    return acc


def _site_set(accs) -> set:
    return {a for acc in accs for a in acc["sites"]}


def analyze_function(data: bytes, base: int, rec: dict, ledger: list[dict], decoders: dict) -> dict:
    """Classify one function record (``va``, ``mode``, ``ins``) against its ledger sites.

    ``ledger`` rows carry ``site`` and ``address`` as ints. Returns the ``cpmap-fieldscan-v1`` record."""
    va, mode = rec["va"], rec["mode"]
    out = {"va": _hx(va), "mode": mode, "source": rec.get("source", "ghidra"), "n": len(rec["ins"]),
           "template": "other", "confidence": "unclassified", "accesses": [], "reason": None}
    if rec.get("confidence"):
        out["sweep_confidence"] = rec["confidence"]
    try:
        if mode not in ("arm", "thumb"):
            raise Reject("ambiguous-mode")
        stats = scan.ScanStats()
        insns = scan.decode_function(data, base, mode, rec["ins"], decoders[mode], stats)
        if len(insns) != len(rec["ins"]):
            raise Reject("undecodable")
        ev = Evaluator(data, base, va, mode, insns)
        ev.run()
        led = {(r["site"], r["address"]) for r in ledger}
        mine = {(e.site, e.addr) for e in ev.events}
        if led != mine:
            raise Reject("ledger-mismatch")
        accesses = _build_accesses(ev)
        if len(accesses) > MAX_ACCESSES:
            raise Reject("too-many-accesses")
    except Reject as r:
        out["reason"] = str(r.args[0])
        return out
    out["accesses"] = accesses
    covered = set()
    for a in accesses:
        for s in a["sites"]:
            covered.add(int(s, 16))
    ok = all(a["confidence"] == "exact" for a in accesses) and covered == {s for s, _ in led} and bool(accesses)
    if ev.dynamic_ptr:
        # a pointer read from memory or a register is dereferenced: further device accesses may be invisible
        out["dynamic_pointer_access"] = True
        ok = False
    tpls = {a["template"] for a in accesses}
    out["template"] = accesses[0]["template"] if len(tpls) == 1 else "composite"
    if ok:
        out["confidence"] = "exact"
    else:
        out["confidence"] = "partial"
        bad = [a for a in accesses if a["confidence"] != "exact"]
        out["reason"] = ("dynamic-pointer-access" if ev.dynamic_ptr else
                         (bad[0].get("reason") if bad else "uncovered-site") or "access-partial")
        if len(accesses) == 1 and bad:
            out["template"] = "other"
    return out


def _build_accesses(ev: Evaluator) -> list[dict]:
    alg_taint = ev.alg.taint
    ret_tokens: dict = defaultdict(list)  # src -> list of (out bit j, source bit i)
    if ev.ret_vec is not None:
        for j, b in enumerate(ev.ret_vec):
            if isinstance(b, tuple):
                ret_tokens[b[1]].append((j, b[2]))
    accs: list[dict] = []
    events = ev.events
    deciding_extra = {}
    # stores first (they consume their kept load)
    store_acc: dict[int, dict] = {}
    for k, e in enumerate(events):
        if e.kind != "W":
            continue
        acc = _classify_store(e)
        sites = [e.site]
        deciding = set(e.prov)
        if acc.get("keep_mask") is not None:
            ld = next((x for x in events if x.kind == "R" and x.src == e.keep_src), None)
            if ld is not None:
                if ld.consumed is not None:
                    acc.update(template="other", confidence="partial", reason="load-consumed-twice")
                ld.consumed = "rmw"
                sites.append(ld.site)
                deciding |= set(ld.prov)
                if ld.src in alg_taint or ld.src in ev.ram_tokens:
                    acc.update(template="other", confidence="partial", reason="rmw-old-value-used-elsewhere")
                elif ld.src in ret_tokens:
                    acc["r0_on_return"] = "derived from the register value"
                    deciding |= set(ev.ret_prov)
        acc["sites"] = sorted(_hx(s) for s in sites)
        acc["deciding"] = sorted(_hx(v) for v in deciding)
        acc["address_via"] = sorted(_hx(v) for v in e.addr_prov)
        acc["_ev"] = k
        store_acc[k] = acc
        accs.append(acc)
    for k, e in enumerate(events):
        if e.kind != "R" or e.consumed == "rmw":
            continue
        base = {"site": _hx(e.site), "address": _hx(e.addr), "width": e.width, "kind": "R", "direction": "read"}
        used_elsewhere = e.src in alg_taint
        outs = [st for st in ev.ram_stores if e.src in _tokens(*st["vec"])]
        if e.consumed == "poll":
            p = e.poll
            acc = dict(base, template=p["template"], confidence="exact", mask=_hx(p["mask"]),
                       shift=_shift_of(p["mask"]), polled=True, back_branch=_hx(p["branch"]),
                       loop_head=_hx(p["loop_head"]), timeout_counter=False,
                       condition=p["cc"], multi_bit=p["multi_bit"])
            used_poll = e.src in alg_taint or e.src in ev.ram_tokens
            if used_poll:
                acc.update(confidence="partial", reason="poll-value-used-elsewhere")
            elif e.src in ret_tokens:
                acc["r0_on_return"] = "derived from the polled value"
            acc["sites"] = [_hx(e.site)]
            acc["deciding"] = sorted({_hx(e.site), _hx(p["branch"]), *[_hx(v) for v in p["flag_prov"]]})
            acc["address_via"] = sorted(_hx(v) for v in e.addr_prov)
            acc["_ev"] = k
            accs.append(acc)
            continue
        # an earlier store to the same address without another store in between: read-back
        prior = e.after_store
        prior_k = None
        for j in range(k - 1, -1, -1):
            if events[j].kind == "W" and events[j].addr == e.addr:
                prior_k = j
                break
        rt = ret_tokens.get(e.src, [])
        if prior_k is not None:
            if used_elsewhere:
                acc = dict(base, template="other", confidence="partial", reason="readback-value-used")
            else:
                w = store_acc[prior_k]
                if w.get("_merged"):
                    accs.append(dict(base, template="other", confidence="partial", reason="multiple-readbacks",
                                     sites=[_hx(e.site)], deciding=[_hx(e.site)], address_via=[], _ev=k))
                    continue
                w["_merged"] = True
                acc = dict(w)
                acc.pop("_merged", None)
                acc.update(template="readback-check", write_template=w["template"], kind="W+R", readback_site=_hx(e.site),
                           direction="write+read", readback_returned=bool(rt))
                acc["sites"] = sorted(set(w["sites"]) | {_hx(e.site)})
                acc["deciding"] = sorted(set(w["deciding"]) | {_hx(e.site)})
                if w["confidence"] != "exact":
                    acc["confidence"] = "partial"
                    acc["reason"] = w.get("reason", "write-partial")
                if rt:
                    acc.update(read_mask=_hx(_mask_of([i for _j, i in rt])))
                accs.remove(w)
            acc["_ev"] = k
            accs.append(acc)
            continue
        problem = None
        src_bits: set[int] = set()
        ret_part = None
        stores_to: list[dict] = []
        deciding = {_hx(e.site)}
        if used_elsewhere:
            problem = "read-value-used-elsewhere"
        if rt and problem is None:
            sh = {i - j for j, i in rt}
            others = [b for b in ev.ret_vec if not (b == 0 or (isinstance(b, tuple) and b[1] == e.src))]
            if len(sh) != 1 or others:
                problem = "return-value-mixed"
            else:
                ret_part = {"return_shift": next(iter(sh)), "return_mask": _hx(_mask_of([j for j, _i in rt]))}
                src_bits |= {i for _j, i in rt}
                deciding |= {_hx(v) for v in ev.ret_prov}
        for st in outs if problem is None else ():
            w = st["width"] * 8
            kept = [(j, b[2]) for j, b in enumerate(st["vec"][:w]) if isinstance(b, tuple) and b[1] == e.src]
            if not kept:
                continue
            if any(not (b == 0 or (isinstance(b, tuple) and b[1] == e.src)) for b in st["vec"][:w]):
                problem = "ram-store-mixed"
                break
            sh = {i - j for j, i in kept}
            if len(sh) != 1 or st["dest"] is None:
                problem = "ram-store-unmodelled"
                break
            stores_to.append({"dest": st["dest"], "width": st["width"], "site": _hx(st["site"]),
                              "store_shift": next(iter(sh)), "store_mask": _hx(_mask_of([j for j, _i in kept]))})
            src_bits |= {i for _j, i in kept}
            deciding |= {_hx(st["site"])} | {_hx(v) for v in st["prov"]}
        if problem is None and not src_bits:
            problem = "discarded-read"
        if problem is not None:
            acc = dict(base, template="other", confidence="partial", reason=problem)
        else:
            mask = _mask_of(src_bits)
            acc = dict(base, template="field-read", confidence="exact", mask=_hx(mask), shift=_shift_of(mask))
            if ret_part:
                acc.update(ret_part)
            if stores_to:
                acc["stores_to"] = stores_to
        acc["sites"] = [_hx(e.site)]
        acc["deciding"] = sorted(deciding)
        acc["address_via"] = sorted(_hx(v) for v in e.addr_prov)
        acc["_ev"] = k
        accs.append(acc)
    accs.sort(key=lambda a: (a["_ev"], a["address"]))
    for a in accs:
        del a["_ev"]
    return accs


# --------------------------------------------------------------------------- data loading


def load_ledger(path: Path) -> dict[int, list[dict]]:
    by_fn: dict[int, list[dict]] = defaultdict(list)
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            by_fn[int(r["function"], 16)].append({"site": int(r["site"], 16), "address": int(r["address"], 16),
                                                  "kind": r["kind"], "conditional": r["conditional"]})
    return by_fn


def load_records(db: Path, functions: Path, data: bytes) -> tuple[list[dict], dict]:
    """Function records (Ghidra and sweep high/medium) that have ledger sites, in address order."""
    header, gfuncs = ghidra.load(functions)
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
        if meta.get("image_sha256") != scan.IMAGE_SHA256:
            raise RuntimeError("database does not belong to this image")
        fdom = {r[0]: r[1] for r in conn.execute("SELECT va, domain FROM functions")}
        sweep_rows = {r[0]: r for r in conn.execute(
            "SELECT s.va, s.mode, s.entry, s.confidence, e.first, e.last, e.instructions FROM sweep_functions s"
            " JOIN function_extents e ON e.va = s.va")}
    finally:
        conn.close()
    try:
        from tools.research import cpmap_sweep as sw
    except ImportError:  # pragma: no cover
        import cpmap_sweep as sw  # type: ignore
    gmap = {f["va"]: f for f in gfuncs}
    recs: list[dict] = []
    skipped = Counter()
    ext = dmask = None
    decs = make_decoders()
    for va, dom in sorted(fdom.items()):
        if va in sweep_rows:
            _va, mode, entry, conf, first, last, count = sweep_rows[va]
            if conf not in ("high", "medium"):
                skipped["sweep-low-confidence"] += 1
                recs.append({"va": va, "mode": mode, "ins": [], "source": "sweep", "confidence": conf,
                             "domain": dom, "skip": "sweep-low-confidence"})
                continue
            if ext is None:
                ext = sw.extent_mask(gfuncs, len(data), scan.IMAGE_BASE, data)
                dmask = sw.data_mask(data, scan.IMAGE_BASE)
            ins = sweep_instructions(data, scan.IMAGE_BASE, va, mode, entry, last, count, ext, dmask, decs[mode])
            if ins is None:
                recs.append({"va": va, "mode": mode, "ins": [], "source": "sweep", "confidence": conf,
                             "domain": dom, "skip": "sweep-extent-mismatch"})
                continue
            recs.append({"va": va, "mode": mode, "ins": ins, "source": "sweep", "confidence": conf, "domain": dom})
        elif va in gmap:
            g = gmap[va]
            recs.append({"va": va, "mode": g["mode"], "ins": g["ins"], "source": "ghidra", "domain": dom})
        else:
            recs.append({"va": va, "mode": "?", "ins": [], "source": "?", "domain": dom, "skip": "no-extent"})
    return recs, {"domains": fdom}


def run_scan(db: Path, ledger_path: Path, functions: Path, image: Path) -> list[dict]:
    data = image.read_bytes()
    scan.check_identity(data)
    recs, _ = load_records(db, functions, data)
    ledger = load_ledger(ledger_path)
    decs = make_decoders()
    out = []
    for rec in recs:
        led = ledger.get(rec["va"], [])
        if rec.get("skip"):
            o = {"va": _hx(rec["va"]), "mode": rec["mode"], "source": rec["source"], "n": 0, "template": "other",
                 "confidence": "unclassified", "accesses": [], "reason": rec["skip"]}
            if rec.get("confidence"):
                o["sweep_confidence"] = rec["confidence"]
        else:
            o = analyze_function(data, scan.IMAGE_BASE, rec, led, decs)
        o["domain"] = rec["domain"]
        o["sites"] = len(led)
        out.append(o)
    out.sort(key=lambda r: int(r["va"], 16))
    return out


# --------------------------------------------------------------------------- worker output


def _acc_note(acc: dict) -> str:
    t = acc["template"]
    reg = acc["address"]
    parts = [f"{t}: {reg}"]
    if t == "const-write":
        parts.append(f"value {acc['value']}")
    elif t == "reg-write":
        v = "; ".join(f"{r['src']}[{r['src_hi']}:{r['src_lo']}]->bits[{r['dst_hi']}:{r['dst_lo']}]" for r in acc.get("variable", []))
        parts.append(f"bits {acc['mask']} from {v}" + (f" const {acc['const_value']}/{acc['const_mask']}" if acc["const_mask"] != "0x00000000" else ""))
    elif t in ("field-set", "field-clear"):
        parts.append(f"mask {acc['mask']} shift {acc['shift']}")
    elif t in ("field-replace", "read-modify-write"):
        s = f"mask {acc['mask']} shift {acc['shift']}"
        if "variable" in acc:
            s += " from " + "; ".join(f"{r['src']}[{r['src_hi']}:{r['src_lo']}]->bits[{r['dst_hi']}:{r['dst_lo']}]" for r in acc["variable"])
            if acc.get("const_mask") not in (None, "0x00000000"):
                s += f" const {acc['const_value']}/{acc['const_mask']}"
        else:
            s += f" value {acc.get('value')}"
        parts.append(s)
    elif t == "field-read":
        dest = []
        if "return_mask" in acc:
            rs = acc.get("return_shift", 0)
            rm = int(acc["return_mask"], 16)
            dest.append(f"return bits {acc['return_mask']} from register bits "
                        f"{_hx(((rm << rs) if rs >= 0 else (rm >> -rs)) & MASK32)}")
        for st in acc.get("stores_to", []):
            sh = st.get("store_shift", 0)
            sm = int(st["store_mask"], 16)
            srcm = (sm << sh) if sh >= 0 else (sm >> -sh)
            dest.append(f"store {st['dest']} bits {st['store_mask']} from register bits {_hx(srcm & MASK32)}")
        parts.append(f"mask {acc['mask']} shift {acc['shift']} -> " + ", ".join(dest))
    elif t in ("poll-until-set", "poll-until-clear"):
        parts.append(f"mask {acc['mask']} shift {acc['shift']} ({'any bit' if acc['template'] == 'poll-until-set' else 'all bits'}"
                     f"{'' if acc.get('multi_bit') else ', one bit'})")
    elif t == "readback-check":
        w = acc["write_template"]
        if w == "const-write":
            parts.append(f"write value {acc['value']} then read back")
        else:
            parts.append(f"write ({w}) mask {acc.get('mask')} then read back")
    direction = acc.get("direction", "")
    parts.append(direction)
    if acc.get("polled"):
        parts.append(f"polled, loop branch {acc['back_branch']}, no timeout counter")
    return " ".join(parts)


def _func_evidence(rec: dict) -> list[str]:
    ev: list[str] = []
    for a in rec["accesses"]:
        for d in a["deciding"]:
            if d not in ev:
                ev.append(d)
    ev = ev[:EVIDENCE_CAP]
    if rec["va"] not in ev:
        ev.append(rec["va"])
    return [f"disasm:{x}" for x in ev]


def build_workers(records: list[dict], ledger_sites: dict[int, list[dict]], reg_domain: dict[int, str],
                  reg_state: dict[tuple[str, str], str]) -> dict[str, list[dict]]:
    """Worker updates per domain: exact functions, and registers whose every ledger site is exact."""
    by_dom: dict[str, list[dict]] = defaultdict(list)
    exact = {int(r["va"], 16): r for r in records if r["confidence"] == "exact"}
    for va, r in sorted(exact.items()):
        if reg_state.get(("functions", _hx(va)), "UNMAPPED") not in ("UNMAPPED", "LOCATED"):
            continue
        parts, size = [], 0
        for a in r["accesses"]:
            t = _acc_note(a)
            if size + len(t) > 820 and parts:
                parts.append(f"+{len(r['accesses']) - len(parts)} more accesses in fieldscan.jsonl")
                break
            parts.append(t)
            size += len(t) + 2
        note = "; ".join(parts)
        if len(r["accesses"]) > 1:
            note = f"{r['template']} ({len(r['accesses'])} accesses): " + note
        by_dom[r["domain"]].append({"metric": "functions", "key": _hx(va), "state": "DECODED",
                                    "evidence": _func_evidence(r), "note": note})
    # registers: every ledger site of the address must lie in an exact function access
    per_reg: dict[int, list[tuple[dict, dict]]] = defaultdict(list)
    for va, r in exact.items():
        for a in r["accesses"]:
            per_reg[int(a["address"], 16)].append((r, a))
    # cover check: ledger sites per register
    sites_of: dict[int, set[tuple[int, int]]] = defaultdict(set)
    for fva, rows in ledger_sites.items():
        for row in rows:
            sites_of[row["address"]].add((fva, row["site"]))
    for addr, items in sorted(per_reg.items()):
        covered = set()
        for r, a in items:
            for s in a["sites"]:
                if int(s, 16) and int(a["address"], 16) == addr:
                    covered.add((int(r["va"], 16), int(s, 16)))
        if not sites_of[addr] or not sites_of[addr] <= covered:
            continue
        if reg_state.get(("registers", _hx(addr)), "UNMAPPED") not in ("UNMAPPED", "LOCATED"):
            continue
        ev: list[str] = []
        notes = []
        fns = sorted({r["va"] for r, _a in items})
        for r, a in sorted(items, key=lambda x: (x[0]["va"], x[1]["site"])):
            for d in a["deciding"]:
                if d not in ev:
                    ev.append(d)
            notes.append(f"{a['template']} {_acc_detail(a)} in {r['va']}")
        ev = ev[:EVIDENCE_CAP + 2]
        ev += [f for f in fns[:2] if f not in ev]
        shown = notes[:10]
        note = "; ".join(shown) + (f"; +{len(notes) - 10} more accessors" if len(notes) > 10 else "")
        dom = reg_domain.get(addr)
        if dom is None:
            continue
        by_dom[dom].append({"metric": "registers", "key": _hx(addr), "state": "DECODED",
                            "evidence": [f"disasm:{x}" for x in ev], "note": f"{len(items)} accessor(s), all exactly classified: " + note[:850]})
    return by_dom


def _acc_detail(a: dict) -> str:
    t = a["template"]
    if t == "const-write":
        return f"value {a['value']}"
    if t in ("field-set", "field-clear", "field-read"):
        return f"mask {a['mask']} shift {a['shift']}"
    if t in ("field-replace", "read-modify-write"):
        return f"mask {a['mask']} shift {a['shift']}" + (" variable" if "variable" in a else f" value {a.get('value')}")
    if t == "reg-write":
        return f"bits {a['mask']} variable"
    if t.startswith("poll"):
        return f"mask {a['mask']} polled branch {a['back_branch']}"
    if t == "readback-check":
        return f"write ({a['write_template']}) + read back"
    return ""


# --------------------------------------------------------------------------- cli


def _atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def summarize(records: list[dict]) -> dict:
    tpl = Counter(r["template"] for r in records if r["confidence"] == "exact")
    dom = Counter(r["domain"] for r in records if r["confidence"] == "exact")
    conf = Counter(r["confidence"] for r in records)
    reasons = Counter(r.get("reason") or "-" for r in records if r["confidence"] != "exact")
    return {"functions": len(records), "by_confidence": dict(sorted(conf.items())),
            "exact_by_template": dict(sorted(tpl.items())), "exact_by_domain": dict(sorted(dom.items())),
            "top_reasons": reasons.most_common(25)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Deterministic semantic classifier for the CP accessor functions.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--image", default="artifacts/a6700-boot/cp-fw/cpapp-b.bin")
    r.add_argument("--dir", default="artifacts/analysis/cpmap")
    r.add_argument("--map-dir", default="docs/a6700-cp/cp-map")
    r.add_argument("--workers", default="artifacts/analysis/cpmap/workers/r2")
    r.add_argument("--no-workers", action="store_true")
    w = sub.add_parser("rewrite", help="regenerate the function updates of the given functions into one worker file")
    w.add_argument("functions", nargs="+", help="function VAs (hex)")
    w.add_argument("--out", required=True)
    w.add_argument("--image", default="artifacts/a6700-boot/cp-fw/cpapp-b.bin")
    w.add_argument("--dir", default="artifacts/analysis/cpmap")
    args = ap.parse_args(argv)
    t0 = time.time()
    d = Path(args.dir)
    if args.cmd == "rewrite":
        want = {_hx(int(x, 16)) for x in args.functions}
        recs = [x for x in run_scan(d / "cpmap.sqlite", d / "access-sites.jsonl", d / ghidra.FILENAME, Path(args.image))
                if x["va"] in want]
        ups = [u for ups_ in build_workers(recs, {}, {}, {}).values() for u in ups_ if u["metric"] == "functions"]
        missing = sorted(want - {u["key"] for u in ups})
        if missing:
            raise SystemExit(f"no exact function update for: {', '.join(missing)}")
        doc = {"schema": shards.WORKER_SCHEMA, "worker": "fieldscan-fix", "tool": "cpmap_fieldscan",
               "generator_schema": SCHEMA, "updates": sorted(ups, key=lambda u: u["key"])}
        _atomic(Path(args.out), json.dumps(doc, indent=1, sort_keys=True) + "\n")
        print(json.dumps({"written": args.out, "updates": len(ups)}))
        return 0
    recs = run_scan(d / "cpmap.sqlite", d / "access-sites.jsonl", d / ghidra.FILENAME, Path(args.image))
    text = "".join(json.dumps(x, sort_keys=True) + "\n" for x in recs)
    _atomic(d / "fieldscan.jsonl", text)
    summ = summarize(recs)
    print(json.dumps(summ, indent=1, sort_keys=True))
    if not args.no_workers:
        conn = sqlite3.connect(f"file:{d / 'cpmap.sqlite'}?mode=ro", uri=True)
        reg_domain = {r_[0]: r_[1] for r_ in conn.execute("SELECT address, domain FROM registers")}
        conn.close()
        state: dict[tuple[str, str], str] = {}
        try:
            for did, sh in shards.load_all(Path(args.map_dir)).items():
                for m, f, k in shards.METRIC_FIELDS:
                    if m in ("functions", "registers"):
                        for it in sh.get(f, []):
                            state[(m, str(it[k]))] = it["state"]
        except Exception as e:  # pragma: no cover
            print(f"warning: shard states unavailable ({e}); emitting without the state filter")
        ledger = load_ledger(d / "access-sites.jsonl")
        by_dom = build_workers(recs, ledger, reg_domain, state)
        out = Path(args.workers)
        written = {}
        for dom, ups in sorted(by_dom.items()):
            doc = {"schema": shards.WORKER_SCHEMA, "worker": f"fieldscan-{dom}", "tool": "cpmap_fieldscan",
                   "generator_schema": SCHEMA, "updates": ups}
            _atomic(out / f"fieldscan-{dom}.json", json.dumps(doc, indent=1, sort_keys=True) + "\n")
            written[dom] = {m: sum(1 for u in ups if u["metric"] == m) for m in ("functions", "registers")}
        print(json.dumps({"workers": written}, indent=1, sort_keys=True))
    print(f"runtime {time.time() - t0:.1f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
