"""project_paths.normalize_wsl_path / wsl_distro (F-099): hermetic, no wsl.exe call."""
import unittest
from pathlib import Path

import project_paths as pp


class WslPathTests(unittest.TestCase):
    def test_git_bash_rewrite_maps_back_to_unc_on_windows(self):
        p = pp.normalize_wsl_path("C:/Program Files/Git/home/u/a6700-runs/r1", on_windows=True, distro="Deb")
        self.assertEqual(str(p), "\\\\wsl.localhost\\Deb\\home\\u\\a6700-runs\\r1")
        p = pp.normalize_wsl_path("D:\\Tools\\Git\\home\\u\\x", on_windows=True, env={"A6700_WSL_DISTRO": "Ub"})
        self.assertEqual(str(p), "\\\\wsl.localhost\\Ub\\home\\u\\x")

    def test_git_bash_rewrite_inside_wsl_is_posix(self):
        self.assertEqual(pp.normalize_wsl_path("C:/Program Files/Git/home/u/x", on_windows=False).as_posix(),
                         "/home/u/x")

    def test_unc_forms_and_plain_paths(self):
        self.assertEqual(pp.normalize_wsl_path("//wsl.localhost/Deb/home/u", on_windows=False).as_posix(), "/home/u")
        self.assertEqual(str(pp.normalize_wsl_path("//wsl$/Deb/home/u", on_windows=True)),
                         "\\\\wsl.localhost\\Deb\\home\\u")
        self.assertEqual(pp.normalize_wsl_path("runs/r1", on_windows=False), Path("runs/r1"))
        # A Windows path that merely contains "Git" but not .../Git/home is left alone.
        self.assertEqual(pp.normalize_wsl_path("C:/src/Git/repo", on_windows=True), Path("C:/src/Git/repo"))

    def test_distro_sources(self):
        self.assertEqual(pp.wsl_distro({"A6700_WSL_DISTRO": "A", "WSL_DISTRO_NAME": "B"}), "A")
        self.assertEqual(pp.wsl_distro({"WSL_DISTRO_NAME": "B"}), "B")
        self.assertEqual(pp.wsl_distro({}, run=lambda: "Debian\r\nUbuntu\r\n"), "Debian")
        self.assertIsNone(pp.wsl_distro({}, run=lambda: ""))


if __name__ == "__main__":
    unittest.main()
