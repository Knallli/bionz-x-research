"""Backing-image identity is robust across hosts (APFS ns vs NTFS 100 ns mtimes) yet still strict."""
import os
import tempfile
import unittest
from pathlib import Path

from tools.research import a6700_snapshot as snap


def entry(nbytes=4096, mtime_ns=1795888555759658405):
    return {"path": "/x/emmc.img", "bytes": nbytes, "mtime_ns": mtime_ns, "sha256": None, "policy": "size-mtime"}


def diff(rec, cur):
    out: list[str] = []
    snap._entry_diff("backing image", rec, cur, out)
    return out


class BackingIdentity(unittest.TestCase):
    def test_same_bytes_cross_host_100ns_rounding_matches(self):
        self.assertEqual(diff(entry(), entry(mtime_ns=1795888555759658400)), [])
        self.assertEqual(diff(entry(mtime_ns=1795888555759658400), entry()), [])

    def test_rounding_across_microsecond_boundary_matches(self):
        self.assertEqual(diff(entry(mtime_ns=1_000_000_999), entry(mtime_ns=1_000_001_000)), [])

    def test_real_mtime_change_refuses(self):
        out = diff(entry(), entry(mtime_ns=1795888555759658405 + 1000))
        self.assertEqual(len(out), 1)
        self.assertIn("mtime_ns", out[0])
        self.assertTrue(diff(entry(), entry(mtime_ns=1795888556759658405)))

    def test_size_change_refuses_even_with_equal_mtime(self):
        out = diff(entry(), entry(nbytes=4097))
        self.assertEqual(len(out), 1)
        self.assertIn("bytes", out[0])

    def test_legacy_manifest_entry_and_missing_mtime(self):
        legacy = {"path": "p", "bytes": 4096, "mtime_ns": 1795888555759658405, "sha256": None}
        legacy["policy"] = "size-mtime"
        self.assertEqual(diff(legacy, entry(mtime_ns=1795888555759658400)), [])
        no_mtime = dict(entry(), mtime_ns=None)
        self.assertTrue(diff(no_mtime, entry()))

    def test_compare_identity_with_real_files(self):
        with tempfile.TemporaryDirectory(dir=None) as t:
            img = Path(t) / "emmc.img"
            img.write_bytes(b"a" * 64)
            st = img.stat()
            base = dict(machine="m", machine_opts="a=on", icount="i", qbin=img, inputs={}, backing=img)
            rec = snap.collect_identity(**base)
            os.utime(img, ns=(st.st_atime_ns, st.st_mtime_ns - 5))      # host rounding
            self.assertEqual(snap.compare_identity(rec, snap.collect_identity(**base)), [])
            os.utime(img, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000))   # real touch
            self.assertTrue(any("backing image" in d for d in snap.compare_identity(rec, snap.collect_identity(**base))))
            img.write_bytes(b"a" * 65)                                   # size change
            self.assertTrue(any("bytes" in d for d in snap.compare_identity(rec, snap.collect_identity(**base))))

    def test_binary_staleness_unaffected(self):
        a, b = {"policy": "sha256", "sha256": "aa", "path": "q"}, {"policy": "sha256", "sha256": "bb", "path": "q"}
        self.assertTrue(diff(a, b))


if __name__ == "__main__":
    unittest.main()
