"""What is the CP waiting for: RTOS task and wait-object report from a pair rung, offline.

RE pipeline review, Recommendation 2. Reads the CP guest RAM of a saved pair rung through the
``a6700_ram`` reader (no QEMU process, nothing written) and decodes the CP kernel's task table and
wait objects with the layout in ``tools/research/a6700_cp_rtos.toml`` (each field there carries
its evidence). It also reads the GIC distributor state from the same snapshot (the ``arm_gic``
device section, located through the stream's own vmdesc) and lists the enabled interrupts.

    python3 -m tools.research.a6700_cp_waits --rung e9590               # WSL, where the store is
    python3 -m tools.research.a6700_cp_waits --rung e9590 --json
    python3 -m tools.research.a6700_cp_waits --rung e9590 --all         # also runnable/dormant tasks
    python3 -m tools.research.a6700_cp_waits --rung e9590 --run RUN     # join a recorded trace
    python3 -m tools.research.a6700_cp_waits --rung e9590 --coverage FILE.json

Report sections:
  1. tasks: id, entry, state, the object waited on (kind, id, control block), its state (flag
     pattern, semaphore count, mutex owner), wait arguments, and stack return candidates [I];
  2. objects with waiters: the static signal sites with a constant id (callers of the signal
     service whose r0 is that id, from the ``a6700_refs`` index), each marked ran / never ran when
     a trace is joined;
  3. interrupts: every INTID the GIC has enabled, with its INTNO handler, its pending/active/level
     bits at the rung, and (with a trace) whether it was ever raised.

"Not pending at the rung" is not "never raised"; only a joined trace can say "never raised".
The trace join is pluggable: ``--coverage`` takes a JSON file ``{"functions": [addr, ...],
"irqs": [intid, ...]}`` (executed function entries, raised INTIDs); ``--run`` asks
``tools.research.a6700_trace`` for ``coverage(run)`` returning the same shape, when that module
exists.

Python, not Rust: the walk reads about 300 TCBs and a few hundred control blocks (tens of KiB)
from the cached page index, so there is no hot path.
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import struct
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Sequence

from tools.research import a6700_ram as ram

SPEC_PATH = Path(__file__).with_name("a6700_cp_rtos.toml")
KERNEL_LO, KERNEL_HI = 0x005D5000, 0x005F3000      # kernel A32 code (dispatcher, services)
IMAGE_LO, IMAGE_HI = 0x00108000, 0x01108000        # cpapp-b.bin code and data (approximate end)

Reader = Callable[[int, int], bytes]


def load_spec(path: Path = SPEC_PATH) -> dict:
    with path.open("rb") as fh:
        spec = tomllib.load(fh)
    spec["states"] = {int(k, 0): v for k, v in spec["states"].items()}
    return spec


class Mem:
    """Word reads over a byte reader; remembers absent pages."""

    def __init__(self, read: Reader) -> None:
        self._read = read

    def bytes(self, addr: int, n: int) -> bytes:
        return self._read(addr, n)

    def u32(self, addr: int) -> int:
        return struct.unpack("<I", self._read(addr, 4))[0]

    def words(self, addr: int, n: int) -> list[int]:
        return list(struct.unpack(f"<{n}I", self._read(addr, 4 * n)))

    def u8(self, addr: int) -> int:
        return self._read(addr, 1)[0]


# ---- RTOS decode --------------------------------------------------------------------

@dataclass
class Obj:
    kind: str
    id: int
    cb: int
    info: dict = field(default_factory=dict)
    waiters: list[int] = field(default_factory=list)      # task ids


@dataclass
class Task:
    id: int
    tcb: int
    state: int
    state_name: str
    kind: str | None
    entry: int
    base_prio: int
    cur_prio: int
    saved_sp: int
    saved_pc: int
    wobj: int
    wdata: tuple[int, int, int]
    tmevt: int
    obj: tuple[str, int] | None = None
    running_on: int | None = None
    returns: list[int] = field(default_factory=list)
    osal_q: int | None = None


def _s32(v: int) -> int:
    return v - (1 << 32) if v & 0x80000000 else v


def decode_objects(mem: Mem, spec: dict) -> dict[int, Obj]:
    """Control block address -> object, for every kind with an id table."""
    out: dict[int, Obj] = {}
    for kind, k in spec["kinds"].items():
        if "max_id" not in k:
            continue
        n = mem.u32(k["max_id"])
        if not 0 <= n <= 4096:
            raise ram.RamError(f"{kind}: implausible max id {n} at 0x{k['max_id']:X}")
        if "ptr_table" in k:
            cbs = mem.words(k["ptr_table"], n) if n else []
        else:
            cbs = [k["inline"] + i * k["stride"] for i in range(n)]
        for i, cb in enumerate(cbs, 1):
            if cb:
                out[cb] = Obj(kind, i, cb)
    return out


def object_info(mem: Mem, spec: dict, o: Obj, tcb_to_id: dict[int, int]) -> dict:
    """Kind-specific state of a control block (offsets from the services named in the spec)."""
    if o.kind == "flg":
        return {"pattern": mem.u32(o.cb + 0x0C)}                 # code:0x005DDBD4 puVar2[3]
    if o.kind == "sem":
        return {"count": mem.u32(o.cb + 0x0C)}                   # code:0x005D5FEC cb+0xC
    if o.kind == "mtx":
        owner = mem.u32(o.cb + spec["kinds"]["mtx"]["owner"])     # code:0x005DA9C4 puVar13
        return {"owner_tcb": owner, "owner": tcb_to_id.get(owner)}
    if o.kind == "dtq":
        return {"count": mem.u32(o.cb + 0x14)}                   # code:0x005EE608 piVar8[5]
    return {}


def decode_tasks(mem: Mem, spec: dict) -> tuple[list[Task], dict[int, Obj], list[int]]:
    t, f = spec["task"], spec["tcb"]
    maxid = mem.u32(t["max_id"])
    if not 0 < maxid <= 1024:
        raise ram.RamError(f"implausible max task id {maxid} at 0x{t['max_id']:X}")
    ptrs = mem.words(t["tcb_array"], maxid + 1)
    running = []
    for c in range(t["cpus"]):
        pcb = mem.u32(t["per_cpu_ctl"] + 4 * c)
        running.append(mem.u32(pcb) if pcb else 0)
    tcb_to_id = {p: i for i, p in enumerate(ptrs) if i and p}
    objs = decode_objects(mem, spec)
    tasks = []
    for tid in range(1, maxid + 1):
        p = ptrs[tid]
        if not p:
            continue
        w = mem.words(p, 0x15)
        st = w[f["state"] // 4] & 0xFF
        sdef = spec["states"].get(st, {})
        tinib = w[f["tinib"] // 4]
        rec = mem.words(tinib, 6) if tinib else [0] * 6
        task = Task(
            id=tid, tcb=p, state=st, state_name=sdef.get("name", f"unknown 0x{st:02X}"),
            kind=sdef.get("kind"), entry=rec[2] & ~1, base_prio=_s32(rec[3]),
            cur_prio=(w[f["cur_prio"] // 4] >> 16) & 0xFF,
            saved_sp=w[f["saved_sp"] // 4], saved_pc=w[f["saved_pc"] // 4],
            wobj=w[f["wobj"] // 4],
            wdata=(w[f["wdata0"] // 4], w[f["wdata1"] // 4], w[f["wdata2"] // 4]),
            tmevt=w[f["tmevt"] // 4])
        if p in running:
            task.running_on = running.index(p)
        is_wait = st & 0x02 and task.kind not in (None, "slp", "dly")
        if is_wait:
            o = objs.get(task.wobj)
            if o is not None:
                task.obj = (o.kind, o.id)
                o.waiters.append(tid)
        tasks.append(task)
    for o in objs.values():
        if o.waiters or o.kind in ("flg", "sem", "mtx"):
            o.info = object_info(mem, spec, o, tcb_to_id)
    return tasks, objs, running


def osal_queues(mem: Mem, spec: dict, limit: int = 4096) -> dict[int, dict]:
    """OSAL message queues: qid -> {q, waiters (task ids), pending, sync}. Walks the two id
    directories of the queue lookup 0x00BCF53A (layout in the spec's [osal] table)."""
    o = spec["osal"]
    qs: dict[int, int] = {}
    for qid, q in enumerate(mem.words(o["small_table"], 0x40)):
        if q:
            qs[qid] = q
    for i, l1 in enumerate(mem.words(o["big_table"], 0x40)):
        if not l1:
            continue
        for j, l2 in enumerate(mem.words(l1, 8)):
            if not l2:
                continue
            for k, l3 in enumerate(mem.words(l2, 8)):
                if not l3:
                    continue
                for m, q in enumerate(mem.words(l3, 8)):
                    qid = i << 9 | j << 6 | k << 3 | m
                    if q and qid >= 0x40:
                        qs[qid] = q
    out = {}
    for qid, q in sorted(qs.items()):
        waiters, rec, n = [], mem.u32(q + o["q_waiters"]), 0
        while rec and n < limit:
            waiters.append(mem.u32(rec + o["rec_tid"]))
            rec, n = mem.u32(rec), n + 1
        pend, msg, n = 0, mem.u32(q + o["q_pending"]), 0
        while msg and n < limit:
            pend, msg, n = pend + 1, mem.u32(msg), n + 1
        out[qid] = {"q": q, "waiters": waiters, "pending": pend,
                    "sync": mem.u32(q + o["q_sync"]) != 0}
    return out


def stack_returns(mem: Mem, sp: int, nwords: int = 64, keep: int = 4) -> list[int]:
    """Return-address candidates [I] on a saved stack: odd (Thumb) words in the image code range
    outside the kernel, in stack order. A heuristic; confirm with the call site."""
    if not sp:
        return []
    try:
        ws = mem.words(sp, nwords)
    except ram.RamError:
        return []
    out = []
    for v in ws:
        if v & 1 and IMAGE_LO <= v < IMAGE_HI and not KERNEL_LO <= v < KERNEL_HI:
            out.append(v & ~1)
            if len(out) >= keep:
                break
    return out


# ---- static signal sites -------------------------------------------------------------

class Signals:
    """Call sites of the signal services with r0 = a constant (Thumb callers, decoded from the
    caller's entry by the ``a6700_refs`` index). Lazily built; empty when the index is missing."""

    def __init__(self, spec: dict) -> None:
        self.spec = spec
        self.ix = None
        self.err = None
        try:
            from tools.research import a6700_refs as refs
            image, base = refs.resolve_image(None, None)
            path, _ = refs.ensure_index(image, base)
            self.refs, self.ix = refs, refs.Index.load(path, image)
        except Exception as exc:  # noqa: BLE001 - signal sites are optional
            self.err = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
        self._sites: dict[int, list[dict]] = {}

    def sites(self, service: int) -> list[dict]:
        if service in self._sites or self.ix is None:
            return self._sites.get(service, [])
        out = []
        for c in self.ix.refs(service)["calls"]:
            out.append({"site": c["site"], "function": c["function"],
                        "r0": self._r0(c["function"], c["site"])})
        self._sites[service] = out
        return out

    def _r0(self, fn: int | None, site: int) -> int | None:
        if fn is None or site - fn > 0x4000:
            return None
        val = None
        try:
            for ins in self.refs.decode(self.ix, fn, site):
                if not ins.op_str.startswith("r0,"):
                    if ins.mnemonic.startswith(("bl", "blx")):
                        val = None                       # r0 is clobbered by a call
                    continue
                ops = ins.op_str.split(", ")
                if ins.mnemonic in ("movs", "mov", "mov.w", "movw") and len(ops) == 2 \
                        and ops[1].startswith("#"):
                    val = int(ops[1][1:], 0)
                elif ins.mnemonic in ("movt",):
                    val = None if val is None else (val & 0xFFFF) | (int(ops[1][1:], 0) << 16)
                elif not ins.mnemonic.startswith(("str", "cmp", "tst", "cbz", "cbnz", "push")):
                    val = None
        except Exception:  # noqa: BLE001
            return None
        return val

    def for_object(self, services: Iterable[int], oid: int, mask: int = 0xFFFFFFFF) -> dict:
        const, dyn = [], 0
        for svc in services:
            for s in self.sites(svc):
                if s["r0"] is not None and s["r0"] & mask == oid:
                    const.append(dict(s, service=svc))
                elif s["r0"] is None:
                    dyn += 1
        return {"const": const, "dynamic": dyn}


# ---- interrupts ------------------------------------------------------------------------

GIC_SECTION = b"\x07arm_gic"


def vmdesc(reader: ram.VmStateReader, tail: int = 0x400000) -> dict | None:
    """The JSON device description QEMU appends to the stream (SEC_VMDESC), or None."""
    n = min(reader.size, tail)
    blob = reader.pread(reader.size - n, n)
    k = blob.rfind(b'{"configuration"')
    while k >= 0:
        if k >= 5 and blob[k - 5] == ram.SEC_VMDESC:
            (ln,) = struct.unpack(">I", blob[k - 4:k])
            try:
                return json.loads(blob[k:k + ln])
            except ValueError:
                pass
        k = blob.rfind(b'{"configuration"', 0, k)
    return None


def gic_layout(desc: dict) -> dict:
    """Byte offsets of the fields that precede and include ``irq_state`` in the arm_gic section,
    computed from the vmdesc; refuses a layout it does not understand."""
    dev = next((d for d in desc.get("devices", []) if d.get("name") == "arm_gic"), None)
    if dev is None:
        raise ram.RamError("no arm_gic section in the vmdesc")
    off = 0
    out = {"version": dev["version"]}
    for f in dev["fields"]:
        n = f.get("array_len", 1) * f["size"]
        if f["name"] == "irq_state":
            names = [x["name"] for x in f["struct"]["fields"]]
            if names[:4] != ["enabled", "pending", "active", "level"] or f["size"] != 7:
                raise ram.RamError(f"arm_gic irq_state layout not understood: {names}")
            out.update(irq_state=off, count=f["array_len"], stride=f["size"])
            return out
        if f.get("type") == "struct":
            raise ram.RamError("arm_gic: struct before irq_state")
        off += n
    raise ram.RamError("arm_gic: no irq_state field")


def read_gic(rr: ram.RungRam) -> dict:
    """Per-INTID GIC state at the rung: {intid: (enabled_mask, pending_mask, active_mask, level_mask)}."""
    reader = rr.r
    desc = vmdesc(reader)
    if desc is None:
        raise ram.RamError("the stream has no vmdesc; cannot locate the GIC section")
    lay = gic_layout(desc)
    # Device sections follow the RAM section: start the search after the last page record.
    start = max((loc for pages in rr.ix.pages.values() for loc in pages.values() if loc >= 0),
                default=0)
    step = 0x100000
    pos = start
    hdr_at = -1
    while pos < reader.size:
        chunk = reader.pread(pos, min(step + 64, reader.size - pos))
        i = chunk.find(GIC_SECTION)
        if i >= 0:
            hdr_at = pos + i
            break
        pos += step
    if hdr_at < 0:
        raise ram.RamError("arm_gic section header not found in the stream")
    # header: type(1) section_id(4) len(1) name instance(4) version(4)
    typ = reader.pread(hdr_at - 5, 1)[0]
    inst, ver = struct.unpack(">II", reader.pread(hdr_at + len(GIC_SECTION), 8))
    if typ != ram.SEC_FULL or ver != lay["version"] or inst != 0:
        raise ram.RamError(f"arm_gic header mismatch (type {typ}, instance {inst}, version {ver})")
    data = hdr_at + len(GIC_SECTION) + 8
    raw = reader.pread(data + lay["irq_state"], lay["count"] * lay["stride"])
    out = {}
    for i in range(lay["count"]):
        e, p, a, lv = raw[i * 7:i * 7 + 4]
        out[i] = (e, p, a, lv)
    return out


def intno_table(mem: Mem, spec: dict) -> dict[int, list[int]]:
    t = spec["intno"]
    out: dict[int, list[int]] = {}
    for s in range(t["count"]):
        w = mem.words(t["base"] + s * t["stride"], t["stride"] // 4)
        intid, h = w[t["intid"] // 4], w[t["handler"] // 4]
        if h and intid < 1020:
            out.setdefault(intid, []).append(h & ~1)
    return out


# ---- names and coverage ----------------------------------------------------------------------

def census_names() -> tuple[dict[int, str], dict[int, str]]:
    """(task id -> short note, INTID -> name/domain) from the CP census shards; empty if absent."""
    tasks: dict[int, str] = {}
    ints: dict[int, str] = {}
    try:
        from tools.research import cpmap_shards as shards
        for did, s in shards.load_all(Path("docs/a6700-cp/cp-map")).items():
            for it in s.get("tasks", []):
                note = (it.get("note") or "").split(".")[0][:70]
                tasks[int(it["key"].split(":")[-1], 16)] = f"{did} {note}".strip()
            for it in s.get("intids", []):
                kw = it.get("name_keyword") or ""
                ints[int(it["key"].split(":")[-1], 16)] = f"{did} {kw}".strip()
    except Exception:  # noqa: BLE001 - names are optional
        pass
    return tasks, ints


def load_coverage(run: str | None, path: Path | None) -> dict | None:
    if path:
        d = json.loads(path.read_text())
    elif run:
        try:
            mod = importlib.import_module("tools.research.a6700_trace")
        except ImportError:
            return {"error": "tools.research.a6700_trace is not available; pass --coverage"}
        fn = getattr(mod, "coverage", None)
        if fn is None:
            return {"error": "a6700_trace has no coverage(run); pass --coverage"}
        d = fn(run)
    else:
        return None
    return {"functions": {int(x, 0) if isinstance(x, str) else int(x) for x in d.get("functions", [])},
            "irqs": {int(x, 0) if isinstance(x, str) else int(x) for x in d.get("irqs", [])},
            "sends": d.get("sends"), "source": str(path or run)}


def traced_senders(coverage: dict | None, services: Iterable[int], oid: int, mask: int = 0xFFFFFFFF,
                   fn_of=None) -> list[dict] | None:
    """F-117: calls of the signal services with r0 & mask == oid in the joined trace's send log
    (``a6700_trace sends``): service, count and callers. None when the trace has no send log."""
    if coverage is None or coverage.get("sends") is None:
        return None
    svc = {s & ~1 for s in services}
    out = []
    for g in coverage["sends"]:
        if g["entry"] in svc and g["id"] & mask == oid:
            out.append({"service": g["entry"], "count": g["count"],
                        "callers": [f"{_label(fn_of, c['lr'] & ~1)} x{c['count']}" for c in g["callers"]]})
    return out


# ---- report -----------------------------------------------------------------------------------

def _label(fn_of, a: int) -> str:
    if fn_of is None:
        return f"0x{a:X}"
    f = fn_of(a)
    return f"0x{a:X} (fn 0x{f:X}+0x{a - f:X})" if f is not None and f != a else f"0x{a:X}"


def build_report(mem: Mem, spec: dict, *, gic: dict | None, signals: Signals | None,
                 coverage: dict | None, names: tuple[dict, dict], include_all: bool,
                 runnable_only: bool = False) -> dict:
    tasks, objs, running = decode_tasks(mem, spec)
    tnames, inames = names
    hist: dict[str, int] = {}
    for t in tasks:
        hist[t.state_name] = hist.get(t.state_name, 0) + 1
    fn_of = None
    if signals is not None and signals.ix is not None:
        def fn_of(a: int, ix=signals.ix):
            f = ix.function_of(a, accept_self=True)
            return f["entry"] if f else None
    try:
        queues = osal_queues(mem, spec)
        osal_err = None
    except ram.RamError as exc:
        queues, osal_err = {}, str(exc)
    tid_q = {tid: qid for qid, q in queues.items() for tid in q["waiters"]}
    state_of = {t.id: t.state for t in tasks}

    def mark(sig: dict) -> dict:
        for s in sig["const"]:
            s["label"] = _label(fn_of, s["site"])
            if coverage is not None and s["function"] is not None:
                s["ran"] = s["function"] in coverage["functions"]
        return sig
    rows = []
    for t in tasks:
        if runnable_only:
            # state 0x01 is runnable; a task that a CPU is running counts too
            if t.state != 0x01 and t.running_on is None:
                continue
        elif not include_all and not t.state & 0x02:
            continue
        t.returns = stack_returns(mem, t.saved_sp)
        r = {"id": t.id, "tcb": t.tcb, "entry": t.entry, "name": tnames.get(t.id, ""),
             "state": t.state, "state_name": t.state_name, "prio": t.cur_prio,
             "running_on": t.running_on, "saved_pc": t.saved_pc,
             "returns": [_label(fn_of, a) for a in t.returns]}
        if t.kind == "slp" and t.id in tid_q:
            r["wait"] = {"kind": "osal", "qid": tid_q[t.id]}
        elif t.kind in ("slp", "dly"):
            r["wait"] = {"kind": t.kind}
        elif t.state & 0x02:
            o = objs.get(t.wobj)
            r["wait"] = {"kind": t.kind, "cb": t.wobj, "id": o.id if o else None,
                         "arg": list(t.wdata), "obj": o.info if o else {}}
        if coverage is not None:
            r["entry_ran"] = t.entry in coverage["functions"]
        rows.append(r)
    objrows = []
    for o in sorted(objs.values(), key=lambda o: (o.kind, o.id)):
        if not o.waiters:
            continue
        svcs = sorted({a for w in o.waiters
                       for a in spec["states"].get(state_of[w], {}).get("signal", [])})
        sig = mark(signals.for_object(svcs, o.id)) if signals else {"const": [], "dynamic": 0}
        objrows.append({"kind": o.kind, "id": o.id, "cb": o.cb, "info": o.info,
                        "waiters": o.waiters, "signal_sites": sig["const"],
                        "dynamic_sites": sig["dynamic"],
                        "traced": traced_senders(coverage, svcs, o.id, fn_of=fn_of)})
    sleepers = [t.id for t in tasks if t.kind == "slp" and t.id not in tid_q]
    wup = {}
    if signals is not None and sleepers:
        for tid in sleepers:
            s = signals.for_object(spec["states"][0x0A]["signal"], tid)
            if s["const"]:
                wup[tid] = [_label(fn_of, x["site"]) for x in s["const"]]
    wup_traced = {tid: traced_senders(coverage, spec["states"][0x0A]["signal"], tid, fn_of=fn_of)
                  for tid in sleepers} if coverage is not None and coverage.get("sends") is not None else {}
    qrows = []
    for qid, q in queues.items():
        if not q["waiters"] and not include_all:
            continue
        sig = (mark(signals.for_object(spec["osal"]["snd"], qid, 0xFFFF)) if signals
               else {"const": [], "dynamic": 0})
        qrows.append({"qid": qid, "q": q["q"], "waiters": q["waiters"], "pending": q["pending"],
                      "sync": q["sync"], "signal_sites": sig["const"],
                      "dynamic_sites": sig["dynamic"],
                      "traced": traced_senders(coverage, spec["osal"]["snd"], qid, 0xFFFF, fn_of)})
    irq = None
    if gic is not None:
        handlers = intno_table(mem, spec)
        irq = []
        for intid, (e, p, a, lv) in sorted(gic.items()):
            if not e:
                continue
            row = {"intid": intid, "enabled_cpus": e, "pending": p, "active": a, "level": lv,
                   "handlers": [_label(fn_of, h) for h in handlers.get(intid, [])],
                   "name": inames.get(intid, "")}
            if coverage is not None:
                row["raised"] = intid in coverage["irqs"]
            irq.append(row)
    return {"tasks_total": len(tasks), "state_histogram": hist,
            "running_tcbs": running, "tasks": rows, "objects": objrows,
            "osal_queues": qrows, "osal_queue_count": len(queues), "osal_error": osal_err,
            "sleep_wakers": wup, "sleep_wakers_traced": wup_traced, "irqs": irq,
            "signals_error": signals.err if signals else "disabled",
            "coverage": None if coverage is None else
            ({"error": coverage["error"]} if "error" in coverage else {"source": coverage["source"]})}


def format_report(rep: dict, head: str) -> list[str]:
    L = [head, f"tasks: {rep['tasks_total']}; states: " +
         ", ".join(f"{k} {v}" for k, v in sorted(rep["state_histogram"].items(), key=lambda x: -x[1]))]
    L.append("running TCB per CPU: " + " ".join(f"0x{x:08X}" for x in rep["running_tcbs"]))
    if rep["signals_error"]:
        L.append(f"note: static signal sites unavailable ({rep['signals_error']})")
    if rep["coverage"]:
        L.append(f"coverage: {rep['coverage']}")
    L += ["", "== tasks (waiting; --all for every task) ==",
          "id    entry       prio state             wait"]
    for r in rep["tasks"]:
        w = r.get("wait")
        if w is None:
            ws = ""
        elif w["kind"] == "osal":
            ws = f"osal_rcv_msg on queue 0x{w['qid']:X}"
        elif w["kind"] in ("slp", "dly"):
            ws = w["kind"]
            wk = rep["sleep_wakers"].get(r["id"]) if w["kind"] == "slp" else None
            if wk:
                ws += " (wup_tsk sites " + ", ".join(wk) + ")"
            tw = rep.get("sleep_wakers_traced", {}).get(r["id"]) if w["kind"] == "slp" else None
            if tw:
                ws += " (traced: " + "; ".join(f"0x{t['service']:X} from " + ", ".join(t["callers"]) for t in tw) + ")"
        else:
            ws = f"{w['kind']} {('0x%X' % w['id']) if w['id'] else '?'} cb 0x{w['cb']:08X}"
            if w["kind"] == "flg":
                ws += f" ptn 0x{w['arg'][0]:X} mode {w['arg'][1]} (flag 0x{w['obj'].get('pattern', 0):X})"
            elif w["kind"] == "mtx" and w["obj"].get("owner") is not None:
                ws += f" owner task 0x{w['obj']['owner']:X}"
            elif w["kind"] == "sem":
                ws += f" count {w['obj'].get('count')}"
            if w["id"] is None:
                ws += " (control block not in the id table)"
        ran = "" if "entry_ran" not in r else (" ran" if r["entry_ran"] else " entry-never-ran")
        name = f" [{r['name']}]" if r["name"] else ""
        cpu = f" on cpu{r['running_on']}" if r["running_on"] is not None else ""
        L.append(f"0x{r['id']:03X} 0x{r['entry']:08X} {r['prio']:4d} {r['state_name']:<17} {ws}{cpu}{ran}{name}")
        if r["returns"]:
            L.append(f"      stack returns [I]: {', '.join(r['returns'])}")
    L += ["", "== objects with waiters: static signal sites with that constant id =="]
    for o in rep["objects"]:
        info = " ".join(f"{k} {('0x%X' % v) if isinstance(v, int) else v}" for k, v in o["info"].items())
        L.append(f"{o['kind']} 0x{o['id']:X} cb 0x{o['cb']:08X} {info}; waiters "
                 + ", ".join(f"0x{w:X}" for w in o["waiters"]))
        for s in o["signal_sites"]:
            ran = "" if "ran" not in s else ("  ran" if s["ran"] else "  NEVER RAN")
            L.append(f"    signal 0x{s['service']:X} at {s['label']}{ran}")
        if not o["signal_sites"]:
            L.append(f"    no constant-id signal site ({o['dynamic_sites']} sites with a computed id)")
        L += _traced_lines(o.get("traced"))
    L += ["", f"== OSAL message queues with waiters ({rep['osal_queue_count']} queues exist; "
          "signal = osal_snd_msg / osal_snd_sync_direct with r0 & 0xFFFF = qid) =="]
    if rep.get("osal_error"):
        L.append(f"note: OSAL decode failed: {rep['osal_error']}")
    for q in rep["osal_queues"]:
        L.append(f"queue 0x{q['qid']:04X} at 0x{q['q']:08X} pending {q['pending']}"
                 f"{' sync-callback' if q['sync'] else ''}; waiters "
                 + (", ".join(f"0x{w:X}" for w in q["waiters"]) or "none"))
        for s in q["signal_sites"]:
            ran = "" if "ran" not in s else ("  ran" if s["ran"] else "  NEVER RAN")
            L.append(f"    send 0x{s['service']:X} at {s['label']}{ran}")
        if not q["signal_sites"]:
            L.append(f"    no constant-id send site ({q['dynamic_sites']} send sites with a computed id)")
        L += _traced_lines(q.get("traced"))
    if rep["irqs"] is not None:
        L += ["", "== enabled interrupts (GIC distributor at the rung) ==",
              "intid cpus pend act lvl raised handlers"]
        for i in rep["irqs"]:
            rs = "-" if "raised" not in i else ("yes" if i["raised"] else "NEVER")
            L.append(f"0x{i['intid']:03X} 0x{i['enabled_cpus']:02X} 0x{i['pending']:02X} "
                     f"0x{i['active']:02X} 0x{i['level']:02X} {rs:<6} "
                     f"{', '.join(i['handlers']) or '(no INTNO row)'} {i['name']}")
        L.append("note: pend/act/lvl are the state at the rung only; 'NEVER' needs a joined trace.")
    return L


def _traced_lines(traced: list | None) -> list[str]:
    if traced is None:
        return []
    if not traced:
        return ["    traced: no call with this id in the joined window (F-117)"]
    return [f"    traced 0x{t['service']:X} x{t['count']} from " + ", ".join(t["callers"]) for t in traced]


class SetupError(RuntimeError):
    """A missing input; the message names it and where it goes."""


def default_store() -> Path:
    """The co-sim store from ``project_paths.a6700_store`` (A6700_STORE, host config, default)."""
    import project_paths
    return project_paths.a6700_store()


def ensure_ready(store: Path | None = None, rung: str | None = None, *,
                 signals: bool = True) -> dict:
    """Prepare and check everything the report needs; idempotent, safe to call from a bootstrap.

    - the tracked layout spec (``tools/research/a6700_cp_rtos.toml``) parses;
    - with ``signals``: Capstone imports, ``cpapp-b.bin`` resolves through ``a6700_address_map``
      and the ``a6700_refs`` index is built in ``artifacts/.cache/`` (first call ~0.2 s native,
      ~7 s pure Python);
    - with ``rung``: the pair rung's CP qcow2 exists under ``<store>/cosim/<rung>/``.
    The RAM page index of the rung is built on first read by ``a6700_ram`` (about 10 s).
    Raises SetupError naming the missing input."""
    out: dict = {}
    try:
        out["spec"] = str(SPEC_PATH.name)
        load_spec()
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise SetupError(f"layout spec {SPEC_PATH.name} unreadable: {exc} "
                         "(tracked file; restore it with git checkout)") from exc
    if signals:
        try:
            import capstone  # noqa: F401
        except ImportError as exc:
            raise SetupError(
                f"Python module capstone missing in {sys.executable}. Install the pinned "
                "requirements into this interpreter: `python -m pip install -r requirements.txt` "
                "(on WSL/Linux: `python3 -m venv ~/venvs/prism && ~/venvs/prism/bin/pip install "
                "-r requirements.txt`, then run the tool with that python; the interpreter to "
                "use per shell is printed by `python -m tools.research.a6700_env`), or pass --no-signals "
                "to skip the static signal sites") from exc
        from tools.research import a6700_refs as refs
        try:
            image, base = refs.resolve_image(None, None)
        except Exception as exc:  # noqa: BLE001
            raise SetupError(f"CP image missing: {exc}. Extract cpapp-b.bin from the ILCE-6700 "
                             "firmware dump (docs/A6700_SESSION_SETUP.md section 2.7) and place "
                             "it at that path (or pass --no-signals)") from exc
        path, _ = refs.ensure_index(image, base)
        out.update(image=str(image), refs_index=str(path))
    if rung:
        st = (store or default_store()).expanduser()
        try:
            paths, tag = ram.rung_paths(st, rung)
        except ram.RamError as exc:
            raise SetupError(f"pair rung {rung!r} not found: {exc}. Rungs come from a co-sim run "
                             f"with --pair-save (section 3.2); set A6700_STORE or --store to the "
                             "store that holds them") from exc
        if not paths["cp"].is_file():
            raise SetupError(f"pair rung {rung}: CP image {paths['cp']} missing")
        out.update(store=str(st), rung=rung, tag=tag, cp_qcow2=str(paths["cp"]))
    return out


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="a6700_cp_waits", description=__doc__.split("\n\n")[0])
    ap.add_argument("--rung", help="pair rung name under <store>/cosim/")
    ap.add_argument("--store", type=Path, default=None,
                    help="co-sim store (default: project_paths.a6700_store: $A6700_STORE, host config, ~/a6700-store)")
    ap.add_argument("--setup", action="store_true",
                    help="only prepare and check the inputs (ensure_ready) and print them")
    ap.add_argument("--run", help="join the a6700_trace coverage of this run (when available)")
    ap.add_argument("--coverage", type=Path, help='JSON {"functions": [...], "irqs": [...]}')
    ap.add_argument("--all", action="store_true", help="list runnable and dormant tasks too")
    ap.add_argument("--runnable", action="store_true",
                    help="list only the runnable and running tasks (the ones that use CPU time)")
    ap.add_argument("--no-signals", action="store_true", help="skip the static signal-site scan")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    store = (args.store or default_store()).expanduser()
    try:
        ready = ensure_ready(store, args.rung, signals=not args.no_signals)
    except SetupError as exc:
        print(f"a6700_cp_waits: setup: {exc}", file=sys.stderr)
        return 2
    if args.setup:
        print(json.dumps(ready, indent=1) if args.json else
              "\n".join(f"{k}: {v}" for k, v in ready.items()))
        return 0
    if not args.rung:
        print("a6700_cp_waits: --rung is required (or --setup)", file=sys.stderr)
        return 2
    spec = load_spec()
    try:
        paths, tag = ram.rung_paths(store, args.rung)
        rr, info = ram.open_rung_ram(paths["cp"], tag, "cp")
    except (ram.RamError, OSError) as exc:
        print(f"a6700_cp_waits: {exc}", file=sys.stderr)
        return 2
    absent: list = []

    def read(a: int, n: int) -> bytes:
        b, miss = rr.read(a, n)
        absent.extend(miss)
        return b

    with rr:
        try:
            gic = read_gic(rr)
            gic_err = None
        except (ram.RamError, OSError) as exc:
            gic, gic_err = None, str(exc)
        try:
            rep = build_report(Mem(read), spec, gic=gic,
                               signals=None if args.no_signals else Signals(spec),
                               coverage=load_coverage(args.run, args.coverage),
                               names=census_names(), include_all=args.all,
                               runnable_only=args.runnable)
        except (ram.RamError, OSError) as exc:
            print(f"a6700_cp_waits: {exc}", file=sys.stderr)
            return 2
    rep["source"] = {"rung": args.rung, "tag": info["tag"], "spec": SPEC_PATH.name}
    rep["gic_error"] = gic_err
    rep["absent_reads"] = len(absent)
    if args.json:
        print(json.dumps(rep, indent=1))
        return 0
    head = f"CP rung {args.rung} (tag {info['tag']}), layout {SPEC_PATH.name}"
    out = format_report(rep, head)
    if gic_err:
        out.append(f"note: GIC state unavailable: {gic_err}")
    if absent:
        out.append(f"note: {len(absent)} reads touched pages not in the stream (read as zero)")
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
