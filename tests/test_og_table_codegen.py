"""Offline fail-closed tests for OpenGate v3 C-header table codegen."""
from __future__ import annotations

from pathlib import Path
import re
import struct
import tempfile
import unittest

from src.a6400.avcam import og_patch_specs as ops

_ENTRY_RE = re.compile(
    r"^\s*\{0x([0-9a-fA-F]+)u,\s*0x([0-9a-fA-F]+)u,\s*0x([0-9a-fA-F]+)u,\s*"
    r"([0-9]+)u,\s*([0-9]+)u,\s*\(uint16_t\)\(([^)]+)\)\},"
)

_GROUP_NAME_TO_BIT = {
    "OG_GRP_4K_6K": ops.OG_GRP_4K_6K,
    "OG_GRP_4K_5K1": ops.OG_GRP_4K_5K1,
    "OG_GRP_HD_M10_CORE": ops.OG_GRP_HD_M10_CORE,
    "OG_GRP_HD_M10_UNCROP": ops.OG_GRP_HD_M10_UNCROP,
    "OG_GRP_HD_M10_24P_TIME": ops.OG_GRP_HD_M10_24P_TIME,
    "OG_GRP_HD_SYNCRCCALC": ops.OG_GRP_HD_SYNCRCCALC,
    "OG_GRP_HD_M10_25P_TIME": ops.OG_GRP_HD_M10_25P_TIME,
    "OG_GRP_LCD_DESQUEEZE": ops.OG_GRP_LCD_DESQUEEZE,
}


def _parse_c_entries(header_text: str) -> list[tuple[int, int, int, int, int, int]]:
    rows: list[tuple[int, int, int, int, int, int]] = []
    for line in header_text.splitlines():
        m = _ENTRY_RE.match(line)
        if not m:
            continue
        pa = int(m.group(1), 16)
        stock = int(m.group(2), 16)
        patched = int(m.group(3), 16)
        width = int(m.group(4))
        optional = int(m.group(5))
        mask = 0
        for tok in m.group(6).split("|"):
            tok = tok.strip()
            mask |= _GROUP_NAME_TO_BIT[tok]
        rows.append((pa, stock, patched, width, optional, mask))
    return rows


class TestOgTableCodegen(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        try:
            cls.images = {
                tgt: ops.resolve_target_avcam_path(tgt).read_bytes()
                for tgt in ("ilce_6400", "ilce_6400_8257")
            }
            cls.libmprs = {
                tgt: ops.resolve_target_libmpr_path(tgt).read_bytes()
                for tgt in ("ilce_6400", "ilce_6400_8257")
            }
        except FileNotFoundError as exc:
            raise unittest.SkipTest(str(exc)) from exc
        cls.translator = ops._load_xbuild_translator_dd8f_to_90d5()
        cls.headers = {
            tgt: ops.export_c_header(
                tgt,
                dd8f_image=cls.images["ilce_6400"],
                target_image=cls.images[tgt],
                translator=cls.translator if tgt == "ilce_6400_8257" else None,
                verify_libmpr=True,
                libmpr_bytes=cls.libmprs[tgt],
            )
            for tgt in ("ilce_6400", "ilce_6400_8257")
        }

    def test_determinism_and_pinned_macros(self) -> None:
        for tgt in ("ilce_6400", "ilce_6400_8257"):
            pin = ops.get_target_pin(tgt)
            hdr1 = self.headers[tgt]
            hdr2 = ops.export_c_header(
                tgt,
                dd8f_image=self.images["ilce_6400"],
                target_image=self.images[tgt],
                translator=self.translator if tgt == "ilce_6400_8257" else None,
                verify_libmpr=True,
                libmpr_bytes=self.libmprs[tgt],
            )
            self.assertEqual(hdr1, hdr2)
            self.assertIn(f'#define OG_TARGET_NAME           "{tgt}"', hdr1)
            self.assertIn(f"#define ORIL_DATA_VA_EXP         0x{pin.oril_data_va:08X}u", hdr1)
            self.assertIn(f"#define ORIL_DATA_SZ_EXP         0x{pin.oril_data_sz:08X}u", hdr1)
            self.assertIn(f"#define LIBMPR_TKHD_HOOK_VA      0x{pin.libmpr_tkhd_hook_va:08X}u", hdr1)
            self.assertIn(f"#define LIBMPR_TKHD_RET_VA       0x{pin.libmpr_tkhd_ret_va:08X}u", hdr1)
            self.assertIn(f'#define LIBMPR_TKHD_PROLOGUE     "{pin.libmpr_tkhd_prologue}"', hdr1)

    def test_parsed_c_tables_match_pinned_binaries_and_invariants(self) -> None:
        expected_syncrc_pa = {
            "ilce_6400": 0x0392F93E,
            "ilce_6400_8257": 0x03920BEE,
        }
        expected_5k1_tbb_pa = {
            "ilce_6400": 0x0392F5AA,
            "ilce_6400_8257": 0x0392085A,
        }
        expected_lcd_desq = {
            "ilce_6400": [
                (0x03D86E2C, 0xD007, 0xD005, 2),
                (0x03D86E46, 0xD003, 0xD005, 2),
            ],
            "ilce_6400_8257": [
                (0x03D753D2, 0xD007, 0xD005, 2),
                (0x03D753EC, 0xD003, 0xD005, 2),
            ],
        }
        expected_24p_exits_8260 = {
            0x03909E1A, 0x03909E1C, 0x03909E2E, 0x03909E30,
            0x03909E50, 0x03909E54, 0x03909E58, 0x03909E5C, 0x03909E74,
        }
        expected_24p_exits_8257 = {
            0x038FB0CA, 0x038FB0CC, 0x038FB0DE, 0x038FB0E0,
            0x038FB100, 0x038FB104, 0x038FB108, 0x038FB10C, 0x038FB124,
        }

        for tgt in ("ilce_6400", "ilce_6400_8257"):
            img = self.images[tgt]
            rows = _parse_c_entries(self.headers[tgt])
            self.assertEqual(len(rows), 277, f"{tgt}: unexpected total entry count")

            # Tier/group counts must match 1:1 across both targets
            self.assertEqual(sum(1 for r in rows if r[5] & ops.OG_GRP_4K_6K), 209)
            self.assertEqual(sum(1 for r in rows if r[5] & ops.OG_GRP_4K_5K1), 1)
            self.assertEqual(sum(1 for r in rows if r[5] & ops.OG_GRP_HD_M10_CORE), 16)
            self.assertEqual(sum(1 for r in rows if r[5] & ops.OG_GRP_HD_M10_UNCROP), 40)
            self.assertEqual(sum(1 for r in rows if r[5] & ops.OG_GRP_HD_M10_24P_TIME), 4)
            self.assertEqual(sum(1 for r in rows if r[5] & ops.OG_GRP_HD_SYNCRCCALC), 1)
            self.assertEqual(sum(1 for r in rows if r[5] & ops.OG_GRP_HD_M10_25P_TIME), 8)
            self.assertEqual(sum(1 for r in rows if r[5] & ops.OG_GRP_LCD_DESQUEEZE), 2)
            self.assertEqual(ops.OG_GRP_ALL, 0x00FF)

            # Verify LCD/EVF desqueeze exact PAs and U16 values on both targets
            lcd_rows = [r[:4] for r in rows if r[5] & ops.OG_GRP_LCD_DESQUEEZE]
            self.assertEqual(lcd_rows, expected_lcd_desq[tgt])

            # Verify SyncRCCalc exact PA, values, and membership in both OG_GRP_4K_6K and OG_GRP_HD_SYNCRCCALC
            syncrc_rows = [r for r in rows if r[5] & ops.OG_GRP_HD_SYNCRCCALC]
            self.assertEqual(len(syncrc_rows), 1)
            self.assertEqual(syncrc_rows[0][:4], (expected_syncrc_pa[tgt], 0xD01E, 0xBF00, 2))
            self.assertTrue(syncrc_rows[0][5] & ops.OG_GRP_4K_6K)

            # Verify 5.1K-Safe 1-site SyncRCCalc tbb[0] patch has zero overlap with OG_GRP_4K_6K or OG_GRP_HD_*
            only_5k1 = [r for r in rows if r[5] == ops.OG_GRP_4K_5K1]
            self.assertEqual(len(only_5k1), 1)
            self.assertEqual(only_5k1[0][:4], (expected_5k1_tbb_pa[tgt], 0x1612, 0x160C, 2))

            # Verify PAL 25p lockstep timing has 4 ROM (optional=0) + 4 .bss (optional=1) entries
            pal25_rows = [r for r in rows if r[5] & ops.OG_GRP_HD_M10_25P_TIME]
            self.assertEqual(sum(1 for r in pal25_rows if r[4] == 0), 4)
            self.assertEqual(sum(1 for r in pal25_rows if r[4] == 1), 4)
            self.assertEqual({(r[1], r[2]) for r in pal25_rows}, {(660, 600), (2180, 2400)})

            # Verify all 9 HD 24p exits are present in OG_GRP_HD_M10_CORE
            core_pas = {r[0] for r in rows if r[5] & ops.OG_GRP_HD_M10_CORE}
            want_24p = expected_24p_exits_8260 if tgt == "ilce_6400" else expected_24p_exits_8257
            self.assertTrue(want_24p.issubset(core_pas), f"{tgt}: missing HD 24p exits: {want_24p - core_pas}")

            # Verify sorting, alignment, page bounds, non-overlap, and exact stock bytes
            prev_key = (-1, -1)
            seen_bytes: dict[int, tuple[int, int, int, int, set[int]]] = {}
            for pa, stock, patched, width, optional, mask in rows:
                self.assertGreater((pa, mask), prev_key, f"{tgt}: entries not strictly sorted at 0x{pa:08x}")
                prev_key = (pa, mask)
                self.assertIn(width, (1, 2, 4))
                self.assertEqual(pa & (width - 1), 0, f"{tgt}: unaligned PA 0x{pa:08x} for width {width}")
                self.assertLessEqual((pa & 0xFFF) + width, 4096, f"{tgt}: 4 KiB crossing at 0x{pa:08x}")
                self.assertNotEqual(stock, patched, f"{tgt}: no-op entry at 0x{pa:08x}")
                self.assertIn(optional, (0, 1))
                self.assertNotEqual(mask, 0)

                vals = {stock, patched}
                for b_off in range(width):
                    b_pa = pa + b_off
                    prev_entry = seen_bytes.get(b_pa)
                    if prev_entry is not None:
                        p_pa, p_w, p_opt, p_mask, p_vals = prev_entry
                        self.assertEqual((p_pa, p_w), (pa, width), f"{tgt}: partial overlap at PA 0x{b_pa:08x}")
                        self.assertEqual((p_opt, optional), (1, 1), f"{tgt}: non-optional duplicate at PA 0x{b_pa:08x}")
                        self.assertEqual(p_mask & mask, 0, f"{tgt}: overlapping group_mask at PA 0x{b_pa:08x}")
                        self.assertTrue(p_vals.isdisjoint(vals), f"{tgt}: overlapping values at PA 0x{b_pa:08x}")
                    seen_bytes[b_pa] = (pa, width, optional, mask, vals)

                file_off = (pa + ops.AVCAM_PHYS_DELTA) - ops.AVCAM_ORIL_BASE
                actual = img[file_off : file_off + width]
                if optional:
                    self.assertEqual(actual, b"\x00" * width, f"{tgt}: non-zero BSS at 0x{pa:08x}")
                else:
                    expected = ops._pack_scalar(stock, width)
                    self.assertEqual(actual, expected, f"{tgt}: stock mismatch at 0x{pa:08x}")

    def test_tier2_and_patch_a_v4_specs(self) -> None:
        img = self.images["ilce_6400"]
        b_v3 = ops.build_patch_b_v3_spec(img, include_bss=True)
        self.assertEqual(len(b_v3.sites), 177)

        b_v4 = ops.build_patch_b_v4_spec(img, include_bss=True)
        self.assertEqual(len(b_v4.sites), 209)

        lcd = ops.build_lcd_desqueeze_spec(img)
        self.assertEqual(len(lcd.sites), 2)

        t2 = ops.build_tier2_5k1_safe_spec(img)
        self.assertEqual(len(t2.sites), 1)

        pal25 = ops.build_mode10_25p_pal_timing_spec(img, include_bss=True)
        self.assertEqual(len(pal25.sites), 8)

        a_v4 = ops.build_patch_a_v4_spec(img, include_bss=True, include_all_24p_exits=True, include_syncrccalc=False)
        self.assertEqual(len(a_v4.sites), 43)

        a_v4_syncrc = ops.build_patch_a_v4_spec(
            img, include_bss=True, include_all_24p_exits=True, include_syncrccalc=True
        )
        self.assertEqual(len(a_v4_syncrc.sites), 44)

    def test_fail_closed_unknown_target_ilce_6400a(self) -> None:
        with self.assertRaises(ValueError):
            ops.export_c_header("ilce_6400a")

    def test_fail_closed_overlap_page_crossing_and_alignment(self) -> None:
        # Overlapping U32 + U16
        e1 = ops.UnifiedPatchEntry(0x03E14E94, 0x11223344, 0x55667788, 4, 0, ops.OG_GRP_4K_6K)
        e2 = ops.UnifiedPatchEntry(0x03E14E96, 0x1122, 0x3344, 2, 0, ops.OG_GRP_4K_5K1)
        with self.assertRaises(ValueError):
            ops._merge_and_validate_entries([e1, e2])

        # Conflicting patched value at identical PA
        c1 = ops.UnifiedPatchEntry(0x03907870, 0x603F, 0xBF00, 2, 0, ops.OG_GRP_4K_6K)
        c2 = ops.UnifiedPatchEntry(0x03907870, 0x603F, 0x46C0, 2, 0, ops.OG_GRP_4K_5K1)
        with self.assertRaises(ValueError):
            ops._merge_and_validate_entries([c1, c2])

        # Unaligned U16 / U32
        bad_align = ops.UnifiedPatchEntry(0x03E14E95, 0x1122, 0x3344, 2, 0, ops.OG_GRP_4K_6K)
        with self.assertRaises(ValueError):
            ops._merge_and_validate_entries([bad_align])

        # 4 KiB page crossing (also caught by alignment for aligned types; test explicit PatchSpec BYTES)
        img = self.images["ilce_6400"]
        crossing_site = ops.PatchSite(
            group="test",
            kind="BYTES",
            va=ops.AVCAM_ORIL_BASE + 0x0FFF,
            stock=img[0x0FFF:0x1001],
            patched=b"\xAA\xBB",
        )
        bad_spec = ops.PatchSpec(
            name="bad_page_cross",
            description="page crossing test",
            oril_pa=ops.AVCAM_PHYS_BASE,
            oril_data_va=ops.ORIL_DATA_VA,
            oril_data_sz=ops.ORIL_DATA_SZ,
            sites=(crossing_site,),
        )
        with self.assertRaises(ValueError):
            ops.verify_spec_against_image(bad_spec, img)

    def test_fail_closed_stock_byte_and_libmpr_mismatch(self) -> None:
        img = self.images["ilce_6400"]
        bad_entry = ops.UnifiedPatchEntry(0x03907870, 0xDEAD, 0xBF00, 2, 0, ops.OG_GRP_4K_6K)
        with self.assertRaises(ValueError):
            ops.verify_unified_entries_against_image([bad_entry], img, "ilce_6400")

        bad_libmpr = bytearray(self.libmprs["ilce_6400"])
        bad_libmpr[0x00827B24] ^= 0xFF
        with self.assertRaises(ValueError):
            ops.verify_libmpr_for_target(bytes(bad_libmpr), "ilce_6400")

    def test_cli_export_c_header_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_h = Path(td) / "generated_tables_ilce_6400.h"
            rc = ops.main(["export-c-header", "--target", "ilce_6400", "--out", str(out_h)])
            self.assertEqual(rc, 0)
            self.assertEqual(out_h.read_text(encoding="utf-8"), self.headers["ilce_6400"])


if __name__ == "__main__":
    unittest.main()
