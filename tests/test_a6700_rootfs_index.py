"""Rootfs code index (a6700_rootfs_index, Rust a6700-binsearch rootfs-*): constructed ELFs, no firmware.

The native engine must give the same ``procs`` as the pure-Python engine; the native half is skipped when
cargo is absent.
"""
import hashlib
import json
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from project_paths import PROJECT_ROOT
from tools.research import a6700_binsearch as bs
from tools.research import a6700_rootfs_index as ri

FIXTURE = PROJECT_ROOT / "artifacts" / "tests" / "a6700_rootfs_index"


def code_words(seed: str, n: int) -> bytes:
    out = b""
    while len(out) < 4 * n:
        out += hashlib.sha256((seed + str(len(out))).encode()).digest()
    return out[:4 * n]


def elf64(code: bytes, va: int = 0x400000, data: bytes = b"DATA" * 8) -> bytes:
    """ET_DYN AArch64: an R-X PT_LOAD with ``code`` at file 0x1000 / ``va`` and an RW- load after it."""
    data_off = 0x1000 + len(code)
    ehdr = struct.pack("<4sBBBBB7sHHIQQQIHHHHHH", b"\x7fELF", 2, 1, 1, 0, 0, b"\0" * 7,
                       3, 183, 1, va, 64, 0, 0, 64, 56, 2, 64, 0, 0)
    ph = (struct.pack("<IIQQQQQQ", 1, 5, 0x1000, va, va, len(code), len(code), 0x1000)
          + struct.pack("<IIQQQQQQ", 1, 6, data_off, va + 0x100000, va + 0x100000, len(data), len(data) + 64,
                        0x1000))
    img = bytearray(data_off + len(data))
    img[:len(ehdr)] = ehdr
    img[64:64 + len(ph)] = ph
    img[0x1000:0x1000 + len(code)] = code
    img[data_off:] = data
    return bytes(img)


class RootfsIndexTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = FIXTURE / "rootfs"
        (cls.root / "bin").mkdir(parents=True, exist_ok=True)
        (cls.root / "lib").mkdir(parents=True, exist_ok=True)
        cls.app = code_words("app", 256)
        cls.lib = code_words("lib", 512)
        (cls.root / "bin" / "app.elf").write_bytes(elf64(cls.app))
        (cls.root / "lib" / "libx.so").write_bytes(elf64(cls.lib, va=0x0))
        (cls.root / "lib" / "notes.txt").write_text("not an ELF", encoding="utf-8")
        # a second copy of a 16-byte run of the app at an unaligned VA (only aligned hits count)
        (cls.root / "lib" / "odd.so").write_bytes(elf64(b"\0\0" + cls.app[0x40:0x60] + b"\0\0", va=0x7002))

    def blocks(self):
        app_bias, lib_bias = 0x5550000000, 0x7F80001000
        out = []
        for k in (0x0, 0x40, 0x80, 0x3F0):
            out.append((0x400000 + app_bias + k, 32, 0x111000, self.app[k:k + 32]))
        for k in (0x10, 0x200, 0x7F0):
            out.append((lib_bias + k, 24, 0x111000, self.lib[k:k + 24]))
        out.append((0x400000 + app_bias + 0x40, 32, 0x222000, self.app[0x40:0x60]))
        out.append((0x10000000, 16, 0x222000, b"\xAA" * 16))            # generated code: unmatched
        out.append((1 << 60, 16, 0x222000, self.app[:16]))                 # kernel VA: dropped
        return out

    def test_python_engine_maps_blocks_to_files(self):
        procs = ri.resolve_modules(self.blocks(), self.root, engine="python")
        p1 = procs["0x111000"]
        self.assertEqual(p1["unmatched"], 0)
        self.assertEqual([(m["path"], m["bias"], m["tbs"]) for m in p1["modules"]],
                         [("bin/app.elf", 0x5550000000, 4), ("lib/libx.so", 0x7F80001000, 3)])
        p2 = procs["0x222000"]
        self.assertEqual((p2["tbs"], p2["unmatched"]), (2, 1))
        self.assertEqual(p2["modules"][0]["path"], "bin/app.elf")
        self.assertNotIn(hex(1 << 60), json.dumps(procs))

    def test_native_engine_equals_python(self):
        if bs.ensure_ready() is None:
            self.skipTest("cargo not available")
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {"A6700_ROOTFS_INDEX": tmp}):
            native = ri.resolve_modules(self.blocks(), self.root, engine="native")
            self.assertEqual(native, ri.resolve_modules(self.blocks(), self.root, engine="python"))
            man = json.loads((Path(tmp) / "rootfs" / ri.MANIFEST).read_text(encoding="utf-8"))
            self.assertEqual((man["format"], man["files"]), (ri.INDEX_FORMAT, 3))
            # unchanged rootfs: no rebuild
            stamp = (Path(tmp) / "rootfs" / "index.bin").stat().st_mtime_ns
            ri.ensure_ready(self.root)
            self.assertEqual((Path(tmp) / "rootfs" / "index.bin").stat().st_mtime_ns, stamp)


    def test_tree_scans_native_equals_python(self):
        if bs.ensure_ready() is None:
            self.skipTest("cargo not available")
        word = self.app[0x80:0x84]
        value = struct.unpack("<I", word)[0]
        for eng in ("python", "native"):
            self.assertTrue(bs.qid_search(value, self.root, engine=eng))
        self.assertEqual(bs.qid_search(value, self.root, engine="python"),
                         bs.qid_search(value, self.root, engine="native"))
        self.assertEqual(bs.consts_search(value, root=self.root, engine="python"),
                         bs.consts_search(value, root=self.root, engine="native"))
        self.assertEqual(bs.importers("DATA", self.root, engine="python"),
                         bs.importers("DATA", self.root, engine="native"))


class ConstsTests(unittest.TestCase):
    """F-129: movw/movt (Thumb, A32) and movz/movk chains; native equals Python."""

    @staticmethod
    def thumb_mov(top: bool, rd: int, imm: int) -> bytes:
        h1 = (0xF2C0 if top else 0xF240) | (((imm >> 11) & 1) << 10) | (imm >> 12)
        h2 = (((imm >> 8) & 7) << 12) | (rd << 8) | (imm & 0xFF)
        return struct.pack("<HH", h1, h2)

    def test_thumb_a64_and_parity(self):
        value = 0x019DA1B8
        nop = bytes.fromhex("00bf")
        blob = (nop + self.thumb_mov(False, 3, 0xA1B8) + nop + self.thumb_mov(True, 3, 0x019D)
                + nop + self.thumb_mov(False, 5, 0xA1B8) + nop)
        FIXTURE.mkdir(parents=True, exist_ok=True)
        raw = FIXTURE / "cp_thumb.bin"
        raw.write_bytes(blob)
        rows = bs.consts_search(value, file=raw, base=0x108000, arch="thumb", engine="python")
        self.assertEqual([(m["va"], m["parts"], m["reg"]) for m in rows[0]["matches"]],
                         [("0x108002", ["0x108008"], 3)])
        self.assertEqual([p["va"] for p in rows[0]["partial"]], ["0x10800E"])
        a64 = [0x52800000 | (0xA1B8 << 5) | 7, 0xD503201F, 0x72A00000 | (0x019D << 5) | 7,
               0xD2800000 | (0xA1B8 << 5) | 9]
        elf = FIXTURE / "a64_const.elf"
        elf.write_bytes(elf64_with_text(struct.pack("<4I", *a64)))
        erows = bs.consts_search(value, file=elf, engine="python")
        self.assertEqual([(m["va"], m["parts"]) for m in erows[0]["matches"]], [("0x400000", ["0x400008"])])
        self.assertEqual([p["va"] for p in erows[0]["partial"]], ["0x40000C"])
        if bs.ensure_ready() is None:
            self.skipTest("cargo not available")
        self.assertEqual(bs.consts_search(value, file=raw, base=0x108000, arch="thumb", engine="native"), rows)
        self.assertEqual(bs.consts_search(value, file=elf, engine="native"), erows)


def elf64_with_text(code: bytes) -> bytes:
    """ET_EXEC AArch64 with one executable .text section at VA 0x400000 (for the section scan)."""
    shstr = b"\0.text\0.shstrtab\0"
    text_off = 0x100
    shstr_off = text_off + len(code)
    sh_off = (shstr_off + len(shstr) + 7) & ~7
    ehdr = struct.pack("<4sBBBBB7sHHIQQQIHHHHHH", b"\x7fELF", 2, 1, 1, 0, 0, b"\0" * 7,
                       2, 183, 1, 0x400000, 0, sh_off, 0, 64, 56, 0, 64, 3, 2)

    def sh(name, typ, flags, addr, off, size):
        return struct.pack("<IIQQQQIIQQ", name, typ, flags, addr, off, size, 0, 0, 4, 0)
    shdrs = sh(0, 0, 0, 0, 0, 0) + sh(1, 1, 6, 0x400000, text_off, len(code)) + sh(7, 3, 0, 0, shstr_off, len(shstr))
    img = bytearray(sh_off + len(shdrs))
    img[:len(ehdr)] = ehdr
    img[text_off:text_off + len(code)] = code
    img[shstr_off:shstr_off + len(shstr)] = shstr
    img[sh_off:] = shdrs
    return bytes(img)


if __name__ == "__main__":
    unittest.main()
