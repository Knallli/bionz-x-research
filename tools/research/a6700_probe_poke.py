"""Fenced what-if forks for ``a6700_gate_run --probe-poke`` (RE pipeline review, Recommendation 4).

A probe run loads the ``probe_poke`` TCG plugin (emulators ``qemu-a6700/tools/probe_poke.c``), which writes
guest memory or a register once, at the Nth execution of a gate PC, and logs every poke. A probe tests
whether a hypothesis is sufficient ("if [[fb+4]+0x30] is 0 at the next execute, is 0x0119 released, and
what blocks next?") and shows the next blocker. A probe result is never a fidelity result, never a model,
never a rung and never evidence of firmware behaviour; ``probe_fence`` makes the other tools refuse it.

Poke file (``--probe-poke FILE``), one poke per line, ``#`` starts a comment::

    side=cp at=LABEL|0xVA hit=N mem=ADDR:LEN=HEX [ptr=4|8] [name=NAME]
    side=ap at=LABEL|0xVA hit=N reg=REGNAME=HEXVALUE        [name=NAME]

``at=LABEL`` names an ``abs`` gate of that side's gate file; ``at=0xVA`` is a guest PC. ``hit=N`` acts at
the Nth execution (1-based), once. ``ADDR`` is ``0xVA`` or ``REG[+-OFF]``, optionally followed by pointer
steps ``@[+-]OFF`` (each loads a ``ptr=``-byte pointer at the current address and adds OFF), e.g.
``mem=r4+0x4@+0x30:4=00000000 ptr=4`` writes four zero bytes at ``[[r4+4]+0x30]``. HEX is the
little-endian byte string. The CP's AArch32 register view (``patch_gdb_aa32_view.py``) refuses writes, and
the plugin API has no other register write path for it, so ``side=cp ... reg=`` is refused at parse time;
use ``mem=`` pokes there.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from project_paths import PROJECT_ROOT, emulator_dir
from tools.research import probe_fence

PLUGIN_NAME = "libprobe_poke.so"
PLUGIN_ENV = "A6700_PROBE_PLUGIN"
TREE_ENV = "A6700_QEMU_TREE"
BUILD_SCRIPT = "build_plugin.sh"
PLUGIN_STORE = PROJECT_ROOT / "artifacts" / "a6700-boot" / "plugins"
MAX_POKES = 32           # probe_poke.c MAX_POKES
MAX_LEN = 64             # probe_poke.c MAX_LEN
MAX_STEPS = 4            # probe_poke.c MAX_STEPS
SIDES = ("cp", "ap")
NUM = r"(?:0[xX][0-9a-fA-F]+|[0-9]+)"
ADDR_RE = re.compile(rf"(?:0[xX][0-9a-fA-F]{{1,16}}|[A-Za-z_][A-Za-z0-9_]{{0,10}}(?:[+-]{NUM})?)"
                     rf"(?:@(?:[+-]{NUM})?){{0,{MAX_STEPS}}}")
MEM_RE = re.compile(rf"({ADDR_RE.pattern}):({NUM})=([0-9a-fA-F]+)")
REG_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]{0,10})=(?:0[xX])?([0-9a-fA-F]{1,16})")
NAME_RE = re.compile(r"[A-Za-z0-9_.\-]{1,47}")
POKE_LINE_RE = re.compile(r"^POKE (.*)$")


class ProbeError(Exception):
    """A poke file or probe setup problem (refused before launch)."""


@dataclass
class Poke:
    side: str
    name: str
    at: str
    va: int
    hit: int
    kind: str            # mem | reg
    spec: str            # mem=... or reg=...
    ptr: Optional[int] = None
    line: int = 0

    def plugin_line(self) -> str:
        extra = f" ptr={self.ptr}" if self.ptr else ""
        return f"{self.name} abs {self.va:x} hit={self.hit} {self.spec}{extra}"


@dataclass
class ProbeSetup:
    source: str
    sha256: str
    pokes: List[Poke]
    plugin: Path
    plugin_sha256: Optional[str]
    files: Dict[str, Path] = field(default_factory=dict)     # side -> plugin poke file
    logs: Dict[str, Path] = field(default_factory=dict)      # side -> plugin output
    marker: Optional[Path] = None                            # <stem>.PROBE


def parse_poke_text(text: str, gate_vas: Dict[str, Dict[str, int]], source: str = "pokes"
                    ) -> Tuple[List[Poke], List[str]]:
    """Parse a user poke file; ``gate_vas`` maps side -> abs gate label -> VA. Returns (pokes, errors)."""
    pokes: List[Poke] = []
    errors: List[str] = []
    for lineno, raw in enumerate(text.splitlines(), 1):
        body = raw.split("#", 1)[0].strip()
        if not body:
            continue
        where = f"{source}:{lineno}"
        kv: Dict[str, str] = {}
        bad = False
        for tok in body.split():
            if "=" not in tok:
                errors.append(f"{where}: token {tok!r} is not key=value")
                bad = True
                continue
            k, v = tok.split("=", 1)
            if k in kv:
                errors.append(f"{where}: {k}= given twice")
                bad = True
            kv[k] = v
        unknown = set(kv) - {"side", "at", "hit", "mem", "reg", "ptr", "name"}
        if unknown:
            errors.append(f"{where}: unknown key(s) {', '.join(sorted(unknown))}")
            bad = True
        side = kv.get("side")
        if side not in SIDES:
            errors.append(f"{where}: side= must be cp or ap")
            bad = True
        hit = kv.get("hit", "")
        if not re.fullmatch(r"[1-9][0-9]*", hit):
            errors.append(f"{where}: hit=N (N >= 1) is required")
            bad = True
        at = kv.get("at", "")
        va: Optional[int] = None
        if re.fullmatch(r"0[xX][0-9a-fA-F]{1,16}", at):
            va = int(at, 16)
        elif at and side in SIDES:
            va = gate_vas.get(side, {}).get(at)
            if va is None:
                errors.append(f"{where}: at={at} is not an abs gate label of the {side} gate file "
                              "(give a label of --gates-" + side + " or a hex PC)")
                bad = True
        else:
            errors.append(f"{where}: at=LABEL or at=0xVA is required")
            bad = True
        if ("mem" in kv) == ("reg" in kv):
            errors.append(f"{where}: exactly one of mem= or reg= is required")
            bad = True
        ptr = None
        if "ptr" in kv:
            if kv["ptr"] not in ("4", "8"):
                errors.append(f"{where}: ptr= must be 4 or 8")
                bad = True
            else:
                ptr = int(kv["ptr"])
        kind, spec = "", ""
        if "mem" in kv:
            kind, spec = "mem", "mem=" + kv["mem"]
            m = MEM_RE.fullmatch(kv["mem"])
            if not m:
                errors.append(f"{where}: mem= must be ADDR:LEN=HEX (ADDR 0xVA or REG[+-OFF], @OFF steps)")
                bad = True
            else:
                length = int(m.group(2), 0)
                if not 1 <= length <= MAX_LEN:
                    errors.append(f"{where}: mem= length {length} outside 1..{MAX_LEN}")
                    bad = True
                elif len(m.group(3)) != 2 * length:
                    errors.append(f"{where}: mem= data has {len(m.group(3)) // 2} byte(s), length says {length}")
                    bad = True
                if "@" in m.group(1) and ptr is None:
                    errors.append(f"{where}: pointer steps (@) need ptr=4 or ptr=8")
                    bad = True
        elif "reg" in kv:
            kind, spec = "reg", "reg=" + kv["reg"]
            m = REG_RE.fullmatch(kv["reg"])
            if not m:
                errors.append(f"{where}: reg= must be REGNAME=HEXVALUE")
                bad = True
            elif side == "cp":
                errors.append(f"{where}: reg= is not supported on the CP: its AArch32 register view is "
                              "read-only (patch_gdb_aa32_view.py refuses writes), so the poke could not take "
                              "effect; poke memory instead with mem=ADDR:LEN=HEX")
                bad = True
            elif m.group(1) in ("pc", "r15"):
                errors.append(f"{where}: the program counter cannot be poked")
                bad = True
        name = kv.get("name") or f"poke{len(pokes) + 1}"
        if not NAME_RE.fullmatch(name):
            errors.append(f"{where}: name= letters, digits and _ . - only (at most 47)")
            bad = True
        if not bad and va is not None:
            pokes.append(Poke(side=side, name=name, at=at, va=va, hit=int(hit), kind=kind, spec=spec,
                              ptr=ptr, line=lineno))
    if not pokes and not errors:
        errors.append(f"{source}: no poke lines")
    if len(pokes) > MAX_POKES:
        errors.append(f"{source}: {len(pokes)} pokes; the plugin holds at most {MAX_POKES}")
    names = [p.name for p in pokes]
    for n in sorted({n for n in names if names.count(n) > 1}):
        errors.append(f"{source}: poke name {n} used twice")
    return pokes, errors


def _sha(path: Path) -> Optional[str]:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def check_fences(*, run_dir_name: str, name: str, save_args: List[str], probe: bool,
                 extra_env: Dict[str, str]) -> None:
    """The tool-side fences. Raises ProbeError."""
    loaded = probe_fence.argv_is_probe(v for v in extra_env.values() if v)
    if not probe:
        if loaded:
            raise ProbeError("FENCE: the probe_poke plugin appears in CP_MORE/AP_MORE of a run without "
                             "--probe-poke; the probe plugin is loaded only by --probe-poke on a probe-* run")
        return
    if not name.startswith("probe-"):
        raise ProbeError(f"FENCE: --probe-poke needs a run name starting with probe- (got {name!r})")
    if not probe_fence.is_probe_name(run_dir_name):
        raise ProbeError(f"FENCE: run directory {run_dir_name!r} is not recognisable as a probe run")
    if save_args:
        raise ProbeError("FENCE: --probe-poke refuses pair saves and rolling rungs (--save-tag, --save-from, "
                         "--save-every, --save-keep): a probe run never makes a rung")
    if loaded:
        raise ProbeError("FENCE: CP_MORE/AP_MORE already name the probe plugin; give pokes only through "
                         "--probe-poke")


def setup(poke_path: Path, gate_files: dict, *, gate_plugin: Optional[Path], environ: Dict[str, str],
          stem: Path, qbin: Optional[Path] = None, preset_tree: Optional[str] = None) -> ProbeSetup:
    """Parse the poke file against the gate files and resolve the plugin. Writes nothing."""
    try:
        text = poke_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ProbeError(f"--probe-poke {poke_path}: {exc}") from None
    gate_vas = {side: {g.name: g.va for g in gf.gates if g.kind == "abs"} for side, gf in gate_files.items()}
    pokes, errors = parse_poke_text(text, gate_vas, str(poke_path))
    if errors:
        raise ProbeError("poke file rejected before launch:\n  " + "\n  ".join(errors))
    plugin = resolve_plugin(environ, gate_plugin, qbin=qbin, preset_tree=preset_tree)
    ps = ProbeSetup(source=str(poke_path), sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
                    pokes=pokes, plugin=plugin, plugin_sha256=_sha(plugin))
    for side in SIDES:
        if any(p.side == side for p in pokes):
            ps.files[side] = stem.with_name(f"{stem.name}.{side}_pokes.txt")
            ps.logs[side] = stem.with_name(f"{stem.name}.{side}.pokes.log")
    ps.marker = stem.with_name(stem.name + ".PROBE")
    return ps


BIN_MANIFEST = "tree.json"


def tree_from_bin_manifest(qbin: Path, environ: Optional[Dict[str, str]] = None) -> Optional[Path]:
    """F-113: the QEMU tree named by ``tree.json`` beside a binary frozen under ``<build root>/bins/<id>/``
    (written by ``build_qemu.sh`` with ``A6700_BIN_ID``). ``tree`` is relative to the build root, i.e. the
    parent of ``bins/``. None when there is no manifest; ProbeError when it names a missing tree."""
    qbin = Path(qbin).expanduser()
    for exe in dict.fromkeys((qbin, qbin.resolve())):
        manifest = exe.parent / BIN_MANIFEST
        if not manifest.is_file():
            continue
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            rel = data["tree"]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise ProbeError(f"{manifest} is not a bin tree manifest ({exc}); rebuild the bin with "
                             "A6700_BIN_ID=<id> sh <emulators>/emulators/qemu-a6700/build_qemu.sh <tree>") from None
        root = exe.parent.parent.parent              # <build root>/bins/<id>/qemu-system-aarch64
        tree = (root / rel).resolve()
        if not (tree / "include" / "plugins" / "qemu-plugin.h").is_file():
            # The tree was removed by a6700_store_gc --trees: any kept tree with the same plugin header
            # builds the same plugin (the manifest records the header hash).
            want = data.get("qemu_plugin_h_sha256")
            for cand in sorted(root.glob("*/qemu-*")) + sorted(root.glob("*/tree/qemu-*")):
                header = cand / "include" / "plugins" / "qemu-plugin.h"
                if want and header.is_file() and _file_sha(header) == want:
                    return cand.resolve()
            raise ProbeError(f"{manifest} names tree {rel!r} (resolved {tree}), which has no "
                             "include/plugins/qemu-plugin.h; restore that tree or set " + TREE_ENV)
        return tree
    return None


def _is_tree(path: Path) -> bool:
    return (path / "include" / "plugins" / "qemu-plugin.h").is_file()


def _file_sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tree_from_build_record(qbin: Path, preset_tree: Optional[str] = None) -> Optional[Path]:
    """F-126 for binaries frozen before ``tree.json``: under ``<build root>/bins/<id>/``, the preset's
    ``tree`` (relative to the build root), else a build record ``<build root>/<id without -sha8>/`` holding
    ``tree/qemu-*/`` or ``qemu-*/``. A candidate counts only when its ``build/qemu-system-aarch64`` has the
    same SHA-256 as ``qbin`` (the binary was built there), so a stale or rebuilt tree is never used."""
    exe = Path(qbin).expanduser().resolve()
    if exe.parent.parent.name != "bins" or not exe.is_file():
        return None
    root = exe.parent.parent.parent
    cands: List[Path] = []
    if preset_tree:
        cands.append(root / preset_tree)
    rec = root / re.sub(r"-[0-9a-f]{8}$", "", exe.parent.name)
    if rec.is_dir():
        cands += sorted(rec.glob("tree/qemu-*")) + sorted(rec.glob("qemu-*"))
    want = None
    for cand in cands:
        built = cand / "build" / exe.name
        if _is_tree(cand) and built.is_file():
            want = want or _file_sha(exe)
            if _file_sha(built) == want:
                return cand.resolve()
    return None


def find_tree(environ: Dict[str, str], qbin: Optional[Path] = None, preset_tree: Optional[str] = None) -> Path:
    """The QEMU source tree the probe plugin is built against: ``A6700_QEMU_TREE``, else the tree named by
    the ``tree.json`` manifest beside ``qbin`` (F-113), else the tree that holds ``qbin``
    (``<tree>/build/qemu-system-aarch64``), else the preset's tree or the build record whose built binary
    equals ``qbin`` (F-126). One named error otherwise."""
    if environ.get(TREE_ENV):
        tree = Path(environ[TREE_ENV]).expanduser()
        if not (tree / "include" / "plugins" / "qemu-plugin.h").is_file():
            raise ProbeError(f"{TREE_ENV}={tree} is not a QEMU tree (no include/plugins/qemu-plugin.h); create "
                             "one with: bash <emulators>/emulators/qemu-a6700/build_qemu.sh <qemu-11.1.x source> <dir>")
        return tree
    if qbin is not None:
        tree = tree_from_bin_manifest(Path(qbin), environ)
        if tree is not None:
            return tree
        for cand in Path(qbin).expanduser().resolve().parents:
            if (cand / "include" / "plugins" / "qemu-plugin.h").is_file():
                return cand
        tree = tree_from_build_record(Path(qbin), preset_tree)
        if tree is not None:
            return tree
    raise ProbeError(f"no QEMU source tree for the probe plugin: the run binary {qbin} has no {BIN_MANIFEST} "
                     "beside it, is not inside a tree, and no preset tree or build record holds a build of it; "
                     f"write <build root>/bins/<id>/{BIN_MANIFEST} with {{\"schema\": \"a6700-bin-tree\", "
                     "\"schema_version\": 1, \"tree\": \"<tree relative to the build root>\"}, refreeze it with A6700_BIN_ID=<id> sh "
                     "<emulators>/emulators/qemu-a6700/build_qemu.sh <qemu-11.1.x tree> <dir> (writes the "
                     f"manifest), or set {TREE_ENV} to the QEMU 11.1 tree the binary was built from")


def ensure_ready(environ: Optional[Dict[str, str]] = None, *, qbin: Optional[Path] = None,
                 pair_root: Optional[Path] = None, rung: Optional[str] = None, build=subprocess.run,
                 preset_tree: Optional[str] = None) -> Path:
    """Setup for probe runs (callable from a bootstrap): check the rung, build the probe plugin on first use
    with ``qemu-a6700/build_plugin.sh`` into ``artifacts/a6700-boot/plugins/probe-<tree id>/``, return its path.
    A missing input stops with a message naming the input and the command that creates it."""
    environ = dict(os.environ if environ is None else environ)
    if rung is not None and pair_root is not None and not (Path(pair_root) / rung / "pair.manifest.json").is_file():
        raise ProbeError(f"pair rung {rung!r} missing: no {Path(pair_root) / rung / 'pair.manifest.json'}; set "
                         "A6700_PAIR_ROOT to the rung store, or create the rung with a6700_gate_run --rung <base> "
                         f"--save-tag {rung} --save-from EPOCH (a non-probe run)")
    if environ.get(PLUGIN_ENV):
        plugin = Path(environ[PLUGIN_ENV]).expanduser()
        if not plugin.is_file():
            raise ProbeError(f"{PLUGIN_ENV}={plugin} does not exist; unset it to build the plugin automatically")
        return plugin
    tree = find_tree(environ, qbin, preset_tree)
    header = (tree / "include" / "plugins" / "qemu-plugin.h").read_bytes()
    out_dir = PLUGIN_STORE / f"probe-{hashlib.sha256(header).hexdigest()[:12]}"
    plugin = out_dir / PLUGIN_NAME
    script = emulator_dir("qemu-a6700", env=environ) / BUILD_SCRIPT
    source = script.parent / "tools" / "probe_poke.c"
    if not source.is_file():
        raise ProbeError(f"probe plugin source missing: {source}; clone AlphaPrism-dev/emulators beside this "
                         "checkout or set ALPHAPRISM_EMULATORS")
    if plugin.is_file() and plugin.stat().st_mtime >= source.stat().st_mtime:
        return plugin
    res = build(["bash", str(script), str(tree), "probe_poke", str(out_dir)], capture_output=True, text=True)
    if res.returncode != 0 or not plugin.is_file():
        raise ProbeError(f"probe plugin build failed: bash {script} {tree} probe_poke {out_dir}\n"
                         + (res.stderr or "")[-2000:])
    return plugin


def resolve_plugin(environ: Dict[str, str], gate_plugin: Optional[Path] = None,
                   qbin: Optional[Path] = None, preset_tree: Optional[str] = None) -> Path:
    """``A6700_PROBE_PLUGIN``, else a probe plugin beside the gate plugin, else ``ensure_ready`` builds one."""
    if not environ.get(PLUGIN_ENV) and gate_plugin is not None:
        beside = Path(gate_plugin).with_name(PLUGIN_NAME)
        if beside.is_file():
            return beside
    return ensure_ready(environ, qbin=qbin or (Path(environ["QBIN"]) if environ.get("QBIN") else None),
                        preset_tree=preset_tree)


def runner_tokens(ps: ProbeSetup, side: str, run_dir_name: str) -> str:
    """The runner ``--qemu-arg`` tokens that load the probe plugin on one side (CP_MORE / AP_MORE text)."""
    arg = f"{ps.plugin},pokes={ps.files[side]},run={run_dir_name},out={ps.logs[side]}"
    if any(c.isspace() or c == "'" or c == '"' for c in arg):
        raise ProbeError(f"probe plugin argument has whitespace or quotes: {arg}")
    return f"--qemu-arg=-plugin --qemu-arg={arg}"


def marker_record(ps: ProbeSetup, run_dir: Path) -> dict:
    return {"stamp": probe_fence.PROBE_STAMP, "probe": True, "run_dir": str(run_dir),
            "poke_file": ps.source, "poke_sha256": ps.sha256, "plugin": str(ps.plugin),
            "plugin_sha256": ps.plugin_sha256,
            "pokes": [{"side": p.side, "name": p.name, "at": p.at, "va": f"0x{p.va:x}", "hit": p.hit,
                       "spec": p.spec, "ptr": p.ptr} for p in ps.pokes],
            "record_sentence": probe_fence.RECORD_SENTENCE}


def write_files(ps: ProbeSetup, run_dir: Path) -> None:
    """Create the plugin poke files and the ``<stem>.PROBE`` marker (exclusive create)."""
    for side, path in ps.files.items():
        with open(path, "x", encoding="utf-8") as fh:
            fh.write(f"# {probe_fence.PROBE_STAMP} generated from {ps.source} (sha256 {ps.sha256})\n")
            for p in ps.pokes:
                if p.side == side:
                    fh.write(p.plugin_line() + "\n")
    with open(ps.marker, "x", encoding="utf-8") as fh:
        fh.write(json.dumps(marker_record(ps, run_dir), indent=1, sort_keys=True) + "\n")


def mark_run_dir(run_dir: Path, ps_or_marker) -> None:
    """Copy the marker into the run directory (``<run>/PROBE``) once it exists."""
    src = ps_or_marker.marker if isinstance(ps_or_marker, ProbeSetup) else Path(ps_or_marker)
    if run_dir.is_dir() and src and src.is_file() and not (run_dir / probe_fence.PROBE_MARKER).exists():
        (run_dir / probe_fence.PROBE_MARKER).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")


def parse_poke_log(lines) -> dict:
    """POKE/POKESTEP/PROBE/POKEEXIT lines of one side's plugin output."""
    out = {"header": None, "pokes": [], "steps": [], "exit": None}
    for line in lines:
        line = line.rstrip("\n")
        head, _, rest = line.partition(" ")
        fields = dict(tok.split("=", 1) for tok in rest.split() if "=" in tok)
        if head == "POKE":
            out["pokes"].append(fields)
        elif head == "POKESTEP":
            out["steps"].append(fields)
        elif head == "PROBE":
            out["header"] = fields
        elif head == "POKEEXIT":
            out["exit"] = fields
    return out


def receipt(stem: Path, run_dir: Path, epoch_at=None) -> Optional[dict]:
    """The probe block of the run summary, or None when the run is not a probe run.

    ``epoch_at(side, icount, total)`` maps a plugin icount to the approximate epoch (gate_run.epoch_index)."""
    marker = stem.with_name(stem.name + ".PROBE")
    if not marker.is_file():
        return None
    try:
        rec = json.loads(marker.read_text(encoding="utf-8"))
    except ValueError:
        rec = {"probe": True, "stamp": probe_fence.PROBE_STAMP, "marker_error": "not JSON"}
    applied: List[dict] = []
    for side in SIDES:
        log = stem.with_name(f"{stem.name}.{side}.pokes.log")
        if not log.is_file():
            continue
        parsed = parse_poke_log(log.read_text(encoding="utf-8", errors="replace").splitlines())
        total = None
        if parsed["exit"] and parsed["exit"].get("total_icount", "").isdigit():
            total = int(parsed["exit"]["total_icount"])
        for p in parsed["pokes"]:
            row = dict(p, side=side)
            if epoch_at is not None and p.get("icount", "").isdigit():
                row["epoch_approx"] = epoch_at(side, int(p["icount"]), total)
            applied.append(row)
        rec.setdefault("logs", {})[side] = {"path": str(log), "exit": parsed["exit"], "steps": parsed["steps"]}
    rec["applied"] = applied
    rec["not_applied"] = [p["name"] for p in rec.get("pokes", [])
                          if not any(a.get("name") == p["name"] for a in applied)]
    rec["probe"] = True
    return rec


def report_lines(rec: Optional[dict]) -> List[str]:
    if not rec:
        return []
    lines = [f"PROBE RUN ({probe_fence.PROBE_STAMP}): hypothesis test only, never evidence, a model or a rung",
             f"  poke file {rec.get('poke_file')} sha256 {str(rec.get('poke_sha256'))[:16]}..; "
             f"plugin sha256 {str(rec.get('plugin_sha256'))[:16]}.."]
    for a in rec.get("applied", []):
        val = (f"addr={a.get('addr')} old={a.get('old')} new={a.get('new')}" if a.get("kind") == "mem"
               else f"reg={a.get('reg')} old={a.get('old')} new={a.get('new')}")
        lines.append(f"  POKE {a.get('side')} {a.get('name')} pc={a.get('pc')} hit={a.get('hit')} "
                     f"icount={a.get('icount')} ~epoch {a.get('epoch_approx', '?')} {val} ok={a.get('ok')}"
                     + (f" reason={a['reason']}" if a.get("reason") else ""))
    for n in rec.get("not_applied", []):
        lines.append(f"  NOT APPLIED: {n} (its gate did not reach the requested hit in the window)")
    lines.append(f"  record sentence: {probe_fence.RECORD_SENTENCE}")
    return lines
