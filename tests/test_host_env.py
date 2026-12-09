"""Host-environment resolution and launcher contracts; standard library only.

Covers the cross-machine path layer (project_paths host functions), the
GhidraMCP launcher argv, the host-config pinning and the a6700 readiness
report. No device, server or firmware access.
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from project_paths import (
    HOST_STATE_REL,
    host_config,
    host_config_path,
    host_platform,
    host_state_dir,
    repo_python,
)
from tools.research import a6700_run
from tools.research.a6700_env import build_checks, overall
from tools.research.ghidra_mcp import build_command, classpath, resolve_project
from tools.research.host_check import port_is_free, sync_safe, write_config
from tools.research.mcp_config import codex_toml, servers_for, write_configs


class HostPlatformTests(unittest.TestCase):
    def test_returns_a_known_platform(self):
        self.assertIn(host_platform({}), {"macos", "windows", "wsl", "linux"})

    def test_wsl_distro_env_selects_wsl(self):
        with patch("project_paths.sys.platform", "linux"):
            self.assertEqual(host_platform({"WSL_DISTRO_NAME": "Ubuntu"}), "wsl")


class HostConfigTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def test_environment_override_wins(self):
        config = host_config(self.root, env={"A6400_TOOLS_ROOT": "/opt/tools"})
        self.assertEqual(config["tools_root"], os.path.normpath("/opt/tools"))

    def test_a6700_qemu_build_key_has_wsl_default_and_env_override(self):
        with patch("project_paths.host_platform", lambda env=None: "wsl"):
            wsl = host_config(self.root, env={})
            override = host_config(self.root, env={"A6700_QEMU_BUILD": "/opt/q"})
        self.assertEqual(wsl["a6700_qemu_build"], str(Path("~/qemu-a6700-build").expanduser()))
        self.assertNotEqual(wsl["a6700_qemu_build"], wsl["qemu_build"])
        self.assertEqual(override["a6700_qemu_build"], os.path.normpath("/opt/q"))

    def test_stored_config_is_read_and_environment_still_wins(self):
        path = host_config_path(self.root, host_platform({}))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({
            "schema_version": 1, "ghidra_projects": "/stored/projects",
            "ghidra_home": "/stored/ghidra",
        }), encoding="utf-8")
        stored = host_config(self.root, env={})
        self.assertEqual(stored["ghidra_projects"], os.path.normpath("/stored/projects"))
        overridden = host_config(self.root, env={"GHIDRA_HOME": "/env/ghidra"})
        self.assertEqual(overridden["ghidra_home"], os.path.normpath("/env/ghidra"))

    def test_unsupported_schema_is_rejected(self):
        path = host_config_path(self.root, host_platform({}))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"schema_version": 99}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "host config schema"):
            host_config(self.root, env={})

    def test_repo_python_prefers_a_repository_venv_then_falls_back(self):
        self.assertEqual(repo_python(self.root), Path(sys.executable))
        for relative in ("venv/bin/python", "venv/Scripts/python.exe"):
            with self.subTest(relative=relative):
                candidate = self.root / relative
                candidate.parent.mkdir(parents=True, exist_ok=True)
                candidate.write_text("#!/bin/sh\n", encoding="utf-8")
                self.assertEqual(repo_python(self.root), candidate)
                candidate.unlink()

    def test_host_state_dir_is_created_under_the_ignored_prefix(self):
        directory = host_state_dir(self.root, "macos")
        self.assertTrue(directory.is_dir())
        self.assertEqual(directory, self.root / HOST_STATE_REL / "macos")


class WriteConfigTests(unittest.TestCase):
    def test_write_config_pins_only_schema_and_path_keys(self):
        with tempfile.TemporaryDirectory() as temporary:
            config = host_config(temporary, env={})
            destination = Path(temporary) / "nested" / "hostconfig.json"
            write_config(config, destination)
            payload = json.loads(destination.read_text(encoding="utf-8"))
            self.assertEqual(payload["schema_version"], 1)
            self.assertNotIn("platform", payload)
            self.assertIn("ghidra_projects", payload)


class PortTests(unittest.TestCase):
    def test_sync_safe_only_without_heavy_processes(self):
        self.assertTrue(sync_safe({"processes": {"qemu": [], "ghidra": []}}))
        self.assertFalse(sync_safe({"processes": {"qemu": [1], "ghidra": []}}))
        self.assertFalse(sync_safe({"processes": {"qemu": [], "ghidra": [2]}}))

    def test_port_is_free_uses_the_injected_probe(self):
        self.assertTrue(port_is_free(1, is_free=lambda _port: True))
        self.assertFalse(port_is_free(1, is_free=lambda _port: False))


class GhidraMcpTests(unittest.TestCase):
    def test_build_command_carries_classpath_and_target(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "Ghidra" / "Framework" / "Dummy" / "lib").mkdir(parents=True)
            (root / "Ghidra" / "Framework" / "Dummy" / "lib" / "dummy.jar").write_bytes(b"")
            config = {"ghidra_home": str(root), "ghidra_projects": str(root / "projects")}
            jar = root / "GhidraMCP.jar"
            command = build_command(config, java="/usr/bin/java", jar=jar,
                                    project=root / "x.gpr", port=8089, bind="127.0.0.1", heap="4g")
            self.assertEqual(command[0], "/usr/bin/java")
            self.assertIn("com.xebyte.headless.GhidraMCPHeadlessServer", command)
            self.assertIn(str(jar), command[command.index("-classpath") + 1])
            self.assertEqual(command[command.index("--port") + 1], "8089")
            self.assertEqual(command[command.index("--project") + 1], str(root / "x.gpr"))
            home_flag = next(item for item in command if item.startswith("-Dghidra.home="))
            self.assertEqual(home_flag, f"-Dghidra.home={root}")

    def test_classpath_joins_with_the_host_separator(self):
        with tempfile.TemporaryDirectory() as temporary:
            self.assertEqual(classpath(Path(temporary), Path("/x/j.jar")),
                             str(Path("/x/j.jar")))

    def test_project_defaults_to_the_host_ghidra_projects_root(self):
        config = {"ghidra_projects": "/somewhere/ghidra-projects"}
        self.assertEqual(resolve_project(config, ""),
                         Path("/somewhere/ghidra-projects/a6700-headless.gpr"))


class McpConfigTests(unittest.TestCase):
    def test_macos_pins_one_bridge_per_shared_a6700_server(self):
        # Each bridge must be pinned to its own port and project: an unpinned bridge
        # follows socket discovery to whichever local instance it finds first.
        servers = servers_for("macos", bridge="/opt/bin/bridge")
        urls = {name: s["env"]["GHIDRA_MCP_URL"] for name, s in servers.items()}
        self.assertEqual(len(set(urls.values())), len(servers))
        self.assertEqual(urls["ghidra"], "http://127.0.0.1:8089")
        for server in servers.values():
            self.assertEqual(server["command"], "/opt/bin/bridge")
            self.assertEqual(server["env"]["GHIDRA_MCP_PIN_URL"], "1")
            self.assertTrue(server["env"]["GHIDRA_MCP_PROJECT"])

    def test_every_platform_gets_the_same_three_pinned_bridges(self):
        reference = servers_for("macos", bridge="/opt/bin/bridge")
        self.assertEqual(set(reference), {"ghidra", "ghidra-appfw", "ghidra-cp"})
        for platform in ("windows", "wsl", "linux"):
            self.assertEqual(servers_for(platform, bridge="/opt/bin/bridge"), reference)

    def test_write_configs_emits_each_harness_with_its_own_key(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            written = write_configs(root, platform="macos", bridge="/opt/bin/bridge")
            self.assertEqual(len(written), 3)
            claude = json.loads((root / ".mcp.json").read_text(encoding="utf-8"))
            cursor = json.loads((root / ".cursor" / "mcp.json").read_text(encoding="utf-8"))
            vscode = json.loads((root / ".vscode" / "mcp.json").read_text(encoding="utf-8"))
            self.assertIn("mcpServers", claude)
            self.assertIn("mcpServers", cursor)
            self.assertIn("servers", vscode)
            self.assertNotIn("mcpServers", vscode)

    def test_codex_toml_renders_the_server_table(self):
        rendered = codex_toml(servers_for("windows", bridge="/opt/bin/bridge"))
        self.assertIn("[mcp_servers.ghidra]", rendered)
        self.assertIn("[mcp_servers.ghidra-cp.env]", rendered)


class A6700ReadinessTests(unittest.TestCase):
    def test_build_checks_reports_named_statuses(self):
        config = host_config(env={})
        checks = build_checks(config)
        names = {check["name"] for check in checks}
        self.assertIn("qemu binary (QBIN)", names)
        self.assertIn("ghidra-mcp jar", names)
        self.assertIn(f"input {a6700_run.EMMC_BASE.name}", names)  # the name follows A6700_EMMC
        self.assertTrue(all(check["status"] in {"PASS", "WARN", "FAIL"} for check in checks))
        self.assertIn(overall(checks), {"PASS", "WARN", "FAIL"})


if __name__ == "__main__":
    unittest.main()
