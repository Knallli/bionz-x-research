"""Tests for ``a6700_cp_backup_overlay repin-mapb`` (E9513, [A] input).

Synthetic two-block BK4 volume (the ``_block`` builder of the make-adam tests): map A holds item
0x00FA006C as the E9300 [A] value 0x5_00000000, map B the measured shape 0x8_09000000. No
measured Backup is read; fixtures are written under artifacts/tests/.
"""

import contextlib
import hashlib
import io
import shutil
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from project_paths import PROJECT_ROOT
from tests.test_a6700_cp_backup_adam import _block
from tools.research import a6700_cp_backup_overlay as ov
from tools.research.cp_volume import Volume

FIXTURES = PROJECT_ROOT / "artifacts" / "tests" / "a6700-cp-backup-repin"
OLD = struct.pack("<Q", 0x5_0000_0000)
NEW = struct.pack("<Q", 0x8_0900_0000)
RID = 0x00FA006C


def make_volume(a6c: bytes = OLD, b6c: bytes = NEW, share: bool = False) -> bytes:
    fa_a = [(0, b"\x11" * 8)] * 0x6C + [(0, a6c)] + [(0, b"\x22" * 8)]
    fa_b = [(0, b"\x11" * 8)] * 0x6C + [(0, b6c)] + [(0, b"\x22" * 8)]
    blk_a = bytearray(_block({0xFA: [(t, p) for t, p in fa_a]}, filler=4))
    if share:   # point item 0x6D at the 0x6C payload
        rec = 0x100 + 6 * 819
        w6c = struct.unpack_from("<I", blk_a, rec + 6 * 0x6C + 2)[0]
        struct.pack_into("<I", blk_a, rec + 6 * 0x6D + 2, w6c)
    return bytes(blk_a) + _block({0xFA: fa_b})


class RepinMapb(unittest.TestCase):
    def setUp(self) -> None:
        FIXTURES.mkdir(parents=True, exist_ok=True)
        self.dir = Path(tempfile.mkdtemp(dir=FIXTURES))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.base = make_volume()

    def test_map_a_gets_the_map_b_payload_and_nothing_else_moves(self) -> None:
        out, info = ov.repin_mapb(self.base, RID, OLD)
        self.assertEqual(ov.classify_mapb(out, RID), "already")
        self.assertEqual(len(out), len(self.base))
        diff = [i for i in range(len(out)) if out[i] != self.base[i]]
        self.assertTrue(diff and set(diff) <= set(range(info["offset"], info["offset"] + 8)))
        self.assertEqual(out[info["offset"]:info["offset"] + 8], NEW)
        self.assertEqual(Volume(out).blocks[1].offset, Volume(self.base).blocks[1].offset)

    def test_refuses_an_unexpected_old_value(self) -> None:
        with self.assertRaises(ValueError):
            ov.repin_mapb(make_volume(a6c=b"\xff" * 8), RID, OLD)

    def test_refuses_a_sentinel_or_equal_map_b(self) -> None:
        with self.assertRaises(ValueError):
            ov.repin_mapb(make_volume(b6c=b"\xff" * 8), RID, OLD)
        with self.assertRaises(ValueError):
            ov.repin_mapb(make_volume(b6c=OLD), RID, OLD)

    def test_refuses_a_shared_payload(self) -> None:
        with self.assertRaises(ValueError):
            ov.repin_mapb(make_volume(share=True), RID, OLD)

    def test_cli_new_file_pinned_base_and_no_overwrite(self) -> None:
        base = self.dir / "base.bin"
        base.write_bytes(self.base)
        out = self.dir / "repin.bin"
        sha = hashlib.sha256(self.base).hexdigest()
        argv = ["repin-mapb", "--base", str(base), "--id", "0x00FA006C",
                "--expect-old", OLD.hex(), "--out", str(out)]
        buf = io.StringIO()
        with mock.patch.dict(ov.REPIN_BASES, {sha: "synthetic"}, clear=True), \
                contextlib.redirect_stdout(buf):
            self.assertEqual(ov.main(argv), 0)
        self.assertEqual(base.read_bytes(), self.base)
        self.assertIn("[A] input", buf.getvalue())
        self.assertIn(hashlib.sha256(out.read_bytes()).hexdigest(), buf.getvalue())
        with mock.patch.dict(ov.REPIN_BASES, {sha: "synthetic"}, clear=True), \
                self.assertRaises(SystemExit):
            ov.main(argv)   # output exists
        with mock.patch.dict(ov.REPIN_BASES, {}, clear=True), self.assertRaises(SystemExit):
            ov.main(argv[:-1] + [str(self.dir / "other.bin")])   # unpinned base


if __name__ == "__main__":
    unittest.main()
