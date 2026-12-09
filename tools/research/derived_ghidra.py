"""Reproducible derived Ghidra projects, strmaps and the CP reference index (Rec 3).

One command builds everything a static-analysis session needs from the original binaries,
on any host with Ghidra and the firmware inputs, and rebuilds only what is stale::

    python -m tools.research.derived_ghidra ensure [--targets cp,appfw,kmods,kallsyms]
                                                   [--no-strmaps] [--dry-run]
    python -m tools.research.derived_ghidra status

Python orchestration (not a hot path: it launches Ghidra and existing tools). Steps:

1. Inputs: every file in ``tools/research/derived_inputs.toml`` is checked by SHA-256. A
   missing or different input is named with its exact path and where to get it.
2. Ghidra: ``GHIDRA_HOME`` (or the host config written by ``scripts/bootstrap``) and Java.
3. Per target a FRESH project under ``artifacts/ghidra-derived/`` (git-ignored), named by a
   key over the input hashes, the target recipe and the script hashes. A target whose
   ``<target>.latest.json`` pointer carries the current key is skipped.
   * ``cp``: raw import of ``cpapp-b.bin`` at 0x108000, ``a6700_refs`` Thumb entries and the
     ledger entries seeded before analysis, Ghidra's ``RecoverClassesFromRTTIScript``, then
     the ledger (``tools.research.annotations``; ledger names win).
   * ``appfw``, ``kallsyms``: ELF import (appFw at image base 0x100000, the project
     convention), auto-analysis. RTTI recovery on appFw is opt-in (``--appfw-rtti``): it is
     not cheap on a 93,000-function program.
   * ``kmods``: all ``usr_full/kmod/*.ko`` at image base 0x100000 in one project.
4. Strmaps for the cp, appfw and kallsyms programs: the derived project is served on
   ``ghidra_mcp.DERIVED_PORT`` (8093) for the duration of ``a6700_string_index build`` and
   stopped again. Output: ``artifacts/ghidra-derived/strmap/``.
5. ``a6700_refs`` index of ``cpapp-b.bin`` (``artifacts/.cache/a6700_refs/``).

The shared projects of ports 8089-8092 are never opened or modified.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
import tomllib
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from project_paths import PROJECT_ROOT, host_config

MANIFEST_REL = Path("tools") / "research" / "derived_inputs.toml"
DERIVED_REL = Path("artifacts") / "ghidra-derived"
STRMAP_REL = DERIVED_REL / "strmap"
ALL_TARGETS = ("cp", "appfw", "kmods", "kallsyms")
SERVER_WAIT = 900


class SetupError(RuntimeError):
    """A missing or wrong prerequisite; the message says exactly what and where."""


@dataclass
class Target:
    name: str
    inputs: tuple[str, ...]
    elf_base: int | None = None       # -loader-imagebase for ELF imports
    recursive: bool = False
    rtti: bool = False
    strmap_programs: tuple[str, ...] = ()
    extra: dict = field(default_factory=dict)
    maxmem: str = ""   # GHIDRA_HEADLESS_MAXMEM; the 2 GB default runs out on the kernel image


TARGETS = {
    "cp": Target("cp", ("cpapp",), strmap_programs=("/cpapp-b.bin",)),
    "appfw": Target("appfw", ("appfw",), elf_base=0x100000, strmap_programs=("/appFw.so",)),
    "kmods": Target("kmods", ("kmods",), elf_base=0x100000, recursive=True),
    "kallsyms": Target("kallsyms", ("kallsyms",), strmap_programs=("/vmlinux-kallsyms.elf",),
                       maxmem="8G"),
}


# ------------------------------------------------------------------ inputs

def load_manifest(root: Path = PROJECT_ROOT) -> dict:
    with (root / MANIFEST_REL).open("rb") as handle:
        return tomllib.load(handle)


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tree_sha(directory: Path, pattern: str) -> tuple[str, int]:
    digest = hashlib.sha256()
    files = sorted(directory.glob(pattern), key=lambda p: p.name)
    for path in files:
        digest.update(path.read_bytes())
    return digest.hexdigest(), len(files)


def check_inputs(names, root: Path = PROJECT_ROOT, manifest: dict | None = None,
                 hash_cache: dict | None = None) -> dict[str, str]:
    """{input: sha} for the named inputs, or SetupError naming each missing/different one."""
    manifest = manifest or load_manifest(root)
    problems, shas = [], {}
    for name in names:
        spec = manifest["input"][name]
        path = root / spec["path"]
        if "glob" in spec:
            if not path.is_dir():
                problems.append(f"missing directory {spec['path']} ({spec['count']} {spec['glob']} files)")
                continue
            sha, count = tree_sha(path, spec["glob"])
            if sha != spec["tree_sha256"] or count != spec["count"]:
                problems.append(f"{spec['path']}: {count} files, tree sha256 {sha}; expected "
                                f"{spec['count']} files, {spec['tree_sha256']}")
            shas[name] = sha
            continue
        if not path.is_file():
            problems.append(f"missing file {spec['path']} (sha256 {spec['sha256']})")
            continue
        key = (str(path), path.stat().st_mtime_ns, path.stat().st_size)
        sha = (hash_cache or {}).get(key) or _sha(path)
        if hash_cache is not None:
            hash_cache[key] = sha
        if sha != spec["sha256"]:
            problems.append(f"{spec['path']}: sha256 {sha}, expected {spec['sha256']}")
        shas[name] = sha
    if problems:
        raise SetupError("input problem(s):\n  " + "\n  ".join(problems)
                         + f"\nwhere to get them: {manifest.get('how_to_get', '')}")
    return shas


def check_ghidra(config: dict) -> tuple[Path, str]:
    from tools.research import ghidra_mcp
    if not config.get("ghidra_home"):
        raise SetupError("Ghidra not configured: set GHIDRA_HOME to the Ghidra install "
                         "(12.x) or run scripts/bootstrap.sh / scripts/bootstrap.ps1")
    analyze = ghidra_mcp.resolve_analyze_headless(config)
    if not analyze.is_file():
        raise SetupError(f"analyzeHeadless not found under GHIDRA_HOME ({analyze}); "
                         "point GHIDRA_HOME at the Ghidra install directory")
    java = ghidra_mcp.resolve_java(config, "")
    if not java:
        raise SetupError("no Java found: set JAVA_HOME (JDK 21+) or A6400_GHIDRA_MCP_JAVA")
    return analyze, java


def ghidra_version(config: dict) -> str:
    props = Path(config["ghidra_home"]) / "Ghidra" / "application.properties"
    try:
        for line in props.read_text(encoding="utf-8").splitlines():
            if line.startswith("application.version="):
                return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return "unknown"


# ------------------------------------------------------------------ projects

def pointer(root: Path, target: str) -> Path:
    return root / DERIVED_REL / f"{target}.latest.json"


def read_pointer(root: Path, target: str) -> dict | None:
    try:
        return json.loads(pointer(root, target).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# Bump when the generic import/analysis recipe changes (argv of plan_generic). The key does
# not hash this whole file, so unrelated edits (BSim, status) do not invalidate a 30 min build.
GENERIC_RECIPE = 2


def recipe_key(target: Target, shas: dict, version: str, rtti: bool) -> str:
    blob = json.dumps({"t": target.name, "in": shas, "v": version, "rtti": rtti,
                       "base": target.elf_base, "rec": target.recursive,
                       "recipe": GENERIC_RECIPE}, sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()[:12]


def _clear_failed(project_dir: Path) -> None:
    """Remove an earlier failed build of the same key (our own derived output only)."""
    if not project_dir.exists():
        return
    from tools.research import annotations
    if annotations.project_locked(project_dir):
        raise SetupError(f"{project_dir} is locked: a build or server is using it")
    if (project_dir / "build.json").is_file():
        rec = json.loads((project_dir / "build.json").read_text(encoding="utf-8"))
        if rec.get("ok"):
            return
    shutil.rmtree(project_dir)


def plan_generic(root: Path, target: Target, config: dict, shas: dict, *, rtti: bool):
    from tools.research import ghidra_mcp
    analyze, java = check_ghidra(config)
    manifest = load_manifest(root)
    key = recipe_key(target, shas, ghidra_version(config), rtti)
    name = f"{target.name}-{key}"
    project_dir = (root / DERIVED_REL / name).resolve()
    reason = ghidra_mcp.check_project_dir(root, project_dir)
    if reason:
        raise SetupError(reason)
    argv = [str(analyze), str(project_dir), name]
    for inp in target.inputs:
        argv += ["-import", str(root / manifest["input"][inp]["path"])]
    if target.recursive:
        argv.append("-recursive")
    if target.elf_base is not None:
        argv += ["-loader", "ElfLoader", "-loader-imagebase", f"{target.elf_base:x}"]
    if rtti:
        argv += ["-postScript", "RecoverClassesFromRTTIScript.java"]
    env = {"JAVA_HOME": str(Path(java).parent.parent)}
    if target.maxmem:
        env["GHIDRA_HEADLESS_MAXMEM"] = target.maxmem
    record = {"target": target.name, "key": key, "project_name": name,
              "project_dir": str(project_dir), "gpr": str(project_dir / f"{name}.gpr"),
              "inputs": shas, "rtti_recovery": rtti, "ghidra": ghidra_version(config)}
    return argv, env, record


def run_ghidra(argv: list[str], env_extra: dict, project_dir: Path, record: dict,
               write_first: dict | None = None) -> dict:
    import os
    from tools.research import ghidra_mcp
    project_dir.mkdir(parents=True)
    for path, text in (write_first or {}).items():
        Path(path).write_text(text, encoding="utf-8")
    env = dict(os.environ, **env_extra)
    t0 = time.monotonic()
    code = ghidra_mcp.run_headless(argv, env)
    record.update(seconds=round(time.monotonic() - t0, 1), exit=code,
                  built_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    return record


def ensure_target(root: Path, name: str, config: dict, shas: dict, *, dry_run: bool,
                  appfw_rtti: bool, log=print) -> dict:
    target = TARGETS[name]
    if name == "cp":
        return ensure_cp(root, config, dry_run=dry_run, log=log)
    rtti = appfw_rtti if name == "appfw" else target.rtti
    argv, env, record = plan_generic(root, target, config, shas, rtti=rtti)
    current = read_pointer(root, name)
    if current and current.get("key") == record["key"] and Path(current["gpr"]).is_file():
        log(f"{name}: up to date ({current['project_name']})")
        return current
    from tools.research import ghidra_mcp
    log(f"{name}: building {record['project_name']}")
    log("  " + ghidra_mcp.display_command(argv))
    if dry_run:
        return record
    project_dir = Path(record["project_dir"])
    _clear_failed(project_dir)
    run_ghidra(argv, env, project_dir, record)
    record["ok"] = record["exit"] == 0
    (project_dir / "build.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
    if not record["ok"]:
        raise SetupError(f"{name}: analyzeHeadless failed (exit {record['exit']}); see "
                         f"{project_dir / 'build.json'} and the Ghidra application.log")
    pointer(root, name).write_text(json.dumps(record, indent=1), encoding="utf-8")
    log(f"{name}: ok in {record['seconds']} s")
    return record


def ensure_cp(root: Path, config: dict, *, dry_run: bool, log=print) -> dict:
    """The CP target is the annotation build: tools.research.annotations owns the recipe.

    Same base (image, index entries, RTTI anchors, script, Ghidra version) and a changed
    ledger: incremental apply (live on the derived server, else headless; seconds). A changed
    base: full rebuild."""
    from tools.research import annotations, ghidra_mcp
    check_ghidra(config)
    argv, env, record = annotations.plan_build_any(root, "cp", config)
    current = annotations.read_latest(root, "cp")
    if current and current.get("base_key") == record["base_key"] and Path(current["gpr"]).is_file():
        if current.get("ledger_hash") == record["ledger_hash"]:
            log(f"cp: up to date ({current['project_name']})")
            return current
        log(f"cp: ledger changed, incremental apply onto {current['project_name']}")
        if dry_run:
            return current
        return annotations.apply_ledger(root, "cp", config, log=log)["record"]
    log(f"cp: building {record['project_name']} ({record['index_entries']} index entries, "
        f"{record['functions']} ledger functions)")
    log("  " + ghidra_mcp.display_command(argv))
    if dry_run:
        return record
    project_dir = Path(record["project_dir"])
    _clear_failed(project_dir)
    exported = record.pop("_export")
    base = record.pop("_base")
    project_dir.mkdir(parents=True)
    annotations.write_inputs(record, exported, base)
    t0 = time.monotonic()
    record["exit"] = ghidra_mcp.run_headless(argv, env)
    record.update(seconds=round(time.monotonic() - t0, 1),
                  built_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    try:
        record["apply"] = json.loads(Path(record["receipt"]).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        record["apply"] = None
    record["ok"] = record["exit"] == 0 and bool(record["apply"]) and record["apply"].get("status") == "ok"
    (project_dir / "build.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
    if not record["ok"]:
        raise SetupError(f"cp: build failed; see {project_dir / 'build.json'}")
    Path(record["applied_json"]).write_text(json.dumps(exported, indent=1), encoding="utf-8")
    annotations.latest_pointer(root, "cp").write_text(json.dumps(record, indent=1), encoding="utf-8")
    log(f"cp: ok in {record['seconds']} s")
    for line in ghidra_mcp.derived_status_lines():
        if "STALE" in line:
            log(line)
    return record


# ------------------------------------------------------------------ strmaps and refs

def _wait_served(port: int, project: str, timeout: int) -> bool:
    from tools.research import ghidra_mcp
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        info = ghidra_mcp.instance_info(port)
        if info and info.get("project") == project:
            return True
        time.sleep(5)
    return False


def _program_open(port: int, program: str) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/list_open_programs", timeout=30) as r:
            data = json.loads(r.read().decode("utf-8", errors="replace"))
    except (OSError, ValueError):
        return False
    data = data.get("data", data) if isinstance(data, dict) else {}
    return any(p.get("path") == program for p in data.get("programs", []))


def ensure_strmaps(root: Path, record: dict, programs, *, dry_run: bool, log=print) -> list[str]:
    from tools.research import a6700_string_index as six
    from tools.research import ghidra_mcp
    out = root / STRMAP_REL
    wanted = [p for p in programs if not (out / six.db_name(record["project_name"], p)).is_file()]
    if not wanted:
        log(f"strmaps {record['project_name']}: up to date")
        return []
    log(f"strmaps {record['project_name']}: {', '.join(wanted)}")
    if dry_run:
        return wanted
    port = ghidra_mcp.DERIVED_PORT
    info = ghidra_mcp.instance_info(port)
    out.mkdir(parents=True, exist_ok=True)
    if info is not None and info.get("project") == record["project_name"]:
        # the derived server already serves this project: read through its guard, keep it running
        for program in wanted:
            argv = ["build", "--port", str(port), "--program", program, "--out", str(out)]
            if not _program_open(port, program):
                argv.append("--open")
            if six.main(argv) != 0:
                raise SetupError(f"strmap build failed for {program}")
        return wanted
    if info is not None:
        raise SetupError(f"port {port} is serving another project; stop it "
                         f"(ghidra_mcp stop --port {port}) and re-run")
    args = argparse.Namespace(port=port, project=record["gpr"], program=wanted[0].lstrip("/"),
                              java="", jar="", bind=ghidra_mcp.DEFAULT_BIND, heap="6g", all=False)
    if ghidra_mcp.start(args) != 0:
        raise SetupError(f"could not start a GhidraMCP server on {port} for {record['gpr']}")
    try:
        if not _wait_served(port, record["project_name"], SERVER_WAIT):
            raise SetupError(f"server on {port} did not come up within {SERVER_WAIT} s")
        for program in wanted:
            opened = _program_open(port, program)
            argv = ["build", "--port", str(port), "--program", program, "--out", str(out)]
            if not opened:
                argv.append("--open")
            if six.main(argv) != 0:
                raise SetupError(f"strmap build failed for {program}")
    finally:
        ghidra_mcp.stop(argparse.Namespace(port=port, project="", program="", java="", jar=""))
    return wanted


def ensure_refs_index(root: Path, *, dry_run: bool, log=print) -> None:
    from tools.research import a6700_refs as refs
    image, base = refs.resolve_image(None, None)
    if dry_run:
        log(f"refs index: {refs.index_path(image, base)}")
        return
    path, info = refs.ensure_index(image, base)
    log(f"refs index: {'built' if info.get('built') else 'up to date'} ({path.name})")


# ------------------------------------------------------------------ BSim (Gap 6)
#
# One H2 BSim database built from derived projects only (never the shared ones):
# `bsim add <target>` adds every program of a derived target, `bsim query <target> FUNC...`
# returns the nearest functions over all added programs. With only ILCE-6700 2.00 present a
# query finds the function itself (similarity 1.0); it returns cross-binary leads as soon as a
# sibling image (ILCE-7M4, ILME-FX30, ILCE-7CM2) or a second a6700 firmware version is a
# target in derived_inputs.toml and added. Matches are leads [I], not contracts.

BSIM_REL = DERIVED_REL / "bsim"
BSIM_DB = "a6700"
BSIM_TEMPLATE = "medium_nosize"   # size-agnostic: ARM32 CP and AArch64 AP in one database


def bsim_url(root: Path = PROJECT_ROOT) -> str:
    return "file:/" + (root / BSIM_REL / BSIM_DB).resolve().as_posix().lstrip("/")


def bsim_tool(config: dict) -> Path:
    import os
    home = Path(config["ghidra_home"])
    return home / "support" / ("bsim.bat" if os.name == "nt" else "bsim")


def _target_record(root: Path, target: str) -> dict:
    from tools.research import annotations
    rec = annotations.read_latest(root, target) if target == "cp" else read_pointer(root, target)
    if rec is None or not Path(rec["gpr"]).is_file():
        raise SetupError(f"{target}: no derived project; run derived_ghidra ensure --targets {target}")
    return rec


def _run(argv: list[str], env: dict | None = None) -> tuple[int, str]:
    import os
    import subprocess
    proc = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env=dict(os.environ, **(env or {})))
    return proc.returncode, proc.stdout + proc.stderr


def bsim_add(target: str, *, root: Path = PROJECT_ROOT, config: dict | None = None, log=print) -> dict:
    """Create the database on first use and add the target's programs (idempotent per key)."""
    config = config or host_config()
    check_ghidra(config)
    rec = _target_record(root, target)
    from tools.research import annotations
    if annotations.project_locked(Path(rec["project_dir"])):
        raise SetupError(f"{rec['project_name']} is open (a server or build holds its lock); stop it "
                         f"(ghidra_mcp stop --port 8093) and re-run")
    tool = bsim_tool(config)
    (root / BSIM_REL).mkdir(parents=True, exist_ok=True)
    state_path = root / BSIM_REL / "added.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.is_file() else {}
    key = rec.get("base_key") or rec.get("key")
    if state.get(target, {}).get("key") == key:
        log(f"bsim {target}: up to date ({rec['project_name']})")
        return state[target]
    t0 = time.monotonic()
    if not (root / BSIM_REL / f"{BSIM_DB}.mv.db").is_file():
        code, text = _run([str(tool), "createdatabase", bsim_url(root), BSIM_TEMPLATE,
                           "--name", "a6700-derived"])
        if code:
            raise SetupError(f"bsim createdatabase failed:\n{text[-2000:]}")
    gurl = "ghidra:/" + Path(rec["project_dir"]).resolve().as_posix().lstrip("/") + "/" + rec["project_name"]
    code, text = _run([str(tool), "generatesigs", gurl, "--bsim", bsim_url(root)])
    if code:
        raise SetupError(f"bsim generatesigs failed for {target}:\n{text[-3000:]}")
    code, listing = _run([str(tool), "getexecount", bsim_url(root)])
    import re
    counts = re.findall(r"(?i)executable count:?\s*(\d+)|^(\d+)$", listing, re.M)
    entry = {"key": key, "project": rec["project_name"], "seconds": round(time.monotonic() - t0, 1),
             "added_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
             "executables_in_db": next((int(a or b) for a, b in counts), None)}
    state[target] = entry
    state_path.write_text(json.dumps(state, indent=1), encoding="utf-8")
    log(f"bsim {target}: added {rec['project_name']} in {entry['seconds']} s "
        f"({entry['executables_in_db']} executables in the database)")
    return entry


def bsim_query(target: str, functions: list[str], *, program: str = "", similarity: float = 0.7,
               max_hits: int = 10, root: Path = PROJECT_ROOT, config: dict | None = None) -> dict:
    """Nearest functions in the database for FUNCTIONS (addresses or names) of the target's
    program; live through the derived server backend when it serves this project, else a
    read-only headless run."""
    from tools.research import annotations, ghidra_mcp
    config = config or host_config()
    check_ghidra(config)
    rec = _target_record(root, target)
    if not (root / BSIM_REL / f"{BSIM_DB}.mv.db").is_file():
        raise SetupError(f"no BSim database; run derived_ghidra bsim add {target}")
    program = program or rec.get("program_name") or Path(rec.get("image", "")).name
    if not program:
        raise SetupError(f"{target} has several programs; pass --program")
    out = (root / BSIM_REL / f"query-{target}.json").resolve()
    out.unlink(missing_ok=True)
    args = [bsim_url(root), str(out), str(similarity), str(max_hits)] + list(functions)
    script_dir = (root / "tools" / "research" / "ghidra").resolve()
    t0 = time.monotonic()
    served = annotations.served_latest(root, target) if target == "cp" else None
    if served:
        res = annotations._http("POST", f"/run_ghidra_script?program={program}",
                                {"script_name": str(script_dir / "BSimQuery.java"), "args": " ".join(args),
                                 "timeout_seconds": 600, "capture_output": True})
        mode = "live"
    else:
        analyze, java = check_ghidra(config)
        folder, _, leaf = program.rpartition("/")       # kmods: kmod/<name>.ko (-recursive import)
        argv = [str(analyze), rec["project_dir"], rec["project_name"] + ("/" + folder if folder else ""),
                "-process", leaf,
                "-noanalysis", "-readOnly", "-scriptPath", str(script_dir),
                "-postScript", "BSimQuery.java"] + args
        code = ghidra_mcp.run_headless(argv, {**__import__("os").environ,
                                              "JAVA_HOME": str(Path(java).parent.parent)}, echo=False)
        res, mode = {"exit": code}, "headless"
    try:
        result = json.loads(out.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise SetupError(f"bsim query produced no result ({res})")
    result.update(mode=mode, seconds=round(time.monotonic() - t0, 2))
    return result


# ------------------------------------------------------------------ entry point

def ensure_ready(targets=ALL_TARGETS, *, strmaps: bool = True, refs_index: bool = True,
                 dry_run: bool = False, appfw_rtti: bool = False, root: Path = PROJECT_ROOT,
                 config: dict | None = None, log=print) -> dict:
    """Build whatever is stale; return {target: record}. Raises SetupError with the exact fix."""
    config = config or host_config()
    check_ghidra(config)
    manifest = load_manifest(root)
    needed = sorted({i for t in targets for i in TARGETS[t].inputs})
    shas = check_inputs(needed, root, manifest)
    results = {}
    if refs_index and "cp" in targets:
        ensure_refs_index(root, dry_run=dry_run, log=log)
    for name in targets:
        target_shas = {i: shas[i] for i in TARGETS[name].inputs}
        results[name] = ensure_target(root, name, config, target_shas, dry_run=dry_run,
                                      appfw_rtti=appfw_rtti, log=log)
        if strmaps and TARGETS[name].strmap_programs:
            ensure_strmaps(root, results[name], TARGETS[name].strmap_programs,
                           dry_run=dry_run, log=log)
    return results


def status_lines(root: Path = PROJECT_ROOT) -> list[str]:
    lines = []
    for name in ALL_TARGETS:
        rec = read_pointer(root, name) if name != "cp" else None
        if name == "cp":
            from tools.research import annotations
            rec = annotations.read_latest(root, "cp")
        if rec is None:
            lines.append(f"{name:<9} not built")
        else:
            lines.append(f"{name:<9} {rec['project_name']}  built {rec.get('built_utc')} "
                         f"in {rec.get('seconds')} s  {rec.get('gpr')}")
    return lines


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("ensure", help="build every stale derived project, strmap and index")
    p.add_argument("--targets", default=",".join(ALL_TARGETS))
    p.add_argument("--no-strmaps", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--appfw-rtti", action="store_true",
                   help="also run RecoverClassesFromRTTIScript on appFw.so (slow)")
    sub.add_parser("status")
    b = sub.add_parser("bsim", help="cross-binary matching on an H2 BSim database of derived projects")
    bsub = b.add_subparsers(dest="bsim_cmd", required=True)
    ba = bsub.add_parser("add", help="add a derived target's programs to the database")
    ba.add_argument("target", choices=ALL_TARGETS)
    bq = bsub.add_parser("query", help="nearest functions for FUNC (address or name)")
    bq.add_argument("target", choices=ALL_TARGETS)
    bq.add_argument("functions", nargs="+")
    bq.add_argument("--program", default="", help="program of a multi-program target (kmods: kmod/<name>.ko)")
    bq.add_argument("--similarity", type=float, default=0.7)
    bq.add_argument("--max", type=int, default=10)
    bq.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.cmd == "bsim":
        try:
            if args.bsim_cmd == "add":
                bsim_add(args.target)
                return 0
            res = bsim_query(args.target, args.functions, program=args.program,
                             similarity=args.similarity, max_hits=args.max)
        except SetupError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps(res, indent=1))
            return 0
        for q in res["queries"]:
            print(f"{q['query']} {q.get('name', '')}" + (f": {q['error']}" if "error" in q else ""))
            for h in q.get("matches", []):
                print(f"  {h['similarity']:.3f} sig {h['significance']:.1f}  {h['executable']} "
                      f"{h['addr']} {h['function']}")
        print(f"({res['mode']}, {res['seconds']} s)")
        return 0
    if args.cmd == "status":
        for line in status_lines():
            print(line)
        return 0
    targets = [t for t in args.targets.split(",") if t]
    unknown = sorted(set(targets) - set(ALL_TARGETS))
    if unknown:
        print(f"error: unknown targets {unknown}; choose from {ALL_TARGETS}", file=sys.stderr)
        return 2
    try:
        ensure_ready(targets, strmaps=not args.no_strmaps, dry_run=args.dry_run,
                     appfw_rtti=args.appfw_rtti)
    except SetupError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
