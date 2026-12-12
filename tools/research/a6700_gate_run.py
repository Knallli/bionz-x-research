"""One command for a gated ILCE-6700 co-sim run from a pair rung (P-001; friction F-011, F-004, F-002, F-005).

Builds a typed run spec (``tools/research/a6700_runspec.py``, P-004 R2) and launches
``a6700_runspec launch SPEC NAME BUDGET --load-pair RUNG --stop-at-epoch EPOCH`` (run it on the
WSL side, where the rung store, the QEMU build and the venv live):

* validates the gate files before launch with the rules of the ``pc_gate_trace`` plugin
  (``emulators/qemu-a6700/tools/pc_gate_trace.c``: ``load_gates``, ``parse_dump``, ``parse_off_len``),
  and reports every problem with ``file:line`` instead of the runner's opaque exit 2 (F-004);
* takes the binary from :data:`PRESETS` instead of a launcher copy (F-011); how a rung loads under another
  binary is read from the rung's ``layout-rebind.json`` (P-004 R3), not from the preset; `--qbin` overrides
  the preset binary, `--strict-identity` accepts only the exact rung binary (E3); `--find` locates gate
  labels (F-059);
* waits for the run and classifies it: ``reached``, ``refused`` (pair identity diff printed), ``crashed``
  (nonzero harness exit), ``unreached`` (clean exit without the stop epoch) or ``hung`` (no epoch progress
  for ``--hung-after`` wall seconds). A hung run is killed; only processes recorded in
  ``<runs>/<prefix>-<name>.gate.pids`` (with their start times) are signalled (F-002);
* prints one table per component (AP, CP): hit count, first and last epoch, last dereferenced bytes, and a
  warning for labels with zero hits (F-005);
* writes the same summary as JSON beside the run directory: ``<runs>/<prefix>-<name>.gate.json``;
* P-003/P-004: ``--until-hit`` stops the run at the next epoch boundary once the listed labels and the
  positive control have hit (verdict ``answered``; the run is an exact prefix of the full run), an automatic
  positive control gate per preset (F-041, ``--no-control``), ms-per-epoch rates in the summary,
  ``--status RUN`` / ``--wait RUN`` (F-002, F-025) and ``--spec FILE.toml`` (the run request); the launcher
  and the harness get the whole configuration from one generated run spec
  (``<runs>/<prefix>-<name>.runspec.json``), and ``--dry-run`` prints all of it.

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
import shlex
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from project_paths import host_config, repo_python  # noqa: E402
import project_paths  # noqa: E402
from tools.research import log_store  # noqa: E402
from tools.research import a6700_probe_poke as probe_poke  # noqa: E402
from tools.research import a6700_runspec as runspec  # noqa: E402
from tools.research import a6700_store_gc as store_gc  # noqa: E402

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
EXIT_CODES = {"reached": 0, "answered": 0, "setup": 2, "crashed": 20, "refused": 30, "hung": 40,
              "unreached": 50, "option-missing": 60}
#: ``--wait`` ran out of ``--timeout`` while the run was still going.
EXIT_WAIT_TIMEOUT = 3

NAME_RE = re.compile(r"[A-Za-z0-9_.\-]+")
REG_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
NUM_RE = r"(?:0[xX][0-9a-fA-F]+|[0-9]+)"
OFF_RE = rf"[+-]{NUM_RE}"
DEREF_RE = re.compile(rf"([A-Za-z_][A-Za-z0-9_]*)({OFF_RE})?:({NUM_RE})")
DEREF2_RE = re.compile(rf"({OFF_RE})?:({NUM_RE})")
HEX_RE = re.compile(r"(?:0[xX])?[0-9a-fA-F]{1,16}")

#: Binary and rebind environment of the launchers (E9626 launch_g3/g5, E9627 launch_g6, E9630 launch_g6).
#: ``qemu`` is a path below ``A6700_QEMU_BUILD`` (or ``QBIN`` names the binary outright); ``plugin`` is below
#: ``artifacts/a6700-boot``.  A preset is a binary plus its plugin pin and control gate (P-004 R3): the rebind
#: of a rung to that binary is recorded with the rung (``<rung>/layout-rebind.json``), never here.
#: Add a row for a new binary instead of copying a launcher.
#: E9871: the loader-placed \bonobo.bin (volume manifest record 0, 0x8_09108000 = CP PA 0x09108000; 0x2A070 bytes
#: ending at 0x09132070, below idt_cam at 0x09139000). Hash-pinned; the CP runner gets ``--preload ADDR=PATH``.
BONOBO_PRELOAD = {"addr": 0x9108000,
                  "file": "artifacts/a6700-boot/analysis/cp-sa-block-9313/extract/bonobo.bin",
                  "size": 0x2A070,
                  "sha256": "7d4e82856c57fef760e2254b194d0330a38180bdd397b4d3a19442243623d9e9"}
IDT_CAM_PRELOAD_ADDR = 0x9139000

PRESETS: Dict[str, dict] = {
    "e9590": {
        "summary": "rung e9590 (epoch 32900) under the mtgst-e9607eq-fed95516 binary (declared in the "
                   "rung's layout-rebind.json, E9605 recorded rebind)",
        "qemu": "bins/mtgst-e9607eq-fed95516/qemu-system-aarch64",
        "plugin": "plugins/mtgst-e9607/libpc_gate_trace.so",
        "plugin_sha256": "dd8258a11b50d4cadfa4a2c52ce96d15b15ada027d7c16f9769a82122d1ee5b3",
        "tree": "mtgst-e9607eq/qemu-11.1.4",
        # F-041: a known-good gate added to every gated run (CP system event notify, hit in the
        # e9590..60000 window of every E9519..E9595 CP gate set as sys_ev_notify).
        "control": {"cp": "ctl_cp_sys_ev_notify abs 1e396c"},
    },
    # A HEAD build (emulators 03e91ef): the rung loads through the layout identity
    # (<rung>/layout-rebind.json, research 4ee58b55c) and the binary has the P-003b machine barrier
    # (--machine-barrier, opt-in).
    "e9590-head": {
        "summary": "rung e9590 (epoch 32900) under an emulators HEAD build (03e91ef) through the layout "
                   "identity; supports --machine-barrier (opt-in)",
        "qemu": "bins/mb-03e91ef-1075b4b1/qemu-system-aarch64",
        "plugin": "plugins/mb-03e91ef/libpc_gate_trace.so",
        # F-127: the rung recorded the mtgst-e9607 plugin; the AP layer accepts this build of the log-only
        # gate plugin with the layout-rebound binary, and this pin keeps the plugin build fixed.
        "plugin_sha256": "942dc39729b3688737c0b54dfdbfca5bef962b32101cc0a7977ebc30ecbfce13",
        # F-126: the binary predates bins/<id>/tree.json; the tree it was built from (below A6700_QEMU_BUILD).
        "tree": "mb-03e91ef/tree/qemu-11.1.4",
        "control": {"cp": "ctl_cp_sys_ev_notify abs 1e396c"},
        "machine_barrier": "optional",
    },
    # F-085: the first binary built from the refreshed canonical base tree (core files identical to
    # the E9613 trees f142/e9644); emulators 083356d (link drain b879ffa, 54 MHz MTG clock ce9b5f2,
    # doorbell counters). Rungs it saved (f085-e*) load with it exactly.
    "f085-head": {
        "summary": "rungs saved by the f085-head-a87ceb01 binary (emulators 083356d, canonical base tree "
                   "refreshed to the E9613 core patches, F-085)",
        "qemu": "bins/f085-head-a87ceb01/qemu-system-aarch64",
        "plugin": "plugins/f085-head-a87ceb01/libpc_gate_trace.so",
        "plugin_sha256": "22b50fd857a085246f6a69097a683f1dfa8f99ac9b364cbec532244b62b47f77",
        "tree": "f085/qemu-11.1.4",
        "control": {"cp": "ctl_cp_sys_ev_notify abs 1e396c"},
        "machine_barrier": "optional",
    },
    # E9768 / owner decision 2026-12-10: the current F31 lineage (rungs e9768k-*, CP Backup `ms`, the opt-in
    # models cp-vph-pnl-frame and cp-camv-sync; emulators 0724702). A finding run from a pinned rung is
    # `--preset e9768k-head --rung e9768k-e34002 ...` with no further input flags.
    "e9768k-head": {
        "summary": "F31 lineage (E9768): rungs e9768k-e33001 / e9768k-e34002 under bins/camv-d6ea5f05 "
                   "(emulators 0724702), cp-vph-pnl-frame=on, cp-camv-sync=on, CP Backup ms (the default)",
        "qemu": "bins/camv-d6ea5f05/qemu-system-aarch64",
        "plugin": "plugins/camv-d6ea5f05/libpc_gate_trace.so",
        "plugin_sha256": "22b50fd857a085246f6a69097a683f1dfa8f99ac9b364cbec532244b62b47f77",
        "tree": "f31camv/qemu-11.1.4",
        "control": {"cp": "ctl_cp_sys_ev_notify abs 1e396c"},
        "machine_barrier": "optional",
        "cp_opts": ["cp-vph-pnl-frame=on", "cp-camv-sync=on"],
        "cp_backup": "ms",
    },
    # E9770: the same lineage with the MTG reference V model (emulators d27de0c). Rungs e9770r-* were saved
    # with cp-mtg-ref-tick=on, so a finding run is `--preset e9770r-head --rung e9770r-e35000 ...`.
    "e9770r-head": {
        "summary": "F31 lineage (E9770): rungs e9770r-e35000.. under bins/mtgref-d9570cc1 (emulators "
                   "d27de0c), cp-vph-pnl-frame=on, cp-camv-sync=on, cp-mtg-ref-tick=on, CP Backup ms",
        "qemu": "bins/mtgref-d9570cc1/qemu-system-aarch64",
        "plugin": "plugins/mtgref-d9570cc1/libpc_gate_trace.so",
        "plugin_sha256": "22b50fd857a085246f6a69097a683f1dfa8f99ac9b364cbec532244b62b47f77",
        "tree": "f31camv/qemu-11.1.4",
        "control": {"cp": "ctl_cp_sys_ev_notify abs 1e396c"},
        "machine_barrier": "optional",
        "cp_opts": ["cp-vph-pnl-frame=on", "cp-camv-sync=on", "cp-mtg-ref-tick=on"],
        "cp_backup": "ms",
    },
    # E9771: the same lineage under the binary that has the AP camera V line (sysv-camv-irq, INTID 32).
    "e9771-head": {
        "summary": "F31 lineage (E9771): rungs e9771r-e36000.. under bins/camvirq-f078a560 (emulators 8198e43; "
                   "sysv-camv-irq, cp-vph-pnl-frame, cp-camv-sync and cp-mtg-ref-tick default on), CP Backup ms",
        "qemu": "bins/camvirq-f078a560/qemu-system-aarch64",
        "plugin": "plugins/camvirq-f078a560/libpc_gate_trace.so",
        "plugin_sha256": "22b50fd857a085246f6a69097a683f1dfa8f99ac9b364cbec532244b62b47f77",
        "tree": "f31camv/qemu-11.1.4",
        "control": {"cp": "ctl_cp_sys_ev_notify abs 1e396c"},
        "machine_barrier": "optional",
        "cp_opts": ["cp-vph-pnl-frame=on", "cp-camv-sync=on", "cp-mtg-ref-tick=on"],
        "cp_backup": "ms",
    },
    # E9772: cold lineage with the lens GPIO Backup items (ms-lg) and the lens-detect line model
    # (cp-lens-detect-open, default on). A finding run is `--preset e9772-head --rung e9772c-e36004 ...`.
    "e9772-head": {
        "summary": "F31 lineage (E9772): rungs e9772c-e34002.. under bins/lensdet-1521a1ee (emulators: "
                   "cp-lens-detect-open default on), CP Backup ms-lg (lens GPIO items)",
        "qemu": "bins/lensdet-1521a1ee/qemu-system-aarch64",
        "plugin": "plugins/camvirq-f078a560/libpc_gate_trace.so",
        "plugin_sha256": "22b50fd857a085246f6a69097a683f1dfa8f99ac9b364cbec532244b62b47f77",
        "tree": "f31camv/qemu-11.1.4",
        "control": {"cp": "ctl_cp_sys_ev_notify abs 1e396c"},
        "machine_barrier": "optional",
        "cp_opts": ["cp-vph-pnl-frame=on", "cp-camv-sync=on", "cp-mtg-ref-tick=on"],
        "cp_backup": "ms-lg",
    },
    # E9871: the same lineage and binary as e9772-head with the CP Backup in the slot-ring layout (ms-lg-ring, map A =
    # the volume's consistent block b) and bonobo.bin preloaded at its manifest address 0x09108000 (cp_preloads:
    # hash-pinned input files, passed to the CP runner as --preload ADDR=PATH). Cold lineage e9871c-*.
    "e9871-head": {
        "summary": "F31 lineage (E9871): rungs e9871c-e.. under bins/lensdet-1521a1ee, CP Backup ms-lg-ring "
                   "(slot-ring layout, [A]), bonobo.bin preloaded at 0x09108000",
        "qemu": "bins/lensdet-1521a1ee/qemu-system-aarch64",
        "plugin": "plugins/camvirq-f078a560/libpc_gate_trace.so",
        "plugin_sha256": "22b50fd857a085246f6a69097a683f1dfa8f99ac9b364cbec532244b62b47f77",
        "tree": "f31camv/qemu-11.1.4",
        "control": {"cp": "ctl_cp_sys_ev_notify abs 1e396c"},
        "machine_barrier": "optional",
        "cp_opts": ["cp-vph-pnl-frame=on", "cp-camv-sync=on", "cp-mtg-ref-tick=on"],
        "cp_backup": "ms-lg-ring",
        "cp_preloads": [BONOBO_PRELOAD],
    },
    # E9874: cold lineage e9874c-* of the E9871 inputs (same Backup ms-lg-ring, same bonobo.bin preload) under the
    # binary with cp-link-pull-slots (default on, E9877) and the opt-in Bonobo SIO peer (E9873) as lineage options.
    "e9874-head": {
        "summary": "F31 lineage (E9874): rungs e9874c-e.. under bins/e9874-pull-slots-c27060da (emulators 8c4f62d, "
                   "cp-link-pull-slots default on), CP Backup ms-lg-ring, bonobo.bin preloaded, cp-sio-peer-bonobo on",
        "qemu": "bins/e9874-pull-slots-c27060da/qemu-system-aarch64",
        "plugin": "plugins/e9874-pull-slots-c27060da/libpc_gate_trace.so",
        "plugin_sha256": "22b50fd857a085246f6a69097a683f1dfa8f99ac9b364cbec532244b62b47f77",
        "tree": "e9864-bell-line/qemu-11.1.4",
        "control": {"cp": "ctl_cp_sys_ev_notify abs 1e396c"},
        "machine_barrier": "optional",
        "cp_opts": ["cp-vph-pnl-frame=on", "cp-camv-sync=on", "cp-mtg-ref-tick=on", "cp-sio-window=on",
                    "cp-sio-xfer=on", "cp-sio-peer-bonobo=on"],
        "cp_backup": "ms-lg-ring",
        "cp_preloads": [BONOBO_PRELOAD],
    },
    # E9883: cold lineage e9883c-* under the binary with cp-disp-latch (E9882) and cp-vout-ready (E9883), both default on;
    # same Backup ms-lg-ring, same bonobo.bin preload and the same three SIO options as e9874-head.
    "e9883-head": {
        "summary": "F31 lineage (E9883): rungs e9883c-e.. under bins/e9883-vout-ready-c5911a99 (emulators 3e53b79, "
                   "cp-disp-latch + cp-vout-ready default on), CP Backup ms-lg-ring, bonobo.bin preloaded, cp-sio-peer-bonobo on",
        "qemu": "bins/e9883-vout-ready-c5911a99/qemu-system-aarch64",
        "plugin": "plugins/e9883-vout-ready-c5911a99/libpc_gate_trace.so",
        "plugin_sha256": "22b50fd857a085246f6a69097a683f1dfa8f99ac9b364cbec532244b62b47f77",
        "tree": "e9864-bell-line/qemu-11.1.4",
        "control": {"cp": "ctl_cp_sys_ev_notify abs 1e396c"},
        "machine_barrier": "optional",
        "cp_opts": ["cp-vph-pnl-frame=on", "cp-camv-sync=on", "cp-mtg-ref-tick=on", "cp-sio-window=on",
                    "cp-sio-xfer=on", "cp-sio-peer-bonobo=on"],
        "cp_backup": "ms-lg-ring",
        "cp_preloads": [BONOBO_PRELOAD],
    },
    # The same binary loading rung f142-e80000 (saved by f142-2c928aee): the recorded rebind.
    "f142-on-f085": {
        "summary": "rung f142-e80000/f142-e79000 (binary f142-2c928aee) under f085-head-a87ceb01 through "
                   "the rung's recorded rebind (same binary as f085-head, kept as a name, F-085)",
        "qemu": "bins/f085-head-a87ceb01/qemu-system-aarch64",
        "plugin": "plugins/f085-head-a87ceb01/libpc_gate_trace.so",
        "plugin_sha256": "22b50fd857a085246f6a69097a683f1dfa8f99ac9b364cbec532244b62b47f77",
        "tree": "f085/qemu-11.1.4",
        "control": {"cp": "ctl_cp_sys_ev_notify abs 1e396c"},
        "machine_barrier": "optional",
    },
}

#: Deprecated caller input (P-004 R2): ``A6700_REBIND_*`` and ``LEGACY_RUNG_QEMU`` in the caller's environment
#: are still read into the run spec (``rebind``, shown in the dry run and the run header; the snapshot tools
#: still verify the pair identity against them) and reported as deprecated.
REBIND_PREFIX = "A6700_REBIND_"
MANAGED_ENV = ("QBIN", "A6700_PY", "A6700_PAIR_ROOT", "A6700_EMMC", "A6700_RUNS", "RUNPFX", "GATES",
               "A6700_GATE_PLUGIN", "CP_GATES", "AP_GATES")
#: Caller variables of the former launcher contract, still read into the run spec for one release
#: (deprecated, P-004 R2); empty values are flagged (F-061).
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
    #: F-088: rootfs module of a rel gate (``mod=NAME``); checked by this tool, stripped for the plugin
    module: Optional[str] = None


@dataclass
class GateFile:
    path: str
    sha256: str
    gates: List[Gate]
    warnings: List[str]
    #: set when this tool generated the file (control gate added): the caller's file and the text to write
    source_path: Optional[str] = None
    source_sha256: Optional[str] = None
    text: Optional[str] = None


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
        errs.append(f"gate {name}: kind must be 'abs' or 'rel', got {kind!r}; the line syntax is "
                    f"NAME abs ADDR [max=N] or NAME rel MODULE_ADDR [max=N] "
                    f"(one gate per line, '#' comments; a bare 'ADDR name' line is not valid)")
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
        elif key == "mod":
            if kind != "rel":
                errs.append(f"gate {name}: mod= names the module of a rel gate (abs gates have none)")
            elif not re.fullmatch(r"[A-Za-z0-9_.+/-]+", value) or ".." in value:
                errs.append(f"gate {name}: mod={value!r} is not a rootfs file name or path")
            gate.module = value
        else:
            errs.append(f"gate {name}: unknown option {tok!r} (stop=, tkey, skip=, after=, max=, regs=, "
                        "deref=, deref2=, mod=)")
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
                                         "last_icount": None, "deref": None, "deref2": None,
                                         "regs_lines": 0})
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
        elif tag == "REGS":
            entry["regs_lines"] += 1           # F-072: per-hit lines stop at the gate's max=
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


#: P-003b machine barrier logs (``--machine-barrier``): one ``<epoch> <vclock_ns> <icount>`` row per
#: boundary, written by the machines; the samples file then grows only at held boundaries.
BARRIER_LOGS = ("barrier-ap.log", "barrier-cp.log")


def _last_log_epoch(path: Path) -> Optional[int]:
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - 4096))
            lines = fh.read().decode("ascii", errors="replace").split("\n")[:-1]
    except OSError:
        return None
    for line in reversed(lines):
        parts = line.split()
        if len(parts) == 3 and parts[0].isdigit():
            return int(parts[0])
    return None


def read_progress(run_dir: Path) -> Optional[int]:
    """Epoch progress of a live run: the samples file, or with the machine barrier the newer of it
    and the barrier logs (rows of skipped boundaries reach the samples only at the next hold)."""
    run_dir = Path(run_dir)
    found = [e for e in [read_epoch(run_dir / TIMEBASE)] +
             [_last_log_epoch(run_dir / n) for n in BARRIER_LOGS] if e is not None]
    return max(found) if found else None


def harness_verdict_block(run_dir: Path) -> dict:
    """F-116: the harness verdict, its exit code and any harness refusal from ``harness.json`` (empty when
    there is no receipt), so ``gate.json`` cannot read as a clean run when the harness refused it."""
    try:
        receipt = json.loads((Path(run_dir) / "harness.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    rv = receipt.get("run_verdict") or {}
    refusals = [f[len("harness refusal: "):] for f in receipt.get("failures") or []
                if isinstance(f, str) and f.startswith("harness refusal: ")]
    failures = [f for f in receipt.get("failures") or [] if isinstance(f, str)]
    return {"harness_verdict": rv.get("name"), "harness_exit_code": rv.get("exit_code"),
            "harness_reason": rv.get("reason"), "harness_refusal": refusals,
            # F-160: ``run_verdict`` is the guest outcome; the receipt ``verdict`` (pass/fail) is the
            # harness's own checks (time base, link, content).  A run can be both reached and fail.
            "harness_receipt_verdict": receipt.get("verdict"), "harness_failure_count": len(failures),
            "harness_failures": failures[:3]}


COUNTERS_RE = re.compile(r"a6700-cp-counters: (.*)")
COUNTERS_TAIL = 1 << 18


def doorbell_counters(run_dir: Path) -> dict:
    """F-149: the exact doorbell counters the AP machine prints once at exit (emulators commit
    "F-149"), from the tail of ``ap/model.log``; ``{}`` when the run predates the line or was
    killed before a clean exit. The throttled ``bell pulse`` / ``raised`` log lines are not counts."""
    path = Path(run_dir) / "ap" / "model.log"
    try:
        with path.open("rb") as handle:
            handle.seek(0, 2)
            handle.seek(max(0, handle.tell() - COUNTERS_TAIL))
            tail = handle.read().decode("utf-8", errors="replace")
    except OSError:
        return {}
    found = COUNTERS_RE.findall(tail)
    if not found:
        return {}
    pairs = re.findall(r"([a-z_]+) (\d+)", found[-1].split("(")[0])
    return {"doorbell_counters": {k: int(v) for k, v in pairs}}


def harness_extract(run_dir: Path) -> dict:
    """``layout_rebind`` (the rung identity accepted through ``layout-rebind.json``, None = exact
    identity) and the machine-barrier counters from the run's ``harness.json``."""
    try:
        receipt = json.loads((Path(run_dir) / "harness.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {"layout_rebind": receipt.get("layout_rebind"),
           "machine_barrier_stats": (receipt.get("timebase") or {}).get("machine_barrier"),
           "layout_sidecar": receipt.get("layout_sidecar")}
    hv = harness_verdict_block(run_dir)
    out.update({k: hv.get(k) for k in ("harness_verdict", "harness_exit_code", "harness_receipt_verdict",
                                       "harness_failure_count", "harness_failures")})
    return out


def probe_block(run_dir: Path) -> dict:
    """Rec 4: the probe stamp and poke receipt of a probe run (empty for any other run); also copies the
    marker into the run directory."""
    run_dir = Path(run_dir)
    rec = probe_poke.receipt(run_dir, run_dir,
                             lambda side, ic, total: epoch_index(run_dir, side, total)(ic))
    if rec is None:
        return {}
    probe_poke.mark_run_dir(run_dir, run_dir.with_name(run_dir.name + ".PROBE"))
    return {"probe": True, "probe_stamp": rec["stamp"], "probe_receipt": rec}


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
                         "last_deref": deref, "logged": entry["regs_lines"]})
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
                         "on this path (F-005: a mid-instruction or loop-head address can miss; a loop-head "
                         "gate sees only the iterations that run, so gate each record at a fixed offset).")
        for r in data["rows"]:
            # F-072: the per-hit REGS lines stop at max=, while the hit count covers every hit
            if r.get("logged") and r["logged"] < r["hits"]:
                warns.append(f"WARN {comp}: {r['label']}: logged {r['logged']} of {r['hits']} hits (per-hit "
                             "lines capped by max=; --values sees only the logged hits)")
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
    # F-116: the launcher can exit 0 while the harness refused or failed; its receipt is authoritative.
    hv = harness_verdict_block(run_dir)
    if hv.get("harness_refusal"):
        return {"outcome": "refused", "refusal": hv["harness_refusal"],
                "reason": f"harness refused the run (harness verdict {hv.get('harness_verdict')}, "
                          f"exit {hv.get('harness_exit_code')})"}
    if hv.get("harness_verdict") in ("error", "refused"):     # guest outcomes (idle, budget, fault) stay below
        return {"outcome": "crashed", "refusal": [],
                "reason": f"harness verdict {hv.get('harness_verdict')} (exit {hv.get('harness_exit_code')}): "
                          + str(hv.get("harness_reason") or "")[:400]}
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


def check_plugin_pin(plugin: Path, preset: dict, environ: dict) -> None:
    """F-127: the preset's gate plugin is pinned by SHA-256 (the AP snapshot layer accepts a rebuilt log-only
    plugin only together with a rebound binary, so the build itself must stay fixed). An explicit
    ``A6700_GATE_PLUGIN`` is the caller's choice and is not checked here."""
    pin = preset.get("plugin_sha256")
    if not pin or environ.get("A6700_GATE_PLUGIN"):
        return
    got = hashlib.sha256(Path(plugin).read_bytes()).hexdigest()
    if got != pin:
        raise GateRunError(f"gate plugin {plugin} has sha256 {got[:16]}.., the preset pins {pin[:16]}..; restore "
                           "the pinned build or set A6700_GATE_PLUGIN to choose another one explicitly")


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
    # Store first (A6700_PAIR_ROOT, else <store>/cosim when it exists); the checkout's directory only as the
    # last resort, and writing rungs there is refused on a Windows drive (project_paths.check_rung_write_root).
    pair_root = project_paths.a6700_pair_root(ROOT, environ)
    if pair_root == ROOT / project_paths.A6700_REPO_RUNG_REL:
        pair_root = Path(os.path.expanduser(DEFAULT_PAIR_ROOT))
    if not pair_root.is_dir():
        raise GateRunError(f"pair rung root not found: {pair_root} (set A6700_PAIR_ROOT to the rung store)")
    emmc = Path(os.path.expanduser(environ.get("A6700_EMMC") or DEFAULT_EMMC))
    if not emmc.is_file():
        raise GateRunError(f"eMMC base image not found: {emmc} (set A6700_EMMC to emmc-full.img)")
    runs = Path(os.path.expanduser(environ.get("A6700_RUNS") or "~/a6700-runs"))
    venv = environ.get("A6400_VENV") or host_config(ROOT, environ).get("venv", "")
    return {"qbin": qbin, "plugin": plugin, "pair_root": pair_root, "emmc": emmc, "runs": runs,
            "python": Path(repo_python(ROOT, venv=venv))}


#: A string only a QEMU built from emulators 60d1eab or later carries (a6700_timebase.BARRIER_PROPS).
BARRIER_MARKER = b"timebase-barrier-stats"


def qbin_has_barrier(path: Path) -> bool:
    """F-094: whether a QEMU binary carries the timebase-barrier properties ``--machine-barrier`` needs
    (static scan for the property name; the pair-resume check asks the same over QMP)."""
    try:
        with open(path, "rb") as fh:
            tail = b""
            while True:
                chunk = fh.read(1 << 22)
                if not chunk:
                    return False
                if BARRIER_MARKER in tail + chunk:
                    return True
                tail = chunk[-len(BARRIER_MARKER):]
    except OSError:
        return False


def preset_qbin(preset: dict, environ: dict) -> Path:
    """The binary a preset names (below ``A6700_QEMU_BUILD``), whatever ``QBIN``/``--qbin`` say."""
    build = os.path.expanduser(environ.get("A6700_QEMU_BUILD")
                               or host_config(ROOT, environ).get("a6700_qemu_build") or DEFAULT_QEMU_BUILD)
    return Path(build) / preset["qemu"]


_SHA_CACHE: Dict[str, str] = {}


def file_sha256(path: Path) -> Optional[str]:
    key = str(path)
    if key not in _SHA_CACHE:
        try:
            h = hashlib.sha256()
            with open(path, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            _SHA_CACHE[key] = h.hexdigest()
        except OSError:
            return None
    return _SHA_CACHE[key]


LIKE_EMMC_KEY = "_like_emmc"


def like_defaults(run: Path) -> dict:
    """F-090 ``--like RUN``: binary, preset and machine options of an earlier run (its ``.gate.json``,
    else its ``.env`` for the binary).  Returns argparse defaults; flags given on the command line win."""
    run = Path(run)
    gate_json = run.with_name(run.name + ".gate.json")
    out: dict = {}
    if gate_json.is_file():
        try:
            rec = json.loads(gate_json.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise GateRunError(f"--like {run}: {gate_json} is not JSON: {exc}") from None
        if rec.get("qbin"):
            out["qbin"] = rec["qbin"]
        if rec.get("preset"):
            out["preset"] = rec["preset"]
        if rec.get("machine_barrier"):
            out["machine_barrier"] = True
        check = rec.get("machine_opt_check") or {}
        for side in ("cp", "ap"):
            opts = (check.get(side) or {}).get("requested") or []
            if opts:
                out[f"{side}_opt"] = list(opts)
        return out
    spec_json = run.with_name(run.name + runspec.SPEC_SUFFIX)
    if spec_json.is_file():
        try:
            spec_rec = json.loads(spec_json.read_text(encoding="utf-8"))
            out["qbin"] = spec_rec["qbin"]
        except (ValueError, KeyError) as exc:
            raise GateRunError(f"--like {run}: {spec_json} is not a run spec: {exc}") from None
        # F-169: no .gate.json means no recorded eMMC; the run spec pins the one the run used.
        if isinstance(spec_rec.get("emmc"), str) and spec_rec["emmc"]:
            out[LIKE_EMMC_KEY] = spec_rec["emmc"]
        return out
    env = run.with_name(run.name + ".env")
    if env.is_file():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith("QBIN="):
                out["qbin"] = line[5:].strip("'\"")
        if out:
            return out
    raise GateRunError(f"--like {run}: neither {gate_json.name} nor {env.name} found beside it")


@dataclass
class Plan:
    argv: List[str]
    cwd: str
    env: Dict[str, str]
    run_spec: dict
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
    rebind: Dict[str, str] = field(default_factory=dict)   # the spec's explicit rebind as env-style keys
    cp_opts: List[str] = field(default_factory=list)
    ap_opts: List[str] = field(default_factory=list)
    control: Optional[str] = None             # F-041 positive control label (None: no control)
    until: List[str] = field(default_factory=list)   # P-003 early stop: labels that must hit
    stop_file: Optional[Path] = None          # the harness --stop-request file
    pair_root: Path = Path(".")               # the rung store of the run spec
    spec_file: Optional[Path] = None          # the run spec file the launcher and harness read (P-004 R2)
    spec: Optional[dict] = None               # --spec (run request) path and sha256
    probe: Optional["probe_poke.ProbeSetup"] = None   # Rec 4 --probe-poke (fenced what-if fork)


def build_plan(args, environ: Optional[dict] = None) -> Plan:
    environ = dict(os.environ if environ is None else environ)
    caller_environ = dict(environ)
    if args.preset not in PRESETS:
        raise GateRunError(f"unknown preset {args.preset!r}; known: {', '.join(sorted(PRESETS))}")
    preset = PRESETS[args.preset]
    if not re.fullmatch(r"[A-Za-z0-9_.\-]+", args.name or ""):
        raise GateRunError("--name: letters, digits and _ . - only")
    if not re.fullmatch(r"[A-Za-z0-9_.\-]+", args.prefix or ""):
        raise GateRunError("--prefix: letters, digits and _ . - only")
    if args.epoch <= 0 or args.budget <= 0:
        raise GateRunError("--epoch and --budget must be positive")
    paths = resolve_paths(environ, preset, getattr(args, "qbin", None))
    pq = preset_qbin(preset, environ)
    if getattr(args, "machine_barrier", False) and not qbin_has_barrier(paths["qbin"]):
        good = [c for c in (pq,) if c.resolve() != paths["qbin"].resolve() and qbin_has_barrier(c)]
        raise GateRunError(
            f"--machine-barrier: QEMU binary {paths['qbin']} has no timebase-barrier properties (it predates "
            "emulators 60d1eab; F-094)" + (f"; use --qbin {good[0]} (the preset {args.preset} binary has them)"
                                           if good else "; rebuild QEMU from emulators 60d1eab or later"))
    if paths["qbin"].resolve() != pq.resolve():
        qsha, psha = file_sha256(paths["qbin"]), file_sha256(pq)
        if qsha != psha:
            notes_qbin = [f"WARNING (F-090): binary {paths['qbin']} (sha256 {(qsha or '?')[:16]}) is not the "
                          f"preset {args.preset} binary {pq} (sha256 {(psha or 'missing')[:16]})"]
        else:
            notes_qbin = []
    else:
        notes_qbin = []
    cold = getattr(args, "cold", None)
    if cold is not None:
        if args.rung:
            raise GateRunError("--cold starts without a rung: drop --rung (a cold boot loads no pair)")
        if not str(cold).strip():
            raise GateRunError("--cold needs a non-empty REASON (it is recorded in the harness receipt)")
        manifest = None
    else:
        manifest = paths["pair_root"] / args.rung / "pair.manifest.json"
    if manifest is not None and not manifest.is_file():
        raise GateRunError(f"pair rung {args.rung!r} not found: no {manifest}; set A6700_PAIR_ROOT to the rung "
                           "store (A6700_SESSION_SETUP 3.2), or create it with --save-tag on a non-probe run")
    gate_files: Dict[str, GateFile] = {}
    # F-100: either side may be given alone; the other side then runs without the gate plugin.
    if args.gates_cp:
        gate_files["cp"] = load_gate_file(Path(args.gates_cp), "CP")
    if args.gates_ap:
        gate_files["ap"] = load_gate_file(Path(args.gates_ap), "AP")
    if gate_files:
        if not paths["plugin"].is_file():
            raise GateRunError(f"gate plugin not found: {paths['plugin']} (set A6700_GATE_PLUGIN)")
        check_plugin_pin(paths["plugin"], preset, environ)
    name, notes = normalize_name(args.prefix, args.name)
    notes = notes_qbin + notes
    run_dir = paths["runs"] / f"{args.prefix}-{name}"
    stem = paths["runs"] / f"{args.prefix}-{name}"
    stop_file = stem.with_name(stem.name + ".stop")
    spec_file = stem.with_name(stem.name + runspec.SPEC_SUFFIX)
    # Rec 4: probe fences (probe-* name, no saves, probe plugin only through --probe-poke).
    try:
        probe_poke.check_fences(run_dir_name=run_dir.name, name=args.name, save_args=save_args(args),
                                probe=bool(getattr(args, "probe_poke", None)),
                                extra_env={k: environ.get(k, "") for k in ("CP_MORE", "AP_MORE")})
        probe = probe_poke.setup(Path(args.probe_poke), gate_files, gate_plugin=paths["plugin"],
                                 environ=environ, stem=stem, qbin=paths["qbin"],
                                 preset_tree=preset.get("tree")) if getattr(args, "probe_poke", None) else None
    except probe_poke.ProbeError as exc:
        raise GateRunError(str(exc)) from None
    probe_files = ([probe.marker, *probe.files.values(), *probe.logs.values()] if probe else [])
    for leftover in (*probe_files, run_dir, run_dir.with_name(run_dir.name + ".pids"),
                     run_dir.with_name(run_dir.name + ".out"), stop_file, spec_file,
                     stem.with_name(stem.name + ".cp_gates.txt"), stem.with_name(stem.name + ".ap_gates.txt")):
        if leftover.exists():
            raise GateRunError(f"run name already used: {leftover} exists (pick another --name)")
    notes += check_modules(gate_files, stem, environ, paths["plugin"] if gate_files else None)
    control: Optional[str] = None
    if gate_files and not getattr(args, "no_control", False):
        control, note = add_control(gate_files, preset, stem.with_name(stem.name + ".cp_gates.txt"))
        if note:
            notes.append(note)
    until = until_labels(getattr(args, "until_hit", None), getattr(args, "until_control", None),
                         control, gate_files)
    given = list(getattr(args, "cp_opt", None) or [])
    given_names = {o.split("=", 1)[0] for o in given}
    cp_opts = check_opts([o for o in preset.get("cp_opts", []) if o.split("=", 1)[0] not in given_names] + given,
                         "--cp-opt")
    ap_opts = check_opts(getattr(args, "ap_opt", None) or [], "--ap-opt")
    sd_env, sd_add, sd_cp_add, sd_notes = sd_card_inputs(getattr(args, "sd_card", None), ap_opts)
    if sd_add:
        ap_opts = ap_opts + check_opts(sd_add, "--sd-card")
    cp_have = {o.split("=", 1)[0] for o in cp_opts}
    sd_cp_new = [o for o in sd_cp_add if o.split("=", 1)[0] not in cp_have]
    if sd_cp_new:
        cp_opts = cp_opts + check_opts(sd_cp_new, "--sd-card")
    environ.update(sd_env)
    notes += sd_notes
    opt_env, opt_notes = machine_opt_env(environ, cp_opts, ap_opts,
                                         recorded=_recorded_identity(manifest) if manifest else None)
    notes += opt_notes
    environ.update(opt_env)
    qa_env, qa_notes = qemu_arg_env(environ, list(getattr(args, "qemu_arg", None) or []))
    environ.update(qa_env)
    notes += qa_notes
    pl_env, pl_notes = preload_env(environ, list(preset.get("cp_preloads") or []))
    environ.update(pl_env)
    notes += pl_notes
    # F-224: refuse impossible machine-option sets now, not as an exit-40 startup refusal after a launch.
    pre = machine_opt_preflight(cp_opts, ap_opts, paths.get("qbin"),
                                {o.split("=", 1)[0]: "--sd-card" for o in sd_cp_new + list(sd_add or [])})
    if pre:
        raise GateRunError("machine options would be refused at QEMU startup (F-224): " + "; ".join(pre))
    rung_dir = paths["pair_root"] / args.rung if manifest else None
    try:
        dropped = list(json.loads((rung_dir / "layout-rebind.json").read_text(encoding="utf-8"))
                       .get("dropped_cp_args") or []) if rung_dir else []
    except (OSError, ValueError, AttributeError):
        dropped = []
    problems = (rung_preflight(_recorded_identity(manifest), environ.get("CP_MORE", ""), paths["emmc"], dropped)
                if manifest else [])
    if problems:
        raise GateRunError(f"rung {args.rung!r} would refuse to load (F-162): " + "; ".join(problems))
    # Rec 1 / F-107: the log-only window_trace plugin (--trace, --watch, --trace-insn/--window)
    from tools.research import a6700_trace
    try:
        trace_env, trace_notes = a6700_trace.gate_run_env(args, run_dir, environ)
    except a6700_trace.TraceError as exc:
        raise GateRunError(str(exc)) from None
    send_env, send_notes = add_send_entries({**environ, **trace_env}, list(getattr(args, "send", None) or []))
    trace_env = {k: v for k, v in send_env.items() if environ.get(k) != v}
    environ.update(trace_env)
    notes += trace_notes + send_notes
    if probe:
        for side in probe.files:
            key = f"{side.upper()}_MORE"
            toks = probe_poke.runner_tokens(probe, side, run_dir.name)
            environ[key] = f"{environ[key]} {toks}" if (environ.get(key) or "").strip() else toks
    # P-004 R2: the launcher and the harness read their configuration from the run spec file; none of the
    # variables of the former contract is inherited from the caller's environment (child_env drops them).
    spec_file = stem.with_name(stem.name + runspec.SPEC_SUFFIX)
    backup_path, backup_notes = select_backup(args, preset, caller_environ)
    notes += backup_notes
    run_spec, spec_notes = build_run_spec(args, environ, paths, gate_files, caller_environ, backup_path)
    notes += spec_notes
    rebind = {name_: v for name_, v in runspec.process_env(run_spec).items() if name_.startswith(REBIND_PREFIX)}
    env = {k: v for k, v in environ.items()
           if not (k.startswith(REBIND_PREFIX) or k in MANAGED_ENV or k in RUN_ENV
                   or k in ("LEGACY_RUNG_QEMU", runspec.STRICT_ENV))}
    argv = [str(paths["python"]), "-m", "tools.research.a6700_runspec", "launch", str(spec_file), name,
            str(args.budget), *(["--cold", str(cold)] if cold is not None else ["--load-pair", args.rung]),
            "--stop-at-epoch", str(args.epoch)]
    if until:
        argv += ["--stop-request", str(stop_file)]
    if getattr(args, "machine_barrier", False):
        if getattr(args, "save_tag", None):
            raise GateRunError("--machine-barrier with --save-tag is refused (a save boundary would not hold)")
        argv += ["--machine-barrier"]
    argv += save_args(args)
    return Plan(argv=argv, cwd=str(ROOT), env=env, run_spec=run_spec, run_dir=run_dir, runs=paths["runs"],
                name=name, prefix=args.prefix, rung=args.rung, preset=args.preset, epoch=args.epoch,
                budget=args.budget, gate_files=gate_files, qbin=paths["qbin"], notes=notes, rebind=rebind,
                cp_opts=cp_opts, ap_opts=ap_opts, control=control, until=until,
                stop_file=stop_file if until else None, spec_file=spec_file, pair_root=paths["pair_root"],
                spec=getattr(args, "spec_info", None), probe=probe)


def _decision_text(plan: "Plan") -> List[str]:
    if plan.rung is None:
        return ["start: cold boot (no rung loaded; the harness records the --cold reason)"]
    return runspec.decision_lines(runspec.load_decision(plan.pair_root / plan.rung, plan.qbin, plan.run_spec))


DEPRECATED_CALLER_ENV = ("CP_MORE", "AP_MORE", "AP_STANDINS", "LEGACY_RUNG_QEMU", "CP_BACKUP", "NOR_IMAGE",
                         "IDT_PRELOAD")


def select_backup(args, preset: dict, caller: dict) -> Tuple[Optional[str], List[str]]:
    """The CP Backup input of the run (owner decision 2026-12-10, F-197). Order: the deprecated ``CP_BACKUP``
    variable (kept for one release, run spec default then applies its value), ``--cp-backup NAME|FILE``,
    the preset's ``cp_backup``, the default ``ms-lg``. A pinned name is verified against its SHA-256 (the file
    must exist and match); a file path is recorded as given. Old rungs saved with ``6cB`` are refused with
    the default, by name, unless ``--cp-backup 6cB`` is given."""
    notes: List[str] = []
    if caller.get("CP_BACKUP"):
        return None, notes          # deprecated caller input; build_run_spec reports it
    want = getattr(args, "cp_backup", None) or preset.get("cp_backup") or runspec.DEFAULT_BACKUP
    try:
        if want in runspec.BACKUPS:
            path = str(runspec.check_backup_name(want, ROOT, require=False))
            label = want
        else:
            path = str(Path(os.path.expanduser(want)))
            label, sha = runspec.backup_identity(path)
            if sha is None:
                raise GateRunError(f"--cp-backup {want!r}: not a pinned name ({', '.join(runspec.BACKUPS)}) "
                                   "and not an existing file")
    except runspec.SpecError as exc:
        raise GateRunError(str(exc)) from None
    rung = getattr(args, "rung", None) or ""
    if label != "6cB" and rung.startswith(runspec.OLD_BACKUP_RUNG_PREFIXES):
        raise GateRunError(
            f"rung {rung!r} was saved with the CP Backup 6cB (the mode-sequencer table is built from the Backup "
            f"at about epoch 5316, before every rung), but this run uses {label!r}: use `--cp-backup 6cB` to load it as history, or the current lineage "
            "(`--preset e9772-head --rung e9772c-e36004`)")
    if label != "ms" and rung.startswith(runspec.MS_BACKUP_RUNG_PREFIXES):
        raise GateRunError(
            f"rung {rung!r} was saved with the CP Backup ms, but this run uses {label!r} (ms-lg is the default "
            "since E9772; the Backup is read at boot, before every rung): use `--cp-backup ms` or its preset "
            "(`e9768k-head`, `e9771-head`), or the current lineage (`--preset e9772-head --rung e9772c-e36004`)")
    return path, notes


def build_run_spec(args, environ: dict, paths: dict, gate_files: Dict[str, "GateFile"],
                   caller: Optional[dict] = None, backup: Optional[str] = None) -> Tuple[dict, List[str]]:
    """The effective run spec (P-004 R2) from the plan's resolved paths, gate files, the machine-option
    variables ``machine_opt_env`` produced and the caller's deprecated environment declarations
    (``caller`` = the environment as the caller gave it, before ``--cp-opt``/``--ap-opt`` merged into it)."""
    notes: List[str] = []
    caller = environ if caller is None else caller
    stale = sorted(k for k in DEPRECATED_CALLER_ENV if caller.get(k)) + sorted(
        k for k in caller if k.startswith(REBIND_PREFIX) and caller.get(k))
    if stale:
        notes.append(f"DEPRECATED caller environment {stale}: still read into the run spec for one release; use "
                     "--cp-opt/--ap-opt/--spec (options) and the rung's layout-rebind.json (rebind) instead")
    for key in (*RUN_ENV, *(k for k in caller if k.startswith(REBIND_PREFIX))):
        if key in caller and not str(caller[key]).strip():
            notes.append(f"WARNING: {key} is set but empty in the caller environment (F-061: a shell expansion "
                         "error empties it); the run spec holds an empty value")
    sha = (environ.get("A6700_REBIND_QEMU") or environ.get("LEGACY_RUNG_QEMU") or "").strip().lower() or None
    rebind = {"qemu_sha256": sha, "dropped_ap_opts": [], "dropped_cp_args": [],
              "added_cp_args": runspec._words(environ.get("A6700_REBIND_CP_ARGS")),
              "added_ap_opts": runspec._csv(environ.get("A6700_REBIND_AP_OPTS"))}
    if "A6700_REBIND_DROPPED_OPTS" in environ or "A6700_REBIND_DROPPED_CP_ARGS" in environ:
        rebind["dropped_ap_opts"] = runspec._csv(environ.get("A6700_REBIND_DROPPED_OPTS"))
        rebind["dropped_cp_args"] = runspec._words(environ.get("A6700_REBIND_DROPPED_CP_ARGS"))
    elif environ.get("LEGACY_RUNG_QEMU") and getattr(args, "cold", None) is None:
        try:
            rebind["dropped_ap_opts"], rebind["dropped_cp_args"], note = runspec.recorded_dropped(
                dict(environ, A6700_PAIR_ROOT=str(paths["pair_root"])), args.rung, sha)
        except runspec.SpecError as exc:
            raise GateRunError(str(exc)) from None
        notes.append(note)
    gates = {"plugin": str(paths["plugin"]) if gate_files else None,
             "cp": gate_files["cp"].path if "cp" in gate_files else None,
             "ap": gate_files["ap"].path if "ap" in gate_files else None}
    try:
        spec = runspec.new_spec(
            qbin=paths["qbin"], python=paths["python"], runs=paths["runs"], prefix=args.prefix,
            pair_root=paths["pair_root"], emmc=paths["emmc"],
            inputs={"cp_backup": environ.get("CP_BACKUP") or backup, "nor_image": environ.get("NOR_IMAGE"),
                    "idt_preload": environ.get("IDT_PRELOAD")},
            gates=gates, cp_more=environ.get("CP_MORE") or "", ap_more=environ.get("AP_MORE") or "",
            ap_standins=environ.get("AP_STANDINS") or "", rebind=rebind,
            strict_identity=bool(getattr(args, "strict_identity", False)) or os.environ.get(
                runspec.STRICT_ENV) == "1", repo=ROOT)
    except runspec.SpecError as exc:
        raise GateRunError(str(exc)) from None
    return spec, notes


def save_args(args) -> List[str]:
    """F-067: rolling pair saves -> the harness flags (--pair-save, --snapshot-at-epoch, --pair-save-every,
    --pair-keep).  The save flags go together; ``--save-keep`` is required with ``--save-every`` because the
    harness default (2) silently drops older rungs."""
    tag, start = getattr(args, "save_tag", None), getattr(args, "save_from", None)
    every, keep = getattr(args, "save_every", None), getattr(args, "save_keep", None)
    if tag is None:
        if any(v is not None for v in (start, every, keep)):
            raise GateRunError("--save-from/--save-every/--save-keep need --save-tag")
        return []
    if not NAME_RE.fullmatch(tag):
        raise GateRunError("--save-tag: letters, digits and _ . - only")
    if start is None:
        raise GateRunError("--save-tag needs --save-from EPOCH (after the loaded rung)")
    if start >= args.epoch:
        raise GateRunError(f"--save-from {start} must lie before --epoch {args.epoch}")
    out = ["--pair-save", tag, "--snapshot-at-epoch", str(start)]
    if every is not None:
        if every <= 0:
            raise GateRunError("--save-every must be positive")
        if keep is None:
            raise GateRunError("--save-every needs --save-keep K (the harness default keeps only 2 rungs)")
        out += ["--pair-save-every", str(every)]
    if keep is not None:
        if keep <= 0:
            raise GateRunError("--save-keep must be positive")
        out += ["--pair-keep", str(keep)]
    return out


# --- module check of rel gates (F-088) ------------------------------------------------------------------

MOD_TOKEN = re.compile(r"(?<=\s)mod=\S+")


def module_file(rootfs: Path, name: str) -> Path:
    """A rootfs file by path (``lib/x.so``) or by unique basename."""
    if "/" in name:
        p = rootfs / name
        if not p.is_file():
            raise GateRunError(f"mod={name}: {p} not found in the rootfs")
        return p
    hits = sorted(p for p in rootfs.rglob(name) if p.is_file())
    if len(hits) != 1:
        raise GateRunError(f"mod={name}: {len(hits)} rootfs files have that name"
                           + (f" ({', '.join(str(h.relative_to(rootfs)) for h in hits[:4])}); give the path"
                              if hits else ""))
    return hits[0]


MOD_KEY_MARKER = b"a6700-pc-gate-mod-key-v1"


def plugin_knows_mod(plugin: Optional[Path]) -> bool:
    """A pc_gate_trace build that logs ``mod=`` (emulators pc_gate_trace.c ``mod_key_marker``)."""
    try:
        return plugin is not None and MOD_KEY_MARKER in Path(plugin).read_bytes()
    except OSError:
        return False


def check_modules(gate_files: Dict[str, GateFile], stem: Path, environ=None,
                  plugin: Optional[Path] = None) -> List[str]:
    """F-088: every rel gate with ``mod=NAME`` must have its signature at its ELF VA in that rootfs
    module. A plugin build that knows the key gets the file unchanged and prints ``mod=`` on the
    gate's HIT/GATE lines; an older build (rungs pin the build) gets ``<stem>.<side>_gates.txt``
    without the key (the summary keeps the caller's file and hash)."""
    notes: List[str] = []
    for side, gf in list(gate_files.items()):
        named = [g for g in gf.gates if g.module]
        if not named:
            continue
        from tools.research import a6700_trace
        try:
            rootfs = a6700_trace.rootfs_dir(environ)
        except a6700_trace.TraceError as exc:
            raise GateRunError(f"mod= on {side.upper()} gates: {exc}") from None
        for g in named:
            path = module_file(rootfs, g.module)
            data = path.read_bytes()
            loads = a6700_trace.elf_loads(data)
            if not loads:
                raise GateRunError(f"gate {g.name}: mod={g.module} ({path.name}) is not an ELF file")
            sig = bytes.fromhex(g.sig or "")
            got = b""
            for va, off, fsz, _msz, _fl in loads:
                if va <= g.va < va + fsz:
                    got = data[off + g.va - va: off + g.va - va + len(sig)]
                    break
            if got != sig:
                raise GateRunError(f"gate {g.name}: the signature is not at ELF VA 0x{g.va:x} of mod={g.module} "
                                   f"({path.relative_to(rootfs)}: {got.hex() or 'outside every PT_LOAD'})")
        if plugin_knows_mod(plugin):
            notes.append(f"mod=: {len(named)} {side.upper()} rel gates checked against the rootfs; the plugin "
                         "logs mod= on their lines")
            continue
        text = Path(gf.path).read_text(encoding="utf-8", errors="replace")
        lines = []
        for line in text.splitlines():
            code, hash_, comment = line.partition("#")
            lines.append(MOD_TOKEN.sub("", code).rstrip() + (" " + hash_ + comment if hash_ else ""))
        text = "\n".join(lines) + "\n"
        out_path = stem.with_name(f"{stem.name}.{side}_gates.txt")
        gates, errs, warns = validate_gate_text(text, str(out_path))
        if errs:
            raise GateRunError(f"{side.upper()} gate file without mod= rejected:\n  " + "\n  ".join(errs))
        for g, src in zip(gates, gf.gates):
            g.module = src.module
        gate_files[side] = GateFile(path=str(out_path), sha256=hashlib.sha256(text.encode()).hexdigest(),
                                    gates=gates, warnings=gf.warnings, source_path=gf.source_path or gf.path,
                                    source_sha256=gf.source_sha256 or gf.sha256, text=text)
        notes.append(f"mod=: {len(named)} {side.upper()} rel gates checked against the rootfs; plugin file {out_path}")
    return notes


# --- positive control (F-041) and early stop (P-003) ---------------------------------------------------

def add_control(gate_files: Dict[str, GateFile], preset: dict, out_path: Path) -> Tuple[Optional[str], str]:
    """Add the preset's control gate to the CP gate file. Returns (control label, notice).

    A gate file that already gates the control address keeps its own label as the control and is used
    unchanged; otherwise the CP gates go to ``out_path`` (written at launch) with the control line
    appended, and the summary keeps the caller's file path and hash."""
    line = (preset.get("control") or {}).get("cp")
    if not line or "cp" not in gate_files:
        return None, ""
    ctl, errs, _ = validate_gate_text(line, "control")
    if errs:
        raise GateRunError(f"preset control gate rejected: {errs}")
    ctl_gate = ctl[0]
    src = gate_files["cp"]
    for gate in src.gates:
        if gate.kind == "abs" and gate.va & ~1 == ctl_gate.va & ~1:
            return gate.name[:MAX_NAME], (f"control: CP gate {gate.name} already gates "
                                          f"0x{ctl_gate.va:x}; it is the positive control")
    if ctl_gate.name in {g.name for g in src.gates}:
        raise GateRunError(f"CP gate file uses the control label {ctl_gate.name} for another address")
    text = src.text if src.text is not None else Path(src.path).read_text(encoding="utf-8", errors="replace")
    text = (text if text.endswith("\n") or not text else text + "\n") + \
        "# a6700_gate_run positive control (F-041; --no-control leaves it out)\n" + line + "\n"
    gates, errs, warns = validate_gate_text(text, str(out_path))
    if errs:
        raise GateRunError("CP gate file with the control gate rejected:\n  " + "\n  ".join(errs))
    gate_files["cp"] = GateFile(path=str(out_path), sha256=hashlib.sha256(text.encode()).hexdigest(),
                                gates=gates, warnings=warns, source_path=src.source_path or src.path,
                                source_sha256=src.source_sha256 or src.sha256, text=text)
    return ctl_gate.name, f"control: CP gate {ctl_gate.name} added ({line}); CP gates file {out_path}"


def until_labels(until_hit, until_control: Optional[str], control: Optional[str],
                 gate_files: Dict[str, GateFile]) -> List[str]:
    """The labels ``--until-hit`` waits for: the listed ones plus the control (explicit or automatic)."""
    items: List[str] = []
    for chunk in ([until_hit] if isinstance(until_hit, str) else (until_hit or [])):
        items += [x.strip() for x in str(chunk).split(",") if x.strip()]
    if not items and not until_control:
        return []
    if not gate_files:
        raise GateRunError("--until-hit/--until-control need gate files")
    known = {g.name[:MAX_NAME] for gf in gate_files.values() for g in gf.gates}
    ctl = until_control or control
    if ctl is None:
        raise GateRunError("--until-hit needs a positive control: give --until-control LABEL "
                           "(--no-control removed the automatic one)")
    want = list(dict.fromkeys([x[:MAX_NAME] for x in items] + [ctl[:MAX_NAME]]))
    unknown = [x for x in want if x not in known]
    if unknown:
        raise GateRunError(f"--until-hit/--until-control label(s) {unknown} are not in the gate files")
    return want


HIT_NAME = re.compile(r"^HIT\b.*?\bname=(\S+)")


class HitWatcher:
    """Reads the live ``pc_gates.log`` of each component incrementally and records the first HIT of each
    wanted label (the plugin flushes every HIT line)."""

    def __init__(self, run_dir: Path, wanted: List[str]):
        self.run_dir = Path(run_dir)
        self.wanted = list(wanted)
        self.seen: Dict[str, dict] = {}
        self._pos: Dict[str, int] = {}
        self._rest: Dict[str, bytes] = {}

    def poll(self, epoch: Optional[int] = None) -> bool:
        """Read what was appended since the last call; True once every wanted label has hit."""
        for comp in COMPONENTS:
            path = self.run_dir / comp / GATE_LOG
            try:
                with open(path, "rb") as fh:
                    fh.seek(self._pos.get(comp, 0))
                    data = fh.read()
            except OSError:
                continue
            self._pos[comp] = self._pos.get(comp, 0) + len(data)
            data = self._rest.get(comp, b"") + data
            lines = data.split(b"\n")
            self._rest[comp] = lines.pop()
            for raw in lines:
                m = HIT_NAME.match(raw.decode("utf-8", "replace"))
                if m and m.group(1) in self.wanted and m.group(1) not in self.seen:
                    self.seen[m.group(1)] = {"component": comp, "epoch_seen": epoch,
                                             "wall_unix": round(time.time(), 3)}
        return self.done()

    def done(self) -> bool:
        return bool(self.wanted) and all(x in self.seen for x in self.wanted)

    def missing(self) -> List[str]:
        return [x for x in self.wanted if x not in self.seen]


def request_stop(stop_file: Path, watcher: "HitWatcher", control: Optional[str]) -> str:
    """Create the harness stop-request file (once); its text is the recorded reason."""
    reason = (f"until-hit: {', '.join(x for x in watcher.wanted if x != control) or '-'} hit"
              + (f"; control {control} hit" if control in watcher.wanted else ""))
    with open(stop_file, "x", encoding="utf-8") as fh:
        fh.write(reason + "\n")
    return reason


def control_warnings(summary: dict, control: Optional[str]) -> List[str]:
    """F-041: a control without hits makes every zero of the run worthless."""
    if not control:
        return []
    for comp, data in summary.get("components", {}).items():
        for row in data.get("rows", []):
            if row["label"] == control[:MAX_NAME]:
                if row["hits"] == 0:
                    return [f"WARN control {control} ({comp}) has zero hits: the gate path itself may be dead; "
                            "no zero-hit row of this run is evidence (F-041)"]
                return []
    return [f"WARN control {control} has no row in the gate logs (F-041)"]


# --- epoch rate (P-004 R1) and run status (F-002, F-025) ---------------------------------------------

BOUNDARY_LINE = re.compile(r"^\[(\d+(?:\.\d+)?)\] (?:epoch (\d+) boundary"
                           r"|pair resume: both machines at epoch (\d+)"
                           r"|.*co-sim ends at epoch (\d+))")


def harness_points(lines: Iterable[str]) -> List[Tuple[float, int]]:
    """(wall time, epoch) points from ``harness.log``: the resume, every logged boundary and the end."""
    pts: Dict[int, float] = {}
    for line in lines:
        m = BOUNDARY_LINE.match(line)
        if m:
            ep = int(next(g for g in m.groups()[1:] if g is not None))
            pts.setdefault(ep, float(m.group(1)))
    return sorted((t, e) for e, t in pts.items())


def epoch_rates(points: List[Tuple[float, int]], window: int = 1000) -> Optional[dict]:
    """Wall ms per epoch near the start, the middle and the end of the run, and overall."""
    pts = sorted(points, key=lambda p: p[1])
    if len(pts) < 2 or pts[-1][1] <= pts[0][1]:
        return None
    first, last = pts[0][1], pts[-1][1]
    span = last - first
    w = min(window, span)

    def seg(lo: int, hi: int) -> Optional[float]:
        a = min(pts, key=lambda p: (abs(p[1] - lo), p[1]))
        b = min(pts, key=lambda p: (abs(p[1] - hi), -p[1]))
        if b[1] <= a[1]:
            return None
        return round((b[0] - a[0]) * 1000.0 / (b[1] - a[1]), 3)

    mid = first + span // 2
    return {"start": seg(first, first + w), "middle": seg(mid - w // 2, mid + w // 2),
            "end": seg(last - w, last), "overall": seg(first, last), "first_epoch": first,
            "last_epoch": last, "wall_s": round(pts[-1][0] - pts[0][0], 3)}


def run_rates(run_dir: Path) -> Optional[dict]:
    log = Path(run_dir) / "harness.log"
    if not log.is_file():
        return None
    return epoch_rates(harness_points(log.read_text(encoding="utf-8", errors="replace").splitlines()))


def rate_text(rates: Optional[dict]) -> str:
    if not rates:
        return "epoch rate: not enough boundary lines in harness.log"
    def f(v):
        return "-" if v is None else f"{v:.2f}"
    return (f"epoch rate: start {f(rates['start'])}, middle {f(rates['middle'])}, end {f(rates['end'])} ms "
            f"per epoch (overall {f(rates['overall'])} ms, epochs {rates['first_epoch']}..{rates['last_epoch']}"
            f" in {rates['wall_s']:.1f} s)")


def classify_status(*, ended: Optional[dict], alive: bool, last_epoch: Optional[int], target: Optional[int],
                    progress_age: Optional[float], hung_after: float) -> str:
    """``reached`` / ``answered`` / ``running`` / ``hung`` / ``ended`` for ``--status``."""
    if ended is not None:
        outcome = ended.get("outcome")
        return outcome if outcome in ("reached", "answered") else "ended"
    if not alive:
        if last_epoch is not None and target is not None and last_epoch >= target:
            return "reached"
        return "ended"
    if progress_age is not None and progress_age > hung_after:
        return "hung"
    return "running"


def resolve_run(arg: str, environ: Optional[dict] = None) -> Path:
    """A run directory from a path, ``<prefix>-<name>`` or ``<name>`` (prefix ``gate``) under A6700_RUNS."""
    environ = os.environ if environ is None else environ
    path = Path(os.path.expanduser(arg))
    if path.is_dir() or path.with_name(path.name + ".gate.pids").exists():
        return path
    runs = Path(os.path.expanduser(environ.get("A6700_RUNS") or "~/a6700-runs"))
    for cand in (runs / arg, runs / f"gate-{arg}"):
        if cand.is_dir() or cand.with_name(cand.name + ".gate.pids").exists():
            return cand
    raise GateRunError(f"no run {arg!r} (looked for {path}, {runs / arg} and {runs / ('gate-' + arg)})")


def run_status(run_dir: Path, hung_after: float = 300.0) -> dict:
    """One-shot state of a run started by this tool (read-only)."""
    run_dir = Path(run_dir)
    gate_json = run_dir.with_name(run_dir.name + ".gate.json")
    ended = None
    if gate_json.is_file():
        try:
            ended = json.loads(gate_json.read_text(encoding="utf-8"))
        except ValueError:
            ended = None
    info: dict = {}
    pids = run_dir.with_name(run_dir.name + ".gate.pids")
    if pids.is_file():
        try:
            info = json.loads(pids.read_text(encoding="utf-8").splitlines()[0])
        except (ValueError, IndexError):
            info = {}
    tracked = {int(k): str(v) for k, v in (info.get("tracked") or {}).items()}
    if info.get("gate_run_pid") and info.get("gate_run_start"):
        tracked[int(info["gate_run_pid"])] = str(info["gate_run_start"])
    alive = any(_alive(p, st) for p, st in tracked.items())
    tb = run_dir / TIMEBASE
    last_epoch = read_progress(run_dir)
    newest = [p.stat().st_mtime for p in (tb, run_dir / "harness.log",
                                          *(run_dir / n for n in BARRIER_LOGS)) if p.is_file()]
    age = time.time() - max(newest) if newest else (time.time() - info["started_unix"]
                                                    if info.get("started_unix") else None)
    target = info.get("epoch")
    state = classify_status(ended=ended, alive=alive, last_epoch=last_epoch, target=target,
                            progress_age=age, hung_after=hung_after)
    rates = run_rates(run_dir)
    out = {"run": str(run_dir), "state": state, "last_epoch": last_epoch, "target_epoch": target,
           "progress_age_s": None if age is None else round(age, 1), "alive": alive, "rates": rates,
           "until": info.get("until") or []}
    if ended is not None:
        out["outcome"] = ended.get("outcome")
        out["reason"] = ended.get("reason")
    return out


def status_text(st: dict) -> str:
    name = Path(st["run"]).name
    if st["state"] == "running":
        r = st.get("rates") or {}
        rate = r.get("end")
        eta = ""
        if rate and st.get("target_epoch") and st.get("last_epoch") is not None:
            eta = f", about {max(0, st['target_epoch'] - st['last_epoch']) * rate / 1000:.0f} s to epoch " \
                  f"{st['target_epoch']}"
        until = f", waiting for {','.join(st['until'])}" if st.get("until") else ""
        return (f"{name}: running at epoch {st['last_epoch']} "
                f"({'-' if rate is None else f'{rate:.2f} ms per epoch'}{eta}{until})")
    if st["state"] == "hung":
        return f"{name}: hung (no progress for {st['progress_age_s']} s, last epoch {st['last_epoch']})"
    if "outcome" in st:
        return f"{name}: {st['state']} (outcome {st['outcome']}: {st.get('reason')})"
    return f"{name}: {st['state']} (no summary yet; last epoch {st['last_epoch']})"


#: F-102: default ``--wait-max``: below the 120 s limit of a foreground agent tool call.
WAIT_DEFAULT_S = 100.0

#: F-091: ``--wait`` prints one progress line this often (wall seconds).
WAIT_PROGRESS_S = 60.0


def wait_run(run_dir: Path, timeout_s: float, poll_s: float = 2.0, out=sys.stdout) -> int:
    """Block until the run's summary exists (or its processes are gone), then print the report."""
    end = time.monotonic() + timeout_s
    gate_json = Path(run_dir).with_name(Path(run_dir).name + ".gate.json")
    next_line = time.monotonic() + WAIT_PROGRESS_S
    while True:
        st = run_status(run_dir)
        if time.monotonic() >= next_line and st["state"] in ("running", "hung"):
            print(status_text(st), file=out, flush=True)   # F-091: one progress line per minute
            next_line = time.monotonic() + WAIT_PROGRESS_S
        if gate_json.is_file() and st.get("outcome"):
            summary = json.loads(gate_json.read_text(encoding="utf-8"))
            summary["summary_json"] = str(gate_json)
            print_report(summary, out=out)
            return EXIT_CODES.get(summary.get("outcome"), 1)
        if st["state"] in ("ended", "reached") and not st["alive"]:
            print(status_text(st), file=out)
            return 1
        if time.monotonic() >= end:
            print(f"wait returned after {timeout_s:g} s, run still going: {status_text(st)}\n"
                  f"re-poll: python -m tools.research.a6700_gate_run --wait {Path(run_dir).name} "
                  f"(or --status {Path(run_dir).name})", file=out)
            return EXIT_WAIT_TIMEOUT
        time.sleep(poll_s)


# --- typed run spec (P-004 R2) ------------------------------------------------------------------------

#: spec key -> argparse destination
SPEC_KEYS = {"rung": "rung", "preset": "preset", "qbin": "qbin", "epoch": "epoch", "name": "name",
             "prefix": "prefix", "budget": "budget", "cp_opts": "cp_opt", "ap_opts": "ap_opt",
             "until_hit": "until_hit", "until_control": "until_control", "hung_after": "hung_after",
             "max_wall": "max_wall", "control": "control", "gates_cp": "gates_cp", "gates_ap": "gates_ap",
             "machine_barrier": "machine_barrier", "strict_identity": "strict_identity",
             "cp_backup": "cp_backup"}


def load_spec(path: Path) -> Tuple[dict, dict]:
    """Read a TOML run spec. Returns (argparse defaults, {path, sha256}). Unknown keys are errors.

    ``gates`` may be a table ``{cp = "...", ap = "..."}``; ``until_hit`` a list or a comma string;
    ``control = false`` is ``--no-control``. Relative gate paths are relative to the spec file."""
    import tomllib
    path = Path(path)
    try:
        data = path.read_bytes()
        spec = tomllib.loads(data.decode("utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise GateRunError(f"--spec {path}: {exc}") from None
    gates = spec.pop("gates", None)
    if gates is not None:
        if not isinstance(gates, dict) or set(gates) - {"cp", "ap"}:
            raise GateRunError(f"--spec {path}: gates must be a table with keys cp and ap")
        spec.update({f"gates_{k}": v for k, v in gates.items()})
    unknown = sorted(set(spec) - set(SPEC_KEYS))
    if unknown:
        raise GateRunError(f"--spec {path}: unknown key(s) {unknown}; known: {sorted(SPEC_KEYS) + ['gates']}")
    types = {"epoch": int, "budget": int, "hung_after": (int, float), "max_wall": (int, float),
             "control": bool, "machine_barrier": bool, "strict_identity": bool, "cp_opts": list, "ap_opts": list, "until_hit": (list, str)}
    out: dict = {}
    for key, value in spec.items():
        want = types.get(key, str)
        if not isinstance(value, want) or (want is int and isinstance(value, bool)):
            raise GateRunError(f"--spec {path}: {key} = {value!r} has the wrong type")
        if key in ("cp_opts", "ap_opts") and not all(isinstance(v, str) for v in value):
            raise GateRunError(f"--spec {path}: {key} must be a list of NAME=VALUE strings")
        if key in ("gates_cp", "gates_ap"):
            value = str((path.parent / os.path.expanduser(value)).resolve()) \
                if not os.path.isabs(os.path.expanduser(value)) else os.path.expanduser(value)
        if key == "control":
            out["no_control"] = not value
            continue
        if key == "until_hit" and isinstance(value, list):
            value = ",".join(value)
        out[SPEC_KEYS[key]] = list(value) if isinstance(value, list) else value
    return out, {"path": str(path.resolve()), "sha256": hashlib.sha256(data).hexdigest()}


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


#: F-224: machine options the machine refuses to combine (sony-a6700.c: "cp-link and cp-peer are mutually
#: exclusive"; E9806: cp-front-key refused beside either). Checked at plan time, before any launch.
OPTION_EXCLUSIONS = (("cp-front-key", "cp-peer"), ("cp-front-key", "cp-link"), ("cp-peer", "cp-link"))
_OFF_VALUES = ("off", "0", "false", "no", "none", "")


def _binary_has_properties(qbin: Path, names: List[str]) -> Optional[List[str]]:
    """Names (of ``names``) that the QEMU binary does not contain as a property string, or None when the
    binary cannot be read or does not look like the a6700 build (then nothing is claimed)."""
    import mmap
    try:
        with open(qbin, "rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            if mm.find(b"\0sony-a6700\0") < 0:
                return None
            # A name of exactly 16 characters sits unterminated in the fixed 16-byte model-name table
            # (E9821: cp-vph-pnl-frame), so the right NUL is not required for such a name.
            return [n for n in names
                    if mm.find(b"\0" + n.encode() + b"\0") < 0
                    and not (len(n) == 16 and mm.find(b"\0" + n.encode()) >= 0)]
    except (OSError, ValueError):
        return None


def machine_opt_preflight(cp_opts: List[str], ap_opts: List[str], qbin: Optional[Path],
                          origin: Optional[Dict[str, str]] = None) -> List[str]:
    """F-224: problems of the requested machine-option set that QEMU would report only at startup (exit 40):
    mutually exclusive options and properties the pinned binary does not have. ``origin`` maps an option name
    to what added it (for example ``--sd-card``), so the message names the source."""
    origin = origin or {}
    values = {o.split("=", 1)[0]: o.split("=", 1)[1] for o in list(cp_opts) + list(ap_opts)}
    problems: List[str] = []
    active = {n for n, v in values.items() if v.lower() not in _OFF_VALUES}
    for a, b in OPTION_EXCLUSIONS:
        if a in active and b in active:
            problems.append(f"options {a} and {b} are mutually exclusive (the machine refuses them together); "
                            f"drop one of them")
    if qbin is not None and Path(qbin).is_file():
        missing = _binary_has_properties(Path(qbin), sorted(values))
        for n in missing or []:
            src = f" (added by {origin[n]})" if n in origin else ""
            problems.append(f"option {n}{src} is not a property of the pinned binary {Path(qbin).name}: use a "
                            f"preset/--qbin built from a source that has it, or drop the option")
    return problems


QEMU_ARG_SIDES = ("cp", "ap")


def parse_qemu_args(specs: List[str]) -> Dict[str, List[str]]:
    """``--qemu-arg SIDE:TOKEN`` (F-217): one raw QEMU argument word per use, in order, for the CP or AP QEMU.
    Machine options are refused here (they go through ``--cp-opt``/``--ap-opt``: declared and checked)."""
    out: Dict[str, List[str]] = {"cp": [], "ap": []}
    for spec in specs:
        side, sep, tok = spec.partition(":")
        if not sep or side not in QEMU_ARG_SIDES or not tok:
            raise GateRunError(f"--qemu-arg {spec!r}: expected cp:TOKEN or ap:TOKEN (one QEMU argument word; "
                               "repeat for a flag and its value, e.g. --qemu-arg cp:-drive "
                               "--qemu-arg cp:if=sd,index=1,file=PATH)")
        if any(c.isspace() for c in tok):
            raise GateRunError(f"--qemu-arg {spec!r}: a token must not contain whitespace (it would split the "
                               "runner word list)")
        if tok in ("-machine", "-M") or tok.startswith(("-machine=", "-M=")):
            raise GateRunError(f"--qemu-arg {spec!r}: machine options go through --{side}-opt NAME=VALUE "
                               "(they are declared in the rebind and checked on the started command line)")
        out[side].append(tok)
    return out


def qemu_arg_env(environ: Dict[str, str], specs: List[str]) -> Tuple[Dict[str, str], List[str]]:
    """Env for ``--qemu-arg``: tokens appended to ``CP_MORE``/``AP_MORE`` as ``--qemu-arg=TOKEN``. CP tokens
    are also declared in ``A6700_REBIND_CP_ARGS`` (the rung did not carry them, like a ``--cp-opt``)."""
    toks = parse_qemu_args(specs)
    out: Dict[str, str] = {}
    notes: List[str] = []
    for side, key in (("cp", "CP_MORE"), ("ap", "AP_MORE")):
        if not toks[side]:
            continue
        words = " ".join(f"--qemu-arg={t}" for t in toks[side])
        out[key] = f"{environ[key]} {words}" if (environ.get(key) or "").strip() else words
        if side == "cp":
            old = environ.get("A6700_REBIND_CP_ARGS")
            out["A6700_REBIND_CP_ARGS"] = f"{old} {words}" if (old or "").strip() else words
        notes.append(f"--qemu-arg {side}: {' '.join(toks[side])}")
    return out, notes


def add_send_entries(env: Dict[str, str], sends: List[str]) -> Tuple[Dict[str, str], List[str]]:
    """F-211: ``--send SIDE:ADDR`` -> ``send=ADDR`` in the window_trace plugin argument of that side (log-only;
    the plugin writes ``sends.bin`` records for every execution of the instruction at ADDR). The side must
    already have a trace plugin (``--trace`` or ``--watch``)."""
    out = dict(env)
    notes: List[str] = []
    for spec in sends:
        side, sep, addr = spec.partition(":")
        if not sep or side not in QEMU_ARG_SIDES or not re.fullmatch(r"(?:0[xX])?[0-9a-f]{1,16}", addr):
            raise GateRunError(f"--send {spec!r}: expected cp:ADDR or ap:ADDR with a single lowercase hex token "
                               "(0x optional), e.g. --send ap:0xffffffc0123456 (a function entry; "
                               "`a6700-ap-tasks --rung R --modules --gate FILE.ko SYMBOL` prints module "
                               "addresses, or use --module-gate)")
        key = f"{side.upper()}_MORE"
        marker = f",side={side}"
        cur = out.get(key, "")
        if marker not in cur:
            raise GateRunError(f"--send {spec!r}: the {side} side has no trace plugin; add --trace {side} "
                               "(or --trace both)")
        a = addr[2:] if addr.lower().startswith("0x") else addr
        out[key] = cur.replace(marker, f"{marker},send={a}", 1)
        notes.append(f"--send {side}:{a} (plugin send=, sends.bin)")
    return out, notes


def module_gate_lines(rung: str, ko: str, symbol: str) -> List[str]:
    """F-211: the ``K_<MODULE>_<SYMBOL> abs 0xADDR`` gate line of a kernel-module symbol on a rung, from the
    Rust reader ``a6700-ap-tasks --modules --gate`` (module base from the rung RAM + the symbol offset in the
    .ko core layout; [I])."""
    exe = ROOT / "tools" / "native" / "a6700-ap-tasks" / "target" / "release" / (
        "a6700-ap-tasks.exe" if os.name == "nt" else "a6700-ap-tasks")
    if not exe.is_file():
        raise GateRunError(f"--module-gate: reader not built: {exe}; build it: "
                           "cargo build --release --manifest-path tools/native/a6700-ap-tasks/Cargo.toml "
                           "(on the side that runs this tool)")
    if not Path(ko).is_file():
        raise GateRunError(f"--module-gate: {ko!r} is not a path to the .ko file")
    proc = subprocess.run([str(exe), "--rung", rung, "--python", sys.executable, "--modules", "--gate", ko, symbol],
                          cwd=str(ROOT), capture_output=True, text=True)
    if proc.returncode != 0:
        raise GateRunError(f"--module-gate: a6700-ap-tasks failed: {(proc.stderr or proc.stdout).strip()}")
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("K_")]
    if not lines:
        raise GateRunError("--module-gate: the reader printed no gate line")
    return lines


def signature_gate_lines(lib: str, addr: str, name: str, mod: Optional[str] = None) -> List[str]:
    """F-187: the ``NAME rel ELFVA SIG`` gate line with the shortest byte window that is unique in the file,
    walking forward from a GHIDRA address (the Rust reader ``a6700-cpdump sig`` maps it to the ELF VA by
    the ELF type: ``.so`` +0x100000, ``im.elf`` +0; see docs/A6700_ADDRESS_MAP.md)."""
    exe = ROOT / "tools" / "native" / "a6700-cpdump" / "target" / "release" / (
        "a6700-cpdump.exe" if os.name == "nt" else "a6700-cpdump")
    if not exe.is_file():
        raise GateRunError(f"--signature: reader not built: {exe}; build it: "
                           "cargo build --release --manifest-path tools/native/a6700-cpdump/Cargo.toml "
                           "(on the side that runs this tool)")
    if not Path(lib).is_file():
        raise GateRunError(f"--signature LIB must be a path to the ELF file, not {lib!r}")
    cmd = [str(exe), "sig", addr, "--file", lib, "--name", name] + (["--mod", mod] if mod else [])
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
    if proc.returncode != 0:
        raise GateRunError(f"--signature: a6700-cpdump failed: {(proc.stderr or proc.stdout).strip()}")
    return [ln for ln in proc.stdout.splitlines() if ln.strip()]


def find_option(name: str) -> List[str]:
    """F-220: which presets pass the machine option ``name`` and the effective option string each produces,
    plus the source lines of this file that name it."""
    out: List[str] = []
    for key in sorted(PRESETS):
        opts = PRESETS[key].get("cp_opts", [])
        hit = [o for o in opts if o.split("=", 1)[0] == name]
        if hit:
            out.append(f"{key}: passes {', '.join(hit)}; effective CP options: {' '.join(opts)}")
    for no, line in enumerate(Path(__file__).read_text(encoding="utf-8").splitlines(), 1):
        if name in line and "def find_option" not in line and "name in line" not in line:
            out.append(f"{Path(__file__).name}:{no}: {line.strip()[:110]}")
    return out


SD_FRONT_MEDIA_MS = 16000  # E9789: CP front media contract fire time (guest ms) default with --sd-card


def sd_card_inputs(sd_card: Optional[str], ap_opts: List[str]) -> Tuple[Dict[str, str], List[str], List[str], List[str]]:
    """``--sd-card`` (E9783): the AP runner's ``A6700_SD`` input plus the machine options it needs.

    The AP-side runner (a6700_run) reads ``A6700_SD``, creates the per-run ``sd.qcow2`` overlay
    from the raw fixture and adds ``-drive if=sd,index=1,format=qcow2``; the machine options
    ``sd-slot`` and ``sd-card-detect`` are properties of the AP machine (sony-a6700), so they go
    through ``--ap-opt`` (AP_STANDINS -> the harness base ``--machine-opts``), never through
    CP_MORE - the CP machine would refuse the unknown properties at startup. ``A6700_SD`` is not
    one of the managed/legacy variables, so it reaches the harness and the AP runner by
    inheritance. E9789: a present card also arms the CP-side front media contract (CP machine
    property ``cp-front-media``, default fire time :data:`SD_FRONT_MEDIA_MS` guest ms after CP
    init) through the returned CP additions - the caller dedupes against ``--cp-opt``/preset
    options, so an explicit value wins. Returns (env additions, new AP options not already
    given, new CP options, notes).
    """
    if not sd_card:
        return {}, [], [], []
    path = Path(sd_card).expanduser()
    if not path.is_file():
        raise GateRunError(f"--sd-card: fixture image not found: {sd_card}")
    resolved = path.resolve()
    have = {o.split("=", 1)[0] for o in ap_opts}
    add = [o for o in ("sd-slot=on", "sd-card-detect=on") if o.split("=", 1)[0] not in have]
    cp_add = [f"cp-front-media={SD_FRONT_MEDIA_MS}"]
    notes = [f"--sd-card: A6700_SD={resolved} (AP runner overlay + drive); machine options added: "
             + (", ".join(add) if add else "none (already given)")
             + f"; CP contract: cp-front-media={SD_FRONT_MEDIA_MS} (E9789, caller dedupes)"]
    return {"A6700_SD": str(resolved)}, add, cp_add, notes


def _recorded_identity(manifest: Path) -> dict:
    """The rung's recorded pair identity (``{}`` when unreadable; the snapshot layer refuses then)."""
    try:
        return dict(json.loads(manifest.read_text(encoding="utf-8")).get("identity") or {})
    except (OSError, ValueError):
        return {}


def rung_preflight(recorded: dict, cp_more: str, emmc: Path, dropped_cp_args: Optional[List[str]] = None,
                   cp_opts: Optional[List[str]] = None) -> List[str]:
    """F-162: what the rung's recorded identity needs that this plan does not give, with the exact fix.

    ``recorded`` is the rung's pair identity. A load refuses late otherwise (after the launcher started), so
    the dry run reports it first: (1) explicit CP machine options the rung was saved with (``cp_args`` holds only
    explicit ``-machine`` extras, never defaults) that ``--cp-opt``/``CP_MORE`` do not carry, minus the tokens the
    rung's layout rebind drops; (2) the backing image the rung pins by size and mtime (``backing``) against
    the eMMC image this plan resolved (``A6700_EMMC``)."""
    from tools.research.a6700_snapshot import _mtime_equivalent
    problems: List[str] = []
    have = set((cp_more or "").split())
    drop = list(dropped_cp_args or [])
    missing: List[str] = []
    args = [str(x) for x in (recorded.get("cp_args") or [])]
    for i in range(len(args) - 1):
        if args[i] == "--qemu-arg=-machine" and args[i + 1].startswith("--qemu-arg="):
            opt = args[i + 1][len("--qemu-arg="):]
            if args[i + 1] not in have and args[i + 1] not in drop:
                missing.append(opt)
    if missing:
        problems.append("the rung was saved with CP machine options this run does not pass: "
                        + ", ".join(missing) + "; add " + " ".join(f"--cp-opt {o}" for o in missing)
                        + " (or `cp_opts` in the run spec)")
    back = recorded.get("backing") or {}
    if back.get("policy") == "size-mtime" and emmc.is_file():
        st = emmc.stat()
        if st.st_size != back.get("bytes") or not _mtime_equivalent(back.get("mtime_ns"), st.st_mtime_ns):
            rec_path = back.get("path")
            problems.append(f"the rung pins backing image {rec_path} (size {back.get('bytes')}, mtime_ns "
                            f"{back.get('mtime_ns')}) but this run uses {emmc} (size {st.st_size}, mtime_ns "
                            f"{st.st_mtime_ns}); set A6700_EMMC={rec_path} (or `emmc` in the run spec)")
    return problems



def preload_env(environ: Dict[str, str], preloads: List[dict]) -> Tuple[Dict[str, str], List[str]]:
    """E9871: a preset's ``cp_preloads`` as CP runner words ``--preload ADDR=PATH`` appended to ``CP_MORE``.
    Each file must exist with the pinned size and SHA-256 (fail closed) and must not overlap idt_cam."""
    out: Dict[str, str] = {}
    notes: List[str] = []
    toks: List[str] = []
    for pl in preloads:
        path = ROOT / pl["file"]
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise GateRunError(f"cp_preloads: cannot read {path}: {exc}") from None
        if len(data) != pl["size"] or hashlib.sha256(data).hexdigest() != pl["sha256"]:
            raise GateRunError(f"cp_preloads: {path} is not the pinned input (size {len(data):#x}, "
                               f"sha256 {hashlib.sha256(data).hexdigest()}; pin {pl['size']:#x} {pl['sha256']})")
        if not (pl["addr"] + len(data) <= IDT_CAM_PRELOAD_ADDR or pl["addr"] >= IDT_CAM_PRELOAD_ADDR + 0x100000):
            raise GateRunError(f"cp_preloads: {path} at {pl['addr']:#x} overlaps idt_cam at {IDT_CAM_PRELOAD_ADDR:#x}")
        toks += ["--preload", f"{pl['addr']:#x}={path.as_posix()}"]
        notes.append(f"CP preload {pl['addr']:#x}..{pl['addr'] + len(data):#x} <- {pl['file']} sha256 {pl['sha256'][:12]}")
    if toks:
        old = environ.get("CP_MORE")
        out["CP_MORE"] = f"{old} {' '.join(toks)}" if (old or "").strip() else " ".join(toks)
    return out, notes


def machine_opt_env(environ: Dict[str, str], cp_opts: List[str], ap_opts: List[str],
                    recorded: Optional[dict] = None) -> Tuple[Dict[str, str], List[str]]:
    """Env for ``--cp-opt`` / ``--ap-opt``: the runner variables and the matching recorded-rebind declaration.

    CP: tokens appended to ``CP_MORE`` and declared in ``A6700_REBIND_CP_ARGS`` (one contiguous run after a
    caller declaration). AP: options appended to ``AP_STANDINS`` (the launcher adds them to the harness base
    ``--machine-opts``; ``AP_MORE`` cannot, a second ``--machine-opts`` would replace the base list) and
    declared in ``A6700_REBIND_AP_OPTS``. The snapshot tools still compare every other identity key strictly.
    An option the rung already recorded (``recorded`` = the rung's pair identity) is passed to the runner but
    not declared: a declared token is removed from the current side, which would then differ from the rung
    that holds it (F-085: rung f142-e80000 records cp-vph-pnl-frame=on).
    """
    recorded = recorded or {}
    rec_cp = [str(x) for x in (recorded.get("cp_args") or [])]
    rec_ap = ",".join(str(x) for x in (recorded.get("ap_args") or [])).split(",")
    out: Dict[str, str] = {}
    notes: List[str] = []

    def join(old: Optional[str], new: str, sep: str) -> str:
        return f"{old}{sep}{new}" if (old or "").strip() else new

    if cp_opts:
        toks = " ".join(cp_opt_tokens(cp_opts))
        out["CP_MORE"] = join(environ.get("CP_MORE"), toks, " ")
        new_cp = [o for o in cp_opts if f"--qemu-arg={o}" not in rec_cp]
        if new_cp != cp_opts:
            notes.append(f"CP option(s) {[o for o in cp_opts if o not in new_cp]} already in the rung's recorded "
                         "identity: passed to the runner, not declared as a rebind")
        if new_cp:
            out["A6700_REBIND_CP_ARGS"] = join(environ.get("A6700_REBIND_CP_ARGS"),
                                               " ".join(cp_opt_tokens(new_cp)), " ")
        if (environ.get("CP_MORE") or "").strip():
            notes.append(f"caller CP_MORE merged with --cp-opt: CP_MORE={out['CP_MORE']}")
        if (environ.get("A6700_REBIND_CP_ARGS") or "").strip():
            notes.append(f"caller A6700_REBIND_CP_ARGS merged with --cp-opt: {out['A6700_REBIND_CP_ARGS']}")
    if ap_opts:
        opts = ",".join(ap_opts)
        out["AP_STANDINS"] = join(environ.get("AP_STANDINS"), opts, ",")
        new_ap = [o for o in ap_opts if o not in rec_ap]
        if new_ap != ap_opts:
            notes.append(f"AP option(s) {[o for o in ap_opts if o not in new_ap]} already in the rung's recorded "
                         "identity: passed to the runner, not declared as a rebind")
        if new_ap:
            out["A6700_REBIND_AP_OPTS"] = join(environ.get("A6700_REBIND_AP_OPTS"), ",".join(new_ap), ",")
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
    """The complete effective option set of the run (F-061): every field of the run spec, empty values
    flagged, and the machine options that are checked after the launch."""
    lines = runspec.effective_lines(plan.run_spec, plan.spec_file)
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


REL_GATE_SIG_BYTES = 16


def elf_va_to_offset(data: bytes, va: int) -> int:
    """F-104: file offset of ELF VA ``va`` from the PT_LOAD headers (ELF32/ELF64, little endian)."""
    return elf_va_segment(data, va)[0]


def elf_va_segment(data: bytes, va: int) -> Tuple[int, int]:
    """File offset of ELF VA ``va`` and the file offset where its PT_LOAD segment's file bytes end."""
    import struct
    if data[:4] != b"\x7fELF":
        raise GateRunError("not an ELF file")
    if data[5] != 1:
        raise GateRunError("big-endian ELF is not supported")
    is64 = data[4] == 2
    if is64:
        phoff, = struct.unpack_from("<Q", data, 0x20)
        phentsize, phnum = struct.unpack_from("<HH", data, 0x36)
    else:
        phoff, = struct.unpack_from("<I", data, 0x1C)
        phentsize, phnum = struct.unpack_from("<HH", data, 0x2A)
    for i in range(phnum):
        base = phoff + i * phentsize
        if is64:
            p_type, _flags, p_offset, p_vaddr, _pa, p_filesz = struct.unpack_from("<IIQQQQ", data, base)
        else:
            p_type, p_offset, p_vaddr, _pa, p_filesz = struct.unpack_from("<IIIII", data, base)
        if p_type == 1 and p_vaddr <= va < p_vaddr + p_filesz:
            return p_offset + (va - p_vaddr), p_offset + p_filesz
    raise GateRunError(f"ELF VA 0x{va:x} is not inside the file bytes of any PT_LOAD segment")


def rel_gate_line(path: Path, va_text: str, name: str, length: int = REL_GATE_SIG_BYTES) -> Tuple[str, List[str]]:
    """F-104: ``NAME rel ELFVA SIG`` for ``va_text`` in ``path``, validated like a gate file line.

    Returns the line and warnings (a signature that also occurs elsewhere in the file)."""
    va = _hex_addr(va_text)
    if va is None:
        raise GateRunError(f"address {va_text!r} is not hexadecimal")
    data = Path(path).read_bytes()
    off, seg_end = elf_va_segment(data, va)
    if off + length > seg_end:
        raise GateRunError(f"a {length}-byte signature at ELF VA 0x{va:x} (file offset 0x{off:x}) runs "
                           f"0x{off + length - seg_end:x} bytes past the end of its PT_LOAD segment (file "
                           f"offset 0x{seg_end:x}); pick an earlier address or a shorter --sig-len")
    sig = data[off:off + length]
    if len(sig) != length:
        raise GateRunError(f"only {len(sig)} of {length} bytes at ELF VA 0x{va:x} (file offset 0x{off:x})")
    line = f"{name} rel {va:x} {sig.hex()}"
    gate, errs, warns = _parse_gate(line.split(), 1)
    if errs:
        raise GateRunError("; ".join(errs))
    if data.count(sig) > 1:
        warns.append(f"signature occurs {data.count(sig)} times in {Path(path).name}; "
                     "use a longer --sig-len or another address")
    return f"{line}  # {Path(path).name} file offset 0x{off:x}", warns


GATE_TEMPLATE = ("# <experiment> <CP|AP> gates: purpose, binary and address source.\n"
                 "# NAME abs VA [regs=r0,r1] [deref=REG+OFF:LEN]   |   NAME rel ELFVA SIG\n")


def rebind_lines(plan: "Plan") -> List[str]:
    """The explicit rebind declaration of the run spec (empty = the rung's own record decides at load)."""
    r = plan.run_spec["rebind"]
    if not any(r.values()):
        return ["explicit rebind declaration: none (the rung's layout-rebind.json decides at load)"]
    return ["explicit rebind declaration (run spec, deprecated caller input or --cp-opt/--ap-opt):"] + [
        f"  {key} = {r[key]!r}" for key in runspec.REBIND_KEYS]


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


def write_launch_files(plan: Plan) -> None:
    """Create the run spec file and a generated CP gate file; never overwrite (the names are per run)."""
    plan.runs.mkdir(parents=True, exist_ok=True)
    runspec.write_spec(plan.run_spec, plan.spec_file)
    for gf in plan.gate_files.values():
        if gf.text is not None:
            with open(gf.path, "x", encoding="utf-8") as fh:
                fh.write(gf.text)
    if plan.probe is not None:
        probe_poke.write_files(plan.probe, plan.run_dir)


#: A started QEMU, runner or harness that is gone while the launcher still runs is an early death
#: (classified ``crashed`` at once, not after ``--hung-after``) unless the harness already wrote its
#: verdict, the stop epoch was seen or a stop was requested (an orderly end quits the machines first and
#: writes the verdict within ``QUIT_WAIT_S`` = 10 s).  The grace covers that orderly window.
EARLY_DEATH_GRACE_S = 15.0
#: Start failures that are a host resource problem, not a run result.  Seen on 2026-12-09 when two runs
#: started together: QEMU's read of an input over /mnt/c (9p drvfs, msize 65536) failed with ENOMEM because
#: the 9p client's per-request buffer is a high-order kmalloc (dmesg: ``p9_tag_alloc`` -> ``warn_alloc``)
#: that fails while memory is fragmented.  Such a start is retried once after a short delay, before any
#: epoch ran; the failed attempt's files are kept beside the run (``.start<N>`` suffix) and listed in the
#: summary (``start_attempts``).
TRANSIENT_START_RE = re.compile(r"Cannot allocate memory")
START_RETRIES = 1
START_RETRY_DELAY_S = 10.0
#: Per side, the files whose last lines explain an early death (runner receipt first).
SIDE_LOGS = {"cp": ("stderr.log", "stdout.log"), "ap": ("run.out", "stderr.log")}


def process_role(argv: List[str]) -> Optional[str]:
    """Role of a process the launcher started: ``cp-qemu``/``ap-qemu``, ``harness``, ``cp-runner``, ``ap-runner``."""
    side = qemu_side(argv)
    if side:
        return f"{side}-qemu"
    for module, role in (("tools.research.a6700_link_harness", "harness"),
                         ("tools.research.a6700_cp_run", "cp-runner"),
                         ("tools.research.a6700_run", "ap-runner")):
        if module in argv:
            return role
    return None


def early_death(gone_since: Dict[int, Tuple[str, float]], now: float, *, orderly_end: bool,
                grace_s: float = EARLY_DEATH_GRACE_S) -> List[Tuple[int, str]]:
    """Members (pid, role) that died at least ``grace_s`` ago while the run had not begun an orderly end.

    ``gone_since`` maps a dead member's pid to (role, monotonic time its death was first seen).  An empty
    list means: nothing to classify yet."""
    if orderly_end:
        return []
    return [(pid, role) for pid, (role, t) in sorted(gone_since.items(), key=lambda kv: kv[1][1])
            if now - t >= grace_s]


def _tail(path: Path, n: int = 3) -> List[str]:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return [ln.strip() for ln in lines if ln.strip()][-n:]


def death_report(run_dir: Path, dead: List[Tuple[int, str]]) -> Tuple[str, bool]:
    """Reason text for an early death (runner exit status, last stderr lines) and whether it looks
    like a transient host start failure (:data:`TRANSIENT_START_RE`)."""
    parts, transient = [], False
    sides = []
    for _pid, role in dead:
        side = role.split("-")[0]
        if side in COMPONENTS and side not in sides:
            sides.append(side)
    if not sides:
        sides = list(COMPONENTS)
    for side in sides:
        status = None
        try:
            status = json.loads((run_dir / side / "summary.json").read_text(encoding="utf-8")).get("exit_status")
        except (OSError, ValueError, AttributeError):
            pass
        tail: List[str] = []
        for name in SIDE_LOGS[side]:
            tail = _tail(run_dir / side / name)
            if tail:
                break
        transient = transient or any(TRANSIENT_START_RE.search(t) for t in tail)
        parts.append(f"{side.upper()}: {status or 'no runner receipt'}; last stderr: " + " | ".join(tail))
    who = ", ".join(f"{role} pid {pid}" for pid, role in dead)
    return f"early death of {who}: " + " || ".join(parts)[:900], transient


def _orderly_end(plan: Plan, texts_paths: Tuple[Path, ...], last_epoch: Optional[int]) -> bool:
    if last_epoch is not None and last_epoch >= plan.epoch:
        return True
    if plan.stop_file is not None and plan.stop_file.exists():
        return True
    for path in texts_paths:
        try:
            if re.search(r"(harness|run) verdict: ", path.read_text(encoding="utf-8", errors="replace")):
                return True
        except OSError:
            pass
    return False


def _set_aside(plan: Plan, attempt: int) -> List[str]:
    """Keep a failed start's files beside the run under a ``.start<N>`` suffix (nothing is deleted)."""
    moved = []
    stem = plan.run_dir
    for path in (stem, stem.with_name(stem.name + ".out"), stem.with_name(stem.name + ".pids"),
                 stem.with_name(stem.name + ".launcher.log")):
        if path.exists():
            dest = path.with_name(path.name + f".start{attempt}")
            path.rename(dest)
            moved.append(str(dest))
    return moved


def _launch_once(plan: Plan, *, hung_after: float, max_wall: float, poll_s: float,
                 watcher: Optional["HitWatcher"], started: float) -> dict:
    """One launch of the cosim launcher, polled until it ends, hangs or loses a member early."""
    runs = plan.runs
    me = _proc_stat(os.getpid())
    head = {"launcher_pid": None, "gate_run_pid": os.getpid(), "gate_run_start": me[2] if me else None,
            "started_unix": time.time(), "epoch": plan.epoch, "until": plan.until}
    launcher_log = runs / f"{plan.run_dir.name}.launcher.log"
    pids_file = runs / f"{plan.run_dir.name}.gate.pids"
    timebase = plan.run_dir / TIMEBASE
    verdict_paths = (plan.run_dir.with_name(plan.run_dir.name + ".out"), plan.run_dir / "harness.log")
    sp = subprocess
    st = {"tracked": {}, "roles": {}, "last_epoch": None, "hung_reason": None, "killed": [], "left": [],
          "checked": {}, "opt_error": None, "early": None, "death": None, "transient": False}
    tracked: Dict[int, str] = st["tracked"]
    roles: Dict[int, str] = st["roles"]
    gone_since: Dict[int, Tuple[str, float]] = {}
    want = {"cp": plan.cp_opts, "ap": plan.ap_opts}
    last_progress = time.monotonic()
    with open(launcher_log, "w", encoding="utf-8") as logf:
        proc = sp.Popen(plan.argv, cwd=plan.cwd, env=plan.env, stdin=sp.DEVNULL, stdout=logf,
                        stderr=sp.STDOUT, start_new_session=True)
        st["proc"] = proc
        try:
            head["launcher_pid"] = proc.pid
            with open(pids_file, "w", encoding="utf-8") as pf:
                pf.write(json.dumps(head) + "\n")
                pf.flush()
                while True:
                    track(tracked, proc.pid)
                    for pid in tracked:
                        if pid not in roles:
                            role = process_role(_cmdline(pid))
                            if role:
                                roles[pid] = role
                    st["opt_error"] = st["opt_error"] or check_started(tracked, want, st["checked"])
                    if st["opt_error"]:
                        print(f"a6700_gate_run: {st['opt_error']}; killing the processes this tool started",
                              file=sys.stderr, flush=True)
                        st["killed"], st["left"] = kill_tracked(tracked)
                        proc.wait()
                        break
                    epoch = read_progress(plan.run_dir)
                    now = time.monotonic()
                    if epoch is not None and (st["last_epoch"] is None or epoch > st["last_epoch"]):
                        st["last_epoch"], last_progress = epoch, now
                    if watcher is not None and st["early"] is None and watcher.poll(epoch):
                        reason = request_stop(plan.stop_file, watcher, plan.control)
                        st["early"] = {"requested_at_epoch_seen": epoch, "reason": reason,
                                       "hits_seen": dict(watcher.seen)}
                        print(f"until-hit: all of {plan.until} hit (epoch about {epoch}); stop requested "
                              "at the next boundary", flush=True)
                    if proc.poll() is not None:
                        break
                    for pid, role in roles.items():
                        if pid not in gone_since and not _alive(pid, tracked[pid]):
                            gone_since[pid] = (role, now)
                    dead = early_death(gone_since, now, orderly_end=bool(gone_since) and _orderly_end(
                        plan, verdict_paths, st["last_epoch"]))
                    if dead:
                        st["death"], st["transient"] = death_report(plan.run_dir, dead)
                        print(f"a6700_gate_run: {st['death']}; killing the processes this tool started",
                              file=sys.stderr, flush=True)
                        st["killed"], st["left"] = kill_tracked(tracked)
                        proc.wait()
                        break
                    if now - last_progress > hung_after:
                        st["hung_reason"] = (f"no epoch progress for {hung_after:g} s wall (last epoch "
                                             f"{st['last_epoch'] if st['last_epoch'] is not None else 'none'})")
                    elif now - started > max_wall:
                        st["hung_reason"] = f"wall limit {max_wall:g} s reached"
                    if st["hung_reason"]:
                        st["killed"], st["left"] = kill_tracked(tracked)
                        proc.wait()
                        break
                    pf.seek(0)
                    pf.truncate()
                    pf.write(json.dumps(dict(head, tracked=tracked)) + "\n")
                    pf.flush()
                    time.sleep(min(poll_s, 1.0) if roles else poll_s)
                proc.wait()
                # processes this tool started that outlived the launcher (QEMU left behind) are ours to end
                straggling = [p for p in tracked if _alive(p, tracked[p])]
                if straggling:
                    more_killed, st["left"] = kill_tracked({p: tracked[p] for p in straggling})
                    st["killed"] += more_killed
                pf.seek(0)
                pf.truncate()
                pf.write(json.dumps(dict(head, tracked=tracked, killed=st["killed"], left=st["left"])) + "\n")
        except KeyboardInterrupt:
            kill_tracked(tracked)
            raise
    return st


def run_plan(plan: Plan, *, hung_after: float, max_wall: float, poll_s: float = 2.0) -> dict:
    """Launch the cosim launcher, wait, kill on a hang or an early death, classify. Returns the summary dict."""
    if not Path("/proc/self/stat").is_file():
        raise GateRunError("this tool needs Linux /proc: run it on the WSL side")
    runs = plan.runs
    runs.mkdir(parents=True, exist_ok=True)
    if plan.spec_file is not None and not plan.spec_file.exists():
        write_launch_files(plan)
    watcher = HitWatcher(plan.run_dir, plan.until) if plan.until else None
    if watcher is not None:
        poll_s = min(poll_s, 0.25)   # the stop lands at the next boundary after the request
    started = time.monotonic()
    attempts: List[dict] = []
    while True:
        st = _launch_once(plan, hung_after=hung_after, max_wall=max_wall, poll_s=poll_s, watcher=watcher,
                          started=started)
        if (st["death"] and st["transient"] and st["last_epoch"] is None and len(attempts) < START_RETRIES):
            moved = _set_aside(plan, len(attempts) + 1)
            attempts.append({"attempt": len(attempts) + 1, "outcome": "crashed", "reason": st["death"],
                             "kept_as": moved, "retry_delay_s": START_RETRY_DELAY_S})
            print(f"a6700_gate_run: transient start failure (attempt {len(attempts)}); files kept as "
                  f"{moved}; retrying once in {START_RETRY_DELAY_S:g} s", file=sys.stderr, flush=True)
            time.sleep(START_RETRY_DELAY_S)
            continue
        break
    proc = st["proc"]
    killed, left, checked = st["killed"], st["left"], st["checked"]
    last_epoch, early, opt_error = st["last_epoch"], st["early"], st["opt_error"]
    rc = _launcher_rc(runs / f"{plan.run_dir.name}.pids")
    if rc is None and proc.returncode not in (0, None):
        rc = proc.returncode
    if opt_error:
        result = {"outcome": "option-missing", "reason": opt_error, "refusal": []}
    elif st["death"]:
        result = classify_run(plan.run_dir, launcher_rc=rc, hung_reason=None)
        if result["outcome"] != "refused":
            result = {"outcome": "crashed", "refusal": [], "reason": st["death"]}
    else:
        result = classify_run(plan.run_dir, launcher_rc=rc, hung_reason=st["hung_reason"])
    if early is not None:
        early.update(answered_stop(plan.run_dir))
        if result["outcome"] == "reached" and early.get("stop_epoch") is not None:
            result = {"outcome": "answered", "refusal": [],
                      "reason": f"stopped at epoch {early['stop_epoch']} after {early['reason']}"}
    elif watcher is not None:
        early = {"requested_at_epoch_seen": None, "missing": watcher.missing(),
                 "hits_seen": dict(watcher.seen)}
    summary = summarize_run(plan.run_dir) if plan.run_dir.exists() else {"components": {}}
    summary.update({
        "schema": SCHEMA, "schema_version": SCHEMA_VERSION, "name": plan.name, "prefix": plan.prefix,
        "run_dir": str(plan.run_dir), "rung": plan.rung, "preset": plan.preset, "epoch": plan.epoch,
        "budget_guest_s": plan.budget, "outcome": result["outcome"], "reason": result["reason"],
        "refusal": result["refusal"], "launcher_rc": rc, "last_epoch_seen": last_epoch,
        "wall_s": round(time.monotonic() - started, 1), "killed_pids": killed, "left_behind": left,
        "gate_files": {c: {"path": g.path, "sha256": g.sha256, "gates": len(g.gates)}
                       for c, g in plan.gate_files.items()},
        "qbin": str(plan.qbin), "run_spec": plan.run_spec, "rebind_env": plan.rebind,
        "machine_opt_check": checked, "control": plan.control, "until": plan.until, "early_stop": early,
        "run_spec_file": str(plan.spec_file) if plan.spec_file else None,
        "run_spec_sha256": runspec.spec_sha256(plan.run_spec), "spec": plan.spec,
        "epoch_rate_ms": run_rates(plan.run_dir), "start_attempts": attempts,
        "machine_barrier": "--machine-barrier" in plan.argv,
    })
    summary.update(harness_extract(plan.run_dir))
    summary.update(doorbell_counters(plan.run_dir))
    from tools.research import a6700_trace   # Rec 1: trace file sizes and hashes
    summary.update(a6700_trace.summary_block(plan.run_dir))
    summary.update(probe_block(plan.run_dir))
    for c, g in plan.gate_files.items():
        if g.source_path:
            summary["gate_files"][c].update(source_path=g.source_path, source_sha256=g.source_sha256)
    # F-116: zero-hit rows mean nothing when the run did not run its course.
    zero = zero_hit_warnings(summary) if result["outcome"] in ("reached", "answered", "unreached") else []
    summary["warnings"] = zero + control_warnings(summary, plan.control) + [
        w for g in plan.gate_files.values() for w in g.warnings]
    if result["outcome"] == "answered" and any(w.startswith("WARN ") and "never hit" in w
                                               for w in summary["warnings"]):
        summary["warnings"].append(f"NOTE: the run stopped early at epoch {early['stop_epoch']}; a zero-hit row "
                                   f"covers epochs up to {early['stop_epoch']} only, not --epoch {plan.epoch}")
    out = runs / f"{plan.run_dir.name}.gate.json"
    out.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    summary["summary_json"] = str(out)
    return summary


#: F-073: how long ``--detach`` waits for the detached run to show that it started.
DETACH_START_S = 60.0


def detach(plan: Plan, argv: List[str], start_s: float = DETACH_START_S) -> int:
    """F-073: run this tool again without ``--detach`` in a new session (``setsid``; stdin closed, output to
    ``<runs>/<prefix>-<name>.console``), so it survives the calling shell (a WSL ``bash -lc`` ending kills its
    session).  Returns once the launcher pid is recorded in ``.gate.pids``; exit 2 with the console tail
    when the child ends or does not get there in ``start_s``."""
    plan.runs.mkdir(parents=True, exist_ok=True)
    console = plan.runs / f"{plan.run_dir.name}.console"
    pids = plan.runs / f"{plan.run_dir.name}.gate.pids"
    child_argv = [sys.executable, "-m", "tools.research.a6700_gate_run"] + [a for a in argv if a != "--detach"]
    with open(console, "w", encoding="utf-8") as out:
        out.write(f"detached a6700_gate_run: {' '.join(child_argv)}\n")
        out.flush()
        child = subprocess.Popen(child_argv, cwd=str(ROOT), stdin=subprocess.DEVNULL, stdout=out,
                                 stderr=subprocess.STDOUT, start_new_session=True)
    end = time.monotonic() + start_s
    while time.monotonic() < end:
        try:
            head = json.loads(pids.read_text(encoding="utf-8").splitlines()[0])
        except (OSError, ValueError, IndexError):
            head = {}
        if head.get("gate_run_pid") == child.pid and head.get("launcher_pid"):
            print(f"detached run {plan.run_dir.name}: gate_run pid {child.pid}, launcher pid "
                  f"{head['launcher_pid']}; console {console}; follow with --status/--wait {plan.run_dir.name}",
                  flush=True)
            return 0
        if child.poll() is not None:
            break
        time.sleep(0.2)
    rc = child.poll()
    if rc is None:
        child.terminate()
    tail = _tail(console, 8)
    print(f"a6700_gate_run: error: detached run did not start (child exit {rc}); console {console}:\n  "
          + "\n  ".join(tail), file=sys.stderr, flush=True)
    return EXIT_CODES["setup"]


def answered_stop(run_dir: Path) -> dict:
    """The stop epoch the harness recorded for a stop request (``harness.json`` bridge block)."""
    try:
        receipt = json.loads((Path(run_dir) / "harness.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    req = (receipt.get("bridge") or {}).get("stop_request") or {}
    return {"stop_epoch": req.get("epoch")} if req else {}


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

def outcome_label(summary: dict) -> str:
    """F-160: the outcome with the harness's own verdict when its checks failed, so ``reached`` never
    hides a receipt ``verdict: fail`` (a rung saved by such a run gets no layout sidecar)."""
    outcome = summary["outcome"]
    n = summary.get("harness_failure_count") or 0
    if summary.get("harness_receipt_verdict") == "fail" and outcome in ("reached", "answered"):
        return f"{outcome} (HARNESS VERDICT FAIL, {n} failure{'s' if n != 1 else ''})"
    return outcome


def print_report(summary: dict, out=sys.stdout) -> None:
    print(f"run {summary.get('name', '?')}: {outcome_label(summary)} - {summary.get('reason', '')}", file=out)
    if outcome_label(summary) != summary["outcome"]:
        for line in summary.get("harness_failures") or []:
            print(f"  harness failure: {line[:200]}", file=out)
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
    for line in probe_poke.report_lines(summary.get("probe_receipt")):
        print(line, file=out)
    if summary.get("control"):
        print(f"positive control: {summary['control']}", file=out)
    early = summary.get("early_stop")
    if early:
        if early.get("stop_epoch") is not None:
            seen = early.get("requested_at_epoch_seen")
            near = f"near epoch {seen}" if seen is not None else "before the first sample was read"
            print(f"early stop: {early.get('reason')}; requested {near}, stopped at epoch {early['stop_epoch']}",
                  file=out)
        else:
            print(f"early stop: not triggered (missing: {early.get('missing') or '-'})", file=out)
    if "machine_barrier" in summary or "machine_barrier_stats" in summary:
        # F-152: the barrier mode changes link-frame timing, so say which one produced the samples.
        stats = summary.get("machine_barrier_stats")
        on = bool(stats) or bool(summary.get("machine_barrier"))
        detail = f" (holds {stats.get('holds')}, skipped {stats.get('skipped')})" if stats else ""
        print(f"timebase mode: machine barrier {'ON' if on else 'off'}{detail}; samples after the first link "
              "frame differ between the modes", file=out)
    for row in summary.get("layout_sidecar") or []:   # F-161
        print(f"layout sidecar {row.get('status')}: rung {row.get('tag')}"
              + (f" - {row['reason']}" if row.get("reason") else ""), file=out)
    if summary.get("doorbell_counters"):
        counters = " ".join(f"{k} {v}" for k, v in summary["doorbell_counters"].items())
        print(f"doorbell counters (exact, at exit; pulses this process only): {counters}", file=out)
    if "epoch_rate_ms" in summary:
        print(rate_text(summary.get("epoch_rate_ms")), file=out)
    if summary.get("killed_pids"):
        print(f"killed by this tool: {summary['killed_pids']}; left behind: {summary.get('left_behind', [])}",
              file=out)
    if "summary_json" in summary:
        print(f"summary: {summary['summary_json']}", file=out)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--rung", help="pair rung name under A6700_PAIR_ROOT (for example e9590)")
    ap.add_argument("--cold", metavar="REASON",
                    help="cold boot: no rung is loaded (--rung is dropped) and the launcher passes the harness "
                         "--cold REASON; gates, options and --like still apply (E9718 route, F-168)")
    ap.add_argument("--preset", help="binary/rebind preset (see --list-presets)")
    ap.add_argument("--cp-backup", metavar="NAME|FILE",
                    help="CP Backup input: a pinned name (ms = the default since 2026-12-10; 6cB = the previous one, "
                         "for the old rungs e9590/f085-*) or a file; recorded with its sha256 in the run spec "
                         "(F-197; replaces the deprecated CP_BACKUP variable)")
    ap.add_argument("--gates-cp", help="CP gate file (F-100: either side alone is allowed; the other side then runs without gates)")
    ap.add_argument("--gates-ap", help="AP gate file")
    ap.add_argument("--epoch", type=int, default=60000, help="stop epoch (default 60000)")
    ap.add_argument("--name", help="run name; the run directory is <prefix>-<name>")
    ap.add_argument("--budget", type=int, default=3000, help="absolute guest seconds budget for the launcher (not relative to a loaded rung); "
                         "must exceed the rung epoch / 1000 (epoch = 1 ms of guest time)")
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
    ap.add_argument("--qemu-arg", action="append", default=[], metavar="SIDE:TOKEN",
                    help="F-217: raw QEMU argument word for the cp or ap QEMU (repeatable, one word per use, "
                         "in order; e.g. --qemu-arg cp:-drive --qemu-arg cp:if=sd,index=1,file=PATH). Not for "
                         "machine options (use --cp-opt/--ap-opt). CP words are also declared in "
                         "A6700_REBIND_CP_ARGS")
    ap.add_argument("--send", action="append", default=[], metavar="SIDE:ADDR",
                    help="F-211: log every execution of the instruction at ADDR (a function entry; hex) into "
                         "sends.bin of that side's trace plugin (needs --trace or --watch on that side); "
                         "absolute AP addresses of kernel-module symbols: --module-gate")
    ap.add_argument("--module-gate", nargs=2, metavar=("FILE.KO", "SYMBOL[+OFF]"),
                    help="F-211: print the 'abs' gate line of a kernel-module symbol on --rung (reader "
                         "a6700-ap-tasks; append it to an AP gate file or pass the address to --send) and exit")
    ap.add_argument("--find-option", metavar="NAME",
                    help="F-220: list the presets that pass the machine option NAME (and the options each "
                         "produces) and the lines of this launcher that name it, then exit")
    ap.add_argument("--sd-card", metavar="PATH",
                    help="E9783: raw SD fixture image for the AP-side runner - sets A6700_SD (a6700_run "
                         "creates the per-run sd.qcow2 overlay and the -drive if=sd,index=1 token) and "
                         "adds the AP machine options sd-slot=on and sd-card-detect=on; the options "
                         "belong to the AP machine, never to CP_MORE (the CP QEMU would refuse them)")
    ap.add_argument("--new-gates", metavar="PATH",
                    help="create a gate file from stdin (or a template when stdin is a terminal); "
                         "refuses an existing file (F-062)")
    ap.add_argument("--rel-gate", nargs=3, metavar=("LIB", "ELFVA", "NAME"),
                    help="F-104: print a validated 'NAME rel ELFVA SIG' gate line with the file bytes at ELFVA "
                         "(PT_LOAD mapping) of LIB; append it to a gate file")
    ap.add_argument("--signature", nargs=3, metavar=("LIB", "GHIDRA_ADDR", "NAME"),
                    help="F-187: print a 'NAME rel ELFVA SIG' gate line whose signature is the shortest byte window "
                         "unique in LIB (walks forward from the function entry; the Ghidra address is mapped to the "
                         "ELF VA by the ELF type, no --delta); needs the a6700-cpdump binary; add --sig-mod for mod=")
    ap.add_argument("--sig-mod", metavar="NAME", help="with --signature: append mod=NAME to the gate line")
    ap.add_argument("--sig-len", type=int, default=REL_GATE_SIG_BYTES,
                    help=f"with --rel-gate: signature bytes ({MIN_SIG_HEX // 2}..{MAX_SIG_HEX // 2}, "
                         f"default {REL_GATE_SIG_BYTES})")
    ap.add_argument("--list-presets", action="store_true", help="print the preset table and exit")
    ap.add_argument("--until-hit", metavar="LABEL[,LABEL...]",
                    help="stop at the next epoch boundary once every label and the positive control have hit "
                         "(verdict answered, exit 0; the run is an exact prefix of the full run)")
    ap.add_argument("--until-control", metavar="LABEL",
                    help="the control label --until-hit also waits for (default: the automatic control)")
    ap.add_argument("--no-control", action="store_true",
                    help="do not add the preset's positive control gate to the CP gates (F-041)")
    ap.add_argument("--status", metavar="RUN", help="one line: reached / answered / running at epoch X with "
                    "rate / hung / ended (RUN: directory, <prefix>-<name> or <name> under A6700_RUNS)")
    ap.add_argument("--wait", metavar="RUN", help="block until RUN ends, then print its summary (F-025)")
    ap.add_argument("--wait-max", "--timeout", dest="timeout", type=float, metavar="SECONDS",
                    default=WAIT_DEFAULT_S,
                    help=f"F-102: with --wait, return the status after at most SECONDS (exit {EXIT_WAIT_TIMEOUT} "
                         f"while the run goes on; re-poll with --status/--wait; default {WAIT_DEFAULT_S:g}, "
                         "below a 120 s foreground tool limit)")
    ap.add_argument("--spec", metavar="FILE.toml",
                    help="typed run spec (rung, preset, qbin, gates = {cp, ap}, cp_opts, ap_opts, epoch, "
                         "until_hit, until_control, control, name, prefix, budget); command-line flags win")
    ap.add_argument("--strict-identity", action="store_true",
                    help="E3: evidence-run mode: only the exact rung binary loads (no layout or machine "
                         "identity, no declared binary; recorded in the run spec)")
    ap.add_argument("--save-tag", metavar="TAG", help="F-067: save pair rungs TAG (harness --pair-save)")
    ap.add_argument("--save-from", type=int, metavar="EPOCH",
                    help="first save boundary (harness --snapshot-at-epoch)")
    ap.add_argument("--save-every", type=int, metavar="N",
                    help="rolling saves every N epochs as TAG-e<epoch> (harness --pair-save-every)")
    ap.add_argument("--save-keep", type=int, metavar="K", help="keep the newest K saves (harness --pair-keep)")
    ap.add_argument("--like", metavar="RUN",
                    help="F-090: take the binary, preset and --cp-opt/--ap-opt of an earlier run (its .gate.json, "
                         "else its .env); flags given here win")
    ap.add_argument("--machine-barrier", action="store_true",
                    help="P-003b opt-in: boundaries without link frames resume inside the machines (harness "
                         "--machine-barrier; needs a QEMU with timebase-barrier, emulators 60d1eab; refused with "
                         "--save-tag). About 1.7x faster. Same samples as without it only while no link frame crosses "
                         "(rung e9590 to 33100); once frames flow the delivery timing differs and the CP icount "
                         "samples diverge (F-152: e9646-l1 vs -l2 from epoch 33301), so never A/B across it")
    ap.add_argument("--probe-poke", metavar="FILE",
                    help="Rec 4: fenced what-if fork. Load the probe_poke plugin, which writes guest memory or a "
                         "register once at the Nth hit of a gate (FILE: side= at= hit= mem=|reg=). Needs --name "
                         "probe-*; refuses saves; the run is stamped PROBE and is never evidence")
    ap.add_argument("--trace", nargs="?", const="cp", choices=["cp", "ap", "both"],
                    help="Rec 1: load the log-only window_trace plugin (coverage, indirect edges, CP last-writer, "
                         "read-before-write, MMIO, IRQ) into <run>/<side>/trace; query with "
                         "python -m tools.research.a6700_trace (default side cp)")
    ap.add_argument("--watch", action="append", default=[], metavar="SIDE:ADDR+LEN:r|w|rw",
                    help="Rec 1: log every access to a range (repeatable; enables --trace on that side). "
                         "ADDR is hex (0x optional); LEN is decimal or 0x-hex (a bare hex LEN such as 1D0 is "
                         "rejected: write 0x1D0); e.g. cp:0x16EF000+0x1D0:w. Gate files: one lowercase hex "
                         "token per address (F-219)")
    ap.add_argument("--trace-insn", metavar="cp:LO-HI|cp:FUNC[+LEN]",
                    help="Gap 7: bounded instruction trace (registers and memory effects) for "
                         "a6700_trace slice; FUNC takes LEN bytes (default 0x400)")
    ap.add_argument("--window", metavar="EPOCH_A..EPOCH_B", help="guest-time window of --trace-insn")
    ap.add_argument("--trace-dump-every", type=int, metavar="N",
                    help="window_trace also writes its tables every N epochs (dumps/eEPOCH, newest 2 kept) so a "
                         "killed run keeps them; 0 = only at exit. Default: --save-every when given, else "
                         "100")
    ap.add_argument("--detach", action="store_true",
                    help="F-073: start the run in its own session (survives the calling shell), wait until "
                         "the run has started, print its pid and log, return; fails loudly if the start fails")
    args = ap.parse_args(argv)
    try:
        if args.like:
            like = like_defaults(resolve_run(args.like))
            like_emmc = like.pop(LIKE_EMMC_KEY, None)
            if like_emmc and not os.environ.get("A6700_EMMC"):
                if not Path(os.path.expanduser(like_emmc)).is_file():
                    raise GateRunError(f"--like {args.like}: the run spec pins eMMC {like_emmc} but it does not "
                                       "exist here; export A6700_EMMC=<the eMMC the rung identity hashes>")
                print(f"notice (F-169): --like {args.like} has no .gate.json; A6700_EMMC taken from its run spec: "
                      f"{like_emmc}", file=sys.stderr)
                os.environ["A6700_EMMC"] = like_emmc
            ap.set_defaults(**like)
            args = ap.parse_args(argv)
        if args.spec:
            defaults, info = load_spec(Path(args.spec))
            ap.set_defaults(**defaults)
            args = ap.parse_args(argv)
            args.spec_info = info
        if args.status:
            st = run_status(resolve_run(args.status), hung_after=args.hung_after)
            print(status_text(st))
            if st.get("rates"):
                print(rate_text(st["rates"]))
            return 0
        if args.wait:
            return wait_run(resolve_run(args.wait), args.timeout)
        if args.rel_gate:
            lib, va_text, name = args.rel_gate
            if not Path(lib).is_file():
                raise GateRunError(f"--rel-gate LIB must be a path to the ELF file, not {lib!r} "
                                   "(F-194; a bare module name is not resolved)")
            line, warns = rel_gate_line(Path(lib), va_text, name, args.sig_len)
            # F-194: the comment goes on its own line, so regs=/max= can be appended to the gate line.
            gate_line, _, comment = line.partition("  # ")
            print(f"# {comment}")
            print(gate_line)
            for w in warns:
                print(f"warning: {w}", file=sys.stderr)
            return 0
        if args.signature:
            print("\n".join(signature_gate_lines(*args.signature, mod=args.sig_mod)))
            return 0
        if args.find_option:
            hits = find_option(args.find_option)
            print("\n".join(hits) if hits else f"no preset or line names {args.find_option!r}")
            return 0 if hits else 1
        if args.module_gate:
            if not args.rung:
                raise GateRunError("--module-gate needs --rung (the rung whose RAM lists the loaded modules)")
            print("\n".join(module_gate_lines(args.rung, *args.module_gate)))
            return 0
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
                qb = preset_qbin(PRESETS[key], dict(os.environ))
                print(f"{key}: {PRESETS[key]['summary']}\n  binary {qb} sha256 "
                      f"{file_sha256(qb) or 'missing'}")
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
            summary.update(probe_block(run_dir))
            summary.update(doorbell_counters(run_dir))
            harness = harness_extract(run_dir)
            if harness:
                summary["machine_barrier_stats"] = harness.get("machine_barrier_stats")
            print_report(summary)
            return 0
        if args.cold is not None and args.rung:
            raise GateRunError("--cold starts without a rung: drop --rung (a cold boot loads no pair)")
        missing = [flag for flag, value in (("--rung", args.rung or args.cold is not None), ("--preset", args.preset),
                                            ("--name", args.name)) if not value]
        if missing:
            raise GateRunError("missing " + ", ".join(missing))
        plan = build_plan(args)
        for note in plan.notes:
            print(f"notice: {note}")
        if args.dry_run:
            # F-051: validation and the resolved command only; no watchdog rules.
            print(f"run directory: {plan.run_dir} (launcher would write {plan.run_dir}.out and .pids)")
            print(f"binary: {plan.qbin} sha256 {file_sha256(plan.qbin)}")
            print("command: " + " ".join(plan.argv) + f"   (cwd {plan.cwd})")
            print("\n".join(env_lines(plan)))
            print("\n".join(rebind_lines(plan)))
            print(f"run spec file (written at launch): {plan.spec_file}")
            print("\n".join(_decision_text(plan)))
            if plan.control:
                print(f"positive control: {plan.control}")
            if plan.until:
                print(f"until-hit: {plan.until} (stop request file {plan.stop_file})")
            for comp, g in plan.gate_files.items():
                print(f"{comp} gates: {len(g.gates)} gate(s), sha256 {g.sha256[:16]}.. ({g.path})")
                for w in g.warnings:
                    print(f"  warning: {w}")
            if plan.probe is not None:
                print(f"PROBE RUN ({len(plan.probe.pokes)} poke(s), plugin {plan.probe.plugin}): hypothesis "
                      "test only; no saves; the run directory gets a PROBE marker")
                for p in plan.probe.pokes:
                    print(f"  {p.side}: {p.plugin_line()}")
            print("dry run: nothing launched")
            return 0
        store_gc.auto_retention(runs=plan.run_dir.parent, pair_root=plan.pair_root)   # never fails the run
        try:
            runspec.require_backup(plan.run_spec)
        except runspec.SpecError as exc:
            raise GateRunError(str(exc)) from None
        if args.detach:
            return detach(plan, list(sys.argv[1:] if argv is None else argv))
        print(f"run {plan.run_dir.name}: preset {plan.preset}, qbin {plan.qbin}")
        print("\n".join(env_lines(plan)))
        print("\n".join(rebind_lines(plan)))
        print("\n".join(_decision_text(plan)), flush=True)
        if plan.until:
            print(f"until-hit: {plan.until}; status: python -m tools.research.a6700_gate_run --status "
                  f"{plan.run_dir}", flush=True)
        summary = run_plan(plan, hung_after=args.hung_after, max_wall=args.max_wall)
        print_report(summary)
        return EXIT_CODES[summary["outcome"]]
    except GateRunError as exc:
        print(f"a6700_gate_run: error: {exc}", file=sys.stderr)
        return EXIT_CODES["setup"]


if __name__ == "__main__":
    sys.exit(main())
