"""Query a recorded run window offline (review recommendation 1 and gap 7, F-107).

A run started with ``a6700_gate_run --trace cp`` loads the log-only ``window_trace`` TCG plugin
(emulators checkout: ``emulators/qemu-a6700/tools/window_trace.c``), which writes binary tables to
``<run>/<side>/trace/``. This tool answers questions from them; nothing is run again:

    python -m tools.research.a6700_trace who-wrote  --run e9641-w1 0x1705D04+8 [--at EPOCH]
    python -m tools.research.a6700_trace callers    --run e9641-w1 0x6C3D98       # observed, incl. vtable
    python -m tools.research.a6700_trace never-ran  --run e9641-w1 0x754CAA 0x75D890-0x75D900 [--file F]
    python -m tools.research.a6700_trace read-never-written --run e9641-w1 [--top 50]
    python -m tools.research.a6700_trace irqs       --run e9641-w1 [--enabled-never-raised]
    python -m tools.research.a6700_trace watch      --run e9641-w1 [--range 0] [--limit 100]
    python -m tools.research.a6700_trace mmio       --run e9641-w1 [--unmodelled]
    python -m tools.research.a6700_trace slice      --run e9641-w1 r3 --at 0x6BB232     # needs --trace-insn
    python -m tools.research.a6700_trace meta       --run e9641-w1
    python -m tools.research.a6700_trace setup                                         # ensure_ready()

``who-wrote`` is one hop (the last and first store per word); ``slice`` is the whole chain, back to
a constant, a device register read, memory no traced instruction stored (DMA, a link frame or rung
RAM) or the window start. Queries run in the native reader ``tools/native/a6700-trace`` (Rust; built
on first use by ``ensure_ready``) with a pure-Python fallback (``--engine python``); both return the
same JSON. Icounts are the plugin's own counts and are shown as approximate epochs (``~E``) through
``a6700_gate_run.epoch_index``.
"""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import project_paths  # noqa: E402

CRATE_DIR = REPO_ROOT / "tools" / "native" / "a6700-trace"
PLUGIN_NAME = "window_trace"
PLUGIN_OUT_ROOT = REPO_ROOT / "artifacts" / "a6700-boot" / "plugins"
MAGIC = b"A6700TR1"
MAX_TB_BYTES = 4096
SLICE_MAX_STEPS = 200
#: CP GICv2 bases (emulators sony-a6700-cp.c CP_GIC_DIST / CP_GIC_CPU)
CP_GICD, CP_GICC = 0xF13A1000, 0xF13A2000
FUNC_DEFAULT_LEN = 0x400
SIDES = ("cp", "ap")

REC = {"cov": 40, "edges": 40, "lastw": 56, "rbw": 32, "mmio": 88, "irq": 40, "watch": 40, "insn": 288}
EDGE_KINDS = {1: "call", 2: "jump", 3: "table", 4: "load-pc"}


class TraceError(RuntimeError):
    """A missing input or a bad query (exit 2)."""


def say(msg: str) -> None:
    print(f"a6700_trace: {msg}", file=sys.stderr)


# ---- setup (ensure_ready) ----------------------------------------------------------------------

def native_binary(environ=None) -> Path:
    environ = os.environ if environ is None else environ
    if environ.get("A6700_TRACE_BIN"):
        return Path(environ["A6700_TRACE_BIN"])
    exe = "a6700-trace.exe" if os.name == "nt" else "a6700-trace"
    return CRATE_DIR / "target" / "release" / exe


def ensure_native(environ=None, quiet: bool = False) -> Optional[Path]:
    """Build the Rust reader when it is missing or older than its sources. None when cargo is absent."""
    binary = native_binary(environ)
    srcs = [CRATE_DIR / "Cargo.toml", *sorted((CRATE_DIR / "src").glob("*.rs"))]
    newest = max(p.stat().st_mtime for p in srcs)
    if binary.is_file() and binary.stat().st_mtime >= newest:
        return binary
    if (environ or os.environ).get("A6700_TRACE_BIN"):
        return binary if binary.is_file() else None
    cargo = shutil.which("cargo")
    if not cargo:
        if not quiet:
            say("native reader not built and cargo not found (install Rust from https://rustup.rs); "
                "using the pure-Python engine")
        return None
    say(f"building the native reader: cargo build --release --manifest-path {CRATE_DIR / 'Cargo.toml'}")
    proc = subprocess.run([cargo, "build", "--release", "--manifest-path", str(CRATE_DIR / "Cargo.toml")],
                          capture_output=True, text=True)
    if proc.returncode != 0 or not binary.is_file():
        say(f"native build failed, using the pure-Python engine: {proc.stderr.strip()[-400:]}")
        return None
    return binary


def plugin_source(environ=None) -> Path:
    src = project_paths.emulator_dir("qemu-a6700", env=environ) / "tools" / f"{PLUGIN_NAME}.c"
    if not src.is_file():
        raise TraceError(f"needs the emulators checkout with {src.name}: clone AlphaPrism-dev/emulators beside "
                         f"this checkout or set {project_paths.EMULATORS_ENV} (looked for {src})")
    return src


def plugin_include(environ=None) -> Path:
    """Directory with qemu-plugin.h of a QEMU 11.1 tree (plugin API 7): A6700_PLUGIN_INCLUDE, else the tree
    named by the ``tree.json`` manifest beside ``QBIN`` (F-113, written by build_qemu.sh A6700_BIN_ID=...),
    else the first ``<a6700_qemu_build>/*/tree/qemu-*/include/plugins`` (the trees build_qemu.sh creates)."""
    environ = os.environ if environ is None else environ
    if not environ.get("A6700_PLUGIN_INCLUDE") and environ.get("QBIN"):
        from tools.research import a6700_probe_poke
        try:
            tree = a6700_probe_poke.tree_from_bin_manifest(Path(os.path.expanduser(environ["QBIN"])))
        except a6700_probe_poke.ProbeError as exc:
            raise TraceError(str(exc)) from None
        if tree is not None:
            return tree / "include" / "plugins"
    if environ.get("A6700_PLUGIN_INCLUDE"):
        inc = Path(os.path.expanduser(environ["A6700_PLUGIN_INCLUDE"]))
        if (inc / "qemu-plugin.h").is_file():
            return inc
        raise TraceError(f"A6700_PLUGIN_INCLUDE={inc} holds no qemu-plugin.h")
    build = environ.get("A6700_QEMU_BUILD") or project_paths.host_config(REPO_ROOT, environ).get("a6700_qemu_build") \
        or "~/qemu-a6700-build"
    root = Path(os.path.expanduser(build))
    for cand in sorted(root.glob("*/tree/qemu-*/include/plugins/qemu-plugin.h")):
        if "QEMU_PLUGIN_VERSION 7" in cand.read_text(errors="replace"):
            return cand.parent
    raise TraceError(f"needs a QEMU 11.1 source tree for qemu-plugin.h: build QEMU once with "
                     f"emulators/qemu-a6700/build_qemu.sh (tree under {root}/<id>/tree) or set "
                     "A6700_PLUGIN_INCLUDE to its include/plugins directory")


def plugin_path(environ=None, build: bool = True) -> Path:
    """The trace plugin: A6700_TRACE_PLUGIN, else ``artifacts/a6700-boot/plugins/trace-<src sha12>/``,
    built there from the emulators source when missing (content-addressed: never overwrites a build)."""
    environ = os.environ if environ is None else environ
    if environ.get("A6700_TRACE_PLUGIN"):
        p = Path(os.path.expanduser(environ["A6700_TRACE_PLUGIN"]))
        if not p.is_file():
            raise TraceError(f"A6700_TRACE_PLUGIN={p} does not exist")
        return p
    src = plugin_source(environ)
    sha = hashlib.sha256(src.read_bytes()).hexdigest()[:12]
    out = PLUGIN_OUT_ROOT / f"trace-{sha}" / f"lib{PLUGIN_NAME}.so"
    if out.is_file() or not build:
        return out
    if os.name == "nt":
        raise TraceError(f"the trace plugin {out} is not built; build it on the WSL/Linux side "
                         "(python -m tools.research.a6700_trace setup)")
    inc = plugin_include(environ)
    tree = inc.parent.parent
    script = src.parent.parent / "build_plugin.sh"       # the single plugin build entry point (F-112)
    say(f"building the trace plugin {out.name} from {src} (tree {tree})")
    cmd = ["bash", str(script), str(tree), PLUGIN_NAME, str(out.parent)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0 or not out.is_file():
        raise TraceError(f"trace plugin build failed: {' '.join(cmd)}\n{proc.stderr[-800:]}")
    return out


def ensure_ready(environ=None, plugin: bool = True) -> dict:
    """Everything the trace needs on this host: native reader (optional), plugin (on Linux/WSL)."""
    state = {"native": str(ensure_native(environ) or "") or None}
    if plugin:
        state["plugin"] = str(plugin_path(environ, build=os.name != "nt"))
    try:
        import capstone  # noqa: F401
        state["capstone"] = True
    except ImportError:
        state["capstone"] = False
    return state


# ---- gate_run integration ------------------------------------------------------------------------

WATCH_RE = re.compile(r"^(cp|ap):(?:0x)?([0-9a-fA-F]+)\+([0-9a-fA-Fx]+):(r|w|rw)$")


def parse_watch(spec: str) -> Tuple[str, str]:
    """``cp:ADDR+LEN:r|w|rw`` -> (side, plugin watch value)."""
    m = WATCH_RE.match(spec.strip())
    if not m:
        raise TraceError(f"--watch {spec!r}: expected cp:ADDR+LEN:r|w|rw or ap:ADDR+LEN:r|w|rw")
    try:
        length = int(m.group(3), 0)              # decimal or 0x-hex, as the plugin parses it
    except ValueError:
        raise TraceError(f"--watch {spec!r}: LEN is decimal or 0x-hex") from None
    if length <= 0:
        raise TraceError(f"--watch {spec!r}: LEN must be positive")
    return m.group(1), f"{m.group(2)}+{length}:{m.group(4)}"


def parse_insn_spec(spec: str) -> Tuple[int, int]:
    """``cp:LO-HI`` or ``cp:FUNC[+LEN]`` (LEN default 0x400) -> (lo, hi)."""
    if not spec.startswith("cp:"):
        raise TraceError("--trace-insn is CP only: cp:LO-HI or cp:FUNC[+LEN]")
    body = spec[3:]
    try:
        if "-" in body:
            lo, hi = (int(x, 16) for x in body.split("-", 1))
        else:
            a, _, ln = body.partition("+")
            lo = int(a, 16) & ~1
            hi = lo + (int(ln, 0) if ln else FUNC_DEFAULT_LEN)
    except ValueError:
        raise TraceError(f"--trace-insn {spec!r}: hex addresses expected") from None
    if hi <= lo:
        raise TraceError(f"--trace-insn {spec!r}: empty range")
    return lo, hi


def parse_window(text: str) -> Tuple[int, int]:
    m = re.fullmatch(r"(\d+)\.\.(\d+)", text.strip())
    if not m or int(m.group(2)) <= int(m.group(1)):
        raise TraceError(f"--window {text!r}: expected EPOCH_A..EPOCH_B with A < B")
    return int(m.group(1)), int(m.group(2))


def plugin_args(side: str, out_dir: Path, watches: Sequence[str] = (), insn: Optional[Tuple[int, int]] = None,
                window: Optional[Tuple[int, int]] = None) -> List[str]:
    args = [f"out={out_dir.as_posix()}", f"side={side}"]
    if side == "cp":
        args += [f"gicc={CP_GICC:x}", f"gicd={CP_GICD:x}"]
    elif not watches:
        args += ["mem=off"]          # AP: coverage and edges only unless a watch needs the memory callback
    args += [f"watch={w}" for w in watches]
    if insn:
        args += [f"insn={insn[0]:x}-{insn[1]:x}"]
        if window:
            args += [f"insn_from_ns={window[0] * 1_000_000}", f"insn_to_ns={window[1] * 1_000_000}"]
    return args


def runner_tokens(plugin: Path, args: Sequence[str]) -> str:
    """Runner tokens (``CP_MORE``/``AP_MORE``) that load the plugin; dropped from the pair identity by
    ``a6700_cosim_snapshot.runner_identity_args`` because the plugin is log-only."""
    value = ",".join([plugin.as_posix(), *args])
    if " " in value:
        raise TraceError(f"a space in the trace plugin arguments would split the runner tokens: {value}")
    return f"--qemu-arg=-plugin --qemu-arg={value}"


def gate_run_env(args, run_dir: Path, environ: dict) -> Tuple[Dict[str, str], List[str]]:
    """Env additions and notes for ``a6700_gate_run --trace/--watch/--trace-insn/--window``."""
    sides = set()
    trace = getattr(args, "trace", None)
    if trace:
        sides |= {"cp", "ap"} if trace == "both" else {trace}
    watches: Dict[str, List[str]] = {"cp": [], "ap": []}
    for spec in getattr(args, "watch", None) or []:
        side, value = parse_watch(spec)
        watches[side].append(value)
        sides.add(side)
    insn = parse_insn_spec(args.trace_insn) if getattr(args, "trace_insn", None) else None
    window = parse_window(args.window) if getattr(args, "window", None) else None
    if window and not insn:
        raise TraceError("--window bounds the instruction trace; it needs --trace-insn")
    if insn:
        sides.add("cp")
    if not sides:
        return {}, []
    plugin = plugin_path(environ)
    if not plugin.is_file():
        raise TraceError(f"trace plugin not built: {plugin} (run: python -m tools.research.a6700_trace setup)")
    out: Dict[str, str] = {}
    notes = [f"trace plugin {plugin} sha256 {hashlib.sha256(plugin.read_bytes()).hexdigest()[:16]} (log-only)"]
    for side in sorted(sides):
        pargs = plugin_args(side, run_dir / side / "trace", watches[side], insn if side == "cp" else None, window)
        toks = runner_tokens(plugin, pargs)
        key = f"{side.upper()}_MORE"
        out[key] = f"{environ[key]} {toks}" if (environ.get(key) or "").strip() else toks
        notes.append(f"trace {side}: {','.join(pargs)}")
    return out, notes


def summary_block(run_dir: Path) -> dict:
    """``trace`` block of the gate summary: per side the file sizes, sha256 and meta counts."""
    block: dict = {}
    for side in SIDES:
        d = Path(run_dir) / side / "trace"
        if not d.is_dir():
            continue
        files = {}
        for p in sorted(d.glob("*.bin")):
            files[p.name] = {"bytes": p.stat().st_size, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
        meta = read_meta(d)
        block[side] = {"dir": str(d), "files": files, "complete": meta.get("complete"),
                       "counts": meta.get("counts"), "total_icount": meta.get("total_icount")}
    return {"trace": block} if block else {}


# ---- tables (pure Python engine) ---------------------------------------------------------------

def read_meta(d: Path) -> dict:
    try:
        return json.loads((Path(d) / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


class Table:
    def __init__(self, d: Path, kind: str):
        p = Path(d) / f"{kind}.bin"
        self.path = p
        self.data = p.read_bytes() if p.is_file() else None
        self.rec = REC[kind]
        self.n = 0
        if self.data is None:
            return
        if len(self.data) < 32 or self.data[:8] != MAGIC:
            raise TraceError(f"{p}: not an a6700-trace table")
        rs, count = struct.unpack_from("<IQ", self.data, 20)
        if rs != self.rec:
            raise TraceError(f"{p}: record size {rs} (expected {self.rec})")
        avail = (len(self.data) - 32) // self.rec
        self.n = avail if count == 2 ** 64 - 1 else min(count, avail)

    def need(self) -> "Table":
        if self.data is None:
            raise TraceError(f"{self.path.name} missing (plugin option off, or the run ended before exit)")
        return self

    def unpack(self, fmt: str, i: int) -> tuple:
        return struct.unpack_from(fmt, self.data, 32 + i * self.rec)


LASTW_F = "<QQQQQQIBB"
WATCH_F = "<IIQQQQ"


def _lastw_row(t: Table, i: int) -> dict:
    a, lpc, lv, lic, fpc, fic, cnt, sz, off = t.unpack(LASTW_F, i)
    return {"addr": a, "last_pc": lpc, "last_val": lv, "last_ic": lic, "first_pc": fpc, "first_ic": fic,
            "count": cnt, "last_size": sz, "last_off": off}


def _watch_row(t: Table, i: int) -> dict:
    r, f, a, pc, v, ic = t.unpack(WATCH_F, i)
    return {"range": r, "flags": f, "addr": a, "pc": pc, "value": v, "ic": ic}


class PyEngine:
    name = "python"

    def __init__(self, d: Path):
        self.d = Path(d)

    def who_wrote(self, lo: int, hi: int, before: Optional[int] = None) -> dict:
        rows = []
        t = Table(self.d, "lastw")
        if t.data is not None:
            keys = [t.unpack("<Q", i)[0] for i in range(t.n)]
            i = bisect.bisect_left(keys, lo & ~3)
            while i < t.n and keys[i] < hi:
                rows.append(_lastw_row(t, i))
                i += 1
        watched = []
        w = Table(self.d, "watch")
        for i in range(w.n):
            r = _watch_row(w, i)
            size = (r["flags"] >> 8) & 0xFF
            if r["flags"] & 1 and r["addr"] < hi and r["addr"] + max(size, 1) > lo and \
                    (before is None or r["ic"] <= before):
                watched.append(r)
        return {"lastw": rows, "watch": watched}

    def callers(self, lo: int, hi: int) -> dict:
        t = Table(self.d, "edges").need()
        out = []
        for i in range(t.n):
            s, tg, kind, ss, cnt, fic = t.unpack("<QQIIQQ", i)
            if lo <= tg < hi:
                out.append({"site": s, "target": tg, "kind": kind, "site_size": ss, "count": cnt, "first_ic": fic})
        return {"edges": out}

    def ran(self, ranges: Sequence[Tuple[int, int]]) -> dict:
        t = Table(self.d, "cov").need()
        recs = [t.unpack("<QIIQQQ", i) for i in range(t.n)]
        keys = [r[0] for r in recs]
        out = []
        for lo, hi in ranges:
            i = bisect.bisect_left(keys, max(lo - MAX_TB_BYTES, 0))
            tbs = count = 0
            first, last = 2 ** 64 - 1, 0
            while i < len(recs) and recs[i][0] < hi:
                va, size, _n, cnt, fic, lic = recs[i]
                if va + size > lo:
                    tbs += 1
                    count += cnt
                    first, last = min(first, fic), max(last, lic)
                i += 1
            row = {"lo": lo, "hi": hi, "tbs": tbs, "count": count}
            if tbs:
                row.update(first_ic=first, last_ic=last)
            out.append(row)
        return {"ranges": out}

    def rnw(self, top: int) -> dict:
        t = Table(self.d, "rbw").need()
        rows = [t.unpack("<QQQII", i) for i in range(t.n)]
        rows = [r for r in rows if not r[4] & 1]
        rows.sort(key=lambda r: (-r[3], r[0]))
        sel = rows if top == 0 else rows[:top]
        return {"total": len(rows), "words": [{"addr": a, "first_pc": pc, "first_ic": ic, "count": c,
                                               "size": (f >> 8) & 0xFF} for a, pc, ic, c, f in sel]}

    def irqs(self) -> dict:
        t = Table(self.d, "irq").need()
        per: Dict[int, list] = {}
        entries = 0
        for i in range(t.n):
            kind, intid, ic, _pc, _to, _v = t.unpack("<IIQQQQ", i)
            if kind == 1:
                entries += 1
                continue
            e = per.setdefault(intid, [0, 0, 0, 0, 2 ** 64 - 1, 0])
            if kind == 2:
                e[0] += 1
                e[4], e[5] = min(e[4], ic), max(e[5], ic)
            elif 3 <= kind <= 5:
                e[kind - 2] += 1
        rows = []
        for intid in sorted(per):
            e = per[intid]
            row = {"intid": intid, "acks": e[0], "eois": e[1], "enables": e[2], "disables": e[3]}
            if e[0]:
                row.update(first_ack_ic=e[4], last_ack_ic=e[5])
            rows.append(row)
        return {"entries": entries, "intids": rows}

    def watch(self, rng: int = -1, limit: int = 0) -> dict:
        t = Table(self.d, "watch").need()
        rows, total = [], 0
        for i in range(t.n):
            r = _watch_row(t, i)
            if rng >= 0 and r["range"] != rng:
                continue
            total += 1
            if limit == 0 or len(rows) < limit:
                rows.append(r)
        return {"total": total, "records": rows}

    def mmio(self) -> dict:
        t = Table(self.d, "mmio").need()
        keys = ("addr", "phys", "reads", "writes", "first_pc", "last_pc", "last_rval", "last_wval", "first_ic",
                "last_ic", "dev")
        return {"regs": [dict(zip(keys, t.unpack("<QQQQQQQQQQI", i))) for i in range(t.n)]}

    def slice(self, decode_path: Path, target: str, at: int) -> dict:
        return slice_records(load_insns(self.d), load_decode(decode_path), target, at)


class NativeEngine:
    name = "native"

    def __init__(self, d: Path, binary: Path):
        self.d, self.binary = Path(d), binary

    def _q(self, *args) -> dict:
        proc = subprocess.run([str(self.binary), args[0], str(self.d), *map(str, args[1:])],
                              capture_output=True, text=True)
        if proc.returncode != 0:
            raise TraceError(proc.stderr.strip() or f"native reader failed ({proc.returncode})")
        return json.loads(proc.stdout)

    def who_wrote(self, lo, hi, before=None):
        return self._q("who-wrote", lo, hi, *([before] if before is not None else []))

    def callers(self, lo, hi):
        return self._q("callers", lo, hi)

    def ran(self, ranges):
        return self._q("ran", *[x for r in ranges for x in r])

    def rnw(self, top):
        return self._q("rnw", top)

    def irqs(self):
        return self._q("irqs")

    def watch(self, rng=-1, limit=0):
        return self._q("watch", rng, limit)

    def mmio(self):
        return self._q("mmio")

    def slice(self, decode_path, target, at):
        return self._q("slice", decode_path, target, at)


def engine_for(d: Path, engine: str = "auto"):
    if engine == "python":
        return PyEngine(d)
    binary = ensure_native(quiet=engine == "auto")
    if binary is None:
        if engine == "native":
            raise TraceError(f"native reader not available: cargo build --release --manifest-path "
                             f"{CRATE_DIR / 'Cargo.toml'}")
        return PyEngine(d)
    return NativeEngine(d, binary)


# ---- instruction trace and slicer (gap 7) ------------------------------------------------------

INSN_HEAD = "<QQIBBH16III"


def load_insns(d: Path) -> List[dict]:
    t = Table(d, "insn").need()
    out = []
    for i in range(t.n):
        h = t.unpack(INSN_HEAD, i)
        pc, ic, op, size, nmem, flags = h[:6]
        regs = list(h[6:22])
        mems = []
        for k in range(min(nmem, 8)):
            a, v, f, _ = struct.unpack_from("<QQII", t.data, 32 + i * t.rec + 96 + 24 * k)
            mems.append((a, v, f))
        out.append({"pc": pc, "ic": ic, "opcode": op, "size": size, "flags": flags, "regs": regs, "mems": mems})
    return out


REG_NUM = {**{f"r{i}": i for i in range(16)}, "sb": 9, "sl": 10, "fp": 11, "ip": 12, "sp": 13, "lr": 14, "pc": 15}


def decode_key(op: int, size: int, thumb: bool) -> str:
    return f"{op & ((1 << (8 * size)) - 1):08x}:{size}:{int(thumb)}"


def decode_insns(insns: Sequence[dict]) -> Dict[str, dict]:
    """Register def/use per distinct instruction (Capstone): writes, reads, load destinations and store
    sources in access order. The slicer follows only these; flags and coprocessor registers are not
    followed."""
    try:
        import capstone
        from capstone import arm as carm
    except ImportError:
        raise TraceError("slice needs Capstone in the venv (pip install capstone; scripts/bootstrap installs it)") \
            from None
    mds = {}
    for thumb in (False, True):
        md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB if thumb else capstone.CS_MODE_ARM)
        md.detail = True
        mds[thumb] = md
    out: Dict[str, dict] = {}
    for r in insns:
        thumb = bool(r["flags"] & 1)
        key = decode_key(r["opcode"], r["size"], thumb)
        if key in out:
            continue
        code = (r["opcode"] & ((1 << (8 * r["size"])) - 1)).to_bytes(r["size"], "little")
        ins = next(mds[thumb].disasm(code, r["pc"]), None)
        if ins is None:
            out[key] = {"text": "?", "w": [], "r": [], "ld": [], "st": []}
            continue
        rd, wr = ins.regs_access()
        names = lambda regs: sorted({REG_NUM[n] for n in (ins.reg_name(x) for x in regs) if n in REG_NUM})
        mn = ins.mnemonic.split(".")[0]
        regops = [REG_NUM.get(ins.reg_name(o.reg)) for o in ins.operands if o.type == carm.ARM_OP_REG]
        regops = [x for x in regops if x is not None]
        ld: List[int] = []
        st: List[int] = []
        if mn.startswith(("ldm", "pop")):
            ld = regops[1:] if mn.startswith("ldm") else regops
        elif mn.startswith("ldr"):
            ld = regops[:2] if mn.startswith("ldrd") or mn.startswith("ldrexd") else regops[:1]
        elif mn.startswith(("stm", "push")):
            st = regops[1:] if mn.startswith("stm") else regops
        elif mn.startswith("str"):
            st = regops[:2] if mn.startswith("strd") else (regops[1:2] if mn.startswith("strex") else regops[:1])
        out[key] = {"text": f"{ins.mnemonic} {ins.op_str}".strip(), "w": names(wr), "r": names(rd),
                    "ld": ld, "st": st}
    return out


def write_decode(path: Path, table: Dict[str, dict]) -> None:
    """Text form for the Rust reader: KEY|w|r|ld|st|text, register lists comma separated ('-' empty)."""
    lst = lambda xs: ",".join(map(str, xs)) or "-"
    lines = [f"{k}|{lst(v['w'])}|{lst(v['r'])}|{lst(v['ld'])}|{lst(v['st'])}|{v['text']}" for k, v in
             sorted(table.items())]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def load_decode(path: Path) -> Dict[str, dict]:
    out = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        parts = line.split("|", 5)
        if len(parts) != 6:
            continue
        lst = lambda s: [] if s == "-" else [int(x) for x in s.split(",")]
        out[parts[0]] = {"w": lst(parts[1]), "r": lst(parts[2]), "ld": lst(parts[3]), "st": lst(parts[4]),
                         "text": parts[5]}
    return out


def parse_target(text: str) -> Tuple[str, int]:
    t = text.strip().lower()
    if t in REG_NUM:
        return "reg", REG_NUM[t]
    try:
        return "mem", int(t, 16)
    except ValueError:
        raise TraceError(f"slice target {text!r}: a register (r0..r15, sp, lr) or a hex address") from None


def resolve_at(insns: Sequence[dict], at: str) -> int:
    """``--at PC`` (last traced execution of PC) or ``--at ic:N`` (first record at or after icount N)."""
    if at.startswith("ic:"):
        n = int(at[3:], 0)
        for i, r in enumerate(insns):
            if r["ic"] >= n:
                return i
        raise TraceError(f"no traced instruction at or after icount {n}")
    pc = int(at, 16) & ~1
    for i in range(len(insns) - 1, -1, -1):
        if insns[i]["pc"] == pc:
            return i
    raise TraceError(f"pc 0x{pc:x} was not traced (outside --trace-insn range or window)")


def slice_records(insns: Sequence[dict], dec: Dict[str, dict], target: str, at: int) -> dict:
    """Backward slice. ``target`` is ``reg:N`` or ``mem:ADDR``; ``at`` is a record index (the value
    before that instruction). The same algorithm as the Rust ``slice``; keep both in step."""
    kind, val = target.split(":")
    stack = [(kind, int(val), at)]
    seen = set()
    steps: List[dict] = []
    origins: List[dict] = []

    def d_of(r):
        return dec.get(decode_key(r["opcode"], r["size"], bool(r["flags"] & 1)),
                       {"w": [], "r": [], "ld": [], "st": [], "text": "?"})

    while stack and len(steps) < SLICE_MAX_STEPS:
        kind, x, i = stack.pop()
        if (kind, x, i) in seen:
            continue
        seen.add((kind, x, i))
        if kind == "reg":
            v = insns[i]["regs"][x] if i < len(insns) else 0
            if x == 15:
                origins.append({"kind": "constant", "what": "pc", "idx": i, "value": v})
                continue
            found = None
            for k in range(i - 1, -1, -1):
                if x in d_of(insns[k])["w"]:
                    found = ("def", k)
                    break
                if insns[k]["regs"][x] != v:
                    found = ("untraced", k)
                    break
            if found is None:
                origins.append({"kind": "window-start", "what": f"r{x}", "idx": i, "value": v})
                continue
            how, k = found
            r = insns[k]
            if how == "untraced":
                origins.append({"kind": "untraced", "what": f"r{x}", "idx": k, "pc": r["pc"], "ic": r["ic"],
                                "value": v})
                continue
            d = d_of(r)
            steps.append({"idx": k, "pc": r["pc"], "ic": r["ic"], "what": f"r{x}", "value": v, "text": d["text"]})
            if x in d["ld"]:
                j = d["ld"].index(x)
                loads = [m for m in r["mems"] if not m[2] & 1]
                if j >= len(loads):
                    origins.append({"kind": "load-unrecorded", "what": f"r{x}", "idx": k, "pc": r["pc"]})
                elif loads[j][2] & (1 << 16):
                    origins.append({"kind": "device", "addr": loads[j][0], "idx": k, "pc": r["pc"],
                                    "value": loads[j][1]})
                else:
                    stack.append(("mem", loads[j][0], k))
                continue
            srcs = [s for s in d["r"] if s != 15]
            if not srcs:
                origins.append({"kind": "constant", "what": f"r{x}", "idx": k, "pc": r["pc"], "value": v})
                continue
            for s in reversed(srcs):
                stack.append(("reg", s, k))
        else:
            found = None
            for k in range(i - 1, -1, -1):
                stores = [m for m in insns[k]["mems"] if m[2] & 1]
                for j, m in enumerate(stores):
                    if m[0] <= x < m[0] + max((m[2] >> 8) & 0xFF, 1):
                        found = (k, j, m)
                        break
                if found:
                    break
            if found is None:
                origins.append({"kind": "memory-before-window", "addr": x, "idx": i})
                continue
            k, j, m = found
            r = insns[k]
            d = d_of(r)
            steps.append({"idx": k, "pc": r["pc"], "ic": r["ic"], "what": f"[0x{x:x}]", "value": m[1],
                          "text": d["text"]})
            if j < len(d["st"]):
                stack.append(("reg", d["st"][j], k))
            else:
                origins.append({"kind": "store-unrecorded", "addr": x, "idx": k, "pc": r["pc"]})
    return {"target": target, "at": at, "steps": steps, "origins": origins, "truncated": bool(stack)}


# ---- epochs ------------------------------------------------------------------------------------

def epoch_mapper(run_dir: Optional[Path], side: str, total: Optional[int]):
    """(icount -> ~epoch, epoch -> last icount of that epoch); identity-free None when no run dir."""
    if run_dir is None:
        return (lambda _ic: None), None
    from tools.research import a6700_gate_run as gr
    to_epoch = gr.epoch_index(run_dir, side, total)
    start = gr._runctl_start(Path(run_dir) / side / gr.RUNCTL)
    rows = sorted(gr._timebase_rows(Path(run_dir) / gr.TIMEBASE, side))
    if start is None or not rows or not total:
        return to_epoch, None
    base_ic = start[0]
    scale = (rows[-1][0] - base_ic) / total if rows[-1][0] > base_ic else 1.0

    def to_ic(epoch: int) -> Optional[int]:
        machine = [ic for ic, e in rows if e <= epoch]
        if not machine:
            return 0
        return int((machine[-1] - base_ic) / scale)

    return to_epoch, to_ic


# ---- CLI ---------------------------------------------------------------------------------------

def parse_addr_len(text: str) -> Tuple[int, int]:
    a, _, ln = text.partition("+")
    lo = int(a, 16)
    return lo, lo + (int(ln, 0) if ln else 4)


def parse_range(text: str) -> Tuple[int, int]:
    if "-" in text:
        lo, hi = (int(x, 16) for x in text.split("-", 1))
        return lo & ~1, hi
    a = int(text, 16) & ~1
    return a, a + 2


def resolve_dir(args) -> Tuple[Path, Optional[Path]]:
    if args.dir:
        d = Path(args.dir)
        return d, None
    if not args.run:
        raise TraceError("give --run RUN (run directory, <prefix>-<name> or <name>) or --dir TRACE_DIR")
    from tools.research import a6700_gate_hits, a6700_gate_run
    run = a6700_gate_run.resolve_run(str(a6700_gate_hits.normalize_run_path(args.run)))
    d = run / args.side / "trace"
    if not d.is_dir():
        raise TraceError(f"{d} missing: the run was not started with a6700_gate_run --trace {args.side}")
    return d, run


def hx(v: Optional[int]) -> str:
    return "-" if v is None else f"0x{v:x}"


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="a6700_trace", description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["who-wrote", "callers", "never-ran", "read-never-written", "irqs", "watch",
                                    "mmio", "slice", "meta", "setup"])
    ap.add_argument("targets", nargs="*")
    ap.add_argument("--run")
    ap.add_argument("--dir", help="trace directory itself (instead of --run)")
    ap.add_argument("--side", choices=SIDES, default="cp")
    ap.add_argument("--at", help="who-wrote: EPOCH; slice: PC (hex) or ic:N")
    ap.add_argument("--file", help="never-ran: one address or LO-HI per line (first token)")
    ap.add_argument("--top", type=int, default=50)
    ap.add_argument("--range", type=int, default=-1)
    ap.add_argument("--limit", type=int, default=100)
    ap.add_argument("--enabled-never-raised", action="store_true")
    ap.add_argument("--unmodelled", action="store_true")
    ap.add_argument("--engine", choices=["auto", "native", "python"], default="auto")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "setup":
            print(json.dumps(ensure_ready(), indent=1))
            return 0
        d, run = resolve_dir(args)
        meta = read_meta(d)
        if not meta:
            raise TraceError(f"{d}/meta.json missing: not a window_trace directory")
        if not meta.get("complete"):
            say("WARNING: meta.json says the run ended before the plugin exit; tables may be missing")
        eng = engine_for(d, args.engine)
        to_epoch, to_ic = epoch_mapper(run, args.side, meta.get("total_icount"))
        ep = lambda ic: f"~{to_epoch(ic)}" if to_epoch(ic) is not None else f"ic {ic}"
        res = _dispatch(args, d, run, meta, eng, ep, to_ic)
        if args.json:
            print(json.dumps(res, indent=1, sort_keys=True))
        return 0
    except TraceError as exc:
        print(f"a6700_trace: {exc}", file=sys.stderr)
        return 2


def _dispatch(args, d, run, meta, eng, ep, to_ic) -> dict:
    out = (lambda *_a, **_k: None) if args.json else print
    if args.cmd == "meta":
        out(json.dumps(meta, indent=1))
        return meta
    if args.cmd == "who-wrote":
        if len(args.targets) != 1:
            raise TraceError("who-wrote ADDR[+LEN]")
        lo, hi = parse_addr_len(args.targets[0])
        before = None
        if args.at is not None:
            if to_ic is None:
                raise TraceError("--at EPOCH needs --run (the timebase maps epochs to icounts)")
            before = to_ic(int(args.at))
        res = eng.who_wrote(lo, hi, before)
        for w in res["lastw"]:
            line = (f"0x{w['addr']:x}: last pc {hx(w['last_pc'])} value {hx(w['last_val'])} size {w['last_size']} "
                    f"at {ep(w['last_ic'])}; first pc {hx(w['first_pc'])} at {ep(w['first_ic'])}; {w['count']} stores")
            if before is not None:
                if w["first_ic"] > before:
                    line += f"  [--at {args.at}: no CPU store in the window before it]"
                elif w["last_ic"] <= before:
                    line += f"  [--at {args.at}: last writer is the one above]"
                else:
                    line += (f"  [--at {args.at}: stored before and after; the writer at that epoch is not in the "
                             "table: --watch the word, or slice]")
            out(line)
        if not res["lastw"]:
            out(f"no CPU store to 0x{lo:x}..0x{hi:x} in the window (the range may be outside lastw "
                f"{hx(meta['lastw']['lo'])}-{hx(meta['lastw']['hi'])}; DMA and device writes are not CPU stores)")
        for w in res["watch"]:
            out(f"  watch store 0x{w['addr']:x} pc {hx(w['pc'])} value {hx(w['value'])} at {ep(w['ic'])}")
        return res
    if args.cmd == "callers":
        if len(args.targets) != 1:
            raise TraceError("callers FUNC|LO-HI")
        lo, hi = parse_range(args.targets[0]) if "-" in args.targets[0] else (int(args.targets[0], 16) & ~1,
                                                                             (int(args.targets[0], 16) & ~1) + 1)
        res = eng.callers(lo, hi)
        for e in res["edges"]:
            out(f"{hx(e['site'])} -> {hx(e['target'])} {EDGE_KINDS.get(e['kind'], e['kind'])} x{e['count']} "
                f"first {ep(e['first_ic'])}")
        if not res["edges"]:
            out("no observed indirect branch to it (direct BL callers: a6700_refs who; unexecuted paths are not "
                "covered)")
        return res
    if args.cmd == "never-ran":
        specs = list(args.targets)
        if args.file:
            specs += [ln.split()[0] for ln in Path(args.file).read_text().splitlines()
                      if ln.strip() and not ln.startswith("#")]
        if not specs:
            raise TraceError("never-ran FUNC|LO-HI ... [--file F]")
        res = eng.ran([parse_range(s) for s in specs])
        never = [r for r in res["ranges"] if not r["tbs"]]
        for r, s in zip(res["ranges"], specs):
            out(f"{s}: " + ("NEVER RAN" if not r["tbs"] else
                            f"ran x{r['count']} ({r['tbs']} blocks) {ep(r['first_ic'])}..{ep(r['last_ic'])}"))
        out(f"{len(never)} of {len(specs)} never ran in this window")
        return res
    if args.cmd == "read-never-written":
        res = eng.rnw(args.top)
        for w in res["words"]:
            out(f"0x{w['addr']:x}: read x{w['count']} first by pc {hx(w['first_pc'])} at {ep(w['first_ic'])}")
        out(f"{res['total']} words read and never stored by the CPU in the window (values from the rung, DMA or "
            "link frames)")
        return res
    if args.cmd == "irqs":
        res = eng.irqs()
        rows = res["intids"]
        if args.enabled_never_raised:
            rows = [r for r in rows if r["enables"] and not r["acks"]]
            out("enabled (GICD_ISENABLER write in the window) and never acknowledged (no GICC_IAR read):")
        for r in rows:
            out(f"INTID {r['intid']}: acks {r['acks']} eois {r['eois']} enables {r['enables']} "
                f"disables {r['disables']}" + (f" {ep(r['first_ack_ic'])}..{ep(r['last_ack_ic'])}" if r["acks"] else ""))
        out(f"{res['entries']} interrupt entries (vector taken). Enables done before the rung are not seen.")
        return res
    if args.cmd == "watch":
        res = eng.watch(args.range, args.limit)
        specs = {w["id"]: w["spec"] for w in meta.get("watch", [])}
        for w in res["records"]:
            out(f"[{specs.get(w['range'], w['range'])}] {'W' if w['flags'] & 1 else 'R'}{(w['flags'] >> 8) & 0xFF} "
                f"0x{w['addr']:x} = {hx(w['value'])} pc {hx(w['pc'])} {ep(w['ic'])}")
        out(f"{res['total']} records" + (f" (first {args.limit} shown)" if args.limit and res['total'] > args.limit
                                         else ""))
        return res
    if args.cmd == "mmio":
        res = eng.mmio()
        devs = meta.get("devices", [])
        rows = res["regs"]
        for r in rows:
            r["device"] = devs[r["dev"]] if r["dev"] < len(devs) else "?"
        if args.unmodelled:
            rows = [r for r in rows if any(k in r["device"].lower() for k in ("unimp", "unmapped"))]
        for r in sorted(rows, key=lambda r: -(r["reads"] + r["writes"])):
            out(f"0x{r['addr']:x} {r['device']}: R{r['reads']} W{r['writes']} last r {hx(r['last_rval'])} "
                f"w {hx(r['last_wval'])} pc {hx(r['last_pc'])}")
        res["regs"] = rows
        return res
    if args.cmd == "slice":
        if len(args.targets) != 1 or not args.at:
            raise TraceError("slice REG|ADDR --at PC|ic:N")
        insns = load_insns(d)
        kind, val = parse_target(args.targets[0])
        idx = resolve_at(insns, args.at)
        dpath = d / "insn.decode.txt"
        if not dpath.is_file() or dpath.stat().st_mtime < (d / "insn.bin").stat().st_mtime:
            say(f"decoding {len(insns)} traced instructions with Capstone -> {dpath.name}")
            write_decode(dpath, decode_insns(insns))
        res = eng.slice(dpath, f"{kind}:{val}", idx)
        lw = Table(d, "lastw")
        lw_addrs = {lw.unpack("<Q", i)[0] for i in range(lw.n)} if lw.data is not None else None
        for s in res["steps"]:
            out(f"  {hx(s['pc'])} {ep(s['ic'])}  {s['what']} = {hx(s['value'])}   {s['text']}")
        for o in res["origins"]:
            extra = ""
            if o["kind"] == "memory-before-window" and lw_addrs is not None:
                extra = (" (stored by the CPU elsewhere in the run: who-wrote)" if (o["addr"] & ~3) in lw_addrs else
                         " (never stored by the CPU in the run: rung RAM, DMA or a link frame)")
            out(f"origin: {o['kind']} " + " ".join(f"{k}={hx(v) if isinstance(v, int) and k != 'idx' else v}"
                                                   for k, v in o.items() if k != "kind") + extra)
        if res["truncated"]:
            out(f"(stopped after {SLICE_MAX_STEPS} steps)")
        return res
    raise TraceError(f"unknown command {args.cmd}")


if __name__ == "__main__":
    sys.exit(main())
