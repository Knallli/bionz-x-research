"""ILCE-6700 (sony-a6700) environment readiness and pinning.

  python -m tools.research.a6700_env            # checklist for the whole a6700 toolchain
  python -m tools.research.a6700_env --json
  python -m tools.research.a6700_env --write-config

The a6700 workflow needs a repository interpreter with capstone/unicorn/pyelftools,
the patched QEMU binary, the boot inputs under ``artifacts/a6700-boot``, Ghidra 12.2
with the a6700 projects and the GhidraMCP jar. This module reports each of them and
``--write-config`` pins the resolved host paths to
``artifacts/.host-state/<platform>/hostconfig.json`` (never synced). It does not download or
generate proprietary inputs: a missing boot input is a reported gap, not a silent
success. ``scripts/bootstrap`` runs this after provisioning the interpreter.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys

from project_paths import PROJECT_ROOT, host_config
from tools.research import a6700_run as run
from tools.research.ghidra_mcp import A6700_SERVERS
from tools.research.host_check import write_config

GHIDRA_JAR = PROJECT_ROOT / "artifacts" / "tools" / "ghidra-mcp" / "src" / "target" / "GhidraMCP-7.1.0.jar"
GHIDRA_PROJECTS = tuple(server.project for server in A6700_SERVERS)
BOOT_INPUTS = (run.EMMC_BASE, run.KERNEL, run.DTB, run.INITRD, run.AVCAM, run.KEMCO, run.BACKUP)
MODULES = (("capstone", True), ("unicorn", True), ("elftools", True))


def module_state(name: str, required: bool) -> tuple[str, str]:
    found = importlib.util.find_spec(name) is not None
    if found:
        return "PASS", "importable"
    return ("WARN" if required else "PASS"), ("not installed" if required else "optional, skipped")


def build_checks(config: dict) -> list[dict]:
    checks: list[dict] = []

    def add(name, status, detail):
        checks.append({"name": name, "status": status, "detail": detail})

    interpreter = Path(config["repo_python"])
    add("repo interpreter", "PASS" if interpreter.is_file() else "WARN",
        f"{interpreter}" + ("" if interpreter.is_file() else " (no venv/; run scripts/bootstrap)"))
    for name, required in MODULES:
        status, detail = module_state(name, required)
        add(f"module {name}", status, detail)

    qemu = Path(run.QBIN)
    add("qemu binary (QBIN)", "PASS" if qemu.is_file() else "FAIL",
        f"{qemu}" + ("" if qemu.is_file() else " (build emulators/qemu-a6700 or set QBIN)"))
    add("qemu-img", "PASS" if shutil.which("qemu-img") else "FAIL",
        shutil.which("qemu-img") or "not on PATH")

    for path in BOOT_INPUTS:
        relative = path.relative_to(PROJECT_ROOT) if PROJECT_ROOT in path.parents else path
        add(f"input {path.name}", "PASS" if path.is_file() else "WARN",
            str(relative) + ("" if path.is_file() else " (proprietary; sync or recapture)"))

    ghidra_home = config.get("ghidra_home", "")
    add("ghidra home", "PASS" if ghidra_home and Path(ghidra_home).is_dir() else "WARN",
        ghidra_home or "(unset; set GHIDRA_HOME)")
    projects_root = config.get("ghidra_projects", "") or str(Path.home() / "ghidra-projects")
    for name in GHIDRA_PROJECTS:
        project = Path(projects_root) / name
        add(f"project {name}", "PASS" if project.exists() else "WARN",
            str(project) + ("" if project.exists() else " (build/import with Ghidra)"))
    add("ghidra-mcp jar", "PASS" if GHIDRA_JAR.is_file() else "WARN",
        str(GHIDRA_JAR.relative_to(PROJECT_ROOT))
        + ("" if GHIDRA_JAR.is_file() else " (build artifacts/tools/ghidra-mcp/src)"))
    return checks


def overall(checks: list[dict]) -> str:
    order = {"PASS": 0, "WARN": 1, "FAIL": 2}
    return max((c["status"] for c in checks), key=order.get, default="PASS")


def format_report(config: dict, checks: list[dict]) -> str:
    width = max(len(c["name"]) for c in checks)
    lines = [f"a6700 host  {config['platform']} / {config['arch']}   root {config['repo_root']}",
             f"host config {config['config_path']}",
             f"{'check':<{width}}  status  detail", f"{'-' * width}  ------  {'-' * 40}"]
    for check in checks:
        lines.append(f"{check['name']:<{width}}  {check['status']:<6}  {check['detail']}")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--write-config", action="store_true")
    args = parser.parse_args(argv)

    config = host_config()
    if args.write_config:
        destination = write_config(config, config["config_path"])
        print(f"wrote {destination}")
        return 0
    checks = build_checks(config)
    if args.json:
        print(json.dumps({"config": config, "checks": checks}, indent=2))
        return 0
    print(format_report(config, checks))
    result = overall(checks)
    print(f"\noverall: {result}")
    return 1 if result == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
