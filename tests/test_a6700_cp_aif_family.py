"""Tests for the opt-in measured AIF/AIC port-family page count (E9257)."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from cp_qemu_stub import write_qemu_stub
from tools.research import a6700_cp_run as cp


# The measured remaining order of E9237 §8.2 / E9245 §4.


def machine_opts(cmd: list[str]) -> str:
    return cmd[cmd.index("-M") + 1]


class FamilyOptionTests(unittest.TestCase):
    def test_default_command_is_byte_identical(self) -> None:
        self.assertNotIn("cp-aif-family", machine_opts(cp.build_cmd(Path("/x.bin"), "on")))

    def test_family_is_appended_after_the_two_windows(self) -> None:
        cmd = cp.build_cmd(Path("/x.bin"), "on", 4, loader_exec=True, timer_irq=True,
                           dma_window=True, aif_window=True, aif_window2=True,
                           aif_family=3)
        opts = machine_opts(cmd)
        self.assertTrue(
            opts.endswith(",cp-aif-window=on,cp-aif-window2=on,cp-aif-family=3"), opts)
        # The two existing switches alone never imply a family page.
        with_windows = cp.build_cmd(Path("/x.bin"), "on", 4, loader_exec=True,
                                    timer_irq=True, dma_window=True, aif_window=True,
                                    aif_window2=True)
        self.assertNotIn("cp-aif-family", machine_opts(with_windows))

    def test_family_zero_adds_nothing(self) -> None:
        cmd = cp.build_cmd(Path("/x.bin"), "on", 4, aif_family=0)
        self.assertNotIn("cp-aif-family", machine_opts(cmd))

    def test_range_is_enforced(self) -> None:
        with self.assertRaises(SystemExit) as e:
            cp.build_cmd(Path("/x.bin"), "on", 4, aif_family=10)
        self.assertIn("0..9", str(e.exception))
        for bad in ("10", "-1"):
            with self.assertRaises(SystemExit):
                cp.main(["x", "--cp-aif-family", bad])


class FamilySummaryTests(unittest.TestCase):
    def test_family_summary_field(self) -> None:
        # run() records the effective family count in summary.json; a stub QEMU
        # is enough because the field is written by run() itself.
        with tempfile.TemporaryDirectory() as d:
            stub = write_qemu_stub(Path(d))
            img = Path(d) / "img.bin"
            img.write_bytes(b"\x00" * 16)
            run = Path(d) / "run"
            orig = cp.QBIN
            cp.QBIN = stub
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    cp.main([str(run), "--image", str(img), "--tomco", "none",
                             "--backup", "none", "--timeout", "2",
                             "--no-hmp-sample", "--cp-aif-family", "3"])
            finally:
                cp.QBIN = orig
            data = json.loads((run / "summary.json").read_text())
        self.assertEqual(data["cp_aif_family"], 3)
        self.assertFalse(data["cp_aif_window"])
        self.assertFalse(data["cp_aif_window2"])
        self.assertIn(",cp-aif-family=3", machine_opts(data["command"]))


if __name__ == "__main__":
    unittest.main()
