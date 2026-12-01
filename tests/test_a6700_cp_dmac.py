"""Runner option tests for the opt-in --cp-dmac-model switch (tools/research/a6700_cp_run.py)."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from cp_qemu_stub import write_qemu_stub
from tools.research import a6700_cp_run as cp


class RunnerOptionTests(unittest.TestCase):
    def test_cp_dmac_model_option_is_opt_in_and_appended_last(self) -> None:
        base = cp.build_cmd(Path("/x.bin"), "on")[cp.build_cmd(Path("/x.bin"), "on").index("-M") + 1]
        self.assertNotIn("cp-dmac-model", base)
        cmd = cp.build_cmd(Path("/x.bin"), "on", 4, loader_exec=True,
                           timer_irq=True, dma_window=True, aif_window=True,
                           aif_window2=True, dmac_model=True)
        opts = cmd[cmd.index("-M") + 1]
        self.assertTrue(opts.endswith(",cp-aif-window2=on,cp-dmac-model=on"), opts)

    def test_cp_dmac_model_summary_field(self) -> None:
        # run() records the switch in summary.json; a stub QEMU binary is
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
                             "--no-hmp-sample", "--cp-dmac-model"])
            finally:
                cp.QBIN = orig
            data = json.loads((run / "summary.json").read_text())
        self.assertTrue(data["cp_dmac_model"])
        self.assertFalse(data["cp_aif_window"])
        self.assertFalse(data["cp_aif_window2"])
        opts = data["command"][data["command"].index("-M") + 1]
        self.assertIn(",cp-dmac-model=on", opts)


if __name__ == "__main__":
    unittest.main()
