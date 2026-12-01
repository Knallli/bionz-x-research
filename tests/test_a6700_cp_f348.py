"""Tests for the opt-in measured CamCore IIF/SGC sub-page window (E9247, E9258)."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from cp_qemu_stub import write_qemu_stub
from tools.research import a6700_cp_run as cp


# The four measured 4 KiB sub-pages of the E9247 §4 boot-path census.


def machine_opts(cmd: list[str]) -> str:
    return cmd[cmd.index("-M") + 1]


class F348OptionTests(unittest.TestCase):
    def test_default_command_is_byte_identical(self) -> None:
        # The flag is opt-in: the default machine option carries no f348 window,
        # so every earlier receipt's command stays byte-identical.
        self.assertNotIn("cp-f348-window", machine_opts(cp.build_cmd(Path("/x.bin"), "on")))

    def test_flag_appends_the_machine_option_after_the_aif_family(self) -> None:
        cmd = cp.build_cmd(Path("/x.bin"), "on", 4, loader_exec=True, timer_irq=True,
                           dma_window=True, aif_window=True, aif_window2=True,
                           aif_family=9, f348_window=True)
        opts = machine_opts(cmd)
        self.assertTrue(
            opts.endswith(",cp-aif-window=on,cp-aif-window2=on,cp-aif-family=9,"
                          "cp-f348-window=on"), opts)
        # The AIF switches alone never imply the f348 window.
        without = cp.build_cmd(Path("/x.bin"), "on", 4, loader_exec=True,
                               timer_irq=True, dma_window=True, aif_window=True,
                               aif_window2=True, aif_family=9)
        self.assertNotIn("cp-f348-window", machine_opts(without))

    def test_flag_is_independent_of_the_count_and_the_dmac_model(self) -> None:
        cmd = cp.build_cmd(Path("/x.bin"), "on", 4, f348_window=True, dmac_model=True)
        opts = machine_opts(cmd)
        self.assertIn(",cp-f348-window=on,cp-dmac-model=on", opts)
        self.assertNotIn("cp-aif-family", opts)


class F348SummaryTests(unittest.TestCase):
    def test_f348_summary_field(self) -> None:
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
                             "--no-hmp-sample", "--cp-f348-window"])
            finally:
                cp.QBIN = orig
            data = json.loads((run / "summary.json").read_text())
        self.assertTrue(data["cp_f348_window"])
        self.assertFalse(data["cp_aif_window"])
        self.assertEqual(data["cp_aif_family"], 0)
        self.assertIn(",cp-f348-window=on", machine_opts(data["command"]))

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
        self.assertFalse(data["cp_f348_window"])
        self.assertNotIn("cp-f348-window", machine_opts(data["command"]))


if __name__ == "__main__":
    unittest.main()
