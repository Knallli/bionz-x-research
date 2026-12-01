import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools.research import a6700_preflight as p


class ParseJavaMajorTests(unittest.TestCase):
    def test_modern_and_legacy_version_strings(self):
        self.assertEqual(p.parse_java_major('openjdk version "17.0.21.0.3" 2026-10-24'), 17)
        self.assertEqual(p.parse_java_major('openjdk version "27" 2027-09-15'), 27)
        self.assertEqual(p.parse_java_major('java version "1.8.0_292"'), 8)

    def test_unparseable_output(self):
        self.assertIsNone(p.parse_java_major("Unable to locate a Java Runtime."))
        self.assertIsNone(p.parse_java_major(""))


class MissingModulesTests(unittest.TestCase):
    def test_all_importable(self):
        self.assertEqual(p.missing_modules(importer=lambda name: object()), [])

    def test_import_error_and_native_load_error_are_missing(self):
        def importer(name):
            if name == "capstone":
                raise ImportError("no module named capstone")
            if name == "unicorn":
                raise OSError("libunicorn.dylib: bad image")
            return object()

        self.assertEqual(p.missing_modules(importer=importer), ["unicorn", "capstone"])

    def test_checks_the_three_analysis_modules(self):
        seen = []
        p.missing_modules(importer=lambda name: seen.append(name))
        self.assertEqual(seen, ["unicorn", "capstone", "elftools"])


class VenvPythonTests(unittest.TestCase):
    def test_layout_follows_the_host(self):
        expected = "Scripts/python.exe" if os.name == "nt" else "bin/python"
        self.assertEqual(p.venv_python(Path("/v")), Path("/v") / expected)


class AnalysisPythonTests(unittest.TestCase):
    def test_prefers_qemu_build_venv(self):
        qemu = p.venv_python(Path.home() / "qemu-a6700-build" / "venv")
        repo = p.venv_python(p.PROJECT_ROOT / "venv")
        self.assertEqual(p.analysis_python(exists=lambda path: path in {qemu, repo}), str(qemu))

    def test_falls_back_to_repo_venv(self):
        repo = p.venv_python(p.PROJECT_ROOT / "venv")
        self.assertEqual(p.analysis_python(exists=lambda path: path == repo), str(repo))

    def test_none_available(self):
        self.assertEqual(p.analysis_python(exists=lambda path: False), "")


class JdkInstallHintTests(unittest.TestCase):
    def test_hint_names_the_platform_package_route(self):
        self.assertEqual(p.jdk_install_hint("macos"), "brew install openjdk@21")
        self.assertIn("apt", p.jdk_install_hint("linux"))
        self.assertIn("apt", p.jdk_install_hint("wsl"))
        self.assertIn("JAVA_HOME", p.jdk_install_hint("windows"))
        self.assertNotIn("brew", p.jdk_install_hint("windows"))


class WinMemoryAndPortTests(unittest.TestCase):
    def test_free_physical_memory_is_read_in_kib(self):
        self.assertEqual(p.parse_win_free_kib("2048\r\n"), 2048 * 1024)
        self.assertIsNone(p.parse_win_free_kib(""))
        self.assertIsNone(p.parse_win_free_kib("n/a"))

    def test_winsock_busy_codes_count_as_in_use(self):
        for code in (10048, 10013):
            with self.subTest(code=code), mock.patch.object(p.socket, "socket") as sock:
                sock.return_value.bind.side_effect = OSError(code, "address in use")
                self.assertFalse(p.port_is_free(8089))


class JavaStatusTests(unittest.TestCase):
    def test_java_21_or_newer_passes(self):
        self.assertEqual(p.java_status(21, None), "PASS")
        self.assertEqual(p.java_status(27, None), "PASS")

    def test_older_java_warns_without_newer_jdk(self):
        self.assertEqual(p.java_status(17, None), "WARN")

    def test_older_java_passes_when_newer_homebrew_jdk_exists(self):
        self.assertEqual(p.java_status(17, "/opt/homebrew/opt/openjdk@27/bin/java"), "PASS")

    def test_unknown_java_warns(self):
        self.assertEqual(p.java_status(None, None), "WARN")
        self.assertEqual(p.java_status(None, "/opt/homebrew/opt/openjdk@27/bin/java"), "WARN")


class CheckAnalysisImportsTests(unittest.TestCase):
    def test_pass_when_all_importable(self):
        with mock.patch.object(p, "missing_modules", return_value=[]):
            (check,) = p.check_analysis_imports()
        self.assertEqual(check.status, "PASS")

    def test_warn_names_fallback_command(self):
        with mock.patch.object(p, "missing_modules", return_value=["unicorn"]), \
                mock.patch.object(p, "analysis_python", return_value="/x/venv/bin/python"):
            (check,) = p.check_analysis_imports()
        self.assertEqual(check.status, "WARN")
        self.assertIn("unicorn", check.detail)
        self.assertIn("/x/venv/bin/python -m tools.research.a6700_preflight", check.detail)

    def test_warn_points_at_bootstrap_without_fallback(self):
        with mock.patch.object(p, "missing_modules", return_value=["elftools"]), \
                mock.patch.object(p, "analysis_python", return_value=""):
            (check,) = p.check_analysis_imports()
        self.assertIn(p.BOOTSTRAP_HINT, check.detail)


class CheckJavaTests(unittest.TestCase):
    def run_check(self, ghidra_launcher, versions, installed=(), path_java=None):
        with mock.patch.object(p, "host_config", return_value={}), \
                mock.patch.object(p, "resolve_java", return_value=ghidra_launcher), \
                mock.patch.object(p.shutil, "which", return_value=path_java), \
                mock.patch.object(p, "installed_jdks", return_value=list(installed)), \
                mock.patch.object(p, "java_major", side_effect=lambda path: versions.get(path)):
            return p.check_java()

    def test_ghidra_on_java_21_passes(self):
        check = self.run_check("/jdk21/bin/java", {"/jdk21/bin/java": 21},
                               path_java="/usr/bin/java")
        self.assertEqual(check.status, "PASS")

    def test_java_17_without_newer_jdk_warns(self):
        check = self.run_check("/jdk17/bin/java", {"/jdk17/bin/java": 17},
                               path_java="/jdk17/bin/java")
        self.assertEqual(check.status, "WARN")
        self.assertIn(p.jdk_install_hint(), check.detail)

    def test_java_17_with_newer_installed_jdk_is_not_warned(self):
        newer = "/usr/lib/jvm/java-27-openjdk-amd64/bin/java"
        check = self.run_check("/jdk17/bin/java", {"/jdk17/bin/java": 17, newer: 27},
                               installed=[newer], path_java="/jdk17/bin/java")
        self.assertEqual(check.status, "PASS")
        self.assertIn(newer, check.detail)
        self.assertEqual(check.status, "PASS")
        self.assertIn(newer, check.detail)

    def test_no_launcher_warns(self):
        check = self.run_check(None, {})
        self.assertEqual(check.status, "WARN")
        self.assertIn("none found", check.detail)


class GhidraDeclaredJavaMinimumTests(unittest.TestCase):
    """application.java.min comes from the installed Ghidra, with 21 as the fallback."""

    def setUp(self):
        base = p.PROJECT_ROOT / "artifacts" / "tests" / "preflight-java-min"
        base.mkdir(parents=True, exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(dir=base)
        self.addCleanup(self.temporary.cleanup)
        self.home = Path(self.temporary.name) / "libexec"
        (self.home / "Ghidra").mkdir(parents=True)

    def write_properties(self, text):
        (self.home / "Ghidra" / "application.properties").write_text(text, encoding="utf-8")

    def test_status_respects_declared_minimum(self):
        self.assertEqual(p.java_status(21, None, 25), "WARN")
        self.assertEqual(p.java_status(25, None, 25), "PASS")
        self.assertEqual(p.java_status(21, "/jdk27/bin/java", 25), "PASS")

    def test_install_hint_names_the_declared_minimum(self):
        self.assertEqual(p.jdk_install_hint("macos", 25), "brew install openjdk@25")
        self.assertIn("openjdk-25-jdk", p.jdk_install_hint("linux", 25))

    def test_check_java_warns_with_declared_minimum(self):
        self.write_properties("application.version=12.2\napplication.java.min=25\n")
        config = {"ghidra_home": str(self.home)}
        with mock.patch.object(p, "host_config", return_value=config), \
                mock.patch.object(p, "host_platform", return_value="macos"), \
                mock.patch.object(p, "resolve_java", return_value="/jdk21/bin/java"), \
                mock.patch.object(p.shutil, "which", return_value=None), \
                mock.patch.object(p, "installed_jdks", return_value=[]), \
                mock.patch.object(p, "java_major", return_value=21):
            check = p.check_java()
        self.assertEqual(check.status, "WARN")
        self.assertIn("Ghidra needs JDK >= 25", check.detail)
        self.assertIn("openjdk@25", check.detail)

    def test_check_java_passes_on_declared_minimum(self):
        self.write_properties("application.java.min=25\n")
        config = {"ghidra_home": str(self.home)}
        with mock.patch.object(p, "host_config", return_value=config), \
                mock.patch.object(p, "resolve_java", return_value="/jdk25/bin/java"), \
                mock.patch.object(p.shutil, "which", return_value=None), \
                mock.patch.object(p, "java_major", return_value=25):
            check = p.check_java()
        self.assertEqual(check.status, "PASS")


if __name__ == "__main__":
    unittest.main()
