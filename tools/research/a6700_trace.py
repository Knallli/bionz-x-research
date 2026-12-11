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
    python -m tools.research.a6700_trace diff       e9641-w1 e9641-w2 [--limit 50] [--ignore-proc]
    python -m tools.research.a6700_trace modules    --run e9650-ap1 --side ap          # AP: module per process
    python -m tools.research.a6700_trace meta       --run e9641-w1
    python -m tools.research.a6700_trace setup                                         # ensure_ready()

AP queries take ``--proc KEY`` (the process key: TTBR0 without ASID, from ``modules`` or ``meta``) and
``--module NAME`` (never-ran / callers targets are then ELF VAs in that module, per process that maps
it; watch records are kept when their pc lies in it).

A run killed before the plugin exit keeps the newest complete periodic dump (``dump_every``):
the reader takes ``<trace>/dumps/eEPOCH/`` automatically and says so.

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
RAN_BLOCKS_MAX = 8      # F-191: translated blocks listed per range by ``ran`` (``tbs`` is the full count)
SLICE_MAX_STEPS = 200
#: CP GICv2 bases (emulators sony-a6700-cp.c CP_GIC_DIST / CP_GIC_CPU)
CP_GICD, CP_GICC = 0xF13A1000, 0xF13A2000
FUNC_DEFAULT_LEN = 0x400
SIDES = ("cp", "ap")

#: record size per kind and format version (window_trace.c TR_VERSION; v2 adds proc and code)
REC_BY_VERSION = {
    1: {"cov": 40, "edges": 40, "lastw": 56, "rbw": 32, "mmio": 88, "irq": 40, "watch": 40, "insn": 288},
    2: {"cov": 64, "edges": 48, "lastw": 56, "rbw": 32, "mmio": 88, "irq": 40, "watch": 48, "insn": 288,
        "sends": 48, "writers": 48},
}
REC = REC_BY_VERSION[2]
STREAMS = ("irq", "watch", "insn", "sends")
UMAX64 = 2 ** 64 - 1
EDGE_KINDS = {1: "call", 2: "jump", 3: "table", 4: "load-pc"}
#: AP user addresses (TTBR0 half) carry a process key; kernel and CP records have proc 0
AP_USER_TOP = 1 << 48
PROC_UNKNOWN = 1
#: default periodic dump interval in epochs for a6700_gate_run --trace (0 = off)
DUMP_EVERY_DEFAULT = 100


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


def trace_extra_args(side: str, environ=None) -> List[str]:
    """Opt-in plugin arguments from the environment (log-only recording options, F-204, F-208):

    * ``A6700_TRACE_WRITERS=1``: ``writers=on`` (up to 8 distinct writers per word in ``writers.bin``).
    * ``A6700_TRACE_AP_LASTW_PHYS=LO-HI`` (hex physical RAM range, AP side only): ``lastw_phys=LO-HI``, the
      last-writer table of AP kernel, module and ``av-cam.bin`` stores keyed by physical address.
    """
    env = os.environ if environ is None else environ
    out: List[str] = []
    phys = (env.get("A6700_TRACE_AP_LASTW_PHYS") or "").strip()
    if phys and side == "ap":
        if not re.fullmatch(r"(?:0x)?[0-9a-fA-F]+-(?:0x)?[0-9a-fA-F]+", phys):
            raise TraceError(f"A6700_TRACE_AP_LASTW_PHYS={phys!r}: expected hex LO-HI (physical addresses)")
        out.append("lastw_phys=" + phys.replace("0x", ""))
    if (env.get("A6700_TRACE_WRITERS") or "").strip() in ("1", "on", "true", "yes"):
        out.append("writers=on")
    return out


def plugin_args(side: str, out_dir: Path, watches: Sequence[str] = (), insn: Optional[Tuple[int, int]] = None,
                window: Optional[Tuple[int, int]] = None, dump_every: int = 0,
                extra: Sequence[str] = ()) -> List[str]:
    args = [f"out={out_dir.as_posix()}", f"side={side}"]
    if dump_every:
        args += [f"dump_every={dump_every}"]
    if side == "cp":
        args += [f"send={a:x}" for a in send_entries()]
    if side == "cp":
        args += [f"gicc={CP_GICC:x}", f"gicd={CP_GICD:x}"]
    elif not watches and not any(e.startswith("lastw_phys=") for e in extra):
        args += ["mem=off"]          # AP: coverage and edges only unless a watch or lastw_phys needs the memory callback
    args += [f"watch={w}" for w in watches]
    args += list(extra)
    if insn:
        args += [f"insn={insn[0]:x}-{insn[1]:x}"]
        if window:
            args += [f"insn_from_ns={window[0] * 1_000_000}", f"insn_to_ns={window[1] * 1_000_000}"]
    return args


def runner_tokens(plugin: Path, args: Sequence[str], side: str = "cp") -> str:
    """Runner tokens (``CP_MORE``/``AP_MORE``) that load the plugin; dropped from the pair identity by
    ``a6700_cosim_snapshot.runner_identity_args`` because the plugin is log-only. The CP runner takes
    raw ``--qemu-arg`` tokens; the AP runner (a6700_run.py) only ``--trace-plugin`` (window_trace only)."""
    value = ",".join([plugin.as_posix(), *args])
    if " " in value:
        raise TraceError(f"a space in the trace plugin arguments would split the runner tokens: {value}")
    if side == "ap":
        return f"--trace-plugin={value}"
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
    dump_every = trace_dump_every(args)
    plugin = plugin_path(environ)
    if not plugin.is_file():
        raise TraceError(f"trace plugin not built: {plugin} (run: python -m tools.research.a6700_trace setup)")
    out: Dict[str, str] = {}
    notes = [f"trace plugin {plugin} sha256 {hashlib.sha256(plugin.read_bytes()).hexdigest()[:16]} (log-only)"]
    for side in sorted(sides):
        pargs = plugin_args(side, run_dir / side / "trace", watches[side], insn if side == "cp" else None, window,
                            dump_every, trace_extra_args(side, environ))
        toks = runner_tokens(plugin, pargs, side)
        key = f"{side.upper()}_MORE"
        out[key] = f"{environ[key]} {toks}" if (environ.get(key) or "").strip() else toks
        notes.append(f"trace {side}: {','.join(pargs)}")
    return out, notes


def send_entries() -> List[int]:
    """CP signal entries the plugin logs (F-117): the OSAL senders, set_flg and wup_tsk/iwup_tsk,
    from ``a6700_cp_rtos.toml`` ([osal] snd, the signal lists of states 0x2A and 0x0A)."""
    import tomllib
    spec = tomllib.loads((REPO_ROOT / "tools" / "research" / "a6700_cp_rtos.toml").read_text(encoding="utf-8"))
    states = {int(k, 0) if isinstance(k, str) else k: v for k, v in spec["states"].items()}
    out = set(spec["osal"]["snd"])
    for st in (0x2A, 0x0A):
        out |= set(states.get(st, {}).get("signal", []))
    return sorted(a & ~1 for a in out)


def trace_dump_every(args) -> int:
    """Periodic dump interval in epochs: ``--trace-dump-every N`` (0 = off), else the rolling-save
    interval ``--save-every`` (a dump near every pair save), else :data:`DUMP_EVERY_DEFAULT`."""
    explicit = getattr(args, "trace_dump_every", None)
    if explicit is not None:
        if explicit < 0:
            raise TraceError("--trace-dump-every must be 0 (off) or positive")
        return explicit
    every = getattr(args, "save_every", None)
    return every if every else DUMP_EVERY_DEFAULT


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
                       "counts": meta.get("counts"), "total_icount": meta.get("total_icount"),
                       "dumps": [p.name for p in complete_dumps(d)]}
    return {"trace": block} if block else {}


# ---- tables (pure Python engine) ---------------------------------------------------------------

def read_meta(d: Path) -> dict:
    try:
        return json.loads((Path(d) / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def complete_dumps(d: Path) -> List[Path]:
    """Finished periodic dumps (``dumps/eEPOCH/`` with meta.json; ``*.tmp`` are unfinished), oldest first."""
    root = Path(d) / "dumps"
    if not root.is_dir():
        return []
    out = [p for p in root.iterdir() if p.is_dir() and re.fullmatch(r"e\d+", p.name) and (p / "meta.json").is_file()]
    return sorted(out, key=lambda p: int(p.name[1:]))


def select_tables(d: Path) -> Tuple[Path, Optional[str]]:
    """The directory to read: the trace directory when the plugin exited (meta complete), else the
    newest complete periodic dump, else the trace directory (partial). Returns (dir, note)."""
    meta = read_meta(d)
    if meta.get("complete"):
        return Path(d), None
    dumps = complete_dumps(d)
    if dumps:
        dm = read_meta(dumps[-1]).get("dump", {}).get("this", {})
        return dumps[-1], (f"the run ended before the plugin exit; reading the newest complete dump "
                           f"{dumps[-1].name} (epoch {dm.get('epoch', '?')}, {len(dumps)} kept)")
    return Path(d), ("the run ended before the plugin exit and left no periodic dump; sorted tables may be "
                     "missing (streams read to EOF)")


def dump_stream_cap(d: Path, kind: str) -> Optional[int]:
    """Record count of a stream at a periodic dump (``streams.txt``), None outside a dump directory."""
    p = Path(d) / "streams.txt"
    if not p.is_file():
        return None
    for line in p.read_text(encoding="utf-8").splitlines():
        k, _, v = line.partition(" ")
        if k == kind:
            return int(v)
    return None


class Table:
    def __init__(self, d: Path, kind: str):
        p = Path(d) / f"{kind}.bin"
        cap = None
        if not p.is_file() and kind in STREAMS:
            cap = dump_stream_cap(d, kind)
            if cap is not None:                  # dumps/eEPOCH: the stream is the trace directory's
                p = Path(d).parent.parent / f"{kind}.bin"
        self.path = p
        self.data = p.read_bytes() if p.is_file() else None
        self.version = 2
        self.rec = REC[kind]
        self.n = 0
        if self.data is None:
            return
        if len(self.data) < 32 or self.data[:8] != MAGIC:
            raise TraceError(f"{p}: not an a6700-trace table")
        (self.version,) = struct.unpack_from("<I", self.data, 16)
        if self.version not in REC_BY_VERSION:
            raise TraceError(f"{p}: format version {self.version} not supported (1 or 2)")
        self.rec = REC_BY_VERSION[self.version][kind]
        rs, count = struct.unpack_from("<IQ", self.data, 20)
        if rs != self.rec:
            raise TraceError(f"{p}: record size {rs} (expected {self.rec} for version {self.version})")
        avail = (len(self.data) - 32) // self.rec
        self.n = avail if count == 2 ** 64 - 1 else min(count, avail)
        if cap is not None:
            self.n = min(self.n, cap)

    def proc(self, i: int, off: int = 40) -> int:
        return struct.unpack_from("<Q", self.data, 32 + i * self.rec + off)[0] if self.version >= 2 else 0

    def code(self, i: int) -> bytes:
        """cov v2: the first (up to) 16 code bytes of block i."""
        if self.version < 2:
            return b""
        o = 32 + i * self.rec + 48
        return self.data[o:o + 16]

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
    return {"range": r, "flags": f, "addr": a, "pc": pc, "value": v, "ic": ic, "proc": t.proc(i)}


def _keep(proc: Optional[int], p: int) -> bool:
    return proc is None or proc == p


class PyEngine:
    name = "python"

    def __init__(self, d: Path):
        self.d = Path(d)

    def who_wrote(self, lo: int, hi: int, before: Optional[int] = None, proc: Optional[int] = None) -> dict:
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
                    (before is None or r["ic"] <= before) and _keep(proc, r["proc"]):
                watched.append(r)
        return {"lastw": rows, "watch": watched}

    def callers(self, lo: int, hi: int, proc: Optional[int] = None) -> dict:
        t = Table(self.d, "edges").need()
        out = []
        for i in range(t.n):
            s, tg, kind, ss, cnt, fic = t.unpack("<QQIIQQ", i)
            if lo <= tg < hi and _keep(proc, t.proc(i)):
                out.append({"site": s, "target": tg, "kind": kind, "site_size": ss, "count": cnt, "first_ic": fic,
                            "proc": t.proc(i)})
        return {"edges": out}

    def ran(self, ranges: Sequence[Tuple[int, int]], proc: Optional[int] = None) -> dict:
        t = Table(self.d, "cov").need()
        recs = [t.unpack("<QIIQQQ", i) for i in range(t.n) if _keep(proc, t.proc(i))]
        keys = [r[0] for r in recs]
        out = []
        for lo, hi in ranges:
            i = bisect.bisect_left(keys, max(lo - MAX_TB_BYTES, 0))
            tbs = count = 0
            first, last = 2 ** 64 - 1, 0
            blocks = []
            while i < len(recs) and recs[i][0] < hi:
                va, size, _n, cnt, fic, lic = recs[i]
                if va + size > lo:
                    tbs += 1
                    if len(blocks) < RAN_BLOCKS_MAX:
                        blocks.append({"va": va, "size": size, "count": cnt})
                    count += cnt
                    first, last = min(first, fic), max(last, lic)
                i += 1
            row = {"lo": lo, "hi": hi, "tbs": tbs, "count": count, "blocks": blocks}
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

    def watch(self, rng: int = -1, limit: int = 0, proc: Optional[int] = None) -> dict:
        t = Table(self.d, "watch").need()
        rows, total = [], 0
        for i in range(t.n):
            r = _watch_row(t, i)
            if (rng >= 0 and r["range"] != rng) or not _keep(proc, r["proc"]):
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

    def diff(self, other: Path, limit: int = 0, ignore_proc: bool = False) -> dict:
        return diff_dirs(self.d, Path(other), limit, ignore_proc)

    def sends(self, ident: int = -1, limit: int = 0, ic: Optional[Tuple[int, int]] = None) -> dict:
        t = Table(self.d, "sends").need()
        groups: Dict[Tuple[int, int], list] = {}
        total = 0
        for i in range(t.n):
            entry, lr, r0, r1, i_c, ns = t.unpack("<QQQQQQ", i)
            if ident >= 0 and r0 != ident and (r0 & 0xFFFF) != ident:
                continue
            if ic is not None and not ic[0] <= i_c <= ic[1]:
                continue
            total += 1
            g = groups.setdefault((entry, r0), [[0, UMAX64, 0, UMAX64, 0, 0], {}])
            v = g[0]
            v[0] += 1
            v[1], v[2] = min(v[1], i_c), max(v[2], i_c)
            if ns != UMAX64:
                v[3], v[4] = min(v[3], ns), max(v[4], ns)
            v[5] = r1
            g[1][lr] = g[1].get(lr, 0) + 1
        rows = []
        for (entry, r0), (v, callers) in sorted(groups.items()):
            if limit and len(rows) >= limit:
                break
            rows.append({"entry": entry, "id": r0, "count": v[0], "first_ic": v[1], "last_ic": v[2],
                         "first_ns": v[3], "last_ns": v[4], "last_r1": v[5],
                         "callers": [{"lr": lr, "count": c} for lr, c in sorted(callers.items())]})
        return {"total": total, "groups": rows}


# ---- diff of two runs (item: coverage, edge and last-writer differences) ------------------------

def _cov_rows(d: Path, ignore_proc: bool) -> Dict[tuple, dict]:
    t = Table(d, "cov").need()
    out: Dict[tuple, dict] = {}
    for i in range(t.n):
        va, size, _n, cnt, _f, _l = t.unpack("<QIIQQQ", i)
        proc = 0 if ignore_proc else t.proc(i)
        r = out.setdefault((va, proc), {"vaddr": va, "proc": proc, "size": 0, "count": 0})
        r["size"] = max(r["size"], size)
        r["count"] += cnt
    return out


def _edge_rows(d: Path, ignore_proc: bool) -> Dict[tuple, dict]:
    t = Table(d, "edges").need()
    out: Dict[tuple, dict] = {}
    for i in range(t.n):
        s, tg, kind, _ss, cnt, _fic = t.unpack("<QQIIQQ", i)
        proc = 0 if ignore_proc else t.proc(i)
        r = out.setdefault((s, tg, proc), {"site": s, "target": tg, "proc": proc, "kind": kind, "count": 0})
        r["count"] += cnt
    return out


def _lastw_rows(d: Path) -> Dict[tuple, dict]:
    t = Table(d, "lastw").need()
    out = {}
    for i in range(t.n):
        w = _lastw_row(t, i)
        out[(w["addr"],)] = {"addr": w["addr"], "last_pc": w["last_pc"], "last_val": w["last_val"],
                             "count": w["count"]}
    return out


def _only(a: dict, b: dict, limit: int) -> Tuple[int, List[dict]]:
    keys = [k for k in sorted(a) if k not in b]
    return len(keys), [a[k] for k in (keys if limit == 0 else keys[:limit])]


def diff_dirs(a: Path, b: Path, limit: int = 0, ignore_proc: bool = False) -> dict:
    """Blocks, indirect edges and last-written words only in A / only in B, and words whose last
    writer (pc or value) differs. The same objects as the Rust ``diff``."""
    out: dict = {}
    for name, fn in (("cov", _cov_rows), ("edges", _edge_rows)):
        ra, rb = fn(a, ignore_proc), fn(b, ignore_proc)
        na, la = _only(ra, rb, limit)
        nb, lb = _only(rb, ra, limit)
        out[name] = {"only_a": na, "only_b": nb, "a": la, "b": lb}
    wa, wb = _lastw_rows(a), _lastw_rows(b)
    na, la = _only(wa, wb, limit)
    nb, lb = _only(wb, wa, limit)
    changed = []
    for k in sorted(wa):
        if k in wb and (wa[k]["last_pc"] != wb[k]["last_pc"] or wa[k]["last_val"] != wb[k]["last_val"]):
            x, y = wa[k], wb[k]
            changed.append({"addr": x["addr"], "a_last_pc": x["last_pc"], "a_last_val": x["last_val"],
                            "a_count": x["count"], "b_last_pc": y["last_pc"], "b_last_val": y["last_val"],
                            "b_count": y["count"]})
    out["lastw"] = {"only_a": na, "only_b": nb, "changed": len(changed), "a": la, "b": lb,
                    "changed_rows": changed if limit == 0 else changed[:limit]}
    return out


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

    @staticmethod
    def _p(proc):
        return [f"proc={proc}"] if proc is not None else []

    def who_wrote(self, lo, hi, before=None, proc=None):
        return self._q("who-wrote", lo, hi, *([before] if before is not None else []), *self._p(proc))

    def callers(self, lo, hi, proc=None):
        return self._q("callers", lo, hi, *self._p(proc))

    def ran(self, ranges, proc=None):
        return self._q("ran", *[x for r in ranges for x in r], *self._p(proc))

    def rnw(self, top):
        return self._q("rnw", top)

    def irqs(self):
        return self._q("irqs")

    def watch(self, rng=-1, limit=0, proc=None):
        return self._q("watch", rng, limit, *self._p(proc))

    def mmio(self):
        return self._q("mmio")

    def slice(self, decode_path, target, at):
        return self._q("slice", decode_path, target, at)

    def diff(self, other, limit=0, ignore_proc=False):
        return self._q("diff", other, limit, int(bool(ignore_proc)))

    def sends(self, ident=-1, limit=0, ic=None):
        return self._q("sends", ident, limit, *([f"ic={ic[0]}..{ic[1]}"] if ic is not None else []))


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


# ---- joins for other tools -----------------------------------------------------------------------

def coverage(run: str, side: str = "cp") -> dict:
    """``a6700_cp_waits --run``: block start addresses that ran and INTIDs acknowledged in the run."""
    from tools.research import a6700_gate_hits, a6700_gate_run
    rd = a6700_gate_run.resolve_run(str(a6700_gate_hits.normalize_run_path(run)))
    d, _note = select_tables(rd / side / "trace")
    t = Table(d, "cov").need()
    funcs = sorted({t.unpack("<Q", i)[0] for i in range(t.n)})
    irqs: List[int] = []
    if Table(d, "irq").data is not None:
        irqs = [r["intid"] for r in PyEngine(d).irqs()["intids"] if r["acks"]]
    sends = PyEngine(d).sends()["groups"] if Table(d, "sends").data is not None else None
    return {"functions": funcs, "irqs": irqs, "sends": sends}


def run_rung(run: Optional[Path]) -> Optional[str]:
    """The pair rung a gate run loaded (its ``.gate.json``), which is the state at the window start."""
    if run is None:
        return None
    gj = Path(run).with_name(Path(run).name + ".gate.json")
    try:
        return json.loads(gj.read_text(encoding="utf-8")).get("rung")
    except (OSError, ValueError):
        return None


def rung_gic(rung: str, store: Optional[Path] = None) -> Dict[int, Tuple[int, int, int, int]]:
    """Per-INTID (enabled, pending, active, level) CPU masks of the CP GIC at the rung, through
    ``a6700_cp_waits`` (its ``ensure_ready`` checks the store and rung; read-only)."""
    from tools.research import a6700_cp_waits as cw
    from tools.research import a6700_ram as ram
    try:
        ready = cw.ensure_ready(store, rung, signals=False)
        paths, tag = ram.rung_paths(Path(ready["store"]), rung)
        rr, _info = ram.open_rung_ram(paths["cp"], tag, "cp")
        with rr:
            return cw.read_gic(rr)
    except (cw.SetupError, ram.RamError, OSError) as exc:
        raise TraceError(f"the rung GIC state is needed for --enabled-never-raised: {exc} (pass --rung/--store, "
                         "or --window-only to list only enables written in the window)") from None


def enabled_never_raised(irq: dict, gic: Optional[dict]) -> List[dict]:
    """INTIDs enabled at the window start (rung GIC distributor) or by a GICD_ISENABLER write in the
    window, with no acknowledge (GICC_IAR read) in the window. ``gic`` None: window enables only."""
    per = {r["intid"]: r for r in irq["intids"]}
    ids = set(per)
    if gic is not None:
        ids |= {i for i, v in gic.items() if v[0]}
    rows = []
    for intid in sorted(ids):
        r = per.get(intid, {"intid": intid, "acks": 0, "eois": 0, "enables": 0, "disables": 0})
        at_start = bool(gic and gic.get(intid, (0,))[0])
        if r["acks"] or not (at_start or r["enables"]):
            continue
        row = dict(r)
        row["enabled_at_start"] = at_start
        if gic is not None and intid in gic:
            e, p, a, lv = gic[intid]
            row.update(start_cpus=e, start_pending=p, start_active=a, start_level=lv)
        rows.append(row)
    return rows


# ---- AP modules (content match of block code against the rootfs) ----------------------------------
# Python: the search is bytes.find over the joined executable segments (C speed); no hot loop here.

PT_LOAD, PF_X = 1, 1
MODULES_FILE = "modules.json"


def elf_loads(data: bytes) -> Optional[List[Tuple[int, int, int, int, int]]]:
    """PT_LOAD rows (vaddr, offset, filesz, memsz, flags) of a little-endian ELF32/ELF64, else None."""
    if len(data) < 52 or data[:4] != b"\x7fELF" or data[5] != 1:
        return None
    is64 = data[4] == 2
    try:
        if is64:
            phoff, = struct.unpack_from("<Q", data, 32)
            phentsize, phnum = struct.unpack_from("<HH", data, 54)
        else:
            phoff, = struct.unpack_from("<I", data, 28)
            phentsize, phnum = struct.unpack_from("<HH", data, 42)
        out = []
        for k in range(phnum):
            o = phoff + k * phentsize
            if is64:
                typ, flags, off, va, _pa, fsz, msz = struct.unpack_from("<IIQQQQQ", data, o)
            else:
                typ, off, va, _pa, fsz, msz, flags = struct.unpack_from("<IIIIIII", data, o)
            if typ == PT_LOAD:
                out.append((va, off, fsz, msz, flags))
        return out
    except struct.error:
        return None


class Rootfs:
    """Executable segments of every ELF under the AP rootfs, joined into one buffer for searching."""

    def __init__(self, root: Path):
        self.root = Path(root)
        parts: List[bytes] = []
        self.segs: List[Tuple[int, int, str, int]] = []     # (blob start, length, relpath, seg vaddr)
        self.loads: Dict[str, list] = {}
        self.files: Dict[str, bytes] = {}
        pos = 0
        for p in sorted(self.root.rglob("*")):
            if not p.is_file() or p.is_symlink():
                continue
            try:
                with p.open("rb") as fh:
                    if fh.read(4) != b"\x7fELF":
                        continue
                data = p.read_bytes()
            except OSError:
                continue
            loads = elf_loads(data)
            if not loads:
                continue
            rel = p.relative_to(self.root).as_posix()
            self.loads[rel] = loads
            self.files[rel] = data
            for va, off, fsz, _msz, flags in loads:
                if flags & PF_X and fsz:
                    seg = data[off:off + fsz]
                    self.segs.append((pos, len(seg), rel, va))
                    parts.append(seg)
                    pos += len(seg)
        self.blob = b"".join(parts)
        self.starts = [s[0] for s in self.segs]

    def find(self, code: bytes, cap: int = 64) -> List[Tuple[str, int]]:
        """(relpath, ELF VA) of every occurrence inside one executable segment; [] past ``cap`` hits."""
        out = []
        i = self.blob.find(code)
        while i >= 0:
            k = bisect.bisect_right(self.starts, i) - 1
            start, ln, rel, va = self.segs[k]
            if i + len(code) <= start + ln:
                out.append((rel, va + i - start))
                if len(out) > cap:
                    return []
            i = self.blob.find(code, i + 1)
        return out

    def bytes_at(self, rel: str, va: int, n: int) -> bytes:
        for sva, off, fsz, _msz, _f in self.loads[rel]:
            if sva <= va < sva + fsz:
                o = off + va - sva
                return self.files[rel][o:o + min(n, sva + fsz - va)]
        return b""


def rootfs_dir(environ=None) -> Path:
    """The extracted AP rootfs (``a6700_address_map.USR_FULL``; A6700_ROOTFS overrides)."""
    environ = os.environ if environ is None else environ
    if environ.get("A6700_ROOTFS"):
        p = Path(os.path.expanduser(environ["A6700_ROOTFS"]))
    else:
        from tools.research import a6700_address_map as am
        p = REPO_ROOT / am.USR_FULL
    if not p.is_dir():
        raise TraceError(f"AP rootfs missing: {p}. Extract the ILCE-6700 usr partition there "
                         "(docs/A6700_SESSION_SETUP.md section 2.10, usr_full) or set A6700_ROOTFS")
    return p


def resolve_modules(blocks: Sequence[Tuple[int, int, int, bytes]], fs: "Rootfs") -> dict:
    """Map executed AP user blocks (vaddr, size, proc, code) to rootfs modules per process.

    A block's first code bytes (>= 8) are searched in the executable segments; each hit gives a
    page-aligned load bias. The candidate (file, bias) that explains most blocks of the process is
    kept, and every block in its segments whose bytes match is assigned to it. Blocks no file
    explains (anonymous or generated code, a file missing from the rootfs) stay unmatched."""
    by_proc: Dict[int, list] = {}
    for va, size, proc, code in blocks:
        if va < AP_USER_TOP:
            by_proc.setdefault(proc, []).append((va, size, code[:min(size, 16)]))
    procs = {}
    for proc, tbs in sorted(by_proc.items()):
        tbs.sort()
        vas = [t[0] for t in tbs]
        done = [False] * len(tbs)
        mods = []

        def matches(rel, bias, idx):
            va, _s, code = tbs[idx]
            return bool(code) and fs.bytes_at(rel, va - bias, len(code)) == code

        def members(rel, bias):
            got = []
            for sva, _off, fsz, msz, flags in fs.loads[rel]:
                if not flags & PF_X:
                    continue
                lo, hi = bias + sva, bias + sva + max(fsz, msz)
                for idx in range(bisect.bisect_left(vas, lo), bisect.bisect_left(vas, hi)):
                    if not done[idx] and matches(rel, bias, idx):
                        got.append(idx)
            return got

        for i, (va, _size, code) in enumerate(tbs):
            if done[i] or len(code) < 8:
                continue
            cands = {(rel, va - eva) for rel, eva in fs.find(code) if (va - eva) % 0x1000 == 0}
            if not cands:
                continue
            best = max(sorted(cands), key=lambda c: len(members(*c)))
            got = members(*best)
            for idx in got:
                done[idx] = True
            rel, bias = best
            mods.append({"path": rel, "bias": bias, "tbs": len(got),
                         "segments": [[bias + sva, bias + sva + msz, off, flags]
                                      for sva, off, _fsz, msz, flags in fs.loads[rel]]})
        mods.sort(key=lambda m: m["segments"][0][0])
        procs[f"0x{proc:x}"] = {"tbs": len(tbs), "unmatched": done.count(False), "modules": mods}
    return procs


def build_modules(d: Path, environ=None, rebuild: bool = False) -> dict:
    """``<trace>/modules.json`` for an AP trace directory (cached by the cov.bin hash)."""
    cov = Table(d, "cov").need()
    if cov.version < 2:
        raise TraceError(f"{cov.path}: format version 1 has no process keys or code bytes; re-record the "
                         "window with the current window_trace plugin")
    sha = hashlib.sha256(cov.data).hexdigest()
    out = Path(d) / MODULES_FILE
    if out.is_file() and not rebuild:
        cached = json.loads(out.read_text(encoding="utf-8"))
        if cached.get("cov_sha256") == sha:
            return cached
    root = rootfs_dir(environ)
    from tools.research import a6700_rootfs_index   # cached Rust code index, Python fallback
    blocks = []
    for i in range(cov.n):
        va, size, _n, _c, _f, _l = cov.unpack("<QIIQQQ", i)
        blocks.append((va, size, cov.proc(i), cov.code(i)))
    res = {"format": 1, "cov_sha256": sha, "rootfs": root.name, "procs": a6700_rootfs_index.resolve_modules(blocks, root)}
    tmp = out.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(res, indent=1), encoding="utf-8")
    os.replace(tmp, out)
    return res


def maps_text(mods: dict, proc: Optional[str] = None) -> Tuple[str, List[str]]:
    """``/proc/<pid>/maps`` text (read by a6700_gate_hits ``--maps`` / ``ap/maps.txt``) for one process
    or the union of all processes; a range two processes map to different files is left out."""
    rows: Dict[Tuple[int, int, int], str] = {}
    conflicts: List[str] = []
    for key, p in sorted(mods["procs"].items()):
        if proc is not None and key != proc:
            continue
        for m in p["modules"]:
            for lo, hi, off, flags in m["segments"]:
                k = (lo, hi, off)
                if k in rows and rows[k] != m["path"]:
                    conflicts.append(f"0x{lo:x}-0x{hi:x}: {rows[k]} vs {m['path']} ({key})")
                    continue
                rows[k] = m["path"]
    bad = {c.split(":")[0] for c in conflicts}
    lines = [f"# a6700_trace modules (content match against the rootfs; {len(conflicts)} conflicting ranges "
             "left out)"]
    for (lo, hi, off), path in sorted(rows.items()):
        if f"0x{lo:x}-0x{hi:x}" in bad:
            continue
        lines.append(f"{lo:x}-{hi:x} r-xp {off:08x} 00:00 0 /{path}")
    return "\n".join(lines) + "\n", conflicts


def module_ranges(mods: dict, name: str) -> List[Tuple[int, int, int, int]]:
    """(proc, bias, runtime lo, runtime hi) of the executable segments of module ``name`` (basename or
    rootfs path) in every process that maps it."""
    out = []
    for key, p in mods["procs"].items():
        for m in p["modules"]:
            if m["path"] == name.lstrip("/") or Path(m["path"]).name == name:
                for lo, hi, _off, flags in m["segments"]:
                    if flags & PF_X:
                        out.append((int(key, 16), m["bias"], lo, hi))
    return out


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

def parse_hex_range(text: str) -> Tuple[int, int]:
    """``LO-HI`` (hex, HI exclusive) for an address range filter (F-190)."""
    lo_s, _, hi_s = text.partition("-")
    try:
        lo, hi = int(lo_s, 16), int(hi_s, 16)
    except ValueError:
        raise TraceError(f"{text!r}: expected LO-HI in hex") from None
    if hi <= lo:
        raise TraceError(f"{text!r}: HI must be above LO")
    return lo, hi


def parse_ic_window(text: Optional[str]) -> Optional[Tuple[int, int]]:
    """``LO..HI`` icount window (decimal or 0x-hex, either side may be empty), F-213."""
    if text is None:
        return None
    lo_s, sep, hi_s = text.partition("..")
    if not sep:
        raise TraceError(f"--ic {text!r}: expected LO..HI (plugin icounts)")
    try:
        lo = int(lo_s, 0) if lo_s else 0
        hi = int(hi_s, 0) if hi_s else UMAX64
    except ValueError:
        raise TraceError(f"--ic {text!r}: expected LO..HI (plugin icounts)") from None
    if hi < lo:
        raise TraceError(f"--ic {text!r}: HI below LO")
    return lo, hi


def parse_addr_len(text: str) -> Tuple[int, int]:
    if "-" in text:
        return parse_hex_range(text)
    a, _, ln = text.partition("+")
    lo = int(a, 16)
    return lo, lo + (int(ln, 0) if ln else 4)


def describe_ran_blocks(row: dict) -> str:
    """F-191: say which translated blocks make a ``never-ran`` hit. A block that merely contains the range
    ran the address only when execution fell into it from before (a block start elsewhere), so a range
    inside a block is shown with its block, and the number of runs that entered AT the range."""
    lo, hi = row["lo"], row["hi"]
    blocks = row.get("blocks") or []
    if not blocks:
        return ""
    starts = [b for b in blocks if lo <= b["va"] < hi]
    inside = [b for b in blocks if b["va"] < lo]
    parts = []
    if starts:
        parts.append("block start here x" + str(sum(b["count"] for b in starts)))
    if inside:
        parts.append("inside block " + ", ".join(f"0x{b['va']:x}+0x{b['size']:x} x{b['count']}" for b in inside)
                     + " (address is mid-block there; entered at the block start, not at the address)")
    if row.get("tbs", 0) > len(blocks):
        parts.append(f"{row['tbs'] - len(blocks)} more blocks not listed")
    return "; " + "; ".join(parts)


def parse_range(text: str) -> Tuple[int, int]:
    if "-" in text:
        lo, hi = (int(x, 16) for x in text.split("-", 1))
        return lo & ~1, hi
    a = int(text, 16) & ~1
    return a, a + 2


def resolve_target(text: str, side: str) -> Tuple[Path, Optional[Path]]:
    """A trace directory (holds meta.json) or a run (directory, <prefix>-<name> or <name>)."""
    p = Path(text)
    if (p / "meta.json").is_file():
        return p, None
    from tools.research import a6700_gate_hits, a6700_gate_run
    run = a6700_gate_run.resolve_run(str(a6700_gate_hits.normalize_run_path(text)))
    d = run / side / "trace"
    if not d.is_dir():
        raise TraceError(f"{d} missing: the run was not started with a6700_gate_run --trace {side}")
    return d, run


def resolve_dir(args) -> Tuple[Path, Optional[Path]]:
    if args.dir:
        d = Path(args.dir)
        return d, None
    if not args.run:
        raise TraceError("give --run RUN (run directory, <prefix>-<name> or <name>) or --dir TRACE_DIR")
    return resolve_target(args.run, args.side)


def parse_proc(text: Optional[str]) -> Optional[int]:
    if text is None:
        return None
    try:
        return int(text, 16)
    except ValueError:
        raise TraceError(f"--proc {text!r}: the process key in hex (from `modules` or meta procs)") from None


def writers_rows(d: Path, lo: int, hi: int) -> Optional[List[dict]]:
    """Rows of ``writers.bin`` (plugin ``writers=on``) whose stored bytes overlap [lo, hi); None without the table
    (F-198, F-208). Record: word addr, pc, last value, first ic, last ic, count u32, size u8, byte offset u8."""
    t = Table(d, "writers")
    if t.data is None:
        return None
    rows = []
    for i in range(t.n):
        word, pc, val, fic, lic, cnt, size, off = t.unpack("<QQQQQIBB", i)
        if word + off < hi and word + off + max(size, 1) > lo:
            rows.append({"word": word, "pc": pc, "last_val": val, "first_ic": fic, "last_ic": lic, "count": cnt,
                         "size": size, "off": off})
    return rows


def hx(v: Optional[int]) -> str:
    return "-" if v is None else f"0x{v:x}"


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="a6700_trace", description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["who-wrote", "callers", "never-ran", "read-never-written", "irqs", "watch",
                                    "mmio", "slice", "diff", "modules", "sends", "meta", "setup", "insn"])
    ap.add_argument("--value", help=("who-wrote without targets (F-128): words whose last stored value is V (hex); with "
                                     "targets (F-213): keep only lastw and watch rows that stored V (comma list ok)"))
    ap.add_argument("--pc", help="insn: records at this PC (hex) or LO-HI; who-wrote --value: last writer pc in LO-HI")
    ap.add_argument("targets", nargs="*", help="diff: RUN_A RUN_B (runs or trace directories)")
    ap.add_argument("--run")
    ap.add_argument("--dir", help="trace directory itself (instead of --run)")
    ap.add_argument("--side", choices=SIDES, default="cp")
    ap.add_argument("--at", help=(
        "who-wrote: EPOCH. LIMITATION: the last-writer table keeps only the first and the last store "
        "per word, so --at only says whether that last store lies before EPOCH; a word stored both "
        "before and after EPOCH gets no writer at EPOCH (watch the word or slice it). EPOCH is mapped "
        "to an icount approximately (plugin icount scaled onto timebase-samples.jsonl, block "
        "granular), so a store within about one epoch of EPOCH can fall on either side; needs --run. "
        "slice: PC (hex, the last traced execution) or ic:N"))
    ap.add_argument("--file", help="never-ran: one address or LO-HI per line (first token)")
    ap.add_argument("--top", type=int, default=50)
    ap.add_argument("--range", default="-1", help="watch: range index (decimal); mmio: address range LO-HI (hex, F-190)")
    ap.add_argument("--addr", help="mmio: only registers in this address range LO-HI (hex); same as --range LO-HI")
    ap.add_argument("--ic", help="sends: only records inside this icount window LO..HI (plugin icounts, F-213)")
    ap.add_argument("--limit", type=int, default=100, help="rows shown (watch, diff lists; 0 = all)")
    ap.add_argument("--enabled-never-raised", action="store_true",
                    help="irqs: INTIDs enabled at the window start (the run's rung GIC state) or in the window, "
                         "never acknowledged")
    ap.add_argument("--rung", help="irqs: rung whose GIC state is the window start (default: the run's .gate.json)")
    ap.add_argument("--store", type=Path, help="irqs: co-sim store of the rung (default project_paths.a6700_store)")
    ap.add_argument("--window-only", action="store_true",
                    help="irqs --enabled-never-raised without the rung: only enables written in the window")
    ap.add_argument("--queue", help="sends: only this OSAL queue / flag / task id (hex; matches r0 or r0 & 0xFFFF)")
    ap.add_argument("--proc", help="AP: only records of this process key (hex)")
    ap.add_argument("--module", help="AP: targets are ELF VAs in this module (never-ran, callers); watch keeps "
                                     "records whose pc is in it. Needs `modules` (built on first use)")
    ap.add_argument("--ignore-proc", action="store_true", help="diff: merge AP process keys (they can differ "
                                                               "between runs for new processes)")
    ap.add_argument("--write-maps", action="store_true",
                    help="modules: also write <run>/ap/maps.txt (union; read by a6700_gate_hits for x30)")
    ap.add_argument("--rebuild", action="store_true", help="modules: ignore the cached modules.json")
    ap.add_argument("--unmodelled", action="store_true")
    ap.add_argument("--engine", choices=["auto", "native", "python"], default="auto")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-ledger-names", action="store_true",
                    help="do not print annotation-ledger names next to CP code addresses")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "setup":
            print(json.dumps(ensure_ready(), indent=1))
            return 0
        if args.cmd == "diff":
            if len(args.targets) != 2:
                raise TraceError("diff RUN_A RUN_B")
            res = _diff(args)
            if args.json:
                print(json.dumps(res, indent=1, sort_keys=True))
            return 0
        top, run = resolve_dir(args)
        if not read_meta(top):
            raise TraceError(f"{top}/meta.json missing: not a window_trace directory")
        d, note = select_tables(top)
        if note:
            say(("NOTE: " if d != top else "WARNING: ") + note)
        meta = read_meta(d)
        eng = engine_for(d, args.engine)
        to_epoch, to_ic = epoch_mapper(run, args.side, meta.get("total_icount"))
        ep = lambda ic: f"~{to_epoch(ic)}" if to_epoch(ic) is not None else f"ic {ic}"
        res = _dispatch(args, d, run, meta, eng, ep, to_ic)
        if isinstance(res, dict) and getattr(args, "ledger_names", None):
            res["ledger_names"] = args.ledger_names
        if args.json:
            print(json.dumps(res, indent=1, sort_keys=True))
        return 0
    except TraceError as exc:
        print(f"a6700_trace: {exc}", file=sys.stderr)
        return 2


def code_namer(side: str, off: bool = False):
    """hx() for code addresses plus the annotation-ledger name (``annotations export cp``):
    ``0x1f8884 <VDF::DevPanelCmdOutv::execute>``. CP only: AP pcs are virtual addresses of
    unknown modules here. The names used are collected in ``hc.names`` (JSON output)."""
    lookup = None
    if side == "cp" and not off:
        try:
            from tools.research import annotations
            lookup = annotations.name_lookup("cp")
        except (OSError, ValueError) as exc:
            say(f"ledger names off ({exc})")

    def hc(v: Optional[int]) -> str:
        name = lookup(v) if lookup is not None and v is not None else None
        if name:
            hc.names[hx(v)] = name
            return f"{hx(v)} <{name}>"
        return hx(v)
    hc.names = {}
    return hc


def _diff(args) -> dict:
    out = (lambda *_a, **_k: None) if args.json else print
    dirs = []
    for t in args.targets:
        top, _run = resolve_target(t, args.side)
        d, note = select_tables(top)
        if note:
            say(f"{t}: {note}")
        dirs.append(d)
    eng = engine_for(dirs[0], args.engine)
    res = eng.diff(dirs[1], args.limit, args.ignore_proc)
    a, b = args.targets
    for name, what in (("cov", "blocks"), ("edges", "indirect edges")):
        r = res[name]
        out(f"{what}: {r['only_a']} only in {a}, {r['only_b']} only in {b}")
        for side, rows in ((a, r["a"]), (b, r["b"])):
            for x in rows:
                if name == "cov":
                    out(f"  only {side}: 0x{x['vaddr']:x} x{x['count']}" + (f" proc 0x{x['proc']:x}" if x["proc"] else ""))
                else:
                    out(f"  only {side}: 0x{x['site']:x} -> 0x{x['target']:x} {EDGE_KINDS.get(x['kind'], x['kind'])} "
                        f"x{x['count']}" + (f" proc 0x{x['proc']:x}" if x["proc"] else ""))
    w = res["lastw"]
    out(f"last-written words: {w['only_a']} only in {a}, {w['only_b']} only in {b}, {w['changed']} with another "
        "last writer or value")
    for x in w["changed_rows"]:
        out(f"  0x{x['addr']:x}: {a} pc 0x{x['a_last_pc']:x} = 0x{x['a_last_val']:x}; {b} pc 0x{x['b_last_pc']:x} = "
            f"0x{x['b_last_val']:x}")
    return res


def _module_targets(args, d: Path, ranges: List[Tuple[int, int]]) -> List[Tuple[int, int, int, int, int]]:
    """ELF-VA ranges in --module -> (proc, lo, hi, elf lo, elf hi) per process that maps the module."""
    mods = build_modules(d)
    segs = module_ranges(mods, args.module)
    if not segs:
        raise TraceError(f"module {args.module} is not mapped in any process of this window (see `modules`)")
    out = []
    for lo, hi in ranges:
        for proc, bias, slo, shi in segs:
            if slo <= bias + lo < shi:
                out.append((proc, bias + lo, bias + hi, lo, hi))
    return out


def _dispatch(args, d, run, meta, eng, ep, to_ic) -> dict:
    out = (lambda *_a, **_k: None) if args.json else print
    hc = code_namer(args.side, getattr(args, "no_ledger_names", False))
    args.ledger_names = hc.names
    proc = parse_proc(args.proc)
    if args.module and args.side != "ap":
        raise TraceError("--module is for --side ap (CP addresses are physical and unique)")
    if args.cmd == "meta":
        out(json.dumps(meta, indent=1))
        return meta
    if args.cmd == "sends":
        ident = int(args.queue, 16) if args.queue else -1
        res = eng.sends(ident, 0, parse_ic_window(args.ic))
        names = {e: n for n, e in (("osal_snd_msg", 0x558AC4), ("osal_snd_sync_direct", 0x558F38),
                                   ("set_flg", 0x5DD6B4), ("wup_tsk", 0x5E7094), ("iwup_tsk", 0x5E7294))}
        for g in res["groups"]:
            when = f"{ep(g['first_ic'])}..{ep(g['last_ic'])}"
            out(f"{names.get(g['entry'], hx(g['entry']))}(0x{g['id']:x}) x{g['count']} {when} from "
                + ", ".join(f"{hc(c['lr'] & ~1)} x{c['count']}" for c in g["callers"]))
        out(f"{res['total']} logged calls" + ("" if meta.get("sends") else
                                              " (this window has no send log: re-record with the current plugin)"))
        return res
    if args.cmd == "modules":
        if args.side != "ap":
            raise TraceError("modules is for --side ap")
        mods = build_modules(d, rebuild=args.rebuild)
        for key, p in sorted(mods["procs"].items()):
            if proc is not None and int(key, 16) != proc:
                continue
            main = next((m["path"] for m in p["modules"] if "/lib" not in "/" + m["path"]), "?")
            out(f"proc {key} ({main}): {p['tbs']} blocks, {p['unmatched']} unmatched")
            for m in p["modules"]:
                out(f"  0x{m['segments'][0][0]:x} bias 0x{m['bias']:x} {m['path']} ({m['tbs']} blocks)")
        if args.write_maps:
            if run is None:
                raise TraceError("--write-maps needs --run (it writes <run>/ap/maps.txt)")
            text, conflicts = maps_text(mods)
            target = Path(run) / "ap" / "maps.txt"
            target.write_text(text, encoding="utf-8")
            out(f"wrote {target} ({len(conflicts)} conflicting ranges left out)")
        return mods
    if args.cmd == "insn":
        # F-128: raw instruction records (registers, memory operands) at a PC from --trace-insn
        if not args.pc:
            raise TraceError("insn --pc PC|LO-HI [--limit N]")
        lo, hi = parse_range(args.pc) if "-" in args.pc else (int(args.pc, 16) & ~1, (int(args.pc, 16) & ~1) + 1)
        recs = [r for r in load_insns(d) if lo <= (r["pc"] & ~1) < hi]
        shown = recs if args.limit == 0 else recs[:args.limit]
        for r in shown:
            regs = " ".join(f"r{i}={r['regs'][i]:x}" for i in range(16))
            mems = " ".join(f"[{a:x}]={v:x}" for a, v, _f in r["mems"])
            out(f"{hc(r['pc'])} at {ep(r['ic'])}: {regs}" + (f"  {mems}" if mems else ""))
        out(f"{len(recs)} record(s) at {args.pc}" + (f", {len(shown)} shown (--limit)" if len(shown) < len(recs) else ""))
        return {"records": shown, "total": len(recs)}
    if args.cmd == "who-wrote" and args.value is not None and not args.targets:
        # F-128: value search over the last-writer table (last stored value only)
        val = int(args.value, 16)
        plo, phi = (parse_range(args.pc) if args.pc else (0, 2 ** 64))
        t = Table(d, "lastw").need()
        rows = [w for w in (_lastw_row(t, i) for i in range(t.n))
                if w["last_val"] == val and plo <= w["last_pc"] < phi]
        for w in rows:
            out(f"0x{w['addr']:x}: last pc {hc(w['last_pc'])} value {hx(w['last_val'])} at {ep(w['last_ic'])}; "
                f"{w['count']} stores")
        out(f"{len(rows)} word(s) whose last CPU store wrote {hx(val)} (earlier stores of the value are not kept)")
        return {"lastw": rows}
    if args.cmd == "who-wrote" and len(args.targets) > 1:
        # F-128: several targets in one call
        res = {"targets": []}
        for t in args.targets:
            sub = argparse.Namespace(**dict(vars(args), targets=[t]))
            res["targets"].append(dict(_dispatch(sub, d, run, meta, eng, ep, to_ic), target=t))
        return res
    if args.cmd == "who-wrote":
        if len(args.targets) != 1:
            raise TraceError("who-wrote ADDR[+LEN] [ADDR[+LEN] ...] | who-wrote --value V [--pc LO-HI]")
        lo, hi = parse_addr_len(args.targets[0])
        before = None
        if args.at is not None:
            if to_ic is None:
                raise TraceError("--at EPOCH needs --run (the timebase maps epochs to icounts)")
            before = to_ic(int(args.at))
        res = eng.who_wrote(lo, hi, before, proc)
        if args.value is not None:
            # F-213: value filter; the lastw table keeps only the last value of a word, watch rows keep every store
            vals = {int(x, 16) for x in args.value.split(",") if x}
            res["lastw"] = [w for w in res["lastw"] if w["last_val"] in vals]
            res["watch"] = [w for w in res["watch"] if w["value"] in vals]
        res["writers"] = writers_rows(d, lo, hi)
        for w in res["lastw"]:
            line = (f"0x{w['addr']:x}: last pc {hc(w['last_pc'])} value {hx(w['last_val'])} size {w['last_size']} "
                    f"at {ep(w['last_ic'])}; first pc {hc(w['first_pc'])} at {ep(w['first_ic'])}; {w['count']} stores")
            if before is not None:
                if w["first_ic"] > before:
                    line += f"  [--at {args.at}: no CPU store in the window before it]"
                elif w["last_ic"] <= before:
                    line += f"  [--at {args.at}: last writer is the one above]"
                else:
                    line += (f"  [--at {args.at}: stored before and after; the writer at that epoch is not in the "
                             "table: --watch the word, or slice]")
            if hi - lo < 4 and not (w["last_off"] <= (lo & 3) < w["last_off"] + max(w["last_size"], 1)):
                # F-198: lastw is word granular; the last store may not have touched the asked byte
                line += (f"  [byte 0x{lo:x} not covered by the last store (size {w['last_size']} at +{w['last_off']}): "
                         "the writer of this byte is not the one above; see the writers.bin rows below, or record with "
                         "A6700_TRACE_WRITERS=1]")
            out(line)
        if res["writers"] is not None:
            out(f"  writers.bin: {len(res['writers'])} distinct writer(s) overlapping the asked bytes")
            for e in res["writers"]:
                out(f"    pc {hc(e['pc'])} size {e['size']} bytes 0x{e['word'] + e['off']:x}..0x{e['word'] + e['off'] + max(e['size'], 1):x} "
                    f"x{e['count']} first {ep(e['first_ic'])} last {ep(e['last_ic'])} value {hx(e['last_val'])}")
        if not res["lastw"]:
            out(f"no CPU store to 0x{lo:x}..0x{hi:x} in the window (the range may be outside lastw "
                f"{hx(meta['lastw']['lo'])}-{hx(meta['lastw']['hi'])}; DMA and device writes are not CPU stores)")
        for w in res["watch"]:
            out(f"  watch store 0x{w['addr']:x} pc {hc(w['pc'])} value {hx(w['value'])} at {ep(w['ic'])}")
        return res
    if args.cmd == "callers":
        if len(args.targets) != 1:
            raise TraceError("callers FUNC|LO-HI")
        lo, hi = parse_range(args.targets[0]) if "-" in args.targets[0] else (int(args.targets[0], 16) & ~1,
                                                                             (int(args.targets[0], 16) & ~1) + 1)
        if args.module:
            res = {"edges": []}
            for p, rlo, rhi, _elo, _ehi in _module_targets(args, d, [(lo, hi)]):
                if proc is None or p == proc:
                    res["edges"] += eng.callers(rlo, rhi, p)["edges"]
        else:
            res = eng.callers(lo, hi, proc)
        for e in res["edges"]:
            out(f"{hc(e['site'])} -> {hc(e['target'])} {EDGE_KINDS.get(e['kind'], e['kind'])} x{e['count']} "
                f"first {ep(e['first_ic'])}" + (f" proc 0x{e['proc']:x}" if e.get("proc") else ""))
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
        ranges = [parse_range(s) for s in specs]
        if args.module:
            rows = []
            # F-140: resolve every target once and query the reader once per process (all ranges in
            # one call), instead of one full reader call per (address, process).
            targets = [t for t in _module_targets(args, d, ranges) if proc is None or t[0] == proc]
            by_proc: Dict[int, List[Tuple[int, int]]] = {}
            for t in targets:
                by_proc.setdefault(t[0], []).append((t[1], t[2]))
            answers: Dict[Tuple[int, int, int], dict] = {}
            for p, rs in by_proc.items():
                uniq = sorted(set(rs))
                for (rlo, rhi), row in zip(uniq, eng.ran(uniq, p)["ranges"]):
                    answers[(p, rlo, rhi)] = row
            for s, (lo, hi) in zip(specs, ranges):
                per = [t for t in targets if (t[3], t[4]) == (lo, hi)]
                runs = [dict(answers[(t[0], t[1], t[2])], proc=t[0]) for t in per]
                hit = [r for r in runs if r["tbs"]]
                rows.append({"spec": s, "lo": lo, "hi": hi, "procs": runs, "tbs": sum(r["tbs"] for r in runs)})
                out(f"{args.module}+{s}: " + ("NEVER RAN" + (" (module not mapped there)" if not per else "")
                                              if not hit else "ran in " + ", ".join(
                                                  f"proc 0x{r['proc']:x} x{r['count']}" for r in hit)))
            res = {"ranges": rows}
        else:
            res = eng.ran(ranges, proc)
            for r, s in zip(res["ranges"], specs):
                out(f"{s}: " + ("NEVER RAN" if not r["tbs"] else
                                f"ran x{r['count']} ({r['tbs']} blocks) {ep(r['first_ic'])}..{ep(r['last_ic'])}"
                                + describe_ran_blocks(r)))
        never = [r for r in res["ranges"] if not r["tbs"]]
        out(f"{len(never)} of {len(specs)} never ran in this window")
        return res
    if args.cmd == "read-never-written":
        res = eng.rnw(args.top)
        for w in res["words"]:
            out(f"0x{w['addr']:x}: read x{w['count']} first by pc {hc(w['first_pc'])} at {ep(w['first_ic'])}")
        out(f"{res['total']} words read and never stored by the CPU in the window (values from the rung, DMA or "
            "link frames)")
        return res
    if args.cmd == "irqs":
        res = eng.irqs()
        rows = res["intids"]
        if args.enabled_never_raised:
            rung = args.rung or run_rung(run)
            if args.window_only:
                gic = None
                out("enabled by a GICD_ISENABLER write in the window (--window-only: enables before the window "
                    "are not seen) and never acknowledged:")
            else:
                if not rung:
                    raise TraceError("--enabled-never-raised needs the window-start GIC state: the run's .gate.json "
                                     "names no rung; pass --rung (or --window-only)")
                gic = rung_gic(rung, args.store)
                out(f"enabled at the window start (rung {rung} GIC distributor) or in the window, never "
                    "acknowledged (no GICC_IAR read):")
            rows = enabled_never_raised(res, gic)
            res = dict(res, enabled_never_raised=rows, rung=None if gic is None else rung)
        for r in rows:
            start = " enabled-at-start" if r.get("enabled_at_start") else ""
            out(f"INTID {r['intid']}: acks {r['acks']} eois {r['eois']} enables {r['enables']} "
                f"disables {r['disables']}{start}" +
                (f" {ep(r['first_ack_ic'])}..{ep(r['last_ack_ic'])}" if r["acks"] else ""))
        out(f"{res['entries']} interrupt entries (vector taken).")
        return res
    if args.cmd == "watch":
        if args.module:
            segs = module_ranges(build_modules(d), args.module)
            res = eng.watch(int(args.range), 0, proc)
            keep = [w for w in res["records"] if any(p == w["proc"] and lo <= w["pc"] < hi for p, _b, lo, hi in segs)]
            res = {"total": len(keep), "records": keep if args.limit == 0 else keep[:args.limit]}
        else:
            try:
                res = eng.watch(int(args.range), args.limit, proc)
            except TraceError as exc:
                if "watch.bin missing" in str(exc):
                    raise TraceError(f"{exc}; watch.bin exists only when the run was started with "
                                     "a6700_gate_run --watch SIDE:ADDR+LEN:r|w|rw (--trace alone does not write it)") from None
                raise
        specs = {w["id"]: w["spec"] for w in meta.get("watch", [])}
        for w in res["records"]:
            out(f"[{specs.get(w['range'], w['range'])}] {'W' if w['flags'] & 1 else 'R'}{(w['flags'] >> 8) & 0xFF} "
                f"0x{w['addr']:x} = {hx(w['value'])} pc {hc(w['pc'])} {ep(w['ic'])}")
        out(f"{res['total']} records" + (f" (first {args.limit} shown)" if args.limit and res['total'] > args.limit
                                         else ""))
        return res
    if args.cmd == "mmio":
        res = eng.mmio()
        devs = meta.get("devices", [])
        rows = res["regs"]
        rng = args.addr or (args.range if args.range != "-1" else None)
        if rng:
            mlo, mhi = parse_hex_range(rng)
            rows = [r for r in rows if mlo <= r["addr"] < mhi]
            out(f"{len(rows)} register(s) in 0x{mlo:x}..0x{mhi:x}")
        for r in rows:
            r["device"] = devs[r["dev"]] if r["dev"] < len(devs) else "?"
        if args.unmodelled:
            rows = [r for r in rows if any(k in r["device"].lower() for k in ("unimp", "unmapped"))]
        for r in sorted(rows, key=lambda r: -(r["reads"] + r["writes"])):
            out(f"0x{r['addr']:x} {r['device']}: R{r['reads']} W{r['writes']} last r {hx(r['last_rval'])} "
                f"w {hx(r['last_wval'])} pc {hc(r['last_pc'])}")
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
            out(f"  {hc(s['pc'])} {ep(s['ic'])}  {s['what']} = {hx(s['value'])}   {s['text']}")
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
