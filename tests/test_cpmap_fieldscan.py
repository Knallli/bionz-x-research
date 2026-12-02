"""Constructed-fixture tests for the CP field/semantic classifier (ARM and Thumb-2 blobs, no firmware)."""
from __future__ import annotations

import json
from pathlib import Path
import struct
import unittest

from capstone import CS_ARCH_ARM, CS_MODE_ARM, Cs

from tools.research import cpmap_fieldscan as fs
from tools.research import cpmap_shards as shards

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "artifacts" / "tests" / "cpmap"
BASE = 0x108000
FVA = BASE + 0x100
DEV = 0xF42A0038  # a device register address (VPH window)


# ---- A32 encoders (condition AL unless given)
def movw(rd, imm, cc=0xE):
    return (cc << 28) | 0x03000000 | ((imm >> 12) << 16) | (rd << 12) | (imm & 0xFFF)


def movt(rd, imm, cc=0xE):
    return (cc << 28) | 0x03400000 | ((imm >> 12) << 16) | (rd << 12) | (imm & 0xFFF)


def mov_i(rd, imm8):
    return 0xE3A00000 | (rd << 12) | imm8


def ldr(rd, rn, off=0):
    return 0xE5900000 | (rn << 16) | (rd << 12) | off


def str_(rd, rn, off=0, cc=0xE):
    return (cc << 28) | 0x05800000 | (rn << 16) | (rd << 12) | off


def orr_i(rd, rn, imm8, rot=0):
    return 0xE3800000 | (rn << 16) | (rd << 12) | (rot << 8) | imm8


def bic_i(rd, rn, imm8, rot=0):
    return 0xE3C00000 | (rn << 16) | (rd << 12) | (rot << 8) | imm8


def and_i(rd, rn, imm8):
    return 0xE2000000 | (rn << 16) | (rd << 12) | imm8


def tst_i(rn, imm8):
    return 0xE3100000 | (rn << 16) | imm8


def orr_lsl(rd, rn, rm, n):
    return 0xE1800000 | (rn << 16) | (rd << 12) | (n << 7) | rm


def ubfx(rd, rn, lsb, w):
    return 0xE7E00050 | ((w - 1) << 16) | (rd << 12) | (lsb << 7) | rn


def bfi(rd, rn, lsb, w):
    return 0xE7C00010 | ((lsb + w - 1) << 16) | (rd << 12) | (lsb << 7) | rn


def lsr_i(rd, rm, n):
    return 0xE1A00020 | (rd << 12) | (n << 7) | rm


def b_cc(cc, frm, to):
    return (cc << 28) | 0x0A000000 | (((to - (frm + 8)) >> 2) & 0xFFFFFF)


def bl(frm, to):
    return 0xEB000000 | (((to - (frm + 8)) >> 2) & 0xFFFFFF)


BX_LR = 0xE12FFF1E
PUSH_R4_LR = 0xE92D4010
POP_R4_PC = 0xE8BD8010
SUB_R1_R1_1S = 0xE2511001  # subs r1,r1,#1
LSLS_R2_R2_24 = 0xE1B02C02  # lsls r2,r2,#24
EQ, NE, MI, PL = 0, 1, 4, 5


def base_seq(reg_off=0x38, rn=1):
    """r<rn> = 0xF42A0000 | reg_off through movw/movt (2 instructions)."""
    return [movw(rn, reg_off), movt(rn, 0xF42A)]


def build(words: list[int], va: int = FVA):
    blob = bytearray(0x1000)
    raw = b"".join(struct.pack("<I", w) for w in words)
    blob[va - BASE:va - BASE + len(raw)] = raw
    rec = {"va": va, "mode": "arm", "ins": [va + 4 * i for i in range(len(words))], "n": len(words)}
    return bytes(blob), rec


def build_t(halfwords: list[int], sizes: list[int], va: int = FVA):
    blob = bytearray(0x1000)
    raw = b"".join(struct.pack("<H", h) for h in halfwords)
    blob[va - BASE:va - BASE + len(raw)] = raw
    addrs, a = [], va
    for s in sizes:
        addrs.append(a)
        a += s
    return bytes(blob), {"va": va, "mode": "thumb", "ins": addrs, "n": len(sizes)}


def dev_sites(rec: dict, *idx_addr: tuple[int, int]) -> list[dict]:
    return [{"site": rec["ins"][i], "address": a} for i, a in idx_addr]


DEC = fs.make_decoders()


def run(words, ledger_spec):
    data, rec = build(words)
    return fs.analyze_function(data, BASE, rec, dev_sites(rec, *ledger_spec), DEC), rec


class Encoders(unittest.TestCase):
    def test_encodings_decode_as_intended(self):
        md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
        cases = {
            movw(1, 0x38): "movw r1, #0x38", movt(1, 0xF42A): "movt r1, #0xf42a", ldr(2, 1): "ldr r2, [r1]",
            str_(2, 1, 4): "str r2, [r1, #4]", orr_i(2, 2, 0x10): "orr r2, r2, #0x10",
            bic_i(2, 2, 7): "bic r2, r2, #7", tst_i(2, 1): "tst r2, #1", ubfx(0, 0, 4, 3): "ubfx r0, r0, #4, #3",
            bfi(2, 0, 4, 3): "bfi r2, r0, #4, #3", lsr_i(0, 0, 24): "lsr r0, r0, #0x18",
            orr_lsl(2, 2, 0, 4): "orr r2, r2, r0, lsl #4", BX_LR: "bx lr", PUSH_R4_LR: "push {r4, lr}",
            LSLS_R2_R2_24: "lsls r2, r2, #0x18",
        }
        for word, text in cases.items():
            ins = next(md.disasm(struct.pack("<I", word), 0))
            self.assertEqual(f"{ins.mnemonic} {ins.op_str}".strip(), text)


class Templates(unittest.TestCase):
    def test_field_set(self):
        out, _ = run(base_seq() + [ldr(2, 1), orr_i(2, 2, 0x10), str_(2, 1), BX_LR], [(2, DEV), (4, DEV)])
        self.assertEqual(out["confidence"], "exact", out)
        a = out["accesses"][0]
        self.assertEqual((out["template"], a["mask"], a["value"], a["direction"]),
                         ("field-set", "0x00000010", "0x00000010", "rmw"))
        self.assertEqual(a["sites"], sorted([f"0x{FVA + 8:08x}", f"0x{FVA + 16:08x}"]))
        self.assertIn(f"0x{FVA + 12:08x}", a["deciding"])

    def test_field_clear(self):
        out, _ = run(base_seq() + [ldr(2, 1), bic_i(2, 2, 7), str_(2, 1), BX_LR], [(2, DEV), (4, DEV)])
        self.assertEqual((out["confidence"], out["template"]), ("exact", "field-clear"))
        self.assertEqual((out["accesses"][0]["mask"], out["accesses"][0]["shift"]), ("0x00000007", 0))

    def test_field_replace_constant(self):
        words = base_seq() + [ldr(2, 1), bic_i(2, 2, 0x70), orr_i(2, 2, 0x30), str_(2, 1), BX_LR]
        out, _ = run(words, [(2, DEV), (5, DEV)])
        a = out["accesses"][0]
        self.assertEqual((out["template"], a["mask"], a["value"], a["shift"]),
                         ("field-replace", "0x00000070", "0x00000030", 4))

    def test_field_replace_variable_bfi_and_shifted_orr(self):
        out, _ = run(base_seq() + [ldr(2, 1), bfi(2, 0, 4, 3), str_(2, 1), BX_LR], [(2, DEV), (4, DEV)])
        a = out["accesses"][0]
        self.assertEqual((out["template"], a["mask"]), ("field-replace", "0x00000070"))
        run_ = [{"src": "arg0", "src_lo": 0, "src_hi": 2, "dst_lo": 4, "dst_hi": 6}]
        self.assertEqual(a["variable"], run_)
        words = base_seq() + [ldr(2, 1), bic_i(2, 2, 0x70), and_i(0, 0, 7), orr_lsl(2, 2, 0, 4), str_(2, 1), BX_LR]
        out2, _ = run(words, [(2, DEV), (6, DEV)])
        self.assertEqual(out2["accesses"][0]["variable"], run_)
        self.assertEqual(out2["accesses"][0]["mask"], "0x00000070")

    def test_unmasked_variable_is_not_exact(self):
        # orr of an unmasked argument over cleared bits: bits outside the field mix two variables -> partial
        words = base_seq() + [ldr(2, 1), bic_i(2, 2, 0x70), orr_lsl(2, 2, 0, 4), str_(2, 1), BX_LR]
        out, _ = run(words, [(2, DEV), (5, DEV)])
        self.assertNotEqual(out["confidence"], "exact")

    def test_read_modify_write_mixed(self):
        words = base_seq() + [ldr(2, 1), bfi(2, 0, 0, 4), orr_i(2, 2, 0x80), str_(2, 1), BX_LR]
        out, _ = run(words, [(2, DEV), (5, DEV)])
        self.assertEqual((out["confidence"], out["template"]), ("exact", "read-modify-write"))
        a = out["accesses"][0]
        self.assertEqual((a["mask"], a["const_value"], a["const_mask"]), ("0x0000008f", "0x00000080", "0x00000080"))

    def test_field_read(self):
        out, _ = run(base_seq() + [ldr(0, 1), ubfx(0, 0, 4, 3), BX_LR], [(2, DEV)])
        a = out["accesses"][0]
        self.assertEqual((out["template"], a["mask"], a["shift"], a["return_mask"], a["direction"]),
                         ("field-read", "0x00000070", 4, "0x00000007", "read"))

    def test_field_read_into_out_parameter(self):
        out, _ = run(base_seq() + [ldr(1, 1), lsr_i(1, 1, 24), str_(1, 0, 4), mov_i(0, 0), BX_LR], [(2, DEV)])
        a = out["accesses"][0]
        self.assertEqual((out["confidence"], a["mask"], a["stores_to"][0]["dest"]),
                         ("exact", "0xff000000", "arg0+0x4"))
        self.assertNotIn("return_mask", a)

    def test_const_write(self):
        out, _ = run(base_seq() + [mov_i(2, 5), str_(2, 1), BX_LR], [(3, DEV)])
        a = out["accesses"][0]
        self.assertEqual((out["template"], a["value"], a["direction"]), ("const-write", "0x00000005", "write"))

    def test_register_write_of_argument(self):
        out, _ = run(base_seq() + [str_(0, 1), BX_LR], [(2, DEV)])
        self.assertEqual((out["template"], out["accesses"][0]["mask"]), ("reg-write", "0xffffffff"))

    def test_readback_check(self):
        out, _ = run(base_seq() + [mov_i(2, 1), str_(2, 1), ldr(3, 1), BX_LR], [(3, DEV), (4, DEV)])
        a = out["accesses"][0]
        self.assertEqual((out["confidence"], out["template"], a["write_template"], a["value"]),
                         ("exact", "readback-check", "const-write", "0x00000001"))
        self.assertEqual(len(a["sites"]), 2)

    def test_poll_until_set_and_clear(self):
        # loop: ldr r2,[r1]; tst r2,#1; b<cc> loop
        for cc, tpl in ((EQ, "poll-until-set"), (NE, "poll-until-clear")):
            words = base_seq() + [ldr(2, 1), tst_i(2, 1), 0, BX_LR]
            words[4] = b_cc(cc, FVA + 16, FVA + 8)
            out, _ = run(words, [(2, DEV)])
            a = out["accesses"][0]
            self.assertEqual((out["confidence"], out["template"]), ("exact", tpl), out)
            self.assertEqual((a["mask"], a["polled"], a["timeout_counter"], a["back_branch"]),
                             ("0x00000001", True, False, f"0x{FVA + 16:08x}"))

    def test_poll_sign_bit_with_shift(self):
        # loop: ldr r2,[r1]; lsls r2,r2,#24 ; bmi loop -> N = bit 7; continue while set -> until clear
        words = base_seq() + [ldr(2, 1), LSLS_R2_R2_24, 0, BX_LR]
        words[4] = b_cc(MI, FVA + 16, FVA + 8)
        out, _ = run(words, [(2, DEV)])
        self.assertEqual((out["template"], out["accesses"][0]["mask"]), ("poll-until-clear", "0x00000080"), out)

    def test_counter_loop_is_not_a_poll(self):
        # a loop that carries a counter register is not recognised (no guess about a timeout)
        words = base_seq() + [mov_i(3, 9), ldr(2, 1), tst_i(2, 1), SUB_R1_R1_1S, 0, BX_LR]
        words[6] = b_cc(NE, FVA + 20, FVA + 12)
        out, _ = run(words, [(3, DEV)])
        self.assertEqual(out["confidence"], "unclassified")


class Refusals(unittest.TestCase):
    def test_unclassifiable_function_yields_nothing(self):
        words = [PUSH_R4_LR] + base_seq() + [0, POP_R4_PC]
        words[3] = bl(FVA + 12, FVA + 0x80)
        out, _ = run(words, [])
        self.assertEqual((out["confidence"], out["reason"], out["accesses"]), ("unclassified", "call", []))
        recs = [dict(out, domain="VPH", sites=1)]
        self.assertEqual(fs.build_workers(recs, {}, {}, {}), {})

    def test_forward_branch_and_arm_predication(self):
        words = base_seq() + [0, mov_i(2, 1), str_(2, 1), BX_LR]
        words[2] = b_cc(EQ, FVA + 8, FVA + 20)
        out, _ = run(words, [(5, DEV)])
        self.assertEqual((out["confidence"], out["reason"]), ("unclassified", "forward-branch"))
        # conditional ARM store (strne): the write may not happen -> unclassified, no template
        out, _ = run(base_seq() + [mov_i(2, 1), str_(2, 1, 0, cc=NE), BX_LR], [(3, DEV)])
        self.assertEqual((out["confidence"], out["reason"], out["accesses"]), ("unclassified", "predicated", []))

    def test_thumb_it_block(self):
        # movw r0,#0x38 ; movt r0,#0xf42a ; it eq ; streq r1,[r0] ; bx lr
        hw = [0xF240, 0x0038, 0xF2CF, 0x402A, 0xBF08, 0x6001, 0x4770]
        data, rec = build_t(hw, [4, 4, 2, 2, 2])
        out = fs.analyze_function(data, BASE, rec, [{"site": rec["ins"][3], "address": DEV}], DEC)
        self.assertEqual((out["confidence"], out["reason"], out["accesses"]), ("unclassified", "it-block", []))

    def test_thumb_unconditional_store_is_exact(self):
        hw = [0xF240, 0x0038, 0xF2CF, 0x402A, 0x6001, 0x4770]  # str r1,[r0]
        data, rec = build_t(hw, [4, 4, 2, 2])
        out = fs.analyze_function(data, BASE, rec, [{"site": rec["ins"][2], "address": DEV}], DEC)
        self.assertEqual((out["confidence"], out["template"], out["accesses"][0]["mask"]),
                         ("exact", "reg-write", "0xffffffff"))

    def test_ledger_mismatch_is_unclassified(self):
        out, _ = run(base_seq() + [mov_i(2, 5), str_(2, 1), BX_LR], [(3, DEV + 4)])
        self.assertEqual((out["confidence"], out["reason"]), ("unclassified", "ledger-mismatch"))

    def test_stack_slot_spill_is_exact(self):
        # sub sp,sp,#4 ; ldr r2,[r1] ; str r2,[sp] ; ldr r2,[sp] ; bic r2,r2,#7 ; str r2,[r1] ; add sp,sp,#4
        words = base_seq() + [0xE24DD004, ldr(2, 1), 0xE58D2000, 0xE59D2000, bic_i(2, 2, 7), str_(2, 1),
                              0xE28DD004, BX_LR]
        out, _ = run(words, [(3, DEV), (7, DEV)])
        self.assertEqual((out["confidence"], out["template"]), ("exact", "field-clear"), out)


class DynamicPointer(unittest.TestCase):
    def test_dereferencing_a_loaded_pointer_demotes_the_function(self):
        # ldr r2,[r0] (RAM pointer) ; str r3,[r2] (may hit a device register the ledger cannot see) ; device store
        out, _ = run(base_seq() + [ldr(2, 0), str_(3, 2), mov_i(2, 5), str_(2, 1), BX_LR], [(5, DEV)])
        self.assertEqual((out["confidence"], out["reason"], out.get("dynamic_pointer_access")),
                         ("partial", "dynamic-pointer-access", True))


class Outputs(unittest.TestCase):
    def test_determinism(self):
        words = base_seq() + [ldr(2, 1), bfi(2, 0, 4, 3), str_(2, 1), BX_LR]
        a, _ = run(words, [(2, DEV), (4, DEV)])
        b, _ = run(words, [(2, DEV), (4, DEV)])
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))

    def test_worker_updates_follow_the_schema_and_only_cover_exact_sites(self):
        words = base_seq() + [ldr(2, 1), bfi(2, 0, 4, 3), str_(2, 1), BX_LR]
        good, rec = run(words, [(2, DEV), (4, DEV)])
        good.update(domain="VPH", sites=2)
        ledger = {FVA: dev_sites(rec, (2, DEV), (4, DEV))}
        other = {"va": "0x00200000", "confidence": "unclassified", "template": "other", "accesses": [],
                 "domain": "VPH", "reason": "call"}
        ledger2 = dict(ledger)
        ledger2[0x200000] = [{"site": 0x200010, "address": DEV}]
        ups = fs.build_workers([good, other], ledger2, {DEV: "VPH"}, {})
        self.assertEqual([u["metric"] for u in ups["VPH"]], ["functions"],
                         "the register has an unclassified site: no register item")
        ups = fs.build_workers([good], ledger, {DEV: "VPH"}, {})
        self.assertEqual(sorted(u["metric"] for u in ups["VPH"]), ["functions", "registers"])
        for u in ups["VPH"]:
            item = {"va" if u["metric"] == "functions" else "address": u["key"], "state": u["state"],
                    "evidence": u["evidence"]}
            self.assertEqual(shards.item_errors(u["metric"], item), [], u)
            self.assertTrue(all(e.startswith("disasm:0x") for e in u["evidence"]))
        fn = next(u for u in ups["VPH"] if u["metric"] == "functions")
        self.assertIn(f"disasm:0x{FVA:08x}", fn["evidence"])
        self.assertTrue(fn["note"].startswith("field-replace: 0xf42a0038 mask 0x00000070 shift 4"), fn["note"])
        # researched items are never overwritten
        self.assertEqual(fs.build_workers([good], ledger, {DEV: "VPH"},
                                          {("functions", f"0x{FVA:08x}"): "DECODED",
                                           ("registers", "0xf42a0038"): "CONTRACT"}), {})

    def test_fixture_written_for_audit(self):
        FIX.mkdir(parents=True, exist_ok=True)
        words = base_seq() + [ldr(2, 1), bfi(2, 0, 4, 3), str_(2, 1), BX_LR]
        out, _ = run(words, [(2, DEV), (4, DEV)])
        path = FIX / "fieldscan-field-replace.json"
        path.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        self.assertTrue(path.exists())



class DataSourceWording(unittest.TestCase):
    """Round 3: a RAM data source is a field of an argument/register, never ``mem@<insn VA>``."""

    def test_ram_field_source_is_named_after_its_base(self):
        out, _ = run(base_seq() + [ldr(2, 0, 4), str_(2, 1), BX_LR], [(3, DEV)])
        self.assertEqual(out["confidence"], "exact", out)
        self.assertEqual(out["accesses"][0]["variable"][0]["src"], "*arg0+0x4")
        note = fs._acc_note(out["accesses"][0])
        self.assertIn("*arg0+0x4[31:0]", note)
        self.assertNotIn("mem@", note)

    def test_two_loads_of_one_field_stay_distinct_values(self):
        words = base_seq() + [ldr(2, 0, 4), ldr(3, 0, 4), str_(2, 1), str_(3, 1, 4), BX_LR]
        out, _ = run(words, [(4, DEV), (5, DEV + 4)])
        srcs = {a["variable"][0]["src"] for a in out["accesses"]}
        self.assertEqual(srcs, {"*arg0+0x4"})
        self.assertEqual(len(out["accesses"]), 2)

    def test_multi_store_field_read_gives_each_store_its_own_register_bits(self):
        words = base_seq() + [ldr(2, 1), ubfx(3, 2, 16, 8), str_(3, 0, 0), and_i(4, 2, 3), str_(4, 0, 4), BX_LR]
        out, _ = run(words, [(2, DEV)])
        self.assertEqual(out["confidence"], "exact", out)
        note = fs._acc_note(out["accesses"][0])
        self.assertIn("store arg0+0x0 bits 0x000000ff from register bits 0x00ff0000", note)
        self.assertIn("store arg0+0x4 bits 0x00000003 from register bits 0x00000003", note)

if __name__ == "__main__":
    unittest.main()
