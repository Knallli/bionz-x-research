"""Hermetic tests for tools.research.a6700_refs on a constructed Thumb-2 blob.

The native indexer is compared byte-for-byte with the pure-Python builder when it is built
(``cargo build --release --manifest-path tools/native/a6700-index/Cargo.toml``); otherwise
that test is skipped and every query test runs on the Python index.
"""
from __future__ import annotations

import io
import json
import struct
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock
from pathlib import Path

from tools.research import a6700_refs as refs

BASE = 0x108000
SIZE = 0x1000
FN_A, FN_B, FN_C, FN_D = 0x000, 0x040, 0x100, 0x140
FN_E, FN_F = 0x200, 0x240      # BL pattern in a literal pool; BL pattern straddling a boundary
POOL = 0x180
TINFO, NAME, VTGROUP = 0x400, 0x420, 0x500
VT = VTGROUP + 8                # address point (first slot)
FN_G, FN_H, FN_I = 0x280, 0x2C0, 0x300   # TBB switch; string references; MMIO accessor
STR1, STR2, STR3, H_POOL = 0x600, 0x610, 0x620, 0x2F0
MMIO = 0xF5410000


def _bl(src: int, dst: int, link: bool = True) -> bytes:
    off = dst - (src + 4)
    s = 1 if off < 0 else 0
    imm = off & 0x1FFFFFF
    i1, i2 = (imm >> 23) & 1, (imm >> 22) & 1
    j1, j2 = (i1 ^ 1) ^ s, (i2 ^ 1) ^ s
    h1 = 0xF000 | (s << 10) | ((imm >> 12) & 0x3FF)
    h2 = (0xD000 if link else 0x9000) | (j1 << 13) | (j2 << 11) | ((imm >> 1) & 0x7FF)
    return struct.pack("<HH", h1, h2)


def _mov16(top: bool, rd: int, imm: int) -> bytes:
    h1 = (0xF2C0 if top else 0xF240) | (((imm >> 11) & 1) << 10) | ((imm >> 12) & 0xF)
    h2 = (((imm >> 8) & 7) << 12) | (rd << 8) | (imm & 0xFF)
    return struct.pack("<HH", h1, h2)


def make_blob() -> bytes:
    b = bytearray(SIZE)

    def put(off: int, data: bytes) -> None:
        b[off:off + len(data)] = data

    hw = lambda *v: struct.pack(f"<{len(v)}H", *v)  # noqa: E731
    # A: push {r4,lr}; nop; bl C; pop {r4,pc}
    put(FN_A, hw(0xB510, 0xBF00) + _bl(BASE + FN_A + 4, BASE + FN_C) + hw(0xBD10))
    # B: push {r7,lr}; b.w C (tail)
    put(FN_B, hw(0xB580) + _bl(BASE + FN_B + 2, BASE + FN_C, link=False))
    # C: push {r4,lr}; movw r0,#0x1234 (32-bit, so C+6 is mid-instruction); pop {r4,pc}
    put(FN_C, hw(0xB510) + _mov16(False, 0, 0x1234) + hw(0xBD10))
    # D: push {r4,lr}; movw/movt r3 = vtable group; ldr r0,[pc,#lit] (= C|1);
    #    ldr r1,[r0]; ldr r2,[r1,#8]; blx r2; pop {r4,pc}
    grp = BASE + VTGROUP
    code = hw(0xB510) + _mov16(False, 3, grp & 0xFFFF) + _mov16(True, 3, grp >> 16)
    ldr_at = FN_D + len(code)
    lit_imm = (POOL - ((ldr_at + 4) & ~3)) // 4
    code += hw(0x4800 | lit_imm, 0x6801, 0x688A, 0x4790, 0xBD10)
    put(FN_D, code)
    put(POOL, struct.pack("<I", BASE + FN_C + 1))
    # RTTI: typeinfo {vptr, name}; name string; vtable group {offset_to_top, typeinfo, slots}
    put(TINFO, struct.pack("<II", 0, BASE + NAME))
    put(NAME, b"N3Foo3BarE\x00")
    put(VTGROUP, struct.pack("<5I", 0, BASE + TINFO, BASE + FN_A + 1, BASE + FN_C + 1,
                             BASE + FN_B + 1))
    # E: push {r4,lr}; ldr r0,[pc,#4]; pop {r4,pc}; nop; pool word that is a BL pattern to C
    put(FN_E, hw(0xB510, 0x4801, 0xBD10, 0xBF00) + _bl(BASE + FN_E + 8, BASE + FN_C))
    # F: push {r4,lr}; 32-bit `bl` F7FF:p1; p2:nop (32-bit); pop {r4,pc}, where p1:p2 at F+4
    #    is a BL pattern to C that starts in the middle of the first instruction
    p1p2 = _bl(BASE + FN_F + 4, BASE + FN_C)
    put(FN_F, hw(0xB510, 0xF7FF) + p1p2 + hw(0xBF00, 0xBD10))
    # G: push {r4,lr}; cmp r0,#2; bhi G+0x12; tbb [pc,r0]; table {2,3,2}+pad at G+0xA;
    #    G+0xE: nop; G+0x10: movs r0,#1; G+0x12: pop {r4,pc}
    put(FN_G, hw(0xB510, 0x2802, 0xD805, 0xE8DF, 0xF000) + bytes([2, 3, 2, 0])
        + hw(0xBF00, 0x2001, 0xBD10))
    # H: push {r4,lr}; adr r0,STR1; ldr r1,[pc,#lit] (= STR2); movw/movt r2 = STR3; pop {r4,pc}
    adr_imm = (STR1 - ((FN_H + 2 + 4) & ~3)) // 4
    lit_imm = (H_POOL - ((FN_H + 4 + 4) & ~3)) // 4
    s3 = BASE + STR3
    put(FN_H, hw(0xB510, 0xA000 | adr_imm, 0x4900 | lit_imm) + _mov16(False, 2, s3 & 0xFFFF)
        + _mov16(True, 2, s3 >> 16) + hw(0xBD10))
    put(H_POOL, struct.pack("<I", BASE + STR2))
    put(STR1, b"hello\x00")
    put(STR2, b"world\x00")
    put(STR3, b"third one\x00")
    # I: push {r4,lr}; movw/movt r3 = MMIO; ldr r0,[r3,#4]; str r0,[r3,#8]; adds r3,#0x10;
    #    str r0,[r3,#4]; pop {r4,pc}
    put(FN_I, hw(0xB510) + _mov16(False, 3, MMIO & 0xFFFF) + _mov16(True, 3, MMIO >> 16)
        + hw(0x6858, 0x6098, 0x3310, 0x6058, 0xBD10))
    return bytes(b)


class RefsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.data = make_blob()
        cls.image = cls.dir / "blob.bin"
        cls.image.write_bytes(cls.data)
        cls.blob = refs.build_index_python(cls.data, BASE)
        cls.ix = refs.Index(cls.blob, cls.data)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def test_native_matches_python(self) -> None:
        binary = refs.native_binary()
        if binary is None:
            self.skipTest("native indexer not built")
        out = self.dir / "native.idx"
        refs.build_index_native(self.image, BASE, out, binary)
        self.assertEqual(out.read_bytes(), self.blob)

    def test_who_lists_every_reference_kind(self) -> None:
        res = refs.cmd_who(self.ix, BASE + FN_C + 1)
        self.assertEqual(res["function"]["entry"], BASE + FN_C)
        r = res["refs"]
        calls = {(c["kind"], c["function"]) for c in r["calls"]}
        self.assertEqual(calls, {("bl", BASE + FN_A), ("b.w", BASE + FN_B)})
        self.assertEqual([(x["function"], x["literal"]) for x in r["ldr_literal"]],
                         [(BASE + FN_D, BASE + POOL)])
        slots = [w["vtable"] for w in r["words"] if "vtable" in w]
        self.assertEqual(len(slots), 1)
        self.assertEqual((slots[0]["base"], slots[0]["slot"], slots[0]["class"]),
                         (BASE + VT, 1, "Foo::Bar"))
        self.assertEqual(len(r["words"]), 2)   # pool word and vtable slot

    def test_switch_tbb_table_base_is_instruction_plus_4(self) -> None:
        res = refs.cmd_switch(self.ix, BASE + FN_G + 6)
        (t,) = res["tables"]
        self.assertEqual((t["kind"], t["table"], t["count"], t["default"]),
                         ("tbb", BASE + FN_G + 0xA, 3, BASE + FN_G + 0x12))
        self.assertEqual([c["target"] for c in t["cases"]],
                         [BASE + FN_G + 0xE, BASE + FN_G + 0x10, BASE + FN_G + 0xE])
        # an address inside the function lists its tables too
        self.assertEqual(refs.cmd_switch(self.ix, BASE + FN_G)["tables"][0]["insn"],
                         BASE + FN_G + 6)
        self.assertIn("cases 0x0, 0x2", refs.format_result("switch", res))

    def test_switch_cases_are_index_edges(self) -> None:
        r = self.ix.refs(BASE + FN_G + 0x10)
        self.assertEqual([(c["kind"], c["site"]) for c in r["calls"]],
                         [("tbb-case", BASE + FN_G + 6)])
        # case targets are not function-entry candidates
        self.assertEqual(self.ix.entry_flags(BASE + FN_G + 0x10), 0)

    def test_strings_of_function(self) -> None:
        res = refs.cmd_strings(self.ix, BASE + FN_H + 4)
        got = [(x["kind"], x["string"]) for x in res["strings"]]
        self.assertEqual(got, [("adr", "hello"), ("ldr-literal", "world"),
                               ("movw/movt", "third one")])

    def test_check_boundaries(self) -> None:
        rows = refs.cmd_check(self.ix, [BASE + FN_C + 1, BASE + FN_C + 2, BASE + FN_C + 4,
                                        BASE + FN_G + 0xA, 0x1000])["checks"]
        self.assertEqual([r["status"] for r in rows],
                         ["function-entry", "instruction-start", "mid-instruction",
                          "in-data", "outside-image"])
        self.assertTrue(rows[0]["thumb_bit"])
        self.assertEqual(rows[2]["boundary"]["insn"], BASE + FN_C + 2)

    def test_mmio_offsets_through_a_base(self) -> None:
        res = refs.cmd_mmio(self.ix, MMIO)
        self.assertFalse(res["table"])
        got = {o["offset"]: (len(o["reads"]), len(o["writes"])) for o in res["offsets"]}
        self.assertEqual(got, {4: (1, 0), 8: (0, 1), 0x14: (0, 1)})

    def test_mid_instruction_snaps_and_warns(self) -> None:
        res = refs.cmd_who(self.ix, BASE + FN_C + 4)
        self.assertEqual(res["function"]["entry"], BASE + FN_C)
        self.assertEqual(res["boundary"]["status"], "mid-instruction")
        self.assertEqual(res["boundary"]["insn"], BASE + FN_C + 2)
        self.assertIn("WARNING", refs.format_result("who", res))

    def test_vtable_and_constructor(self) -> None:
        res = refs.cmd_vtable(self.ix, BASE + VT + 4)
        vt = res["vtable"]
        self.assertEqual((vt["base"], vt["count"], vt["rtti"], vt["class"]),
                         (BASE + VT, 3, "N3Foo3BarE", "Foo::Bar"))
        self.assertEqual([s["target"] for s in res["slots"]],
                         [BASE + FN_A, BASE + FN_C, BASE + FN_B])
        mv = res["materialized_by"]["movw_movt"]
        self.assertEqual([(m["value"], m["function"], m["rd"]) for m in mv],
                         [(BASE + VTGROUP, BASE + FN_D, 3)])

    def test_vcalls_pattern(self) -> None:
        self.assertEqual(refs.cmd_vcalls(self.ix, 0x4, None, False)["sites"], [])
        res = refs.cmd_vcalls(self.ix, 0x8, "Bar", True)
        (site,) = res["sites"]
        self.assertEqual((site["function"], site["obj_reg"], site["vptr_reg"], site["fn_reg"]),
                         (BASE + FN_D, 0, 1, 2))
        self.assertEqual(res["classes"][0]["impl"], BASE + FN_B)

    def test_tree(self) -> None:
        res = refs.cmd_tree(self.ix, BASE + FN_C, 2)
        kinds = sorted(c["kind"] for c in res["tree"]["callers"])
        self.assertEqual(kinds, ["b.w", "bl", "ldr-literal", "vtable", "word"])
        bl = next(c for c in res["tree"]["callers"] if c["kind"] == "bl")
        # A is itself only referenced by the vtable slot 0
        self.assertEqual([c["kind"] for c in bl["node"]["callers"]], ["vtable"])

    def test_misdecoded_bl_patterns_are_not_callers(self) -> None:
        e = self.ix.t["EDGE"]
        conf = {src: c for dst, src, _k, c in (e.row(i) for i in range(e.rows))
                if dst == BASE + FN_C}
        self.assertEqual(conf[BASE + FN_F + 4], refs.CONF_MID)
        self.assertEqual(conf[BASE + FN_E + 8], refs.CONF_DATA)
        self.assertEqual(conf[BASE + FN_A + 4], refs.CONF_DECODED)
        r = refs.cmd_who(self.ix, BASE + FN_C)["refs"]
        self.assertEqual({c["site"] for c in r["calls"]}, {BASE + FN_A + 4, BASE + FN_B + 2})
        self.assertEqual(r["hidden"]["calls"], 2)
        every = refs.cmd_who(self.ix, BASE + FN_C, all_conf=True)["refs"]["calls"]
        self.assertEqual(len(every), 4)
        # a mid-instruction site never creates an entry candidate for snapping
        self.assertIn((BASE + FN_E + 8, BASE + FN_E + 12, refs.DATA_POOL),
                      [self.ix.t["DATA"].row(i) for i in range(self.ix.t["DATA"].rows)])

    def test_outside_image(self) -> None:
        res = refs.cmd_who(self.ix, 0x01A79BE0)
        self.assertIn("outside_image", res)
        self.assertIn("deref", refs.format_result("who", res))

    def test_json_after_subcommand(self) -> None:
        for argv in (["--json", "who", hex(BASE + FN_C)], ["who", hex(BASE + FN_C), "--json"]):
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(refs.main(["--image", str(self.image), "--base", hex(BASE),
                                            "--engine", "python", "--cache-dir",
                                            str(self.dir / "cache")] + argv), 0)
            self.assertEqual(len(json.loads(buf.getvalue())["refs"]["calls"]), 2)

    def test_vcalls_object_source(self) -> None:
        (site,) = refs.cmd_vcalls(self.ix, 0x8, None, False)["sites"]
        self.assertEqual(site["obj_source"], f"0x{BASE + FN_C + 1:X}")
        self.assertEqual(site["obj_kind"], "global")
        res = refs.cmd_vcalls(self.ix, 0x8, None, False, in_function=BASE + FN_A)
        self.assertEqual(res["sites"], [])
        self.assertIn("arg1", site)                                    # F-037
        if site["arg1"].startswith("0x"):
            self.assertEqual(len(refs.cmd_vcalls(self.ix, 0x8, None, False,
                                                 arg1=int(site["arg1"], 16))["sites"]), 1)
        self.assertEqual(refs.cmd_vcalls(self.ix, 0x8, None, False, arg1=0x7777)["sites"], [])

    def test_demangle(self) -> None:
        self.assertEqual(refs.demangle("N3VDF25DevCmdSetLineOutSequencerE"),
                         "VDF::DevCmdSetLineOutSequencer")
        self.assertEqual(refs.demangle("7Example"), "Example")
        self.assertEqual(refs.demangle("St9exception"), "St9exception")

    def test_cli_json_with_python_engine(self) -> None:
        buf = io.StringIO()
        argv = ["--image", str(self.image), "--base", hex(BASE), "--engine", "python",
                "--cache-dir", str(self.dir / "cache"), "--json", "who", hex(BASE + FN_C)]
        with redirect_stdout(buf):
            self.assertEqual(refs.main(argv), 0)
        res = json.loads(buf.getvalue())
        self.assertEqual(res["index_build"]["engine"], "python")
        self.assertEqual(len(res["refs"]["calls"]), 2)

    def test_stale_cache_is_rebuilt_with_notice(self) -> None:
        cache = self.dir / "stale-cache"
        path = refs.index_path(self.image, BASE, cache)
        path.write_bytes(b"A6IDX001" + self.blob[8:])
        err = io.StringIO()
        with redirect_stderr(err):
            got, info = refs.ensure_index(self.image, BASE, "python", cache_dir=cache)
        self.assertTrue(info["built"])
        self.assertIn("magic", info["stale"])
        self.assertIn("rebuilding", err.getvalue())
        self.assertEqual(got.read_bytes(), self.blob)

    def test_stale_native_binary_falls_back_to_python(self) -> None:
        cache = self.dir / "native-stale"

        def old_writer(image, base, out, binary=None):
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"A6IDX001" + self.blob[8:])

        err = io.StringIO()
        with mock.patch.object(refs, "native_binary", return_value=Path("x")), \
                mock.patch.object(refs, "build_index_native", old_writer), \
                redirect_stderr(err):
            got, info = refs.ensure_index(self.image, BASE, "auto", cache_dir=cache)
        self.assertEqual(info["engine"], "python")
        self.assertIn("falling back", err.getvalue())
        self.assertEqual(got.read_bytes(), self.blob)
        with mock.patch.object(refs, "build_index_native", old_writer), \
                redirect_stderr(io.StringIO()):
            with self.assertRaises(refs.RefsError):
                refs.ensure_index(self.image, BASE, "native", rebuild=True, cache_dir=cache)


# Field-access fixture (F-027): one function with every store form at +0x5C.
FLD = (
    0xB510,            # 0x00 push {r4,lr}
    0x6881,            # 0x02 ldr r1,[r0,#8]
    0x2203,            # 0x04 movs r2,#3
    0x65CA,            # 0x06 str r2,[r1,#0x5c]
    0xF8A1, 0x305C,    # 0x08 strh.w r3,[r1,#0x5c]
    0xF884, 0x305C,    # 0x0C strb.w r3,[r4,#0x5c]
    0xE9C1, 0x2316,    # 0x10 strd r2,r3,[r1,#0x58]  (r3 at +0x5c)
    0xF841, 0x2F5C,    # 0x14 str r2,[r1,#0x5c]!
    0xF8D1, 0x505C,    # 0x18 ldr.w r5,[r1,#0x5c]
    0xC11C,            # 0x1C stm r1!,{r2,r3,r4}  (r4 at +8)
    0xBD10,            # 0x1E pop {r4,pc}
)


class FieldAccessTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.data = struct.pack(f"<{len(FLD)}H", *FLD) + bytes(0x40)
        cls.image = Path(cls.tmp.name) / "fld.bin"
        cls.image.write_bytes(cls.data)
        cls.blob = refs.build_index_python(cls.data, BASE)
        cls.ix = refs.Index(cls.blob, cls.data)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def test_native_matches_python(self) -> None:
        binary = refs.native_binary()
        if binary is None:
            self.skipTest("native indexer not built")
        out = Path(self.tmp.name) / "fld.idx"
        refs.build_index_native(self.image, BASE, out, binary)
        self.assertEqual(out.read_bytes(), self.blob)

    def test_store_forms_and_widths(self) -> None:
        res = refs.cmd_fields(self.ix, 0x5C, store=True)
        got = [(s["site"] - BASE, s["family"], s["width"], s["rn"], s["rt"], s["writeback"])
               for s in res["sites"]]
        self.assertEqual(got, [(0x06, "str", 4, 1, 2, False), (0x08, "strh", 2, 1, 3, False),
                               (0x0C, "strb", 1, 4, 3, False), (0x10, "strd", 4, 1, 3, False),
                               (0x14, "str", 4, 1, 2, True)])
        self.assertEqual([s["site"] - BASE for s in
                          refs.cmd_fields(self.ix, 0x5C, store=True, width=2)["sites"]], [0x08])
        self.assertEqual([s["site"] - BASE for s in
                          refs.cmd_fields(self.ix, 0x5C, store=False)["sites"]], [0x18])
        (stm,) = refs.cmd_fields(self.ix, 0x8, store=True)["sites"]
        self.assertEqual((stm["site"] - BASE, stm["family"], stm["rt"], stm["size"]),
                         (0x1C, "stm", 4, 2))

    def test_base_provenance_and_value(self) -> None:
        res = refs.cmd_fields(self.ix, 0x5C, store=True, base_from=True)
        by = {s["site"] - BASE: s for s in res["sites"]}
        self.assertEqual(by[0x06]["base_src"], "[arg r0+0x8]")
        self.assertEqual(by[0x06]["value_src"], "0x3")
        self.assertEqual(by[0x0C]["base_src"], "r4 at entry")
        self.assertEqual(by[0x10]["value_src"], "arg r3")
        self.assertEqual(by[0x06]["value"], 3)   # F-212: structured value next to value_src
        self.assertNotIn("value", by[0x10])
        only3 = refs.cmd_fields(self.ix, 0x5C, store=True, value=3)["sites"]
        self.assertEqual([s["site"] - BASE for s in only3], [0x06, 0x14])


class RegisterBuiltTest(unittest.TestCase):
    """F-172: offsets assembled in registers are found only with ``built=True``."""
    CODE = (
        0xB510,            # 0x00 push {r4,lr}
        0xF101, 0x0240,    # 0x02 add.w r2,r1,#0x40
        0x61D3,            # 0x06 str r3,[r2,#0x1c]   -> field +0x5C
        0xF240, 0x025C,    # 0x08 movw r2,#0x5c
        0x588B,            # 0x0C ldr r3,[r1,r2]      -> field +0x5C (load)
        0xF101, 0x0240,    # 0x0E add.w r2,r1,#0x40
        0x2200,            # 0x12 movs r2,#0          (rewrites r2: window ends)
        0x61D3,            # 0x14 str r3,[r2,#0x1c]   -> not a hit
        0xBD10,            # 0x16 pop {r4,pc}
    )

    def test_built(self) -> None:
        data = struct.pack(f"<{len(self.CODE)}H", *self.CODE) + bytes(0x40)
        ix = refs.Index(refs.build_index_python(data, BASE), data)
        plain = refs.cmd_fields(ix, 0x5C, store=True)
        self.assertNotIn("built", plain)
        self.assertEqual(plain["sites"], [])
        w = refs.cmd_fields(ix, 0x5C, store=True, built=True)["built"]
        self.assertEqual([(b["site"] - BASE, b["kind"], b["built_at"] - BASE) for b in w],
                         [(0x06, "add", 0x02)])
        r = refs.cmd_fields(ix, 0x5C, store=False, built=True)["built"]
        self.assertEqual([(b["site"] - BASE, b["kind"]) for b in r], [(0x0C, "movw-index")])


    def test_native_pairs_are_verified_by_decode(self) -> None:
        # F-198: pairs from a6700-xref field are confirmed by a Capstone decode; a pair whose
        # register is rewritten in between (0x0E -> 0x14) or that is not an instruction start is dropped.
        data = struct.pack(f"<{len(self.CODE)}H", *self.CODE) + bytes(0x40)
        ix = refs.Index(refs.build_index_python(data, BASE), data)
        pairs = [{"site": BASE + 0x06, "built_at": BASE + 0x02, "kind": "add", "width": 4, "imm": 0x40},
                 {"site": BASE + 0x14, "built_at": BASE + 0x0E, "kind": "add", "width": 4, "imm": 0x40},
                 {"site": BASE + 0x07, "built_at": BASE + 0x02, "kind": "add", "width": 4, "imm": 0x40}]
        with mock.patch.object(refs, "native_field_pairs", return_value=pairs):
            res = refs.cmd_fields(ix, 0x5C, store=True, built=True)
        self.assertEqual([(b["site"] - BASE, b["kind"], b["built_at"] - BASE, b["engine"]) for b in res["built"]],
                         [(0x06, "add", 0x02, "native")])
        self.assertEqual(res["built_progress"]["engine"], "native")

    def test_native_field_scan_matches_the_python_pass(self) -> None:
        binary = refs.xref_binary()
        if binary is None:
            self.skipTest("a6700-xref not built")
        data = struct.pack(f"<{len(self.CODE)}H", *self.CODE) + bytes(0x40)
        with tempfile.TemporaryDirectory() as td:
            img = Path(td) / "img.bin"
            img.write_bytes(data)
            ix = refs.Index(refs.build_index_python(data, BASE), data)
            ix.image = img
            native = refs.cmd_fields(ix, 0x5C, store=False, built=True)["built"]
            ix.image = None
            python = refs.cmd_fields(ix, 0x5C, store=False, built=True)["built"]
        key = lambda rows: [(b["site"], b["kind"], b["built_at"]) for b in rows]
        self.assertEqual(key(native), key(python))
        self.assertEqual(len(native), 1)

    def test_built_budget_truncates(self) -> None:
        # F-225: an exhausted time budget is reported, never silent.
        data = struct.pack(f"<{len(self.CODE)}H", *self.CODE) + bytes(0x40)
        ix = refs.Index(refs.build_index_python(data, BASE), data)
        res = refs.cmd_fields(ix, 0x5C, store=True, built=True, built_budget=1e-12)
        self.assertTrue(res["built_progress"]["truncated"])
        self.assertEqual(res["built"], [])
        res = refs.cmd_fields(ix, 0x5C, store=True, built=True)
        self.assertFalse(res["built_progress"]["truncated"])
        self.assertEqual(len(res["built"]), 1)


class WordTableTest(unittest.TestCase):
    def test_run_of_code_pointers_gets_a_slot_index(self) -> None:
        # F-182: three odd in-image words form a table; slot 1 is reported for the middle one.
        words = [BASE + 0x21, BASE + 0x31, BASE + 0x39, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
        data = struct.pack(f"<{len(words)}I", *words)
        ix = refs.Index(refs.build_index_python(data, BASE), data)
        self.assertEqual(refs.word_table(ix, BASE + 4), {"base": BASE, "slot": 1, "count": 3})
        self.assertIsNone(refs.word_table(ix, BASE + 12))
        self.assertEqual(refs._multi("who", [1, 2], lambda a: {"q": a}), {"multi": [{"q": 1}, {"q": 2}]})


class FieldFilterTest(unittest.TestCase):
    def test_base_loaded_from(self):
        # F-095: the outermost load decides.
        self.assertTrue(refs.base_loaded_from("[arg r0+0x8]", 8))
        self.assertTrue(refs.base_loaded_from("[[r4+0x30]+0x8]", 8))
        self.assertFalse(refs.base_loaded_from("[[r4+0x8]+0x30]", 8))
        self.assertFalse(refs.base_loaded_from("arg r0", 8))
        self.assertFalse(refs.base_loaded_from(None, 8))
        self.assertTrue(refs.base_loaded_from("[r4-0x4]", -4))

    def test_post_indexed_rows_at_offset_0(self):
        # F-096: str.w r1, [r0], #4 (F840 1B04) and strd r2, r3, [r0], #8 (E8E0 2302).
        rows = refs.field_rows(0xF840, 0x1B04, 4)
        self.assertEqual([(o, (i >> 18) & 7, (i >> 16) & 1) for o, i in rows], [(0, 5, 1)])
        rows = refs.field_rows(0xE8E0, 0x2302, 4)
        self.assertEqual([o for o, _i in rows], [0, 4])
        self.assertEqual(refs.FORM_NAMES[5], "post")
        # pre-indexed with offset stays at its offset: str.w r1, [r0, #4]! (F840 1F04)
        self.assertEqual(refs.field_rows(0xF840, 0x1F04, 4)[0][0], 4)


if __name__ == "__main__":
    unittest.main()
