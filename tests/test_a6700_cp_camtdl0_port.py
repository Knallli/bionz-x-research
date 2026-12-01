"""Tests for the opt-in counted AIC port page family (E9268, E9266, E9265)."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from cp_qemu_stub import write_qemu_stub
from tools.research import a6700_cp_run as cp


# The measured first-touch order of E9268 §2/§3.1 (E9266 for the first page).


def machine_opts(cmd: list[str]) -> str:
    return cmd[cmd.index("-M") + 1]


class CamtdlPortsOptionTests(unittest.TestCase):
    def test_default_command_is_byte_identical(self) -> None:
        # The option is opt-in: N=0 adds nothing, so every earlier receipt's
        # command stays byte-identical.
        self.assertNotIn("cp-camtdl-ports",
                         machine_opts(cp.build_cmd(Path("/x.bin"), "on")))

    def test_flag_appends_the_machine_option_after_the_tdlaif_window(self) -> None:
        # E9281: the counted cp-tdlaif-ports=N replaces the boolean window and
        # sits between cp-camtdl-window and cp-camtdl-ports.
        cmd = cp.build_cmd(Path("/x.bin"), "on", 4, loader_exec=True, timer_irq=True,
                           dma_window=True, aif_window=True, aif_window2=True,
                           aif_family=9, f348_window=True, zpd_window=True,
                           camtdl_window=True, tdlaif_ports=2,
                           camtdl_ports=5)
        opts = machine_opts(cmd)
        self.assertTrue(
            opts.endswith(",cp-f348-window=on,cp-zpd-window=on,"
                          "cp-camtdl-window=on,cp-tdlaif-ports=2,"
                          "cp-camtdl-ports=5"), opts)
        # The earlier windows alone never imply any port page.
        without = cp.build_cmd(Path("/x.bin"), "on", 4, loader_exec=True,
                               timer_irq=True, dma_window=True, aif_window=True,
                               aif_window2=True, aif_family=9, f348_window=True,
                               zpd_window=True, camtdl_window=True,
                               tdlaif_ports=2)
        self.assertNotIn("cp-camtdl-ports", machine_opts(without))

    def test_flag_precedes_the_dmac_model(self) -> None:
        cmd = cp.build_cmd(Path("/x.bin"), "on", 4, camtdl_ports=1,
                           dmac_model=True)
        opts = machine_opts(cmd)
        self.assertIn(",cp-camtdl-ports=1,cp-dmac-model=on", opts)
        self.assertNotIn("cp-zpd-window", opts)
        self.assertNotIn("cp-f348-window", opts)
        self.assertNotIn("cp-camtdl-window", opts)
        self.assertNotIn("cp-tdlaif-window", opts)

    def test_count_is_emitted_for_every_valid_n(self) -> None:
        for n in range(1, 6):
            opts = machine_opts(cp.build_cmd(Path("/x.bin"), "on", 4,
                                             camtdl_ports=n))
            self.assertIn(f",cp-camtdl-ports={n}", opts)

    def test_out_of_range_count_is_refused(self) -> None:
        for n in (-1, 6, 9):
            with self.assertRaises(SystemExit):
                cp.build_cmd(Path("/x.bin"), "on", 4, camtdl_ports=n)


class CamtdlPortsSummaryTests(unittest.TestCase):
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

    def test_camtdl_ports_summary_field(self) -> None:
        data = self._run(["--cp-camtdl-ports", "3"])
        self.assertEqual(data["cp_camtdl_ports"], 3)
        # E9281: cp_tdlaif_window is gone; the counted field defaults to 0.
        self.assertEqual(data["cp_tdlaif_ports"], 0)
        self.assertFalse(data["cp_camtdl_window"])
        self.assertFalse(data["cp_dmac_model"])
        self.assertIn(",cp-camtdl-ports=3", machine_opts(data["command"]))

    def test_summary_field_defaults_to_zero(self) -> None:
        data = self._run([])
        self.assertEqual(data["cp_camtdl_ports"], 0)
        self.assertNotIn("cp-camtdl-ports", machine_opts(data["command"]))

    def test_out_of_range_count_is_refused_by_the_runner(self) -> None:
        with self.assertRaises(SystemExit):
            self._run(["--cp-camtdl-ports", "6"])


if __name__ == "__main__":
    unittest.main()
