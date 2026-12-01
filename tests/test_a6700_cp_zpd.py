"""Tests for the opt-in measured ZPD CamCore page (E9260, E9258)."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from cp_qemu_stub import write_qemu_stub
from tools.research import a6700_cp_run as cp


# The single measured 4 KiB page of the E9260 §5.2 census.


def machine_opts(cmd: list[str]) -> str:
    return cmd[cmd.index("-M") + 1]


class ZpdOptionTests(unittest.TestCase):
    def test_default_command_is_byte_identical(self) -> None:
        # The flag is opt-in: the default machine option carries no zpd window,
        # so every earlier receipt's command stays byte-identical.
        self.assertNotIn("cp-zpd-window", machine_opts(cp.build_cmd(Path("/x.bin"), "on")))

    def test_flag_appends_the_machine_option_after_the_f348_window(self) -> None:
        cmd = cp.build_cmd(Path("/x.bin"), "on", 4, loader_exec=True, timer_irq=True,
                           dma_window=True, aif_window=True, aif_window2=True,
                           aif_family=9, f348_window=True, zpd_window=True)
        opts = machine_opts(cmd)
        self.assertTrue(
            opts.endswith(",cp-aif-window=on,cp-aif-window2=on,cp-aif-family=9,"
                          "cp-f348-window=on,cp-zpd-window=on"), opts)
        # The f348 switch alone never implies the zpd window.
        without = cp.build_cmd(Path("/x.bin"), "on", 4, loader_exec=True,
                               timer_irq=True, dma_window=True, aif_window=True,
                               aif_window2=True, aif_family=9, f348_window=True)
        self.assertNotIn("cp-zpd-window", machine_opts(without))

    def test_flag_precedes_the_dmac_model(self) -> None:
        cmd = cp.build_cmd(Path("/x.bin"), "on", 4, zpd_window=True, dmac_model=True)
        opts = machine_opts(cmd)
        self.assertIn(",cp-zpd-window=on,cp-dmac-model=on", opts)
        self.assertNotIn("cp-f348-window", opts)


class ZpdSummaryTests(unittest.TestCase):
    def test_zpd_summary_field(self) -> None:
        # run() records the effective flag in summary.json; a stub QEMU is
        # enough because the field is written by run() itself.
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
                             "--no-hmp-sample", "--cp-zpd-window"])
            finally:
                cp.QBIN = orig
            data = json.loads((run / "summary.json").read_text())
        self.assertTrue(data["cp_zpd_window"])
        self.assertFalse(data["cp_f348_window"])
        self.assertIn(",cp-zpd-window=on", machine_opts(data["command"]))

    def test_summary_field_defaults_off(self) -> None:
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
                             "--no-hmp-sample"])
            finally:
                cp.QBIN = orig
            data = json.loads((run / "summary.json").read_text())
        self.assertFalse(data["cp_zpd_window"])
        self.assertNotIn("cp-zpd-window", machine_opts(data["command"]))


if __name__ == "__main__":
    unittest.main()
