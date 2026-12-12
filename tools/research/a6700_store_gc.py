"""Storage retention for ILCE-6700 co-sim runs, pair rungs and private QEMU build trees (E9583).

Python justification: filesystem policy glue called by the Python run harness (``a6700_gate_run``).

Co-sim runs leave multi-GB qcow2 overlays and trace binaries in every run directory, every pair rung
holds 2-13 GB and every private QEMU tree about 1.4 GB.  This tool applies one fixed rule and never
touches anything else.  It is dry run by default (``--apply`` deletes), and every root has a default
(no arguments needed): runs ``A6700_RUNS`` or ``~/a6700-runs``, rungs ``project_paths.a6700_pair_root()``
(``A6700_PAIR_ROOT``, else ``<store>/cosim``), build root ``A6700_QEMU_BUILD`` or ``~/qemu-a6700-build``.

* **Run directories**: the big files (every ``*.qcow2``, every ``*.bin`` of 1 MiB or more: ``lastw.bin``,
  ``irq.bin``, ``sends.bin`` ...) of all but the newest ``--keep-run-disks`` (default 10) runs are deleted.
  Never deleted: logs, gate logs, run specs, summaries and every small file (they are the evidence); the
  big files of a run that a pinned rung or a preset names (the run that saved the rung, or a run name in
  ``PINNED``); a live run (any file written in the last 30 minutes).  Pinned runs do not use up slots.
* **Rungs** (``<root>/<tag>/pair.manifest.json``): grouped by family (the tag without ``-e<epoch>``); per
  family the newest ``--keep-rungs`` (default 3) stay, and all rungs of the family of the newest rung.
  Never deleted: tags in ``<root>/PINNED`` or ``--pin``, rungs named by a preset of
  ``a6700_gate_run.PRESETS`` (tag or ``<family>-e..`` pattern), rungs another kept rung's
  ``layout-rebind.json`` / ``pair.manifest.json`` names, rungs written in the last 30 minutes and rungs
  saved by a live run.
* **Build trees** (``--trees``): a private tree is ``<build root>/<name>/qemu-*/hw/arm/virt.c``.  Kept:
  ``bins/`` (frozen binaries run without their tree), base trees (``src``, ``q<ver>``, ``--keep-tree``),
  the newest tree by mtime, the trees named by the newest frozen binary's ``tree.json`` and by the
  presets using it, trees named in ``docs/a6700-cp/NEXT_SESSION.md``, and trees built in the last 30
  minutes.  Everything else is deleted.  Deleting a tree loses only rebuild time: a frozen binary does
  not read it and its probe/trace plugins are prebuilt under ``artifacts/a6700-boot/plugins``; a
  plugin *rebuild* for such a binary falls back to a kept tree with the same ``qemu-plugin.h`` hash.
* ``--ensure-free GB``: fail (exit 3) when a root's filesystem (or any ``--free-path``) has less free
  space after the rule.  A sparse loop image or VM disk reports its virtual size: pass the drive that
  holds it (``/mnt/c`` in WSL, the default of :func:`auto_retention`).

Sizes of a dry run are *apparent* (a reflink copy counts fully).  ``--apply`` prints the real
free-space delta of each filesystem.  :func:`auto_retention` is what the harness calls before a run.
Run from the repository root: ``python -m tools.research.a6700_store_gc [--trees] [--apply]``.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Iterable, Optional

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import project_paths  # noqa: E402

KEEP_RUN_DISKS = 10
KEEP_RUNGS = 3
ACTIVE_MINUTES = 30
DEFAULT_FREE_GB = 100.0
BIG_BIN_BYTES = 1 << 20
EPOCH_RE = re.compile(r"^(?P<family>.+)-e(?P<epoch>\d+)$")
TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
PRESET_SOURCE = ROOT / "tools" / "research" / "a6700_gate_run.py"
NEXT_SESSION = ROOT / "docs" / "a6700-cp" / "NEXT_SESSION.md"
COMPACT_HINT = "compact the WSL disk: scripts/compact_wsl_disk.ps1 (needs WSL stopped)"
#: Base-tree directory names under the build root (never deleted): the pristine source and q<version>.
BASE_TREE_RE = re.compile(r"^(src|q\d[\d.]*[a-z]?)$")


def _size(p: Path) -> int:
    if p.is_file():
        return p.stat().st_size
    total = 0
    for dirpath, _, files in os.walk(p):
        for name in files:
            try:
                total += os.lstat(os.path.join(dirpath, name)).st_size
            except OSError:
                pass
    return total


def _newest_mtime(d: Path) -> float:
    newest = d.stat().st_mtime
    for dirpath, dirs, files in os.walk(d):
        for name in files + dirs:
            try:
                newest = max(newest, os.lstat(os.path.join(dirpath, name)).st_mtime)
            except OSError:
                pass
    return newest


def _tokens(text: str) -> set[str]:
    return {t.rstrip(".") for t in TOKEN_RE.findall(text)}


def preset_tokens(source: Path = PRESET_SOURCE) -> set[str]:
    """Tokens of the ``PRESETS`` block of ``a6700_gate_run.py`` (rung tags, run names, tree names)."""
    try:
        text = source.read_text(encoding="utf-8")
    except OSError:
        return set()
    start = text.find("PRESETS:")
    end = text.find("MANAGED_ENV", start + 1) if start >= 0 else -1
    return _tokens(text[start:end] if start >= 0 and end > start else text)


# --- run directories ---------------------------------------------------------------------------------

def big_files(d: Path) -> list[Path]:
    """The deletable files of a run directory: qcow2 overlays and large trace ``.bin`` files."""
    out = []
    for dirpath, _, files in os.walk(d):
        for name in files:
            p = Path(dirpath) / name
            try:
                if name.endswith(".qcow2") or (name.endswith(".bin") and p.stat().st_size >= BIG_BIN_BYTES):
                    out.append(p)
            except OSError:
                pass
    return sorted(out)


def run_disk_plan(runs: Path, keep: int, active_minutes: float = ACTIVE_MINUTES,
                  now: Optional[float] = None, protect: Iterable[str] = ()) -> list[Path]:
    """Big files to delete: those of every run directory except the ``keep`` newest ones that hold some,
    the ``protect`` names (pinned or preset runs; they do not use up slots) and live runs (a running
    co-sim writes its logs continuously; E9609: a GC run deleted the overlays of another agent's run)."""
    now = time.time() if now is None else now
    protect = set(protect)
    dirs = [d for d in runs.iterdir() if d.is_dir()] if runs.is_dir() else []
    dirs = [d for d in dirs if now - _newest_mtime(d) > active_minutes * 60 and d.name not in protect]
    with_big = [(d, big_files(d)) for d in dirs]
    with_big = [(d, f) for d, f in with_big if f]
    with_big.sort(key=lambda t: t[0].stat().st_mtime, reverse=True)
    out: list[Path] = []
    for _, files in with_big[keep:]:
        out.extend(files)
    return out


# --- rungs ---------------------------------------------------------------------------------------------

def read_pins(root: Path, extra: Iterable[str]) -> set[str]:
    pins = set(extra)
    f = root / "PINNED"
    if f.is_file():
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip()
            if line:
                pins.add(line)
    return pins


def _rungs(root: Path) -> list[Path]:
    return [d for d in root.iterdir() if (d / "pair.manifest.json").is_file()] if root.is_dir() else []


def _family(tag: str) -> str:
    m = EPOCH_RE.match(tag)
    return m.group("family") if m else tag


def rung_run_name(rung: Path) -> Optional[str]:
    """Name of the run directory that saved the rung (``options.harness_dir`` of its pair manifest)."""
    try:
        data = json.loads((rung / "pair.manifest.json").read_text(encoding="utf-8"))
        return Path(str(data["options"]["harness_dir"])).name or None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def newest_family(root: Path) -> Optional[str]:
    rungs = _rungs(root)
    if not rungs:
        return None
    return _family(max(rungs, key=lambda d: d.stat().st_mtime).name)


def _named_rungs(root: Path, names: set[str]) -> set[str]:
    """Rung tags a preset names: the tag itself, or its family as ``<family>-e..``."""
    out = set()
    for d in _rungs(root):
        if d.name in names or f"{_family(d.name)}-e" in names:
            out.add(d.name)
    return out


def _referenced(root: Path, kept: set[str], all_tags: set[str]) -> set[str]:
    """Closure: rungs whose tag is named in the ``layout-rebind.json`` or ``pair.manifest.json`` of a kept rung."""
    todo, seen = list(kept), set(kept)
    while todo:
        tag = todo.pop()
        text = ""
        for name in ("layout-rebind.json", "pair.manifest.json"):
            try:
                text += (root / tag / name).read_text(encoding="utf-8")
            except OSError:
                pass
        for other in all_tags - seen:
            if re.search(r'(?<![A-Za-z0-9._-])' + re.escape(other) + r'(?![A-Za-z0-9._-])', text):
                seen.add(other)
                todo.append(other)
    return seen - kept


def rung_plan(root: Path, keep: int, pins: set[str], protect: Iterable[str] = (), keep_families: Iterable[str] = (),
              active_minutes: float = ACTIVE_MINUTES, now: Optional[float] = None,
              live_runs: Iterable[str] = ()) -> tuple[list[Path], list[Path]]:
    """(delete, keep) rung directories under ``root``.

    Kept: the newest ``keep`` per family (by epoch, then mtime), every family in ``keep_families``, the
    ``pins`` and ``protect`` tags, rungs named by a kept rung's JSON records, rungs written in the last
    ``active_minutes`` and rungs saved by a run in ``live_runs``."""
    now = time.time() if now is None else now
    rungs = _rungs(root)
    families: dict[str, list[tuple[int, float, Path]]] = {}
    for d in rungs:
        m = EPOCH_RE.match(d.name)
        ep = int(m.group("epoch")) if m else -1
        families.setdefault(_family(d.name), []).append((ep, d.stat().st_mtime, d))
    keep_families, live_runs = set(keep_families), set(live_runs)
    kept_tags = set(pins) | set(protect)
    for fam, members in families.items():
        members.sort(key=lambda t: (t[0], t[1]), reverse=True)
        for i, (_, _, d) in enumerate(members):
            if i < keep or fam in keep_families:
                kept_tags.add(d.name)
    for d in rungs:
        if now - _newest_mtime(d) <= active_minutes * 60 or rung_run_name(d) in live_runs:
            kept_tags.add(d.name)
    tags = {d.name for d in rungs}
    kept_tags |= _referenced(root, kept_tags & tags, tags)
    delete = sorted(d for d in rungs if d.name not in kept_tags)
    kept = sorted(d for d in rungs if d.name in kept_tags)
    return delete, kept


def protected_runs(root: Optional[Path], pins: set[str], names: set[str], run_names: set[str]) -> set[str]:
    """Run directories to keep: the runs that saved a pinned or preset-named rung and run names that
    occur in ``PINNED`` (as comment text) or in a preset."""
    # Only distinctive names count (a digit, 4+ characters): preset and PINNED text is prose.
    run_names = {n for n in run_names if len(n) >= 4 and any(c.isdigit() for c in n)}
    out = run_names & names
    if root is not None:
        pinfile = root / "PINNED"
        if pinfile.is_file():
            out |= _tokens(pinfile.read_text(encoding="utf-8")) & run_names
        for d in _named_rungs(root, names) | {t for t in pins if (root / t).is_dir()}:
            run = rung_run_name(root / d)
            if run:
                out.add(run)
    return out


# --- build trees ---------------------------------------------------------------------------------------

def _tree_dirs(build: Path) -> list[Path]:
    """Private tree directories: ``<name>/qemu-*/hw/arm/virt.c`` or ``<name>/tree/qemu-*/hw/arm/virt.c``."""
    out = []
    if not build.is_dir():
        return out
    for d in sorted(build.iterdir()):
        if d.is_dir() and d.name != "bins" and (any(d.glob("qemu-*/hw/arm/virt.c"))
                                                 or any(d.glob("tree/qemu-*/hw/arm/virt.c"))):
            out.append(d)
    return out


def _tree_mtime(d: Path) -> float:
    newest = d.stat().st_mtime
    for exe in d.glob("**/build/qemu-system-aarch64"):
        try:
            newest = max(newest, exe.stat().st_mtime)
        except OSError:
            pass
        break
    return newest


def tree_plan(build: Path, keep_names: Iterable[str] = (), presets: Optional[dict] = None,
              next_session: str = "", active_minutes: float = ACTIVE_MINUTES,
              now: Optional[float] = None) -> tuple[list[Path], list[tuple[Path, str]]]:
    """(delete, [(keep, reason)]) private trees.  ``presets`` maps preset key -> {"qemu", "tree"} (the
    ``a6700_gate_run.PRESETS`` fields) to find the trees of the newest frozen binary's presets."""
    now = time.time() if now is None else now
    trees = _tree_dirs(build)
    reasons: dict[str, str] = {}
    names = {t.name for t in trees}
    for t in trees:
        if BASE_TREE_RE.match(t.name):
            reasons[t.name] = "base tree"
        elif t.name in set(keep_names):
            reasons[t.name] = "--keep-tree"
        elif now - _tree_mtime(t) <= active_minutes * 60:
            reasons[t.name] = "built in the last 30 minutes"
    work = [t for t in trees if not BASE_TREE_RE.match(t.name)]
    if work:
        newest = max(work, key=_tree_mtime)
        reasons.setdefault(newest.name, "newest tree (incremental builds)")
    bins = build / "bins"
    frozen = [b for b in bins.iterdir() if b.is_dir()] if bins.is_dir() else []
    if frozen:
        newest_bin = max(frozen, key=lambda b: b.stat().st_mtime)
        try:
            rel = json.loads((newest_bin / "tree.json").read_text(encoding="utf-8")).get("tree", "")
            if rel.split("/", 1)[0] in names:
                reasons.setdefault(rel.split("/", 1)[0], f"tree of the newest binary {newest_bin.name}")
        except (OSError, ValueError):
            pass
        for key, preset in (presets or {}).items():
            if str(preset.get("qemu", "")).startswith(f"bins/{newest_bin.name}/"):
                top = str(preset.get("tree", "")).split("/", 1)[0]
                if top in names:
                    reasons.setdefault(top, f"tree of preset {key} (newest binary)")
    for name in sorted(names & _tokens(next_session)):
        reasons.setdefault(name, "named in NEXT_SESSION")
    delete = [t for t in trees if t.name not in reasons]
    return delete, [(t, reasons[t.name]) for t in trees if t.name in reasons]


def _load_presets() -> dict:
    try:
        from tools.research import a6700_gate_run
        return dict(a6700_gate_run.PRESETS)
    except Exception:  # the tool must work when the harness cannot be imported
        return {}


# --- free space and the harness entry point -----------------------------------------------------------

def _free_gb(path: Path) -> Optional[float]:
    try:
        return shutil.disk_usage(path).free / 1e9
    except OSError:
        return None


def _is_wsl() -> bool:
    try:
        return "microsoft" in Path("/proc/version").read_text(encoding="utf-8", errors="replace").lower()
    except OSError:
        return False


def host_free_path(environ: Optional[dict] = None) -> Optional[Path]:
    """The Windows drive under a WSL disk, as WSL sees it (``A6700_HOST_FREE_PATH``, else ``/mnt/c``)."""
    environ = os.environ if environ is None else environ
    if environ.get("A6700_HOST_FREE_PATH"):
        return Path(environ["A6700_HOST_FREE_PATH"]).expanduser()
    if _is_wsl() and Path("/mnt/c").is_dir():
        return Path("/mnt/c")
    return None


def default_roots(environ: Optional[dict] = None) -> tuple[Path, Path, Path]:
    """(runs, pair root, build root) defaults."""
    environ = os.environ if environ is None else environ
    runs = Path(environ.get("A6700_RUNS") or "~/a6700-runs").expanduser()
    pair = project_paths.a6700_pair_root(ROOT, environ)
    build = Path(environ.get("A6700_QEMU_BUILD")
                 or project_paths.host_config(ROOT, environ).get("a6700_qemu_build") or "~/qemu-a6700-build").expanduser()
    return runs, pair, build


def retention(runs: Optional[Path], pair_root: Optional[Path], build: Optional[Path], *, keep_run_disks: int,
              keep_rungs: int, pins: Iterable[str], keep_trees: Iterable[str], apply: bool,
              say=print) -> dict:
    """Plan (and with ``apply`` execute) the rule; returns counts and byte totals (apparent sizes)."""
    verb = "delete" if apply else "would delete"
    names = preset_tokens()
    out = {"run_files": 0, "run_bytes": 0, "rungs": 0, "rung_bytes": 0, "trees": 0, "tree_bytes": 0}
    run_names = {d.name for d in runs.iterdir() if d.is_dir()} if runs and runs.is_dir() else set()
    pinset = read_pins(pair_root, pins) if pair_root else set(pins)
    # Live runs are decided before anything is deleted: unlinking a file refreshes its directory's mtime.
    live = {d.name for d in runs.iterdir() if d.is_dir() and time.time() - _newest_mtime(d) <= ACTIVE_MINUTES * 60} \
        if runs and runs.is_dir() else set()
    if runs:
        protect = protected_runs(pair_root, pinset, names, run_names)
        files = run_disk_plan(runs, keep_run_disks, protect=protect)
        for f in files:
            n = f.stat().st_size
            say(f"{verb} run file {f.relative_to(runs)} ({n / 1e9:.1f} GB apparent)")
            out["run_files"] += 1
            out["run_bytes"] += n
            if apply:
                f.unlink()
        say(f"runs: {out['run_files']} big files, {out['run_bytes'] / 1e9:.1f} GB apparent; "
            f"{len(protect)} pinned/preset runs protected")
    if pair_root:
        fam = newest_family(pair_root)
        delete, kept = rung_plan(pair_root, keep_rungs, pinset, protect=_named_rungs(pair_root, names),
                                 keep_families={fam} if fam else (), live_runs=live)
        for d in delete:
            n = _size(d)
            say(f"{verb} rung {d.name} ({n / 1e9:.1f} GB apparent)")
            out["rungs"] += 1
            out["rung_bytes"] += n
            if apply:
                shutil.rmtree(d)
        say(f"rungs: keep {len(kept)}, {verb} {out['rungs']} ({out['rung_bytes'] / 1e9:.1f} GB apparent)")
    if build:
        ns = NEXT_SESSION.read_text(encoding="utf-8") if NEXT_SESSION.is_file() else ""
        delete, kept = tree_plan(build, keep_trees, _load_presets(), ns)
        for t, why in kept:
            say(f"keep tree {t.name}: {why}")
        for t in delete:
            n = _size(t)
            say(f"{verb} tree {t.name} ({n / 1e9:.1f} GB)")
            out["trees"] += 1
            out["tree_bytes"] += n
            if apply:
                shutil.rmtree(t)
        say(f"trees: keep {len(kept)}, {verb} {out['trees']} ({out['tree_bytes'] / 1e9:.1f} GB)")
    return out


def auto_retention(environ: Optional[dict] = None, *, runs: Optional[Path] = None, pair_root: Optional[Path] = None,
                   say=print) -> Optional[str]:
    """Harness hook, called before a run: when the filesystem of the runs/rung roots or the host drive
    under the WSL disk has less than ``A6700_FREE_GB`` (default 100) free, apply the default rule to runs
    and rungs and print one line.  Never raises (a failed GC must not fail the run); ``A6700_AUTO_GC=0``
    disables it.  Returns the printed line, or None when nothing was needed."""
    environ = os.environ if environ is None else environ
    try:
        if environ.get("A6700_AUTO_GC") == "0":
            return None
        limit = float(environ.get("A6700_FREE_GB") or DEFAULT_FREE_GB)
        d_runs, d_pair, _ = default_roots(environ)
        runs, pair = runs or d_runs, pair_root or d_pair
        runs = runs if runs.is_dir() else None
        pair = pair if pair.is_dir() else None
        host = host_free_path(environ)
        store_paths = [p for p in (runs, pair) if p]
        store_low = any((_free_gb(p) or limit) < limit for p in store_paths)
        host_low = host is not None and (_free_gb(host) or limit) < limit
        if not (store_low or host_low) or not store_paths:
            return None
        watch = [p for p in store_paths[:1]] + ([host] if host else [])
        before = [_free_gb(p) for p in watch]
        res = retention(runs, pair, None, keep_run_disks=KEEP_RUN_DISKS, keep_rungs=KEEP_RUNGS, pins=(),
                        keep_trees=(), apply=True, say=lambda *_: None)
        after = [_free_gb(p) for p in watch]
        delta = (after[0] or 0) - (before[0] or 0)
        line = (f"store retention (free below {limit:.0f} GB): removed {res['run_files']} run files "
                f"({res['run_bytes'] / 1e9:.0f} GB apparent) and {res['rungs']} rungs "
                f"({res['rung_bytes'] / 1e9:.0f} GB apparent); store free {before[0] or 0:.0f} -> {after[0] or 0:.0f} GB "
                f"({delta:+.0f} GB real)")
        if host is not None and (after[-1] or 0) < limit:
            line += f"; host drive {after[-1] or 0:.0f} GB free, below {limit:.0f} GB: {COMPACT_HINT}"
        say(line)
        return line
    except Exception as exc:  # noqa: BLE001 - see the docstring
        say(f"store retention skipped: {type(exc).__name__}: {exc}")
        return None


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    runs_d, pair_d, build_d = default_roots()
    ap.add_argument("--runs", type=Path, help=f"co-sim run directory root (default {runs_d} when neither --runs nor --pair-root is given)")
    ap.add_argument("--pair-root", type=Path, help=f"pair rung root (default {pair_d}, same rule)")
    ap.add_argument("--build-root", type=Path, default=build_d, help=f"QEMU build root for --trees (default {build_d})")
    ap.add_argument("--trees", action="store_true", help="also apply the private build tree rule")
    ap.add_argument("--keep-tree", action="append", default=[], help="tree directory never deleted (repeatable)")
    ap.add_argument("--keep-run-disks", type=int, default=KEEP_RUN_DISKS)
    ap.add_argument("--keep-rungs", type=int, default=KEEP_RUNGS, help="newest rungs kept per family")
    ap.add_argument("--pin", action="append", default=[], help="rung tag never deleted")
    ap.add_argument("--ensure-free", type=float, default=None, metavar="GB")
    ap.add_argument("--free-path", type=Path, action="append", default=[],
                    help="extra path whose filesystem must also have --ensure-free GB free (e.g. /mnt/c, the "
                         "host drive under a sparse VM disk or loop image, which the roots cannot see)")
    ap.add_argument("--apply", action="store_true", help="delete (default: dry run)")
    args = ap.parse_args(argv)
    if args.keep_run_disks < 1 or args.keep_rungs < 1:
        ap.error("--keep-run-disks and --keep-rungs must be >= 1")
    if args.runs is None and args.pair_root is None:
        args.runs, args.pair_root = runs_d, pair_d
    runs = args.runs.expanduser() if args.runs else None
    pair = args.pair_root.expanduser() if args.pair_root else None
    build = args.build_root.expanduser() if args.trees else None
    roots = [r for r in (runs, pair, build) if r and r.exists()]
    free_watch = list(dict.fromkeys(roots + [f.expanduser() for f in args.free_path]))
    before = {p: _free_gb(p) for p in free_watch}
    res = retention(runs, pair, build, keep_run_disks=args.keep_run_disks, keep_rungs=args.keep_rungs,
                    pins=args.pin, keep_trees=args.keep_tree, apply=args.apply)
    total = res["run_bytes"] + res["rung_bytes"] + res["tree_bytes"]
    if args.apply:
        print(f"deleted {total / 1e9:.1f} GB apparent (reflink copies count in full); real free-space delta:")
        for p in free_watch:
            b, a = before[p], _free_gb(p)
            if b is not None and a is not None:
                print(f"  {p}: {b:.1f} -> {a:.1f} GB free ({a - b:+.1f} GB)")
        if args.trees and res["trees"]:
            print("  deleted trees return space on the WSL disk only after fstrim and scripts/compact_wsl_disk.ps1")
    else:
        print(f"would free {total / 1e9:.1f} GB apparent (dry run; the real gain on a reflink store is smaller)")
    rc = 0
    if args.ensure_free is not None:
        for r in free_watch:
            free = _free_gb(r)
            if free is None:
                continue
            ok = free >= args.ensure_free
            print(f"free on {r}: {free:.1f} GB ({'ok' if ok else 'BELOW'} {args.ensure_free:.0f} GB)")
            if not ok:
                rc = 3
                if host_free_path() is not None and r == host_free_path():
                    print(f"  {COMPACT_HINT}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
