"""Tests for the CAM_INIT Backup overlay helper and the runner's overlay flag (E9300/E9312).

The overlay is a derived input: item 0x00FA006C (module 0xFA, item 0x6C, type 8) changes from
the all-ones sentinel to 0x5_00000000 (E9297 option A), and item 0x00FA007B changes to
0x8_09139000 when selected (E9311 map-B payload; window row 1 -> 0x09139000). Fixtures are
synthetic buffers with the measured layout (BK4 at file offset 0, directory and record table
as in E9297 section 4), written under artifacts/tests/. The real Backup and CP image are not
read here; the measured identities are checked by the static ``check`` command in E9300/E9312.
"""

import contextlib
import hashlib
import io
import json
import shutil
import struct
import socket
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from project_paths import PROJECT_ROOT
try:  # discover -s tests puts tests/ on sys.path; `-m unittest tests.<module>` does not
    from cp_qemu_stub import write_qemu_stub
except ImportError:
    from tests.cp_qemu_stub import write_qemu_stub
from tools.research import a6700_cp_backup_overlay as ov
from tools.research import a6700_cp_run as cp

FIXTURES = PROJECT_ROOT / "artifacts" / "tests" / "a6700-cp-backup-overlay"
PAYLOAD_OFF = 0x6D8D4  # off24 of the measured record (E9297 section 4)
REC_OFF = 0x1FCDE      # measured record offset of item 0xFA/0x6C
PAYLOAD_OFF_7B = 0x6D94C  # off24 of item 0xFA/0x7B (E9311 section 3.1)
REC_OFF_7B = 0x1FD38      # measured record offset of item 0xFA/0x7B
WINDOWS = [  # (src, dst, len) from E9297 section 4
    (0x5_00000000, 0x80000000, 0x7E000000),
    (0x8_00000000, 0x00000000, 0x80000000),
    (0xFE000000, 0xFE000000, 0x00500000),
    (0xFE800000, 0xFE800000, 0x00500000),
]


def make_backup(payload: bytes = b"\xff" * 8, typ: int = 8, magic_at: int = 0xC,
                with_7b: bool = False) -> bytes:
    """Synthetic BK4 image: header, module 0xFA directory, the measured records and payloads."""
    data = bytearray(0x70000)
    data[magic_at:magic_at + 4] = b"BK4\x00"
    struct.pack_into("<I", data, 0x10, 0x333)          # count
    struct.pack_into("<HI", data, 0x100 + 6 * 0xFA, 0x254, 0x5106)  # n, first
    w = PAYLOAD_OFF | (typ << 24)
    struct.pack_into("<HI", data, REC_OFF, 0, w)       # record: 00 00, then u32 (off24|type<<24)
    data[PAYLOAD_OFF:PAYLOAD_OFF + 8] = payload
    if with_7b:
        struct.pack_into("<HI", data, REC_OFF_7B, 0, PAYLOAD_OFF_7B | (typ << 24))
        data[PAYLOAD_OFF_7B:PAYLOAD_OFF_7B + 8] = payload
    return bytes(data)


def make_cp_image() -> bytes:
    """Synthetic CP image holding the four 0x20-byte window records at 0x00CD0960."""
    base = ov.WINDOW_TABLE - ov.CP_BASE
    img = bytearray(base + 0x80)
    for i, (src, dst, length) in enumerate(WINDOWS):
        r = base + 0x20 * i
        struct.pack_into("<QQ", img, r, src, dst)
        struct.pack_into("<Q", img, r + 0x18, length)
    return bytes(img)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class _Fixture(unittest.TestCase):
    def setUp(self) -> None:
        FIXTURES.mkdir(parents=True, exist_ok=True)
        self.dir = Path(tempfile.mkdtemp(prefix="run-", dir=FIXTURES))
        self.addCleanup(shutil.rmtree, self.dir, True)


class OverlayMakeTests(_Fixture):
    def test_overlay_changes_exactly_the_eight_payload_bytes(self) -> None:
        stock = make_backup()
        overlay, info = ov.make_overlay(stock)
        changed = [i for i in range(len(stock)) if stock[i] != overlay[i]]
        self.assertEqual(changed, list(range(PAYLOAD_OFF, PAYLOAD_OFF + 8)))
        self.assertEqual(overlay[PAYLOAD_OFF:PAYLOAD_OFF + 8],
                         bytes([0, 0, 0, 0, 5, 0, 0, 0]))
        self.assertEqual(info["changed_offset"], PAYLOAD_OFF)
        self.assertEqual(info["type"], 8)
        self.assertEqual(info["off24"], PAYLOAD_OFF)

    def test_record_and_everything_else_is_unchanged(self) -> None:
        stock = make_backup()
        overlay, _ = ov.make_overlay(stock)
        self.assertEqual(len(overlay), len(stock))
        self.assertEqual(overlay[REC_OFF:REC_OFF + 6], stock[REC_OFF:REC_OFF + 6])

    def test_refuses_a_payload_that_is_not_the_sentinel(self) -> None:
        with self.assertRaises(ValueError):
            ov.make_overlay(make_backup(payload=bytes(8)))

    def test_refuses_a_record_that_is_not_type_8(self) -> None:
        with self.assertRaises(ValueError):
            ov.make_overlay(make_backup(typ=9))

    def test_refuses_a_missing_bk4_header(self) -> None:
        with self.assertRaises(ValueError):
            ov.make_overlay(make_backup(magic_at=0x20))

    def test_measured_bases_are_the_stock_and_mapb_backups(self) -> None:
        self.assertEqual(set(ov.BASE_BACKUPS), {ov.STOCK_SHA256, ov.MAPB_SHA256})
        self.assertEqual(ov.MAPB_SHA256, "dd90714328fc9eccadf10567c4fefef4a472c1de1774d79e5121a4b287de123e")
        self.assertEqual(ov.DEFAULT_OUT.name, "Backup-caminit-overlay-mapB.bin")
        # E9311 section 3.2 pins the map-B payload that the 0x7B item carries.
        self.assertEqual(ov.OVERLAY_ITEMS["7b"]["value"], 0x8_09139000)
        self.assertEqual(ov.OVERLAY_ITEMS["6c"]["value"], 0x5_00000000)
        self.assertEqual(ov.DEFAULT_OUT_7B.name, "Backup-caminit-overlay-6c7b-mapB.bin")
        self.assertEqual(ov.DEFAULT_ITEMS, ("6c",))
        self.assertEqual(ov.parse_items("6c,7b"), ("6c", "7b"))
        self.assertEqual(ov.parse_items("7b,6c"), ("7b", "6c"))

    def test_cli_make_writes_a_new_file_and_never_touches_the_base(self) -> None:
        base_path = self.dir / "Backup.bin"
        base = make_backup()
        base_path.write_bytes(base)
        out = self.dir / "out" / "Backup-overlay.bin"
        before = sha(base_path.read_bytes())
        with mock.patch.dict(ov.BASE_BACKUPS, {sha(base): "test base"}), \
                contextlib.redirect_stdout(io.StringIO()) as buf:
            self.assertEqual(ov.main(["make", "--base", str(base_path), "--out", str(out)]), 0)
            self.assertEqual(base_path.read_bytes(), base)
            self.assertEqual(sha(base_path.read_bytes()), before)
            # second make refuses to overwrite the overlay
            with self.assertRaises(SystemExit):
                ov.main(["make", "--base", str(base_path), "--out", str(out)])
            # and refuses to write over the base
            with self.assertRaises(SystemExit):
                ov.main(["make", "--base", str(base_path), "--out", str(base_path)])
        printed = buf.getvalue()
        self.assertIn(f"base    sha256 {sha(base)}  test base", printed)
        self.assertIn(f"overlay sha256 {sha(out.read_bytes())}", printed)
        self.assertIn(f"changed offset 0x{PAYLOAD_OFF:x} length 8", printed)
        self.assertEqual(out.read_bytes(), ov.make_overlay(base)[0])

    def test_cli_make_refuses_a_base_with_an_unmeasured_hash(self) -> None:
        base_path = self.dir / "Backup.bin"
        base_path.write_bytes(make_backup())
        with self.assertRaises(SystemExit):
            ov.main(["make", "--base", str(base_path), "--out", str(self.dir / "o.bin")])


class OverlayTwoItemTests(_Fixture):
    """E9312: one overlay carrying both derived items (0x6C and 0x7B)."""

    def test_two_items_change_exactly_the_sixteen_payload_bytes(self) -> None:
        stock = make_backup(with_7b=True)
        overlay, infos = ov.make_overlay_items(stock, ("6c", "7b"))
        changed = [i for i in range(len(stock)) if stock[i] != overlay[i]]
        self.assertEqual(changed, list(range(PAYLOAD_OFF, PAYLOAD_OFF + 8))
                         + list(range(PAYLOAD_OFF_7B, PAYLOAD_OFF_7B + 8)))
        self.assertEqual(overlay[PAYLOAD_OFF:PAYLOAD_OFF + 8],
                         bytes([0, 0, 0, 0, 5, 0, 0, 0]))
        self.assertEqual(overlay[PAYLOAD_OFF_7B:PAYLOAD_OFF_7B + 8],
                         bytes([0x00, 0x90, 0x13, 0x09, 0x08, 0x00, 0x00, 0x00]))
        self.assertEqual([i["item_name"] for i in infos], ["6c", "7b"])
        self.assertEqual([i["changed_offset"] for i in infos], [PAYLOAD_OFF, PAYLOAD_OFF_7B])
        self.assertEqual([i["off24"] for i in infos], [PAYLOAD_OFF, PAYLOAD_OFF_7B])

    def test_two_item_order_is_irrelevant(self) -> None:
        stock = make_backup(with_7b=True)
        a, _ = ov.make_overlay_items(stock, ("6c", "7b"))
        b, _ = ov.make_overlay_items(stock, ("7b", "6c"))
        self.assertEqual(a, b)

    def test_two_items_keep_the_records_unchanged(self) -> None:
        stock = make_backup(with_7b=True)
        overlay, _ = ov.make_overlay_items(stock, ("6c", "7b"))
        self.assertEqual(len(overlay), len(stock))
        self.assertEqual(overlay[REC_OFF:REC_OFF + 6], stock[REC_OFF:REC_OFF + 6])
        self.assertEqual(overlay[REC_OFF_7B:REC_OFF_7B + 6], stock[REC_OFF_7B:REC_OFF_7B + 6])

    def test_two_items_refuse_a_non_sentinel_7b(self) -> None:
        with self.assertRaises(ValueError):
            ov.make_overlay_items(make_backup(payload=bytes(8), with_7b=True), ("6c", "7b"))

    def test_unknown_or_duplicate_item_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            ov.make_overlay_items(make_backup(with_7b=True), ("6c", "17a"))
        with self.assertRaises(SystemExit):
            ov.parse_items("6c,6c")
        with self.assertRaises(SystemExit):
            ov.parse_items("")
        with self.assertRaises(SystemExit):
            ov.parse_items("0x7b")

    def test_cli_make_two_items_prints_both_offsets_and_keeps_the_base(self) -> None:
        base_path = self.dir / "Backup.bin"
        base = make_backup(with_7b=True)
        base_path.write_bytes(base)
        out = self.dir / "out" / "Backup-overlay-6c7b.bin"
        with mock.patch.dict(ov.BASE_BACKUPS, {sha(base): "test base"}), \
                contextlib.redirect_stdout(io.StringIO()) as buf:
            self.assertEqual(ov.main(["make", "--base", str(base_path), "--out", str(out),
                                      "--items", "6c,7b"]), 0)
        self.assertEqual(base_path.read_bytes(), base)
        printed = buf.getvalue()
        self.assertIn(f"changed offset 0x{PAYLOAD_OFF:x} length 8", printed)
        self.assertIn(f"changed offset 0x{PAYLOAD_OFF_7B:x} length 8", printed)
        self.assertIn(f"base unchanged sha256 {sha(base)}", printed)
        self.assertEqual(out.read_bytes(), ov.make_overlay_items(base, ("6c", "7b"))[0])


class OverlayCheckTests(_Fixture):
    def test_stock_item_has_no_window_hit(self) -> None:
        d = ov.diagnose(make_backup(), make_cp_image())
        self.assertEqual(d["value"], 0xFFFFFFFFFFFFFFFF)
        self.assertIsNone(d["window"])

    def test_overlay_item_hits_window_zero_at_0x80000000(self) -> None:
        d = ov.diagnose(ov.make_overlay(make_backup())[0], make_cp_image())
        self.assertEqual(d["value"], 0x5_00000000)
        self.assertEqual(d["window"], {"index": 0, "dst": 0x80000000})

    def test_window_records_are_read_from_the_image(self) -> None:
        windows = ov.read_windows(make_cp_image())
        self.assertEqual(windows, [(src, length, dst) for src, dst, length in WINDOWS])

    def test_cli_check_prints_the_window_for_the_overlay(self) -> None:
        img = self.dir / "cp.bin"
        img.write_bytes(make_cp_image())
        backup = self.dir / "b.bin"
        backup.write_bytes(ov.make_overlay(make_backup())[0])
        # The CLI pins the measured CP image hash; the synthetic image is not measured, so
        # the pin is patched for this test only.
        with mock.patch.object(ov, "CP_SHA256", sha(img.read_bytes())), \
                contextlib.redirect_stdout(io.StringIO()) as buf:
            self.assertEqual(ov.main(["check", str(backup), "--image", str(img)]), 0)
        self.assertIn("window: 0 -> 0x80000000", buf.getvalue())

    def test_7b_stock_item_has_no_window_hit(self) -> None:
        d = ov.diagnose(make_backup(with_7b=True), make_cp_image(), "7b")
        self.assertEqual(d["value"], 0xFFFFFFFFFFFFFFFF)
        self.assertIsNone(d["window"])

    def test_7b_overlay_item_hits_window_row_one_at_0x09139000(self) -> None:
        overlay, _ = ov.make_overlay_items(make_backup(with_7b=True), ("6c", "7b"))
        d = ov.diagnose(overlay, make_cp_image(), "7b")
        self.assertEqual(d["value"], 0x8_09139000)
        self.assertEqual(d["window"], {"index": 1, "dst": 0x09139000})

    def test_6c_and_7b_resolve_independently(self) -> None:
        stock = make_backup(with_7b=True)
        overlay, _ = ov.make_overlay_items(stock, ("6c", "7b"))
        self.assertEqual(ov.diagnose(overlay, make_cp_image(), "6c")["window"],
                         {"index": 0, "dst": 0x80000000})
        self.assertEqual(ov.diagnose(overlay, make_cp_image(), "7b")["window"],
                         {"index": 1, "dst": 0x09139000})

    def test_cli_check_prints_the_7b_window(self) -> None:
        img = self.dir / "cp.bin"
        img.write_bytes(make_cp_image())
        backup = self.dir / "b.bin"
        backup.write_bytes(ov.make_overlay_items(make_backup(with_7b=True), ("6c", "7b"))[0])
        with mock.patch.object(ov, "CP_SHA256", sha(img.read_bytes())), \
                contextlib.redirect_stdout(io.StringIO()) as buf:
            self.assertEqual(ov.main(["check", str(backup), "--item", "7b",
                                      "--image", str(img)]), 0)
        out = buf.getvalue()
        self.assertIn("item 0xFA7B", out)
        self.assertIn("V=0x0000000809139000", out)
        self.assertIn("window: 1 -> 0x9139000", out)


class OverlayPinTests(_Fixture):
    def setUp(self) -> None:
        super().setUp()
        self.good = self.dir / "overlay.bin"
        self.good.write_bytes(ov.make_overlay(make_backup())[0])
        self.stock = self.dir / "stock.bin"
        self.stock.write_bytes(make_backup())

    def test_no_overlay_and_no_pin_is_the_default(self) -> None:
        self.assertIsNone(ov.verify_overlay_pin(None, None, stock=self.stock))

    def test_overlay_requires_a_pin_and_a_pin_requires_an_overlay(self) -> None:
        with self.assertRaises(SystemExit):
            ov.verify_overlay_pin(self.good, None, stock=self.stock)
        with self.assertRaises(SystemExit):
            ov.verify_overlay_pin(None, sha(self.good.read_bytes()), stock=self.stock)

    def test_pin_must_be_64_lowercase_hex(self) -> None:
        for bad in ("ABC", "0" * 63, "G" * 64, sha(self.good.read_bytes()).upper()):
            with self.assertRaises(SystemExit):
                ov.verify_overlay_pin(self.good, bad, stock=self.stock)

    def test_mismatched_pin_is_refused(self) -> None:
        with self.assertRaises(SystemExit):
            ov.verify_overlay_pin(self.good, "0" * 64, stock=self.stock)

    def test_overlay_that_is_the_stock_is_refused(self) -> None:
        with self.assertRaises(SystemExit):
            ov.verify_overlay_pin(self.stock, sha(self.stock.read_bytes()), stock=self.stock)

    def test_separator_characters_in_the_path_are_refused(self) -> None:
        comma = self.dir / "a,b.bin"
        comma.write_bytes(self.good.read_bytes())
        with self.assertRaises(SystemExit):
            ov.verify_overlay_pin(comma, sha(comma.read_bytes()), stock=self.stock)

    def test_matching_pin_returns_the_resolved_path(self) -> None:
        got = ov.verify_overlay_pin(self.good, sha(self.good.read_bytes()), stock=self.stock)
        self.assertEqual(got, self.good.resolve())


@unittest.skipUnless(hasattr(socket, "AF_UNIX"), "needs AF_UNIX sockets; the a6700 runners run under WSL on Windows")
class RunnerOverlayTests(_Fixture):
    """The runner with a stub QEMU that exits 0: pins, refusals and the summary record."""

    def setUp(self) -> None:
        super().setUp()
        stub = write_qemu_stub(self.dir)
        self.img = self.dir / "img.bin"
        self.img.write_bytes(b"\x00" * 16)
        self.overlay = self.dir / "overlay.bin"
        self.overlay.write_bytes(ov.make_overlay(make_backup())[0])
        self.plain = self.dir / "plain.bin"
        self.plain.write_bytes(make_backup())
        orig = cp.QBIN
        cp.QBIN = stub
        self.addCleanup(setattr, cp, "QBIN", orig)

    def _run(self, name: str, extra: list[str]) -> Path:
        run = self.dir / name
        with contextlib.redirect_stdout(io.StringIO()):
            cp.main([str(run), "--image", str(self.img), "--tomco", "none",
                     "--timeout", "2", "--no-hmp-sample", *extra])
        return run

    def test_overlay_run_uses_the_overlay_and_records_it(self) -> None:
        run = self._run("run-caminit-overlay-ok", [
            "--cp-backup-overlay", str(self.overlay),
            "--cp-backup-overlay-sha256", sha(self.overlay.read_bytes())])
        s = json.loads((run / "summary.json").read_text())
        self.assertEqual(s["backup"], str(self.overlay.resolve()))
        self.assertEqual(s["backup_sha256"], sha(self.overlay.read_bytes()))
        self.assertEqual(s["cp_backup_overlay"], str(self.overlay.resolve()))
        # command = [QBIN, "-M", machine_opts, ...]; the machine option names the input
        self.assertIn(f",backup={self.overlay.resolve()}", s["command"][2])

    def test_pin_mismatch_refuses_before_creating_a_run_directory(self) -> None:
        run = self.dir / "run-caminit-overlay-bad-pin"
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                cp.main([str(run), "--image", str(self.img), "--tomco", "none",
                         "--timeout", "2", "--no-hmp-sample",
                         "--cp-backup-overlay", str(self.overlay),
                         "--cp-backup-overlay-sha256", "0" * 64])
        self.assertFalse(run.exists())

    def test_overlay_and_explicit_backup_are_refused(self) -> None:
        run = self.dir / "run-caminit-overlay-and-backup"
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                cp.main([str(run), "--image", str(self.img), "--tomco", "none",
                         "--timeout", "2", "--no-hmp-sample",
                         "--backup", str(self.plain),
                         "--cp-backup-overlay", str(self.overlay),
                         "--cp-backup-overlay-sha256", sha(self.overlay.read_bytes())])
        self.assertFalse(run.exists())

    def test_default_run_has_no_overlay(self) -> None:
        run = self._run("run-caminit-plain", ["--backup", str(self.plain)])
        s = json.loads((run / "summary.json").read_text())
        self.assertIsNone(s["cp_backup_overlay"])
        self.assertEqual(s["backup_sha256"], sha(self.plain.read_bytes()))
        self.assertNotIn("cp_backup_overlay=", s["command"][2])


if __name__ == "__main__":
    unittest.main()
