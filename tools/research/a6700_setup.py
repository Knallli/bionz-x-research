"""Run every a6700 tool's ``ensure_ready()`` in dependency order (called by scripts/bootstrap).

    python -m tools.research.a6700_setup                 # all steps
    python -m tools.research.a6700_setup --list          # steps, order and inputs
    python -m tools.research.a6700_setup --only rust,rootfs-index
    python -m tools.research.a6700_setup --skip derived-ghidra,cp-map
    python -m tools.research.a6700_setup --verify        # also SHA-256 every input (slow once, cached)

Each step names the inputs it needs (``tools/research/a6700_inputs.toml``). A step whose inputs are
missing is reported with the exact input message and skipped; the other steps still run. Exit 1
when any step failed or was blocked. Derived data is rebuilt here, never synced
(docs/HOST_SWITCHING.md); tracked files are only checked, never rewritten.

Python rather than Rust: orchestration glue that calls the Python ``ensure_ready()`` hooks.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import tarfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from project_paths import PROJECT_ROOT
from tools.research import a6700_inputs


@dataclass
class Step:
    name: str
    inputs: tuple[str, ...]
    run: Callable[[Path], str]
    doc: str
    after: tuple[str, ...] = field(default_factory=tuple)


class Blocked(RuntimeError):
    """The step cannot run on this host; the message says what to install or set."""


class NotApplicable(RuntimeError):
    """The step belongs to the other side of the host (Windows vs Linux/WSL); not a failure."""


# ---- step bodies ----------------------------------------------------------------------------

def step_gpl_source(root: Path) -> str:
    src = a6700_inputs.path_of("gpl_kernel_src", root)
    if src.is_dir():
        return f"present: {src.relative_to(root).as_posix()}"
    tar = a6700_inputs.path_of("gpl_kernel_tar", root)
    dest = src.parent
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(tar) as archive:
        if sys.version_info >= (3, 12):
            archive.extractall(dest, filter="data")
        else:  # pragma: no cover
            archive.extractall(dest)
    if not src.is_dir():
        raise RuntimeError(f"{tar.name} did not contain linux-kernel/; is it the ILCE-6700 2.00 release?")
    return f"extracted {tar.name} -> {src.relative_to(root).as_posix()}"


def _need_cargo() -> None:
    if not shutil.which("cargo"):
        raise Blocked("cargo not found: install Rust (https://rustup.rs) on this side (Windows and WSL each "
                      "need their own toolchain), then re-run the bootstrap")


def step_rust(root: Path) -> str:
    _need_cargo()
    from tools.research import a6700_binsearch, a6700_trace
    built = {"a6700-binsearch": a6700_binsearch.ensure_ready(quiet=False),
             "a6700-trace": a6700_trace.ensure_native()}
    failed = [k for k, v in built.items() if v is None]
    if failed:
        raise RuntimeError(f"cargo build failed for {', '.join(failed)}; run `cargo build --release` in "
                           f"tools/native/<crate> for the error")
    return ", ".join(f"{k}={Path(v).name}" for k, v in built.items())


def step_plugins(root: Path) -> str:
    if os.name == "nt":
        raise NotApplicable("TCG plugins build under Linux/WSL only: run `bash scripts/bootstrap.sh` in WSL")
    from tools.research import a6700_trace
    state = a6700_trace.ensure_ready(plugin=True)
    return (f"trace plugin {state.get('plugin')}; probe-poke plugin builds on the first "
            f"`a6700_gate_run --probe-poke` (it needs a rung)")


def step_rootfs_index(root: Path) -> str:
    _need_cargo()
    from tools.research import a6700_rootfs_index
    out = a6700_rootfs_index.ensure_ready(a6700_inputs.path_of("usr_full", root))
    if out is None:
        raise RuntimeError("rootfs index not built (Rust engine unavailable)")
    return f"index {out}"


def step_derived_ghidra(root: Path) -> str:
    from tools.research import derived_ghidra
    try:
        results = derived_ghidra.ensure_ready(root=root)
    except derived_ghidra.SetupError as exc:
        raise Blocked(str(exc)) from exc
    return "built/fresh: " + ", ".join(sorted(results)) + " (with strmaps and the CP reference index)"


def step_symreach(root: Path) -> str:
    from tools.research import a6700_symreach
    problems = a6700_symreach.ensure_ready(install=False)
    if problems:
        raise Blocked("; ".join(problems))
    return "angr and CP image ready"


def step_knowledge_map(root: Path) -> str:
    from tools.research import knowledge_map
    code = knowledge_map.main(["check"])
    if code != 0:
        raise RuntimeError("docs/map outputs are stale: run `python -m tools.research.knowledge_map build` "
                           "and commit the result")
    return "docs/map outputs current; cache warmed"


def step_cp_map(root: Path) -> str:
    from tools.research import cpmap_indexer
    image = a6700_inputs.path_of("cpapp", root)
    db = root / "artifacts" / "analysis" / "cpmap" / "cpmap.sqlite"
    if db.is_file() and db.stat().st_mtime >= image.stat().st_mtime:
        return f"present: {db.relative_to(root).as_posix()}"
    code = cpmap_indexer.main(["build", str(image), "--out", str(db.parent), "--index-only"])
    if code not in (0, None):
        raise RuntimeError(f"cpmap_indexer build --index-only exited {code}")
    return f"built {db.relative_to(root).as_posix()} (shards untouched)"


def step_cp_backup(root: Path) -> str:
    """The default co-sim CP Backup overlay (``ms-lg-ring`` since E9871; ``ms-lg`` before, owner decision
    2026-12-10): present and pinned, or rebuilt from the pinned ``6cB`` overlay with ``make-mapb`` (E9768, E9772)
    and, for the ring variant, ``cp_volume slot ring`` (E9871). The proprietary bytes are never committed."""
    from tools.research import a6700_cp_backup_overlay as ov
    from tools.research import a6700_runspec as rs
    from tools.research import cp_volume

    def ensure(name: str) -> str:
        rec = rs.BACKUPS[name]
        out = rs.backup_path(name, root)
        if out.is_file():
            label, sha = rs.backup_identity(out)
            if sha != rec["sha256"]:
                raise RuntimeError(f"{out.name} has sha256 {sha}, the pin is {rec['sha256']}: remove it and rerun")
            return f"present, pinned: {out.name} sha256 {sha[:16]}.."
        if rec.get("ring_of"):
            ensure(rec["ring_of"])
            vol = cp_volume.Volume.load(rs.backup_path(rec["ring_of"], root))
            data = cp_volume.slot_bytes(vol, "ring")
            with open(out, "xb") as fh:
                fh.write(data)
            base_name = rs.backup_path(rec["ring_of"], root).name
        else:
            base = rs.backup_path("6cB", root)
            if not base.is_file():
                raise Blocked(f"{out.name} is missing and its base {base.name} is absent too; rebuild the chain: "
                              f"{rs.BACKUPS['6cB']['rebuild']}, then {rec['rebuild']}")
            code = ov.main(["make-mapb", "--base", str(base), "--ids", rec.get("ids") or ",".join(f"{i:x}" for i in ov.CAPCON_MODE_SEQ_IDS),
                            "--grow-block0", "--out", str(out)])
            if code not in (0, None):
                raise RuntimeError(f"make-mapb exited {code}")
            base_name = base.name
        label, sha = rs.backup_identity(out)
        if sha != rec["sha256"]:
            out.unlink()
            raise RuntimeError(f"rebuilt overlay has sha256 {sha}, the pin is {rec['sha256']}; removed")
        return f"built {out.name} sha256 {sha[:16]}.. from {base_name}"

    return ensure(rs.DEFAULT_BACKUP)


STEPS: tuple[Step, ...] = (
    Step("gpl-source", ("gpl_kernel_tar",), step_gpl_source, "extract the GPL kernel tarball"),
    Step("rust", (), step_rust, "build the Rust crates (a6700-binsearch, a6700-trace reader)"),
    Step("plugins", (), step_plugins, "build the TCG trace plugin from the emulators checkout (Linux/WSL)"),
    Step("rootfs-index", ("usr_full",), step_rootfs_index, "AP rootfs code index", ("rust",)),
    Step("derived-ghidra", ("cpapp", "appfw", "kallsyms", "kmods"), step_derived_ghidra,
         "derived Ghidra projects, strmaps and the CP reference index (needs Ghidra)"),
    Step("symreach", ("cpapp",), step_symreach, "check angr + CP image for a6700_symreach"),
    Step("knowledge-map", (), step_knowledge_map, "check docs/map and warm its cache"),
    Step("cp-backup", (), step_cp_backup, "default co-sim CP Backup overlay `ms-lg-ring` (pinned; rebuilt with make-mapb + cp_volume slot ring)"),
    Step("cp-map", ("cpapp",), step_cp_map, "CP census database (cpmap_indexer --index-only)",
         ("derived-ghidra",)),
)


def run(only=None, skip=(), *, root: Path = PROJECT_ROOT, verify: bool = False, steps=STEPS,
        log=print) -> dict[str, tuple[str, str]]:
    """{step: (state, message)}; state in ok | n/a | failed | blocked | skipped."""
    results: dict[str, tuple[str, str]] = {}
    statuses = {s.name: s for s in a6700_inputs.check(root=root, verify=verify)}
    bad_inputs = [s for s in statuses.values() if not s.ok and s.bootstrap]
    results["inputs"] = (("ok", f"{len(statuses)} inputs present") if not bad_inputs
                         else ("blocked", "\n".join(s.detail for s in bad_inputs)))
    log(f"[inputs] {results['inputs'][0]}: {results['inputs'][1]}")
    for step in steps:
        if (only and step.name not in only) or step.name in skip:
            results[step.name] = ("skipped", "not selected")
            continue
        missing = [statuses[n].detail for n in step.inputs if n in statuses and not statuses[n].ok]
        if missing:
            results[step.name] = ("blocked", "\n".join(missing))
        else:
            failed_dep = [d for d in step.after if results.get(d, ("ok",))[0] in ("failed", "blocked")]
            if failed_dep:
                results[step.name] = ("blocked", f"depends on {', '.join(failed_dep)}")
            else:
                t0 = time.monotonic()
                try:
                    results[step.name] = ("ok", step.run(root) + f" ({time.monotonic() - t0:.1f} s)")
                except NotApplicable as exc:
                    results[step.name] = ("n/a", str(exc))
                except Blocked as exc:
                    results[step.name] = ("blocked", str(exc))
                except Exception as exc:  # noqa: BLE001 - every step failure is reported, the rest still runs
                    results[step.name] = ("failed", f"{type(exc).__name__}: {exc}")
        state, msg = results[step.name]
        log(f"[{step.name}] {state}: {msg}")
    return results


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", default="", help="comma-separated step names")
    ap.add_argument("--skip", default="", help="comma-separated step names")
    ap.add_argument("--verify", action="store_true", help="SHA-256 every input (cached per host)")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args(argv)
    if args.list:
        for s in STEPS:
            print(f"{s.name:<15} inputs={','.join(s.inputs) or '-':<30} {s.doc}")
        return 0
    split = lambda v: tuple(x for x in v.split(",") if x)  # noqa: E731
    results = run(split(args.only) or None, split(args.skip), verify=args.verify)
    bad = [k for k, (state, _) in results.items() if state in ("failed", "blocked")]
    print("\nsetup " + ("complete" if not bad else f"incomplete: {', '.join(bad)} (messages above; "
                        f"inputs: docs/REPRODUCE_A6700.md)"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
