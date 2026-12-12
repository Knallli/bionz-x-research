"""Typed run spec and launcher of the ILCE-6700 lockstep co-sim (P-004 R2, R3, E3).

Python (not Rust): it is orchestration glue around the Python link harness and the Python research tools
that read the rung records.  It replaces the environment-variable contract of ``a6700_cosim.sh`` (``QBIN``,
``A6700_PY``, ``CP_MORE``, ``AP_MORE``, ``AP_STANDINS``, ``GATES``, ``LEGACY_RUNG_QEMU``, ``A6700_REBIND_*``)
with one dict, the *run spec* (JSON file ``<runs>/<prefix>-<name>.runspec.json``, schema
``a6700-run-spec``), that ``a6700_gate_run`` builds, this launcher executes and the harness verifies
(``a6700_link_harness --run-spec FILE``, recorded in ``harness.json``).

Run spec (version 1)::

    {"schema": "a6700-run-spec", "version": 1,
     "qbin": "/path/qemu-system-aarch64", "python": "...", "runs": "...", "prefix": "gate",
     "pair_root": "...", "emmc": "...",
     "inputs": {"cp_backup": "...", "nor_image": "...", "idt_preload": "..."},
     "gates": {"plugin": "...", "cp": "gates.txt", "ap": null},
     "cp_more": "--qemu-arg=-machine --qemu-arg=a=on",   # extra CP runner arguments
     "ap_more": "",                                      # extra AP runner arguments
     "ap_standins": "cp-front-key=on",                   # extra AP machine options (base list + these)
     "rebind": {"qemu_sha256": null, "dropped_ap_opts": [], "dropped_cp_args": [],
                "added_cp_args": [], "added_ap_opts": []},   # explicit declarations only (see below)
     "strict_identity": false}

``rebind`` holds only what the caller declares explicitly.  How a rung loads under another binary is
recorded once with the rung (``<rung>/layout-rebind.json``, ``a6700_layout``) and read from there by the
snapshot layer at load time; :func:`load_decision` shows that decision (``--dry-run``).  The environment
variables remain accepted as an input format for one release (:func:`from_env`, the ``from-env`` command, the
``a6700_cosim.sh`` wrapper) and print a deprecation note.

CLI::

    python -m tools.research.a6700_runspec launch SPEC.json NAME BUDGET_S [harness args...]
    python -m tools.research.a6700_runspec from-env NAME BUDGET_S [harness args...]   # deprecated input
    python -m tools.research.a6700_runspec show SPEC.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import signal
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCHEMA = "a6700-run-spec"
SCHEMA_VERSION = 1
SPEC_SUFFIX = ".runspec.json"
#: A QEMU built at or after E9605 carries this string (hardware models default on).
DEFON_MARKER = b"default-on options inert"
DEPRECATION = ("environment variables as the launcher input (QBIN, A6700_PY, CP_MORE, AP_MORE, AP_STANDINS, "
               "GATES, LEGACY_RUNG_QEMU, A6700_REBIND_*) are DEPRECATED (P-004 R2) and accepted for one "
               "release: use a6700_gate_run (--preset/--cp-opt/--ap-opt/--spec), which writes a run spec; "
               "how a rung loads under another binary is recorded in <rung>/layout-rebind.json")
#: Process environment the harness's children read (QEMU binary, eMMC base, rung store, runs, plugin).
ENV_KEYS = {"qbin": "QBIN", "pair_root": "A6700_PAIR_ROOT", "emmc": "A6700_EMMC", "runs": "A6700_RUNS"}
REBIND_ENV = {"qemu_sha256": "A6700_REBIND_QEMU", "dropped_ap_opts": "A6700_REBIND_DROPPED_OPTS",
              "dropped_cp_args": "A6700_REBIND_DROPPED_CP_ARGS", "added_cp_args": "A6700_REBIND_CP_ARGS",
              "added_ap_opts": "A6700_REBIND_AP_OPTS"}
STRICT_ENV = "A6700_STRICT_BINARY"
#: Variables of the former launcher contract that the child must not inherit loose.
LEGACY_ENV = ("A6700_PY", "RUNPFX", "GATES", "CP_GATES", "AP_GATES", "CP_MORE", "AP_MORE", "AP_STANDINS",
              "LEGACY_RUNG_QEMU", "CP_BACKUP", "NOR_IMAGE", "IDT_PRELOAD")
REBIND_KEYS = ("qemu_sha256", "dropped_ap_opts", "dropped_cp_args", "added_cp_args", "added_ap_opts")


class SpecError(Exception):
    """A run spec that cannot be used (the launch is refused, exit 2)."""


#: The CP Backup inputs a co-sim run can declare, pinned by SHA-256 (owner decision 2026-12-10, E9768).
#: ``ms-lg`` is the DEFAULT (owner decision 2026-12-10, E9772): ``ms`` plus the camera's own lens GPIO items.
#: ``ms`` (the map-B values of the six mode-sequencer items added to map A, [A] input) was the default
#: before it and is kept for its rungs (e9768k-*, e9770r-*, e9771r-*). ``6cB`` is the default before that, kept for the old rungs (e9590, f085-*), which were saved with it and do
#: not fit ``ms`` (the mode-sequencer table is built from the Backup at about epoch 5316).
BACKUP_DIR = "a6700-boot/analysis/caminit-overlay"
BACKUPS = {
    "ms": {"file": "Backup-caminit-overlay-6c7b-mapB-g29a-tp-lif-l5-ld-6cB-ms.bin",
           "sha256": "e6229f495f497c989750450fca33942331db8f03a8cc8afda55adf740aa1d1c9",
           "rebuild": "python -m tools.research.a6700_cp_backup_overlay make-mapb --base <...-6cB.bin> "
                      "--ids 300a5,300a6,300a7,300a8,30101,3015e --grow-block0 (E9768; the base is the 6cB file "
                      "made by repin-mapb, E9513)"},
    # E9772: ms plus the camera's own lens GPIO items (map B) 0xF90AA0, 0xF90AA3..0xF90AAF. The default.
    # The Backup is read at boot, so it has its own cold lineage (rungs e9772c-*).
    "ms-lg": {"file": "Backup-caminit-overlay-6c7b-mapB-g29a-tp-lif-l5-ld-6cB-ms-lg.bin",
              "ids": "300a5,300a6,300a7,300a8,30101,3015e,f90aa0,f90aa3,f90aa4,f90aa5,f90aa6,f90aa7,f90aa8,"
                     "f90aa9,f90aaa,f90aab,f90aac,f90aad,f90aae,f90aaf",
              "sha256": "942a3723b2c36d4d2a62c881b4643f67860e63bb39ba87cdda55d0a10da7712b",
              "rebuild": "python -m tools.research.a6700_cp_backup_overlay make-mapb --base <...-6cB.bin> "
                         "--ids 300a5,300a6,300a7,300a8,30101,3015e,f90aa0,f90aa3,f90aa4,f90aa5,f90aa6,"
                         "f90aa7,f90aa8,f90aa9,f90aaa,f90aab,f90aac,f90aad,f90aae,f90aaf --grow-block0 "
                         "--out <...-6cB-ms-lg.bin> (E9772)"},
    # E9871 [A]: ms-lg in the slot-ring layout (map A = the volume's block b, which is byte-identical to the stock
    # block 1; map B = the ms-lg block a). The firmware has no block-selection rule (E9233 section 4); only this
    # layout makes map A agree with the volume's own placement manifest (0xFA0009 = 0x8_09108000 = bonobo.bin).
    # Every id the ms-lg block a took from map B is native in block b (E9871 blockdiff). Cold lineage e9871c-*.
    "ms-lg-ring": {"file": "Backup-caminit-overlay-6c7b-mapB-g29a-tp-lif-l5-ld-6cB-ms-lg-ring.bin",
                   "ring_of": "ms-lg",
                   "sha256": "fa09b0141e09b4399dada2226ab75955119230a34c302e0235c62126e960a337",
                   "rebuild": "python -m tools.research.cp_volume slot <...-6cB-ms-lg.bin> ring --out "
                              "<...-6cB-ms-lg-ring.bin> (E9871)"},
    "6cB": {"file": "Backup-caminit-overlay-6c7b-mapB-g29a-tp-lif-l5-ld-6cB.bin",
            "sha256": "a8736fb2bf47d847371db95742e47d877b78179a9e01583374e71eb92d301056",
            "rebuild": "python -m tools.research.a6700_cp_backup_overlay repin-mapb --base <...-l5-ld.bin> (E9513)"},
}
#: E9871: the default is ms-lg in the slot-ring layout (the cold lineage e9871c-*); ms-lg stays selectable.
DEFAULT_BACKUP = "ms-lg-ring"
#: Rung name prefixes saved with the previous Backup (``6cB``); with ``ms`` they are refused by name.
OLD_BACKUP_RUNG_PREFIXES = ("e9590", "f085-", "f142-", "e9768-e")
#: Rung name prefixes saved with the Backup ``ms``; with another Backup they are refused by name.
MS_BACKUP_RUNG_PREFIXES = ("e9768k-", "e9770r-", "e9771r-")


def backup_path(name: str, repo: Path = ROOT) -> Path:
    return Path(repo) / "artifacts" / BACKUP_DIR / BACKUPS[name]["file"]


def backup_identity(path, repo: Path = ROOT) -> Tuple[str, Optional[str]]:
    """``(label, sha256)`` of a CP Backup input: the pinned name (``ms``, ``6cB``) when the file hash matches
    one, else ``custom``. ``sha256`` is None when the file is missing."""
    p = Path(path)
    try:
        h = hashlib.sha256(p.read_bytes()).hexdigest()
    except OSError:
        return "missing", None
    for name, rec in BACKUPS.items():
        if h == rec["sha256"]:
            return name, h
    return "custom", h


def check_backup_name(name: str, repo: Path = ROOT, require: bool = True) -> Path:
    """The pinned Backup ``name`` as a path. A file that exists must match its pin (fail closed); a missing
    file is an error only with ``require`` (launch), a plan and its dry run only show it as missing."""
    if name not in BACKUPS:
        raise SpecError(f"unknown CP Backup {name!r}; pinned: {', '.join(BACKUPS)} (or give a file path)")
    p = backup_path(name, repo)
    label, sha = backup_identity(p)
    if sha is None and not require:
        return p
    if sha is None:
        raise SpecError(f"CP Backup {name} not found: {p}; rebuild with {BACKUPS[name]['rebuild']} "
                        f"(expected sha256 {BACKUPS[name]['sha256']})")
    if sha != BACKUPS[name]["sha256"]:
        raise SpecError(f"CP Backup {name} {p} has sha256 {sha}, the pin is {BACKUPS[name]['sha256']}")
    return p


def default_inputs(repo: Path = ROOT) -> Dict[str, str]:
    art = Path(repo) / "artifacts"
    return {"cp_backup": str(backup_path(DEFAULT_BACKUP, repo)),
            "nor_image": str(art / "tests/a6700-nor-image/nor_flash.bin"),
            "idt_preload": str(art / "a6700-boot/analysis/idt-cam-preload-9315/idt_cam.bin")}


def require_backup(spec: dict) -> None:
    """Launch gate: the run spec's CP Backup file exists (a dry run may name a missing one)."""
    path = spec["inputs"]["cp_backup"]
    if backup_identity(path)[1] is None:
        known = {str(backup_path(n)): n for n in BACKUPS}
        hint = f"; rebuild with {BACKUPS[known[path]]['rebuild']}" if path in known else ""
        raise SpecError(f"CP Backup input not found: {path}{hint}")


def backup_line(spec: dict) -> str:
    """One line naming the CP Backup input and its identity (dry run, run header)."""
    path = spec["inputs"]["cp_backup"]
    label, sha = backup_identity(path)
    return f"CP Backup: {label} sha256 {sha or 'missing'} ({path})"


def new_spec(*, qbin, python, runs, prefix="cosim", pair_root=None, emmc=None, inputs=None, gates=None,
             cp_more="", ap_more="", ap_standins="", rebind=None, strict_identity=False,
             repo: Path = ROOT) -> dict:
    spec = {"schema": SCHEMA, "version": SCHEMA_VERSION, "qbin": str(qbin), "python": str(python),
            "runs": str(runs), "prefix": prefix,
            "pair_root": str(pair_root) if pair_root else None, "emmc": str(emmc) if emmc else None,
            "inputs": dict(default_inputs(repo), **{k: str(v) for k, v in (inputs or {}).items() if v}),
            "gates": {"plugin": None, "cp": None, "ap": None, **(gates or {})},
            "cp_more": cp_more or "", "ap_more": ap_more or "", "ap_standins": ap_standins or "",
            "rebind": {"qemu_sha256": None, "dropped_ap_opts": [], "dropped_cp_args": [],
                       "added_cp_args": [], "added_ap_opts": [], **(rebind or {})},
            "strict_identity": bool(strict_identity)}
    validate(spec)
    return spec


def validate(spec: dict) -> None:
    """Fail-closed shape check; unknown keys are errors (a misspelt key must not be ignored)."""
    if not isinstance(spec, dict) or spec.get("schema") != SCHEMA or spec.get("version") != SCHEMA_VERSION:
        raise SpecError(f"not a {SCHEMA} v{SCHEMA_VERSION} run spec")
    known = {"schema", "version", "qbin", "python", "runs", "prefix", "pair_root", "emmc", "inputs", "gates",
             "cp_more", "ap_more", "ap_standins", "rebind", "strict_identity"}
    extra = sorted(set(spec) - known)
    if extra:
        raise SpecError(f"unknown run spec key(s) {extra}")
    for key in ("qbin", "python", "runs", "prefix"):
        if not isinstance(spec.get(key), str) or not spec[key]:
            raise SpecError(f"run spec: {key} must be a non-empty string")
    for key in ("cp_more", "ap_more", "ap_standins"):
        if not isinstance(spec.get(key), str):
            raise SpecError(f"run spec: {key} must be a string")
    if not isinstance(spec.get("strict_identity"), bool):
        raise SpecError("run spec: strict_identity must be a boolean")
    if set(spec.get("inputs") or {}) != {"cp_backup", "nor_image", "idt_preload"}:
        raise SpecError("run spec: inputs needs exactly cp_backup, nor_image, idt_preload")
    g = spec.get("gates")
    if not isinstance(g, dict) or set(g) != {"plugin", "cp", "ap"}:
        raise SpecError("run spec: gates needs exactly plugin, cp, ap")
    if (g["cp"] or g["ap"]) and not g["plugin"]:
        raise SpecError("run spec: gate files need gates.plugin")
    r = spec.get("rebind")
    if not isinstance(r, dict) or set(r) != set(REBIND_KEYS):
        raise SpecError(f"run spec: rebind needs exactly {list(REBIND_KEYS)}")
    sha = r["qemu_sha256"]
    if sha is not None and not (isinstance(sha, str) and len(sha) == 64 and all(c in "0123456789abcdef" for c in sha)):
        raise SpecError("run spec: rebind.qemu_sha256 must be a full lowercase SHA-256 or null")
    for key in REBIND_KEYS[1:]:
        if not isinstance(r[key], list) or not all(isinstance(t, str) for t in r[key]):
            raise SpecError(f"run spec: rebind.{key} must be a list of strings")
    dropped = [k for k in ("dropped_ap_opts", "dropped_cp_args") if r[k]]
    if dropped and not sha:
        raise SpecError(f"run spec: rebind.{dropped[0]} needs rebind.qemu_sha256 (dropped tokens are waived "
                        "only for a declared binary; a rung's own record carries its dropped tokens)")


def spec_text(spec: dict) -> str:
    return json.dumps(spec, indent=1, sort_keys=True) + "\n"


def spec_sha256(spec: dict) -> str:
    return hashlib.sha256(spec_text(spec).encode()).hexdigest()


def write_spec(spec: dict, path: Path) -> None:
    """Create the spec file (never overwritten: it is the record of what the run was given)."""
    validate(spec)
    with open(path, "x", encoding="utf-8", newline="\n") as fh:
        fh.write(spec_text(spec))


def read_spec(path) -> dict:
    try:
        spec = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SpecError(f"run spec {path}: {exc}") from None
    validate(spec)
    return spec


# --- legacy environment input (deprecated) -----------------------------------------------------------

def _words(text: Optional[str]) -> List[str]:
    return shlex.split(text) if text and text.strip() else []


def _csv(text: Optional[str]) -> List[str]:
    return [t.strip() for t in (text or "").split(",") if t.strip()]


def from_env(environ: dict, load_rung: Optional[str] = None, repo: Path = ROOT) -> Tuple[dict, List[str]]:
    """The environment contract of the former ``a6700_cosim.sh`` as a spec, plus notes.  ``load_rung`` is
    the ``--load-pair`` tag (needed for ``LEGACY_RUNG_QEMU``: its recorded dropped lists come from the
    rung's ``layout-rebind.json``, no longer from a list in the script)."""
    notes = [DEPRECATION]
    qbin = environ.get("QBIN") or ""
    if not qbin or not os.access(qbin, os.X_OK):
        raise SpecError("QBIN must name an executable qemu-system-aarch64")
    home = Path(os.path.expanduser("~"))
    venv = environ.get("A6400_VENV")
    python = environ.get("A6700_PY") or (f"{venv}/bin/python" if venv else str(Path(repo) / "venv/bin/python"))
    gates = {"plugin": environ.get("A6700_GATE_PLUGIN") or None, "cp": None, "ap": None}
    if environ.get("GATES", "0") == "1":
        if not gates["plugin"]:
            raise SpecError("GATES=1 needs A6700_GATE_PLUGIN")
        gates["cp"] = environ.get("CP_GATES") or None
        gates["ap"] = environ.get("AP_GATES") or None
        if not (gates["cp"] or gates["ap"]):
            raise SpecError("GATES=1 needs CP_GATES and/or AP_GATES")
    rebind = {"qemu_sha256": None, "dropped_ap_opts": [], "dropped_cp_args": [],
              "added_cp_args": _words(environ.get("A6700_REBIND_CP_ARGS")),
              "added_ap_opts": _csv(environ.get("A6700_REBIND_AP_OPTS"))}
    legacy = (environ.get("LEGACY_RUNG_QEMU") or environ.get("A6700_REBIND_QEMU") or "").strip().lower() or None
    rebind["qemu_sha256"] = legacy
    if "A6700_REBIND_DROPPED_OPTS" in environ or "A6700_REBIND_DROPPED_CP_ARGS" in environ:
        rebind["dropped_ap_opts"] = _csv(environ.get("A6700_REBIND_DROPPED_OPTS"))
        rebind["dropped_cp_args"] = _words(environ.get("A6700_REBIND_DROPPED_CP_ARGS"))
    elif environ.get("LEGACY_RUNG_QEMU"):
        rebind["dropped_ap_opts"], rebind["dropped_cp_args"], note = recorded_dropped(environ, load_rung, legacy)
        notes.append(note)
    spec = new_spec(qbin=qbin, python=python, runs=environ.get("A6700_RUNS") or str(home / "a6700-runs"),
                    prefix=environ.get("RUNPFX") or "cosim", pair_root=environ.get("A6700_PAIR_ROOT"),
                    emmc=environ.get("A6700_EMMC"),
                    inputs={"cp_backup": environ.get("CP_BACKUP"), "nor_image": environ.get("NOR_IMAGE"),
                            "idt_preload": environ.get("IDT_PRELOAD")},
                    gates=gates, cp_more=environ.get("CP_MORE") or "", ap_more=environ.get("AP_MORE") or "",
                    ap_standins=environ.get("AP_STANDINS") or "", rebind=rebind,
                    strict_identity=environ.get(STRICT_ENV) == "1", repo=repo)
    return spec, notes


def recorded_dropped(environ: dict, rung: Optional[str], rung_sha: Optional[str]) -> Tuple[list, list, str]:
    """(dropped AP options, dropped CP tokens, note) of a rung's record, for ``LEGACY_RUNG_QEMU``."""
    from tools.research import a6700_layout
    if not rung:
        raise SpecError("LEGACY_RUNG_QEMU needs --load-pair TAG (its recorded rebind is read from the rung)")
    root = Path(os.path.expanduser(environ.get("A6700_PAIR_ROOT") or ROOT / "artifacts/a6700-boot/snapshots/cosim"))
    try:
        rec = a6700_layout.read_record(root / rung)
    except a6700_layout.LayoutError as exc:
        raise SpecError(str(exc)) from None
    if rec is None or rec.get("rung_qemu_sha256") != rung_sha:
        raise SpecError(f"LEGACY_RUNG_QEMU: no {a6700_layout.RECORD} naming binary {str(rung_sha)[:16]} in "
                        f"{root / rung}; record one (python -m tools.research.a6700_layout declare ...) or "
                        "set A6700_REBIND_DROPPED_OPTS / A6700_REBIND_DROPPED_CP_ARGS explicitly")
    return (list(rec.get("dropped_ap_opts") or []), list(rec.get("dropped_cp_args") or []),
            f"LEGACY_RUNG_QEMU: dropped lists read from {root / rung / a6700_layout.RECORD}")


# --- what the run is given ----------------------------------------------------------------------------

def process_env(spec: dict) -> Dict[str, str]:
    """The environment the harness and its runners read (set explicitly; nothing else is exported)."""
    out = {name: spec[key] for key, name in ENV_KEYS.items() if spec.get(key)}
    if spec["gates"]["plugin"]:
        out["A6700_GATE_PLUGIN"] = spec["gates"]["plugin"]
    r = spec["rebind"]
    if r["qemu_sha256"]:
        out[REBIND_ENV["qemu_sha256"]] = r["qemu_sha256"]
        out[REBIND_ENV["dropped_ap_opts"]] = ",".join(r["dropped_ap_opts"])
        out[REBIND_ENV["dropped_cp_args"]] = " ".join(r["dropped_cp_args"])
    # Added opt-in options are honoured under any rebind in effect (declared binary or the rung's record).
    if r["added_cp_args"]:
        out[REBIND_ENV["added_cp_args"]] = " ".join(r["added_cp_args"])
    if r["added_ap_opts"]:
        out[REBIND_ENV["added_ap_opts"]] = ",".join(r["added_ap_opts"])
    if spec["strict_identity"]:
        out[STRICT_ENV] = "1"
    return out


def child_env(spec: dict, environ: dict) -> Dict[str, str]:
    """``environ`` without any variable of the former contract or of a rebind (nothing loose is
    inherited), plus :func:`process_env`."""
    drop = set(LEGACY_ENV) | set(ENV_KEYS.values()) | set(REBIND_ENV.values()) | {STRICT_ENV, "A6700_GATE_PLUGIN"}
    env = {k: v for k, v in environ.items() if k not in drop}
    env.update(process_env(spec))
    return env


def ap_machine_opts(spec: dict) -> Optional[str]:
    """The ``--machine-opts`` value: the harness base list plus the stand-ins; None when no stand-ins."""
    if not spec["ap_standins"]:
        return None
    from tools.research import a6700_link_harness as h
    return f"{h.AP_MACHINE_OPTS},{spec['ap_standins']}"


def harness_argv(spec: dict, run_dir: Path, budget, rest: List[str], spec_path: Optional[Path] = None) -> List[str]:
    i, g = spec["inputs"], spec["gates"]
    cpg = f"--gates {g['cp']} --pc-gate-plugin {g['plugin']} " if g["cp"] else ""
    apg = f"--gates {g['ap']} --pc-gate-plugin {g['plugin']} " if g["ap"] else ""
    argv = [spec["python"], "-m", "tools.research.a6700_link_harness", str(run_dir), "--side", "both",
            "--peer", "protocol", "--timebase", "lockstep", "--quantum-us", "1000"]
    mo = ap_machine_opts(spec)
    if mo:
        argv += ["--machine-opts", mo]
    argv += ["--qemu-timeout", "7200",
             f"--cp-extra=--backup {i['cp_backup']} --mmio-stop off --cp-camtdl-ports 5 --cp-tdlaif-ports 3 "
             f"--cp-ospi-flash {i['nor_image']} --preload 0x9139000={i['idt_preload']} --max-wall 7200 "
             f"{cpg}{spec['cp_more']}",
             f"--ap-extra=--max-wall 7200 --log-level summary {apg}{spec['ap_more']}",
             "--budget", str(budget), "--idle", "0"]
    if spec_path is not None:
        argv += ["--run-spec", str(spec_path)]
    return argv + list(rest)


def scan_marker(path, marker: bytes) -> bool:
    try:
        with open(path, "rb") as fh:
            tail = b""
            while True:
                chunk = fh.read(1 << 22)
                if not chunk:
                    return False
                if marker in tail + chunk:
                    return True
                tail = chunk[-len(marker):]
    except OSError:
        return False


def effective_lines(spec: dict, spec_path: Optional[Path] = None) -> List[str]:
    """Every field of the spec as ``key = value`` lines (F-061: the complete effective option set; an empty
    value that the caller may have meant to fill is flagged)."""
    lines = [f"run spec ({SCHEMA} v{SCHEMA_VERSION}{', ' + str(spec_path) if spec_path else ''}):"]
    for key in ("qbin", "python", "runs", "prefix", "pair_root", "emmc", "strict_identity"):
        lines.append(f"  {key} = {spec[key]!r}")
    for key, value in spec["inputs"].items():
        lines.append(f"  inputs.{key} = {value}")
    lines.append("  " + backup_line(spec))
    for key, value in spec["gates"].items():
        lines.append(f"  gates.{key} = {value!r}")
    for key in ("cp_more", "ap_more", "ap_standins"):
        lines.append(f"  {key} = {spec[key]!r}")
    for key in REBIND_KEYS:
        lines.append(f"  rebind.{key} = {spec['rebind'][key]!r}")
    if spec["rebind"]["qemu_sha256"] and not (spec["rebind"]["dropped_ap_opts"] or spec["rebind"]["dropped_cp_args"]):
        lines.append("  note: rebind names a binary but declares no dropped tokens")
    return lines


# --- the load decision (shown by --dry-run) ------------------------------------------------------------

def load_decision(rung_dir, qbin, spec: dict) -> dict:
    """How the rung would load with ``qbin``: ``{"accepted", "via", "reason", "rung_qemu_sha256",
    "qemu_sha256", "machine_identity"}`` from the rung manifest, the explicit declaration of the spec and the
    rung's ``layout-rebind.json`` (the same rules the snapshot layer applies at load time).  It covers the
    binary and layout identity only; every other pair identity key is compared by the harness at load."""
    from tools.research import a6700_layout
    rung_dir = Path(rung_dir)
    try:
        manifest = json.loads((rung_dir / "pair.manifest.json").read_text(encoding="utf-8"))
        rung_sha = manifest["identity"]["qemu_sha256"]
    except (OSError, ValueError, KeyError) as exc:
        return {"accepted": False, "via": None, "reason": f"unreadable pair manifest in {rung_dir}: {exc}"}
    cur = a6700_layout.sha256_file(qbin)
    out = {"rung_qemu_sha256": rung_sha, "qemu_sha256": cur, "machine_identity": None}
    if cur == rung_sha:
        return dict(out, accepted=True, via="exact-binary", reason="the binary is the one that saved the rung")
    declared = spec["rebind"]["qemu_sha256"]
    if spec["strict_identity"]:
        return dict(out, accepted=False, via=None,
                    reason="strict identity: only the exact rung binary loads (a declared rebind is ignored)")
    if declared == rung_sha:
        return dict(out, accepted=True, via="declared-in-spec",
                    reason="rebind.qemu_sha256 in the run spec names the rung's binary (explicit declaration)")
    bound, reasons = a6700_layout.rung_rebind(rung_dir, rung_sha, qbin, strict=False)
    if bound is None:
        return dict(out, accepted=False, via=None, reason="; ".join(reasons[:6]))
    return dict(out, accepted=True, via=bound.via, reason=bound.reason, machine_identity=bound.machine_identity)


def decision_lines(dec: dict) -> List[str]:
    head = "ACCEPTED" if dec.get("accepted") else "REFUSED (the harness would refuse the load)"
    lines = [f"rung load decision (binary and layout identity): {head} via {dec.get('via')}",
             f"  reason: {dec.get('reason')}"]
    if dec.get("rung_qemu_sha256"):
        lines.append(f"  rung binary sha256 {dec['rung_qemu_sha256']}")
        lines.append(f"  run binary sha256  {dec['qemu_sha256']}  (information when the identity matches)")
    if dec.get("machine_identity"):
        lines.append(f"  machine identity   {dec['machine_identity']}")
    return lines


# --- harness side ---------------------------------------------------------------------------------------

def verify_in_harness(path, environ: dict, qbin) -> dict:
    """``--run-spec`` in the harness: read the spec, check that the process really runs what it names
    (QEMU binary, strict flag, declared rebind) and return ``{"path", "sha256", "spec"}`` for the receipt.
    Anything inconsistent raises :class:`SpecError` (the harness refuses to start)."""
    spec = read_spec(path)
    want = process_env(spec)
    for key, value in want.items():
        if environ.get(key) != value:
            raise SpecError(f"run spec {path}: {key} is {environ.get(key)!r} in the process, the spec says {value!r}")
    if Path(qbin).resolve() != Path(spec["qbin"]).resolve():
        raise SpecError(f"run spec {path}: the harness resolved QEMU {qbin}, the spec names {spec['qbin']}")
    if not spec["strict_identity"] and environ.get(STRICT_ENV) == "1":
        raise SpecError(f"run spec {path}: {STRICT_ENV}=1 in the environment but strict_identity is false")
    for name in REBIND_ENV.values():
        if name not in want and environ.get(name):
            raise SpecError(f"run spec {path}: {name} is set in the environment but not declared in the spec")
    return {"path": str(Path(path).resolve()), "sha256": spec_sha256(spec), "spec": spec}


# --- launcher ---------------------------------------------------------------------------------------------

def launch(spec: dict, name: str, budget, rest: List[str], *, spec_path: Optional[Path] = None,
           environ: Optional[dict] = None) -> int:
    """Start the harness for run ``<runs>/<prefix>-<name>`` and wait for it (what ``a6700_cosim.sh`` did)."""
    validate(spec)
    environ = dict(os.environ if environ is None else environ)
    qbin = spec["qbin"]
    if not os.access(qbin, os.X_OK):
        raise SpecError("qbin must name an executable qemu-system-aarch64")
    if not scan_marker(qbin, DEFON_MARKER):
        raise SpecError("the QEMU binary predates E9605 (no default-on hardware models): this launcher would "
                        "run with them off")
    runs = Path(spec["runs"])
    runs.mkdir(parents=True, exist_ok=True)
    rd = runs / f"{spec['prefix']}-{name}"
    if spec_path is None:
        spec_path = rd.with_name(rd.name + SPEC_SUFFIX)
        if not spec_path.exists():
            write_spec(spec, spec_path)
        elif read_spec(spec_path) != spec:
            raise SpecError(f"{spec_path} exists with other content (run names are used once)")
    argv = harness_argv(spec, rd, budget, rest, spec_path)
    env = child_env(spec, environ)
    pids = rd.with_name(rd.name + ".pids")
    with open(pids, "w", encoding="utf-8") as fh:
        fh.write(f"start {datetime.now().astimezone().isoformat(timespec='seconds')} qbin {qbin} "
                 f"run_spec {spec_path}\n")
    with open(rd.with_name(rd.name + ".out"), "w", encoding="utf-8") as out:
        proc = subprocess.Popen(argv, cwd=str(ROOT), env=env, stdin=subprocess.DEVNULL, stdout=out,
                                stderr=subprocess.STDOUT, start_new_session=True)

        def _forward(signum, _frame):
            try:
                proc.send_signal(signum)
            except OSError:
                pass
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, _forward)
        rc = proc.wait()
    with open(pids, "a", encoding="utf-8") as fh:
        fh.write(f"end {datetime.now().astimezone().isoformat(timespec='seconds')} rc {rc}\n")
    return rc


def _load_pair_tag(rest: List[str]) -> Optional[str]:
    for i, a in enumerate(rest):
        if a == "--load-pair" and i + 1 < len(rest):
            return rest[i + 1]
        if a.startswith("--load-pair="):
            return a.split("=", 1)[1]
    return None


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for cmd in ("launch", "from-env"):
        p = sub.add_parser(cmd)
        if cmd == "launch":
            p.add_argument("spec")
        p.add_argument("name")
        p.add_argument("budget")
        p.add_argument("rest", nargs=argparse.REMAINDER)
    sh = sub.add_parser("show")
    sh.add_argument("spec")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "show":
            print("\n".join(effective_lines(read_spec(args.spec), Path(args.spec))))
            return 0
        if args.cmd == "launch":
            spec = read_spec(args.spec)
            return launch(spec, args.name, args.budget, args.rest, spec_path=Path(args.spec))
        spec, notes = from_env(dict(os.environ), _load_pair_tag(args.rest))
        for n in notes:
            print(f"a6700_runspec: DEPRECATED: {n}", file=sys.stderr)
        return launch(spec, args.name, args.budget, args.rest)
    except SpecError as exc:
        print(f"a6700_runspec: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
