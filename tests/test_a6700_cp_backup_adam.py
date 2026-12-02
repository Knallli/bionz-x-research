"""Tests for ``a6700_cp_backup_overlay make-adam`` (E9428, [A] input per E9423 section 5).

The fixture is a synthetic two-block BK4 volume with the measured shape (directory of 819
modules, 6-byte records, size words +0x18 = 32-aligned record end, +0x1C = payload bytes,
block 1 at round4k of block 0). Map A holds the six Adam pin ids as all-ones type-4 payloads
and no records for modules 0x2F0/0x2F1/0x30C; map B holds the values. No measured Backup is
read; fixtures are written under artifacts/tests/.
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
from tools.research import a6700_cp_backup_overlay as ov
from tools.research.cp_volume import Volume

FIXTURES = PROJECT_ROOT / "artifacts" / "tests" / "a6700-cp-backup-adam"
NMOD = 819
ABSENT = None


def _block(modules: dict[int, list], filler: int = 0) -> bytes:
    """One BK4 block. modules: {module: [ (tag, payload bytes | None), ... ]}."""
    recs, payloads, dirs = [], [], {}
    for mod in sorted(modules):
        dirs[mod] = (len(modules[mod]), len(recs))
        for tag, payload in modules[mod]:
            recs.append((tag, payload))
    rec_off = 0x100 + 6 * NMOD
    rec_end = rec_off + 6 * len(recs)
    lo = (rec_end + 31) & ~31
    blk = bytearray(0x100000)
    blk[0xC:0x10] = b"BK4\x00"
    struct.pack_into("<I", blk, 0x10, NMOD)
    struct.pack_into("<I", blk, 0x20, 0x1234)
    for mod in range(NMOD):
        n, first = dirs.get(mod, (0, len(recs)))
        struct.pack_into("<HI", blk, 0x100 + 6 * mod, n, first)
    pos = lo
    for i, (tag, payload) in enumerate(recs):
        if payload is None:
            struct.pack_into("<HI", blk, rec_off + 6 * i, 0, 0xFFFFFFFF)
            continue
        struct.pack_into("<HI", blk, rec_off + 6 * i, tag, pos | (len(payload) << 24))
        blk[pos:pos + len(payload)] = payload
        pos = (pos + len(payload) + 3) & ~3
    for _ in range(filler):            # unrelated payload bytes after the records
        blk[pos:pos + 4] = b"\x5a\x5a\x5a\x5a"
        pos += 4
    hi = pos - lo
    struct.pack_into("<II", blk, 0x18, lo, hi)
    span = (lo + hi + 0xFFF) & ~0xFFF
    return bytes(blk[:span])


def make_volume(pin_a: bytes = b"\xff" * 4, extra_b: bool = False) -> bytes:
    f9_a = [(0, b"\x11\x22\x33\x44")] * 0xB0C + [(0, pin_a)] * 10
    f9_b = [(0, b"\x11\x22\x33\x44")] * 0xB0C + [
        (0, bytes([8, 0, 0, 0])), (0, bytes([4, 0, 0, 0])), (0, b"\0" * 4), (0, b"\0" * 4),
        (0, b"\0" * 4), (0, b"\0" * 4), (0, bytes([9, 0, 0, 0])), (0, bytes([4, 0, 0, 0])),
        (0, bytes([9, 0, 0, 0])), (0, bytes([7, 0, 0, 0]))]
    m2f1 = [(8, bytes(range(64))), (8, b"\x01\x64" + b"\0" * 14)] + [(0, ABSENT)] * 14 + [
        (8, b"\x00\x01" + b"\0" * 14), (8, b"\x00\x01\x01" + b"\0" * 13), (8, b"\x30" * 32)]
    if extra_b:
        m2f1[5] = (8, b"\x99" * 4)
    block_a = _block({0x10: [(0, b"\xaa" * 8)], 0xF9: f9_a, 0x2F0: [], 0x2F1: [], 0x30C: []},
                     filler=8)
    block_b = _block({0xF9: f9_b, 0x2F0: [(8, b"\x02" * 64)], 0x2F1: m2f1,
                      0x30C: [(8, b"\x24")]})
    return block_a + block_b


class MakeAdamOverlay(unittest.TestCase):
    def setUp(self) -> None:
        FIXTURES.mkdir(parents=True, exist_ok=True)
        self.dir = Path(tempfile.mkdtemp(prefix="run-", dir=FIXTURES))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.base = make_volume()

    def test_map_a_resolves_every_adam_id_to_the_map_b_value(self) -> None:
        out, info = ov.make_adam_overlay(self.base)
        want = ov.adam_values(self.base, 1)
        got = ov.adam_values(out, 0)
        self.assertEqual(got, want)
        self.assertTrue(all(v is not None for v in got.values()))
        self.assertEqual(info["records_added"], 21)
        self.assertEqual(info["absent_copied"], 14)

    def test_block_one_bytes_size_and_span_are_unchanged(self) -> None:
        out, info = ov.make_adam_overlay(self.base)
        span = Volume(self.base).blocks[0].header.span
        self.assertEqual(len(out), len(self.base))
        self.assertEqual(out[span:], self.base[span:])
        self.assertEqual(Volume(out).blocks[0].header.span, span)
        self.assertEqual(out[0x20:0x24], self.base[0x20:0x24])   # +0x20 kept (no reader)

    def test_every_other_map_a_payload_is_unchanged(self) -> None:
        out, info = ov.make_adam_overlay(self.base)
        old, new = Volume(self.base).blocks[0], Volume(out).blocks[0]
        pins = {(rid >> 16, rid & 0xFFFF) for rid in ov.ADAM_PIN_IDS}
        for mod, entry in enumerate(old.directory()):
            for item in range(entry.count):
                ro = old.record(entry.first_index + item)
                rn = new.record(new.directory()[mod].first_index + item)
                if ro.data_offset == 0xFFFFFF or (mod, item) in pins:
                    continue
                self.assertEqual(rn.data_offset, ro.data_offset + info["shift"])
                self.assertEqual(out[rn.data_offset:rn.data_offset + ro.type],
                                 self.base[ro.data_offset:ro.data_offset + ro.type])
        self.assertEqual(info["shift"] % 32, 0)

    def test_refuses_a_pin_that_is_not_all_ones(self) -> None:
        with self.assertRaisesRegex(ValueError, "not all-ones"):
            ov.make_adam_overlay(make_volume(pin_a=b"\x01\0\0\0"))

    def test_refuses_an_unlisted_present_map_b_item(self) -> None:
        with self.assertRaisesRegex(ValueError, "unlisted present id"):
            ov.make_adam_overlay(make_volume(extra_b=True))

    def test_refuses_a_second_rebuild(self) -> None:
        out, _ = ov.make_adam_overlay(self.base)
        with self.assertRaisesRegex(ValueError, "not all-ones|already has"):
            ov.make_adam_overlay(out)

    def test_cli_writes_a_new_pinned_file_and_never_touches_the_base(self) -> None:
        base = self.dir / "base.bin"
        base.write_bytes(self.base)
        out = self.dir / "adam.bin"
        sha = hashlib.sha256(self.base).hexdigest()
        buf = io.StringIO()
        with mock.patch.dict(ov.ADAM_BASES, {sha: "synthetic"}, clear=True), \
                contextlib.redirect_stdout(buf):
            self.assertEqual(ov.main(["make-adam", "--base", str(base), "--out", str(out)]), 0)
        self.assertEqual(base.read_bytes(), self.base)
        self.assertIn("[A] input", buf.getvalue())
        self.assertIn(hashlib.sha256(out.read_bytes()).hexdigest(), buf.getvalue())
        with mock.patch.dict(ov.ADAM_BASES, {sha: "synthetic"}, clear=True), \
                self.assertRaises(SystemExit):
            ov.main(["make-adam", "--base", str(base), "--out", str(out)])  # exists

    def test_cli_refuses_an_unpinned_base(self) -> None:
        base = self.dir / "base.bin"
        base.write_bytes(self.base)
        with mock.patch.dict(ov.ADAM_BASES, {}, clear=True), self.assertRaises(SystemExit):
            ov.main(["make-adam", "--base", str(base), "--out", str(self.dir / "o.bin")])


class MakeMapbOverlay(unittest.TestCase):
    """General make-mapb mode and list-missing (E9428, M6a request)."""

    def setUp(self) -> None:
        self.base = make_volume()

    def test_adam_ids_resolve_like_map_b(self) -> None:
        out, info = ov.make_mapb_overlay(self.base, ov.ADAM_IDS)
        self.assertEqual(ov.adam_values(out, 0), ov.adam_values(self.base, 1))
        for rid in ov.ADAM_IDS:
            self.assertEqual(ov.classify_mapb(out, rid), "already")
        span = Volume(self.base).blocks[0].header.span
        self.assertEqual(out[span:], self.base[span:])

    def test_list_missing_names_pins_and_absent_modules(self) -> None:
        rows = {rid: cls for rid, cls, _ in ov.list_missing(self.base)}
        self.assertEqual(rows[0xF90B0C], "sentinel")
        self.assertEqual(rows[0x02F10012], "no-record")
        out, _ = ov.make_mapb_overlay(self.base, ov.ADAM_IDS)
        rows = {rid for rid, _, _ in ov.list_missing(out)}
        self.assertFalse(rows & set(ov.ADAM_IDS))

    def test_id_absent_from_map_b_is_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "map B holds no value"):
            ov.make_mapb_overlay(self.base, (0x00100000,))

    def _full_block0_volume(self) -> bytes:
        """Fixture whose block-0 payload end sits just below a 4 KiB boundary (E9441)."""
        old = Volume(self.base).blocks[0].header
        old_end = old.size_lo + old.size_hi
        k = (((old_end + 0xFFF) & ~0xFFF) - old_end) // 4
        def vol(filler: int) -> bytes:
            f9_b = [(0, b"\x11\x22\x33\x44")] * 0xB0C + [(0, bytes([8, 0, 0, 0]))] * 10
            m2f1 = [(8, bytes(range(64))), (8, b"\x01\x64" + b"\0" * 14)] + [(0, ABSENT)] * 14 + [
                (8, b"\x00\x01" + b"\0" * 14), (8, b"\x00\x01\x01" + b"\0" * 13), (8, b"\x30" * 32)]
            a = _block({0x10: [(0, b"\xaa" * 8)], 0xF9: [(0, b"\x11\x22\x33\x44")] * 0xB0C
                        + [(0, b"\xff" * 4)] * 10, 0x2F0: [], 0x2F1: [], 0x30C: []}, filler=filler)
            b = _block({0xF9: f9_b, 0x2F0: [(8, b"\x02" * 64)], 0x2F1: m2f1, 0x30C: [(8, b"\x24")]})
            return a + b
        return vol(8 + k)

    def test_overflow_is_refused_unless_grow_block0(self) -> None:
        base = self._full_block0_volume()
        with self.assertRaisesRegex(ValueError, "span is"):
            ov.make_mapb_overlay(base, ov.ADAM_IDS)
        out, info = ov.make_mapb_overlay(base, ov.ADAM_IDS, grow_block0=True)
        span = Volume(base).blocks[0].header.span
        self.assertEqual(info["span"], span)
        self.assertEqual(info["new_span"], span + 0x1000)
        self.assertEqual(out[info["new_span"]:], base[span:])        # block 1 moved unchanged
        vol = Volume(out)
        self.assertEqual(vol.blocks[1].offset, info["new_span"])
        for rid in ov.ADAM_IDS:
            self.assertEqual(ov.classify_mapb(out, rid), "already")

    def test_grow_block0_keeps_fitting_outputs_identical(self) -> None:
        self.assertEqual(ov.make_mapb_overlay(self.base, ov.ADAM_IDS)[0],
                         ov.make_mapb_overlay(self.base, ov.ADAM_IDS, grow_block0=True)[0])

    def test_parse_ids_expands_adam(self) -> None:
        ids = ov.parse_ids("adam,0x01250003")
        self.assertEqual(ids[:len(ov.ADAM_IDS)], ov.ADAM_IDS)
        self.assertEqual(ids[-1], 0x01250003)
        with self.assertRaises(SystemExit):
            ov.parse_ids("zz")


class AdamStatusScript(unittest.TestCase):
    """Runner-side validation of the declared [A] status script (E9428)."""

    def test_g11_g17_script_parses(self) -> None:
        from tools.research.a6700_cp_run import parse_adam_status
        text = "# [A]\n1 2 0xFFFFFFFF\n1 - 0x0\n\n2 2 0x1\n2 - 0x3\n"
        self.assertEqual(parse_adam_status(text),
                         [(1, 2, 0xFFFFFFFF), (1, None, 0), (2, 2, 1), (2, None, 3)])

    def test_malformed_scripts_are_refused(self) -> None:
        from tools.research.a6700_cp_run import parse_adam_status
        for text in ("", "# only a comment\n", "3 1 0x0\n", "1 0 0x0\n", "1 x 0x0\n",
                     "1 1\n", "1 1 0x100000000\n", "1 - 0x0\n1 2 0x1\n"):
            with self.subTest(text=text), self.assertRaises(SystemExit):
                parse_adam_status(text)

    def test_adam_options_are_appended_to_the_machine_string(self) -> None:
        from tools.research.a6700_cp_run import build_cmd
        cmd = build_cmd(Path("img"), "on", adam_opts=",cp-dma330=on,adam-stub=on")
        self.assertIn(",cp-dma330=on,adam-stub=on", cmd[cmd.index("-M") + 1])
        cmd = build_cmd(Path("img"), "on")
        self.assertNotIn("adam", cmd[cmd.index("-M") + 1])


if __name__ == "__main__":
    unittest.main()
