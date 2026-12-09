"""One command for a gated ILCE-6700 co-sim run from a pair rung (P-001; friction F-011, F-004, F-002, F-005).

Wraps ``tools/research/a6700_cosim.sh NAME BUDGET --load-pair RUNG --stop-at-epoch EPOCH`` (run it on the
WSL side, where the rung store, the QEMU build and the venv live):

* validates the gate files before launch with the rules of the ``pc_gate_trace`` plugin
  (``emulators/qemu-a6700/tools/pc_gate_trace.c``: ``load_gates``, ``parse_dump``, ``parse_off_len``),
  and reports every problem with ``file:line`` instead of the runner's opaque exit 2 (F-004);
* takes the binary and the rebind environment from :data:`PRESETS` instead of a launcher copy (F-011);
  caller `A6700_REBIND_*` and `--qbin` override the preset (F-056); `--find` locates gate labels (F-059);
* waits for the run and classifies it: ``reached``, ``refused`` (pair identity diff printed), ``crashed``
  (nonzero harness exit), ``unreached`` (clean exit without the stop epoch) or ``hung`` (no epoch progress
  for ``--hung-after`` wall seconds). A hung run is killed; only processes recorded in
  ``<runs>/<prefix>-<name>.gate.pids`` (with their start times) are signalled (F-002);
* prints one table per component (AP, CP): hit count, first and last epoch, last dereferenced bytes, and a
  warning for labels with zero hits (F-005);
* writes the same summary as JSON beside the run directory: ``<runs>/<prefix>-<name>.gate.json``.

Usage, from the repository root on WSL::

    python -m tools.research.a6700_gate_run --rung e9590 --preset e9590 \\
        --gates-cp artifacts/a6700-boot/gates/e9630_cp_gates.txt \\
        --gates-ap artifacts/a6700-boot/gates/e9616_ap_gates.txt --epoch 60000 --name check1
    python -m tools.research.a6700_gate_run --summarize ~/a6700-runs/e9630-g6     # read-only table
    python -m tools.research.a6700_gate_run --summarize ~/a6700-runs/e9630-g6 --values E9630_DEREF

Host paths come from the environment (``A6700_PAIR_ROOT``, ``A6700_EMMC``, ``A6700_QEMU_BUILD`` or ``QBIN``,
``A6700_RUNS``, ``A6400_VENV`` or the host config), else from the repo/home defaults of the other a6700 tools;
a missing file is a named error.
"""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from project_paths import host_config, repo_python  # noqa: E402
from tools.research import log_store  # noqa: E402

COSIM = ROOT / "tools" / "research" / "a6700_cosim.sh"
BOOT_ART = ROOT / "artifacts" / "a6700-boot"
SCHEMA = "a6700-gate-run"
SCHEMA_VERSION = 1
TIMEBASE = "timebase-samples.jsonl"
GATE_LOG = "pc_gates.log"
RUNCTL = "runctl.jsonl"
COMPONENTS = ("ap", "cp")
#: Host defaults when the variables are unset (the same ones a6700_cosim_snapshot / a6700_run use).
DEFAULT_PAIR_ROOT = BOOT_ART / "snapshots" / "cosim"
DEFAULT_EMMC = BOOT_ART / "emmc-full.img"
DEFAULT_QEMU_BUILD = "~/qemu-a6700-build"

# Plugin limits (pc_gate_trace.c): MAX_GATES 1024, MAX_REGS 8, MAX_DUMP 64 (deref length), MAX_SIG 32 bytes,
# name[48], reg_name/deref_reg[12], tok[8][96], regs buffer 128, fgets(line, 512).
MAX_GATES = 1024
MAX_TOKENS = 8
MAX_TOKEN = 95
MAX_NAME = 47
MAX_LINE = 510          # fgets(512) keeps at most 511 bytes including the newline
MAX_REGS = 8
MAX_REG_NAME = 11
MAX_REGS_TEXT = 127
MAX_DEREF_LEN = 64
MAX_SIG_HEX = 64        # 32 bytes = 64 hex digits; the plugin also needs at least 8 digits (4 bytes)
MIN_SIG_HEX = 8

#: Exit codes of the tool (the run outcomes follow the verdict style of a6700_verdict: 0 is the only success).
EXIT_CODES = {"reached": 0, "setup": 2, "crashed": 20, "refused": 30, "hung": 40, "unreached": 50,
              "option-missing": 60}

NAME_RE = re.compile(r"[A-Za-z0-9_.\-]+")
REG_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
NUM_RE = r"(?:0[xX][0-9a-fA-F]+|[0-9]+)"
OFF_RE = rf"[+-]{NUM_RE}"
DEREF_RE = re.compile(rf"([A-Za-z_][A-Za-z0-9_]*)({OFF_RE})?:({NUM_RE})")
DEREF2_RE = re.compile(rf"({OFF_RE})?:({NUM_RE})")
HEX_RE = re.compile(r"(?:0[xX])?[0-9a-fA-F]{1,16}")

#: Binary and rebind environment of the launchers (E9626 launch_g3/g5, E9627 launch_g6, E9630 launch_g6).
#: ``qemu`` is a path below ``A6700_QEMU_BUILD`` (or ``QBIN`` names the binary outright); ``plugin`` is below
#: ``artifacts/a6700-boot``; ``env`` holds the recorded rebind a rung saved before the E9605 default-on flip.
#: Add a row for a new rung/binary pair instead of copying a launcher.
PRESETS: Dict[str, dict] = {
    "e9590": {
        "summary": "rung e9590 (epoch 32900) under the mtgst-e9607eq-fed95516 binary with the E9605 recorded "
                   "rebind (the launch_g3/g5/g6 set)",
        "qemu": "bins/mtgst-e9607eq-fed95516/qemu-system-aarch64",
        "plugin": "plugins/mtgst-e9607/libpc_gate_trace.so",
        "env": {
            "LEGACY_RUNG_QEMU": "3387daa2135eb4ffbb832f0d5b209ef8d9f71da81e6890b1f66eeebc02092fa9",
            "A6700_REBIND_DROPPED_OPTS": ("cp-link-bell=on,cp-link-pull=on,cp-link-pull-defer=on,"
                                          "cp-link-bell-latch=on,cp-link-defer-all=on,pciedma-irq-mask=on,"
                                          "pciedma-strict=on,cp-link-serve-pull=on,cp-link-serve-pull-split=on,"
                                          "ldec=on,cp-link-bell-pulse=on,cp-link-bell-ch1-pin=on"),
            "A6700_REBIND_DROPPED_CP_ARGS": ("--cp-ospi-model --cp-dram-window --cp-link-bell-out "
                                             "--cp-link-peer-pull --qemu-arg=-machine "
                                             "--qemu-arg=cp-link-peer-pull-split=on --qemu-arg=-machine "
                                             "--qemu-arg=cp-gpe=sync --qemu-arg=-machine "
                                             "--qemu-arg=cp-mtg-recv-tick=on"),
        },
    },
}

#: Variables this tool sets. Caller ``A6700_REBIND_*`` and ``LEGACY_RUNG_QEMU`` pass through on top of the
#: preset (the caller wins, F-056) and are printed in the dry run and the run header; the snapshot tools
#: still verify the pair identity against them.
REBIND_PREFIX = "A6700_REBIND_"
MANAGED_ENV = ("QBIN", "A6700_PY", "A6700_PAIR_ROOT", "A6700_EMMC", "A6700_RUNS", "RUNPFX", "GATES",
               "A6700_GATE_PLUGIN", "CP_GATES", "AP_GATES")
#: Caller variables that a6700_cosim.sh reads and that change the run; shown in the dry run and the run
#: header, empty values flagged (F-061).
RUN_ENV = ("CP_MORE", "AP_MORE", "AP_STANDINS", "CP_BACKUP", "NOR_IMAGE", "IDT_PRELOAD")
OPT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.\-]*=[^\s,=]+")


class GateRunError(Exception):
    """A setup problem found before anything is launched (exit 2)."""


# --- gate files ------------------------------------------------------------------------------------

@dataclass
class Gate:
    name: str
    kind: str
    va: int
    line: int
    stop: Optional[str] = None
    tkey: bool = False
    sig: Optional[str] = None
    after: Optional[str] = None
    regs: List[str] = field(default_factory=list)
    deref: Optional[str] = None
    deref2: Optional[str] = None


@dataclass
class GateFile:
    path: str
    sha256: str
    gates: List[Gate]
    warnings: List[str]


def _int_text(text: str) -> Optional[int]:
    try:
        value = int(text, 0)
    except ValueError:
        return None
    return value if value >= 0 else None


def _hex_addr(text: str) -> Optional[int]:
    if not HEX_RE.fullmatch(text):
        return None
    return int(text, 16)


def _check_regs(text: str) -> List[str]:
    errs = []
    items = text.split(",")
    if any(not item for item in items):
        errs.append(f"regs={text}: empty register name")
        return errs
    if len(items) > MAX_REGS:
        errs.append(f"regs= names {len(items)} registers; the plugin keeps at most {MAX_REGS} per gate")
    for item in items:
        if len(item) > MAX_REG_NAME or not REG_RE.fullmatch(item):
            errs.append(f"regs= register {item!r}: letters, digits and _ only, at most {MAX_REG_NAME} characters")
    if len(text) > MAX_REGS_TEXT:
        errs.append(f"regs= list is longer than {MAX_REGS_TEXT} characters")
    return errs


def _check_len(text: str) -> Optional[str]:
    value = _int_text(text)
    if value is None or not 1 <= value <= MAX_DEREF_LEN:
        return f"length {text!r} must be 1..{MAX_DEREF_LEN} bytes"
    return None


def _check_deref(spec: str, kind: str) -> List[str]:
    if spec.startswith("rel:"):
        if kind != "rel":
            return ["deref=rel:... needs a rel gate (the module base comes from a signature match)"]
        parts = spec[4:].split(":")
        if len(parts) != 2 or _int_text(parts[0]) is None:
            return [f"deref={spec}: expected deref=rel:ELFVA:LEN"]
        return [e for e in [_check_len(parts[1])] if e]
    match = DEREF_RE.fullmatch(spec)
    if not match:
        return [f"deref={spec}: expected deref=REG[+OFF]:LEN (OFF optional, LEN 1..{MAX_DEREF_LEN})"]
    errs = []
    if len(match.group(1)) > MAX_REG_NAME:
        errs.append(f"deref= register {match.group(1)!r} is longer than {MAX_REG_NAME} characters")
    length = _check_len(match.group(3))
    if length:
        errs.append(f"deref={spec}: {length}")
    return errs


def _check_deref2(spec: str) -> List[str]:
    match = DEREF2_RE.fullmatch(spec)
    if not match:
        return [f"deref2={spec}: expected deref2=[+OFF]:LEN"]
    length = _check_len(match.group(2))
    return [f"deref2={spec}: {length}"] if length else []


def _parse_gate(tokens: List[str], lineno: int) -> Tuple[Optional[Gate], List[str], List[str]]:
    errs: List[str] = []
    warns: List[str] = []
    name, kind = tokens[0], (tokens[1] if len(tokens) > 1 else "")
    if not NAME_RE.fullmatch(name):
        errs.append(f"gate name {name!r}: only A-Z a-z 0-9 _ . - (the log is parsed as name=VALUE)")
    elif len(name) > MAX_NAME:
        warns.append(f"gate name {name} is longer than {MAX_NAME} characters; the plugin logs it as "
                     f"{name[:MAX_NAME]}")
    if kind not in ("abs", "rel"):
        errs.append(f"gate {name}: kind must be 'abs' or 'rel', got {kind!r}")
        return None, errs, warns
    if len(tokens) < 3:
        errs.append(f"gate {name}: missing "
                    f"{'guest virtual address' if kind == 'abs' else 'module-relative ELF VA'}")
        return None, errs, warns
    va = _hex_addr(tokens[2])
    if va is None:
        errs.append(f"gate {name}: address {tokens[2]!r} is not hexadecimal (up to 16 digits, optional 0x)")
        va = 0
    if kind == "abs" and va & 1:
        warns.append(f"gate {name}: odd address {tokens[2]} is rounded down to an even one (Thumb)")
    gate = Gate(name=name, kind=kind, va=va, line=lineno)
    seen: set = set()
    bare: List[str] = []
    for tok in tokens[3:]:
        key = tok.split("=", 1)[0]
        if tok == "tkey":
            key = "tkey"
        if "=" not in tok and tok != "tkey":
            bare.append(tok)
            continue
        if key in seen:
            errs.append(f"gate {name}: option {key} given twice")
            continue
        seen.add(key)
        value = tok.split("=", 1)[1] if "=" in tok else ""
        if tok == "tkey":
            gate.tkey = True
        elif key == "stop":
            if value not in ("target", "fault"):
                errs.append(f"gate {name}: stop={value} (must be stop=target or stop=fault)")
            gate.stop = value
        elif key in ("skip", "max"):
            if _int_text(value) is None:
                errs.append(f"gate {name}: {key}={value} must be a non-negative number")
        elif key == "after":
            if not NAME_RE.fullmatch(value):
                errs.append(f"gate {name}: after={value!r} is not a gate name")
            gate.after = value
        elif key == "regs":
            errs.extend(f"gate {name}: {e}" for e in _check_regs(value))
            gate.regs = value.split(",")
        elif key == "deref":
            gate.deref = value
        elif key == "deref2":
            gate.deref2 = value
        else:
            errs.append(f"gate {name}: unknown option {tok!r} (stop=, tkey, skip=, after=, max=, regs=, "
                        "deref=, deref2=)")
    if gate.deref is not None:
        errs.extend(f"gate {name}: {e}" for e in _check_deref(gate.deref, kind))
    if gate.deref2 is not None:
        errs.extend(f"gate {name}: {e}" for e in _check_deref2(gate.deref2))
    if gate.deref2 is not None and gate.deref is None:
        errs.append(f"gate {name}: deref2= needs deref= (the plugin follows the deref result)")
    if kind == "abs":
        for stray in bare:
            errs.append(f"gate {name}: abs gate takes no signature; stray token {stray!r}")
    else:
        if not bare:
            errs.append(f"gate {name}: rel gate needs the {MIN_SIG_HEX // 2}..{MAX_SIG_HEX // 2}-byte "
                        "signature (file bytes at the ELF VA, hex, no spaces)")
        elif len(bare) > 1:
            errs.append(f"gate {name}: unexpected tokens {bare[1:]!r} after the signature")
        else:
            sig = bare[0]
            if not re.fullmatch(r"[0-9a-fA-F]+", sig) or not MIN_SIG_HEX <= len(sig) <= MAX_SIG_HEX \
                    or len(sig) % 2:
                errs.append(f"gate {name}: signature {sig!r} must be an even number of hex digits, "
                            f"{MIN_SIG_HEX}..{MAX_SIG_HEX}")
            gate.sig = sig
    return (gate if not errs else None), errs, warns


def validate_gate_text(text: str, source: str = "gates") -> Tuple[List[Gate], List[str], List[str]]:
    """Check gate-file text against the plugin's loader. Returns (gates, errors, warnings).

    Errors carry ``source:line`` so the message points at the offending line. Every error is collected,
    so one pass reports all of them."""
    gates: List[Gate] = []
    errors: List[str] = []
    warnings: List[str] = []
    for lineno, raw in enumerate(text.splitlines(), 1):
        where = f"{source}:{lineno}"
        if len(raw) > MAX_LINE:
            errors.append(f"{where}: line is {len(raw)} characters; the plugin reads at most {MAX_LINE} "
                          "per line (comments count too)")
            continue
        tokens = raw.split("#", 1)[0].split()
        if not tokens:
            continue
        if len(tokens) > MAX_TOKENS:
            errors.append(f"{where}: {len(tokens)} tokens; the plugin reads at most {MAX_TOKENS} per line "
                          "(name, kind, address and options)")
            continue
        if any(len(tok) > MAX_TOKEN for tok in tokens):
            errors.append(f"{where}: a token is longer than {MAX_TOKEN} characters")
            continue
        gate, errs, warns = _parse_gate(tokens, lineno)
        errors.extend(f"{where}: {e}" for e in errs)
        warnings.extend(f"{where}: {w}" for w in warns)
        if gate is not None:
            gates.append(gate)
    first_line: Dict[str, int] = {}
    for gate in gates:
        logged = gate.name[:MAX_NAME]
        if logged in first_line:
            warnings.append(f"{source}:{gate.line}: gate name {logged} repeats the line {first_line[logged]}; "
                            "the table merges both (and after= binds to the last one)")
        else:
            first_line[logged] = gate.line
    for gate in gates:
        if gate.after is not None and (gate.after == gate.name
                                       or gate.after not in {g.name for g in gates}):
            errors.append(f"{source}:{gate.line}: after={gate.after} on gate {gate.name} names no other gate "
                          "in this file")
    if not gates and not errors:
        errors.append(f"{source}: no gate lines (the plugin needs at least one)")
    if len(gates) > MAX_GATES:
        errors.append(f"{source}: {len(gates)} gates; the plugin holds at most {MAX_GATES}")
    return gates, errors, warnings


def load_gate_file(path: Path, label: str) -> GateFile:
    """Read and validate one gate file; raise :class:`GateRunError` listing every problem."""
    path = Path(path)
    if not path.is_file():
        raise GateRunError(f"{label} gate file not found: {path}")
    data = path.read_bytes()
    gates, errors, warnings = validate_gate_text(data.decode("utf-8", errors="replace"), source=str(path))
    if errors:
        raise GateRunError("gate file rejected before launch (the plugin would refuse it):\n  "
                           + "\n  ".join(errors))
    return GateFile(path=str(path.resolve()), sha256=hashlib.sha256(data).hexdigest(), gates=gates,
                    warnings=warnings)


# --- run logs ---------------------------------------------------------------------------------------

LINE_TAG = re.compile(r"^(HIT|GATE|REGS|DEREF2|DEREF|TKEY|EVENT|EXIT)\b")
KV = re.compile(r"(\w+)=(\S+)")


def _icount(text: Optional[str]) -> Optional[int]:
    if text is None or text == "-":
        return None
    try:
        return int(text)
    except ValueError:
        return None


def parse_gate_log(lines: Iterable[str]) -> dict:
    """Parse ``pc_gate_trace`` output (HIT, GATE, REGS, DEREF, DEREF2, EVENT, EXIT lines).

    Returns ``{"order": [names], "labels": {name: {...}}, "exit": {...} | None}``. A GATE line (written at
    plugin exit) is authoritative for the hit count; without it the count is the largest ``hits=`` printed
    in a HIT line, which is a lower bound (the plugin prints the first hit and every 10^k-th one)."""
    labels: Dict[str, dict] = {}
    order: List[str] = []
    gate_order: List[str] = []
    exit_info = None
    for line in lines:
        match = LINE_TAG.match(line)
        if not match:
            continue
        tag = match.group(1)
        kv = dict(KV.findall(line))
        if tag == "EXIT":
            exit_info = {"total_icount": _icount(kv.get("total_icount")),
                         "gates": int(kv.get("gates", 0) or 0), "reached": int(kv.get("reached", 0) or 0)}
            continue
        name = kv.get("name")
        if not name:
            continue
        entry = labels.setdefault(name, {"gate": None, "printed_hits": 0, "first_icount": None,
                                         "last_icount": None, "deref": None, "deref2": None})
        if name not in order:
            order.append(name)
        if tag == "GATE":
            entry["gate"] = {"kind": kv.get("kind"), "va": kv.get("va"), "hits": int(kv.get("hits", 0)),
                             "first_icount": _icount(kv.get("first_icount")),
                             "last_icount": _icount(kv.get("last_icount")),
                             "first_vcpu": int(kv.get("first_vcpu", -1))}
            gate_order.append(name)
        elif tag == "HIT":
            hits = int(kv.get("hits", 0))
            ic = _icount(kv.get("icount"))
            entry["printed_hits"] = max(entry["printed_hits"], hits)
            if entry["first_icount"] is None and ic is not None:
                entry["first_icount"] = ic
            if ic is not None:
                entry["last_icount"] = ic
        elif tag in ("DEREF", "DEREF2"):
            key = "deref" if tag == "DEREF" else "deref2"
            entry[key] = {"hit": int(kv.get("hit", 0)), "addr": kv.get("addr"), "len": int(kv.get("len", 0)),
                          "data": kv.get("data")}
    if gate_order:
        order = gate_order + [n for n in order if n not in gate_order]
    return {"order": order, "labels": labels, "exit": exit_info}


def _timebase_rows(path: Path, comp: str) -> List[Tuple[int, int]]:
    rows: List[Tuple[int, int]] = []
    if not path.is_file():
        return rows
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            row = json.loads(line)
            rows.append((int(row[f"{comp}_icount"]), int(row["epoch"])))
        except (ValueError, KeyError, TypeError):
            continue
    return rows


def _runctl_start(path: Path) -> Optional[Tuple[int, int]]:
    if not path.is_file():
        return None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if rec.get("runctl") == "run":
            return int(rec["icount"]), int(rec["guest_ns"]) // 1_000_000     # an epoch is 1 ms guest
    return None


def epoch_index(run_dir: Path, comp: str, plugin_total: Optional[int] = None
                ) -> Callable[[Optional[int]], Optional[int]]:
    """Map a plugin icount of component ``comp`` to the (approximate) epoch in progress at that instruction.

    ``runctl.jsonl`` gives the machine icount and the guest epoch at the rung load, and
    ``timebase-samples.jsonl`` one (machine icount, epoch) row per epoch. The plugin counts its own
    instructions from the load (the sum over vCPUs), which is not the machine icount: on e9630-g6 (CP) the
    plugin total was 725.6 M against 711.3 M machine instructions. With the plugin's EXIT total the plugin
    count is scaled onto the machine span, so the last hit lands on the right epoch; the mapping stays an
    approximation (shown as ~ in the table)."""
    start = _runctl_start(Path(run_dir) / comp / RUNCTL)
    if start is None:
        return lambda _ic: None
    base_ic, base_ep = start
    pairs = sorted([(base_ic, base_ep)] + _timebase_rows(Path(run_dir) / TIMEBASE, comp))
    keys = [k for k, _ in pairs]
    epochs = [e for _, e in pairs]
    scale = 1.0
    if plugin_total and keys[-1] > base_ic:
        scale = (keys[-1] - base_ic) / plugin_total

    def at(icount: Optional[int]) -> Optional[int]:
        if icount is None:
            return None
        i = bisect.bisect_right(keys, base_ic + icount * scale) - 1
        return epochs[i] if i >= 0 else base_ep

    return at


def read_epoch(path: Path) -> Optional[int]:
    """Last complete epoch in a live ``timebase-samples.jsonl`` (a partially written line is ignored)."""
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - 8192))
            chunk = fh.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    lines = chunk.split("\n")[:-1] if "\n" in chunk else []
    for line in reversed(lines):
        try:
            return int(json.loads(line)["epoch"])
        except (ValueError, KeyError, TypeError):
            continue
    return None


def summarize_run(run_dir: Path) -> dict:
    """Per-component label table for a run directory (works on finished and on partial runs)."""
    run_dir = Path(run_dir)
    out: Dict[str, dict] = {}
    missing: Dict[str, str] = {}
    for comp in COMPONENTS:
        log = log_store.resolve_log(run_dir / comp / GATE_LOG)
        if log is None:
            if (run_dir / comp).is_dir():
                missing[comp] = f"no {GATE_LOG} or {GATE_LOG}.gz in {run_dir / comp}"
            continue
        # F-057: a6700_cp_run gzips logs over 8 MiB at run end (log_store), so a large CP log is .gz
        parsed = parse_gate_log(line.rstrip("\n") for line in log_store.iter_log_lines(log))
        total = (parsed["exit"] or {}).get("total_icount")
        at = epoch_index(run_dir, comp, total)
        rows = []
        for name in parsed["order"]:
            entry = parsed["labels"][name]
            if entry["gate"] is not None:
                hits, first_ic, last_ic = entry["gate"]["hits"], entry["gate"]["first_icount"], \
                    entry["gate"]["last_icount"]
                source = "exit"
            else:
                hits, first_ic, last_ic = entry["printed_hits"], entry["first_icount"], entry["last_icount"]
                source = "partial"
            deref = entry["deref"]
            rows.append({"label": name, "hits": hits, "source": source,
                         "first_epoch": at(first_ic) if hits else None,
                         "last_epoch": at(last_ic) if hits else None,
                         "last_deref": deref})
        out[comp] = {"exit": parsed["exit"], "rows": rows, "final": parsed["exit"] is not None,
                     "log": str(log)}
    return {"components": out, "missing_logs": missing}


VALUES_TOP = 20
VALUE_SKIP_KEYS = ("name", "hit")


def value_distribution(run_dir: Path, label: str) -> Dict[str, Dict[str, Dict[str, int]]]:
    """F-026: per component, the count of each distinct register value (``REGS`` lines) and dereferenced
    data (``DEREF``/``DEREF2`` lines) printed for gate ``label``. Keys are register names, ``deref`` and
    ``deref2`` (the data only; the address usually varies per hit)."""
    out: Dict[str, Dict[str, Dict[str, int]]] = {}
    for comp in COMPONENTS:
        log = log_store.resolve_log(Path(run_dir) / comp / GATE_LOG)
        if log is None:
            continue
        dist: Dict[str, Dict[str, int]] = {}
        for line in log_store.iter_log_lines(log):
            match = LINE_TAG.match(line)
            if not match or match.group(1) not in ("REGS", "DEREF", "DEREF2"):
                continue
            kv = dict(KV.findall(line))
            if kv.get("name") != label:
                continue
            if match.group(1) == "REGS":
                items = [(k, v) for k, v in kv.items() if k not in VALUE_SKIP_KEYS]
            else:
                items = [(match.group(1).lower(), kv.get("data", "-"))]
            for key, value in items:
                bucket = dist.setdefault(key, {})
                bucket[value] = bucket.get(value, 0) + 1
        if dist:
            out[comp] = dist
    return out


def format_values(label: str, dist: Dict[str, Dict[str, Dict[str, int]]], top: int = VALUES_TOP) -> List[str]:
    """Counts per distinct value, most frequent first, capped at ``top`` per key."""
    if not dist:
        return [f"values for {label}: no REGS/DEREF lines in any component"]
    lines = []
    for comp, keys in dist.items():
        lines.append(f"{comp}: values for {label}")
        for key, counts in keys.items():
            ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
            more = f" (+{len(ranked) - top} more distinct)" if len(ranked) > top else ""
            lines.append(f"  {key}: {len(ranked)} distinct, {sum(counts.values())} samples{more}")
            for value, n in ranked[:top]:
                lines.append(f"    {n:>8}  {value}")
    return lines


ZERO_NAMES_SHOWN = 12


def format_table(title: str, rows: List[dict]) -> List[str]:
    """One compact table: label, hits, first/last epoch, last dereferenced bytes. Labels without hits are
    folded into one line (the JSON summary keeps every row)."""
    def deref_text(d: Optional[dict]) -> str:
        if not d:
            return "-"
        data = d.get("data") or "-"
        shown = data if data == "unreadable" else data[:24] + ("..." if len(data) > 24 else "")
        return f"hit {d['hit']} @{d['addr']} {shown}"

    hit_rows = [r for r in rows if r["hits"]]
    zero = [r["label"] for r in rows if not r["hits"]]
    width = max([len(r["label"]) for r in hit_rows] + [len("gate")])
    lines = [title, f"  {'gate'.ljust(width)}  {'hits':>8}  {'~first ep':>9}  {'~last ep':>9}  last deref"]
    for r in hit_rows:
        hits = str(r["hits"]) + ("+" if r["source"] == "partial" and r["hits"] else "")
        first = "-" if r["first_epoch"] is None else str(r["first_epoch"])
        last = "-" if r["last_epoch"] is None else str(r["last_epoch"])
        lines.append(f"  {r['label'].ljust(width)}  {hits:>8}  {first:>9}  {last:>9}  {deref_text(r['last_deref'])}")
    if zero:
        more = f" (+{len(zero) - ZERO_NAMES_SHOWN} more)" if len(zero) > ZERO_NAMES_SHOWN else ""
        lines.append(f"  zero hits ({len(zero)}): {', '.join(zero[:ZERO_NAMES_SHOWN])}{more}")
    return lines


def zero_hit_warnings(summary: dict) -> List[str]:
    """F-005: labels that never hit in a finished run. A gate on a loop head only sees the iterations that run."""
    warns = []
    for comp, data in summary["components"].items():
        if not data["final"]:
            continue
        zero = [r["label"] for r in data["rows"] if r["hits"] == 0]
        if zero:
            warns.append(f"WARN {comp}: {len(zero)} of {len(data['rows'])} label(s) never hit. Before reading "
                         "that as 'not reached', check each address is an instruction start inside code that runs "
                         "on this path (F-005: a mid-instruction or loop-head address can miss).")
    return warns


# --- run classification -------------------------------------------------------------------------------

REFUSAL = re.compile(r"refusing to load:\s*((?:\n\s*- [^\n]*)+)")


def scan_refusal(texts: Iterable[str]) -> List[str]:
    """Identity-diff lines of a refused pair load (``pair rung ... refusing to load:`` + ``  - key: a -> b``)."""
    for text in texts:
        match = REFUSAL.search(text)
        if match:
            return [line.strip()[2:] if line.strip().startswith("- ") else line.strip()
                    for line in match.group(1).splitlines() if line.strip()]
    return []


def _last_match(pattern: str, texts: Iterable[str]) -> Optional[str]:
    found = None
    for text in texts:
        for m in re.finditer(pattern, text):
            found = m.group(1)
    return found


def classify_run(run_dir: Path, *, launcher_rc: Optional[int], hung_reason: Optional[str]) -> dict:
    """Outcome of a finished (or killed) run: refused, hung, reached, crashed or unreached."""
    run_dir = Path(run_dir)
    texts = []
    for path in (run_dir.with_name(run_dir.name + ".out"), run_dir / "harness.log"):
        if path.is_file():
            texts.append(path.read_text(encoding="utf-8", errors="replace"))
    refusal = scan_refusal(texts)
    if refusal:
        return {"outcome": "refused", "refusal": refusal, "reason": "pair identity does not match the rung"}
    if hung_reason:
        return {"outcome": "hung", "refusal": [], "reason": hung_reason}
    verdict = _last_match(r"harness verdict: (\S+)", texts) or _last_match(r"run verdict: (\S+)", texts)
    if launcher_rc not in (0, None) or (launcher_rc is None and verdict is None):
        tail = [ln for t in texts for ln in t.splitlines() if ln.strip()][-3:]
        return {"outcome": "crashed", "refusal": [],
                "reason": f"launcher/harness exit {launcher_rc}; last output: " + " | ".join(tail)[:400]}
    if verdict == "reached":
        return {"outcome": "reached", "refusal": [], "reason": "harness verdict: reached"}
    return {"outcome": "unreached", "refusal": [],
            "reason": f"clean exit without the stop epoch (harness verdict: {verdict or 'none'})"}


# --- process tree (Linux /proc; only what this tool started) -------------------------------------------

def _proc_stat(pid: int) -> Optional[Tuple[str, int, str]]:
    try:
        raw = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    fields = raw.rsplit(")", 1)[1].split()
    return fields[0], int(fields[1]), fields[19]     # state, ppid, start time (clock ticks since boot)


def _alive(pid: int, start: str) -> bool:
    stat = _proc_stat(pid)
    return stat is not None and stat[2] == start and stat[0] not in ("Z", "X")


def _descendants(root: int) -> List[int]:
    children: Dict[int, List[int]] = {}
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            stat = _proc_stat(int(entry.name))
            if stat:
                children.setdefault(stat[1], []).append(int(entry.name))
    found, todo = [], [root]
    while todo:
        for child in children.get(todo.pop(), []):
            found.append(child)
            todo.append(child)
    return found


def track(tracked: Dict[int, str], root: int) -> None:
    """Record the launcher and its descendants with their start times (pid reuse safe)."""
    for pid in [root] + _descendants(root):
        stat = _proc_stat(pid)
        if stat and stat[0] not in ("Z", "X"):
            tracked.setdefault(pid, stat[2])


def kill_tracked(tracked: Dict[int, str], grace_s: float = 10.0) -> Tuple[List[int], List[int]]:
    """SIGTERM then SIGKILL the recorded processes that still have their recorded start time."""
    targets = [pid for pid, start in tracked.items() if _alive(pid, start)]
    for pid in targets:
        _signal(pid, signal.SIGTERM)
    deadline = time.monotonic() + grace_s
    while time.monotonic() < deadline and any(_alive(p, tracked[p]) for p in targets):
        time.sleep(0.25)
    for pid in targets:
        if _alive(pid, tracked[pid]):
            _signal(pid, signal.SIGKILL)
    time.sleep(0.25)
    left = [pid for pid in targets if _alive(pid, tracked[pid])]
    return targets, left


def _signal(pid: int, sig: int) -> None:
    try:
        os.kill(pid, sig)
    except ProcessLookupError:
        pass


# --- presets, paths and the plan ----------------------------------------------------------------------

def resolve_paths(environ: dict, preset: dict, qbin_override: Optional[str] = None) -> dict:
    """Host paths from the environment (or the host config for the venv). Missing ones are named errors."""
    if qbin_override:
        qbin = Path(os.path.expanduser(qbin_override))
    elif environ.get("QBIN"):
        qbin = Path(os.path.expanduser(environ["QBIN"]))
    else:
        build = os.path.expanduser(environ.get("A6700_QEMU_BUILD")
                                   or host_config(ROOT, environ).get("a6700_qemu_build") or DEFAULT_QEMU_BUILD)
        qbin = Path(build) / preset["qemu"]
    if not qbin.is_file():
        raise GateRunError(f"QEMU binary not found: {qbin} (set A6700_QEMU_BUILD to the build root that holds "
                           "bins/, or QBIN to the binary)")
    plugin = Path(os.path.expanduser(environ["A6700_GATE_PLUGIN"])) if environ.get("A6700_GATE_PLUGIN") \
        else BOOT_ART / preset["plugin"]
    pair_root = Path(os.path.expanduser(environ.get("A6700_PAIR_ROOT") or DEFAULT_PAIR_ROOT))
    if not pair_root.is_dir():
        raise GateRunError(f"pair rung root not found: {pair_root} (set A6700_PAIR_ROOT to the rung store)")
    emmc = Path(os.path.expanduser(environ.get("A6700_EMMC") or DEFAULT_EMMC))
    if not emmc.is_file():
        raise GateRunError(f"eMMC base image not found: {emmc} (set A6700_EMMC to emmc-full.img)")
    runs = Path(os.path.expanduser(environ.get("A6700_RUNS") or "~/a6700-runs"))
    venv = environ.get("A6400_VENV") or host_config(ROOT, environ).get("venv", "")
    return {"qbin": qbin, "plugin": plugin, "pair_root": pair_root, "emmc": emmc, "runs": runs,
            "python": Path(repo_python(ROOT, venv=venv))}


@dataclass
class Plan:
    argv: List[str]
    cwd: str
    env: Dict[str, str]
    managed: Dict[str, str]
    run_dir: Path
    runs: Path
    name: str
    prefix: str
    rung: str
    preset: str
    epoch: int
    budget: int
    gate_files: Dict[str, GateFile]
    qbin: Path
    notes: List[str] = field(default_factory=list)
    rebind: Dict[str, str] = field(default_factory=dict)
    run_env: Dict[str, str] = field(default_factory=dict)
    cp_opts: List[str] = field(default_factory=list)
    ap_opts: List[str] = field(default_factory=list)


def build_plan(args, environ: Optional[dict] = None) -> Plan:
    environ = dict(os.environ if environ is None else environ)
    if args.preset not in PRESETS:
        raise GateRunError(f"unknown preset {args.preset!r}; known: {', '.join(sorted(PRESETS))}")
    preset = PRESETS[args.preset]
    if not re.fullmatch(r"[A-Za-z0-9_.\-]+", args.name or ""):
        raise GateRunError("--name: letters, digits and _ . - only")
    if not re.fullmatch(r"[A-Za-z0-9_.\-]+", args.prefix or ""):
        raise GateRunError("--prefix: letters, digits and _ . - only")
    if args.epoch <= 0 or args.budget <= 0:
        raise GateRunError("--epoch and --budget must be positive")
    if bool(args.gates_cp) != bool(args.gates_ap):
        raise GateRunError("give both --gates-cp and --gates-ap, or neither (the launcher needs both files)")
    paths = resolve_paths(environ, preset, getattr(args, "qbin", None))
    manifest = paths["pair_root"] / args.rung / "pair.manifest.json"
    if not manifest.is_file():
        raise GateRunError(f"pair rung {args.rung!r} not found: no {manifest} (check A6700_PAIR_ROOT)")
    gate_files: Dict[str, GateFile] = {}
    if args.gates_cp:
        gate_files["cp"] = load_gate_file(Path(args.gates_cp), "CP")
        gate_files["ap"] = load_gate_file(Path(args.gates_ap), "AP")
        if not paths["plugin"].is_file():
            raise GateRunError(f"gate plugin not found: {paths['plugin']} (set A6700_GATE_PLUGIN)")
    name, notes = normalize_name(args.prefix, args.name)
    run_dir = paths["runs"] / f"{args.prefix}-{name}"
    for leftover in (run_dir, run_dir.with_name(run_dir.name + ".pids"),
                     run_dir.with_name(run_dir.name + ".out")):
        if leftover.exists():
            raise GateRunError(f"run name already used: {leftover} exists (pick another --name)")
    managed = {
        "QBIN": str(paths["qbin"]), "A6700_PY": str(paths["python"]),
        "A6700_PAIR_ROOT": str(paths["pair_root"]), "A6700_EMMC": str(paths["emmc"]),
        "A6700_RUNS": str(paths["runs"]), "RUNPFX": args.prefix,
        "GATES": "1" if gate_files else "0",
    }
    if gate_files:
        managed.update({"A6700_GATE_PLUGIN": str(paths["plugin"]),
                        "CP_GATES": gate_files["cp"].path, "AP_GATES": gate_files["ap"].path})
    cp_opts = check_opts(getattr(args, "cp_opt", None) or [], "--cp-opt")
    ap_opts = check_opts(getattr(args, "ap_opt", None) or [], "--ap-opt")
    opt_env, opt_notes = machine_opt_env(environ, cp_opts, ap_opts)
    notes += opt_notes
    environ.update(opt_env)
    rebind = rebind_env(preset["env"], environ)
    run_env = {k: environ[k] for k in RUN_ENV if k in environ}
    env = {k: v for k, v in environ.items()
           if not (k.startswith(REBIND_PREFIX) or k in MANAGED_ENV or k == "LEGACY_RUNG_QEMU")}
    env.update(rebind)
    env.update(managed)
    argv = ["bash", str(COSIM), name, str(args.budget), "--load-pair", args.rung,
            "--stop-at-epoch", str(args.epoch)]
    shown = dict(managed)
    shown.update(rebind)
    shown.update(run_env)
    return Plan(argv=argv, cwd=str(ROOT), env=env, managed=shown, run_dir=run_dir, runs=paths["runs"],
                name=name, prefix=args.prefix, rung=args.rung, preset=args.preset, epoch=args.epoch,
                budget=args.budget, gate_files=gate_files, qbin=paths["qbin"], notes=notes, rebind=rebind,
                run_env=run_env, cp_opts=cp_opts, ap_opts=ap_opts)


# --- machine options (F-061) -------------------------------------------------------------------------

def check_opts(opts: List[str], flag: str) -> List[str]:
    for opt in opts:
        if not OPT_RE.fullmatch(opt):
            raise GateRunError(f"{flag} {opt!r}: expected NAME=VALUE (no spaces or commas)")
    names = [o.split("=", 1)[0] for o in opts]
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        raise GateRunError(f"{flag}: option(s) {dup} given more than once")
    return list(opts)


def cp_opt_tokens(opts: List[str]) -> List[str]:
    """CP runner tokens for machine options, the form a6700_cosim.sh documents for CP_MORE."""
    return [t for o in opts for t in ("--qemu-arg=-machine", f"--qemu-arg={o}")]


def machine_opt_env(environ: Dict[str, str], cp_opts: List[str], ap_opts: List[str]
                    ) -> Tuple[Dict[str, str], List[str]]:
    """Env for ``--cp-opt`` / ``--ap-opt``: the runner variables and the matching recorded-rebind declaration.

    CP: tokens appended to ``CP_MORE`` and declared in ``A6700_REBIND_CP_ARGS`` (one contiguous run after a
    caller declaration). AP: options appended to ``AP_STANDINS`` (the launcher adds them to the harness base
    ``--machine-opts``; ``AP_MORE`` cannot, a second ``--machine-opts`` would replace the base list) and
    declared in ``A6700_REBIND_AP_OPTS``. The snapshot tools still compare every other identity key strictly.
    """
    out: Dict[str, str] = {}
    notes: List[str] = []

    def join(old: Optional[str], new: str, sep: str) -> str:
        return f"{old}{sep}{new}" if (old or "").strip() else new

    if cp_opts:
        toks = " ".join(cp_opt_tokens(cp_opts))
        out["CP_MORE"] = join(environ.get("CP_MORE"), toks, " ")
        out["A6700_REBIND_CP_ARGS"] = join(environ.get("A6700_REBIND_CP_ARGS"), toks, " ")
        if (environ.get("CP_MORE") or "").strip():
            notes.append(f"caller CP_MORE merged with --cp-opt: CP_MORE={out['CP_MORE']}")
        if (environ.get("A6700_REBIND_CP_ARGS") or "").strip():
            notes.append(f"caller A6700_REBIND_CP_ARGS merged with --cp-opt: {out['A6700_REBIND_CP_ARGS']}")
    if ap_opts:
        opts = ",".join(ap_opts)
        out["AP_STANDINS"] = join(environ.get("AP_STANDINS"), opts, ",")
        out["A6700_REBIND_AP_OPTS"] = join(environ.get("A6700_REBIND_AP_OPTS"), opts, ",")
        if (environ.get("AP_STANDINS") or "").strip():
            notes.append(f"caller AP_STANDINS merged with --ap-opt: AP_STANDINS={out['AP_STANDINS']}")
        if (environ.get("A6700_REBIND_AP_OPTS") or "").strip():
            notes.append(f"caller A6700_REBIND_AP_OPTS merged with --ap-opt: {out['A6700_REBIND_AP_OPTS']}")
    return out, notes


def effective_machine_opts(argv: List[str]) -> Tuple[Optional[str], Dict[str, str]]:
    """(machine type, effective name->value) of a QEMU argv; later ``-M``/``-machine`` values win."""
    mtype: Optional[str] = None
    eff: Dict[str, str] = {}
    for i, tok in enumerate(argv[:-1]):
        if tok not in ("-M", "-machine", "--machine"):
            continue
        for item in argv[i + 1].split(","):
            if "=" in item:
                k, v = item.split("=", 1)
                eff[k] = v
            elif item:
                mtype = item
    return mtype, eff


def missing_opts(argv: List[str], opts: List[str]) -> List[str]:
    """The requested ``NAME=VALUE`` options that are not in effect on a QEMU command line."""
    eff = effective_machine_opts(argv)[1]
    return [o for o in opts if eff.get(o.split("=", 1)[0]) != o.split("=", 1)[1]]


def qemu_side(argv: List[str]) -> Optional[str]:
    """'cp' or 'ap' for a sony-a6700 QEMU command line, else None."""
    if not argv or not os.path.basename(argv[0]).startswith("qemu-system"):
        return None
    mtype = effective_machine_opts(argv)[0]
    return {"sony-a6700-cp": "cp", "sony-a6700": "ap"}.get(mtype or "")


def _cmdline(pid: int) -> List[str]:
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return []
    return [t.decode("utf-8", "replace") for t in raw.split(b"\0") if t]


def env_lines(plan: "Plan") -> List[str]:
    """Every env key passed to a6700_cosim.sh that affects the run (F-061); empty values flagged."""
    lines = ["environment passed to a6700_cosim.sh:"]
    for key in sorted(plan.managed):
        lines.append(f"  {key}={plan.managed[key]}")
    for key in RUN_ENV:
        if key in plan.run_env and not plan.run_env[key].strip():
            lines.append(f"  WARNING: {key} is set but empty")
    for key in sorted(plan.rebind):
        if not plan.rebind[key].strip():
            lines.append(f"  WARNING: {key} is set but empty")
    unset = [k for k in RUN_ENV if k not in plan.run_env]
    lines.append(f"  (unset: {', '.join(unset)})" if unset else "")
    if plan.cp_opts or plan.ap_opts:
        lines.append(f"requested machine options: CP {plan.cp_opts or '-'}, AP {plan.ap_opts or '-'} "
                     "(checked on the QEMU command lines after launch)")
    return [ln for ln in lines if ln]


def new_gate_file(path: Path, text: str) -> None:
    """F-062: create a gate file; never overwrite an existing one."""
    try:
        with open(path, "x", encoding="utf-8") as fh:
            fh.write(text)
    except FileExistsError:
        raise GateRunError(f"{path} exists; gate files are never overwritten (pick a new name)") from None


GATE_TEMPLATE = ("# <experiment> <CP|AP> gates: purpose, binary and address source.\n"
                 "# NAME abs VA [regs=r0,r1] [deref=REG+OFF:LEN]   |   NAME rel ELFVA SIG\n")


def rebind_env(preset_env: Dict[str, str], environ: Dict[str, str]) -> Dict[str, str]:
    """F-056: preset rebind env with the caller's ``A6700_REBIND_*`` / ``LEGACY_RUNG_QEMU`` on top (caller wins)."""
    out = dict(preset_env)
    out.update({k: v for k, v in environ.items() if k.startswith(REBIND_PREFIX) or k == "LEGACY_RUNG_QEMU"})
    return out


def rebind_lines(rebind: Dict[str, str], preset_env: Dict[str, str]) -> List[str]:
    lines = ["effective rebind env:"]
    for key in sorted(rebind):
        origin = "preset" if preset_env.get(key) == rebind[key] else (
            "caller, overrides preset" if key in preset_env else "caller")
        lines.append(f"  {key}={rebind[key]}   ({origin})")
    return lines if rebind else ["effective rebind env: none"]


def normalize_name(prefix: str, name: str) -> Tuple[str, List[str]]:
    """Return the run name without a repeated ``<prefix>-`` (F-052) and any notice.

    The run directory is exactly ``<prefix>-<name>`` (the launcher builds ``$RUNPFX-$NAME``
    once). A name that already starts with ``<prefix>-`` would give ``<prefix>-<prefix>-...``,
    so the repeated prefix is dropped. Existing run directories are not renamed; ``--summarize``
    takes a directory path and reads any of them unchanged.
    """
    lead = f"{prefix}-"
    if name.startswith(lead) and len(name) > len(lead):
        short = name[len(lead):]
        return short, [f"--name {name!r} repeats --prefix {prefix!r}; using name {short!r} "
                       f"(run directory {prefix}-{short})"]
    return name, []


def run_plan(plan: Plan, *, hung_after: float, max_wall: float, poll_s: float = 2.0) -> dict:
    """Launch the cosim launcher, wait, kill on a hang, classify. Returns the summary dict."""
    if not Path("/proc/self/stat").is_file():
        raise GateRunError("this tool needs Linux /proc: run it on the WSL side")
    runs = plan.runs
    runs.mkdir(parents=True, exist_ok=True)
    launcher_log = runs / f"{plan.run_dir.name}.launcher.log"
    pids_file = runs / f"{plan.run_dir.name}.gate.pids"
    timebase = plan.run_dir / TIMEBASE
    sp = subprocess
    started = time.monotonic()
    tracked: Dict[int, str] = {}
    last_epoch: Optional[int] = None
    last_progress = started
    hung_reason: Optional[str] = None
    killed: List[int] = []
    left: List[int] = []
    want = {"cp": plan.cp_opts, "ap": plan.ap_opts}
    checked: Dict[str, dict] = {}
    opt_error: Optional[str] = None
    with open(launcher_log, "w", encoding="utf-8") as logf:
        proc = sp.Popen(plan.argv, cwd=plan.cwd, env=plan.env, stdin=sp.DEVNULL, stdout=logf,
                        stderr=sp.STDOUT, start_new_session=True)
        try:
            with open(pids_file, "w", encoding="utf-8") as pf:
                pf.write(json.dumps({"launcher_pid": proc.pid, "started_unix": time.time()}) + "\n")
                while True:
                    track(tracked, proc.pid)
                    opt_error = opt_error or check_started(tracked, want, checked)
                    if opt_error:
                        print(f"a6700_gate_run: {opt_error}; killing the processes this tool started",
                              file=sys.stderr, flush=True)
                        killed, left = kill_tracked(tracked)
                        proc.wait()
                        break
                    epoch = read_epoch(timebase)
                    now = time.monotonic()
                    if epoch is not None and (last_epoch is None or epoch > last_epoch):
                        last_epoch, last_progress = epoch, now
                    if proc.poll() is not None:
                        break
                    if now - last_progress > hung_after:
                        hung_reason = (f"no epoch progress for {hung_after:g} s wall (last epoch "
                                       f"{last_epoch if last_epoch is not None else 'none'})")
                    elif now - started > max_wall:
                        hung_reason = f"wall limit {max_wall:g} s reached"
                    if hung_reason:
                        killed, left = kill_tracked(tracked)
                        proc.wait()
                        break
                    pf.seek(0)
                    pf.truncate()
                    pf.write(json.dumps({"launcher_pid": proc.pid, "tracked": tracked}) + "\n")
                    pf.flush()
                    time.sleep(poll_s)
                proc.wait()
                # processes this tool started that outlived the launcher (QEMU left behind) are ours to end
                straggling = [p for p in tracked if _alive(p, tracked[p])]
                if straggling:
                    more_killed, left = kill_tracked({p: tracked[p] for p in straggling})
                    killed += more_killed
                pf.seek(0)
                pf.truncate()
                pf.write(json.dumps({"launcher_pid": proc.pid, "tracked": tracked, "killed": killed,
                                     "left": left}) + "\n")
        except KeyboardInterrupt:
            kill_tracked(tracked)
            raise
    rc = _launcher_rc(runs / f"{plan.run_dir.name}.pids")
    if rc is None and proc.returncode not in (0, None):
        rc = proc.returncode
    if opt_error:
        result = {"outcome": "option-missing", "reason": opt_error, "refusal": []}
    else:
        result = classify_run(plan.run_dir, launcher_rc=rc, hung_reason=hung_reason)
    summary = summarize_run(plan.run_dir) if plan.run_dir.exists() else {"components": {}}
    summary.update({
        "schema": SCHEMA, "schema_version": SCHEMA_VERSION, "name": plan.name, "prefix": plan.prefix,
        "run_dir": str(plan.run_dir), "rung": plan.rung, "preset": plan.preset, "epoch": plan.epoch,
        "budget_guest_s": plan.budget, "outcome": result["outcome"], "reason": result["reason"],
        "refusal": result["refusal"], "launcher_rc": rc, "last_epoch_seen": last_epoch,
        "wall_s": round(time.monotonic() - started, 1), "killed_pids": killed, "left_behind": left,
        "gate_files": {c: {"path": g.path, "sha256": g.sha256, "gates": len(g.gates)}
                       for c, g in plan.gate_files.items()},
        "qbin": str(plan.qbin), "managed_env": plan.managed, "rebind_env": plan.rebind,
        "machine_opt_check": checked,
    })
    summary["warnings"] = zero_hit_warnings(summary) + [
        w for g in plan.gate_files.values() for w in g.warnings]
    out = runs / f"{plan.run_dir.name}.gate.json"
    out.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    summary["summary_json"] = str(out)
    return summary


def check_started(tracked: Dict[int, str], want: Dict[str, List[str]], checked: Dict[str, dict]
                  ) -> Optional[str]:
    """Check each started CP/AP QEMU command line once for the requested options. Returns an error or None."""
    for pid in list(tracked):
        argv = _cmdline(pid)
        side = qemu_side(argv)
        if side is None or side in checked:
            continue
        miss = missing_opts(argv, want.get(side) or [])
        checked[side] = {"pid": pid, "requested": want.get(side) or [], "missing": miss}
        if miss:
            return (f"{side.upper()} QEMU (pid {pid}) started without requested machine option(s) {miss}; "
                    f"effective: {effective_machine_opts(argv)[1]}")
        if want.get(side):
            print(f"option check: {side.upper()} QEMU pid {pid} has {want[side]}", flush=True)
    return None


def _launcher_rc(pids_path: Path) -> Optional[int]:
    if not pids_path.is_file():
        return None
    found = None
    for line in pids_path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"^end .* rc (\d+)\s*$", line)
        if m:
            found = int(m.group(1))
    return found


# --- search (F-059) -------------------------------------------------------------------------------------

GATES_DIR = BOOT_ART / "gates"


def find_in_gates(term: str, gates_dir: Path = GATES_DIR) -> List[str]:
    """``file:line: text`` for gate-file lines that contain ``term`` (case-insensitive). An address term
    also matches without ``0x`` and without leading zeros."""
    needles = {term.lower()}
    bare = term.lower()[2:] if term.lower().startswith("0x") else term.lower()
    if HEX_RE.fullmatch(bare):
        needles.add(bare.lstrip("0") or "0")
    out = []
    for path in sorted(Path(gates_dir).glob("*")):
        if not path.is_file():
            continue
        for lineno, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if any(n in line.lower() for n in needles):
                try:
                    shown = path.relative_to(ROOT)
                except ValueError:
                    shown = path
                out.append(f"{shown}:{lineno}: {line.strip()}")
    return out


# --- output -----------------------------------------------------------------------------------------

def print_report(summary: dict, out=sys.stdout) -> None:
    print(f"run {summary.get('name', '?')}: {summary['outcome']} - {summary.get('reason', '')}", file=out)
    for line in summary.get("refusal", []):
        print(f"  refused: {line}", file=out)
    for comp in COMPONENTS:
        data = summary.get("components", {}).get(comp)
        if not data:
            why = summary.get("missing_logs", {}).get(comp)
            if why:
                print(f"\n{comp.upper()} gates: no table ({why})", file=out)
            continue
        title = f"{comp.upper()} gates ({'final' if data['final'] else 'partial: counts are lower bounds'})"
        print("", file=out)
        for line in format_table(title, data["rows"]):
            print(line, file=out)
    for w in summary.get("warnings", []):
        print(w, file=out)
    if summary.get("killed_pids"):
        print(f"killed by this tool: {summary['killed_pids']}; left behind: {summary.get('left_behind', [])}",
              file=out)
    if "summary_json" in summary:
        print(f"summary: {summary['summary_json']}", file=out)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--rung", help="pair rung name under A6700_PAIR_ROOT (for example e9590)")
    ap.add_argument("--preset", help="binary/rebind preset (see --list-presets)")
    ap.add_argument("--gates-cp", help="CP gate file (both gate files or neither)")
    ap.add_argument("--gates-ap", help="AP gate file")
    ap.add_argument("--epoch", type=int, default=60000, help="stop epoch (default 60000)")
    ap.add_argument("--name", help="run name; the run directory is <prefix>-<name>")
    ap.add_argument("--budget", type=int, default=3000, help="guest seconds budget for the launcher")
    ap.add_argument("--prefix", default="gate", help="run directory prefix (default gate)")
    ap.add_argument("--hung-after", type=float, default=300.0,
                    help="wall seconds without epoch progress (including the rung load) before a run "
                         "counts as hung and is killed (default 300)")
    ap.add_argument("--max-wall", type=float, default=3600.0, help="wall limit before a run is killed")
    ap.add_argument("--dry-run", action="store_true", help="validate and print the command and env; launch nothing")
    ap.add_argument("--summarize", metavar="RUNDIR", help="print the table for an existing run directory")
    ap.add_argument("--values", metavar="LABEL",
                    help="with --summarize: counts per distinct register and deref value of one gate label "
                         f"(top {VALUES_TOP} per key)")
    ap.add_argument("--qbin", help="QEMU binary (overrides QBIN and the preset binary; the pair identity is "
                                   "still verified by the snapshot tools)")
    ap.add_argument("--find", metavar="LABEL_OR_ADDR",
                    help="search the gate files under artifacts/a6700-boot/gates for a label or address "
                         "(case-insensitive substring; 0x optional) and print file:line")
    ap.add_argument("--cp-opt", action="append", default=[], metavar="NAME=VALUE",
                    help="CP machine option (repeatable): added to CP_MORE as --qemu-arg=-machine "
                         "--qemu-arg=NAME=VALUE, declared in A6700_REBIND_CP_ARGS and checked on the "
                         "started CP QEMU command line (exit 60 if absent)")
    ap.add_argument("--ap-opt", action="append", default=[], metavar="NAME=VALUE",
                    help="AP machine option (repeatable): added to AP_STANDINS, declared in "
                         "A6700_REBIND_AP_OPTS and checked on the started AP QEMU command line")
    ap.add_argument("--new-gates", metavar="PATH",
                    help="create a gate file from stdin (or a template when stdin is a terminal); "
                         "refuses an existing file (F-062)")
    ap.add_argument("--list-presets", action="store_true", help="print the preset table and exit")
    args = ap.parse_args(argv)
    try:
        if args.new_gates:
            text = GATE_TEMPLATE if sys.stdin.isatty() else sys.stdin.read()
            new_gate_file(Path(args.new_gates), text)
            _, errs, warns = validate_gate_text(text, args.new_gates)
            print(f"created {args.new_gates}")
            for line in errs + warns:
                print(f"  {line}")
            return 0
        if args.find:
            hits = find_in_gates(args.find)
            print("\n".join(hits) if hits else f"no gate line matches {args.find!r} in {GATES_DIR}")
            return 0 if hits else 1
        if args.list_presets:
            for key in sorted(PRESETS):
                print(f"{key}: {PRESETS[key]['summary']}")
            return 0
        if args.summarize:
            run_dir = Path(os.path.expanduser(args.summarize))
            if args.values:
                print("\n".join(format_values(args.values, value_distribution(run_dir, args.values))))
                return 0
            summary = summarize_run(run_dir)
            summary["name"] = run_dir.name
            summary["outcome"] = "summary"
            summary["reason"] = "read-only summary of an existing run"
            summary["warnings"] = zero_hit_warnings(summary)
            print_report(summary)
            return 0
        missing = [flag for flag, value in (("--rung", args.rung), ("--preset", args.preset),
                                            ("--name", args.name)) if not value]
        if missing:
            raise GateRunError("missing " + ", ".join(missing))
        plan = build_plan(args)
        for note in plan.notes:
            print(f"notice: {note}")
        if args.dry_run:
            # F-051: validation and the resolved command only; no watchdog rules.
            print(f"run directory: {plan.run_dir} (launcher would write {plan.run_dir}.out and .pids)")
            print("command: " + " ".join(plan.argv) + f"   (cwd {plan.cwd})")
            print("\n".join(env_lines(plan)))
            print("\n".join(rebind_lines(plan.rebind, PRESETS[plan.preset]["env"])))
            for comp, g in plan.gate_files.items():
                print(f"{comp} gates: {len(g.gates)} gate(s), sha256 {g.sha256[:16]}.. ({g.path})")
                for w in g.warnings:
                    print(f"  warning: {w}")
            print("dry run: nothing launched")
            return 0
        print(f"run {plan.run_dir.name}: preset {plan.preset}, qbin {plan.qbin}")
        print("\n".join(env_lines(plan)))
        print("\n".join(rebind_lines(plan.rebind, PRESETS[plan.preset]["env"])), flush=True)
        summary = run_plan(plan, hung_after=args.hung_after, max_wall=args.max_wall)
        print_report(summary)
        return EXIT_CODES[summary["outcome"]]
    except GateRunError as exc:
        print(f"a6700_gate_run: error: {exc}", file=sys.stderr)
        return EXIT_CODES["setup"]


if __name__ == "__main__":
    sys.exit(main())
