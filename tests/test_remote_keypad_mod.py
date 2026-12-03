"""Offline tests for the Remote Keypad guard (mods/remote_keypad, ILCE-6400 FW 2.00 8.2.5.7, E0820).

Covers:
1. The table in ``ctrl2key.S`` against the pinned assembled body (158 B, our code only): same rows,
   the nine new codes 0xD2F1-0xD2FA (no 0xD2F4) send the remote indices ``gen_patch.KEYS`` writes
   into the heap table, no new code sends KEY_REMOTE_FORMAT 0x2E, every stock row is kept
   (always runs).
2. ``gen_patch.KEYS``: the heap slots taken over never carry an index libInfraRemote sends on stock,
   and indices 0x1A-0x1F do not exist in the stock table, so a stale text patch after a reconnect
   sends nothing (always runs). A library with another hash is refused.
3. The assembler output equals the pinned body (skipped unless ``arm-linux-gnueabi-as`` exists).
4. Real library (skipped unless the retail ``libInfraRemote.so`` is unpacked under
   ``firmware/extracted_a6400/`` or named by ``BIONZ_LIBINFRAREMOTE``): the generated header has the
   pinned hash, and Unicorn runs Sony's ``CtrlCode2InputKey`` and the replacement for all 65,536
   codes x 6 values: the only differences are the nine new codes, where stock returns 0.
"""
from __future__ import annotations

import hashlib
import importlib.util
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from project_paths import PROJECT_ROOT

MOD_DIR = PROJECT_ROOT / "mods/remote_keypad"
LIB_PATH = Path(os.environ.get("BIONZ_LIBINFRAREMOTE") or (
    PROJECT_ROOT
    / "firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libInfraRemote.so"
))
LIB_SHA = "5e4685fb86497a25eaa13e4427a81a1de6c2bd4c5c3088c33166db641ff1662b"
# arm-linux-gnueabi-as -mcpu=cortex-a5 -mthumb ctrl2key.S; objcopy -O binary -j .text (GNU binutils 2.46, E0820)
C2K_NEW = bytes.fromhex(
    "80b27a4612f11e0232f8043b43b18342fad112f8020c0029c8bf12f8010c704700207047"
    "075008091050030400d206070dd20f101ed20a0bc1d20d0dc2d20e0ec3d20101c4d20202"
    "c8d21414c9d20505cbd22020ccd22020cdd22121ced22222cfd22323d0d22424d1d22525"
    "d2d22727d3d22828d9d22929f1d21a1af2d21b1bf3d21c1cf5d21d1df6d21e1ef7d21f1f"
    "f8d21313f9d21515fad226260000"
)
C2K_NEW_SHA = "a4328d3530b27da979b51ac471afc44e22b6b2080babad6e86911a27bd30c4dc"
KP_PATCH_H_SHA = "dde0736500b00e148f3ae51229cb2cceebb704fa4f0130a0954d6f969a6fd601"
NEW_CODES = {0xD2F1: "MENU", 0xD2F2: "Fn", 0xD2F3: "C1", 0xD2F5: "ENTER", 0xD2F6: "PLAY",
             0xD2F7: "UP", 0xD2F8: "DOWN", 0xD2F9: "LEFT", 0xD2FA: "RIGHT"}
KEY_REMOTE_FORMAT = 0x2E
ROW_RE = re.compile(r"\.hword\s+0x([0-9A-Fa-f]+);\s*\.byte\s+0x([0-9A-Fa-f]+),\s*0x([0-9A-Fa-f]+)")


def _load(name):
    spec = importlib.util.spec_from_file_location(f"remote_keypad_{name}", MOD_DIR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def source_rows():
    text = (MOD_DIR / "ctrl2key.S").read_text()
    return [(int(c, 16), int(a, 16), int(b, 16)) for c, a, b in ROW_RE.findall(text)]


def body_rows(body):
    """Decode the table of the assembled body: 4-byte rows from the end, up to the 0 terminator."""
    assert body[-2:] == b"\x00\x00"
    n = len(source_rows())
    start = len(body) - 2 - 4 * n
    rows = []
    for i in range(n):
        r = body[start + 4 * i:start + 4 * i + 4]
        rows.append((int.from_bytes(r[:2], "little"), r[2], r[3]))
    return start, rows


class TableTests(unittest.TestCase):
    def test_pinned_body_hash_and_size(self):
        self.assertEqual(hashlib.sha256(C2K_NEW).hexdigest(), C2K_NEW_SHA)
        gen = _load("gen_patch")
        self.assertEqual(len(C2K_NEW), 158)
        self.assertLessEqual(len(C2K_NEW), gen.C2K_SIZE)

    def test_source_table_equals_pinned_body(self):
        start, rows = body_rows(C2K_NEW)
        self.assertEqual(rows, source_rows())
        self.assertEqual(start % 2, 0)  # halfword-aligned rows

    def test_new_codes_send_the_keys_gen_patch_writes(self):
        gen = _load("gen_patch")
        by_name = {name.upper(): idx for name, idx, _, _ in gen.KEYS}
        new = {c: (a, b) for c, a, b in source_rows() if 0xD2F1 <= c <= 0xD2FA}
        self.assertEqual(set(new), set(NEW_CODES))
        self.assertNotIn(0xD2F4, new)  # C2 is not mapped in v2
        for code, (low, high) in new.items():
            self.assertEqual(low, high, hex(code))  # one index for every value
            self.assertEqual(low, by_name[NEW_CODES[code].upper()], hex(code))
            self.assertNotEqual(low, KEY_REMOTE_FORMAT)

    def test_stock_rows_kept(self):
        stock = [r for r in source_rows() if not 0xD2F1 <= r[0] <= 0xD2FA]
        self.assertEqual(len(stock), 21)
        self.assertEqual(len({c for c, _, _ in source_rows()}), len(source_rows()))  # no duplicate code
        self.assertIn((0xD2C1, 0x0D, 0x0D), stock)  # S1
        self.assertIn((0xD2CD, 0x21, 0x21), stock)  # remote up (stock arrows unchanged)
        self.assertTrue(all(idx != KEY_REMOTE_FORMAT for _, a, b in stock for idx in (a, b)))


class SlotTests(unittest.TestCase):
    def test_taken_slots_are_never_sent_on_stock(self):
        gen = _load("gen_patch")
        slots = [slot for _, _, _, slot in gen.KEYS]
        self.assertEqual(len(set(slots)), len(slots))
        stock_table = {gen.stock_index(s) for s in range(gen.TBL_COUNT)}
        self.assertEqual(len(stock_table), gen.TBL_COUNT)
        for name, idx, _, slot in gen.KEYS:
            self.assertLess(slot, gen.TBL_COUNT)
            self.assertNotIn(gen.stock_index(slot), gen.SENT_ON_STOCK, name)
            if 0x1A <= idx <= 0x1F:
                self.assertNotIn(idx, stock_table, name)  # stale text patch sends nothing
            else:
                self.assertEqual(gen.stock_index(slot), idx, name)  # keeps its slot, new body key
        self.assertIn(KEY_REMOTE_FORMAT, gen.SENT_ON_STOCK)

    def test_other_library_refused(self):
        gen = _load("gen_patch")
        with self.assertRaises(AssertionError):
            gen.check_inputs(bytes(0x10000), C2K_NEW)


@unittest.skipUnless(shutil.which("arm-linux-gnueabi-as") and shutil.which("arm-linux-gnueabi-objcopy"),
                     "arm-linux-gnueabi binutils not installed")
class AssemblerTests(unittest.TestCase):
    def test_assembled_body_equals_pinned(self):
        with tempfile.TemporaryDirectory() as tmp:
            obj, out = Path(tmp) / "c2k.o", Path(tmp) / "c2k.bin"
            subprocess.run(["arm-linux-gnueabi-as", "-mcpu=cortex-a5", "-mthumb",
                            str(MOD_DIR / "ctrl2key.S"), "-o", str(obj)], check=True)
            subprocess.run(["arm-linux-gnueabi-objcopy", "-O", "binary", "-j", ".text",
                            str(obj), str(out)], check=True)
            self.assertEqual(out.read_bytes(), C2K_NEW)


@unittest.skipUnless(LIB_PATH.is_file(), "retail libInfraRemote.so not unpacked")
class RealLibraryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = LIB_PATH.read_bytes()
        if hashlib.sha256(cls.lib).hexdigest() != LIB_SHA:
            raise unittest.SkipTest("libInfraRemote.so is not the ILCE-6400 2.00 (8.2.5.7) build")

    def test_header_matches_pinned_build(self):
        header = _load("gen_patch").render_header(self.lib, C2K_NEW)
        self.assertEqual(hashlib.sha256(header.encode()).hexdigest(), KP_PATCH_H_SHA)

    def test_unicorn_every_code_and_value(self):
        verify = _load("verify_c2k")
        nonzero, diffs = verify.compare(self.lib, C2K_NEW)
        self.assertEqual(nonzero, 21 * len(verify.VALUES))
        self.assertTrue(verify.passes(diffs))
        self.assertEqual({d[0] for d in diffs}, set(NEW_CODES))
        self.assertEqual(len(diffs), len(NEW_CODES) * len(verify.VALUES))

    def test_mutated_body_fails(self):
        verify = _load("verify_c2k")
        start, _ = body_rows(C2K_NEW)
        bad = bytearray(C2K_NEW)
        bad[start + 2 + 4 * 5] ^= 0x01  # S1 index 0x0D -> 0x0C when value <= 0
        _, diffs = verify.compare(self.lib, bytes(bad))
        self.assertFalse(verify.passes(diffs))


if __name__ == "__main__":
    unittest.main()
