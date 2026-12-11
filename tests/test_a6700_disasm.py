"""Tests for the generic a6700 Capstone CLI (``tools/research/a6700_disasm.py``).

Fixtures are generated from byte constants under ``artifacts/tests/a6700_disasm/``.
The ``im.elf`` cross-check reads the existing read-only artifact and is skipped when
it is absent. No device or camera input is touched.

Run only this module:

    ./venv/bin/python -m unittest tests.test_a6700_disasm -q
"""
import contextlib
import io
import json
import struct
import unittest

from project_paths import PROJECT_ROOT
from tools.research import a6700_disasm as d

FIXTURE_DIR = PROJECT_ROOT / "artifacts" / "tests" / "a6700_disasm"

# AArch64 encodings (little-endian), checked against capstone 5 in the venv.
NOP = bytes.fromhex("1f2003d5")
RET = bytes.fromhex("c0035fd6")
BL_0x400000_TO_0x400040 = bytes.fromhex("10000094")
B_0x400008_TO_0x400000 = bytes.fromhex("feffff17")
ADRP_0x400010_TO_PAGE_0x400000 = bytes.fromhex("00000090")
ADD_X0_X0_0x40 = bytes.fromhex("00000191")

BASE_VA = 0x400000
TEXT_OFF = 0x1000


def _strtab(names):
    blob = bytearray(b"\0")
    offsets = {}
    for name in names:
        offsets[name] = len(blob)
        blob += name.encode() + b"\0"
    return bytes(blob), offsets


def _sym(name_off, info, shndx, value, size):
    return struct.pack("<IBBHQQ", name_off, info, 0, shndx, value, size)


def _sh(name, sh_type, flags, addr, off, size, link, info, align, entsize):
    return struct.pack("<IIQQQQIIQQ", name, sh_type, flags, addr, off, size,
                       link, info, align, entsize)


def _aarch64_elf() -> bytes:
    """ET_EXEC AArch64 ELF: .text at file 0x1000 / VA 0x400000, symbols main and helper."""
    code = bytearray(NOP * 0x20)
    code[0x00:0x04] = BL_0x400000_TO_0x400040
    code[0x08:0x0c] = B_0x400008_TO_0x400000
    code[0x10:0x14] = ADRP_0x400010_TO_PAGE_0x400000
    code[0x14:0x18] = ADD_X0_X0_0x40
    code[0x40:0x44] = RET

    strtab, name_at = _strtab(["main", "helper"])
    shstrtab, sh_name = _strtab([".text", ".symtab", ".strtab", ".shstrtab"])
    symtab = (b"\0" * 24
              + _sym(name_at["main"], 0x12, 1, BASE_VA, 0x20)
              + _sym(name_at["helper"], 0x12, 1, BASE_VA + 0x40, 0x10))

    symtab_off = TEXT_OFF + len(code)
    strtab_off = symtab_off + len(symtab)
    shstr_off = strtab_off + len(strtab)
    sh_off = (shstr_off + len(shstrtab) + 7) & ~7

    ehdr = struct.pack("<4sBBBBB7sHHIQQQIHHHHHH",
                       b"\x7fELF", 2, 1, 1, 0, 0, b"\0" * 7,
                       2, 183, 1, BASE_VA + 0x0, 64, sh_off, 0, 64, 56, 1, 64, 5, 4)
    phdr = struct.pack("<IIQQQQQQ", 1, 5, TEXT_OFF, BASE_VA, BASE_VA,
                       len(code), len(code), 0x1000)
    shdrs = (
        _sh(0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
        + _sh(sh_name[".text"], 1, 0x6, BASE_VA, TEXT_OFF, len(code), 0, 0, 4, 0)
        + _sh(sh_name[".symtab"], 2, 0, 0, symtab_off, len(symtab), 3, 1, 8, 24)
        + _sh(sh_name[".strtab"], 3, 0, 0, strtab_off, len(strtab), 0, 0, 1, 0)
        + _sh(sh_name[".shstrtab"], 3, 0, 0, shstr_off, len(shstrtab), 0, 0, 1, 0)
    )

    image = bytearray(sh_off + len(shdrs))
    image[0:len(ehdr)] = ehdr
    image[64:64 + len(phdr)] = phdr
    image[TEXT_OFF:TEXT_OFF + len(code)] = code
    image[symtab_off:symtab_off + len(symtab)] = symtab
    image[strtab_off:strtab_off + len(strtab)] = strtab
    image[shstr_off:shstr_off + len(shstrtab)] = shstrtab
    image[sh_off:sh_off + len(shdrs)] = shdrs
    return bytes(image)


def _aarch64_ko() -> bytes:
    """ET_REL AArch64 module: .text = bl printk; bl helper; adrp x0, .rodata+0x20; nop; helper: ret."""
    bl0 = bytes.fromhex("00000094")
    code = bl0 + bl0 + ADRP_0x400010_TO_PAGE_0x400000 + NOP + RET
    rodata = b"\0" * 0x40
    strtab, name_at = _strtab(["printk", "helper"])
    names = [".text", ".rodata", ".rela.text", ".symtab", ".strtab", ".shstrtab"]
    shstrtab, sh_name = _strtab(names)
    symtab = (b"\0" * 24
              + _sym(0, 0x03, 2, 0, 0)                          # STT_SECTION .rodata (local)
              + _sym(name_at["helper"], 0x02, 1, 0x10, 4)        # local FUNC in .text
              + _sym(name_at["printk"], 0x10, 0, 0, 0))          # GLOBAL undefined
    rela = (struct.pack("<QQq", 0x0, (3 << 32) | 283, 0)       # R_AARCH64_CALL26 printk
            + struct.pack("<QQq", 0x4, (2 << 32) | 283, 0)     # R_AARCH64_CALL26 helper
            + struct.pack("<QQq", 0x8, (1 << 32) | 275, 0x20)) # R_AARCH64_ADR_PREL_PG_HI21 .rodata+0x20
    blobs = [code, rodata, rela, symtab, strtab, shstrtab]
    offs, pos = [], 0x40
    for blob in blobs:
        pos = (pos + 7) & ~7
        offs.append(pos)
        pos += len(blob)
    sh_off = (pos + 7) & ~7
    ehdr = struct.pack("<4sBBBBB7sHHIQQQIHHHHHH", b"\x7fELF", 2, 1, 1, 0, 0, b"\0" * 7,
                       1, 183, 1, 0, 0, sh_off, 0, 64, 0, 0, 64, 7, 6)
    shdrs = (_sh(0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
             + _sh(sh_name[".text"], 1, 0x6, 0, offs[0], len(code), 0, 0, 4, 0)
             + _sh(sh_name[".rodata"], 1, 0x2, 0, offs[1], len(rodata), 0, 0, 8, 0)
             + _sh(sh_name[".rela.text"], 4, 0x40, 0, offs[2], len(rela), 4, 1, 8, 24)
             + _sh(sh_name[".symtab"], 2, 0, 0, offs[3], len(symtab), 5, 3, 8, 24)
             + _sh(sh_name[".strtab"], 3, 0, 0, offs[4], len(strtab), 0, 0, 1, 0)
             + _sh(sh_name[".shstrtab"], 3, 0, 0, offs[5], len(shstrtab), 0, 0, 1, 0))
    image = bytearray(sh_off + len(shdrs))
    image[0:len(ehdr)] = ehdr
    for off, blob in zip(offs, blobs):
        image[off:off + len(blob)] = blob
    image[sh_off:] = shdrs
    return bytes(image)


class KoRelocTests(unittest.TestCase):
    """F-129: .ko disassembly names the callees from the relocations."""

    def test_calls_print_symbol_names(self):
        FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
        ko = FIXTURE_DIR / "fixture_aarch64.ko"
        ko.write_bytes(_aarch64_ko())
        rows = d.disassemble(ko, 0, count=3)["instructions"]
        self.assertEqual(rows[0]["symbol"], "printk")
        self.assertIsNone(rows[0]["target"])
        self.assertEqual(rows[0]["reloc"]["type"], "R_AARCH64_CALL26")
        self.assertEqual((rows[1]["symbol"], rows[1]["target"]), ("helper", 0x10))
        self.assertEqual(rows[2]["reloc"], {"type": "R_AARCH64_ADR_PREL_PG_HI21", "symbol": ".rodata",
                                            "addend": 0x20})
        text = d.format_disasm(d.disassemble(ko, 0, count=3))
        self.assertIn("<printk>", text)
        self.assertIn("R_AARCH64_ADR_PREL_PG_HI21 .rodata+0x20", text)

    def test_cp_alias_fills_unset_options(self):
        import argparse
        args = argparse.Namespace(cp=False, file="cp", base=None, arch=None, space=None, vaddr=False)
        d.apply_cp_alias(args)
        self.assertTrue(args.file.endswith("cpapp-b.bin"))
        self.assertEqual((args.base, args.arch, args.space), (0x108000, "thumb", "ghidra"))
        args = argparse.Namespace(cp=True, file="x", base=0x1000, arch=None, space=None, vaddr=True)
        d.apply_cp_alias(args)
        self.assertEqual((args.base, args.arch, args.space), (0x1000, "thumb", None))

    def test_calls_only_keeps_call_rows(self):   # F-017
        rows = [{"mnemonic": m} for m in ("push", "bl", "blx", "b", "blr", "bl.w", "bx")]
        out = d.calls_only({"instructions": rows, "stop": "x"})
        self.assertEqual([r["mnemonic"] for r in out["instructions"]], ["bl", "blx", "blr", "bl.w"])
        self.assertEqual(out["filter"], "calls: 4 of 7 instructions")

    def test_region_arch_picks_a32_or_thumb(self):
        a32 = struct.pack("<4I", 0xE92D4010, 0xE3A00001, 0xE8BD8010, 0xE12FFF1E) * 64
        thumb = struct.pack("<4H", 0xB510, 0x2001, 0xBD10, 0x4770) * 128
        blob = thumb + a32
        self.assertEqual(d.region_arch(blob, 0x10)[0], "thumb")
        self.assertEqual(d.region_arch(blob, 0x400 + 0x20), ("arm", 1.0))


class _FixtureCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
        cls.elf = FIXTURE_DIR / "fixture_aarch64.elf"
        cls.elf.write_bytes(_aarch64_elf())
        cls.raw = FIXTURE_DIR / "fixture_raw.bin"
        cls.raw.write_bytes(NOP + RET)
        cls.thumb = FIXTURE_DIR / "fixture_thumb.bin"
        cls.thumb.write_bytes(bytes.fromhex("00bf") + bytes.fromhex("7047"))
        cls.junk = FIXTURE_DIR / "fixture_junk.bin"
        cls.junk.write_bytes(bytes.fromhex("ffffffff") + NOP)


class DecodeTests(_FixtureCase):
    def test_known_aarch64_encodings(self):
        result = d.disassemble(self.raw, 0x1000, base=0x1000, space="vaddr", count=2)
        self.assertEqual([(r["mnemonic"], r["op_str"]) for r in result["instructions"]],
                         [("nop", ""), ("ret", "")])
        self.assertEqual(result["instructions"][0]["bytes"], "1f 20 03 d5")
        self.assertEqual(result["stop"], "count reached")

    def test_len_range_end_is_not_budget_exhaustion(self):
        result = d.disassemble(self.raw, 0x1000, base=0x1000, space="vaddr", length=4)
        self.assertEqual(result["stop"], "end of --len range at 0x1004 (next instruction 0x1004)")
        result = d.disassemble(self.raw, 0x1000, base=0x1000, space="vaddr", length=64)
        self.assertTrue(result["stop"].startswith("read budget exhausted at 0x1008"))

    def test_known_thumb_encodings(self):
        result = d.disassemble(self.thumb, 0, base=0, space="vaddr", arch="thumb")
        self.assertEqual([r["mnemonic"] for r in result["instructions"]], ["nop", "bx"])

    def test_adrp_reports_absolute_page(self):
        row = d.disassemble(self.elf, BASE_VA + 0x10, count=1)["instructions"][0]
        self.assertEqual((row["mnemonic"], row["op_str"]), ("adrp", "x0, #0x400000"))

    def test_undecodable_bytes_fail_closed(self):
        with self.assertRaises(d.DisasmError) as ctx:
            d.disassemble(self.junk, 0, base=0, space="vaddr")
        self.assertIn("undecodable", str(ctx.exception))


class AddressTests(_FixtureCase):
    def test_vaddr_maps_to_file_offset(self):
        row = d.disassemble(self.elf, BASE_VA, count=1)["instructions"][0]
        self.assertEqual(row["file_offset"], TEXT_OFF)
        row = d.disassemble(self.elf, BASE_VA + 0x40, count=1)["instructions"][0]
        self.assertEqual(row["file_offset"], TEXT_OFF + 0x40)

    def test_file_space_reads_same_bytes(self):
        row = d.disassemble(self.elf, TEXT_OFF + 0x40, space="file", count=1)["instructions"][0]
        self.assertEqual((row["address"], row["file_offset"]), (TEXT_OFF + 0x40, TEXT_OFF + 0x40))
        self.assertEqual(row["mnemonic"], "ret")

    def test_raw_vaddr_requires_base(self):
        with self.assertRaises(d.DisasmError) as ctx:
            d.disassemble(self.raw, 0, space="vaddr")
        self.assertIn("--base", str(ctx.exception))

    def test_base_refused_for_elf(self):
        with self.assertRaises(d.DisasmError):
            d.load_binary(self.elf, base=0x1000)

    def test_misaligned_address_refused(self):
        with self.assertRaises(d.DisasmError) as ctx:
            d.disassemble(self.elf, BASE_VA + 2)
        self.assertIn("not aligned", str(ctx.exception))


class BranchTests(_FixtureCase):
    def test_bl_target_resolves_to_symbol(self):
        rows = d.disassemble(self.elf, BASE_VA, count=3)["instructions"]
        self.assertEqual(rows[0]["mnemonic"], "bl")
        self.assertEqual(rows[0]["target"], BASE_VA + 0x40)
        self.assertEqual(rows[0]["symbol"], "helper")
        self.assertIsNone(rows[1]["target"])
        self.assertEqual(rows[2]["target"], BASE_VA)
        self.assertEqual(rows[2]["symbol"], "main")

    def test_symbol_offset_is_reported(self):
        row = d.disassemble(self.elf, BASE_VA + 0x44, count=1)["instructions"][0]
        self.assertIsNone(row["target"])
        self.assertEqual(d.symbol_for(d.load_binary(self.elf), BASE_VA + 0x44), "helper+0x4")

    def test_json_is_serializable(self):
        result = d.disassemble(self.elf, BASE_VA, count=1)
        decoded = json.loads(json.dumps(result))
        self.assertEqual(decoded["instructions"][0]["symbol"], "helper")


class XrefTests(_FixtureCase):
    def test_bl_and_adrp_add_to_helper(self):
        result = d.find_xrefs(self.elf, BASE_VA + 0x40)
        self.assertEqual([(m["address"], m["kind"]) for m in result["matches"]],
                         [(BASE_VA, "call"), (BASE_VA + 0x14, "adrp+add")])
        self.assertEqual(result["matches"][1]["adrp_address"], BASE_VA + 0x10)
        self.assertFalse(result["truncated"])
        self.assertEqual(result["scanned_bytes"], 0x80)

    def test_b_to_main(self):
        result = d.find_xrefs(self.elf, BASE_VA)
        self.assertEqual([(m["address"], m["kind"]) for m in result["matches"]],
                         [(BASE_VA + 0x8, "branch")])

    def test_truncated_scan_is_reported(self):
        result = d.find_xrefs(self.elf, BASE_VA + 0x40, max_bytes=8)
        self.assertTrue(result["truncated"])
        self.assertEqual(result["scanned_bytes"], 8)
        self.assertEqual([m["address"] for m in result["matches"]], [BASE_VA])

    def test_unmapped_target_refused(self):
        with self.assertRaises(d.DisasmError) as ctx:
            d.find_xrefs(self.elf, 0x500000)
        self.assertIn("not inside a mapped region", str(ctx.exception))


class UnmappedTests(_FixtureCase):
    def test_unmapped_vaddr_error_names_file_address_reason(self):
        with self.assertRaises(d.DisasmError) as ctx:
            d.disassemble(self.elf, 0x500000)
        message = str(ctx.exception)
        self.assertIn("fixture_aarch64.elf", message)
        self.assertIn("0x500000", message)
        self.assertIn("(vaddr)", message)
        self.assertIn("not inside a mapped region", message)

    def test_header_bytes_are_not_a_vaddr(self):
        # File offset 0x100 is in the ELF headers, outside the PT_LOAD segment.
        with self.assertRaises(d.DisasmError):
            d.disassemble(self.elf, 0x100, space="vaddr")
        row = d.disassemble(self.elf, 0x100, space="file", count=1)["instructions"]
        self.assertEqual(len(row), 1)


class MainTests(_FixtureCase):
    def test_cli_error_exit_code(self):
        import contextlib
        import io
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = d.main(["disasm", str(self.elf), "--addr", "0x500000"])
        self.assertEqual(code, 2)
        self.assertIn("not inside a mapped region", err.getvalue())

    def test_cli_json_output(self):
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = d.main(["xrefs", str(self.elf), "0x400040", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())["matches"][0]["kind"], "call")

    def test_empty_xrefs_name_the_ghidra_space_mixup(self):
        # F-188: strmap/Ghidra addresses read in the default vaddr space find nothing; say why
        import contextlib
        import io
        for argv, expect in ((["xrefs", str(self.elf), "0x400020"], True),
                             (["xrefs", str(self.elf), "0x400040"], False),
                             (["xrefs", str(self.elf), "0x400020", "--space", "vaddr"], False)):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(d.main(argv), 0)
            text = out.getvalue()
            self.assertEqual("--space ghidra" in text, expect, text)
            self.assertEqual("no matches" in text, argv[2] == "0x400020", text)


class RawBlobXrefTests(unittest.TestCase):
    """Raw blobs (e.g. cpapp-b.bin) have no section table; xrefs must scan the whole file."""

    ARM_NOP = bytes.fromhex("0000a0e1")
    ARM_BL_PLUS8 = bytes.fromhex("020000eb")  # at 0x108004 -> 0x108014

    @classmethod
    def setUpClass(cls):
        FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
        cls.arm = FIXTURE_DIR / "fixture_raw_arm.bin"
        cls.arm.write_bytes(cls.ARM_NOP + cls.ARM_BL_PLUS8 + cls.ARM_NOP * 6)
        cls.empty = FIXTURE_DIR / "fixture_raw_empty.bin"
        cls.empty.write_bytes(b"")

    def test_raw_blob_xrefs_scans_and_matches(self):
        result = d.find_xrefs(self.arm, 0x108014, base=0x108000, arch="arm", space="vaddr")
        self.assertEqual(result["scanned_bytes"], 32)
        self.assertEqual([m["address"] for m in result["matches"]], [0x108004])
        self.assertEqual(result["matches"][0]["kind"], "call")

    def test_kernel_va_base_finds_bl_and_adrp_add(self):
        """F-202: a 0xffffffc0... base made Capstone's signed immediates miss every target."""
        base = 0xFFFFFFC001000000
        nop = struct.pack("<I", 0xD503201F)
        # +4: bl +0x10 (-> base+0x14)
        blob = nop + struct.pack("<I", 0x94000004) + nop * 6
        path = FIXTURE_DIR / "fixture_raw_a64_kva.bin"
        FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
        path.write_bytes(blob)
        for engine in ("fast", "capstone"):
            res = d.find_xrefs(path, base + 0x14, base=base, arch="arm64", space="vaddr", engine=engine)
            self.assertEqual([m["address"] for m in res["matches"]], [base + 4], engine)

    def test_empty_blob_fails_loudly_with_path(self):
        with self.assertRaises(d.DisasmError) as ctx:
            d.find_xrefs(self.empty, 0, base=0, arch="arm", space="vaddr")
        self.assertIn("not inside a mapped region", str(ctx.exception))
        self.assertIn("fixture_raw_empty.bin", str(ctx.exception))

    def test_cli_exit_2_on_zero_scan(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = d.main(["xrefs", str(self.empty), "0", "--base", "0", "--arch", "arm",
                         "--space", "vaddr"])
        self.assertEqual(rc, 2)
        self.assertIn("fixture_raw_empty.bin", err.getvalue())


def _w32(value: int) -> bytes:
    return struct.pack("<I", value & 0xFFFFFFFF)


def _a64_b(addr, target, link=False):
    return _w32((0x94000000 if link else 0x14000000) | (((target - addr) >> 2) & 0x3FFFFFF))


def _a64_bcond(addr, target, cond=1):
    return _w32(0x54000000 | ((((target - addr) >> 2) & 0x7FFFF) << 5) | cond)


def _a64_cbz(addr, target, nz=False, reg=3):
    return _w32((0xB5000000 if nz else 0xB4000000) | ((((target - addr) >> 2) & 0x7FFFF) << 5) | reg)


def _a64_tbz(addr, target, nz=False, reg=3):
    return _w32((0x37000000 if nz else 0x36000000) | ((((target - addr) >> 2) & 0x3FFF) << 5) | reg)


def _a64_adrp(addr, target, reg):
    pages = ((target & ~0xFFF) - (addr & ~0xFFF)) >> 12
    return _w32(0x90000000 | ((pages & 3) << 29) | (((pages >> 2) & 0x7FFFF) << 5) | reg)


def _a64_add(rd, rn, imm, shift12=False, wide=True):
    return _w32((0x91000000 if wide else 0x11000000) | (int(shift12) << 22) | (imm << 10)
                | (rn << 5) | rd)


def _a32_b(addr, target, link=True, cond=0xE, h=0):
    return _w32((cond << 28) | (0xA000000 | (int(link) << 24 if cond != 0xF else h << 24))
                | ((((target - addr - 8) >> 2) & 0xFFFFFF)))


def _t16(*halves):
    return b"".join(struct.pack("<H", h) for h in halves)


def _t_bl(addr, target, kind="bl"):
    """Thumb-2 BL / BLX (immediate) / B.W (T4) at ``addr`` reaching ``target``."""
    pc = addr + 4
    off = target - ((pc & ~3) if kind == "blx" else pc)
    s, i1, i2 = (off >> 24) & 1, (off >> 23) & 1, (off >> 22) & 1
    j1, j2 = 1 ^ i1 ^ s, 1 ^ i2 ^ s
    low = ((off >> 2) & 0x3FF) << 1 if kind == "blx" else (off >> 1) & 0x7FF
    base = {"bl": 0xD000, "blx": 0xC000, "bw": 0x9000}[kind]
    return _t16(0xF000 | (s << 10) | ((off >> 12) & 0x3FF), base | (j1 << 13) | (j2 << 11) | low)


def _t_bcond_w(addr, target, cond=1):
    off = target - (addr + 4)
    s, j2, j1 = (off >> 20) & 1, (off >> 19) & 1, (off >> 18) & 1
    return _t16(0xF000 | (s << 10) | (cond << 6) | ((off >> 12) & 0x3F),
                0x8000 | (j1 << 13) | (j2 << 11) | ((off >> 1) & 0x7FF))


def _t_b16(addr, target):
    return _t16(0xE000 | (((target - addr - 4) >> 1) & 0x7FF))


def _t_bcond16(addr, target, cond=1):
    return _t16(0xD000 | (cond << 8) | (((target - addr - 4) >> 1) & 0xFF))


def _t_cbz(addr, target, nz=False, reg=2):
    off = target - addr - 4
    return _t16(0xB100 | (int(nz) << 11) | (((off >> 6) & 1) << 9) | (((off >> 1) & 0x1F) << 3) | reg)


class FastEngineTests(unittest.TestCase):
    """The fast xrefs engine must return exactly what the Capstone sweep returns."""

    BASE = 0x10000

    @classmethod
    def setUpClass(cls):
        FIXTURE_DIR.mkdir(parents=True, exist_ok=True)

    def _blob(self, name, data):
        path = FIXTURE_DIR / name
        path.write_bytes(data)
        return path

    def _both(self, path, target, arch, **kwargs):
        kwargs.setdefault("max_bytes", d.DEFAULT_MAX_BYTES)  # the engines' defaults differ
        args = dict(base=self.BASE, arch=arch, space="vaddr", **kwargs)
        fast = d.find_xrefs(path, target, engine="fast", **args)
        slow = d.find_xrefs(path, target, engine="capstone", **args)
        self.assertEqual(fast, slow)
        return fast

    def test_arm64_branch_forms_and_adrp_add(self):
        target = self.BASE + 0xF0
        nop = NOP
        code = bytearray(nop * 64)
        place = {}
        place[0x00] = _a64_b(self.BASE, target)
        place[0x04] = _a64_b(self.BASE + 4, target, link=True)
        place[0x08] = _a64_bcond(self.BASE + 8, target)
        place[0x0C] = _a64_cbz(self.BASE + 0xC, target)
        place[0x10] = _a64_cbz(self.BASE + 0x10, target, nz=True)
        place[0x14] = _a64_tbz(self.BASE + 0x14, target)
        place[0x18] = _a64_tbz(self.BASE + 0x18, target, nz=True)
        place[0x20] = _a64_adrp(self.BASE + 0x20, target, 5) + nop * 2 + _a64_add(0, 5, target & 0xFFF)
        # misses: shifted ADD, 32-bit ADD, ADD beyond the window, register re-targeted by a
        # newer ADRP, ADD with a different immediate, branch to a neighbour
        place[0x40] = _a64_adrp(self.BASE + 0x40, target, 6) + _a64_add(0, 6, target & 0xFFF, shift12=True)
        place[0x50] = _a64_adrp(self.BASE + 0x50, target, 7) + _a64_add(0, 7, target & 0xFFF, wide=False)
        place[0x60] = _a64_adrp(self.BASE + 0x60, target, 8) + nop * 9 + _a64_add(0, 8, target & 0xFFF)
        place[0x90] = (_a64_adrp(self.BASE + 0x90, target, 9)
                       + _a64_adrp(self.BASE + 0x94, target + 0x1000, 9)
                       + _a64_add(0, 9, target & 0xFFF))
        place[0xB0] = _a64_adrp(self.BASE + 0xB0, target, 10) + _a64_add(0, 10, (target & 0xFFF) + 4)
        place[0xC0] = _a64_b(self.BASE + 0xC0, target + 4)
        for off, blob in place.items():
            code[off:off + len(blob)] = blob
        path = self._blob("fast_arm64.bin", bytes(code))
        result = self._both(path, target, "arm64")
        self.assertEqual([(m["address"] - self.BASE, m["kind"]) for m in result["matches"]], [
            (0x00, "branch"), (0x04, "call"), (0x08, "branch"), (0x0C, "branch"),
            (0x10, "branch"), (0x14, "branch"), (0x18, "branch"), (0x2C, "adrp+add")])
        self.assertEqual(result["matches"][-1]["adrp_address"], self.BASE + 0x20)

    def test_a32_b_bl_blx(self):
        target = self.BASE + 0x30
        code = bytearray(bytes.fromhex("0000a0e1") * 16)
        for off, blob in {
            0x00: _a32_b(self.BASE, target, link=True),
            0x04: _a32_b(self.BASE + 4, target, link=False, cond=0x1),
            0x08: _a32_b(self.BASE + 8, target, cond=0xF, h=0),
            0x0C: _a32_b(self.BASE + 12, target + 2, cond=0xF, h=1),
            0x10: _a32_b(self.BASE + 0x10, target + 4),
        }.items():
            code[off:off + 4] = blob
        path = self._blob("fast_a32.bin", bytes(code))
        result = self._both(path, target, "arm")
        self.assertEqual([m["address"] - self.BASE for m in result["matches"]], [0x0, 0x4, 0x8])

    def test_thumb_branch_forms_both_alignments(self):
        target = self.BASE + 0xC0
        for lead in (0, 2):  # the branch pair starts on either halfword parity
            code = bytearray(_t16(0xBF00) * 128)
            base = self.BASE + lead
            places = {
                0x10: _t_bl(base + 0x10, target),
                0x20: _t_bl(base + 0x20, target, "blx"),
                0x30: _t_bl(base + 0x30, target, "bw"),
                0x40: _t_bcond_w(base + 0x40, target),
                0x50: _t_bl(base + 0x50, target + 2),  # neighbour: must not match
            }
            for off, blob in places.items():
                code[lead + off:lead + off + len(blob)] = blob
            path = self._blob(f"fast_thumb_{lead}.bin", bytes(code))
            result = self._both(path, target, "thumb")
            self.assertEqual([m["address"] - base for m in result["matches"]],
                             [0x10, 0x20, 0x30, 0x40], lead)
            self.assertEqual(result["matches"][0]["kind"], "call")

    def test_thumb_short_branches_reach_target(self):
        base = self.BASE
        for builder, kind in ((_t_b16, "branch"), (_t_bcond16, "branch"), (_t_cbz, "branch")):
            code = bytearray(_t16(0xBF00) * 64)
            target = base + 0x30
            blob = builder(base + 0x10, target)
            code[0x10:0x10 + len(blob)] = blob
            path = self._blob("fast_thumb16.bin", bytes(code))
            result = self._both(path, target, "thumb")
            self.assertEqual([(m["address"] - base, m["kind"]) for m in result["matches"]],
                             [(0x10, kind)], builder.__name__)

    def test_random_data_engines_agree(self):
        """Branches planted in noise that desynchronises the Thumb sweep: engines must agree."""
        import random

        rng = random.Random(0x6700)
        target = self.BASE + 0x8000
        for arch, step, makers in (
            ("thumb", 2, (lambda a: _t_bl(a, target), lambda a: _t_bl(a, target, "blx"),
                          lambda a: _t_bl(a, target, "bw"), lambda a: _t_bcond_w(a, target),
                          lambda a: _t_b16(a, target), lambda a: _t_bcond16(a, target))),
            ("arm64", 4, (lambda a: _a64_b(a, target), lambda a: _a64_b(a, target, True),
                          lambda a: _a64_bcond(a, target), lambda a: _a64_cbz(a, target),
                          lambda a: _a64_tbz(a, target),
                          lambda a: _a64_adrp(a, target, 4) + _a64_add(1, 4, target & 0xFFF))),
            ("arm", 4, (lambda a: _a32_b(a, target), lambda a: _a32_b(a, target, cond=0xF),
                        lambda a: _a32_b(a, target, False, 0x1))),
        ):
            data = bytearray(rng.randbytes(0x10000))
            planted = 0
            for _ in range(160):
                addr = self.BASE + rng.randrange(0, 0xE000 // step) * step
                blob = makers[rng.randrange(len(makers))](addr)
                data[addr - self.BASE:addr - self.BASE + len(blob)] = blob
                planted += 1
            path = self._blob(f"fast_random_{arch}.bin", bytes(data))
            result = self._both(path, target, arch)
            self.assertGreater(len(result["matches"]), 20, arch)

    def test_max_bytes_truncates_both_engines(self):
        code = bytearray(_t16(0xBF00) * 64)
        code[0x10:0x14] = _t_bl(self.BASE + 0x10, self.BASE + 0x60)
        code[0x50:0x54] = _t_bl(self.BASE + 0x50, self.BASE + 0x60)
        path = self._blob("fast_thumb_trunc.bin", bytes(code))
        result = self._both(path, self.BASE + 0x60, "thumb", max_bytes=0x40)
        self.assertTrue(result["truncated"])
        self.assertEqual(result["scanned_bytes"], 0x40)
        self.assertEqual([m["address"] - self.BASE for m in result["matches"]], [0x10])

    def test_default_scan_limit_per_engine(self):
        code = bytes.fromhex("1f2003d5") * 8
        path = self._blob("fast_default.bin", code)
        fast = d.find_xrefs(path, self.BASE, base=self.BASE, arch="arm64", space="vaddr")
        slow = d.find_xrefs(path, self.BASE, base=self.BASE, arch="arm64", space="vaddr",
                            engine="capstone")
        self.assertIsNone(fast["max_bytes"])
        self.assertEqual(slow["max_bytes"], d.DEFAULT_MAX_BYTES)

    def test_unknown_engine_and_cli_flag(self):
        path = self._blob("fast_default.bin", bytes.fromhex("1f2003d5") * 8)
        with self.assertRaises(d.DisasmError):
            d.find_xrefs(path, self.BASE, base=self.BASE, arch="arm64", space="vaddr",
                         engine="nope")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = d.main(["xrefs", str(path), hex(self.BASE), "--base", hex(self.BASE),
                         "--arch", "arm64", "--space", "vaddr", "--engine", "capstone"])
        self.assertEqual(rc, 0)
        self.assertIn("fast_default.bin", out.getvalue())


if __name__ == "__main__":
    unittest.main()


class FieldScanTests(_FixtureCase):
    """F-156 (VA read as a file offset) and F-158 (scan-offset, strings-at)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # ldr.w r0,[r1,#0x11c]; ldr.w r0,[pc,#0x11c] (literal, skipped); str.w r2,[r3,#0x11c]; nop
        cls.fields = FIXTURE_DIR / "fixture_fields.bin"
        cls.fields.write_bytes(bytes.fromhex("d1f81c01") + bytes.fromhex("dff81c01")
                               + bytes.fromhex("c3f81c21") + bytes.fromhex("00bf") + b"hi\0")

    def test_scan_offset_finds_loads_and_stores_not_literals(self):
        result = d.scan_offset(self.fields, 0x11C, arch="thumb", base=0x108000, space="vaddr")
        self.assertEqual([(h["address"], h["mnemonic"]) for h in result["hits"]],
                         [(0x108000, "ldr.w"), (0x108008, "str.w")])
        self.assertEqual(result["pc_relative_skipped"], 1)

    def test_strings_at(self):
        result = d.strings_at(self.fields, [0x108000 + 14], base=0x108000, space="vaddr", words=1)
        self.assertEqual(result["rows"][0]["string"], "hi")
        self.assertTrue(result["rows"][0]["terminated"])

    def test_va_outside_raw_file_is_refused_before_decoding(self):
        with self.assertRaises(d.DisasmError) as ctx:
            d.disassemble(self.raw, 0x108000, base=0x108000)
        self.assertIn("outside the file", str(ctx.exception))
        self.assertIn("--cp", str(ctx.exception))

    def test_va_inside_file_warns_with_file_offset(self):
        result = d.disassemble(self.raw, 4, base=0, count=1)   # addr >= base: looks like a VA
        self.assertIn("FILE OFFSET", result["warnings"][0])
        quiet = d.disassemble(self.raw, 4, base=0x1000, count=1)
        self.assertNotIn("warnings", quiet)
        explicit = d.disassemble(self.raw, 4, base=0, space="file", count=1)
        self.assertNotIn("warnings", explicit)


class PltStubTests(unittest.TestCase):
    def test_adrp_ldr_br_stub_maps_to_rela_plt_name(self):
        import struct
        from tools.research import a6700_disasm as dis
        plt_va, got_slot = 0x2370, 0x13ff8
        page_delta = ((got_slot & ~0xFFF) - (plt_va & ~0xFFF)) >> 12
        adrp = 0x90000010 | ((page_delta & 3) << 29) | (((page_delta >> 2) & 0x7FFFF) << 5)
        ldr = 0xF9400211 | (((got_slot & 0xFFF) // 8) << 10)
        add = 0x91000210 | ((got_slot & 0xFFF) << 10)
        stub = struct.pack("<4I", adrp, ldr, add, 0xD61F0220)
        nop = struct.pack("<I", 0xD503201F)
        self.assertEqual(dis.a64_plt_stubs(nop * 4 + stub, plt_va - 16, {got_slot: "uipc_send"}),
                         {plt_va: "uipc_send"})
        self.assertEqual(dis.a64_plt_stubs(stub, plt_va, {}), {})


class ResyncAndCpModeTests(unittest.TestCase):
    """F-164, F-165, F-166: --resync keeps a listing going past data; strings-at --addrs; data-block warning."""

    @classmethod
    def setUpClass(cls):
        FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
        # A32: mov r0,#1 ; <word no A32 decoder accepts> ; mov r0,#2 ; bx lr
        cls.mixed = FIXTURE_DIR / "fixture_resync_arm.bin"
        cls.mixed.write_bytes(struct.pack("<4I", 0xE3A00001, 0xF7F0A000, 0xE3A00002, 0xE12FFF1E) + b"ab\0\0")

    def test_default_sweep_stops_at_data(self):
        res = d.disassemble(self.mixed, 0, arch="arm", count=8, base=0, space="file")
        self.assertEqual(len(res["instructions"]), 1)
        self.assertIn("undecodable", res["stop"])
        self.assertNotIn("data_rows", res)

    def test_resync_shows_data_rows_and_goes_on(self):
        res = d.disassemble(self.mixed, 0, arch="arm", length=16, base=0, space="file", resync=True)
        self.assertEqual([r["mnemonic"] for r in res["instructions"]], ["mov", ".data", "mov", "bx"])
        self.assertEqual(res["instructions"][1]["op_str"], "0xf7f0a000")
        self.assertEqual(res["data_rows"], 1)
        self.assertIn("resync: 1 undecodable unit", d.format_disasm(res))

    def test_no_instruction_error_names_the_other_mode(self):
        blob = FIXTURE_DIR / "fixture_resync_data.bin"
        blob.write_bytes(struct.pack("<4I", 0xF7F0A000, 0xF7F0A000, 0xF7F0A000, 0xF7F0A000))
        with self.assertRaises(d.DisasmError) as ctx:
            d.disassemble(blob, 0, arch="arm", count=2, base=0, space="file", resync=True)
        self.assertIn("--arch thumb", str(ctx.exception))

    def test_strings_at_accepts_addrs_option(self):
        fields = FIXTURE_DIR / "fixture_strings_opt.bin"
        fields.write_bytes(b"hi\0\0" + b"yo\0\0")
        for argv in (["strings-at", str(fields), "0", "4"], ["strings-at", str(fields), "--addrs", "0", "4"],
                     ["strings-at", str(fields), "0", "--addr", "4"]):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(d.main(argv), 0)
            self.assertIn("'hi'", out.getvalue())
            self.assertIn("'yo'", out.getvalue())
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            d.main(["strings-at", str(fields)])

    def test_block_coverage_scores_data_low(self):
        thumb = struct.pack("<4H", 0xB510, 0x2001, 0xBD10, 0x4770) * 128
        junk = struct.pack("<I", 0xB004FAD8) * 256
        self.assertGreaterEqual(d.block_coverage(thumb, 0, "thumb"), d.DATA_COVERAGE)
        self.assertLess(d.block_coverage(junk, 0, "thumb"), d.DATA_COVERAGE)
