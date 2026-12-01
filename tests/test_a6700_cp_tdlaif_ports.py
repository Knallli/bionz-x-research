"""Tests for the counted TDL group AIF family and the AIF/AIC pair coupling.

E9277 section 6 replaces the one-page boolean ``cp-tdlaif-window`` with the
counted ``cp-tdlaif-ports=N`` (0..3) family over the measured group order
``0xF3A2E000``, ``0xF3A2F000``, ``0xF3A58000`` (E9264, E9277 section 2). E9277
section 5 generalises the E9278 pair-0 coupling to groups 0..2: when both
counts cover a group, the AIF page and the AIC port page are ONE storage behind
two views (E9272 section 2.3, [I]), never two independent 4 KiB storages.

The alias behaviour itself needs a running guest and is not tested here; the
two QEMU receipts are in docs/evidence/9281-a6700-cp-tdlaif-family.md.
"""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from cp_qemu_stub import write_qemu_stub
from tools.research import a6700_cp_run as cp


# The measured group order of E9264 section 2 / E9277 section 2.
# The AIC port page of the same group, from the E9268 section 2 order.


def machine_opts(cmd: list[str]) -> str:
    return cmd[cmd.index("-M") + 1]


class TdlaifPortsOptionTests(unittest.TestCase):
    def test_default_command_is_byte_identical(self) -> None:
        # N=0 adds no option, so every earlier receipt's command stays
        # byte-identical; the old boolean property is gone, not renamed on the
        # command line.
        opts = machine_opts(cp.build_cmd(Path("/x.bin"), "on"))
        self.assertNotIn("cp-tdlaif-ports", opts)
        self.assertNotIn("cp-tdlaif-window", opts)

    def test_count_is_emitted_for_every_valid_n(self) -> None:
        for n in range(1, 4):
            opts = machine_opts(cp.build_cmd(Path("/x.bin"), "on", 4,
                                             tdlaif_ports=n))
            self.assertIn(f",cp-tdlaif-ports={n}", opts)
            self.assertNotIn("cp-tdlaif-window", opts)

    def test_option_sits_between_the_camtdl_window_and_the_port_count(self) -> None:
        cmd = cp.build_cmd(Path("/x.bin"), "on", 4, loader_exec=True,
                           timer_irq=True, dma_window=True, aif_window=True,
                           aif_window2=True, aif_family=9, f348_window=True,
                           zpd_window=True, camtdl_window=True,
                           tdlaif_ports=2, camtdl_ports=1)
        opts = machine_opts(cmd)
        self.assertTrue(
            opts.endswith(",cp-camtdl-window=on,cp-tdlaif-ports=2,"
                          "cp-camtdl-ports=1"), opts)
        # The earlier windows never imply an AIF page.
        without = cp.build_cmd(Path("/x.bin"), "on", 4, loader_exec=True,
                               timer_irq=True, dma_window=True, aif_window=True,
                               aif_window2=True, aif_family=9, f348_window=True,
                               zpd_window=True, camtdl_window=True)
        self.assertNotIn("cp-tdlaif-ports", machine_opts(without))

    def test_option_precedes_the_dmac_model(self) -> None:
        opts = machine_opts(cp.build_cmd(Path("/x.bin"), "on", 4,
                                         tdlaif_ports=3, dmac_model=True))
        self.assertIn(",cp-tdlaif-ports=3,cp-dmac-model=on", opts)

    def test_out_of_range_count_is_refused(self) -> None:
        for n in (-1, 4, 9):
            with self.assertRaises(SystemExit):
                cp.build_cmd(Path("/x.bin"), "on", 4, tdlaif_ports=n)

    def test_cli_has_the_counted_flag_and_not_the_boolean(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                cp.main(["run", "--cp-tdlaif-window"])
        with self.assertRaises(SystemExit):
            cp.build_cmd(Path("/x.bin"), "on", 4, tdlaif_ports=4)


class TdlaifPortsSummaryTests(unittest.TestCase):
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

    def test_summary_field_records_the_count(self) -> None:
        data = self._run(["--cp-tdlaif-ports", "2"])
        self.assertEqual(data["cp_tdlaif_ports"], 2)
        self.assertFalse(data["cp_camtdl_window"])
        self.assertNotIn("cp_tdlaif_window", data)
        self.assertIn(",cp-tdlaif-ports=2", machine_opts(data["command"]))

    def test_summary_field_defaults_to_zero(self) -> None:
        data = self._run([])
        self.assertEqual(data["cp_tdlaif_ports"], 0)
        self.assertNotIn("cp-tdlaif-ports", machine_opts(data["command"]))
        self.assertNotIn("cp-tdlaif-window", machine_opts(data["command"]))

    def test_out_of_range_count_is_refused_by_the_runner(self) -> None:
        for n in ("4", "9"):
            with self.assertRaises(SystemExit):
                self._run(["--cp-tdlaif-ports", n])


if __name__ == "__main__":
    unittest.main()
