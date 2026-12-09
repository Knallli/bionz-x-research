"""Symbolic reachability for one ILCE-6700 function, as a lead generator (RE pipeline review, Gap 8).

Every output of this tool is an inference ([I]): a LEAD for a question to answer with a trace query, a
probe run or the camera. It is never evidence. Its text and JSON carry ``LEAD_STAMP``; the knowledge map
and the claim-coverage checker refuse a record that carries the stamp, the same way they fence probe runs.

The tool loads a memory image (a pinned co-sim rung through ``a6700_ram``'s offline reader, or only the flat
CP image), marks chosen memory fields or registers symbolic, explores the function with angr from its entry
and reports, for each distinct path that reaches the target instruction, the path constraints over the
symbolic inputs and one concrete example value for each.

    python -m tools.research.a6700_symreach --check                       # is angr installed? what to run
    python -m tools.research.a6700_symreach --setup                       # install the pinned angr
    python -m tools.research.a6700_symreach --rung e9590 --entry 0x1F8884 --target 0x1F8A16 \\
        --reg r2=0x1234F28 --sym-reg r1 --skip-call 0x1F889A=0x1234E18 \\
        --sym '[r2+4]+0x30:4' --sym '[r2+8]+0x5C:4' --sym '0x1234E18:4'

Addresses are CP Ghidra addresses (file offset + 0x108000 for ``cpapp-b.bin``; CP code runs
identity-mapped). ``--sym ADDR:LEN`` takes an address expression: numbers, concrete registers given with
``--reg``, ``+``/``-`` and ``[x]`` (the 32-bit little-endian word at x, read from the memory source).
Calls are followed to ``--call-depth``; a call with a symbolic target, deeper than that, or named with
``--skip-call SITE[=VALUE]`` returns a fresh symbol (or VALUE) instead, and the report lists each such
stub as an assumption. Memory outside the source (an absent rung page, or anything but the image without
a rung) stays unconstrained and is listed too.

Why Python and not Rust (owner rule for hot-path tools): this is angr orchestration, a one-shot analysis
whose work is done inside angr/z3; there is no hot path to port.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
REQUIREMENTS = REPO_ROOT / "requirements-tools.txt"
from tools.research.probe_fence import LEAD_STAMP, text_is_lead  # noqa: E402 - shared fence
LEAD_SENTENCE = (f"{LEAD_STAMP}: [I] symbolic-execution lead only. It names inputs under which a path "
                 "exists in a bounded model with stubs; it is not evidence, not an observation and not a "
                 "firmware contract. Confirm with a trace query, a probe run or the camera.")
STUB_ADDR = 0xFFFF0F00
END_ADDR = 0xFFFF0E00
PAGE = 0x1000
DEFAULT_ANGR_PIN = "angr==10.0.8"


class SymreachError(ValueError):
    pass


class LeadFenceError(Exception):
    """A symreach lead was offered where evidence is required."""


# ---- fence (mirrors probe_fence: stamp in text, "lead": true in JSON) ---------------------

def lead_reason(path) -> Optional[str]:
    p = Path(path)
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    if text_is_lead(text):
        return f"{p}: carries {LEAD_STAMP}"
    if p.suffix == ".json":
        try:
            if json.loads(text).get("lead") is True:
                return f"{p}: symreach lead receipt"
        except (ValueError, AttributeError):
            pass
    return None


def refuse_lead(path, use: str) -> None:
    why = lead_reason(path)
    if why:
        raise LeadFenceError(f"{use}: refused, {why}. Symbolic leads are [I] hypotheses, never evidence (Gap 8).")


# ---- setup -----------------------------------------------------------------------------

def angr_pin(requirements: Path = REQUIREMENTS) -> str:
    try:
        for line in requirements.read_text(encoding="utf-8").splitlines():
            if re.match(r"^angr\s*==", line.strip()):
                return line.strip()
    except OSError:
        pass
    return DEFAULT_ANGR_PIN


def ensure_ready(install: bool = False, store: Path | None = None, rung: str | None = None,
                 image: bool = True) -> list[str]:
    """Problems that stop the tool, each with the exact command that fixes it (empty list = ready).
    ``install=True`` installs the pinned angr into the running interpreter first."""
    problems: list[str] = []
    pin = angr_pin()
    try:
        if image:
            from tools.research import a6700_refs
            a6700_refs.resolve_image(None, None)
    except Exception as exc:  # noqa: BLE001 - every failure means the image is missing
        problems.append(f"CP image missing ({exc}): extract cpapp-b.bin from the ILCE-6700 firmware dump to the "
                        "path a6700_address_map names (docs/A6700_SESSION_SETUP.md section 2.7), or pass --image/--base")
    try:
        import angr  # noqa: F401
    except ImportError:
        if install:
            proc = subprocess.run([sys.executable, "-m", "pip", "install", pin], check=False)
            if proc.returncode != 0:
                problems.append(f"pip install {pin} failed (exit {proc.returncode}); see the pip output above")
        else:
            problems.append(f"angr is missing in {sys.executable}: run `{Path(sys.executable).name} -m pip "
                            f"install \"{pin}\"` (pinned in requirements-tools.txt) or "
                            "`python -m tools.research.a6700_symreach --setup`")
    if rung:
        store = (store or default_store()).expanduser()
        if not (store / "cosim" / rung / "pair.manifest.json").is_file():
            problems.append(f"rung {rung!r} not found under {store / 'cosim'}: set A6700_STORE or --store to the "
                            "rung store (inside WSL: ~/a6700-store; from Windows pass the store target, e.g. "
                            "//wsl.localhost/<distro>/home/<user>/a6700-xfs/store), or run without --rung to use "
                            "only the flat image")
    return problems


def default_store() -> Path:
    from project_paths import a6700_store
    return a6700_store()


# ---- memory sources --------------------------------------------------------------------

class MemorySource:
    """Concrete bytes for a page, or None (unbacked: stays symbolic)."""

    name = "none"

    def read(self, addr: int, n: int) -> Optional[bytes]:
        return None

    def word(self, addr: int) -> int:
        data = self.read(addr, 4)
        if data is None:
            raise SymreachError(f"[0x{addr:X}]: address not backed by the memory source ({self.name})")
        return int.from_bytes(data, "little")


class BytesSource(MemorySource):
    def __init__(self, regions: dict[int, bytes], name: str = "bytes") -> None:
        self.regions, self.name = dict(regions), name

    def read(self, addr: int, n: int) -> Optional[bytes]:
        for base, blob in self.regions.items():
            if base <= addr and addr + n <= base + len(blob):
                return blob[addr - base:addr - base + n]
        return None


class RungSource(MemorySource):
    def __init__(self, ram, label: str) -> None:
        self.ram, self.name = ram, label
        self.absent: list[int] = []

    def read(self, addr: int, n: int) -> Optional[bytes]:
        from tools.research.a6700_ram import RamError
        try:
            data, absent = self.ram.read(addr, n)
        except RamError:
            return None
        if absent:
            self.absent.append(addr)
            return None
        return data


# ---- address expressions ---------------------------------------------------------------

_TOK = re.compile(r"\s*(0x[0-9A-Fa-f]+|\d+|r1[0-2]|r[0-9]|sp|lr|[\[\]+-])")


def eval_addr(text: str, regs: dict[str, int], mem: MemorySource) -> int:
    toks, pos = [], 0
    while pos < len(text):
        m = _TOK.match(text, pos)
        if not m:
            raise SymreachError(f"bad address expression {text!r} at {text[pos:]!r}")
        toks.append(m.group(1))
        pos = m.end()
    i = 0

    def term() -> int:
        nonlocal i
        if i >= len(toks):
            raise SymreachError(f"{text!r}: truncated")
        t = toks[i]
        i += 1
        if t == "[":
            v = expr()
            if i >= len(toks) or toks[i] != "]":
                raise SymreachError(f"{text!r}: missing ]")
            i += 1
            return mem.word(v)
        if re.fullmatch(r"r\d+|sp|lr", t):
            if t not in regs:
                raise SymreachError(f"{text!r}: register {t} has no concrete --reg value")
            return regs[t]
        if t in "+-]":
            raise SymreachError(f"{text!r}: unexpected {t!r}")
        return int(t, 0)

    def expr() -> int:
        nonlocal i
        v = term()
        while i < len(toks) and toks[i] in "+-":
            op = toks[i]
            i += 1
            v = (v + term()) if op == "+" else (v - term())
        return v & 0xFFFFFFFF

    v = expr()
    if i != len(toks):
        raise SymreachError(f"{text!r}: trailing {toks[i:]}")
    return v


def parse_sym(spec: str) -> tuple[str, int]:
    expr, sep, n = spec.rpartition(":")
    if not sep or not expr:
        raise SymreachError(f"--sym {spec!r}: expected ADDR:LEN")
    length = int(n, 0)
    if not 1 <= length <= 64:
        raise SymreachError(f"--sym {spec!r}: LEN must be 1..64")
    return expr, length


ARG_REGS = ("r0", "r1", "r2", "r3")


def args_from_log(lines, label: str, hit: int = 1, regs: Sequence[str] = ARG_REGS) -> dict[str, int]:
    """F-123: the concrete ``regs`` of hit ``hit`` of gate ``label`` from ``pc_gates.log`` lines
    (``REGS name=LABEL hit=N r0=0x.. ...``). Registers the gate did not log are left out; a gate with no
    such hit is an error naming what the log has."""
    seen = 0
    for raw in lines:
        if not raw.startswith("REGS "):
            continue
        kv = dict(tok.split("=", 1) for tok in raw.split()[1:] if "=" in tok)
        if kv.get("name") != label:
            continue
        seen += 1
        if kv.get("hit") != str(hit):
            continue
        out = {}
        for r in regs:
            v = kv.get(r)
            if v is not None and re.fullmatch(r"0[xX][0-9a-fA-F]+|[0-9]+", v):
                out[r] = int(v, 0)
        if not out:
            raise SymreachError(f"--args-from: hit {hit} of {label} logged none of {', '.join(regs)} "
                                "(add regs=r0,r1,r2,r3 to the gate)")
        return out
    raise SymreachError(f"--args-from: gate {label} has {seen} REGS line(s) and no hit={hit} "
                        "(regs= missing on the gate, a wrong label, or fewer hits)")


def args_from_run(run: str, label: str, hit: int = 1, regs: Sequence[str] = ARG_REGS) -> dict[str, int]:
    """Resolve RUN (path, ``<prefix>-<name>`` or name under A6700_RUNS) and read its CP gate log."""
    from tools.research import a6700_gate_hits, a6700_gate_run, log_store
    try:
        run_dir = a6700_gate_run.resolve_run(run)
    except a6700_gate_run.GateRunError:
        run_dir = Path(run)
    try:
        logs = a6700_gate_hits.find_logs(run_dir, "cp")
    except a6700_gate_hits.HitsError as exc:
        raise SymreachError(f"--args-from: {exc}") from None
    return args_from_log(log_store.iter_log_lines(logs[0][1]), label, hit, regs)


def parse_kv(spec: str, what: str, need_value: bool) -> tuple[str, Optional[int]]:
    k, sep, v = spec.partition("=")
    if need_value and not sep:
        raise SymreachError(f"{what} {spec!r}: expected NAME=VALUE")
    return k.strip().lower(), (int(v, 0) if sep else None)


# ---- engine ----------------------------------------------------------------------------

@dataclass
class Request:
    entry: int
    target: int
    thumb: bool = True
    regs: dict[str, int] = field(default_factory=dict)
    sym_regs: list[str] = field(default_factory=list)
    sym_mem: list[tuple[str, int]] = field(default_factory=list)
    skip_calls: dict[int, Optional[int]] = field(default_factory=dict)
    avoid: list[int] = field(default_factory=list)
    call_depth: int = 1
    max_steps: int = 400
    max_paths: int = 8
    image: Optional[tuple[bytes, int]] = None      # (code bytes, base) for the angr loader


def run(req: Request, mem: MemorySource) -> dict:
    import angr
    claripy = _claripy()

    if req.image is None:
        raise SymreachError("no code image")
    code, base = req.image
    proj = angr.Project(
        _BlobIO(code), main_opts={"backend": "blob", "arch": "ARMEL", "base_addr": base, "entry_point": base},
        auto_load_libs=False)
    thumb = 1 if req.thumb else 0
    regs = {k.lower(): v & 0xFFFFFFFF for k, v in req.regs.items()}
    syms: dict[str, tuple[str, int, int]] = {}         # symbol name -> (label, addr or -1, bytes)
    assumptions: list[str] = []
    asts: dict = {}

    class Stub(angr.SimProcedure):
        def run(self):  # noqa: D401
            site = self.state.globals.get("stub_site", 0)
            val = self.state.globals.get("stub_value")
            if val is None:
                name = f"ret_{site:X}"
                return claripy.BVS(name, 32)
            return claripy.BVV(val, 32)

    proj.hook(STUB_ADDR, Stub())
    state = proj.factory.blank_state(
        addr=req.entry | thumb,
        add_options={angr.options.SYMBOL_FILL_UNCONSTRAINED_MEMORY, angr.options.SYMBOL_FILL_UNCONSTRAINED_REGISTERS})
    state.regs.lr = END_ADDR | 1
    for r, v in regs.items():
        setattr(state.regs, r, v)

    unbacked: set[int] = set()

    def load_page(st, page: int) -> None:
        # Per-state page set (globals are copied on fork; a frozenset is never shared mutably).
        pages = st.globals.get("pages", frozenset())
        if page in pages:
            return
        st.globals["pages"] = pages | {page}
        data = mem.read(page, PAGE)
        if data is None:
            if not (base <= page < base + len(code)):
                unbacked.add(page)
            return
        st.memory.store(page, data)

    def prefetch(st, addr_ast, n_ast) -> None:
        if addr_ast is None or st.solver.symbolic(addr_ast):
            return
        a = st.solver.eval(addr_ast)
        n = st.solver.eval(n_ast) if n_ast is not None and not st.solver.symbolic(n_ast) else 4
        for page in range(a & ~(PAGE - 1), a + max(n, 1), PAGE):
            load_page(st, page)

    def on_read(st):
        prefetch(st, _attrs(st).mem_read_address, _attrs(st).mem_read_length)

    def on_write(st):
        prefetch(st, _attrs(st).mem_write_address, _attrs(st).mem_write_length)

    for name in req.sym_regs:
        bvs = claripy.BVS(f"reg_{name}", 32)
        setattr(state.regs, name, bvs)
        syms[_var(bvs)] = (name, -1, 4)
        asts[_var(bvs)] = bvs
    for expr, length in req.sym_mem:
        addr = eval_addr(expr, regs, mem)
        for page in range(addr & ~(PAGE - 1), addr + length, PAGE):
            load_page(state, page)
        bvs = claripy.BVS(f"mem_{addr:X}", 8 * length)
        state.memory.store(addr, bvs, endness="Iend_LE")
        syms[_var(bvs)] = (expr, addr, length)
        asts[_var(bvs)] = bvs
    state.inspect.b("mem_read", when=angr.BP_BEFORE, action=on_read)
    state.inspect.b("mem_write", when=angr.BP_BEFORE, action=on_write)

    def on_exit(st):
        if _attrs(st).exit_jumpkind != "Ijk_Call":
            return
        tgt = _attrs(st).exit_target
        ret = st.solver.eval(st.regs.lr) & ~1 if not st.solver.symbolic(st.regs.lr) else 0
        site = next((s for s in req.skip_calls if ret in (s + 2, s + 4)), None)
        depth = len(st.callstack) - 1
        why = None
        if site is not None:
            why, value = "skip-call", req.skip_calls[site]
        elif st.solver.symbolic(tgt):
            why, value, site = "symbolic call target", None, ret
        elif not (base <= (st.solver.eval(tgt) & ~1) < base + len(code)):
            why, value, site = f"target 0x{st.solver.eval(tgt):X} outside the code image", None, ret
        elif depth >= req.call_depth:
            why, value, site = f"call depth {depth} >= {req.call_depth}", None, ret
        if why is None:
            return
        if site is None:
            site = ret
        st.globals["stub_site"] = site
        st.globals["stub_value"] = value
        note = f"call returning to 0x{ret:X}: {why}, returns " + (f"0x{value:X}" if value is not None
                                                                   else f"fresh symbol ret_{site:X}")
        st.globals["notes"] = st.globals.get("notes", ()) + (note,)
        _attrs(st).exit_target = claripy.BVV(STUB_ADDR, 32)

    state.inspect.b("exit", when=angr.BP_BEFORE, action=on_exit)

    simgr = proj.factory.simulation_manager(state)
    find = (req.target | thumb,)
    avoid = tuple(a | thumb for a in req.avoid) + (END_ADDR | 1, END_ADDR)
    simgr.explore(find=find, avoid=avoid, n=req.max_steps, num_find=req.max_paths * 8)

    paths: list[dict] = []
    seen: dict[tuple, dict] = {}
    names = set(syms)
    for st in simgr.found:
        rel = [c for c in st.solver.constraints if _vars(c) & names or any(v.startswith("ret_") for v in _vars(c))]
        blocks = [a & ~1 for a in st.history.bbl_addrs]
        example = {}
        constrained = set().union(*(_vars(c) for c in rel)) if rel else set()
        for vn, (label, addr, length) in syms.items():
            if vn not in constrained:
                example[label] = "unconstrained"
            else:
                example[label] = f"0x{st.solver.eval(asts[vn]):X}"
        # Paths that differ only in stubbed returns are variants of one input condition: group them.
        key = tuple(sorted({_fmt(c) for c in rel if _vars(c) & names}))
        if key in seen:
            seen[key]["variants"] += 1
            continue
        if len(paths) >= req.max_paths:
            continue
        seen[key] = {
            "input_condition": list(key),
            "variants": 1,
            "blocks": [f"0x{b:X}" for b in blocks],
            "constraints": sorted({_fmt(c) for c in rel}),
            "example": example,
            "stubs": list(st.globals.get("notes", ())),
        }
        paths.append(seen[key])
    stash = {k: len(v) for k, v in simgr.stashes.items() if v}
    assumptions.extend(f"unbacked page 0x{p:X} (unconstrained)" for p in sorted(unbacked))
    return {
        "lead": True, "stamp": LEAD_STAMP, "label": "[I]", "notice": LEAD_SENTENCE,
        "entry": f"0x{req.entry:X}", "target": f"0x{req.target:X}", "thumb": req.thumb,
        "memory_source": mem.name, "regs": {k: f"0x{v:X}" for k, v in regs.items()},
        "symbolic": [{"name": vn, "what": lab, "addr": (f"0x{a:X}" if a >= 0 else None), "bytes": n}
                     for vn, (lab, a, n) in syms.items()],
        "call_depth": req.call_depth, "max_steps": req.max_steps,
        "reached": bool(paths), "paths": paths, "stashes": stash, "assumptions": assumptions,
        "errored": [str(e.error)[:200] for e in simgr.errored[:5]],
    }


class _BlobIO:
    """cle accepts a file-like object; this keeps the image in memory (no temp file)."""

    def __new__(cls, data: bytes):
        import io
        return io.BytesIO(data)


def _var(ast) -> str:
    return next(iter(ast.variables))


def _vars(ast) -> set[str]:
    return set(ast.variables)


def _attrs(st):
    """Breakpoint variables: ``state.inspect.attrs`` from angr 10, ``state.inspect`` before."""
    return getattr(st.inspect, "attrs", st.inspect)


def _claripy():
    """claripy is a separate package up to angr 9 and ``angr.claripy`` from angr 10."""
    try:
        import claripy
    except ImportError:
        from angr import claripy  # type: ignore[no-redef]
    return claripy


def _fmt(c) -> str:
    return re.sub(r"\s+", " ", str(c))[:400]


# ---- report ----------------------------------------------------------------------------

def format_report(res: dict) -> list[str]:
    out = [res["notice"], f"[I] entry {res['entry']} target {res['target']} ({'Thumb' if res['thumb'] else 'ARM'}), "
           f"memory {res['memory_source']}, call depth {res['call_depth']}, steps {res['max_steps']}"]
    for s in res["symbolic"]:
        out.append(f"[I] symbolic {s['name']}: {s['what']}" + (f" at {s['addr']}" if s["addr"] else "")
                   + f" ({s['bytes']} bytes)")
    if not res["reached"]:
        out.append(f"[I] target not reached within the bounds (stashes {res['stashes']})")
    for i, p in enumerate(res["paths"], 1):
        out.append(f"[I] path {i} ({p['variants']} found state(s) with this input condition): "
                   f"blocks {' '.join(p['blocks'])}")
        for c in p["input_condition"]:
            out.append(f"[I]   input condition {c}")
        for c in p["constraints"]:
            if c not in p["input_condition"]:
                out.append(f"[I]   other constraint {c}")
        for k, v in p["example"].items():
            out.append(f"[I]   example {k} = {v}")
        for n in p["stubs"]:
            out.append(f"[I]   stub {n}")
    for a in res["assumptions"]:
        out.append(f"[I] assumption {a}")
    for e in res["errored"]:
        out.append(f"[I] errored state: {e}")
    return out


# ---- CLI -------------------------------------------------------------------------------

def _int(text: str) -> int:
    return int(text, 0)


def _image() -> tuple[bytes, int, str]:
    from tools.research import a6700_refs
    path, base = a6700_refs.resolve_image(None, None)
    return path.read_bytes(), base, path.name


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="a6700_symreach", description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="report missing setup and the command to fix it")
    ap.add_argument("--setup", action="store_true", help="install the pinned angr into this interpreter")
    ap.add_argument("--entry", type=_int)
    ap.add_argument("--target", type=_int)
    ap.add_argument("--arm", action="store_true", help="ARM, not Thumb")
    ap.add_argument("--rung", help="pair rung under <store>/cosim/ (CP RAM); default: flat image only")
    ap.add_argument("--store", type=Path, default=None, help="rung store (default: $A6700_STORE or ~/a6700-store)")
    ap.add_argument("--image", type=Path, help="flat code image (default: cpapp-b.bin)")
    ap.add_argument("--base", type=_int, help="load address of --image")
    ap.add_argument("--reg", action="append", default=[], metavar="rN=VALUE")
    ap.add_argument("--args-from", nargs=2, metavar=("RUN", "LABEL"),
                    help="F-123: take r0..r3 of a CP gate hit as --reg values (explicit --reg wins)")
    ap.add_argument("--args-hit", type=int, default=1, metavar="N", help="which hit of LABEL (default 1)")
    ap.add_argument("--sym-reg", action="append", default=[], metavar="rN")
    ap.add_argument("--sym", action="append", default=[], metavar="ADDR:LEN")
    ap.add_argument("--skip-call", action="append", default=[], metavar="SITE[=VALUE]")
    ap.add_argument("--avoid", action="append", default=[], type=_int)
    ap.add_argument("--call-depth", type=int, default=1)
    ap.add_argument("--max-steps", type=int, default=400)
    ap.add_argument("--max-paths", type=int, default=8)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--out", type=Path, help="also write the JSON lead receipt here (never under docs/evidence)")
    args = ap.parse_args(argv)
    try:
        from project_paths import normalize_wsl_path
        store = normalize_wsl_path(str(args.store)) if args.store else default_store()
        if args.check or args.setup:
            problems = ensure_ready(install=args.setup, store=store, rung=args.rung, image=not args.image)
            for p in problems:
                print(f"a6700_symreach: {p}", file=sys.stderr)
            if not problems:
                print("a6700_symreach: ready")
            return 1 if problems else 0
        if args.entry is None or args.target is None:
            raise SymreachError("--entry and --target are required")
        problems = ensure_ready(store=store, rung=args.rung, image=not args.image)
        if problems:
            raise SymreachError("; ".join(problems))
        if args.out and "docs" in args.out.resolve().parts and "evidence" in args.out.resolve().parts:
            raise LeadFenceError("--out: a symbolic lead may not be written into docs/evidence")
        if args.image:
            code, base = args.image.read_bytes(), args.base
            if base is None:
                raise SymreachError("--image needs --base")
            img_name = args.image.name
        else:
            code, base, img_name = _image()
        regs = {}
        if args.args_from:
            regs.update(args_from_run(args.args_from[0], args.args_from[1], args.args_hit))
            regs = {k: v for k, v in regs.items() if k not in {r.lower() for r in args.sym_reg}}
            print("a6700_symreach: --args-from " + " ".join(f"{k}=0x{v:X}" for k, v in regs.items()),
                  file=sys.stderr)
        regs.update(dict(parse_kv(s, "--reg", True) for s in args.reg))
        req = Request(entry=args.entry, target=args.target, thumb=not args.arm, regs=regs,
                      sym_regs=[s.lower() for s in args.sym_reg], sym_mem=[parse_sym(s) for s in args.sym],
                      skip_calls={int(k, 0): v for k, v in (parse_kv(s, "--skip-call", False) for s in args.skip_call)},
                      avoid=args.avoid, call_depth=args.call_depth, max_steps=args.max_steps,
                      max_paths=args.max_paths, image=(code, base))
        if args.rung:
            from tools.research import a6700_ram
            paths, tag = a6700_ram.rung_paths(store.expanduser(), args.rung)
            ram, _info = a6700_ram.open_rung_ram(paths["cp"], tag, "cp")
            with ram:
                res = run(req, RungSource(ram, f"rung {args.rung} (CP)"))
        else:
            res = run(req, BytesSource({base: code}, f"flat image {img_name}"))
    except (SymreachError, LeadFenceError, OSError) as exc:
        print(f"a6700_symreach: {exc}", file=sys.stderr)
        return 2
    if args.out:
        args.out.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(res, indent=2) if args.json else "\n".join(format_report(res)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
