"""D2B: five av-cam sites whose unit or mode reaches the request through a register (E2807).

E2788 left out AllocNewWait sites "whose unit or mode is a register". At these four sites the
register's value is fixed by the code just before the call:

* ``0x130`` (``0x638d2d5a``) and ``0x2ad`` (``0x638c614a``) call AllocNewWait ``0x638e7830(ctx, unit,
  mode, out)`` right after an earlier AllocNewWait: ``mov r2, r0`` copies its result into the mode
  and the code only reaches the site when that result is 0 (``cmp r0, #0; bne.w`` / ``cbz r0``). So
  the mode is 0 and, as in E2791, the memory is placed at Open (``0x63940978(handle, 0, -1, out, 5)``).
* ``0xe1600`` (``0x6364fe5e``) is a literal unit for E2801's builder ``0x63c16054`` (mode ``r2 = 1``,
  ``r3 = 0``); its stack argument is the result of ``0x63c15e50`` and the test shows the grant does
  not depend on it.
* ``0x6193f`` (``0x63719876``) goes to E2795's ``0x637038a0(unit, r1, out, r3)`` (mode ``r3 | 1``) by
  ``moveq r0, r3`` (the other branch gives ``0x50b3f``); ``r1`` and ``r3`` are a result the code
  only lets through when it is 0 (``cmp r0, #0; bne.w``, ``mov r1, r0``, ``mov r3, r1``).
* ``0x32b`` (``0x638fd7e4``) goes to E2803's AllocUnitRendezvous wrapper ``0x63940c50(this, unit, key,
  count, [sp] flag, [sp+4] rule)`` with flag 0 and rule 5; the count is ``[sp, #0x2c]``, which the
  owner sets only to 1 or ``0x11`` (``movls``/``movhi`` on a global, or ``movs r1, #1``), and the key
  is a run-time value. The test shows the grant is the same for both counts and three keys/flags/rules.

For each site the test checks that no other branch in the owner function lands between the
instruction that fixes the register and the call.

Replay: as E2791 (AllocNewWait in mode 0 with E2788's declared ``DMM_RECEIVE_LOOP``, then Open),
E2801 (``0x63c16054``, stack argument 0 and ``0x12345678``), E2795 (``0x637038a0``, ``r1 = 0``) and
E2803 (``0x6394040c`` with the count as a parameter).

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import struct
import unittest

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d2b_avcam_mode0_open_grants as e2791
from tests import test_idtdmm_d2b_avcam_path_grants as e2780
from tests import test_idtdmm_d2b_avcam_rendezvous_grants as e2803
from tests import test_idtdmm_d2b_avcam_root_base_grants as e2783
from tests import test_idtdmm_d2b_avcam_sync_allocnew_fixed_grants as e2796
from tests import test_idtdmm_d2b_avcam_sync_allocnew_more_grants as e2795

WAIT, G, C, R = 0x638E7830, 0x63C16054, 0x637038A0, 0x63940C50
S = e2796.S

# unit -> (callee, owner, owner size, site, (first, last) of the window no other branch may enter,
#          key instructions, literal loads {address: value})
SITES = {
    0x130: (WAIT, 0x638D2D0C, 0x240, 0x638D2D5A, (0x638D2D4A, 0x638D2D5A),
            [(0x638D2D46, "bl", "#0x638e7830"), (0x638D2D4A, "mov", "r2, r0"), (0x638D2D4C, "cmp", "r0, #0"),
             (0x638D2D4E, "bne.w", "#0x638d2f22"), (0x638D2D52, "add", "r0, sp, #0xf8"),
             (0x638D2D54, "mov.w", "r1, #0x130"), (0x638D2D58, "add", "r3, sp, #0x238")], {}),
    0x2AD: (WAIT, 0x638C60FC, 0x1A8, 0x638C614A, (0x638C6134, 0x638C614A),
            [(0x638C6130, "bl", "#0x638e7830"), (0x638C6134, "mov", "r2, r0"), (0x638C6136, "cbz", "r0, #0x638c6142"),
             (0x638C6140, "b", "#0x638c6222"), (0x638C6142, "add", "r0, sp, #0xc"), (0x638C6144, "movw", "r1, #0x2ad"),
             (0x638C6148, "add", "r3, sp, #0xb0")], {}),
    0xE1600: (G, 0x6364FE34, 0x4A6, 0x6364FE5E, (0x6364FE54, 0x6364FE5E),
              [(0x6364FE54, "ldr", "r1, [pc, #0x27c]"), (0x6364FE56, "movs", "r2, #1"), (0x6364FE58, "movs", "r3, #0"),
               (0x6364FE5A, "str", "r0, [sp]"), (0x6364FE5C, "add", "r0, sp, #0x24")], {0x6364FE54: 0xE1600}),
    0x6193F: (C, 0x63719836, 0x36E, 0x63719876, (0x63719858, 0x63719876),
              [(0x63719858, "mov", "r1, r0"), (0x6371985A, "cmp", "r0, #0"), (0x6371985C, "bne.w", "#0x63719a92"),
               (0x63719864, "ldr", "r3, [pc, #0x268]"), (0x63719866, "ldr", "r2, [pc, #0x26c]"),
               (0x63719868, "cmp", "r0, #0"), (0x6371986A, "ite", "ne"), (0x6371986C, "movne", "r0, r2"),
               (0x6371986E, "moveq", "r0, r3"), (0x63719872, "mov", "r3, r1")], {0x63719864: 0x6193F, 0x63719866: 0x50B3F}),
    0x32B: (R, 0x638FD140, 0x1250, 0x638FD7E4, (0x638FD7D0, 0x638FD7E4),
            [(0x638FD7B4, "ite", "ls"), (0x638FD7B6, "movls", "r3, #0x11"), (0x638FD7B8, "movhi", "r3, #1"),
             (0x638FD7BA, "str", "r3, [sp, #0x2c]"), (0x638FD7BC, "b", "#0x638fd7c2"), (0x638FD7BE, "movs", "r1, #1"),
             (0x638FD7C0, "str", "r1, [sp, #0x2c]"), (0x638FD7D0, "movs", "r3, #0"), (0x638FD7D2, "movw", "r1, #0x32b"),
             (0x638FD7D6, "str", "r3, [sp]"), (0x638FD7D8, "adds", "r3, #5"), (0x638FD7DA, "str", "r3, [sp, #4]"),
             (0x638FD7DC, "ldr", "r3, [sp, #0x2c]"), (0x638FD7DE, "lsls", "r2, r0, #8"),
             (0x638FD7E0, "add.w", "r0, r4, #0x1c")], {}),
}
COUNT_STORES = {0x638FD7BA, 0x638FD7C0}   # the only writes of [sp, #0x2c] in 0x638fd140
RENDEZVOUS_VARIANTS = [(count, key, flag, rule) for count in (1, 0x11) for key, flag, rule in ((0x100, 0, 5), (0x200, 1, 5), (0x300, 0, 0))]
GRANTS = {0x130: (0x1A4E4000, 0x9C8000), 0x2AD: (0x11FBAC00, 0x7680), 0xE1600: (0x1098C700, 0x180),
          0x6193F: (0x3C000000, 0x1FA400), 0x32B: (0xFE060000, 0x10A400)}
NOT_BRANCHES = ("bl", "blx", "bic", "bics", "bfi", "bfc", "bx")


def _rendezvous(unit: int, key: int, count: int, flag: int, rule: int) -> dict:
    """E2803's replay of ``0x6394040c`` with the count as a parameter."""
    (mu, call_fn, _fns, stub_hits, _s, _r), _rev, _dmm = e2783._build_vm()
    out = s2d.SCRATCH + 0x1E000
    mu.mem_write(out, b"\0" * 0x80)
    mu.mem_write(e2803.CALL_SP + 4, struct.pack("<I", rule))   # the second stack argument
    stub_hits.clear()
    ret = call_fn(e2803.BODY | 1, unit, key, count, flag, stack4=out)
    raw = bytes(mu.mem_read(out, 0x30))
    n = raw[8]
    return {"ret": ret, "handle": struct.unpack_from("<H", raw, 4)[0], "n": n,
            "extents": [struct.unpack_from("<2I", raw, 0x10 + 8 * i) for i in range(min(n, 4))],
            "stub_hits": list(stub_hits)}


class TestIdtdmmD2bAvcamRegisterSiteGrants(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not s2d.HAVE_RUNTIME:
            raise unittest.SkipTest("Unicorn / pyelftools not installed")
        try:
            import capstone  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("Capstone not installed") from None
        if s2d._find_extracted_tar_root() is None:
            raise unittest.SkipTest("Local extracted ILCE-6400 2.00 firmware not present")
        cls.img = (s2d._find_extracted_tar_root() / "0700_part_image/dev/nflasha3_unpacked/av-cam.bin").read_bytes()
        cls.open = {u: e2791._alloc_then_open(u) for u in (0x130, 0x2AD)}
        cls.g = [e2796._replay(G, (S + 0x1C000, 0xE1600, 1, 0), stack4=st) for st in (0, 0x12345678)]
        cls.c = e2795._replay(0x6193F, C, 0)
        cls.r = [_rendezvous(0x32B, key, count, flag, rule) for count, key, flag, rule in RENDEZVOUS_VARIANTS]

    def test_sites(self):
        for unit, (callee, owner, size, site, (first, last), keys, literals) in SITES.items():
            insns = list(e2780._insns(self.img, owner, size))
            by_addr = {i.address: (i.mnemonic, i.op_str) for i in insns}
            self.assertEqual(by_addr[site], ("bl", f"#{callee:#x}"), hex(unit))
            for addr, mnemonic, op_str in keys:
                self.assertEqual(by_addr[addr], (mnemonic, op_str), (hex(unit), hex(addr)))
            for addr, value in literals.items():
                lit = ((addr + 4) & ~3) + int(by_addr[addr][1].split("#")[1].rstrip("]"), 16)
                self.assertEqual(struct.unpack_from("<I", self.img, lit - s2d.ORIL_BASE)[0], value, hex(addr))
            known = {a for a, m, _o in keys if m.startswith(("b", "cb")) and m not in NOT_BRANCHES}
            for i in insns:
                mnemonic = i.mnemonic.split(".")[0]
                if not mnemonic.startswith(("b", "cb")) or mnemonic in NOT_BRANCHES or i.address in known:
                    continue
                if "#" in i.op_str:
                    target = int(i.op_str.split("#")[-1], 16)
                    self.assertFalse(first < target <= last, (hex(unit), hex(i.address), i.mnemonic, i.op_str))

    def test_rendezvous_count_is_stored_only_as_1_or_0x11(self):
        _c, owner, size, *_r = SITES[0x32B]
        stores = {i.address for i in e2780._insns(self.img, owner, size)
                  if i.mnemonic.startswith("str") and i.op_str.endswith("[sp, #0x2c]")}
        self.assertEqual(stores, COUNT_STORES)

    def test_rendezvous_grant_does_not_depend_on_count_key_flag_or_rule(self):
        for variant, run in zip(RENDEZVOUS_VARIANTS, self.r):
            self.assertEqual((run["ret"], run["handle"], run["n"], run["extents"]), (0, 0x0403, 1, [GRANTS[0x32B]]), variant)
            self.assertEqual(run["stub_hits"], [], variant)

    def test_mode_0_units_open(self):
        for unit in (0x130, 0x2AD):
            run = self.open[unit]
            self.assertEqual((run["alloc"]["ret"], run["alloc"]["status"], run["alloc"]["n"]), (0, 0x8001, 0), hex(unit))
            self.assertEqual((run["ret"], run["status"], run["n"], run["extents"]), (0, 0x8005, 1, [GRANTS[unit]]), hex(unit))
            self.assertEqual(run["stub_hits"], [], hex(unit))

    def test_builder_grant_does_not_depend_on_the_stack_argument(self):
        for run in self.g:
            self.assertEqual(run["ret"], 0)
            self.assertEqual(run["replies"], [(0x0061003C, 0x8001, 0x0403, 1, 0xE1600, GRANTS[0xE1600])])
            self.assertEqual(run["stub_hits"], [])

    def test_wrapper_grant(self):
        run = self.c
        self.assertEqual((run["ret"], run["unit"], run["n"], run["extent"]), (0, 0x6193F, 1, GRANTS[0x6193F]))
        self.assertEqual(run["stub_hits"], [])


if __name__ == "__main__":
    unittest.main()
