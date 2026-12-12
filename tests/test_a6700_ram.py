"""Hermetic tests for tools.research.a6700_ram on a constructed qcow2 with one snapshot.

The fixture is a minimal qcow2 v2 (4 KiB clusters) whose snapshot vmstate holds a migration
stream with a configuration section, a RAM section using 1 KiB target pages (the CP machine's
page size), a section footer and a device section that ends the walk.
"""
from __future__ import annotations

import struct
import tempfile
import unittest
from pathlib import Path

from tools.research import a6700_ram as ram

CB = 12                       # cluster bits
CS = 1 << CB
DISK = 4096                   # virtual disk size; vmstate starts at the next L1 span (2 MiB)


def _stream() -> bytes:
    out = bytearray(struct.pack(">II", ram.QEVM_MAGIC, 3))
    out += bytes([ram.SEC_CONFIG]) + struct.pack(">I", 8) + b"a6700-cp"
    out += bytes([ram.SEC_START]) + struct.pack(">I", 1) + bytes([3]) + b"ram" \
        + struct.pack(">II", 0, 4)
    blocks = [(b"cp.dram", 0x10000), (b"cp.memcfg2", 0x2000)]
    out += struct.pack(">Q", sum(n for _, n in blocks) | ram.F_MEM_SIZE)
    for name, n in blocks:
        out += bytes([len(name)]) + name + struct.pack(">Q", n)
    # cp.dram: page 0 zero, page 1 (0x400) data, page 3 (0xC00) data; page 2 never sent
    out += struct.pack(">Q", 0 | ram.F_ZERO) + bytes([7]) + b"cp.dram" + b"\x00"
    out += struct.pack(">Q", 0x400 | ram.F_PAGE | ram.F_CONTINUE) + bytes(range(256)) * 4
    out += struct.pack(">Q", 0xC00 | ram.F_PAGE | ram.F_CONTINUE) + b"\xAB" * 1024
    # cp.memcfg2: page 0 data
    out += struct.pack(">Q", 0 | ram.F_PAGE) + bytes([10]) + b"cp.memcfg2" \
        + struct.pack("<I", 0x11223344) * 256
    out += struct.pack(">Q", ram.F_EOS)
    out += bytes([ram.SEC_FOOTER]) + struct.pack(">I", 1)
    # a later iteration overwrites page 1
    out += bytes([ram.SEC_END]) + struct.pack(">I", 1)
    out += struct.pack(">Q", 0x400 | ram.F_PAGE) + bytes([7]) + b"cp.dram" + b"\xCD" * 1024
    out += struct.pack(">Q", ram.F_EOS)
    out += bytes([ram.SEC_FOOTER]) + struct.pack(">I", 1)
    out += bytes([ram.SEC_FULL]) + struct.pack(">I", 2) + bytes([3]) + b"dev" \
        + struct.pack(">II", 0, 1) + b"\xFF" * 16
    return bytes(out)


def make_qcow2(path: Path, tag: str = "e1") -> bytes:
    vm = _stream()
    nclusters = (len(vm) + CS - 1) // CS
    l1_off, l2_off, data_off = CS, 2 * CS, 3 * CS
    snap_off = data_off + nclusters * CS
    f = bytearray(snap_off)
    # header v2
    struct.pack_into(">4sIQIIQIIQQIIQ", f, 0, b"QFI\xfb", 2, 0, 0, CB, DISK, 0, 2, l1_off,
                     0, 0, 1, snap_off)
    # L1 entry 1 -> L2 (vmstate at 1 << (CB + CB - 3) = 2 MiB)
    struct.pack_into(">Q", f, l1_off + 8, l2_off)
    for k in range(nclusters):
        struct.pack_into(">Q", f, l2_off + 8 * k, data_off + k * CS)
    f[data_off:data_off + len(vm)] = vm
    name, sid = tag.encode(), b"1"
    entry = struct.pack(">QIHHIIQII", l1_off, 2, len(sid), len(name), 0, 0, 0, len(vm), 16)
    entry += struct.pack(">QQ", len(vm), DISK) + sid + name
    entry += b"\0" * (-len(entry) % 8)
    f += entry
    path.write_bytes(bytes(f))
    return vm


class RamTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.q = cls.dir / "cp-snap.qcow2"
        make_qcow2(cls.q)
        cls.ram, cls.info = ram.open_rung_ram(cls.q, "e1", "cp", cache_dir=cls.dir / "cache")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.ram.close()
        cls.tmp.cleanup()

    def test_page_size_detected_and_blocks(self) -> None:
        self.assertEqual(self.ram.ix.page_size, 1024)
        self.assertEqual(self.ram.ix.blocks, {"cp.dram": 0x10000, "cp.memcfg2": 0x2000})

    def test_reads_zero_data_overwritten_and_absent_pages(self) -> None:
        data, absent = self.ram.read(0x3FE, 4)              # zero page tail, page 1 head
        self.assertEqual(data, b"\x00\x00\xCD\xCD")       # page 1 from the later iteration
        self.assertEqual(absent, [])
        data, absent = self.ram.read(0x800, 0x404)         # page 2 never sent, page 3 data
        self.assertEqual(absent, [(0x800, 0x400)])
        self.assertEqual(data[-4:], b"\xAB" * 4)

    def test_out_writes_raw_bytes_and_refuses_absent_pages(self) -> None:
        out = self.dir / "range.bin"
        base = ["--qcow2", str(self.q), "--tag", "e1", "--cache-dir", str(self.dir / "cache")]
        self.assertEqual(ram.main(base + ["--cp", "0x3FE", "--len", "4", "--out", str(out)]), 0)
        self.assertEqual(out.read_bytes(), b"\x00\x00\xCD\xCD")
        miss = self.dir / "absent.bin"
        self.assertEqual(ram.main(base + ["--cp", "0x800", "--len", "0x404", "--out", str(miss)]), 2)
        self.assertFalse(miss.exists())

    def test_address_map_prefers_memcfg2_over_dram_window(self) -> None:
        data, _ = self.ram.read(0x1B800004, 4)
        self.assertEqual(struct.unpack("<I", data)[0], 0x11223344)
        with self.assertRaises(ram.RamError):
            self.ram.read(0x10000000, 4)                    # dram-window not in this stream

    def test_cached_index_matches(self) -> None:
        again, info = ram.open_rung_ram(self.q, "e1", "cp", cache_dir=self.dir / "cache")
        with again:
            self.assertNotIn("indexed", info)
            self.assertEqual(again.ix.pages, self.ram.ix.pages)

    def test_cp_regs_window_read(self) -> None:
        # F-141: a cp-regs snap-blob section (instance = base >> 12) after the RAM pages
        words = struct.pack("<4I", 1, 2, 0x55, 4)
        sec = (bytes([ram.SEC_FULL]) + struct.pack(">I", 9) + ram.CP_REGS_SECTION
               + struct.pack(">II", 0xF5411, 1) + struct.pack(">I", 3) + b"xyz"
               + struct.pack(">II", 1, len(words)) + words + struct.pack(">I", 0))
        blob = b"\0" * 100 + sec

        class R:
            size = len(blob)

            def pread(self, pos, n):
                return blob[pos:pos + n]

        rr = ram.RungRam(R(), type("Ix", (), {"pages": {"b": {0: 10}}})(), "cp")
        self.assertEqual(ram.cp_reg_windows(rr)[0][:2], (0xF5411000, 16))
        self.assertEqual(ram.read_cp_regs(rr, 0xF5411008, 4), struct.pack("<I", 0x55))
        with self.assertRaises(ram.RamError):
            ram.read_cp_regs(rr, 0xF5411010, 4)

    def test_unknown_tag(self) -> None:
        with self.assertRaises(ram.RamError):
            ram.open_rung_ram(self.q, "nope", "cp", cache_dir=self.dir / "cache")


if __name__ == "__main__":
    unittest.main()
