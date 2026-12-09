"""a6700_gate_hits: native and pure-Python tabulation agree; AP mapping (hermetic)."""
from __future__ import annotations

import gzip
import tempfile
import unittest
from pathlib import Path

from tools.research import a6700_gate_hits as gh

LOG = """\
HIT name=L hits=1 seq=0 vcpu=1 pc=0x7f00001458 base=0x7f00000000 icount=100 wall_ns=1
REGS name=L hit=1 x0=0x1 x1=0x10 x30=0x7f10000020
DEREF name=L hit=1 addr=0x10 len=4 data=01000000
HIT name=Other hits=1 seq=1 vcpu=0 pc=0x1 base=- icount=150 wall_ns=2
REGS name=Other hit=1 x0=0x9
HIT name=L hits=2 seq=2 vcpu=1 pc=0x7f00001458 base=0x7f00000000 icount=300 wall_ns=3
REGS name=L hit=2 x0=0x1 x1=0x20 x30=0x7f10000020
DEREF name=L hit=2 addr=0x20 len=4 data=02000000
GATE name=L kind=rel va=0x1458 hits=2 first_icount=100 last_icount=300
EXIT total_icount=400 gates=2 reached=2
"""


class GateHitsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.ap = Path(self.tmp.name) / "run" / "ap"
        self.ap.mkdir(parents=True)
        (self.ap / "pc_gates.log").write_text(LOG)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_python_tabulation(self) -> None:
        r = gh.tabulate_lines(LOG.splitlines(True), "L")
        self.assertEqual((r["hit_lines"], r["max_hits"], r["first_icount"], r["last_icount"],
                          r["exit_total_icount"]), (2, 2, 100, 300, 400))
        self.assertEqual(r["values"]["x0"], {"0x1": 2})
        self.assertEqual(r["values"]["deref"], {"01000000": 1, "02000000": 1})
        self.assertEqual(r["gate"]["hits"], "2")
        self.assertEqual(sum(r["hist"]["bins"]), 2)
        self.assertEqual((r["hist"]["bins"][0], r["hist"]["bins"][-1]), (1, 1))

    def test_native_matches_python(self) -> None:
        if gh.native_binary() is None:
            self.skipTest("native tabulator not built")
        log = self.ap / "pc_gates.log"
        for label in ("L", "Other", "missing"):
            self.assertEqual(gh.tabulate(log, label, "native")[0],
                             gh.tabulate(log, label, "python")[0])

    def test_gz_log_and_ap_mapping(self) -> None:
        log = self.ap / "pc_gates.log"
        gz = self.ap / "pc_gates.log.gz"
        gz.write_bytes(gzip.compress(log.read_bytes()))
        log.unlink()
        (r,) = gh.run(self.ap.parent, "L", engine="python")
        self.assertEqual(r["mapped"], {"0x7f00001458": "base+0x1458", "0x7f10000020": "unmapped"})
        maps = Path(self.tmp.name) / "maps"
        maps.write_text("7f10000000-7f10010000 r-xp 00000000 00:00 1 /lib/libx.so\n")
        (r,) = gh.run(self.ap.parent, "L", engine="python", maps_path=maps)
        self.assertEqual(r["mapped"]["0x7f10000020"], "libx.so+0x20")


class WslPathTest(unittest.TestCase):
    def test_unc_forms(self):
        # F-099
        for text in ("//wsl.localhost/Debian/home/u/runs/r1", "\\\\wsl.localhost\\Debian\\home\\u\\runs\\r1",
                     "//wsl$/Debian/home/u/runs/r1"):
            self.assertEqual(str(gh.normalize_run_path(text, on_windows=False)).replace("\\", "/"),
                             "/home/u/runs/r1")
            if gh.os.name == "nt":
                self.assertEqual(str(gh.normalize_run_path(text, on_windows=True)),
                                 "\\\\wsl.localhost\\Debian\\home\\u\\runs\\r1")
        self.assertEqual(gh.normalize_run_path("runs/r1", on_windows=False), Path("runs/r1"))

    def test_missing_log_names_resolved_path(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(gh.HitsError) as ctx:
                gh.find_logs(Path(d), None)
            self.assertIn("resolved path", str(ctx.exception))


class LedgerNameTest(unittest.TestCase):
    def test_cp_values_and_mapped_ap_values_get_ledger_names(self):
        from unittest import mock
        from tools.research import a6700_gate_hits as gh, annotations
        res = {"values": {"pc": {"0x1f8884": 3, "0x200000": 1}, "x30": {"0x7f0006458": 2}},
               "mapped": {"0x7f0006458": "libosal_uipc.so+0x6458"}}
        cp = {0x1F8884: "VDF::DevPanelCmdOutv::execute"}
        with mock.patch.object(annotations, "name_lookup", return_value=lambda a: cp.get(a & ~1)), \
                mock.patch.object(annotations, "module_name_lookup",
                                  return_value=lambda m, o: "osal_snd_sync_msg" if (m, o) == ("libosal_uipc.so", 0x6458) else None):
            self.assertEqual(gh.name_values(res, "cp"), {"0x1f8884": "VDF::DevPanelCmdOutv::execute",
                                                         "0x7f0006458": "osal_snd_sync_msg"})


if __name__ == "__main__":
    unittest.main()
