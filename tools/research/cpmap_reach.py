#!/usr/bin/env python3
"""Static call-graph reachability for the CP census (``cpapp-b.bin``), label [I] static reachability.

Builds a call graph over the Ghidra functions (as exported by ``cpmap_ghidra``) and the synthetic
sweep functions of ``cpmap_sweep`` and answers: which roots reach which device page / accessor
function, at which minimum call depth. It never runs the firmware and does not state an execution
order; a path is call-graph reachability only.

Edges
  * ``direct``: ``bl`` / ``blx #imm`` targets and ``b`` / ``b<cc>`` branches that leave the function
    extent (tail calls). A target that lies in no known function is counted as ``unknown_target``.
  * ``const``: ``blx rN`` / ``bx rN`` / ``ldr pc,[...]`` whose register is a constant after a bounded
    backward evaluation (``movw/movt``, ``mov``, literal load, load from an in-image pointer word).
  * ``table``: the register is loaded from ``[base + index*stride]`` with a constant in-image base and
    an unknown index; the consecutive in-image code-pointer words at the base are all taken as targets
    (an over-approximation, at most ``TABLE_MAX`` words).
  * ``addr-taken`` (loose, reported separately): a function constant (literal or ``movw/movt``) equal to
    another function's entry; callback registration without proof of a call.
  Everything else that is an indirect transfer (``blx rN``, ``bx rN`` not ``lr``, ``ldr pc``,
  ``mov pc,rN``) is counted per function as ``unresolved_indirect``: a root's closure with such a
  site can never prove a page *unreachable*; the answer is then ``not reached statically``.

Roots: boot list 1 ``0x0066D87E``, boot list 2 ``0x0066DF42``, phase task ``0x00670172``, every static
task record entry (``task:0x..``) and every INTNO handler (``isr:0x..``). Task activation sites
(``bl 0x5E2A60`` with a constant ``r0``) are recorded as ``activates`` facts, not as call edges.

    python -m tools.research.cpmap_reach build [--rebuild-sweep]
    python -m tools.research.cpmap_reach ranking
    python -m tools.research.cpmap_reach path 0x00670172 0x0066DDF2
    python -m tools.research.cpmap_reach callers 0x0066DDF2
"""
from __future__ import annotations

import argparse
from bisect import bisect_right
from collections import deque
import json
import os
from pathlib import Path
import sqlite3
import struct
import sys

from capstone import arm as A

try:
    from tools.research import cpmap_domains as domains
    from tools.research import cpmap_ghidra as gh
    from tools.research import cpmap_scan as scan
except ImportError:  # pragma: no cover
    import cpmap_domains as domains  # type: ignore
    import cpmap_ghidra as gh  # type: ignore
    import cpmap_scan as scan  # type: ignore

DEFAULT_OUT = Path("artifacts/analysis/cpmap")
DEFAULT_MAP = Path("docs/a6700-cp/cp-map")
DEFAULT_IMAGE = Path("artifacts/a6700-boot/cp-fw/cpapp-b.bin")
SCHEMA = "cpmap-reach-v1"
SWEEP_CACHE = "reach_sweep_functions.jsonl"
SUMMARY_NAME = "reach-summary.json"
RANKING_NAME = "reach-ranking.md"

ACT_TSK = 0x005E2A60
BOOT_ROOTS = {"boot1": 0x0066D87E, "boot2": 0x0066DF42, "phase": 0x00670172}
EARLY_ROOTS = ("boot1", "boot2", "phase")
TABLE_MAX = 64
TABLE_REF_WORDS = 128
EVAL_WINDOW = 24
RETURN_REGS = {A.ARM_REG_LR}
_CLOBBER = {A.ARM_REG_R0, A.ARM_REG_R1, A.ARM_REG_R2, A.ARM_REG_R3, A.ARM_REG_R12, A.ARM_REG_LR}
_LOADS_W = {A.ARM_INS_LDR}
_CALLS = {A.ARM_INS_BL, A.ARM_INS_BLX}


def _hx(v: int) -> str:
    return f"0x{v:08x}"


# --------------------------------------------------------------------------- function map


class FunctionMap:
    """Function records with ``va``, ``mode``, ``ins`` plus containing-function lookup."""

    def __init__(self, funcs: list[dict], ends: dict[int, int]):
        self.funcs = {f["va"]: f for f in funcs}
        self.ends = ends  # va -> end address (exclusive)
        order = sorted(ends)
        self.starts = order
        self.mode = {va: self.funcs[va]["mode"] for va in order}

    def add(self, rec: dict, end: int) -> None:
        from bisect import insort
        self.funcs[rec["va"]] = rec
        self.ends[rec["va"]] = end
        self.mode[rec["va"]] = rec["mode"]
        insort(self.starts, rec["va"])

    def containing(self, addr: int) -> int | None:
        i = bisect_right(self.starts, addr) - 1
        if i < 0:
            return None
        va = self.starts[i]
        return va if addr < self.ends[va] else None


# --------------------------------------------------------------------------- evaluator


class Evaluator:
    """Bounded backward constant evaluation inside one decoded function."""

    def __init__(self, data: bytes, base: int, mode: str, insns: list, targets: set[int]):
        self.data, self.base, self.mode, self.insns, self.targets = data, base, mode, insns, targets
        self.size = len(data)
        self._wc: dict[int, int] | None = None

    def writes(self, reg: int) -> int:
        """Number of instructions of the function that write ``reg`` (single-assignment test)."""
        if self._wc is None:
            self._wc = {}
            for ins in self.insns:
                try:
                    _, w = ins.regs_access()
                except Exception:  # pragma: no cover
                    continue
                for r in w:
                    self._wc[r] = self._wc.get(r, 0) + 1
        return self._wc.get(reg, 0)

    def word(self, addr: int) -> int | None:
        off = addr - self.base
        if 0 <= off <= self.size - 4 and not addr & 3:
            return struct.unpack_from("<I", self.data, off)[0]
        return None

    def pc_literal(self, ins) -> int | None:
        for op in ins.operands:
            if op.type == A.ARM_OP_MEM and op.mem.base == A.ARM_REG_PC and op.mem.index == 0:
                pc = (ins.address + 8) if self.mode == "arm" else ((ins.address + 4) & ~3)
                return pc + op.mem.disp
        return None

    def value(self, reg: int, idx: int, depth: int = 0):
        """int constant, ``("table", base, stride)`` or ``None`` for register ``reg`` before insns[idx]."""
        if depth > 4 or reg == 0:
            return None
        single = self.writes(reg) <= 2 and reg not in _CLOBBER
        lo = max(0, idx - (80 if single else EVAL_WINDOW))
        for j in range(idx - 1, lo - 1, -1):
            ins = self.insns[j]
            if ins.id in _CALLS and reg in _CLOBBER:
                return None
            try:
                _, written = ins.regs_access()
            except Exception:  # pragma: no cover
                written = []
            if reg in written:
                return self._define(ins, j, reg, depth)
            if ins.address in self.targets and not single:
                return None
        return None

    def from_pc(self, reg: int, idx: int) -> bool:
        """True when ``reg`` was set by ``add reg, pc, #imm`` within the previous 6 instructions."""
        for j in range(idx - 1, max(0, idx - 7), -1):
            ins = self.insns[j]
            if ins.id == A.ARM_INS_ADD and len(ins.operands) >= 2 and ins.operands[0].type == A.ARM_OP_REG                     and ins.operands[0].reg == reg and ins.operands[1].type == A.ARM_OP_REG                     and ins.operands[1].reg == A.ARM_REG_PC:
                return True
        return False

    def _define(self, ins, j: int, reg: int, depth: int):
        if ins.cc not in (A.ARM_CC_AL, A.ARM_CC_INVALID) and ins.id != A.ARM_INS_BL:
            return None
        ops = ins.operands
        iid = ins.id
        if iid in (A.ARM_INS_MOVW, A.ARM_INS_MOV) and len(ops) == 2 and ops[1].type == A.ARM_OP_IMM \
                and ops[0].reg == reg:
            return ops[1].imm & 0xFFFFFFFF
        if iid == A.ARM_INS_MVN and len(ops) == 2 and ops[1].type == A.ARM_OP_IMM and ops[0].reg == reg:
            return ~ops[1].imm & 0xFFFFFFFF
        if iid == A.ARM_INS_MOVT and len(ops) == 2 and ops[1].type == A.ARM_OP_IMM and ops[0].reg == reg:
            low = self.value(reg, j, depth + 1)
            if isinstance(low, int):
                return ((ops[1].imm & 0xFFFF) << 16) | (low & 0xFFFF)
            return None
        if iid == A.ARM_INS_MOV and len(ops) == 2 and ops[1].type == A.ARM_OP_REG and ops[0].reg == reg:
            return self.value(ops[1].reg, j, depth + 1)
        if iid in (A.ARM_INS_ADD, A.ARM_INS_ADDW, A.ARM_INS_SUB, A.ARM_INS_SUBW) and len(ops) == 3 \
                and ops[0].reg == reg and ops[1].type == A.ARM_OP_REG and ops[2].type == A.ARM_OP_IMM:
            b = self.value(ops[1].reg, j, depth + 1)
            if isinstance(b, int):
                d = ops[2].imm if iid in (A.ARM_INS_ADD, A.ARM_INS_ADDW) else -ops[2].imm
                return (b + d) & 0xFFFFFFFF
            return None
        if iid == A.ARM_INS_LDR and ops and ops[0].type == A.ARM_OP_REG and ops[0].reg == reg:
            mem = next((o for o in ops if o.type == A.ARM_OP_MEM), None)
            if mem is None:
                return None
            if mem.mem.base == A.ARM_REG_PC and mem.mem.index == 0:
                lit = self.pc_literal(ins)
                return self.word(lit) if lit is not None else None
            if mem.mem.base in (0, A.ARM_REG_SP):
                return None
            b = self.value(mem.mem.base, j, depth + 1)
            if not isinstance(b, int):
                return None
            if mem.mem.index == 0:
                return self.word((b + mem.mem.disp) & 0xFFFFFFFF)
            sh = mem.shift.value if mem.shift.type == A.ARM_SFT_LSL else 0
            stride = 1 << sh
            return ("table", (b + mem.mem.disp) & 0xFFFFFFFF, stride if stride >= 4 else 4)
        return None


# --------------------------------------------------------------------------- extraction


def decode_all(data: bytes, base: int, funcs: list[dict]):
    """Yield ``(func_record, decoded instructions)``; ambiguous/empty functions yield no instructions."""
    dec = scan._make_decoders()
    stats = scan.ScanStats()
    for rec in funcs:
        mode, addrs = rec["mode"], rec["ins"]
        if not addrs or mode not in ("arm", "thumb"):
            yield rec, []
            continue
        yield rec, scan.decode_function(data, base, mode, addrs, dec[mode], stats)


def compute_ends(data: bytes, base: int, funcs: list[dict]) -> tuple[dict[int, int], dict[int, list]]:
    ends: dict[int, int] = {}
    decoded: dict[int, list] = {}
    for rec, insns in decode_all(data, base, funcs):
        decoded[rec["va"]] = insns
        if insns:
            last = insns[-1]
            ends[rec["va"]] = max(last.address + last.size, rec["va"] + 2)
        else:
            ends[rec["va"]] = rec["va"] + (4 if rec["mode"] == "arm" else 2)
    return ends, decoded


def _internal_targets(insns: list) -> set[int]:
    out = set()
    for ins in insns:
        if ins.id in (A.ARM_INS_B, A.ARM_INS_CBZ, A.ARM_INS_CBNZ):
            for op in ins.operands:
                if op.type == A.ARM_OP_IMM:
                    out.add(op.imm & 0xFFFFFFFF)
    return out


def extract(data: bytes, base: int, fmap: FunctionMap, decoded: dict[int, list], entry_sets, act_tsk: int = ACT_TSK,
            only: list[int] | None = None):
    """Return ``(edges, indirect, act_sites, per_function)``."""
    edges: list[tuple] = []     # (src, dst, kind, site)
    indirect: list[tuple] = []  # (fn, site, kind, resolved, targets)
    acts: list[tuple] = []      # (fn, site, task_id)
    per_fn: dict[int, dict] = {}
    thumb_entries, arm_entries = entry_sets
    for va in (fmap.starts if only is None else only):
        insns = decoded.get(va) or []
        fn = fmap.funcs[va]
        st = {"unresolved": 0, "unknown_target": 0, "direct": 0, "resolved_indirect": 0, "switch": 0}
        per_fn[va] = st
        if not insns:
            continue
        mode = fn["mode"]
        end = fmap.ends[va]
        ev = Evaluator(data, base, mode, insns, _internal_targets(insns))
        movw: dict[int, int] = {}
        for idx, ins in enumerate(insns):
            iid = ins.id
            ops = ins.operands
            # address-taken constants (loose layer)
            cand = None
            if iid == A.ARM_INS_LDR and ops and ops[0].type == A.ARM_OP_REG:
                lit = ev.pc_literal(ins)
                if lit is not None:
                    cand = ev.word(lit)
            elif iid == A.ARM_INS_MOVW and len(ops) == 2 and ops[1].type == A.ARM_OP_IMM:
                movw[ops[0].reg] = ops[1].imm & 0xFFFF
            elif iid == A.ARM_INS_MOVT and len(ops) == 2 and ops[1].type == A.ARM_OP_IMM and ops[0].reg in movw:
                cand = ((ops[1].imm & 0xFFFF) << 16) | movw[ops[0].reg]
            if cand is not None:
                t = (cand - 1) if cand & 1 else cand
                if (cand & 1 and t in thumb_entries) or (not cand & 1 and t in arm_entries):
                    if t != va:
                        edges.append((va, t, "addr-taken", ins.address))
                elif not cand & 3 and base <= cand < base + len(data) - 4 and fmap.containing(cand) is None:
                    seen: set[int] = set()
                    gap = 0
                    for k in range(TABLE_REF_WORDS):
                        w = ev.word(cand + 4 * k)
                        d = _is_code_ptr(fmap, w)
                        if d is not None:
                            seen.add(d)
                            gap = 0
                        else:
                            gap += 1
                            if gap >= 3:
                                break
                    for d in sorted(seen):
                        if d != va:
                            edges.append((va, d, "addr-taken", ins.address))
            # direct calls / tail branches
            if iid in _CALLS or iid == A.ARM_INS_B:
                imm = [o.imm & 0xFFFFFFFF for o in ops if o.type == A.ARM_OP_IMM]
                if imm:
                    tgt = imm[0]
                    if iid == A.ARM_INS_B and va <= tgt < end:
                        continue
                    kind = "direct" if iid in _CALLS else "tail"
                    st["direct"] += 1
                    dst = fmap.containing(tgt)
                    if dst is None:
                        st["unknown_target"] += 1
                        tmode = mode
                        if iid == A.ARM_INS_BLX:
                            tmode = "arm" if mode == "thumb" else "thumb"
                        indirect.append((va, ins.address, "unknown-target", 0, [tgt, tmode]))
                    else:
                        edges.append((va, dst, kind, ins.address))
                        if tgt == act_tsk and iid in _CALLS:
                            r0 = ev.value(A.ARM_REG_R0, idx)
                            if isinstance(r0, int):
                                acts.append((va, ins.address, r0))
                    continue
            # indirect transfers
            ind_reg = None
            kind = None
            if iid == A.ARM_INS_BLX and ops and ops[0].type == A.ARM_OP_REG:
                ind_reg, kind = ops[0].reg, "blx-reg"
            elif iid == A.ARM_INS_BX and ops and ops[0].type == A.ARM_OP_REG and ops[0].reg != A.ARM_REG_LR:
                ind_reg, kind = ops[0].reg, "bx-reg"
            elif iid in (A.ARM_INS_LDR, A.ARM_INS_MOV) and ops and ops[0].type == A.ARM_OP_REG \
                    and ops[0].reg == A.ARM_REG_PC:
                if iid == A.ARM_INS_MOV and len(ops) == 2 and ops[1].type == A.ARM_OP_REG:
                    if ops[1].reg == A.ARM_REG_LR:
                        continue
                    ind_reg, kind = ops[1].reg, "mov-pc"
                elif iid == A.ARM_INS_LDR:
                    kind = "ldr-pc"
                    if any(o.type == A.ARM_OP_MEM and o.mem.base == A.ARM_REG_SP for o in ops):
                        continue  # return through a stack slot
                    # a synthesized load into pc: evaluate as a load of the memory operand
                    mem = next((o for o in ops if o.type == A.ARM_OP_MEM), None)
                    tv = None
                    if mem is not None and (mem.mem.base == A.ARM_REG_PC or (mem.mem.index != 0 and (
                            ev.from_pc(mem.mem.base, idx) or ev.from_pc(mem.mem.index, idx)))):
                        if mem.mem.index == 0:  # ``ldr pc,[pc,#d]``: a veneer; the target is the literal word
                            lit = ev.pc_literal(ins)
                            tv = ev.word(lit) if lit is not None else None
                        else:  # ARM jump table: stays inside the function
                            st["switch"] += 1
                            continue
                    elif mem is not None and mem.mem.base != 0:
                        b = ev.value(mem.mem.base, idx)
                        if isinstance(b, int) and mem.mem.index == 0:
                            tv = ev.word((b + mem.mem.disp) & 0xFFFFFFFF)
                        elif isinstance(b, int):
                            tv = ("table", (b + mem.mem.disp) & 0xFFFFFFFF, 4)
                    _record_indirect(va, ins, kind, tv, fmap, edges, indirect, st, ev)
                    continue
            elif iid in (A.ARM_INS_TBB, A.ARM_INS_TBH):
                st["switch"] += 1
                continue
            if ind_reg is not None:
                tv = ev.value(ind_reg, idx)
                _record_indirect(va, ins, kind, tv, fmap, edges, indirect, st, ev)
    return edges, indirect, acts, per_fn


def _is_code_ptr(fmap: FunctionMap, v) -> int | None:
    if not isinstance(v, int) or v < 0x1000:
        return None
    return fmap.containing(v & ~1)


def _record_indirect(va, ins, kind, tv, fmap, edges, indirect, st, ev) -> None:
    site = ins.address
    if isinstance(tv, int):
        dst = _is_code_ptr(fmap, tv)
        if dst is not None:
            edges.append((va, dst, "const", site))
            indirect.append((va, site, kind, 1, [tv & ~1]))
            st["resolved_indirect"] += 1
            return
    elif isinstance(tv, tuple) and tv[0] == "table":
        _, tb, stride = tv
        targets = []
        for k in range(TABLE_MAX):
            w = ev.word(tb + k * stride)
            dst = _is_code_ptr(fmap, w)
            if dst is None or (w is not None and fmap.containing(w & ~1) is None):
                break
            targets.append(dst)
        if targets:
            for d in sorted(set(targets)):
                edges.append((va, d, "table", site))
            indirect.append((va, site, kind, 1, sorted(set(targets))))
            st["resolved_indirect"] += 1
            return
    st["unresolved"] += 1
    indirect.append((va, site, kind, 0, []))


# --------------------------------------------------------------------------- discovery

DISC_MAX_SPAN = 0x4000
DISC_MIN_INS = 3
_TERMINATING = {A.ARM_INS_BX, A.ARM_INS_BXJ}


def discover(data: bytes, base: int, va: int, mode: str, md, starts: set[int]) -> dict | None:
    """Bounded recursive descent for code that neither Ghidra nor the sweep made a function.

    Follows intra-function branches, stops at an unconditional terminator, an undecodable word or another
    function's entry (a fall-through into it is not an edge). Returns a record with ``source = disc`` or
    ``None`` when fewer than ``DISC_MIN_INS`` instructions decode on a clean path.
    """
    size = len(data)
    align = 1 if mode == "thumb" else 3
    if va & align or not (base <= va < base + size - 3):
        return None
    visited: dict[int, int] = {}
    work = [va]
    while work:
        a = work.pop()
        it_left = 0
        while a not in visited:
            if a != va and a in starts:
                break
            off = a - base
            if not (0 <= off <= size - 4) or a - va > DISC_MAX_SPAN:
                break
            ins = next(md.disasm(data[off:off + 4], a, 1), None)
            if ins is None or ins.id == 0:
                break
            visited[a] = ins.size
            ops = ins.operands
            cond = ins.cc not in (A.ARM_CC_AL, A.ARM_CC_INVALID) or it_left > 0
            if ins.id == A.ARM_INS_IT:
                it_left = len(ins.mnemonic) - 1
                a += ins.size
                continue
            if it_left > 0:
                it_left -= 1
            imms = [o.imm & 0xFFFFFFFF for o in ops if o.type == A.ARM_OP_IMM]
            regs = [o.reg for o in ops if o.type == A.ARM_OP_REG]
            nxt = a + ins.size
            if ins.id in (A.ARM_INS_B, A.ARM_INS_CBZ, A.ARM_INS_CBNZ) and imms:
                t = imms[-1]
                if va <= t < va + DISC_MAX_SPAN and not t & align:
                    work.append(t)
                if ins.id == A.ARM_INS_B and not cond:
                    break
                a = nxt
                continue
            if ins.id in (A.ARM_INS_TBB, A.ARM_INS_TBH):
                break
            ret = (ins.id in (A.ARM_INS_POP, A.ARM_INS_LDM, A.ARM_INS_LDMDB) and A.ARM_REG_PC in regs)                 or (ins.id in _TERMINATING and regs)                 or (ins.id in (A.ARM_INS_MOV, A.ARM_INS_LDR) and regs and regs[0] == A.ARM_REG_PC)
            if ret and not cond:
                break
            a = nxt
    if len(visited) < DISC_MIN_INS:
        return None
    ins_list = sorted(visited)
    return {"va": va, "mode": mode, "ins": ins_list, "n": len(ins_list), "source": "disc",
            "end": max(a + visited[a] for a in ins_list)}


# --------------------------------------------------------------------------- roots


def build_roots(data: bytes, base: int, fmap: FunctionMap) -> list[dict]:
    roots = []
    for name, va in BOOT_ROOTS.items():
        roots.append({"name": name, "kind": "boot", "entry": va, "fn": fmap.containing(va)})
    for t in scan.read_task_table(data, base):
        if t.entry:
            roots.append({"name": f"task:0x{t.task_id:02x}", "kind": "task", "entry": t.entry,
                          "fn": fmap.containing(t.entry), "prio": t.prio})
    for s in scan.read_intno_table(data, base):
        if s.handler:
            roots.append({"name": f"isr:0x{s.intid:02x}", "kind": "isr", "entry": s.handler,
                          "fn": fmap.containing(s.handler)})
    return roots


def bfs(adj: dict[int, list[int]], start: int):
    depth = {start: 0}
    parent: dict[int, int] = {}
    q = deque([start])
    while q:
        u = q.popleft()
        for v in adj.get(u, ()):
            if v not in depth:
                depth[v] = depth[u] + 1
                parent[v] = u
                q.append(v)
    return depth, parent


def path_to(parent: dict[int, int], start: int, node: int) -> list[int]:
    out = [node]
    while out[-1] != start:
        out.append(parent[out[-1]])
    return out[::-1]


# --------------------------------------------------------------------------- build


def _load_sweep(data: bytes, ghidra_funcs: list[dict], out_dir: Path, rebuild: bool) -> list[dict]:
    cache = out_dir / SWEEP_CACHE
    if cache.exists() and not rebuild:
        with cache.open(encoding="utf-8") as fh:
            head = json.loads(fh.readline())
            if head.get("image_sha256") == scan.IMAGE_SHA256:
                return [json.loads(line) for line in fh]
    _, synth, _ = scan.scan_with_sweep(data, ghidra_funcs)
    tmp = cache.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        fh.write(json.dumps({"schema": "cpmap-reach-sweep-v1", "image_sha256": scan.IMAGE_SHA256}) + "\n")
        for f in synth:
            fh.write(json.dumps({"va": f["va"], "mode": f["mode"], "ins": f["ins"], "n": f["n"],
                                 "source": "sweep"}, sort_keys=True) + "\n")
    os.replace(tmp, cache)
    return synth


class Graph:
    """In-memory call graph assembled from extraction results."""

    def __init__(self, fmap: FunctionMap, edges, indirect, acts, per_fn, sweep_vas: set[int]):
        self.fmap, self.edges, self.indirect, self.acts, self.per_fn = fmap, edges, indirect, acts, per_fn
        self.sweep_vas = sweep_vas
        self.strict: dict[int, list[int]] = {}
        self.loose: dict[int, list[int]] = {}
        for s, d, k, _site in edges:
            tgt = self.loose if k == "addr-taken" else self.strict
            tgt.setdefault(s, []).append(d)
        for adj in (self.strict, self.loose):
            for s in adj:
                adj[s] = sorted(set(adj[s]))
        self.loose_all = {s: sorted(set(self.strict.get(s, []) + self.loose.get(s, [])))
                          for s in set(self.strict) | set(self.loose)}

    def closure_unresolved(self, depth: dict[int, int]) -> int:
        return sum(self.per_fn[v]["unresolved"] + self.per_fn[v]["unknown_target"] for v in depth if v in self.per_fn)

    def callers(self, target: int, kinds=None) -> list[tuple[int, str, int]]:
        return sorted({(s, k, site) for s, d, k, site in self.edges if d == target and (kinds is None or k in kinds)})


def analyse(graph: Graph, roots: list[dict], accessors: dict[int, set[int]]):
    """Per root BFS; returns reach rows, per-root stats and a ``fn -> {root: depth}`` dict for accessors."""
    all_acc = set().union(*accessors.values()) if accessors else set()
    reach_rows: list[tuple] = []
    fn_rows: list[tuple] = []
    stats = {}
    page_best: dict[int, dict[str, dict]] = {p: {} for p in accessors}
    for r in roots:
        fn = r["fn"]
        if fn is None:
            stats[r["name"]] = {"entry": r["entry"], "fn": None, "closure": 0, "unresolved": 0, "note": "entry not in a function"}
            continue
        depth, parent = bfs(graph.strict, fn)
        un = graph.closure_unresolved(depth)
        stats[r["name"]] = {"entry": r["entry"], "fn": fn, "closure": len(depth), "unresolved": un}
        for f in all_acc & depth.keys():
            fn_rows.append((f, r["name"], depth[f]))
        for page, fns in accessors.items():
            hit = [(depth[f], f) for f in fns if f in depth]
            if not hit:
                continue
            d, f = min(hit)
            pth = path_to(parent, fn, f)
            pu = sum(graph.per_fn[x]["unresolved"] + graph.per_fn[x]["unknown_target"] for x in pth if x in graph.per_fn)
            reach_rows.append((r["name"], page, f, d, pu, len(pth)))
            page_best[page][r["name"]] = {"depth": d, "accessor": f, "path_unresolved": pu}
    return reach_rows, fn_rows, stats, page_best


def early_depths(graph: Graph, roots: list[dict], accessors: dict[int, set[int]]):
    """Loose BFS (strict + addr-taken edges) from the early roots, for pages the strict layer misses."""
    out: dict[int, dict[str, int]] = {p: {} for p in accessors}
    by_name = {r["name"]: r for r in roots}
    for name in EARLY_ROOTS:
        fn = by_name.get(name, {}).get("fn")
        if fn is None:
            continue
        depth, _ = bfs(graph.loose_all, fn)
        for page, fns in accessors.items():
            d = [depth[f] for f in fns if f in depth]
            if d:
                out[page][name] = min(d)
    return out


def summarize(page_best, loose, stats, graph: Graph, pages_meta: dict[int, dict]):
    summary = {}
    for page in sorted(page_best):
        best = page_best[page]
        roots = sorted(best, key=lambda n: (best[n]["depth"], n))
        early = {n: best[n]["depth"] for n in EARLY_ROOTS if n in best}
        entry = {"roots": [f"{n}@{best[n]['depth']}" for n in roots],
                 "min_depth": best[roots[0]]["depth"] if roots else None,
                 "boot_depth": early}
        if early:
            first = min(early, key=lambda n: (early[n], EARLY_ROOTS.index(n)))
            entry["early_boot"] = "yes"
            entry["unresolved_indirect"] = stats[first]["unresolved"]
            entry["path_unresolved"] = best[first]["path_unresolved"]
            entry["reach"] = "reached"
        else:
            un = max((stats[n]["unresolved"] for n in EARLY_ROOTS if n in stats), default=0)
            entry["early_boot"] = "unknown" if (un or loose[page]) else "no"
            entry["unresolved_indirect"] = un
            entry["reach"] = "reached from tasks/ISRs only" if roots else "not reached statically"
            if loose[page]:
                entry["loose_boot_depth"] = loose[page]
        summary[f"0x{page:08x}"] = entry
    return summary


def _accessors_from_db(db: sqlite3.Connection) -> dict[int, set[int]]:
    out: dict[int, set[int]] = {}
    for page, fn in db.execute("SELECT DISTINCT page, function_va FROM sites"):
        out.setdefault(page, set()).add(fn)
    for (page,) in db.execute("SELECT page FROM declared_pages"):
        out.setdefault(page, set())
    return out


SCHEMA_SQL = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE nodes (va INTEGER PRIMARY KEY, mode TEXT, source TEXT, unresolved INTEGER, unknown_target INTEGER,
                    resolved_indirect INTEGER, direct INTEGER);
CREATE TABLE edges (src INTEGER, dst INTEGER, kind TEXT, site INTEGER);
CREATE TABLE indirect (fn INTEGER, site INTEGER, kind TEXT, resolved INTEGER, targets TEXT);
CREATE TABLE act_tsk (fn INTEGER, site INTEGER, task_id INTEGER);
CREATE TABLE roots (name TEXT PRIMARY KEY, kind TEXT, entry INTEGER, fn INTEGER, closure INTEGER, unresolved INTEGER);
CREATE TABLE reach (root TEXT, page INTEGER, accessor INTEGER, depth INTEGER, path_unresolved INTEGER, path_len INTEGER);
CREATE TABLE fn_reach (fn INTEGER, root TEXT, depth INTEGER);
CREATE INDEX edges_dst ON edges(dst);
CREATE INDEX edges_src ON edges(src);
CREATE INDEX reach_page ON reach(page);
CREATE INDEX fn_reach_fn ON fn_reach(fn);
"""


def root_seeds(data: bytes, base: int) -> list[tuple[int, str]]:
    out = [(va, "thumb") for va in BOOT_ROOTS.values()]
    out += [(t.entry, t.mode) for t in scan.read_task_table(data, base) if t.entry]
    out += [(x.handler, x.mode) for x in scan.read_intno_table(data, base) if x.handler]
    return out


def grow(data: bytes, base: int, fmap: FunctionMap, decoded: dict, edges: list, indirect: list, acts: list,
         per_fn: dict, entry_sets, seeds: list[tuple[int, str]], max_rounds: int = 8) -> int:
    """Add ``disc`` functions for root entries and direct-call targets outside every known function.

    Each round discovers the pending targets, extracts the new functions, then turns the earlier
    ``unknown-target`` records that now fall into a function into ``direct`` edges. Returns the number
    of discovered functions."""
    mds = scan._make_decoders()
    tried: set[tuple[int, str]] = set()
    added = 0
    for _ in range(max_rounds):
        pend = {(va, m) for va, m in seeds if fmap.containing(va) is None}
        pend |= {(r[4][0], r[4][1]) for r in indirect if r[2] == "unknown-target" and fmap.containing(r[4][0]) is None}
        pend -= tried
        new = []
        starts = set(fmap.starts)
        for va, mode in sorted(pend):
            tried.add((va, mode))
            if fmap.containing(va) is not None:
                continue
            rec = discover(data, base, va, mode, mds[mode], starts)
            if rec is None:
                continue
            end = rec.pop("end")
            fmap.add(rec, end)
            insns = scan.decode_function(data, base, mode, rec["ins"], mds[mode], scan.ScanStats())
            decoded[va] = insns
            (entry_sets[0] if mode == "thumb" else entry_sets[1]).add(va)
            new.append(va)
            starts.add(va)
        # resolve earlier unknown-target records
        keep = []
        for r in indirect:
            if r[2] == "unknown-target":
                dst = fmap.containing(r[4][0])
                if dst is not None:
                    edges.append((r[0], dst, "direct", r[1]))
                    per_fn[r[0]]["unknown_target"] -= 1
                    continue
            keep.append(r)
        indirect[:] = keep
        if not new:
            break
        added += len(new)
        e2, i2, a2, p2 = extract(data, base, fmap, decoded, entry_sets, ACT_TSK, only=new)
        edges.extend(e2)
        indirect.extend(i2)
        acts.extend(a2)
        per_fn.update(p2)
    return added


def build(image: Path, out_dir: Path, map_dir: Path, rebuild_sweep: bool = False) -> dict:
    data = image.read_bytes()
    scan.check_identity(data)
    _, ghidra_funcs = gh.load(out_dir / gh.FILENAME)
    synth = _load_sweep(data, ghidra_funcs, out_dir, rebuild_sweep)
    funcs = sorted(ghidra_funcs + synth, key=lambda f: f["va"])
    base = scan.IMAGE_BASE
    ends, decoded = compute_ends(data, base, funcs)
    fmap = FunctionMap(funcs, ends)
    thumb_e = {va for va in fmap.starts if fmap.mode[va] == "thumb"}
    arm_e = {va for va in fmap.starts if fmap.mode[va] == "arm"}
    edges, indirect, acts, per_fn = extract(data, base, fmap, decoded, (thumb_e, arm_e))
    seeds = root_seeds(data, base)
    n_disc = grow(data, base, fmap, decoded, edges, indirect, acts, per_fn, (thumb_e, arm_e), seeds)
    graph = Graph(fmap, edges, indirect, acts, per_fn, {f["va"] for f in synth})
    roots = build_roots(data, base, fmap)
    db_path = out_dir / "cpmap.sqlite"
    src = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    accessors = _accessors_from_db(src)
    reach_rows, fn_rows, stats, page_best = analyse(graph, roots, accessors)
    loose = early_depths(graph, roots, accessors)
    summary = summarize(page_best, loose, stats, graph, {})
    # task activations by early roots
    act_by_root = {}
    for name in EARLY_ROOTS:
        r = next(x for x in roots if x["name"] == name)
        if r["fn"] is None:
            continue
        depth, _ = bfs(graph.strict, r["fn"])
        act_by_root[name] = sorted({tid for f, _s, tid in acts if f in depth})
    ref = out_dir / "reach.sqlite"
    tmp = out_dir / "reach.sqlite.tmp"
    if tmp.exists():
        tmp.unlink()
    conn = sqlite3.connect(tmp)
    conn.executescript(SCHEMA_SQL)
    conn.executemany("INSERT INTO meta VALUES (?,?)", [
        ("schema", SCHEMA), ("image_sha256", scan.IMAGE_SHA256), ("functions", str(len(fmap.starts))),
        ("edges", str(len(edges))), ("label", "[I] static reachability, not an execution order")])
    conn.executemany("INSERT INTO nodes VALUES (?,?,?,?,?,?,?)", [
        (va, fmap.mode[va], fmap.funcs[va].get("source", "ghidra"), per_fn[va]["unresolved"],
         per_fn[va]["unknown_target"], per_fn[va]["resolved_indirect"], per_fn[va]["direct"]) for va in fmap.starts])
    conn.executemany("INSERT INTO edges VALUES (?,?,?,?)", edges)
    conn.executemany("INSERT INTO indirect VALUES (?,?,?,?,?)",
                     [(a, b, c, d, json.dumps(e)) for a, b, c, d, e in indirect])
    conn.executemany("INSERT INTO act_tsk VALUES (?,?,?)", acts)
    conn.executemany("INSERT INTO roots VALUES (?,?,?,?,?,?)", [
        (r["name"], r["kind"], r["entry"], r["fn"], stats[r["name"]]["closure"], stats[r["name"]]["unresolved"])
        for r in roots])
    conn.executemany("INSERT INTO reach VALUES (?,?,?,?,?,?)", reach_rows)
    conn.executemany("INSERT INTO fn_reach VALUES (?,?,?)", fn_rows)
    conn.commit()
    conn.close()
    os.replace(tmp, ref)
    ind_counts = _indirect_counts(indirect)
    report = {
        "schema": SCHEMA, "image_sha256": scan.IMAGE_SHA256,
        "functions": len(fmap.starts), "ghidra_functions": len(ghidra_funcs), "sweep_functions": len(synth), "discovered_functions": n_disc,
        "edges": {k: sum(1 for e in edges if e[2] == k) for k in ("direct", "tail", "const", "table", "addr-taken")},
        "indirect_sites": ind_counts, "roots": len(roots),
        "roots_without_function": [r["name"] for r in roots if r["fn"] is None],
        "act_tsk_sites": len(acts), "act_tsk_by_early_root": {k: [f"0x{t:02x}" for t in v] for k, v in act_by_root.items()},
        "pages": len(summary), "pages_early_boot": sum(1 for v in summary.values() if v["early_boot"] == "yes"),
        "root_closures": {n: stats[n] for n in EARLY_ROOTS},
    }
    meta = {"schema": SCHEMA, "image_sha256": scan.IMAGE_SHA256, "label": "[I] static reachability, not an execution order",
            "roots": {n: {"entry": _hx(stats[n]["entry"]), "closure": stats[n]["closure"],
                          "unresolved": stats[n]["unresolved"]} for n in EARLY_ROOTS},
            "report": {k: v for k, v in report.items() if k not in ("root_closures",)}}
    out_json = {"meta": meta, "pages": summary}
    tmpj = map_dir / (SUMMARY_NAME + ".tmp")
    tmpj.write_text(json.dumps(out_json, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmpj, map_dir / SUMMARY_NAME)
    (out_dir / "reach_report.json").write_text(json.dumps(report, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    report["sim_priority"] = sim_priority(out_dir, map_dir)
    return report


def _indirect_counts(indirect) -> dict:
    out: dict[str, int] = {"total": 0, "resolved": 0, "unresolved": 0, "unknown-target-call": 0}
    for _fn, _site, kind, resolved, _t in indirect:
        if kind == "unknown-target":
            out["unknown-target-call"] += 1
            continue
        out["total"] += 1
        out["resolved" if resolved else "unresolved"] += 1
        out[f"{kind}:{'resolved' if resolved else 'unresolved'}"] = out.get(f"{kind}:{'resolved' if resolved else 'unresolved'}", 0) + 1
    out["resolution_rate"] = round(out["resolved"] / out["total"], 4) if out["total"] else 0.0
    return out


# --------------------------------------------------------------------------- simulator priority

SIM_NAME = "sim-priority.json"


OVERRIDES_NAME = "p0-overrides.json"


def load_p0_overrides(map_dir: Path) -> dict:
    """Declared P0 items (INTIDs/tasks/functions) with reason and evidence, from p0-overrides.json."""
    path = map_dir / OVERRIDES_NAME
    if not path.exists():
        return {}
    doc = json.loads(path.read_text(encoding="utf-8"))
    out = {}
    for it in doc.get("items", []):
        if not (it.get("key") and it.get("reason") and it.get("evidence")):
            raise ValueError(f"p0 override needs key, reason and evidence: {it}")
        out[it["key"]] = {"sim_priority": "P0", "kind": it.get("kind", ""), "reason": it["reason"],
                          "evidence": list(it["evidence"])}
    return out


def sim_priority(out_dir: Path, map_dir: Path) -> dict:
    """Class P0..P3 for every census page (owner rule of 2026-12-02; IDs and addresses only).

    P0: model unmapped/partial AND (reached from boot list 1/2 or the phase task, OR a poll/wait candidate,
    OR touched by an ISR whose INTID has no modelled source). P1: unmapped/partial otherwise. P2: opt-in or
    mapped with a poll/wait candidate (whether the model already serves it is not known from the census).
    P3: the rest. All reach facts are [I] static call-graph reachability.
    """
    try:
        from tools.research import cpmap_shards as shards
    except ImportError:  # pragma: no cover
        import cpmap_shards as shards  # type: ignore
    intid_model = {}
    for sh in shards.load_all(map_dir).values():
        for it in sh.get("intids", []):
            intid_model[int(it["key"].split(":")[1], 16)] = it.get("model", "none")
    cdb = sqlite3.connect(f"file:{out_dir / 'cpmap.sqlite'}?mode=ro", uri=True)
    rdb = sqlite3.connect(f"file:{out_dir / 'reach.sqlite'}?mode=ro", uri=True)
    summary = json.loads((map_dir / SUMMARY_NAME).read_text(encoding="utf-8"))["pages"]
    isr_pages: dict[int, set[int]] = {}
    for root, page in rdb.execute("SELECT root, page FROM reach WHERE root LIKE 'isr:%'"):
        isr_pages.setdefault(page, set()).add(int(root.split(":")[1], 16))
    polls = {}
    for (addr,) in cdb.execute("SELECT address FROM polls"):
        polls[addr & ~0xFFF] = polls.get(addr & ~0xFFF, 0) + 1
    pages = {}
    counts = {"P0": 0, "P1": 0, "P2": 0, "P3": 0}
    for page, domain, model in cdb.execute("SELECT page, domain, model_status FROM pages ORDER BY page"):
        sm = summary.get(_hx(page), {})
        early = sm.get("early_boot") == "yes"
        npoll = polls.get(page, 0)
        isrs = sorted(isr_pages.get(page, ()))
        unmod = [i for i in isrs if intid_model.get(i, "none") != "raised"]
        reasons = []
        if early:
            reasons.append("early-boot-reach:" + ",".join(f"{k}@{v}" for k, v in sorted(sm["boot_depth"].items())))
        loose_early = sm.get("loose_boot_depth") or {}
        if loose_early and not early:
            reasons.append("early-boot-reach-loose:" + ",".join(f"{k}@{v}" for k, v in sorted(loose_early.items())))
        if npoll:
            reasons.append(f"poll-candidates:{npoll}")
        if unmod:
            reasons.append("isr-without-modelled-source:" + ",".join(f"0x{i:02x}" for i in unmod[:12])
                           + (f"(+{len(unmod) - 12})" if len(unmod) > 12 else ""))
        if model in ("unmapped", "partial"):
            if reasons:
                cls = "P0"
            else:
                cls = "P1"
                reasons.append("reached-only-via-tasks-or-isrs" if (sm.get("roots") or isrs) else "not-reached-statically")
        elif model in ("opt-in", "mapped") and npoll:
            cls = "P2"
        else:
            cls = "P3"
        counts[cls] += 1
        pages[_hx(page)] = {"sim_priority": cls, "domain": domain, "model": model, "reasons": reasons,
                            "early_boot": sm.get("early_boot", "unknown"), "min_depth": sm.get("min_depth"),
                            "isr_roots": len(isrs)}
    items = load_p0_overrides(map_dir)
    out = {"meta": {"schema": "cpmap-sim-priority-v1", "image_sha256": scan.IMAGE_SHA256,
                    "label": "[I] static reachability; classes per the owner rule of 2026-12-02", "counts": counts,
                    "pages": len(pages), "p0_items": len(items)}, "pages": pages, "items": items}
    tmp = map_dir / (SIM_NAME + ".tmp")
    tmp.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, map_dir / SIM_NAME)
    return out["meta"]


# --------------------------------------------------------------------------- ranking


def ranking(out_dir: Path, map_dir: Path, top: int = 25) -> str:
    rdb = sqlite3.connect(f"file:{out_dir / 'reach.sqlite'}?mode=ro", uri=True)
    cdb = sqlite3.connect(f"file:{out_dir / 'cpmap.sqlite'}?mode=ro", uri=True)
    summary = json.loads((map_dir / SUMMARY_NAME).read_text(encoding="utf-8"))["pages"]
    meta = json.loads((map_dir / SUMMARY_NAME).read_text(encoding="utf-8"))["meta"]["report"]
    act = {n: {f"task:{t}" for t in v} for n, v in meta.get("act_tsk_by_early_root", {}).items()}
    classes = ["boot1", "boot2", "phase-only", "task-from-boot1", "task-from-boot2", "loose-boot", "other-task-isr"]
    rows = []
    for key, v in summary.items():
        bd = v["boot_depth"]
        rl = {r.rsplit("@", 1)[0]: int(r.rsplit("@", 1)[1]) for r in v["roots"]}
        if "boot1" in bd:
            cls, d = 0, bd["boot1"]
        elif "boot2" in bd:
            cls, d = 1, bd["boot2"]
        elif "phase" in bd:
            cls, d = 2, bd["phase"]
        else:
            b1 = [rl[r] for r in rl if r in act.get("boot1", ())]
            b2 = [rl[r] for r in rl if r in act.get("boot2", ())]
            if b1:
                cls, d = 3, min(b1)
            elif b2:
                cls, d = 4, min(b2)
            elif v.get("loose_boot_depth"):
                cls, d = 5, min(v["loose_boot_depth"].values())
            elif rl:
                cls, d = 6, min(rl.values())
            else:
                continue
        rows.append((cls, d, bd.get("phase", 99), int(key, 16), v))
    rows.sort(key=lambda r: r[:4])
    lines = ["# CP early-boot reach ranking (static call-graph reachability)", "",
             "[I] Static reachability only. Classes in order: `boot1` / `boot2` / `phase-only` = an accessor is a call-graph "
             "descendant of boot list 1 `0x0066D87E`, boot list 2 `0x0066DF42` or the phase task `0x00670172` (smaller "
             "depth first); `task-from-boot1` / `task-from-boot2` = a task whose `act_tsk` site lies in that boot list's "
             "closure reaches it (depth inside the task); `loose-boot` = reached only when address-taken constants and "
             "pointer-table references count as edges; `other-task-isr`. The order is call depth, not an execution order. Edge kinds: direct, tail, constant and in-image table indirect "
             "(see `cpmap_reach`). Unresolved indirect calls exist on every root closure, so a missing page is "
             "`not reached statically`, never unreachable. Generated by `python -m tools.research.cpmap_reach ranking`; IDs and addresses only.",
             "",
             "| # | page | class | depth | phase depth | domain | model | page state | first accessor | poll candidate | unresolved in boot closure |",
             "| ---: | --- | --- | ---: | ---: | --- | --- | --- | --- | --- | ---: |"]
    shown = 0
    for cls, d, pd, page, v in rows:
        if shown >= top:
            break
        prow = cdb.execute("SELECT domain, model_status FROM pages WHERE page=?", (page,)).fetchone()
        domain, model = prow if prow else ("-", "-")
        acc = None
        if cls < 3:
            acc = rdb.execute("SELECT accessor FROM reach WHERE page=? AND root=? ORDER BY depth, accessor LIMIT 1",
                              (page, ("boot1", "boot2", "phase")[cls])).fetchone()
        elif cls < 5:
            acc = rdb.execute("SELECT accessor, root FROM reach WHERE page=? AND root LIKE 'task:%' ORDER BY depth, accessor",
                              (page,)).fetchall()
            acc = next(((a,) for a, r in acc if r in act.get("boot1" if cls == 3 else "boot2", ())), None)
        if acc is None:
            acc = rdb.execute("SELECT accessor FROM reach WHERE page=? ORDER BY depth, accessor LIMIT 1", (page,)).fetchone()
        poll = None
        if acc:
            poll = cdb.execute("SELECT function_va, address, site_va FROM polls WHERE address>=? AND address<? "
                               "ORDER BY (function_va=?) DESC, address LIMIT 1", (page, page + 0x1000, acc[0])).fetchone()
        state = _page_state(map_dir, page)
        lines.append(f"| {shown + 1} | `{_hx(page)}` | {classes[cls]} | {d} | "
                     f"{pd if pd != 99 else '-'} | {domain} | {model} | {state} | "
                     f"{('`' + _hx(acc[0]) + '`') if acc else '-'} | "
                     f"{('`%s` fn `%s` @`%s`' % (_hx(poll[1]), _hx(poll[0]), _hx(poll[2]))) if poll else '-'} | "
                     f"{v['unresolved_indirect']} |")
        shown += 1
    text = "\n".join(lines) + "\n"
    (map_dir / RANKING_NAME).write_text(text, encoding="utf-8")
    return text


def _page_state(map_dir: Path, page: int) -> str:
    try:
        from tools.research import cpmap_shards as shards
    except ImportError:  # pragma: no cover
        import cpmap_shards as shards  # type: ignore
    cache = getattr(_page_state, "_cache", None)
    if cache is None:
        cache = {}
        for s in shards.load_all(map_dir).values():
            for it in s.get("pages", []):
                cache[it["page"]] = it["state"]
        _page_state._cache = cache  # type: ignore[attr-defined]
    return cache.get(_hx(page), "-")


# --------------------------------------------------------------------------- cli


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Static call-graph reachability for the CP census.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--image", default=str(DEFAULT_IMAGE))
    b.add_argument("--rebuild-sweep", action="store_true")
    sub.add_parser("ranking").add_argument("--top", type=int, default=25)
    sub.add_parser("sim-priority")
    p = sub.add_parser("path")
    p.add_argument("root")
    p.add_argument("target")
    c = sub.add_parser("callers")
    c.add_argument("target")
    for s in (b, p, c, sub.choices["ranking"], sub.choices["sim-priority"]):
        s.add_argument("--out", default=str(DEFAULT_OUT))
        s.add_argument("--map-dir", default=str(DEFAULT_MAP))
    a = ap.parse_args(argv)
    out, mp = Path(a.out), Path(a.map_dir)
    if a.cmd == "build":
        print(json.dumps(build(Path(a.image), out, mp, a.rebuild_sweep), indent=1, sort_keys=True))
        return 0
    if a.cmd == "sim-priority":
        print(json.dumps(sim_priority(out, mp), indent=1))
        return 0
    if a.cmd == "ranking":
        print(ranking(out, mp, a.top))
        return 0
    conn = sqlite3.connect(f"file:{out / 'reach.sqlite'}?mode=ro", uri=True)
    if a.cmd == "callers":
        t = int(a.target, 16)
        for s, k, site in conn.execute("SELECT src, kind, site FROM edges WHERE dst=? ORDER BY src, site", (t,)):
            print(f"{_hx(s)} --{k}--> {_hx(t)} at {_hx(site)}")
        return 0
    adj: dict[int, list[int]] = {}
    for s, d in conn.execute("SELECT src, dst FROM edges WHERE kind!='addr-taken'"):
        adj.setdefault(s, []).append(d)
    start, tgt = int(a.root, 16), int(a.target, 16)
    row = conn.execute("SELECT fn FROM roots WHERE entry=?", (start,)).fetchone()
    start = row[0] if row and row[0] else start
    depth, parent = bfs(adj, start)
    if tgt in depth:
        print(" -> ".join(_hx(x) for x in path_to(parent, start, tgt)))
    else:
        un = sum(r[0] + r[1] for r in conn.execute(
            f"SELECT unresolved, unknown_target FROM nodes WHERE va IN ({','.join(str(v) for v in depth)})"))
        print(f"not reached statically from {_hx(start)} ({len(depth)} functions, {un} unresolved indirect/unknown calls in the closure)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
