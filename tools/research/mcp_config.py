"""Generate per-host MCP client configuration for the workspace harnesses.

  python -m tools.research.mcp_config show
  python -m tools.research.mcp_config show --format codex
  python -m tools.research.mcp_config write

The MCP launch command is inherently host-specific (a native HTTP bridge on macOS,
``wsl.exe`` on Windows, ``python3`` inside WSL/Linux), so the client config files
are generated per host instead of being synced byte-for-byte. The *recipe* lives in
Git and ``scripts/bootstrap`` calls ``write`` after provisioning the interpreter;
the outputs are ignored by Git and Syncthing (see ``docs/HOST_SWITCHING.md``).

Written files: ``.mcp.json`` (Claude Code / Copilot workspace) and
``.cursor/mcp.json`` (Cursor), both ``mcpServers``; ``.vscode/mcp.json`` (VS Code
Copilot), ``servers``. ``--format codex`` prints the matching ``~/.codex/config.toml``
snippet without touching the user's file.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

from project_paths import PROJECT_ROOT, host_config

DEFAULT_WSL_DISTRO = "REA-Ubuntu-24.04"
WSL_PYTHON = "/usr/bin/python3"
DEFAULT_BRIDGE = Path.home() / ".local" / "bin" / "bridge-mcp-ghidra"
WORKSPACE_SERVERS = ("pyghidra", "ghidra", "reverify")


def wsl_distro(override: str = "") -> str:
    return override or os.environ.get("A6400_WSL_DISTRO", DEFAULT_WSL_DISTRO)


def ghidra_bridge(bridge=None, port: int = 8089, project: str = "") -> dict:
    """macOS: stdio bridge in front of one headless GhidraMCP HTTP server.

    The URL is pinned (``GHIDRA_MCP_PIN_URL``) and the project named, so the bridge never
    drifts to another local instance by socket discovery, and no agent needs
    ``connect_instance`` (which moves every agent sharing the bridge).
    """
    env = {"GHIDRA_MCP_URL": f"http://127.0.0.1:{port}", "GHIDRA_MCP_PIN_URL": "1"}
    if project:
        env["GHIDRA_MCP_PROJECT"] = project
    return {
        "type": "stdio",
        "command": str(bridge or os.environ.get("A6400_GHIDRA_MCP_BRIDGE", DEFAULT_BRIDGE)),
        "args": [],
        "env": env,
    }


# MCP server name per shared A6700 Ghidra port; "ghidra" keeps the historical tool prefix.
A6700_BRIDGE_NAMES = {8089: "ghidra", 8090: "ghidra-appfw", 8091: "ghidra-cp"}


def a6700_bridges(bridge=None) -> dict:
    """One pinned bridge per shared A6700 server (see ghidra_mcp.A6700_SERVERS)."""
    from tools.research.ghidra_mcp import A6700_SERVERS
    return {A6700_BRIDGE_NAMES[s.port]: ghidra_bridge(bridge, s.port, s.name)
            for s in A6700_SERVERS if s.port in A6700_BRIDGE_NAMES}


def wsl_workspace_server(name: str, distro: str = "", *, native: bool) -> dict:
    """The pinned WSL workspace MCP launcher, run through wsl.exe or python3 directly."""
    if native:
        return {"type": "stdio", "command": "${SystemRoot}\\System32\\wsl.exe",
                "args": ["--distribution", wsl_distro(distro), "--exec", WSL_PYTHON, "-u",
                         "-m", "tools.research.mcp_workspace", name]}
    return {"type": "stdio", "command": sys.executable, "args": ["-u", "-m",
            "tools.research.mcp_workspace", name]}


def servers_for(platform: str, *, bridge=None, distro: str = "") -> dict:
    """Server table for the given platform (name -> stdio server definition)."""
    if platform == "macos":
        return a6700_bridges(bridge)
    native = platform == "windows"
    return {name: wsl_workspace_server(name, distro, native=native) for name in WORKSPACE_SERVERS}


def write_configs(root=PROJECT_ROOT, *, platform=None, bridge=None, distro: str = "") -> list[Path]:
    platform = platform or host_config(root)["platform"]
    servers = servers_for(platform, bridge=bridge, distro=distro)
    written = []
    for relative, payload in (
        (Path(".mcp.json"), {"mcpServers": servers}),
        (Path(".cursor") / "mcp.json", {"mcpServers": servers}),
        (Path(".vscode") / "mcp.json", {"servers": servers}),
    ):
        destination = Path(root) / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        written.append(destination)
    return written


def codex_toml(servers: dict) -> str:
    lines = []
    for name, server in servers.items():
        lines.append(f"[mcp_servers.{name}]")
        lines.append(f'command = {json.dumps(server["command"])}')
        if server.get("args"):
            rendered = ", ".join(json.dumps(arg) for arg in server["args"])
            lines.append(f"args = [{rendered}]")
        if server.get("env"):
            lines.append("")
            lines.append(f"[mcp_servers.{name}.env]")
            for key, value in server["env"].items():
                lines.append(f"{key} = {json.dumps(value)}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)
    show = sub.add_parser("show", help="print the resolved config")
    show.add_argument("--format", choices=("json", "codex"), default="json")
    write = sub.add_parser("write", help="write .mcp.json, .cursor/ and .vscode/ configs")
    write.add_argument("--print", action="store_true", help="also print the written paths")
    for child in (show, write):
        child.add_argument("--platform", default="")
        child.add_argument("--distro", default="")
    args = parser.parse_args(argv)

    config = host_config()
    platform = args.platform or config["platform"]
    servers = servers_for(platform, distro=args.distro)
    if args.action == "show":
        print(codex_toml(servers) if args.format == "codex" else json.dumps({"mcpServers": servers}, indent=2))
        return 0
    written = write_configs(platform=platform, distro=args.distro)
    for path in written:
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
