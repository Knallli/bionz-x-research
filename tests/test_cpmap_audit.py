"""Constructed-fixture tests for the brute-force recall audit of the CP static census."""
from __future__ import annotations

import struct
import unittest

from tools.research import cpmap_audit as audit

BASE = 0x108000
SIZE = 0x2000


def t16(*hw: int) -> bytes:
    return b"".join(struct.pack("<H", h) for h in hw)


def put(blob: bytearray, va: int, raw: bytes) -> None:
    blob[va - BASE:va - BASE + len(raw)] = raw


MOVS_R5_4 = t16(0x2504)
MOVT_R5_F54C = t16(0xF2CF, 0x554C)
LDR_R0_R5 = t16(0x6828)
STR_R1_R5_0C = t16(0x60E9)
PUSH_R4_R5_R7_LR = t16(0xB5B0)
POP_R4_R5_R7_PC = t16(0xBDB0)
BX_LR = t16(0x4770)
FN = 0x108100     # fn 0x007945C0 shape: movs r5,#4 / movt r5,#0xF54C / poll / store (no Ghidra function there)


def fixture() -> bytes:
    b = bytearray(SIZE)
    put(b, FN, PUSH_R4_R5_R7_LR + MOVS_R5_4 + MOVT_R5_F54C + LDR_R0_R5 + STR_R1_R5_0C + POP_R4_R5_R7_PC)
    # a literal word that is a plain constant in the device range, never used as a base
    put(b, 0x108400, t16(0x4801, 0x4770) + struct.pack("<I", 0xF8922417))
    return bytes(b)


class Seeds(unittest.TestCase):
    def test_movs_movt_construction_is_a_seed_and_the_window_finds_both_sites(self):
        data = fixture()
        seeds = audit.find_seeds(data, BASE)
        self.assertIn(("movt", ), {tuple(sorted(k)) for (off, mode), k in seeds.items() if mode == "thumb" and off == FN - BASE + 4})
        seeds, sites = audit.audit_windows(data, BASE)
        got = {(a, k) for (_s, a), rec in sites.items() for k in (rec["kind"],) if 0xF54C0000 <= a < 0xF54D0000}
        self.assertEqual(got, {(0xF54C0004, "R"), (0xF54C0010, "W")})

    def test_classification_by_cause(self):
        data = fixture()
        _seeds, sites = audit.audit_windows(data, BASE)
        site_ldr = FN + 8
        ledger = {(site_ldr, 0xF54C0004)}
        no_ext = audit.classify(sites, ledger, {0xF54C0004}, [])
        by = {(r["site"], r["address"]): r["cause"] for r in no_ext}
        self.assertEqual(by[(site_ldr, 0xF54C0004)], "found")
        self.assertEqual(by[(FN + 10, 0xF54C0010)], "no-function")
        ins = {FN, FN + 2, FN + 4, FN + 8, FN + 12}
        ext = [(FN, FN + 14, "ghidra", "thumb", ins)]
        listed = {(r["site"], r["address"]): r["cause"] for r in audit.classify(sites, ledger, set(), ext)}
        self.assertEqual(listed[(FN + 10, 0xF54C0010)], "in-extent-not-listed")

    def test_plain_device_range_constant_without_dereference_is_no_site(self):
        _seeds, sites = audit.audit_windows(fixture(), BASE)
        self.assertEqual([a for (_s, a) in sites if a >> 16 == 0xF892], [])


if __name__ == "__main__":
    unittest.main()
