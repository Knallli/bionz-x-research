"""Runner wiring for log compression (argument and summary building only; no QEMU)."""
import argparse
import contextlib
import io
import json
import os
import tempfile
import time
import unittest
import warnings
from pathlib import Path

from tools.research import a6700_cp_run, a6700_link_harness, a6700_run, log_store


def _help(main) -> str:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), self_exit():
        main(["--help"])
    return buf.getvalue()


@contextlib.contextmanager
def self_exit():
    try:
        yield
    except SystemExit:
        pass


class WiringTests(unittest.TestCase):
    def setUp(self):
        # F-034: hosts without an open-file check warn per file; keep that noise out of the suite output.
        self.enterContext(warnings.catch_warnings())
        warnings.filterwarnings("ignore", message="cannot check whether .* is open on this host")

    def test_flag_in_all_three_runners(self):
        for mod in (a6700_run, a6700_cp_run, a6700_link_harness):
            self.assertIn("--no-compress-logs", _help(mod.main), mod.__name__)

    def test_harness_forwards_no_compress_logs(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t) / "run"
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(a6700_link_harness.main([str(d), "--side", "both", "--dry-run",
                                                          "--no-compress-logs"]), 0)
            cmds = json.loads((d / "harness.json").read_text())["commands"]
            self.assertIn("--no-compress-logs", cmds["runner"])
            self.assertIn("--no-compress-logs", cmds["cp_runner"])
            d2 = Path(t) / "run2"
            with contextlib.redirect_stdout(out):
                a6700_link_harness.main([str(d2), "--side", "both", "--dry-run"])
            self.assertIn("no process started", out.getvalue())
            cmds = json.loads((d2 / "harness.json").read_text())["commands"]
            self.assertNotIn("--no-compress-logs", cmds["runner"])

    def test_readers_use_log_store(self):
        for mod in (a6700_link_harness,):
            self.assertIs(mod.log_store, log_store)

    def _rundir(self, d: Path) -> Path:
        big = "".join("model line %d %s\n" % (i, "y" * 50) for i in range(1000)).encode()
        (d / "stderr.log").write_bytes(big)
        (d / "cp-uart.log").write_bytes(b"")
        (d / "summary.json").write_text(json.dumps({"verdict": "exited"}))
        old = time.time() - 3600
        os.utime(d / "stderr.log", (old, old))
        return d

    def test_finish_run_records_compressed_logs(self):
        with tempfile.TemporaryDirectory() as t:
            d = self._rundir(Path(t))
            res = log_store.compress_run_logs(d, min_bytes=1000)
            self.assertIn("stderr.log", res["compressed"])
            # default threshold (8 MiB): a small log is left alone and not reported
            (Path(t) / "x").mkdir()
            d2 = self._rundir(Path(t) / "x")
            s2 = log_store.finish_run(d2, {"verdict": "exited"})
            self.assertEqual(s2["compressed_logs"]["compressed"], {})
            self.assertTrue((d2 / "stderr.log").exists())
            self.assertEqual(json.loads((d2 / "summary.json").read_text())["compressed_logs"]["compressed"], {})

    def test_opt_out_leaves_summary_and_logs_alone(self):
        with tempfile.TemporaryDirectory() as t:
            d = self._rundir(Path(t))
            s = log_store.finish_run(d, {"verdict": "exited"}, no_compress=True)
            self.assertNotIn("compressed_logs", s)
            self.assertNotIn("compressed_logs", json.loads((d / "summary.json").read_text()))
            self.assertTrue((d / "stderr.log").exists())

    def test_harness_collectors_read_gz(self):
        with tempfile.TemporaryDirectory() as t:
            d = self._rundir(Path(t))
            log_store.compress_file(d / "stderr.log", min_bytes=1000, min_age_s=0)
            plan = argparse.Namespace(cp=argparse.Namespace(rundir=d))
            out = a6700_link_harness.collect_cp_side(plan)
            self.assertTrue(out["model_log_present"])
            self.assertTrue(out["cp_uart_present"])


if __name__ == "__main__":
    unittest.main()
