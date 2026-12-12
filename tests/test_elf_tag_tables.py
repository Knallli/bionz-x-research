"""Tests for ``elf_tag_tables`` (E2756): [TAG] strings reached through code-loaded data tables.

``Layouts`` runs ``Tables`` on a constructed image (no firmware bytes). ``Apply`` works on
temporary copies of the shards with the E2756 states taken back out. ``TrackedLedger``
checks the committed ledgers against the committed shards. ``Firmware`` runs only when
the pinned updater tree is present: it rebuilds both ledgers byte for byte.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

try:
    from tools.research import elf_tag_tables as tt  # noqa: E402
    HAVE_TOOLS = True
except ImportError:  # pragma: no cover - capstone missing
    HAVE_TOOLS = False

TEXT, RODATA, DATA = 0x1000, 0x2000, 0x3000


class FakeImage:
    """The part of ``elf_tag_xrefs.Image`` that ``Tables`` uses, base 0, vaddr = offset."""

    def __init__(self) -> None:
        self.data = bytearray(0x4000)
        self.sections = {".text": SimpleNamespace(addr=TEXT, size=0x800),
                         ".rodata": SimpleNamespace(addr=RODATA, size=0x800)}
        self.relocs: dict[int, tuple[int, int]] = {}

    def file_offset(self, vaddr: int, size: int = 1) -> int | None:
        return vaddr if 0 <= vaddr and vaddr + size <= len(self.data) else None

    def read_word(self, vaddr: int) -> int | None:
        return struct.unpack_from("<I", self.data, vaddr)[0] if self.file_offset(vaddr, 4) is not None else None

    def relocated_value(self, vaddr: int) -> tuple[str, int] | None:
        return ("R_ARM_RELATIVE", self.read_word(vaddr)) if vaddr in self.relocs else None

    def ptr(self, at: int, value: int) -> None:
        struct.pack_into("<I", self.data, at, value)
        self.relocs[at] = (23, 0)

    def string(self, at: int, text: bytes) -> int:
        self.data[at:at + len(text) + 1] = text + b"\0"
        return at


@unittest.skipUnless(HAVE_TOOLS, "capstone not installed")
class Layouts(unittest.TestCase):
    def setUp(self):
        im = self.im = FakeImage()
        name = im.string(RODATA, b"cp")
        help_ = im.string(RODATA + 0x10, b"Copy File [-r] [-f]")
        other = im.string(RODATA + 0x40, b"[COMMON] x")
        # records: two {name, handler|1, help or 0}, then a three-zero-word terminator.
        im.ptr(DATA, name), im.ptr(DATA + 4, TEXT + 0x21), im.ptr(DATA + 8, help_)
        im.ptr(DATA + 12, name), im.ptr(DATA + 16, TEXT + 0x41)
        # pointers: four string pointers at 0x3100, split where a .text literal points (0x3108).
        for k in range(4):
            im.ptr(DATA + 0x100 + 4 * k, other)
        im.ptr(TEXT + 0x400, DATA + 0x108)
        self.tables = tt.Tables(im, [TEXT])

    def test_records_table_runs_to_its_terminator(self):
        self.assertEqual(self.tables.containing(DATA + 8), ("records", DATA, DATA + 36, 2))
        self.assertEqual(self.tables.containing(DATA), ("records", DATA, DATA + 36, 2))
        self.assertEqual(self.tables.containing(DATA + 12), ("records", DATA, DATA + 36, 2))

    def test_records_need_a_thumb_handler_and_a_terminator(self):
        self.im.ptr(DATA + 16, TEXT + 0x40)          # even handler: not a Thumb code pointer
        # No records table any more; the two adjacent string words are only a pointer run.
        self.assertEqual(tt.Tables(self.im, [TEXT]).containing(DATA + 12), ("pointers", DATA + 8, DATA + 16, 2))
        im = FakeImage()
        s = im.string(RODATA, b"name")
        im.ptr(DATA, s), im.ptr(DATA + 4, TEXT + 1), im.ptr(DATA + 8, s)
        im.data[DATA + 12:DATA + 16] = b"\1\0\0\0"   # no terminator after the record
        self.assertIsNone(tt.Tables(im, [TEXT]).containing(DATA))

    def test_pointer_run_is_split_at_a_text_literal_target(self):
        self.assertEqual(self.tables.containing(DATA + 0x100), ("pointers", DATA + 0x100, DATA + 0x108, 2))
        self.assertEqual(self.tables.containing(DATA + 0x10C), ("pointers", DATA + 0x108, DATA + 0x110, 2))

    def test_unprintable_or_unrelocated_word_is_no_string_pointer(self):
        self.im.data[RODATA + 0x40] = 0x01
        self.assertIsNone(tt.Tables(self.im, [TEXT]).containing(DATA + 0x100))
        self.assertFalse(self.tables.string_ptr(DATA + 0x200))


def unapply(shard_dir: Path) -> None:
    """Take the E2756 states back out, keeping each file's own formatting."""
    for path in shard_dir.glob("*.json"):
        raw = path.read_bytes()
        new = re.sub(rb'"state": "(?:LOCATED|DECOMPILED|SPEC_READY)",(\s+)"evidence": \[[^\]]*"E2756"[^\]]*\]',
                     rb'"state": "UNMAPPED",\1"evidence": []', raw)
        if new != raw:
            path.write_bytes(new)


EXPECTED = {"libmpr": ({"M2E": 1, "M2F": 1, "M9R": 99}, 101, 108),
            "libobj": ({"O9R": 2}, 2, 28)}


@unittest.skipUnless(HAVE_TOOLS, "capstone not installed")
class Apply(unittest.TestCase):
    def test_apply_reproduces_the_committed_shards_byte_for_byte(self):
        for library, (by_shard, located, _n) in EXPECTED.items():
            with self.subTest(library=library), tempfile.TemporaryDirectory() as tmp:
                src = ROOT / tt.LIBRARIES[library][0] / "shards"
                dst = Path(tmp) / "shards"
                shutil.copytree(src, dst)
                shutil.copy(src.parent / "denominators.json", tmp)
                unapply(dst)
                rows = tt.read_ledger(library)
                with self.assertRaises(SystemExit):
                    tt.check(library, rows, tmp)
                self.assertEqual(dict(tt.apply(library, rows, tmp)), by_shard)
                self.assertEqual(dict(tt.apply(library, rows, tmp)), {})
                for p in sorted(src.glob("*.json")):
                    got_bytes, exp_bytes = (dst / p.name).read_bytes(), p.read_bytes()
                    if b'"E0886"' not in exp_bytes:
                        self.assertEqual(got_bytes, exp_bytes, p.name)
                    else:
                        exp_data = json.loads(exp_bytes.decode("utf-8"))
                        for it in exp_data.get("tags", []):
                            if "E2756" in it.get("evidence", []):
                                it["state"] = "LOCATED"
                                it["evidence"] = ["E2756"]
                        self.assertEqual(json.loads(got_bytes.decode("utf-8")), exp_data, p.name)
                self.assertEqual(tt.check(library, rows, tmp)["located_by_e2756"], located)


class TrackedLedger(unittest.TestCase):
    def rows(self, library):
        path = ROOT / ("docs/libmpr-map" if library == "libmpr" else "docs/libobj-map") / "tag-tables.jsonl"
        return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x]

    @unittest.skipUnless(HAVE_TOOLS, "capstone not installed")
    def test_ledger_pins(self):
        for library in EXPECTED:
            tt.read_ledger(library)                   # raises unless the SHA-256 pin matches

    def test_counts_and_rule(self):
        for library, (_s, located, examined) in EXPECTED.items():
            with self.subTest(library=library):
                rows = self.rows(library)
                header, tables = rows[0], [r for r in rows if r["record"] == "table"]
                tags = [r for r in rows if r["record"] == "tag"]
                self.assertEqual(header["schema"], "elf-tag-tables-v1")
                self.assertEqual(header["examined"], examined)
                self.assertEqual(len(tags), examined)
                self.assertEqual(sum(t["state"] == "LOCATED" for t in tags), located)
                loaded = {t["start"] for t in tables if t["code_refs"]}
                for t in tags:
                    self.assertEqual(t["prior_state"], "UNMAPPED")
                    hit = any(w["loaded"] and w["table"] in loaded for w in t["words"])
                    self.assertEqual(t["state"] == "LOCATED", hit, t["tag"])
                for t in tables:
                    for r in t["code_refs"]:
                        self.assertEqual(r["target"], t["start"])

    def test_libmpr_worked_example(self):
        rows = self.rows("libmpr")
        table = next(r for r in rows if r.get("start") == "0x00c1ebd4")
        self.assertEqual((table["layout"], table["entries"]), ("records", 61))
        self.assertEqual([r["site"] for r in table["code_refs"]], ["0x0049e864"])
        unmapped = sorted(r["tag"] for r in rows if r["record"] == "tag" and r["state"] == "UNMAPPED")
        self.assertEqual(unmapped, ["AppFormat", "AppFormatSub", "CMD_FACE_SET", "CMD_NEXT_PHOTO_MOVIE",
                                    "LIBMPR_INFO", "cache", "mbpMemMgr"])

    @unittest.skipUnless(HAVE_TOOLS, "capstone not installed")
    def test_shards_follow_the_ledgers(self):
        for library, (by_shard, located, _n) in EXPECTED.items():
            result = tt.check(library, tt.read_ledger(library))
            self.assertEqual((result["located_by_e2756"], result["by_shard"]), (located, by_shard))


FIRMWARE = HAVE_TOOLS and all((tt.DEV / v[1]).exists() for v in tt.LIBRARIES.values())


@unittest.skipUnless(FIRMWARE, "pinned updater tree not extracted")
class Firmware(unittest.TestCase):
    def test_build_reproduces_both_ledgers(self):
        for library in EXPECTED:
            with self.subTest(library=library):
                path = ROOT / tt.LIBRARIES[library][0] / tt.LEDGER
                self.assertEqual(tt.ledger_text(tt.build(library)),
                                 path.read_text(encoding="utf-8").replace("\r\n", "\n"))


if __name__ == "__main__":
    unittest.main()
