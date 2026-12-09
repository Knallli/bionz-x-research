"""F-070: the QEMU load failure behind a harness ``error`` verdict is surfaced (hermetic)."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from tools.research import a6700_link_harness as h


class QemuCauseTests(unittest.TestCase):
    def test_enomem_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            ap = Path(tmp) / "ap"
            cp = Path(tmp) / "cp"
            ap.mkdir()
            cp.mkdir()
            (ap / "run.out").write_text("boot\nrom: file x/av-cam.bin: error Failed to read from file: "
                                        "Cannot allocate memory\nqemu-system-aarch64: -device loader: "
                                        "Cannot load specified image\n")
            (cp / "stderr.log").write_text("sony-a6700-cp: timebase lockstep on\n")
            cause = h.qemu_failure_cause([SimpleNamespace(name="ap", rundir=ap),
                                          SimpleNamespace(name="cp", rundir=cp)])
            self.assertEqual(len(cause), 2)
            self.assertTrue(cause[0].startswith("AP: rom: "))
            self.assertIn("Cannot allocate memory", cause[0])


if __name__ == "__main__":
    unittest.main()
