"""headless-import command construction and refusal checks for ghidra_mcp.

Constructed inputs only: a fake Ghidra home, a fake repository root under
``artifacts/tests``, and a mocked Java resolver. No Ghidra, Java, git or device access.
"""
import hashlib
import io
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import Mock, patch

from project_paths import PROJECT_ROOT
from tools.research import ghidra_mcp as mcp

# Relative on purpose: the JAVA_HOME assertions must hold for POSIX and Windows spellings.
FAKE_JAVA = str(Path("jdk-25") / "bin" / ("java.exe" if os.name == "nt" else "java"))
FAKE_JAVA_HOME = str(Path("jdk-25"))


class HeadlessImportTests(unittest.TestCase):
    def setUp(self):
        base = PROJECT_ROOT / "artifacts" / "tests" / "ghidra-mcp-headless"
        base.mkdir(parents=True, exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(dir=base)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.ghidra_home = self.root / "ghidra"
        (self.ghidra_home / "support").mkdir(parents=True)
        (self.ghidra_home / "support" / mcp._HEADLESS_NAME).write_text("#!/bin/sh\n", encoding="utf-8")
        self.binary = self.root / "a6700.elf"
        self.binary.write_bytes(b"\x7fELF-fixture")
        self.config = {"platform": "macos", "repo_root": str(self.repo),
                       "ghidra_home": str(self.ghidra_home)}
        self.project_dir = self.root / "projects"  # outside the repository
        # Git is never consulted for fixtures that are not under the real repository.
        tracked = patch.object(mcp, "tracked_paths", return_value=[])
        tracked.start()
        self.addCleanup(tracked.stop)
        java = patch.object(mcp, "resolve_java", return_value=FAKE_JAVA)
        self.resolve_java = java.start()
        self.addCleanup(java.stop)

    def plan(self, **overrides):
        kwargs = {"source_file": str(self.binary), "project_dir": str(self.project_dir),
                  "project_name": "a6700"}
        kwargs.update(overrides)
        return mcp.plan_headless_import(self.config, **kwargs)

    def test_default_command_is_exact(self):
        argv, _ = self.plan()
        self.assertEqual(argv, [
            str(self.ghidra_home / "support" / mcp._HEADLESS_NAME),
            str(self.project_dir.resolve()), "a6700", "-import", str(self.binary.resolve()),
            "-processor", "AARCH64:LE:64:v8A",
        ])

    def test_small_program_analyses_and_large_program_defaults_to_noanalysis(self):
        argv, _ = self.plan()
        self.assertNotIn("-noanalysis", argv)
        with patch.object(mcp, "LARGE_PROGRAM_BYTES", 4):
            argv, _ = self.plan()
            self.assertIn("-noanalysis", argv)
            argv, _ = self.plan(analysis=True)
            self.assertNotIn("-noanalysis", argv)
        argv, _ = self.plan(analysis=False)
        self.assertIn("-noanalysis", argv)

    def test_limits_overwrite_and_processor_flags(self):
        argv, _ = self.plan(max_cpu=4, timeout=900, overwrite=True, processor="ARM:LE:32:v7")
        self.assertEqual(argv[argv.index("-max-cpu") + 1], "4")
        self.assertEqual(argv[argv.index("-analysisTimeoutPerFile") + 1], "900")
        self.assertIn("-overwrite", argv)
        self.assertEqual(argv[argv.index("-processor") + 1], "ARM:LE:32:v7")

    def test_overwrite_is_never_implied(self):
        argv, _ = self.plan()
        self.assertNotIn("-overwrite", argv)

    def test_post_script_by_path_sets_script_path_and_goes_last(self):
        script = self.root / "scripts" / "Probe.java"
        script.parent.mkdir()
        script.write_text("// fixture\n", encoding="utf-8")
        argv, _ = self.plan(max_cpu=2, post_script=str(script), script_args=["one", "two"])
        self.assertEqual(argv[-6:], ["-scriptPath", str(script.parent.resolve()),
                                     "-postScript", "Probe.java", "one", "two"])

    def test_post_script_by_bare_name_has_no_script_path(self):
        argv, _ = self.plan(post_script="Probe.java")
        self.assertNotIn("-scriptPath", argv)
        self.assertEqual(argv[-2:], ["-postScript", "Probe.java"])

    def test_java_home_comes_from_resolved_java_and_environ_is_copied(self):
        _, env = self.plan()
        self.assertEqual(env["JAVA_HOME"], FAKE_JAVA_HOME)
        self.resolve_java.assert_called_once_with(self.config, "")
        _, env = self.plan(java="/elsewhere/bin/java")
        self.resolve_java.assert_called_with(self.config, "/elsewhere/bin/java")
        self.assertIsNot(env, mcp.os.environ)

    def test_missing_java_is_refused(self):
        self.resolve_java.return_value = None
        with self.assertRaisesRegex(ValueError, "no Java found"):
            self.plan()

    def test_missing_analyze_headless_is_refused(self):
        (self.ghidra_home / "support" / mcp._HEADLESS_NAME).unlink()
        with self.assertRaisesRegex(ValueError, "analyzeHeadless not found"):
            self.plan()

    def test_unset_ghidra_home_is_refused(self):
        self.config["ghidra_home"] = ""
        with self.assertRaisesRegex(ValueError, "ghidra_home is unset"):
            self.plan()

    def test_sha256_match_and_mismatch(self):
        digest = hashlib.sha256(self.binary.read_bytes()).hexdigest()
        self.plan(sha256=digest.upper())
        with self.assertRaisesRegex(ValueError, "sha256 mismatch"):
            self.plan(sha256="0" * 64)

    def test_missing_import_file_is_refused(self):
        with self.assertRaisesRegex(ValueError, "import file not found"):
            self.plan(source_file=str(self.root / "absent.elf"))

    def test_project_name_must_be_plain(self):
        for name in ("", ".", "..", "nested/name", "back\\slash"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "plain name"):
                self.plan(project_name=name)

    def test_refuses_repository_root_and_tracked_repo_paths(self):
        with self.assertRaisesRegex(ValueError, "outside artifacts"):
            self.plan(project_dir=str(self.repo))
        with self.assertRaisesRegex(ValueError, "outside artifacts"):
            self.plan(project_dir=str(self.repo / "ghidra-projects"))

    def test_refuses_symlink_into_repository(self):
        link = self.root / "link"
        try:
            link.symlink_to(self.repo, target_is_directory=True)
        except OSError as error:  # Windows needs developer mode or admin rights for symlinks
            self.skipTest(f"symlinks unavailable on this host: {error}")
        with self.assertRaisesRegex(ValueError, "outside artifacts"):
            self.plan(project_dir=str(link))

    def test_artifacts_inside_repository_is_allowed_when_untracked(self):
        artifacts = self.repo / "artifacts"
        with patch.object(mcp, "tracked_paths", return_value=[]) as tracked:
            argv, _ = self.plan(project_dir=str(artifacts / "proj"))
            tracked.assert_called_once()
        self.assertEqual(argv[1], str((artifacts / "proj").resolve()))

    def test_refuses_tracked_paths_and_unverifiable_tracking(self):
        artifacts = self.repo / "artifacts"
        with patch.object(mcp, "tracked_paths", return_value=["artifacts/proj/a6700.gpr"]):
            with self.assertRaisesRegex(ValueError, "git-tracked"):
                self.plan(project_dir=str(artifacts / "proj"))
        with patch.object(mcp, "tracked_paths", return_value=None):
            with self.assertRaisesRegex(ValueError, "cannot verify"):
                self.plan(project_dir=str(artifacts / "proj"))

    def test_script_args_require_post_script_and_limits_are_non_negative(self):
        with self.assertRaisesRegex(ValueError, "requires --post-script"):
            self.plan(script_args=["x"])
        with self.assertRaisesRegex(ValueError, ">= 0"):
            self.plan(max_cpu=-1)

    def test_missing_post_script_path_is_refused(self):
        with self.assertRaisesRegex(ValueError, "post script not found"):
            self.plan(post_script=str(self.root / "absent.java"))


class HeadlessImportCliTests(unittest.TestCase):
    def setUp(self):
        base = PROJECT_ROOT / "artifacts" / "tests" / "ghidra-mcp-headless"
        base.mkdir(parents=True, exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(dir=base)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.ghidra_home = self.root / "ghidra"
        (self.ghidra_home / "support").mkdir(parents=True)
        (self.ghidra_home / "support" / mcp._HEADLESS_NAME).write_text("", encoding="utf-8")
        self.binary = self.root / "a6700.elf"
        self.binary.write_bytes(b"fixture")
        self.config = {"platform": "macos", "repo_root": str(self.root / "repo"),
                       "ghidra_home": str(self.ghidra_home)}
        for target in (patch.object(mcp, "host_config", return_value=self.config),
                       patch.object(mcp, "resolve_java", return_value=FAKE_JAVA)):
            target.start()
            self.addCleanup(target.stop)

    def cli(self, *extra):
        argv = ["headless-import", "--file", str(self.binary),
                "--project-dir", str(self.root / "projects"), "--project-name", "a6700", *extra]
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = mcp.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_dry_run_prints_command_and_never_executes(self):
        with patch.object(mcp.subprocess, "Popen") as run, patch.object(mcp.subprocess, "run") as legacy:
            code, out, _ = self.cli()
        self.assertEqual(code, 0)
        run.assert_not_called()
        legacy.assert_not_called()
        self.assertIn(f"JAVA_HOME={Path(FAKE_JAVA).parent.parent}", out)
        self.assertIn("-import", out)
        self.assertIn("dry-run", out)

    def fake_headless(self, lines, returncode):
        process = Mock(stdout=iter(lines))
        process.wait.return_value = returncode
        return patch.object(mcp.subprocess, "Popen", return_value=process)

    def test_run_executes_argv_with_java_home(self):
        with self.fake_headless(["ok\n"], 3) as popen:
            code, out, _ = self.cli("--run", "--no-analysis")
        self.assertEqual(code, 3)
        argv = popen.call_args.args[0]
        self.assertIn("-noanalysis", argv)
        self.assertEqual(popen.call_args.kwargs["env"]["JAVA_HOME"], FAKE_JAVA_HOME)
        self.assertIn("ok\n", out)

    def test_run_creates_missing_project_dir(self):
        with self.fake_headless([], 0):
            code, _, _ = self.cli("--run", "--no-analysis")
        self.assertEqual(code, 0)
        self.assertTrue((self.root / "projects").is_dir())

    def test_failure_marker_with_exit_zero_is_a_failure(self):
        # Observed: duplicate program name without -overwrite logs "Import failed" and exits 0.
        lines = ["ERROR REPORT: Found conflicting program file in project: /libupdatertalk.so\n",
                 "ERROR REPORT: Import failed for file: file:///x.so\n"]
        with self.fake_headless(lines, 0):
            code, _, err = self.cli("--run", "--no-analysis")
        self.assertEqual(code, 1)
        self.assertIn("logged a failure", err)

    def test_success_report_with_exit_zero_passes(self):
        with self.fake_headless(["INFO  REPORT: Import succeeded\n"], 0):
            code, _, _ = self.cli("--run", "--no-analysis")
        self.assertEqual(code, 0)

    def test_refusal_exits_2_without_running(self):
        with patch.object(mcp.subprocess, "Popen") as run, patch.object(mcp.subprocess, "run") as legacy:
            code, _, err = self.cli("--run", "--sha256", "0" * 64)
        self.assertEqual(code, 2)
        self.assertIn("sha256 mismatch", err)
        run.assert_not_called()
        legacy.assert_not_called()

    def test_analysis_flags_are_mutually_exclusive(self):
        with self.assertRaises(SystemExit):
            with redirect_stderr(io.StringIO()):
                self.cli("--analysis", "--no-analysis")


class InstalledJdkTests(unittest.TestCase):
    def setUp(self):
        base = PROJECT_ROOT / "artifacts" / "tests" / "ghidra-mcp-headless"
        base.mkdir(parents=True, exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(dir=base)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def make_jdk(self, parent, name, launcher):
        bin_dir = parent / name / "bin"
        bin_dir.mkdir(parents=True)
        (bin_dir / launcher).write_text("", encoding="utf-8")
        return str(bin_dir / launcher)

    @unittest.skipIf(os.name == "nt", "Windows resolves bin/java to java.exe, so the Linux launcher-name check needs POSIX")
    def test_linux_roots_are_listed_newest_first(self):
        jvm = self.root / "jvm"
        older = self.make_jdk(jvm, "java-17-openjdk-amd64", "java")
        newer = self.make_jdk(jvm, "java-21-openjdk-amd64", "java")
        self.make_jdk(jvm, "java-25-openjdk-amd64", "java.exe")  # wrong launcher name for Linux
        with patch.object(mcp, "_jdk_locations", return_value=[(jvm, "*")]):
            self.assertEqual(mcp.installed_jdks("linux"), [newer, older])

    def test_linux_and_wsl_use_usr_lib_jvm(self):
        self.assertEqual(mcp._jdk_locations("linux"), [(Path("/usr/lib/jvm"), "*")])
        self.assertEqual(mcp._jdk_locations("wsl"), [(Path("/usr/lib/jvm"), "*")])

    def test_windows_finds_java_exe_under_program_files(self):
        programs = self.root / "Program Files"
        self.make_jdk(programs / "Java", "jdk-21.0.2", "java.exe")
        adoptium = self.make_jdk(programs / "Eclipse Adoptium", "jdk-25.0.1+8", "java.exe")
        self.make_jdk(programs / "Java", "jdk-17", "java")  # POSIX launcher name is ignored
        with patch.dict(os.environ, {"ProgramFiles": str(programs)}):
            found = mcp.installed_jdks("windows")
        self.assertEqual(found[0], adoptium)
        self.assertEqual(len(found), 2)

    def test_missing_roots_yield_nothing(self):
        with patch.object(mcp, "_jdk_locations", return_value=[(self.root / "absent", "*")]):
            self.assertEqual(mcp.installed_jdks("linux"), [])


class WindowsProcessProbeTests(unittest.TestCase):
    def test_tasklist_match_means_alive(self):
        listing = Mock(stdout='"java.exe","4242","Console","1","9,000 K"\n')
        with patch.object(mcp.subprocess, "run", return_value=listing) as run:
            self.assertTrue(mcp._windows_task_listed(4242))
        self.assertEqual(run.call_args.args[0][:2], ["tasklist", "/FI"])

    def test_quoted_pid_is_exact_not_a_prefix(self):
        listing = Mock(stdout='"java.exe","42424","Console","1","9,000 K"\n')
        with patch.object(mcp.subprocess, "run", return_value=listing):
            self.assertFalse(mcp._windows_task_listed(4242))

    def test_no_task_message_means_gone(self):
        listing = Mock(stdout="INFO: No tasks are running which match the specified criteria.\n")
        with patch.object(mcp.subprocess, "run", return_value=listing):
            self.assertFalse(mcp._windows_task_listed(4242))

    def test_failed_query_fails_closed(self):
        with patch.object(mcp.subprocess, "run", side_effect=OSError("no tasklist")):
            self.assertTrue(mcp._windows_task_listed(4242))


class DisplayCommandTests(unittest.TestCase):
    def test_display_quotes_for_the_host_shell(self):
        argv = ["C:/Program Files/Ghidra/analyzeHeadless", "proj"]
        expected = (subprocess.list2cmdline(argv) if os.name == "nt" else shlex.join(argv))
        self.assertEqual(mcp.display_command(argv), expected)


class GhidraJavaMinimumTests(unittest.TestCase):
    def setUp(self):
        base = PROJECT_ROOT / "artifacts" / "tests" / "ghidra-mcp-java-min"
        base.mkdir(parents=True, exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(dir=base)
        self.addCleanup(self.temporary.cleanup)
        self.home = Path(self.temporary.name) / "libexec"
        (self.home / "Ghidra").mkdir(parents=True)

    def write(self, text):
        (self.home / "Ghidra" / "application.properties").write_text(text, encoding="utf-8")

    def test_reads_declared_minimum_from_ghidra_12_2_layout(self):
        self.write("application.version=12.2\napplication.java.min=25\n"
                   "application.java.max=\napplication.java.compiler=25\n")
        self.assertEqual(mcp.ghidra_java_min(self.home), 25)

    def test_tolerates_spacing_and_crlf(self):
        self.write("application.java.min = 21\r\n")
        self.assertEqual(mcp.ghidra_java_min(str(self.home)), 21)

    def test_missing_key_or_file_falls_back_to_21(self):
        self.assertEqual(mcp.ghidra_java_min(self.home), mcp.JAVA_FALLBACK_MIN)
        self.write("application.version=12.2\n")
        self.assertEqual(mcp.ghidra_java_min(self.home), 21)
        self.assertEqual(mcp.ghidra_java_min(""), 21)
        self.assertEqual(mcp.ghidra_java_min(None), 21)

    def test_commented_key_is_not_a_declaration(self):
        self.write("#application.java.min=25\n")
        self.assertEqual(mcp.ghidra_java_min(self.home), 21)

    def test_env_report_includes_java_minimum(self):
        config = {"platform": "macos", "ghidra_home": str(self.home), "state_dir": "x",
                  "repo_root": str(self.home)}
        self.write("application.java.min=25\n")
        out = io.StringIO()
        args = Mock(jar="", java="", project="", json=True)
        with patch.object(mcp, "host_config", return_value=config), \
                patch.object(mcp, "resolve_java", return_value=""), \
                redirect_stdout(out):
            mcp.env_report(args)
        self.assertIn('"java_min": 25', out.getvalue())


if __name__ == "__main__":
    unittest.main()
