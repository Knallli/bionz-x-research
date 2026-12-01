"""Tests for the counted RdcL0 group family ``cp-rdcl0-groups=N``.

E9291 (corrected by this family) identifies the block at 0xF3410000 as the
Camera::CamCore::RdcL0 group, not the "AIF control block" of E9237 section 6 and
E9262 section 2. The contract (E9291 sections 8.1 and 8.2) is: N in 0..2, group
bases 0xF3410000 (CAM0) and 0xF3510000 (CAM1), each group mapping exactly two
4 KiB plain-storage pages, B and B+0x2000. B+0x1000 is never created here.

The guest-visible behaviour needs a running guest; the run receipts are in
docs/evidence/9299-a6700-cp-rdcl0-groups.md. These tests pin the command line,
the range guard and the summary key.
"""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from cp_qemu_stub import write_qemu_stub

from tools.research import a6700_cp_run as cp


def machine_opts(cmd: list[str]) -> str:
    return cmd[cmd.index("-M") + 1]


class RdcL0OptionTests(unittest.TestCase):
    def test_default_command_has_no_rdcl0_option(self) -> None:
        opts = machine_opts(cp.build_cmd(Path("/x.bin"), "on"))
        self.assertNotIn("cp-rdcl0-groups", opts)
        # Explicit N=0 is the same command as the default.
        self.assertEqual(
            cp.build_cmd(Path("/x.bin"), "on", 4),
            cp.build_cmd(Path("/x.bin"), "on", 4, rdcl0_groups=0))

    def test_count_is_emitted_for_every_valid_n(self) -> None:
        for n in (1, 2):
            opts = machine_opts(cp.build_cmd(Path("/x.bin"), "on", 4,
                                             rdcl0_groups=n))
            self.assertIn(f",cp-rdcl0-groups={n}", opts)

    def test_option_follows_camtdl_ports_and_precedes_dmac_model(self) -> None:
        cmd = cp.build_cmd(Path("/x.bin"), "on", 4, loader_exec=True,
                           timer_irq=True, dma_window=True, aif_window=True,
                           aif_window2=True, aif_family=9, f348_window=True,
                           zpd_window=True, camtdl_window=True,
                           tdlaif_ports=3, camtdl_ports=5, rdcl0_groups=1)
        opts = machine_opts(cmd)
        self.assertTrue(
            opts.endswith(",cp-tdlaif-ports=3,cp-camtdl-ports=5,"
                          "cp-rdcl0-groups=1"), opts)
        dmac = machine_opts(cp.build_cmd(Path("/x.bin"), "on", 4,
                                         rdcl0_groups=2, dmac_model=True))
        self.assertIn(",cp-rdcl0-groups=2,cp-dmac-model=on", dmac)

    def test_out_of_range_count_is_refused(self) -> None:
        for n in (-1, 3, 9):
            with self.assertRaises(SystemExit):
                cp.build_cmd(Path("/x.bin"), "on", 4, rdcl0_groups=n)


class RdcL0SummaryTests(unittest.TestCase):
    def _run_in_tmp(self, extra: list[str]) -> Path:
        """Run the runner against a stub QEMU that exits 0; return the run dir."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        stub = write_qemu_stub(d)
        img = d / "img.bin"
        img.write_bytes(b"\x00" * 16)
        run = d / "run"
        orig = cp.QBIN
        cp.QBIN = stub
        self.addCleanup(setattr, cp, "QBIN", orig)
        with contextlib.redirect_stdout(io.StringIO()):
            cp.main([str(run), "--image", str(img), "--tomco", "none",
                     "--backup", "none", "--timeout", "2",
                     "--no-hmp-sample", *extra])
        return run

    def _summary(self, extra: list[str]) -> dict:
        return json.loads((self._run_in_tmp(extra) / "summary.json").read_text())

    def test_summary_records_the_count(self) -> None:
        self.assertEqual(self._summary(["--cp-rdcl0-groups", "2"])["cp_rdcl0_groups"], 2)
        self.assertEqual(self._summary([])["cp_rdcl0_groups"], 0)

    def test_cli_refuses_out_of_range_count(self) -> None:
        for n in ("3", "-1"):
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    self._run_in_tmp(["--cp-rdcl0-groups", n])


if __name__ == "__main__":
    unittest.main()
