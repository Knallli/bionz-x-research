"""Cortex-A5 Thumb Unicorn tests for the ILCE-7RM4A 1.13 builds of the av-cam RAM mods.

Each mod is built for ``ilce_7rm4a`` from source and its own ARM code runs against the retail
ILCE-7RM4A 1.13 ``av-cam.bin`` (``39103_07.2026013101``, SHA-256 ``44e0c17b...``), which is mapped
where LIRO loads it (VA ``0x635C6000``, PA = VA - ``0x60000000``). ``/dev/mem`` ``mmap2`` calls
return the matching window of that image, so every address the mod checks or writes is the real
1.13 one.

Skipped unless the image is staged (it is never committed)::

    ILCE7RM4A_AVCAM=<.../nflasha3_unpacked/av-cam.bin> python -m unittest tests.test_ilce7rm4a_avcam_mods

and unless ``arm-linux-gnueabi-gcc`` is on ``PATH`` (the mods are built, not committed).
"""
from __future__ import annotations

import hashlib
import os
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

try:
    import unicorn as uc
    from unicorn import arm_const as A
except ImportError:  # pragma: no cover - optional dependency
    uc = None

from project_paths import PROJECT_ROOT

AVCAM_SHA = "44e0c17bde9477fca8e2b3b6c2b0c93f309491a78134a4ec230dceeecb9c49fa"
B = 0x635C6000
VA2PA = 0x60000000
MOD_BASE = 0x40AB3000
STOP = 0x3F000000
STACK = 0x20000000

_CACHE: dict[str, object] = {}


def _image() -> bytes:
    if "img" not in _CACHE:
        if uc is None:
            raise unittest.SkipTest("unicorn not installed")
        path = os.environ.get("ILCE7RM4A_AVCAM")
        if not path or not Path(path).is_file():
            raise unittest.SkipTest("ILCE7RM4A_AVCAM (1.13 av-cam.bin) not staged")
        img = Path(path).read_bytes()
        if hashlib.sha256(img).hexdigest() != AVCAM_SHA:
            raise AssertionError("ILCE7RM4A_AVCAM is not the 1.13 retail av-cam.bin")
        _CACHE["img"] = img
    return _CACHE["img"]  # type: ignore[return-value]


def build(script: str, out_name: str, mod_file: str, *args: str) -> bytes:
    """Build one mod for the 7RM4A and return the package bytes (cached per test run)."""
    key = f"{script}|{args}"
    if key not in _CACHE:
        if shutil.which("arm-linux-gnueabi-gcc") is None:
            raise unittest.SkipTest("arm-linux-gnueabi-gcc not on PATH")
        out = Path(tempfile.mkdtemp(prefix=f"a7rm4a-{out_name}-"))
        subprocess.run(["bash", str(PROJECT_ROOT / script), str(out), *args], check=True,
                       cwd=PROJECT_ROOT, stdout=subprocess.DEVNULL)
        _CACHE[key] = (out / mod_file).read_bytes()
    return _CACHE[key]  # type: ignore[return-value]


def mod_parts(blob: bytes):
    magic, ver, flags, _name, code_sz, _fnv, bss, on_off, off_off, hooks = struct.unpack_from(
        "<III32s6I", blob, 0
    )
    assert magic == 0x444F4D53 and ver == 2 and hooks == 0, (hex(magic), ver, hooks)
    return blob[68 : 68 + code_sz], bss, on_off, off_off, flags


def smnu_cfg_off(blob: bytes) -> int:
    """Entry offset of the SMNU (configurable mod) cfg callback."""
    code_sz = struct.unpack_from("<I", blob, 44)[0]
    sm_magic, _cnt, _bss_off, _r, cfg_off = struct.unpack_from("<IBBHI", blob, 68 + code_sz)
    assert sm_magic == 0x554E4D53
    return cfg_off


class Machine:
    """The mod's ON/OFF entry points on the 1.13 image, with a minimal Linux syscall model."""

    ANON = 0x30000000  # anonymous mmap arena

    def __init__(self, blob: bytes, log_name: str, extra_ram: tuple[tuple[int, int], ...] = (),
                 files: dict[str, bytes] | None = None):
        image = _image()
        self.files = dict(files or {})       # path -> content
        self.inode = {p: i + 100 for i, p in enumerate(self.files)}
        self.mounts: dict[str, str] = {}     # bind mounts: dst -> src
        self.fpos: dict[int, list] = {}      # fd -> [path, pos, writable]
        self.anon_next = self.ANON
        self.code, self.bss, self.on_off, self.off_off, self.flags = mod_parts(blob)
        self.log_path = f"/tmp_bt/mods/{log_name}"
        mu = self.mu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB)
        self.img_size = (len(image) + 0xFFF) & ~0xFFF
        mu.mem_map(B, self.img_size)
        mu.mem_write(B, image)
        self.windows = [(B, B + self.img_size)]
        for va, size in extra_ram:  # zero-filled RAM past the image (LIRO .bss)
            mu.mem_map(va, size)
            self.windows.append((va, va + size))
        mu.mem_map(MOD_BASE, (len(self.code) + self.bss + 0x1FFF) & ~0xFFF)
        mu.mem_write(MOD_BASE, self.code)
        mu.mem_map(STOP, 0x1000)
        mu.mem_map(STACK, 0x100000)
        mu.mem_map(self.ANON, 0x100000)
        self.log = b""
        self.fds: dict[int, str] = {}
        self.next_fd = 3
        self.opened: list[str] = []
        self.mapped: list[int] = []
        self.writes: list[tuple[int, int]] = []
        mu.hook_add(uc.UC_HOOK_INTR, self._svc)
        for lo, hi in self.windows:
            mu.hook_add(uc.UC_HOOK_MEM_WRITE, self._on_write, begin=lo, end=hi - 1)

    def _on_write(self, _mu, _access, address, size, _value, _ud) -> None:
        self.writes.append((address, size))

    def _svc(self, mu, _intno, _ud):
        nr = mu.reg_read(A.UC_ARM_REG_R7)
        a = [mu.reg_read(r) for r in (A.UC_ARM_REG_R0, A.UC_ARM_REG_R1, A.UC_ARM_REG_R2,
                                      A.UC_ARM_REG_R3, A.UC_ARM_REG_R4, A.UC_ARM_REG_R5)]
        ret = 0
        if nr == 5:  # open
            path = bytes(mu.mem_read(a[0], 96)).split(b"\0")[0].decode()
            self.opened.append(path)
            if path in ("/dev/mem", self.log_path):
                ret = self.next_fd
                self.fds[ret] = path
                self.next_fd += 1
            elif path in self.files or (a[1] & 0x40 and path.startswith("/tmp_bt/")):
                if a[1] & 0x200 or path not in self.files:  # O_TRUNC / O_CREAT
                    self.files[path] = b""
                    self.inode.setdefault(path, len(self.inode) + 100)
                ret = self.next_fd
                self.fds[ret] = path
                self.fpos[ret] = [path, 0]
                self.next_fd += 1
            else:
                ret = -2
        elif nr == 3:  # read
            path, pos = self.fpos[a[0]]
            data = self.files[self.mounts.get(path, path)][pos:pos + a[2]]
            mu.mem_write(a[1], data)
            self.fpos[a[0]][1] += len(data)
            ret = len(data)
        elif nr == 4:  # write
            data = bytes(mu.mem_read(a[1], a[2]))
            if self.fds.get(a[0]) == self.log_path:
                self.log += data
            elif a[0] in self.fpos:
                path = self.fpos[a[0]][0]
                self.files[path] += data
            ret = a[2]
        elif nr == 6:  # close
            self.fds.pop(a[0], None)
            self.fpos.pop(a[0], None)
        elif nr == 39:  # mkdir
            ret = 0
        elif nr == 195:  # stat64: st_dev, inode (words 0/1, 24/25)
            path = bytes(mu.mem_read(a[0], 96)).split(b"\0")[0].decode()
            real = self.mounts.get(path, path)
            if real not in self.files:
                ret = -2
            else:
                st = [0] * 26
                st[0], st[24] = 0x0801, self.inode[real]
                mu.mem_write(a[1], struct.pack("<26I", *st))
        elif nr == 21:  # mount (bind only)
            src = bytes(mu.mem_read(a[0], 96)).split(b"\0")[0].decode()
            dst = bytes(mu.mem_read(a[1], 96)).split(b"\0")[0].decode()
            assert a[3] == 4096, "only MS_BIND"
            self.mounts[dst] = src
        elif nr == 52:  # umount2
            dst = bytes(mu.mem_read(a[0], 96)).split(b"\0")[0].decode()
            ret = 0 if self.mounts.pop(dst, None) else -22
        elif nr == 192 and a[4] == 0xFFFFFFFF:  # anonymous mmap2
            ret = self.anon_next
            self.anon_next += (a[1] + 0xFFF) & ~0xFFF
        elif nr == 192:  # mmap2
            assert self.fds.get(a[4]) == "/dev/mem", "mmap2 on something other than /dev/mem"
            va = (a[5] << 12) + VA2PA
            self.mapped.append(a[5] << 12)
            ret = va if any(lo <= va and va + a[1] <= hi for lo, hi in self.windows) else -22
        elif nr in (91, 125, 983042):  # munmap, mprotect, cacheflush
            ret = 0
        else:
            raise AssertionError(f"unexpected syscall {nr}")
        mu.reg_write(A.UC_ARM_REG_R0, ret & 0xFFFFFFFF)

    def _call(self, off: int, reason: int) -> str:
        before = len(self.log)
        mu = self.mu
        mu.reg_write(A.UC_ARM_REG_R0, reason)
        mu.reg_write(A.UC_ARM_REG_SP, STACK + 0xF0000)
        mu.reg_write(A.UC_ARM_REG_LR, STOP | 1)
        mu.emu_start((MOD_BASE + off) | 1, STOP, count=20_000_000)
        assert mu.reg_read(A.UC_ARM_REG_PC) == STOP
        return self.log[before:].decode(errors="replace")

    def on(self) -> str:
        return self._call(self.on_off, 1)

    def off(self) -> str:
        return self._call(self.off_off, 0)

    def cfg(self, cfg_off: int) -> str:
        return self._call(cfg_off, 2)

    def set_bss(self, off: int, data: bytes) -> None:
        self.mu.mem_write(MOD_BASE + len(self.code) + off, data)

    def bss_words(self, off: int, n: int) -> tuple[int, ...]:
        return struct.unpack(f"<{n}I", self.mu.mem_read(MOD_BASE + len(self.code) + off, 4 * n))

    def read(self, va: int, n: int) -> bytes:
        return bytes(self.mu.mem_read(va, n))

    def write(self, va: int, data: bytes) -> None:
        self.mu.mem_write(va, data)

    def image(self) -> bytes:
        return self.read(B, len(_image()))


def diff_words(a: bytes, b: bytes) -> list[int]:
    """VAs of the 32-bit words that differ between two copies of the image."""
    n = min(len(a), len(b)) // 4
    wa, wb = struct.unpack_from(f"<{n}I", a), struct.unpack_from(f"<{n}I", b)
    return [B + 4 * i for i in range(n) if wa[i] != wb[i]]


# --------------------------------------------------------------------------------------------
# SLog3Ext: EC record 31 (S-Log3), u32 knots like the ILCE-6400
# --------------------------------------------------------------------------------------------
SL3_REC31 = 0x63EB41FC
SL3_SLOT63 = 0x64648EC0
SL3_EXT = [816, 828, 839, 849, 858, 867, 874, 882]


class TestSLog3ExtIlce7rm4a(unittest.TestCase):
    def setUp(self) -> None:
        self.blob = build("mods/slog3_ext/build_wsl.sh", "slog3", "SLog3Ext.mod",
                          "-DTARGET_ILCE7RM4A_113=1")
        self.m = Machine(self.blob, "slog3_ext.log")

    def test_static_sites(self) -> None:
        img = _image()
        self.assertEqual(struct.unpack_from("<I", img, SL3_SLOT63 - B)[0], SL3_REC31)
        rec = struct.unpack_from("<105I", img, SL3_REC31 - B)
        self.assertEqual(rec[88:96], (803 << 6,) * 8)
        self.assertEqual(rec[96:105], (3, 3, 4, 4, 3, 3, 3, 4, 3))

    def test_on_writes_only_the_top_eight_knots_off_restores(self) -> None:
        stock = self.m.image()
        log = self.m.on()
        self.assertIn("st=ok", log)
        after = self.m.image()
        changed = diff_words(stock, after)
        self.assertEqual(changed, [SL3_REC31 + 4 * k for k in range(88, 96)])
        rec = struct.unpack_from("<105I", after, SL3_REC31 - B)
        self.assertEqual([w >> 6 for w in rec[88:96]], SL3_EXT)
        self.assertIn("st=", self.m.on())  # second ON is a no-op
        self.assertEqual(self.m.image(), after)
        self.m.off()
        self.assertEqual(self.m.image(), stock)

    def test_refuses_a_changed_record(self) -> None:
        self.m.write(SL3_REC31 + 10 * 4, struct.pack("<I", 0x1234))
        before = self.m.image()
        log = self.m.on()
        self.assertIn("err=", log)
        self.assertEqual(self.m.image(), before)

    def test_refuses_a_wrong_slot(self) -> None:
        self.m.write(SL3_SLOT63, struct.pack("<I", SL3_REC31 + 4))
        before = self.m.image()
        self.assertIn("err=", self.m.on())
        self.assertEqual(self.m.image(), before)

    def test_only_dev_mem_and_log(self) -> None:
        self.m.on()
        self.m.off()
        self.assertTrue(set(self.m.opened) <= {"/dev/mem", "/tmp_bt/mods/slog3_ext.log"}, self.m.opened)


# --------------------------------------------------------------------------------------------
# BitrateBoost: config_start_param_avc (stride 0x64), rows 0/1/4 = 4K, 10..14 = HD
# --------------------------------------------------------------------------------------------
BB_ROW0 = 0x63E96244
BB_STRIDE = 0x64
K4_TIERS = [(0x00172068, 0x2FAE, 0x31974), (0x0022B09C, 0x4785, 0x4A62E),
            (0x002E40D1, 0x5F5D, 0x632E9), (0x003780FB, 0x726F, 0x7704B)]


class TestBitrateBoostIlce7rm4a(unittest.TestCase):
    def setUp(self) -> None:
        self.blob = build("mods/bitrate_boost/build_wsl.sh", "bb", "BitrateBoost.mod",
                          "-DTARGET_ILCE7RM4A_113=1")
        self.cfg_off = smnu_cfg_off(self.blob)

    def test_static_table(self) -> None:
        img = _image()
        for r in (0, 1, 4):
            self.assertEqual(struct.unpack_from("<I", img, BB_ROW0 + r * BB_STRIDE + 4 - B)[0], 0x08700F00)
        for r in range(10, 15):
            self.assertEqual(struct.unpack_from("<I", img, BB_ROW0 + r * BB_STRIDE + 4 - B)[0], 0x04380780)

    def test_all_configs_write_only_the_table_and_off_restores(self) -> None:
        import itertools
        lo, hi = BB_ROW0, BB_ROW0 + 15 * BB_STRIDE
        for hd_c, tier, sl_c, gop in itertools.product((0, 1), range(4), (0, 1), range(3)):
            with self.subTest(hd=hd_c, tier=tier, sl=sl_c, gop=gop):
                m = Machine(self.blob, "bitrate_boost.log")
                stock = m.image()
                m.set_bss(4, bytes([hd_c, tier, sl_c, gop]))
                log = m.on()
                self.assertIn(" st=ok ", log, log)
                after = m.image()
                changed = diff_words(stock, after)
                self.assertTrue(all(lo <= va < hi for va in changed), [hex(v) for v in changed])
                for r in (0, 1, 4):
                    tgt, peak, cpb = struct.unpack_from("<I4xI4xI", after, BB_ROW0 + r * BB_STRIDE + 0x38 - B)
                    self.assertEqual((tgt, peak, cpb), K4_TIERS[tier])
                hd_tgt = struct.unpack_from("<I", after, BB_ROW0 + 10 * BB_STRIDE + 0x38 - B)[0]
                self.assertEqual(hd_tgt, 0x00172068 if hd_c == 0 else 0x000BEBC1)
                self.assertIn(" st=ok ", m.off())
                self.assertEqual(m.image(), stock)

    def test_cfg_change_while_on(self) -> None:
        m = Machine(self.blob, "bitrate_boost.log")
        stock = m.image()
        m.set_bss(4, bytes([0, 1, 0, 0]))
        self.assertIn(" st=ok ", m.on())
        m.set_bss(4, bytes([1, 3, 1, 2]))
        self.assertIn("BB_ON rsn=2", m.cfg(self.cfg_off))
        m.off()
        self.assertEqual(m.image(), stock)

    def test_refuses_a_foreign_word(self) -> None:
        m = Machine(self.blob, "bitrate_boost.log")
        m.write(BB_ROW0 + 10 * BB_STRIDE + 0x38, struct.pack("<I", 0x12345678))
        before = m.image()
        m.set_bss(4, bytes([0, 2, 1, 1]))
        log = m.on()
        self.assertNotIn(" st=ok ", log)
        self.assertEqual(m.image(), before)


# --------------------------------------------------------------------------------------------
# Arrivederci (curve only): the 96 knots of EC record 31
# --------------------------------------------------------------------------------------------
class TestArrivederciIlce7rm4a(unittest.TestCase):
    def setUp(self) -> None:
        self.blob = build("mods/arri_isp/arrivederci/build_v3_wsl.sh", "arri", "Arrivederci.mod",
                          "--from-v5-mod", "--target", "ilce_7rm4a")

    def test_on_writes_only_the_96_knots_off_restores(self) -> None:
        m = Machine(self.blob, "arrivederci.log")
        stock = m.image()
        log = m.on()
        self.assertIn("gamma=w", log, log)
        after = m.image()
        changed = diff_words(stock, after)
        self.assertTrue(changed)
        self.assertTrue(all(SL3_REC31 <= va < SL3_REC31 + 96 * 4 for va in changed),
                        [hex(v) for v in changed])
        self.assertIn("gamma=a", m.on())  # already applied
        log = m.off()
        self.assertIn("gamma=w", log, log)
        self.assertEqual(m.image(), stock)

    def test_foreign_curve_is_left_alone(self) -> None:
        m = Machine(self.blob, "arrivederci.log")
        m.write(SL3_REC31 + 4 * 20, struct.pack("<I", 0x4242))
        before = m.image()
        self.assertIn("gamma=x", m.on())
        self.assertEqual(m.image(), before)


# --------------------------------------------------------------------------------------------
# MovieNR: NR working copy (CamShadow 0x3002E/0x300D7) redirected to its Backup RAM live copy
# --------------------------------------------------------------------------------------------
NR_WORK = 0x6441ED1C
NR_GOT = 0x6467EFF4
CS_PTR = 0x64623888
CS_IS_PAL = 0x6456D7CB
BK_VA = 0x62E80000
BK_NTSC, BK_PAL, NR_LEN = 0x3C5A8, 0x50F34, 0x3100
NR_OPT_OFF = 140


def _bk4() -> bytes:
    path = os.environ.get("ILCE7RM4A_BK4")
    if not path or not Path(path).is_file():
        raise unittest.SkipTest("ILCE7RM4A_BK4 (a 1.13 0110_backup preset) not staged")
    return Path(path).read_bytes()


class TestMovieNrIlce7rm4a(unittest.TestCase):
    def setUp(self) -> None:
        self.blob = build("mods/movie_nr/build_wsl.sh", "mnr", "MovieNR.mod", "-DTARGET_ILCE7RM4A_113=1")
        self.cfg_off = smnu_cfg_off(self.blob)
        bk = _bk4()
        self.assertEqual(struct.unpack_from("<I", bk, 0)[0], 0x02E80000)  # BK4 RAM image magic

    def machine(self, pal: int = 0) -> Machine:
        bk = _bk4()
        m = Machine(self.blob, "movie_nr.log", extra_ram=((BK_VA, (len(bk) + 0xFFF) & ~0xFFF),))
        m.write(BK_VA, bk)
        live = BK_PAL if pal else BK_NTSC
        m.write(NR_WORK, bk[live:live + NR_LEN])  # what CamShadow loads at boot
        m.write(CS_IS_PAL, bytes([pal]))
        return m

    def test_static_sites(self) -> None:
        img = _image()
        self.assertEqual(struct.unpack_from("<I", img, NR_GOT - B)[0], NR_WORK)
        self.assertEqual(struct.unpack_from("<I", img, CS_PTR - B)[0], NR_WORK)
        self.assertEqual(struct.unpack_from("<I", img, 0x64623314 - B)[0], 0x0003002E)
        self.assertEqual(struct.unpack_from("<I", img, 0x646235C8 - B)[0], 0x000300D7)

    def _run(self, pal: int, mov: int, stl: int) -> None:
        m = self.machine(pal)
        bk_before = m.read(BK_VA, 0x60000)
        stock = m.image()
        m.set_bss(NR_OPT_OFF, bytes([mov, stl]))
        log = m.on()
        self.assertIn("st=ok", log, log)
        live_va = BK_VA + (BK_PAL if pal else BK_NTSC)
        self.assertEqual(struct.unpack("<I", m.read(CS_PTR, 4))[0], live_va)
        after = m.image()
        work = m.read(NR_WORK, NR_LEN)
        allowed = {CS_PTR}
        if mov == 0:
            self.assertEqual(work[0:6], b"\0" * 6)
            allowed |= {NR_WORK, NR_WORK + 4}
        else:
            self.assertEqual(work[0:6], stock[NR_WORK - B:NR_WORK - B + 6])
        if stl == 1:
            self.assertEqual(work[0xA60:0xA66], b"\0" * 6)
            for k, t in enumerate((0x1B00, 0x1B10, 0x1B20, 0x1B30, 0x1B40)):
                want = 0 if k < 2 else 0xFFFF
                self.assertEqual(struct.unpack_from("<8H", work, t), (want,) * 8)
                allowed |= {NR_WORK + t + 4 * j for j in range(4)}
            allowed |= {NR_WORK + 0xA60, NR_WORK + 0xA64}
            self.assertEqual(work[0x2FA0:0x2FB0], stock[NR_WORK - B + 0x2FA0:NR_WORK - B + 0x2FB0])
        changed = diff_words(stock, after)
        self.assertTrue(set(changed) <= allowed, [hex(v) for v in changed])
        self.assertEqual(m.read(BK_VA, 0x60000), bk_before)  # Backup RAM is never written
        self.assertIn("st=ok", m.off())
        self.assertEqual(m.image(), stock)

    def test_on_off_all_options_ntsc_and_pal(self) -> None:
        for pal in (0, 1):
            for mov in (0, 1):
                for stl in (0, 1):
                    with self.subTest(pal=pal, mov=mov, stl=stl):
                        self._run(pal, mov, stl)

    def test_work_copy_out_of_sync_blocks(self) -> None:
        m = self.machine()
        m.write(NR_WORK + 0x100, b"\x55")
        before = m.image()
        self.assertNotIn("st=ok", m.on())
        self.assertEqual(m.image(), before)

    def test_bad_pal_byte_blocks(self) -> None:
        m = self.machine()
        m.write(CS_IS_PAL, b"\x02")
        before = m.image()
        self.assertNotIn("st=ok", m.on())
        self.assertEqual(m.image(), before)


# --------------------------------------------------------------------------------------------
# Cine422: AVC rows + create_ch (no 1080p bypass mode), DCV bind-mount, Movie NR block 1
# --------------------------------------------------------------------------------------------
CH_4K = 0x63E9ABE4
CH_HD = 0x63E9AD74
DCV_NAMES = ("dcv_psf_table_movie.bin", "dcv_psf_table_movie_4k.bin", "dcv_psf_table_movie_bayer.bin")


def _sabin() -> dict[str, bytes]:
    d = os.environ.get("ILCE7RM4A_SABIN")
    if not d or not Path(d).is_dir():
        raise unittest.SkipTest("ILCE7RM4A_SABIN (1.13 nflasha15 sabin/) not staged")
    return {f"/usr/sabin/{n}": (Path(d) / n).read_bytes() for n in DCV_NAMES}


class TestCine422Ilce7rm4a(unittest.TestCase):
    def setUp(self) -> None:
        self.blob = build("mods/cine422/build_wsl.sh", "c422", "Cine422.mod", "--target", "ilce_7rm4a")
        self.cfg_off = smnu_cfg_off(self.blob)

    def machine(self) -> Machine:
        bk = _bk4()
        m = Machine(self.blob, "cine422.log", extra_ram=((BK_VA, (len(bk) + 0xFFF) & ~0xFFF),),
                    files=_sabin())
        m.write(BK_VA, bk)
        m.write(NR_WORK, bk[BK_NTSC:BK_NTSC + NR_LEN])
        return m

    def _allowed(self) -> tuple[tuple[int, int], ...]:
        return ((BB_ROW0, BB_ROW0 + 15 * BB_STRIDE), (CH_4K, CH_4K + 6 * 0x28), (CH_HD, CH_HD + 5 * 0x28),
                (CS_PTR, CS_PTR + 4), (NR_WORK, NR_WORK + 8))

    def test_all_configs_on_off_restore(self) -> None:
        import itertools
        stock_files = _sabin()
        for mode, tier, gop, dcv, nr in itertools.product(range(4), (0, 3), range(3), (0, 1), (0, 1)):
            with self.subTest(mode=mode, tier=tier, gop=gop, dcv=dcv, nr=nr):
                m = self.machine()
                stock = m.image()
                m.set_bss(4, bytes([mode, tier, gop, dcv, nr]))
                log = m.on()
                self.assertIn(" st=ok ", log, log)
                after = m.image()
                changed = diff_words(stock, after)
                self.assertTrue(all(any(lo <= va < hi for lo, hi in self._allowed()) for va in changed),
                                [hex(v) for v in changed])
                if mode < 3:
                    self.assertNotEqual(after[CH_HD - B:CH_HD - B + 6], stock[CH_HD - B:CH_HD - B + 6])
                self.assertIn(f"dcv={'mmm' if dcv == 0 else 'sss'}", log)
                self.assertIn(f"nr={'o' if nr == 0 else 's'}", log)
                if dcv == 0:
                    self.assertEqual(set(m.mounts), {f"/usr/sabin/{n}" for n in DCV_NAMES})
                log = m.off()
                self.assertIn(" st=ok ", log, log)
                self.assertEqual(m.image(), stock)
                self.assertEqual(m.mounts, {})
                for k, v in stock_files.items():
                    self.assertEqual(m.files[k], v)

    def test_cfg_change_while_on(self) -> None:
        m = self.machine()
        stock = m.image()
        m.set_bss(4, bytes([0, 2, 0, 1, 1]))
        self.assertIn(" st=ok ", m.on())
        m.set_bss(4, bytes([2, 0, 1, 0, 0]))
        self.assertIn(" st=ok ", m.cfg(self.cfg_off))
        m.off()
        self.assertEqual(m.image(), stock)

    def test_foreign_row_blocks(self) -> None:
        m = self.machine()
        m.write(CH_4K + 2 * 0x28, b"\x09")
        before = m.image()
        m.set_bss(4, bytes([0, 2, 0, 1, 1]))
        self.assertIn("preflight_err", m.on())
        self.assertEqual(m.image(), before)


if __name__ == "__main__":
    unittest.main()
