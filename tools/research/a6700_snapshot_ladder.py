"""Snapshot ladder for the ILCE-6700 AP runs (RUN_TERMINATION_PLAN.md, phase P4).

A ladder is a chain of named rungs, each a runctl snapshot taken at an event (``a6700_run
--snapshot-on``).  One qcow2 overlay (``<snapshot_dir>/emmc.qcow2``) holds every rung's tag, so the
whole chain costs one overlay; a rung is created by loading its parent in a fresh QEMU process and
running to the next event (event-driven, ``--until``/``--snapshot-on``), never by waiting.

    python -m tools.research.a6700_snapshot_ladder list
    python -m tools.research.a6700_snapshot_ladder build [--through RUNG] [--dry-run]
    python -m tools.research.a6700_snapshot_ladder run RUNG -- --until G7b_post_open --budget 30
    python -m tools.research.a6700_snapshot_ladder drop RUNG        # the rung and its descendants
    python -m tools.research.a6700_snapshot_ladder reset --yes      # delete the whole overlay

A rung is *stale* when its manifest no longer matches the current QEMU binary, machine options,
icount mode, inputs, plugin build, rung definition or parent, or when its qcow2 snapshot entry changed.
Stale rungs are refused (``build`` and ``run`` exit 3); nothing is rebuilt or deleted silently.
Ladder definition: ``tools/research/a6700_snapshot_ladder.toml`` (``--ladder FILE``).
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from project_paths import PROJECT_ROOT
from tools.research import a6700_snapshot as snapshots

DEFAULT_LADDER = Path(__file__).with_name("a6700_snapshot_ladder.toml")
EXIT_STALE = 3
EXIT_FAILED = 4
GIB = 1024 ** 3


class LadderError(RuntimeError):
    pass


@dataclass
class Rung:
    name: str
    event: str
    parent: str | None = None
    uart: str | None = None        # literal --stop-on-uart text (event uart-stop)
    gates: bool = False            # needs the ladder's gate file / plugin
    budget_s: float | None = None  # runctl budget counted from this rung's start (load point)
    idle_s: float | None = None
    args: list[str] = field(default_factory=list)   # extra runner arguments

    @property
    def tag(self) -> str:
        return self.name


@dataclass
class Ladder:
    name: str
    snapshot_dir: Path
    rundir_root: Path
    machine_opts: str
    gates_file: Path | None
    min_free_gib: float
    rungs: list[Rung]
    source: Path | None = None
    event_order: list[str] = field(default_factory=list)   # known cold-run order of events (keys)

    def rung(self, name: str) -> Rung:
        for r in self.rungs:
            if r.name == name:
                return r
        raise LadderError(f"no rung {name!r}; rungs: {', '.join(r.name for r in self.rungs)}")

    def descendants(self, name: str) -> list[Rung]:
        out = {name}
        res = []
        for r in self.rungs:
            if r.parent in out:
                out.add(r.name)
                res.append(r)
        return res


def _path(value: str) -> Path:
    p = Path(value)
    return p if p.is_absolute() else PROJECT_ROOT / p


def parse_ladder(data: dict, source: Path | None = None, default_opts: str = "") -> Ladder:
    """Validate a parsed TOML/JSON ladder definition."""
    head = data.get("ladder") or {}
    name = head.get("name")
    if not name:
        raise LadderError("ladder: missing [ladder] name")
    opts = head.get("machine_opts")
    if opts is None and head.get("machine_opts_file"):
        opts = _path(head["machine_opts_file"]).read_text().strip()
    if opts is None:
        opts = default_opts
    gates = _path(head["gates"]) if head.get("gates") else None
    rungs: list[Rung] = []
    for i, raw in enumerate(data.get("rung") or []):
        rname = snapshots.validate_tag(str(raw.get("name", "")))
        if any(r.name == rname for r in rungs):
            raise LadderError(f"rung {rname!r} defined twice")
        parent = raw.get("parent", rungs[-1].name if rungs else None)
        if parent is not None and not any(r.name == parent for r in rungs):
            raise LadderError(f"rung {rname!r}: parent {parent!r} must be defined before it")
        if parent is None and rungs:
            raise LadderError(f"rung {rname!r}: only the first rung may have no parent")
        event = raw.get("event")
        if not event:
            raise LadderError(f"rung {rname!r}: missing event")
        uart = raw.get("uart")
        if event == "uart-stop" and not uart:
            raise LadderError(f"rung {rname!r}: event uart-stop needs uart = \"text\"")
        if uart and event != "uart-stop":
            raise LadderError(f"rung {rname!r}: uart is only for event uart-stop")
        use_gates = bool(raw.get("gates", event not in snapshots.MACHINE_EVENTS))
        if use_gates and gates is None:
            raise LadderError(f"rung {rname!r}: event {event!r} is a gate name, the ladder needs gates = FILE")
        rungs.append(Rung(rname, event, parent, uart, use_gates, raw.get("budget_s"), raw.get("idle_s"),
                          [str(a) for a in raw.get("args", [])]))
    if not rungs:
        raise LadderError("ladder: no [[rung]] defined")
    return Ladder(
        name=str(name), snapshot_dir=_path(head.get("snapshot_dir", f"artifacts/a6700-boot/snapshots/{name}")),
        rundir_root=_path(head.get("rundir_root", f"artifacts/a6700-boot/ladder-runs/{name}")),
        machine_opts=opts, gates_file=gates, min_free_gib=float(head.get("min_free_gib", 6)),
        rungs=rungs, source=source, event_order=[str(e) for e in head.get("event_order", [])])


def load_ladder(path: Path | str = DEFAULT_LADDER) -> Ladder:
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    data = json.loads(text) if p.suffix == ".json" else tomllib.loads(text)
    from tools.research import a6700_run
    return parse_ladder(data, p, a6700_run.DEFAULT_OPTS)


# --- automatic start for a6700_run (owner order: AP runs start from the ladder) -----------------

def rung_event_key(rung: Rung) -> str:
    """Event key of a rung as a run's target key: the gate/machine event name, or ``uart:<text>``."""
    return f"uart:{rung.uart}" if rung.event == "uart-stop" else rung.event


def eligible_rungs(ladder: Ladder, targets: list[str], *, budget_ns: int | None = None,
                   rung_ns: dict[str, int | None] | None = None,
                   from_rung: str | None = None) -> tuple[list[Rung], list[str]]:
    """Rungs a run may start from (latest first) and the reasons the others may not.

    A rung qualifies when every target of the run lies after the rung's event in a cold run:
    the target is a later rung's event, or both are in ``event_order`` with the target later.
    A target the ladder cannot place makes every rung ineligible unless ``from_rung`` (the
    caller's statement that the targets lie after that rung) is given.  With a budget, the
    rung must also lie before the budget's end (``rung_ns`` from the manifests).
    """
    reasons: list[str] = []
    keys = [rung_event_key(r) for r in ladder.rungs]
    order = ladder.event_order
    if not targets and budget_ns is None and from_rung is None:
        return [], ["the run has no target event and no budget: its end cannot be placed after a rung"]
    if from_rung is not None:
        idx = [r.name for r in ladder.rungs].index(ladder.rung(from_rung).name)
        cands = list(ladder.rungs[:idx + 1])
    else:
        cands = []
        for i, rung in enumerate(ladder.rungs):
            why = None
            for t in targets:
                if t == keys[i]:
                    why = f"target {t!r} is the event of rung {rung.name!r} itself"
                elif t in keys:
                    if keys.index(t) < i:
                        why = f"target {t!r} lies before rung {rung.name!r}"
                elif t in order and keys[i] in order:
                    if order.index(t) < order.index(keys[i]):
                        why = f"target {t!r} lies before rung {rung.name!r} (event_order)"
                else:
                    why = (f"target {t!r} is not in the ladder's event_order: its position is unknown "
                           f"(pass --from-rung RUNG if it lies after that rung)")
                if why:
                    break
            if why:
                reasons.append(why)
            else:
                cands.append(rung)
    out = []
    for rung in cands:
        ns = (rung_ns or {}).get(rung.name)
        if budget_ns is not None and (ns is None or ns >= budget_ns):
            reasons.append(f"rung {rung.name!r} at guest {ns} ns is not before the budget end {budget_ns} ns")
            continue
        out.append(rung)
    return list(reversed(out)), list(dict.fromkeys(reasons))


def select_start(ladder: Ladder, identity: dict, targets: list[str], *, budget_ns: int | None = None,
                 from_rung: str | None = None,
                 verify: Callable = snapshots.verify_for_load) -> tuple[Rung | None, dict | None, list[str]]:
    """The latest rung this run can start from: ``(rung, manifest, reasons)``; ``rung`` None = cold.

    Cheap checks first (manifest present, identity equal), the qcow2 entry check (``verify``, which
    runs ``qemu-img info``) only for the rung that will be used.
    """
    reasons: list[str] = []
    manifests: dict[str, dict] = {}
    rung_ns: dict[str, int | None] = {}
    for rung in ladder.rungs:
        try:
            m = snapshots.read_manifest(ladder.snapshot_dir, rung.tag)
        except snapshots.SnapshotError:
            continue
        manifests[rung.name] = m
        rung_ns[rung.name] = m.get("guest_ns")
    if not manifests:
        return None, None, [f"no rung manifest in {ladder.snapshot_dir}"]
    cands, why = eligible_rungs(ladder, targets, budget_ns=budget_ns, rung_ns=rung_ns,
                                from_rung=from_rung)
    reasons += why
    for rung in cands:
        m = manifests.get(rung.name)
        if m is None:
            reasons.append(f"rung {rung.name!r}: not built")
            continue
        diff = snapshots.compare_identity(m["identity"], identity)
        if diff:
            reasons.append(f"rung {rung.name!r}: other identity ({'; '.join(diff)[:300]})")
            continue
        try:
            return rung, verify(ladder.snapshot_dir, rung.tag, identity), reasons
        except snapshots.SnapshotError as exc:
            reasons.append(f"rung {rung.name!r}: {str(exc)[:300]}")
    return None, None, reasons


# --- environment (injected in tests) ------------------------------------------------------------

@dataclass
class Env:
    identity: Callable[[Ladder, Rung], dict]
    info: Callable[[Path], dict]
    run: Callable[[list[str]], int]
    free_bytes: Callable[[Path], int]
    gates_sha: Callable[[Path], str] = snapshots.sha256_file


def default_env() -> Env:
    from tools.research import a6700_run

    def identity(ladder: Ladder, rung: Rung) -> dict:
        plugin = a6700_run.default_gate_plugin() if rung.gates else None
        return a6700_run.ap_snapshot_identity(
            ladder.machine_opts, plugin=plugin if plugin and plugin.is_file() else None,
            gates_source=ladder.gates_file if rung.gates else None)

    def run(cmd: list[str]) -> int:
        return subprocess.run(cmd, cwd=PROJECT_ROOT).returncode

    return Env(identity=identity, info=snapshots.qcow2_info, run=run,
               free_bytes=lambda p: shutil.disk_usage(p).free)


def rung_def_digest(ladder: Ladder, rung: Rung, env: Env) -> str:
    """Digest of what defines the snapshot's content (not of budgets, which only bound a run)."""
    gates_sha = env.gates_sha(ladder.gates_file) if rung.gates and ladder.gates_file else None
    return snapshots.sha256_text(json.dumps(
        {"event": rung.event, "uart": rung.uart, "parent": rung.parent, "gates_sha256": gates_sha,
         "args": rung.args}, sort_keys=True))


# --- status ---------------------------------------------------------------------------------

def status(ladder: Ladder, env: Env) -> list[dict]:
    """Per rung: ``state`` in fresh | missing | stale | blocked, with ``reasons`` and sizes."""
    overlay = ladder.snapshot_dir / snapshots.OVERLAY_NAME
    info = None
    overlay_err = None
    if overlay.is_file():
        try:
            info = env.info(overlay)
        except snapshots.SnapshotError as exc:
            overlay_err = str(exc)
    rows: list[dict] = []
    by_name: dict[str, dict] = {}
    for rung in ladder.rungs:
        row = {"rung": rung.name, "tag": rung.tag, "event": rung.event, "parent": rung.parent,
               "state": "missing", "reasons": [], "manifest": None, "vm_state_bytes": None,
               "guest_ns": None, "icount": None}
        parent = by_name.get(rung.parent) if rung.parent else None
        try:
            m = snapshots.read_manifest(ladder.snapshot_dir, rung.tag)
        except snapshots.SnapshotError as exc:
            m = None
            if (ladder.snapshot_dir / f"{rung.tag}{snapshots.MANIFEST_SUFFIX}").is_file():
                row.update(state="stale", reasons=[str(exc)])
        if m is not None:
            row.update(manifest=str(snapshots.manifest_path(ladder.snapshot_dir, rung.tag)),
                       guest_ns=m.get("guest_ns"), icount=m.get("icount"))
            reasons: list[str] = []
            if info is None:
                reasons.append(overlay_err or f"overlay {overlay} is missing")
            else:
                entry = snapshots.snapshot_entry(info, rung.tag)
                if entry is None:
                    reasons.append(f"qcow2 has no snapshot tag {rung.tag!r}")
                else:
                    row["vm_state_bytes"] = entry.get("vm-state-size")
                    if entry != m["qcow2"]["entry"]:
                        reasons.append("qcow2 snapshot entry differs from the manifest")
            reasons += snapshots.compare_identity(m["identity"], env.identity(ladder, rung))
            led = (m.get("extra") or {}).get("ladder") or {}
            if led.get("def_sha256") != rung_def_digest(ladder, rung, env):
                reasons.append("rung definition changed (event, uart marker, parent, gates file or args)")
            if m.get("parent") != rung.parent:
                reasons.append(f"parent {m.get('parent')!r} -> {rung.parent!r}")
            if parent is not None and parent["state"] != "fresh":
                reasons.append(f"parent rung {rung.parent!r} is {parent['state']}")
            row.update(state="stale" if reasons else "fresh", reasons=row["reasons"] + reasons)
        elif row["state"] == "missing" and parent is not None and parent["state"] != "fresh":
            row.update(state="blocked", reasons=[f"parent rung {rung.parent!r} is {parent['state']}"])
        rows.append(row)
        by_name[rung.name] = row
    return rows


def disk_report(ladder: Ladder, env: Env, rows: list[dict]) -> dict:
    overlay = ladder.snapshot_dir / snapshots.OVERLAY_NAME
    out: dict = {"overlay": str(overlay), "overlay_bytes": None, "overlay_allocated_bytes": None,
                 "rung_vm_state_bytes": {r["rung"]: r["vm_state_bytes"] for r in rows},
                 "free_bytes": None}
    if overlay.is_file():
        st = overlay.stat()
        out["overlay_bytes"] = st.st_size
        blocks = getattr(st, "st_blocks", None)  # absent on Windows
        out["overlay_allocated_bytes"] = blocks * 512 if blocks is not None else None
    out["free_bytes"] = env.free_bytes(existing_ancestor(ladder.snapshot_dir))
    return out


def existing_ancestor(p: Path) -> Path:
    while not p.exists() and p != p.parent:
        p = p.parent
    return p


# --- commands -------------------------------------------------------------------------------

def runner_argv(ladder: Ladder, rung: Rung, rundir: Path, *, build: bool, python: str = sys.executable) -> list[str]:
    """``a6700_run`` argv that builds ``rung`` (``build``) or starts from it."""
    cmd = [python, "-m", "tools.research.a6700_run", str(rundir), "--runctl",
           "--snapshot-dir", str(ladder.snapshot_dir), "--machine-opts", ladder.machine_opts]
    if build:
        cmd += ["--snapshot-on", rung.event, "--snapshot-tag", rung.tag]
        if rung.parent:
            cmd += ["--load-snapshot", rung.parent]
        if rung.uart:
            cmd += ["--stop-on-uart", rung.uart]
        if rung.gates and ladder.gates_file:
            cmd += ["--gates", str(ladder.gates_file)]
        if rung.budget_s is not None:
            cmd += ["--budget", f"{rung.budget_s:g}"]
        if rung.idle_s is not None:
            cmd += ["--idle", f"{rung.idle_s:g}"]
        cmd += rung.args
    else:
        cmd += ["--load-snapshot", rung.tag]
        if rung.gates and ladder.gates_file:
            cmd += ["--gates", str(ladder.gates_file)]
    return cmd


def new_rundir(ladder: Ladder, label: str) -> Path:
    n = 1
    while (ladder.rundir_root / f"{label}-{n}").exists():
        n += 1
    return ladder.rundir_root / f"{label}-{n}"


def annotate(ladder: Ladder, rung: Rung, env: Env, rundir: Path, argv: list[str]) -> None:
    """Record the ladder identity of a freshly built rung in its manifest (``extra.ladder``)."""
    m = snapshots.read_manifest(ladder.snapshot_dir, rung.tag)
    m.setdefault("extra", {})["ladder"] = {
        "ladder": ladder.name, "rung": rung.name, "def_sha256": rung_def_digest(ladder, rung, env),
        "rundir": str(rundir), "argv": argv}
    snapshots.write_manifest(ladder.snapshot_dir, m)


def fmt_size(n: int | None) -> str:
    return "-" if n is None else f"{n / GIB:.2f} GiB" if n >= GIB else f"{n / (1 << 20):.1f} MiB"


def render(rows: list[dict], disk: dict) -> str:
    lines = [f"{'rung':<22}{'state':<9}{'vm-state':>12}  {'guest_ns':>14}  {'icount':>13}  event / notes"]
    for r in rows:
        note = r["event"] + (f"  <- {r['parent']}" if r["parent"] else "")
        lines.append(f"{r['rung']:<22}{r['state']:<9}{fmt_size(r['vm_state_bytes']):>12}  "
                     f"{str(r['guest_ns'] or '-'):>14}  {str(r['icount'] or '-'):>13}  {note}")
        for why in r["reasons"]:
            lines.append(f"{'':<31}! {why}")
    lines.append(f"overlay {disk['overlay']}: {fmt_size(disk['overlay_bytes'])} apparent, "
                 f"{fmt_size(disk['overlay_allocated_bytes'])} allocated; free {fmt_size(disk['free_bytes'])}")
    return "\n".join(lines)


def build(ladder: Ladder, env: Env, *, through: str | None = None, dry_run: bool = False,
          out: Callable[[str], None] = print) -> int:
    """Create every missing rung up to ``through``; refuse stale rungs; return an exit code."""
    last = ladder.rungs.index(ladder.rung(through)) if through else len(ladder.rungs) - 1
    rows = status(ladder, env)
    stale = [r for r in rows[:last + 1] if r["state"] == "stale"]
    if stale:
        for r in stale:
            out(f"STALE rung {r['rung']}: " + "; ".join(r["reasons"]))
        out(f"refusing to build on stale rungs; drop them (drop {stale[0]['rung']}) or reset the ladder")
        return EXIT_STALE
    overlay = ladder.snapshot_dir / snapshots.OVERLAY_NAME
    for i, rung in enumerate(ladder.rungs[:last + 1]):
        if rows[i]["state"] == "fresh":
            out(f"rung {rung.name}: fresh, skipped")
            continue
        if rung.parent is None and overlay.exists():
            out(f"overlay {overlay} exists without a fresh rung {rung.name!r}: not touching it "
                "(use `reset --yes` to start over)")
            return EXIT_STALE
        free = env.free_bytes(existing_ancestor(ladder.snapshot_dir))
        if free < ladder.min_free_gib * GIB:
            out(f"rung {rung.name}: only {fmt_size(free)} free, ladder minimum is {ladder.min_free_gib:g} GiB")
            return EXIT_FAILED
        rundir = new_rundir(ladder, rung.name)
        argv = runner_argv(ladder, rung, rundir, build=True)
        out(f"rung {rung.name}: {' '.join(argv)}")
        if dry_run:
            continue
        rc = env.run(argv)
        if rc != 0:
            out(f"rung {rung.name}: runner exited {rc} (see {rundir}/summary.json); rung not created")
            return EXIT_FAILED
        try:
            annotate(ladder, rung, env, rundir, argv)
        except snapshots.SnapshotError as exc:
            out(f"rung {rung.name}: runner exited 0 but there is no manifest: {exc}")
            return EXIT_FAILED
        out(f"rung {rung.name}: created, overlay now {fmt_size(overlay.stat().st_size)}")
        rows = status(ladder, env)
    return 0


def start_from(ladder: Ladder, env: Env, name: str, extra: list[str], rundir: Path | None,
               dry_run: bool = False, out: Callable[[str], None] = print) -> int:
    rung = ladder.rung(name)
    rows = {r["rung"]: r for r in status(ladder, env)}
    row = rows[rung.name]
    if row["state"] != "fresh":
        out(f"rung {name} is {row['state']}: " + "; ".join(row["reasons"]))
        return EXIT_STALE
    rundir = rundir or new_rundir(ladder, f"{rung.name}-run")
    argv = runner_argv(ladder, rung, rundir, build=False) + extra
    out(" ".join(argv))
    return 0 if dry_run else env.run(argv)


def drop(ladder: Ladder, name: str, env: Env, qemu_img: str | None = None,
         out: Callable[[str], None] = print) -> int:
    """Delete a rung's tag (and its descendants'), and their manifests."""
    victims = [ladder.rung(name)] + ladder.descendants(name)
    overlay = ladder.snapshot_dir / snapshots.OVERLAY_NAME
    for rung in reversed(victims):
        if overlay.is_file():
            proc = subprocess.run([qemu_img or snapshots.qemu_img_path(), "snapshot", "-d", rung.tag, str(overlay)],
                                  capture_output=True, text=True)
            if proc.returncode != 0 and "Could not find snapshot" not in proc.stderr:
                out(f"qemu-img snapshot -d {rung.tag} failed: {proc.stderr.strip()}")
                return EXIT_FAILED
        snapshots.manifest_path(ladder.snapshot_dir, rung.tag).unlink(missing_ok=True)
        out(f"dropped {rung.tag}")
    return 0


def reset(ladder: Ladder, out: Callable[[str], None] = print) -> int:
    """Delete the overlay and the manifests of this ladder (only those files)."""
    d = ladder.snapshot_dir
    names = [d / snapshots.OVERLAY_NAME] + [snapshots.manifest_path(d, r.tag) for r in ladder.rungs]
    for p in names:
        if p.exists():
            out(f"removed {p} ({fmt_size(p.stat().st_size)})")
            p.unlink()
    try:
        d.rmdir()
    except OSError:
        pass
    return 0


def main(argv: list[str] | None = None, env: Env | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ladder", type=Path, default=DEFAULT_LADDER, help="ladder definition (.toml or .json)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="rungs, state, sizes (exit 3 if any rung is stale)")
    sub.add_parser("status", help="same as list")
    b = sub.add_parser("build", help="create missing rungs from the previous rung")
    b.add_argument("--through", metavar="RUNG")
    b.add_argument("--dry-run", action="store_true")
    r = sub.add_parser("run", help="start a run from a fresh rung: extra runner args after --")
    r.add_argument("rung")
    r.add_argument("--rundir", type=Path)
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("extra", nargs=argparse.REMAINDER)
    d = sub.add_parser("drop", help="delete a rung and its descendants")
    d.add_argument("rung")
    z = sub.add_parser("reset", help="delete the overlay and manifests of the ladder")
    z.add_argument("--yes", action="store_true")
    args = ap.parse_args(argv)
    try:
        ladder = load_ladder(args.ladder)
        env = env or default_env()
        if args.cmd in ("list", "status"):
            rows = status(ladder, env)
            print(render(rows, disk_report(ladder, env, rows)))
            return EXIT_STALE if any(x["state"] == "stale" for x in rows) else 0
        if args.cmd == "build":
            return build(ladder, env, through=args.through, dry_run=args.dry_run)
        if args.cmd == "run":
            extra = args.extra[1:] if args.extra[:1] == ["--"] else args.extra
            return start_from(ladder, env, args.rung, extra, args.rundir, args.dry_run)
        if args.cmd == "drop":
            return drop(ladder, args.rung, env)
        if args.cmd == "reset":
            if not args.yes:
                print("reset deletes the overlay and every manifest of this ladder: pass --yes")
                return EXIT_FAILED
            return reset(ladder)
    except (LadderError, snapshots.SnapshotError) as exc:
        print(f"a6700_snapshot_ladder: {exc}", file=sys.stderr)
        return EXIT_FAILED
    return 0


if __name__ == "__main__":
    sys.exit(main())
