"""make_data.py --target: the 8.2.5.7 build proves its stock tables against the packaged image."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "mods/arri_isp/arrivederci/make_data.py"
V5_MOD = ROOT / "mods/arri_isp/arrivederci/Arrivederci.mod"
AVCAM = ROOT / "emulators/qemu-a6400/data/av-cam.bin"


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=ROOT,
                          capture_output=True, text=True, timeout=120)


class TestMakeDataTarget(unittest.TestCase):
    def test_unknown_target_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = _run("--target", "bogus", str(Path(tmp) / "d.h"), "--from-v5-mod")
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("unknown --target", out.stderr)

    def test_8257_target_rejects_a_wrong_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            wrong = Path(tmp) / "not-av-cam.bin"
            wrong.write_bytes(b"\0" * 4096)
            out = _run("--target", "a6400_8257", "--avcam", str(wrong),
                       str(Path(tmp) / "d.h"), "--from-v5-mod")
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("Unexpected av-cam.bin SHA-256", out.stderr)

    def test_8257_target_requires_the_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = _run("--target", "a6400_8257", "--avcam", str(Path(tmp) / "missing.bin"),
                       str(Path(tmp) / "d.h"), "--from-v5-mod")
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("needs the packaged av-cam.bin", out.stderr)

    @unittest.skipUnless(V5_MOD.is_file() and AVCAM.is_file(),
                         "needs the tracked v5 mod and the gitignored packaged av-cam.bin")
    def test_8257_tables_equal_the_default_tables(self):
        with tempfile.TemporaryDirectory() as tmp:
            default = Path(tmp) / "default.h"
            moved = Path(tmp) / "8257.h"
            self.assertEqual(_run(str(default), "--from-v5-mod").returncode, 0)
            res = _run("--target", "a6400_8257", str(moved), "--from-v5-mod")
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(default.read_bytes(), moved.read_bytes())
            # The tracked header is the same data (the default build is unchanged).
            self.assertEqual(default.read_bytes(),
                             (ROOT / "mods/arri_isp/arrivederci/arrivederci_data.h").read_bytes())


if __name__ == "__main__":
    unittest.main()
