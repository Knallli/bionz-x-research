"""Default CP Backup selection (owner decision 2026-12-10, F-197): hermetic, no proprietary bytes."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from tools.research import a6700_gate_run as gr
from tools.research import a6700_runspec as rs


class BackupDefaultTest(unittest.TestCase):
    def test_default_is_ms_lg_ring_and_old_stays_selectable(self):
        self.assertEqual(rs.DEFAULT_BACKUP, "ms-lg-ring")
        self.assertTrue(rs.default_inputs(Path("/r"))["cp_backup"].endswith("-6cB-ms-lg-ring.bin"))
        self.assertEqual(rs.BACKUPS["ms-lg-ring"]["sha256"][:8], "fa09b014")
        self.assertTrue(str(rs.backup_path("ms-lg", Path("/r"))).endswith("-6cB-ms-lg.bin"))
        self.assertTrue(str(rs.backup_path("ms", Path("/r"))).endswith("-6cB-ms.bin"))
        self.assertEqual(rs.BACKUPS["ms-lg"]["sha256"][:8], "942a3723")
        self.assertTrue(str(rs.backup_path("6cB", Path("/r"))).endswith("-ld-6cB.bin"))
        self.assertEqual(rs.BACKUPS["ms"]["sha256"][:8], "e6229f49")
        self.assertEqual(rs.BACKUPS["6cB"]["sha256"][:8], "a8736fb2")

    def test_identity_labels_pinned_custom_missing(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "x.bin"
            self.assertEqual(rs.backup_identity(f), ("missing", None))
            f.write_bytes(b"abc")
            self.assertEqual(rs.backup_identity(f), ("custom", hashlib.sha256(b"abc").hexdigest()))

    def test_pinned_name_fails_closed_without_file(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(rs.SpecError, "make-mapb"):
                rs.check_backup_name("ms", Path(d))
            with self.assertRaisesRegex(rs.SpecError, "unknown CP Backup"):
                rs.check_backup_name("nope", Path(d))
            p = rs.backup_path("ms", Path(d))
            p.parent.mkdir(parents=True)
            p.write_bytes(b"not the pinned bytes")
            with self.assertRaisesRegex(rs.SpecError, "pin is"):
                rs.check_backup_name("ms", Path(d))

    def test_preset_and_old_rung_refusal(self):
        p = gr.PRESETS["e9768k-head"]
        self.assertEqual(p["cp_backup"], "ms")
        self.assertEqual(p["cp_opts"], ["cp-vph-pnl-frame=on", "cp-camv-sync=on"])
        self.assertIn("camv-d6ea5f05", p["qemu"])
        q = gr.PRESETS["e9770r-head"]
        self.assertEqual(q["cp_backup"], "ms")
        self.assertEqual(q["cp_opts"], p["cp_opts"] + ["cp-mtg-ref-tick=on"])
        self.assertIn("mtgref-d9570cc1", q["qemu"])
        args = SimpleNamespace(cp_backup="/nonexistent/x.bin", rung="e9590")
        with self.assertRaises(gr.GateRunError):
            gr.select_backup(args, p, {})
        # the deprecated variable wins and selects nothing here (build_run_spec reports it)
        self.assertEqual(gr.select_backup(SimpleNamespace(cp_backup=None, rung="e9590"), p,
                                          {"CP_BACKUP": "/x"}), (None, []))

    def test_old_rung_prefix_refused_with_default(self):
        art = rs.backup_path("ms")
        if not art.is_file():
            self.skipTest("ms overlay not built on this host (hermetic: nothing to hash)")
        with self.assertRaisesRegex(gr.GateRunError, "--cp-backup 6cB"):
            gr.select_backup(SimpleNamespace(cp_backup=None, rung="f085-e1"), gr.PRESETS["f085-head"], {})
        path, _ = gr.select_backup(SimpleNamespace(cp_backup=None, rung="e9768k-e34002"),
                                   gr.PRESETS["e9768k-head"], {})
        self.assertTrue(path.endswith("-6cB-ms.bin"))

    def test_ms_rung_refused_without_its_backup(self):
        # hermetic: the refusal is by rung name; require=False does not hash a missing file
        with self.assertRaisesRegex(gr.GateRunError, "--cp-backup ms"):
            gr.select_backup(SimpleNamespace(cp_backup=None, rung="e9771r-e37000"), {}, {})
        self.assertEqual(gr.PRESETS["e9772-head"]["cp_backup"], "ms-lg")
        self.assertEqual(gr.PRESETS["e9871-head"]["cp_backup"], rs.DEFAULT_BACKUP)
        self.assertEqual(gr.PRESETS["e9874-head"]["cp_backup"], rs.DEFAULT_BACKUP)
        self.assertEqual(gr.PRESETS["e9883-head"]["cp_backup"], rs.DEFAULT_BACKUP)

    def test_e9871_preload_is_pinned_and_clear_of_idt_cam(self):
        pl = gr.BONOBO_PRELOAD
        self.assertEqual(pl["addr"], 0x9108000)
        self.assertLessEqual(pl["addr"] + pl["size"], gr.IDT_CAM_PRELOAD_ADDR)
        self.assertEqual(gr.PRESETS["e9871-head"]["cp_preloads"], [pl])
        self.assertEqual(gr.PRESETS["e9874-head"]["cp_preloads"], [pl])
        self.assertEqual(gr.PRESETS["e9883-head"]["cp_preloads"], [pl])
        self.assertEqual(gr.PRESETS["e9772-head"].get("cp_preloads"), None)
        with self.assertRaisesRegex(gr.GateRunError, "overlaps idt_cam"):
            bad = dict(pl, addr=0x9138FFF)
            old = gr.ROOT
            with tempfile.TemporaryDirectory() as d:
                (Path(d) / "x.bin").write_bytes(b"abc")
                gr.ROOT = Path(d)
                try:
                    gr.preload_env({}, [dict(bad, file="x.bin", size=3, sha256=hashlib.sha256(b"abc").hexdigest())])
                finally:
                    gr.ROOT = old


if __name__ == "__main__":
    unittest.main()
