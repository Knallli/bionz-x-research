"""Tests for the opt-in measured TDL::TdlAif group page (E9264, E9263)."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from cp_qemu_stub import write_qemu_stub
from tools.research import a6700_cp_run as cp


# E9281: the counted cp-tdlaif-ports=N order (E9264 §4.1 page 0, E9277 §6 pages
# 1 and 2). The boolean single-page window of E9264 is gone.


def machine_opts(cmd: list[str]) -> str:
    return cmd[cmd.index("-M") + 1]


class TdlaifOptionTests(unittest.TestCase):
    def test_default_command_is_byte_identical(self) -> None:
        # The flag is opt-in: the default machine option carries no tdlaif
        # window, so every earlier receipt's command stays byte-identical.
        self.assertNotIn("cp-tdlaif-window",
                         machine_opts(cp.build_cmd(Path("/x.bin"), "on")))

    # E9281: the boolean cp-tdlaif-window is replaced by cp-tdlaif-ports=N.
    def test_flag_appends_the_machine_option_after_the_camtdl_window(self) -> None:
        cmd = cp.build_cmd(Path("/x.bin"), "on", 4, loader_exec=True, timer_irq=True,
                           dma_window=True, aif_window=True, aif_window2=True,
                           aif_family=9, f348_window=True, zpd_window=True,
                           camtdl_window=True, tdlaif_ports=2)
        opts = machine_opts(cmd)
        self.assertTrue(
            opts.endswith(",cp-f348-window=on,cp-zpd-window=on,"
                          "cp-camtdl-window=on,cp-tdlaif-ports=2"), opts)
        # The earlier windows alone never imply the tdlaif pages.
        without = cp.build_cmd(Path("/x.bin"), "on", 4, loader_exec=True,
                               timer_irq=True, dma_window=True, aif_window=True,
                               aif_window2=True, aif_family=9, f348_window=True,
                               zpd_window=True, camtdl_window=True)
        self.assertNotIn("cp-tdlaif-ports", machine_opts(without))

    def test_flag_precedes_the_dmac_model(self) -> None:
        cmd = cp.build_cmd(Path("/x.bin"), "on", 4, tdlaif_ports=2,
                           dmac_model=True)
        opts = machine_opts(cmd)
        self.assertIn(",cp-tdlaif-ports=2,cp-dmac-model=on", opts)
        self.assertNotIn("cp-zpd-window", opts)
        self.assertNotIn("cp-f348-window", opts)
        self.assertNotIn("cp-camtdl-window", opts)


class TdlaifSummaryTests(unittest.TestCase):
    def _run(self, extra: list[str]) -> dict:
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
                             "--no-hmp-sample", *extra])
            finally:
                cp.QBIN = orig
            return json.loads((run / "summary.json").read_text())

    # E9281: the summary field is cp_tdlaif_ports (count); cp_tdlaif_window is gone.
    def test_tdlaif_summary_field(self) -> None:
        data = self._run(["--cp-tdlaif-ports", "2"])
        self.assertEqual(data["cp_tdlaif_ports"], 2)
        self.assertFalse(data["cp_camtdl_window"])
        self.assertFalse(data["cp_zpd_window"])
        self.assertIn(",cp-tdlaif-ports=2", machine_opts(data["command"]))

    def test_summary_field_defaults_off(self) -> None:
        data = self._run([])
        self.assertEqual(data["cp_tdlaif_ports"], 0)
        self.assertNotIn("cp-tdlaif-ports", machine_opts(data["command"]))


if __name__ == "__main__":
    unittest.main()
