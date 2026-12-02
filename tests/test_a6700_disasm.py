"""Tests for the generic a6700 Capstone CLI (``tools/research/a6700_disasm.py``).

Fixtures are generated from byte constants under ``artifacts/tests/a6700_disasm/``.
The ``im.elf`` cross-check reads the existing read-only artifact and is skipped when
it is absent. No device or camera input is touched.

Run only this module:

    ./venv/bin/python -m unittest tests.test_a6700_disasm -q
"""
import json
import struct
import unittest

from project_paths import PROJECT_ROOT
from tools.research import a6700_disasm as d

FIXTURE_DIR = PROJECT_ROOT / "artifacts" / "tests" / "a6700_disasm"
IM_ELF = PROJECT_ROOT / "artifacts" / "a6700-boot" / "analysis" / "usr_full" / "bin" / "im.elf"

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

    def test_empty_blob_fails_loudly_with_path(self):
        with self.assertRaises(d.DisasmError) as ctx:
            d.find_xrefs(self.empty, 0, base=0, arch="arm", space="vaddr")
        self.assertIn("not inside a mapped region", str(ctx.exception))
        self.assertIn("fixture_raw_empty.bin", str(ctx.exception))

    def test_cli_exit_2_on_zero_scan(self):
        rc = d.main(["xrefs", str(self.empty), "0", "--base", "0", "--arch", "arm",
                     "--space", "vaddr"])
        self.assertEqual(rc, 2)


@unittest.skipUnless(IM_ELF.is_file(), "im.elf artifact not present")
class ImElfCrossCheckTests(unittest.TestCase):
    def test_vaddr_and_ghidra_agree_on_im_elf(self):
        by_va = d.disassemble(IM_ELF, 0x402490, count=2)
        by_ghidra = d.disassemble(IM_ELF, 0x402490, count=2, space="ghidra")
        self.assertEqual(by_va["instructions"][0]["file_offset"], 0x2490)
        self.assertEqual(by_ghidra["instructions"][0]["file_offset"], 0x2490)
        self.assertEqual([r["mnemonic"] for r in by_va["instructions"]],
                         [r["mnemonic"] for r in by_ghidra["instructions"]])


if __name__ == "__main__":
    unittest.main()
