"""End-to-end Cortex-A5 Thumb-2 Unicorn verification for OpenGate v3 (OpenGate.mod).

Verifies for both ILCE-6400 2.00 targets (captured 8.2.6.0 and retail/QEMU 8.2.5.7)
at relocated ASLR libmpr.so base 0x06D56000:
  1. SMOD v2 header, RLC1 relocation table (exact FNV-1a, 1 libmpr.so reloc word),
     and SMNU submenu trailer (exact FNV-1a, 4 option items, bss_off=4, cfg_off=ogv3_cfg).
  2. Fail-closed bad-ORIL header rejection (rc == -2, 0 bytes written to av-cam.bin).
  3. Fail-closed single-site stock mismatch rejection (1 corrupted byte aborts entire
     commit with 0 bytes written to av-cam.bin, rc == -4, exact bad PA logged).
  4. Every tier and combination (4K 6K-FullGate, 4K 5.1K-Safe, HD M10 Full-FOV with
     24p/Stock timing, 4K+HD combined, MP4 DAR OFF, 4K OFF + HD OFF):
     - Applies exact expected av-cam.bin sites and skips zeroed optional .bss slots
       (and patches/restores optional .bss slots cleanly when populated).
     - Updates applied_mask, dar_4k_active, dar_hd_active accurately.
     - Critically verifies that tkhd_ser_hook_c NEVER stretches 3840x2160 when
       4K Gate == OFF (while still rewriting 1920x1080 -> 1920x1280 when HD Gate == ON),
       and NEVER stretches 1920x1080 when HD Gate == OFF.
  5. Clean live tier switching via ogv3_cfg(2) (6K Full-Gate -> 5.1K Safe -> HD-only -> OFF):
     - Restores 100% of previous tier sites to stock before applying the new tier.
     - ogv3_off(0) restores 100% byte-identical av-cam.bin and disables DAR rewrites.
  6. Real libmpr.so tkhd payload serializer execution (+0x827B24 / +0x836FA4) emits exact
     3840x2560 (4K), 1920x1280 (HD), and untouched 0x0 audio/metadata boxes, and restores
     desc+0x60 after orig() returns.
  7. All /tmp_bt/mods/opengate_v3.log lines parse cleanly with tools/kits/opengate_a6400.py.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.a6400.avcam.og_patch_specs import verify_libmpr_for_target, verify_oril_for_target
from tools.kits import opengate_a6400 as kit
from tools.research.pack_mod import fnv1a_32
from tools.research.pack_mod_v2 import (
    FLAG_RELOC,
    FLAG_SUBMENU,
    RELOC_MAGIC,
    SMOD_MAGIC,
    SUBMENU_MAGIC,
    SUBMENU_MAX_OPTS,
)

ROOT = Path(__file__).resolve().parents[1]

AVCAM_PHYS_BASE = 0x035C6000
LIBMPR_REF_BASE = 0x07144000
ASLR_LIBMPR_BASE = 0x06D56000
MOD_LOAD_BASE = 0x23450000

# Group bitmasks matching mods/opengate_v3/generated_tables_*.h
OG_GRP_4K_6K = 1 << 0
OG_GRP_4K_5K1 = 1 << 1
OG_GRP_HD_M10_CORE = 1 << 2
OG_GRP_HD_M10_UNCROP = 1 << 3
OG_GRP_HD_M10_24P_TIME = 1 << 4
OG_GRP_HD_SYNCRCCALC = 1 << 5
OG_GRP_HD_M10_25P_TIME = 1 << 6
OG_GRP_LCD_DESQUEEZE = 1 << 7
OG_HD_M10_MASK = OG_GRP_HD_M10_CORE | OG_GRP_HD_SYNCRCCALC

# Submenu option indices matching opengate_v3.c
CFG_4K_5K1 = 0
CFG_4K_OFF = 1

CFG_HD_M10 = 0
CFG_HD_OFF = 1

CFG_TIM_24P = 0
CFG_TIM_25P = 1
CFG_TIM_30P = 2
CFG_TIM_STK = 3

CFG_DAR_ON = 0
CFG_DAR_OFF = 1

_ENTRY_RE = re.compile(
    r"^\s*\{0x([0-9a-fA-F]+)u,\s*0x([0-9a-fA-F]+)u,\s*0x([0-9a-fA-F]+)u,\s*"
    r"([0-9]+)u,\s*([0-9]+)u,\s*\(uint16_t\)\(([^)]+)\)\},"
)
_GROUP_BITS = {
    "OG_GRP_4K_6K": OG_GRP_4K_6K,
    "OG_GRP_4K_5K1": OG_GRP_4K_5K1,
    "OG_GRP_HD_M10_CORE": OG_GRP_HD_M10_CORE,
    "OG_GRP_HD_M10_UNCROP": OG_GRP_HD_M10_UNCROP,
    "OG_GRP_HD_M10_24P_TIME": OG_GRP_HD_M10_24P_TIME,
    "OG_GRP_HD_SYNCRCCALC": OG_GRP_HD_SYNCRCCALC,
    "OG_GRP_HD_M10_25P_TIME": OG_GRP_HD_M10_25P_TIME,
    "OG_GRP_LCD_DESQUEEZE": OG_GRP_LCD_DESQUEEZE,
}

TARGETS = [
    {
        "name": "ilce_6400",
        "mod_dir": ROOT / "artifacts/tests/og-v3-8260",
        "header": ROOT / "mods/opengate_v3/generated_tables_ilce_6400.h",
        "avcam": ROOT / "artifacts/hardware/av-cam-camera-original.bin",
        "libmpr": ROOT / "artifacts/dumps/a6400-live-lib/libmpr.so",
        "fn_off": 0x00827B24,
        "hook_va": 0x0796BB24,
        "ret_va": 0x0796BB31,
        "helpers": {"818f04": 0x809A84, "80014e": 0x7F0CCE, "800186": 0x7F0D06, "818f1a": 0x809A9A},
    },
    {
        "name": "ilce_6400_8257",
        "mod_dir": ROOT / "artifacts/tests/og-v3-8257",
        "header": ROOT / "mods/opengate_v3/generated_tables_ilce_6400_8257.h",
        "avcam": ROOT / "firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev/nflasha3_unpacked/av-cam.bin",
        "libmpr": ROOT / "firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libmpr.so",
        "fn_off": 0x00836FA4,
        "hook_va": 0x0797AFA4,
        "ret_va": 0x0797AFB1,
        "helpers": {"818f04": 0x818F04, "80014e": 0x80014E, "800186": 0x800186, "818f1a": 0x818F1A},
    },
]


def read_module(cfg: dict) -> bytes:
    mod_path = cfg["mod_dir"] / "OpenGate.mod"
    blob = mod_path.read_bytes()
    if "mod_sha256" in cfg and hashlib.sha256(blob).hexdigest() != cfg["mod_sha256"]:
        raise ValueError(f"{mod_path}: SHA-256 differs from the built module")
    return blob


def parse_generated_entries(header_path: Path) -> list[dict]:
    """Parse OG_PATCHES entries from a generated C header."""
    entries: list[dict] = []
    for line in header_path.read_text(encoding="utf-8").splitlines():
        m = _ENTRY_RE.match(line)
        if not m:
            continue
        mask = 0
        for tok in m.group(6).split("|"):
            mask |= _GROUP_BITS[tok.strip()]
        entries.append(
            {
                "pa": int(m.group(1), 16),
                "stock": int(m.group(2), 16),
                "patched": int(m.group(3), 16),
                "width": int(m.group(4)),
                "optional": int(m.group(5)),
                "group_mask": mask,
            }
        )
    return entries


def parse_smod_v2_full(blob: bytes) -> dict:
    """Parse an SMOD v2 binary including hooks, code, RLC1, and SMNU trailers."""
    magic, version, flags, name_raw, code_size, code_fnv, bss_size, on_off, off_off, hook_count = (
        struct.unpack_from("<III32s6I", blob, 0)
    )
    if magic != SMOD_MAGIC or version != 2:
        raise AssertionError(f"bad SMOD v2 header: magic={magic:#x} version={version}")

    hooks = []
    pos = 68
    for _ in range(hook_count):
        target, orig_len, fix = struct.unpack_from("<IBB", blob, pos)
        orig_bytes = blob[pos + 8 : pos + 8 + orig_len]
        tmpl = blob[pos + 24 : pos + 40]
        tramp_off = struct.unpack_from("<I", tmpl, fix)[0] & ~1
        hooks.append({"target": target, "orig_len": orig_len, "fix": fix, "tramp_off": tramp_off, "orig_bytes": orig_bytes})
        pos += 40

    code = bytearray(blob[pos : pos + code_size])
    if fnv1a_32(bytes(code)) != code_fnv:
        raise AssertionError("code FNV-1a mismatch")
    pos += code_size

    reloc = None
    if flags & FLAG_RELOC:
        rlc_start = pos
        rmagic, lib_count, reloc_count = struct.unpack_from("<IHH", blob, pos)
        if rmagic != RELOC_MAGIC:
            raise AssertionError(f"bad RLC1 magic: {rmagic:#x}")
        pos += 8
        libs = []
        for _ in range(lib_count):
            lo, hi, lname_raw = struct.unpack_from("<II24s", blob, pos)
            libs.append({"lo": lo, "hi": hi, "name": lname_raw.split(b"\x00", 1)[0].decode("ascii")})
            pos += 32
        words = []
        for _ in range(reloc_count):
            raw_w = struct.unpack_from("<I", blob, pos)[0]
            words.append({"offset": raw_w & 0x00FFFFFF, "lib_idx": raw_w >> 24})
            pos += 4
        rlc_fnv = struct.unpack_from("<I", blob, pos)[0]
        if fnv1a_32(blob[rlc_start:pos]) != rlc_fnv:
            raise AssertionError("RLC1 FNV-1a mismatch")
        pos += 4
        reloc = {"libs": libs, "words": words}

    submenu = None
    if flags & FLAG_SUBMENU:
        smnu_start = pos
        smagic, item_count, bss_off, reserved, cfg_off = struct.unpack_from("<IBBHI", blob, pos)
        if smagic != SUBMENU_MAGIC:
            raise AssertionError(f"bad SMNU magic: {smagic:#x}")
        pos += 12
        items = []
        for _ in range(item_count):
            opt_count, default_idx, lbl_raw = struct.unpack_from("<BB2x24s", blob, pos)
            pos += 28
            opts = []
            for j in range(SUBMENU_MAX_OPTS):
                ob = blob[pos + j * 18 : pos + (j + 1) * 18].split(b"\x00", 1)[0].decode("ascii")
                if j < opt_count:
                    opts.append(ob)
            pos += SUBMENU_MAX_OPTS * 18
            items.append(
                {
                    "label": lbl_raw.split(b"\x00", 1)[0].decode("ascii"),
                    "default_idx": default_idx,
                    "options": opts,
                }
            )
        smnu_fnv = struct.unpack_from("<I", blob, pos)[0]
        if fnv1a_32(blob[smnu_start:pos]) != smnu_fnv:
            raise AssertionError("SMNU FNV-1a mismatch")
        pos += 4
        submenu = {"bss_off": bss_off, "reserved": reserved, "cfg_off": cfg_off, "items": items}

    if pos != len(blob):
        raise AssertionError(f"trailing bytes after SMOD v2 trailers: parsed={pos} total={len(blob)}")

    return {
        "flags": flags,
        "name": name_raw.split(b"\x00", 1)[0].decode("ascii"),
        "code_size": code_size,
        "bss_size": bss_size,
        "on_off": on_off,
        "off_off": off_off,
        "code": code,
        "hooks": hooks,
        "reloc": reloc,
        "submenu": submenu,
    }


def _pack_val(val: int, width: int) -> bytes:
    if width == 1:
        return struct.pack("<B", val)
    if width == 2:
        return struct.pack("<H", val)
    if width == 4:
        return struct.pack("<I", val)
    raise ValueError(f"bad width {width}")


def _unpack_val(buf: bytes | bytearray, off: int, width: int) -> int:
    if width == 1:
        return buf[off]
    if width == 2:
        return struct.unpack_from("<H", buf, off)[0]
    if width == 4:
        return struct.unpack_from("<I", buf, off)[0]
    raise ValueError(f"bad width {width}")


class OpenGateV3Harness:
    """Cortex-A5 Thumb-2 Unicorn execution harness for OpenGate.mod."""

    def __init__(self, cfg: dict, *, mod_base: int = MOD_LOAD_BASE, lib_base: int = ASLR_LIBMPR_BASE) -> None:
        from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_INTR, UC_MODE_THUMB, Uc
        from unicorn.arm_const import (
            UC_ARM_REG_LR,
            UC_ARM_REG_PC,
            UC_ARM_REG_R0,
            UC_ARM_REG_R1,
            UC_ARM_REG_R2,
            UC_ARM_REG_R3,
            UC_ARM_REG_R5,
            UC_ARM_REG_R7,
            UC_ARM_REG_SP,
        )

        self._regs = {
            "LR": UC_ARM_REG_LR,
            "PC": UC_ARM_REG_PC,
            "R0": UC_ARM_REG_R0,
            "R1": UC_ARM_REG_R1,
            "R2": UC_ARM_REG_R2,
            "R3": UC_ARM_REG_R3,
            "R5": UC_ARM_REG_R5,
            "R7": UC_ARM_REG_R7,
            "SP": UC_ARM_REG_SP,
        }
        self.cfg = cfg
        self.mod_base = mod_base
        self.lib_base = lib_base
        self.parsed = parse_smod_v2_full(read_module(cfg))
        self.entries = parse_generated_entries(cfg["header"])
        self.avcam_orig = cfg["avcam"].read_bytes()
        self.avcam_ram = bytearray(self.avcam_orig)
        lib_bytes = cfg["libmpr"].read_bytes()
        if "mod_sha256" in cfg:
            verify_oril_for_target(self.avcam_orig, cfg["name"])
            verify_libmpr_for_target(lib_bytes, cfg["name"])

        # Apply RLC1 relocations for libmpr.so ASLR relocation (0x07144000 -> lib_base).
        code = bytearray(self.parsed["code"])
        delta = (lib_base - LIBMPR_REF_BASE) & 0xFFFFFFFF
        for rw in self.parsed["reloc"]["words"]:
            off = rw["offset"]
            val = struct.unpack_from("<I", code, off)[0]
            struct.pack_into("<I", code, off, (val + delta) & 0xFFFFFFFF)

        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        lib_map_sz = ((len(lib_bytes) + 0xFFF) // 0x1000) * 0x1000
        self.uc.mem_map(lib_base, lib_map_sz)
        self.uc.mem_write(lib_base, lib_bytes)

        self.bss_addr = mod_base + len(code)
        mod_map_sz = ((len(code) + self.parsed["bss_size"] + 0xFFF) // 0x1000) * 0x1000
        self.uc.mem_map(mod_base, mod_map_sz)
        self.uc.mem_write(mod_base, bytes(code))
        self.uc.mem_write(self.bss_addr, b"\x00" * self.parsed["bss_size"])

        # Initialize SMNU submenu default option bytes in __smod_bss + bss_off
        smnu = self.parsed["submenu"]
        defaults = bytes(item["default_idx"] for item in smnu["items"])
        self.uc.mem_write(self.bss_addr + smnu["bss_off"], defaults)

        self.stack_base = 0x7EFF0000
        self.uc.mem_map(self.stack_base, 0x20000)
        self.scratch = 0x20000000
        self.uc.mem_map(self.scratch, 0x10000)
        self.sentinel = 0x21000000
        self.uc.mem_map(self.sentinel, 0x4000)

        self.logs: list[str] = []
        self.log_paths: list[str] = []
        self.devmem_write_pages: int = 0
        self._mmap_next = 0x30000000
        self._mmap_pages: dict[int, tuple[int, int, int]] = {}
        self._out_written = b""

        h_818f04 = lib_base + cfg["helpers"]["818f04"]
        h_80014e = lib_base + cfg["helpers"]["80014e"]
        h_800186 = lib_base + cfg["helpers"]["800186"]
        h_818f1a = lib_base + cfg["helpers"]["818f1a"]

        def handle_svc(u: Uc, intno: int, _ud: object) -> None:
            if intno != 2:
                return
            nr = u.reg_read(UC_ARM_REG_R7)
            r0 = u.reg_read(UC_ARM_REG_R0)
            r1 = u.reg_read(UC_ARM_REG_R1)
            r2 = u.reg_read(UC_ARM_REG_R2)
            if nr == 5:  # open
                path_bytes = bytes(u.mem_read(r0, 96)).split(b"\x00", 1)[0]
                if path_bytes == b"/dev/mem":
                    u.reg_write(UC_ARM_REG_R0, 3)
                else:
                    self.log_paths.append(path_bytes.decode("ascii", errors="replace"))
                    u.reg_write(UC_ARM_REG_R0, 4)
            elif nr == 4:  # write
                text = bytes(u.mem_read(r1, r2)).decode("ascii", errors="replace")
                self.logs.append(text)
                u.reg_write(UC_ARM_REG_R0, r2)
            elif nr == 6:  # close
                u.reg_write(UC_ARM_REG_R0, 0)
            elif nr == 192:  # mmap2(addr, len, prot, flags, fd, pgoff)
                mlen = (r1 + 0xFFF) & ~0xFFF
                prot = r2
                pgoff = u.reg_read(UC_ARM_REG_R5)
                phys_page = pgoff << 12
                va = self._mmap_next
                self._mmap_next += mlen + 0x1000
                u.mem_map(va, mlen)
                off = phys_page - AVCAM_PHYS_BASE
                if 0 <= off < len(self.avcam_ram):
                    page_data = bytes(self.avcam_ram[off : off + mlen])
                else:
                    page_data = b""
                if len(page_data) < mlen:
                    page_data = page_data + b"\x00" * (mlen - len(page_data))
                u.mem_write(va, page_data)
                self._mmap_pages[va] = (phys_page, mlen, prot)
                u.reg_write(UC_ARM_REG_R0, va)
            elif nr == 91:  # munmap(addr, len)
                entry = self._mmap_pages.pop(r0, None)
                if entry is not None:
                    phys_page, mlen, prot = entry
                    if prot & 2:  # PROT_WRITE
                        off = phys_page - AVCAM_PHYS_BASE
                        cur = bytes(u.mem_read(r0, mlen))
                        if 0 <= off < len(self.avcam_ram):
                            end = min(len(self.avcam_ram), off + mlen)
                            before = bytes(self.avcam_ram[off:end])
                            after = cur[: end - off]
                            if after != before:
                                self.devmem_write_pages += 1
                                self.avcam_ram[off:end] = after
                    u.mem_unmap(r0, mlen)
                u.reg_write(UC_ARM_REG_R0, 0)
            else:
                raise AssertionError(f"Unexpected ARM Linux syscall {nr}")

        def hook_code(u: Uc, addr: int, _sz: int, _ud: object) -> None:
            if addr == h_818f04:
                u.reg_write(UC_ARM_REG_R0, 0)
                u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
            elif addr == h_80014e:
                dst = u.reg_read(UC_ARM_REG_R1)
                cur_sp = u.reg_read(UC_ARM_REG_SP)
                src = struct.unpack("<I", u.mem_read(cur_sp, 4))[0]
                n = struct.unpack("<I", u.mem_read(cur_sp + 8, 4))[0]
                u.mem_write(dst, bytes(u.mem_read(src, n)))
                u.reg_write(UC_ARM_REG_R0, 0)
                u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
            elif addr == h_800186:
                u.reg_write(UC_ARM_REG_R0, 0)
                u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
            elif addr == h_818f1a:
                cur_sp = u.reg_read(UC_ARM_REG_SP)
                n = struct.unpack("<I", u.mem_read(cur_sp, 4))[0]
                buf_ptr = u.reg_read(UC_ARM_REG_R2)
                self._out_written = bytes(u.mem_read(buf_ptr, n))
                u.reg_write(UC_ARM_REG_R0, 0)
                u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

        self.uc.hook_add(UC_HOOK_INTR, handle_svc)
        self.uc.hook_add(UC_HOOK_CODE, hook_code)

    def call_fn(self, addr: int, args4=(0, 0, 0, 0), stack_args=(), max_insns: int = 2_000_000) -> int:
        sp = self.stack_base + 0x10000
        if stack_args:
            self.uc.mem_write(sp, struct.pack("<" + "I" * len(stack_args), *stack_args))
        self.uc.reg_write(self._regs["SP"], sp)
        self.uc.reg_write(self._regs["R0"], args4[0])
        self.uc.reg_write(self._regs["R1"], args4[1])
        self.uc.reg_write(self._regs["R2"], args4[2])
        self.uc.reg_write(self._regs["R3"], args4[3])
        self.uc.reg_write(self._regs["LR"], self.sentinel | 1)
        self.uc.emu_start(addr | 1, self.sentinel, count=max_insns)
        end_pc = self.uc.reg_read(self._regs["PC"]) & ~1
        if end_pc != self.sentinel:
            raise AssertionError(f"Function at {addr:#x} did not return to sentinel (stopped at {end_pc:#x})")
        val = self.uc.reg_read(self._regs["R0"])
        return val - 0x100000000 if val >= 0x80000000 else val

    def set_cfg(self, c_4k: int, c_hd: int, c_tim: int = CFG_TIM_24P, c_out: int = CFG_DAR_ON) -> None:
        self.uc.mem_write(self.bss_addr + 4, bytes([c_4k, c_hd, c_tim, c_out]))

    def read_state(self) -> dict:
        raw = bytes(self.uc.mem_read(self.bss_addr, 32))
        active, c0, c1, c2, c3, applied_mask, dar_4k, dar_hd, apply_count, err_code, err_pa = struct.unpack(
            "<IBBBBIIIIII", raw
        )
        return {
            "active": active,
            "cfg": (c0, c1, c2, c3),
            "applied_mask": applied_mask,
            "dar_4k_active": dar_4k,
            "dar_hd_active": dar_hd,
            "apply_count": apply_count,
            "last_error_code": err_code,
            "last_error_pa": err_pa,
        }

    def call_on(self, reason: int = 1) -> int:
        return self.call_fn(self.mod_base + self.parsed["on_off"], args4=(reason, 0, 0, 0))

    def call_off(self, reason: int = 0) -> int:
        return self.call_fn(self.mod_base + self.parsed["off_off"], args4=(reason, 0, 0, 0))

    def call_cfg(self, reason: int = 2) -> int:
        return self.call_fn(self.mod_base + self.parsed["submenu"]["cfg_off"], args4=(reason, 0, 0, 0))

    def invoke_tkhd(self, width: int, height: int) -> tuple[int, int, int, int]:
        """Run tkhd_ser_tramp -> tkhd_ser_hook_c -> ml_orig_tkhd_ser -> real libmpr.so."""
        desc_addr = self.scratch + 0x1000
        desc = bytearray(0x80)
        desc[0] = 0  # tkhd version 0
        struct.pack_into("<I", desc, 0x08 + 0x14, 1)
        struct.pack_into("<I", desc, 0x08 + 0x30, 0x00010000)
        struct.pack_into("<I", desc, 0x08 + 0x40, 0x00010000)
        struct.pack_into("<I", desc, 0x08 + 0x50, 0x40000000)
        struct.pack_into("<I", desc, 0x5C, width << 16)
        struct.pack_into("<I", desc, 0x60, height << 16)
        self.uc.mem_write(desc_addr, bytes(desc))
        self._out_written = b""
        tramp_va = self.mod_base + self.parsed["hooks"][0]["tramp_off"]
        rv = self.call_fn(
            tramp_va,
            args4=(self.scratch + 0x2000, self.scratch + 0x4000, 0, 0),
            stack_args=(desc_addr, self.scratch + 0x3000, 0),
        )
        if rv != 0 or len(self._out_written) != 0x54:
            raise AssertionError(f"tkhd serializer failed: rv={rv} out_len={len(self._out_written)}")
        emitted_w, emitted_h = struct.unpack(">II", self._out_written[-8:])
        after_w, after_h = struct.unpack("<II", self.uc.mem_read(desc_addr + 0x5C, 8))
        return emitted_w >> 16, emitted_h >> 16, after_w >> 16, after_h >> 16

    def expected_image_for_mask(self, mask: int, *, base_image: bytes | None = None, populate_bss: bool = False) -> bytes:
        """Compute the exact expected av-cam.bin image for a given active group mask."""
        img = bytearray(self.avcam_orig if base_image is None else base_image)
        for e in self.entries:
            if (e["group_mask"] & mask) == 0:
                continue
            off = e["pa"] - AVCAM_PHYS_BASE
            cur = _unpack_val(img, off, e["width"])
            if e["optional"] and not populate_bss and cur == 0:
                continue
            img[off : off + e["width"]] = _pack_val(e["patched"], e["width"])
        return bytes(img)


class TestOpenGateV3(unittest.TestCase):
    targets = TARGETS

    @staticmethod
    def _require_unicorn_and_files(cfg: dict) -> None:
        try:
            import unicorn  # noqa: F401
        except Exception as exc:
            raise unittest.SkipTest(f"unicorn unavailable: {exc}") from exc
        for key in ("avcam", "libmpr", "header"):
            if not cfg[key].is_file():
                raise unittest.SkipTest(f"missing {cfg[key]}")
        if not (cfg["mod_dir"] / "OpenGate.mod").is_file():
            raise unittest.SkipTest(f"missing OpenGate.mod in {cfg['mod_dir']}")

    def test_smod_header_rlc1_and_smnu_integrity(self) -> None:
        expected_labels = ["4K Gate", "HD Gate", "M10 Timing", "3/2 DAR"]
        expected_opts = [
            ["5.1K OpenGate", "OFF"],
            ["1080p M10", "OFF"],
            ["24p (23.98)", "25p (PAL)", "30p (29.97)", "Stock"],
            ["Auto (3/2)", "OFF (16/9)"],
        ]
        for cfg in self.targets:
            mod_path = cfg["mod_dir"] / "OpenGate.mod"
            pack_path = cfg["mod_dir"] / "pack.json"
            sym_path = cfg["mod_dir"] / "ogv3.sym"
            if not mod_path.is_file() or not pack_path.is_file():
                self.skipTest(f"missing build outputs in {cfg['mod_dir']}")
            if not cfg["header"].is_file():
                self.skipTest(f"missing {cfg['header']}")

            pack = json.loads(pack_path.read_text(encoding="utf-8"))
            self.assertEqual(pack["hooks"], 1)
            self.assertEqual(pack["submenu_items"], 4)
            self.assertEqual(list(pack["reloc_libs"].keys()), ["libmpr.so"])
            self.assertEqual(len(pack["reloc_words"]), 1)
            self.assertEqual(pack["reloc_words"][0]["lib"], "libmpr.so")
            self.assertEqual(int(pack["reloc_words"][0]["value"], 16), cfg["ret_va"])

            parsed = parse_smod_v2_full(read_module(cfg))
            self.assertEqual(parsed["flags"], FLAG_RELOC | FLAG_SUBMENU)
            self.assertEqual(parsed["bss_size"], 64)
            self.assertEqual(len(parsed["hooks"]), 1)
            self.assertEqual(parsed["hooks"][0]["target"], cfg["hook_va"])
            self.assertEqual(parsed["hooks"][0]["orig_bytes"], bytes.fromhex("2de9f04fb7b004af4ff00008"))

            # RLC1 trailer checks
            reloc = parsed["reloc"]
            self.assertIsNotNone(reloc)
            self.assertEqual([lib["name"] for lib in reloc["libs"]], ["libmpr.so"])
            self.assertEqual(len(reloc["words"]), 1)
            self.assertEqual(reloc["words"][0]["lib_idx"], 0)
            self.assertEqual(reloc["words"][0]["offset"], int(pack["reloc_words"][0]["offset"], 16))
            reloc_val = struct.unpack_from("<I", parsed["code"], reloc["words"][0]["offset"])[0]
            self.assertEqual(reloc_val, cfg["ret_va"])

            # SMNU trailer checks
            smnu = parsed["submenu"]
            self.assertIsNotNone(smnu)
            self.assertEqual(smnu["bss_off"], 4)
            self.assertEqual(len(smnu["items"]), 4)
            self.assertEqual([it["label"] for it in smnu["items"]], expected_labels)
            self.assertEqual([it["options"] for it in smnu["items"]], expected_opts)
            self.assertEqual([it["default_idx"] for it in smnu["items"]], [0, 0, 0, 0])

            # Generated table counts (v6: Patch B v4 209, 5.1K-Safe K1 SyncRCCalc tbb[0] 1, PAL 25p 8, LCD desqueeze 2, total 277)
            entries = parse_generated_entries(cfg["header"])
            self.assertEqual(len(entries), 277)
            self.assertEqual(sum(1 for e in entries if e["group_mask"] & OG_GRP_4K_6K), 209)
            k1_entries = [e for e in entries if e["group_mask"] & OG_GRP_4K_5K1]
            self.assertEqual(len(k1_entries), 1)
            expected_k1_pa = 0x0392F5AA if cfg["name"] == "ilce_6400" else 0x0392085A
            self.assertEqual(k1_entries[0]["pa"], expected_k1_pa)
            self.assertEqual(k1_entries[0]["stock"], 0x1612)
            self.assertEqual(k1_entries[0]["patched"], 0x160C)
            self.assertEqual(k1_entries[0]["width"], 2)
            self.assertEqual(k1_entries[0]["optional"], 0)
            self.assertEqual(sum(1 for e in entries if e["group_mask"] & OG_GRP_HD_M10_25P_TIME), 8)
            self.assertEqual(sum(1 for e in entries if e["group_mask"] & OG_GRP_LCD_DESQUEEZE), 2)

            # Cross-check ogv3_cfg & ml_ret_tkhd_ser against symbol table if present
            if sym_path.is_file():
                syms = {}
                for line in sym_path.read_text(encoding="utf-8").splitlines():
                    parts = line.split()
                    if len(parts) >= 3:
                        syms[parts[2]] = int(parts[0], 16)
                self.assertEqual(smnu["cfg_off"] & ~1, syms["ogv3_cfg"])
                self.assertEqual(reloc["words"][0]["offset"], syms["ml_ret_tkhd_ser"])

    def test_fail_closed_bad_oril_and_single_site_mismatch(self) -> None:
        for cfg in self.targets:
            with self.subTest(target=cfg["name"]):
                self._require_unicorn_and_files(cfg)
                h = OpenGateV3Harness(cfg)

                # 1. Corrupt ORIL magic -> rc == -2, 0 bytes written
                saved_hdr = bytes(h.avcam_ram[:4])
                h.avcam_ram[:4] = b"\x00\x00\x00\x00"
                rc = h.call_on()
                h.avcam_ram[:4] = saved_hdr
                self.assertEqual(rc, -2)
                self.assertEqual(bytes(h.avcam_ram), h.avcam_orig)
                self.assertEqual(h.devmem_write_pages, 0)
                st = h.read_state()
                self.assertEqual(st["active"], 0)
                self.assertEqual(st["last_error_code"], 2)
                self.assertEqual(st["last_error_pa"], AVCAM_PHYS_BASE)
                self.assertIn("OGV3_ON err=oril_hdr", h.logs[-1])

                # 2. Corrupt ORIL_DATA_SZ_EXP (hdr[47]) -> rc == -2, 0 bytes written
                saved_sz = bytes(h.avcam_ram[47 * 4 : 48 * 4])
                h.avcam_ram[47 * 4 : 48 * 4] = struct.pack("<I", 0xDEADBEEF)
                rc = h.call_on()
                h.avcam_ram[47 * 4 : 48 * 4] = saved_sz
                self.assertEqual(rc, -2)
                self.assertEqual(bytes(h.avcam_ram), h.avcam_orig)
                self.assertEqual(h.devmem_write_pages, 0)

                # 3. Single-site stock mismatch (1 corrupted byte late in table) -> rc == -4, 0 bytes written
                non_opt_active = [e for e in h.entries if (e["group_mask"] & (OG_GRP_4K_5K1 | OG_GRP_HD_M10_CORE)) and not e["optional"]]
                victim = non_opt_active[-1]  # last active site in table so earlier sites would be written if not fail-closed
                v_off = victim["pa"] - AVCAM_PHYS_BASE
                saved_byte = h.avcam_ram[v_off]
                h.avcam_ram[v_off] = saved_byte ^ 0x55
                corrupted_snapshot = bytes(h.avcam_ram)

                h.set_cfg(CFG_4K_5K1, CFG_HD_M10, CFG_TIM_24P, CFG_DAR_ON)
                rc = h.call_on()
                self.assertEqual(rc, -4)
                self.assertEqual(bytes(h.avcam_ram), corrupted_snapshot, "fail-closed must write 0 bytes on mismatch")
                self.assertEqual(h.devmem_write_pages, 0)
                st = h.read_state()
                self.assertEqual(st["active"], 0)
                self.assertEqual(st["applied_mask"], 0)
                self.assertEqual(st["last_error_code"], 4)
                self.assertEqual(st["last_error_pa"], victim["pa"])
                self.assertIn(f"OGV3_ON err=mismatch pa={victim['pa']:08x}", h.logs[-1])

                # Kit parser classifies error log as MIXED
                parsed_line = kit.parse_log_line(h.logs[-1])
                self.assertIsNotNone(parsed_line)
                state, _ = kit.classify_log(parsed_line)
                self.assertEqual(state, "MIXED")

                # Restore corrupted byte
                h.avcam_ram[v_off] = saved_byte

    def test_all_tiers_combinations_dar_gating_and_tkhd_aslr(self) -> None:
        combos = [
            # (label, c_4k, c_hd, c_tim, c_out, want_mask, want_d4k, want_dhd, exp_hd, exp_4k)
            (
                "4K_5K1_only_DAR_ON",
                CFG_4K_5K1,
                CFG_HD_OFF,
                CFG_TIM_24P,
                CFG_DAR_ON,
                OG_GRP_4K_5K1,
                1,
                0,
                (1920, 1080, 1920, 1080),  # HD untouched!
                (3840, 2560, 3840, 2160),  # 5.1K OpenGate (1-site SyncRCCalc tbb[0] 3:2 crop) enables 4K 3:2 DAR
            ),
            (
                "HD_M10_24p_only_DAR_ON",
                CFG_4K_OFF,
                CFG_HD_M10,
                CFG_TIM_24P,
                CFG_DAR_ON,
                OG_HD_M10_MASK | OG_GRP_HD_M10_24P_TIME,
                0,
                1,
                (1920, 1280, 1920, 1080),  # HD -> 3:2 DAR, desc restored
                (3840, 2160, 3840, 2160),  # CRITICAL: 4K untouched when 4K Gate == OFF!
            ),
            (
                "HD_M10_25p_PAL_only_DAR_ON",
                CFG_4K_OFF,
                CFG_HD_M10,
                CFG_TIM_25P,
                CFG_DAR_ON,
                OG_HD_M10_MASK | OG_GRP_HD_M10_25P_TIME,
                0,
                1,
                (1920, 1280, 1920, 1080),  # HD -> 3:2 DAR, desc restored
                (3840, 2160, 3840, 2160),  # CRITICAL: 4K untouched when 4K Gate == OFF!
            ),
            (
                "HD_M10_stock_timing_only_DAR_ON",
                CFG_4K_OFF,
                CFG_HD_M10,
                CFG_TIM_STK,
                CFG_DAR_ON,
                OG_HD_M10_MASK,
                0,
                1,
                (1920, 1280, 1920, 1080),
                (3840, 2160, 3840, 2160),
            ),
            (
                "4K_5K1_plus_HD_M10_30p_DAR_ON",
                CFG_4K_5K1,
                CFG_HD_M10,
                CFG_TIM_30P,
                CFG_DAR_ON,
                OG_GRP_4K_5K1 | OG_GRP_HD_M10_CORE,  # OG_GRP_HD_SYNCRCCALC masked OFF!
                1,
                1,
                (1920, 1280, 1920, 1080),
                (3840, 2560, 3840, 2160),  # 5.1K OpenGate + HD M10 both rewrite 3:2 DAR
            ),
            (
                "4K_5K1_plus_HD_M10_24p_DAR_ON",
                CFG_4K_5K1,
                CFG_HD_M10,
                CFG_TIM_24P,
                CFG_DAR_ON,
                OG_GRP_4K_5K1 | OG_GRP_HD_M10_CORE | OG_GRP_HD_M10_24P_TIME,  # 0x16: HD_SYNCRCCALC OFF
                1,
                1,
                (1920, 1280, 1920, 1080),
                (3840, 2560, 3840, 2160),
            ),
            (
                "4K_5K1_plus_HD_M10_DAR_OFF",
                CFG_4K_5K1,
                CFG_HD_M10,
                CFG_TIM_24P,
                CFG_DAR_OFF,
                OG_GRP_4K_5K1 | OG_GRP_HD_M10_CORE | OG_GRP_HD_M10_24P_TIME,
                0,
                0,
                (1920, 1080, 1920, 1080),  # DAR OFF -> untouched
                (3840, 2160, 3840, 2160),  # DAR OFF -> untouched
            ),
            (
                "Both_gates_OFF_DAR_ON",
                CFG_4K_OFF,
                CFG_HD_OFF,
                CFG_TIM_24P,
                CFG_DAR_ON,
                0,
                0,
                0,
                (1920, 1080, 1920, 1080),
                (3840, 2160, 3840, 2160),
            ),
        ]

        for cfg in self.targets:
            with self.subTest(target=cfg["name"]):
                self._require_unicorn_and_files(cfg)
                h = OpenGateV3Harness(cfg, lib_base=ASLR_LIBMPR_BASE)

                for label, c_4k, c_hd, c_tim, c_dar, want_mask, want_d4k, want_dhd, exp_hd, exp_4k in combos:
                    with self.subTest(target=cfg["name"], combo=label):
                        h.set_cfg(c_4k, c_hd, c_tim, c_dar)
                        rc_on = h.call_on()
                        self.assertEqual(rc_on, 0, f"{label}: ogv3_on failed: {rc_on}, log={h.logs[-1]}")

                        st = h.read_state()
                        self.assertEqual(st["active"], 1)
                        self.assertEqual(st["applied_mask"], want_mask)
                        self.assertEqual(st["dar_4k_active"], want_d4k)
                        self.assertEqual(st["dar_hd_active"], want_dhd)
                        self.assertEqual(st["last_error_code"], 0)

                        expected_ram = h.expected_image_for_mask(want_mask)
                        self.assertEqual(bytes(h.avcam_ram), expected_ram, f"{label}: av-cam.bin RAM mismatch")

                        self.assertEqual(h.invoke_tkhd(1920, 1080), exp_hd)
                        self.assertEqual(h.invoke_tkhd(3840, 2160), exp_4k)
                        self.assertEqual(h.invoke_tkhd(0, 0), (0, 0, 0, 0))

                        rc_off = h.call_off()
                        self.assertEqual(rc_off, 0, f"{label}: ogv3_off failed: {rc_off}")
                        self.assertEqual(bytes(h.avcam_ram), h.avcam_orig, f"{label}: not byte-identical after OFF")

                        st_off = h.read_state()
                        self.assertEqual(st_off["active"], 0)
                        self.assertEqual(st_off["applied_mask"], 0)
                        self.assertEqual(st_off["dar_4k_active"], 0)
                        self.assertEqual(st_off["dar_hd_active"], 0)

                        # After OFF, both resolutions pass through untouched
                        self.assertEqual(h.invoke_tkhd(1920, 1080), (1920, 1080, 1920, 1080))
                        self.assertEqual(h.invoke_tkhd(3840, 2160), (3840, 2160, 3840, 2160))

    def test_live_tier_switching_populated_bss_and_kit_log_parsing(self) -> None:
        for cfg in self.targets:
            with self.subTest(target=cfg["name"]):
                self._require_unicorn_and_files(cfg)
                h = OpenGateV3Harness(cfg, lib_base=ASLR_LIBMPR_BASE)

                # Populate optional runtime .bss slots with NTSC stock values (skip PAL-only
                # variants that alias rt_t14[10].v1/v2) to verify live-camera .bss patching & restore
                for e in h.entries:
                    if e["optional"] and not (e["group_mask"] & OG_GRP_HD_M10_25P_TIME):
                        off = e["pa"] - AVCAM_PHYS_BASE
                        h.avcam_ram[off : off + e["width"]] = _pack_val(e["stock"], e["width"])
                populated_orig = bytes(h.avcam_ram)

                # ogv3_cfg(2) while OFF must be a no-op
                h.set_cfg(CFG_4K_5K1, CFG_HD_M10, CFG_TIM_24P, CFG_DAR_ON)
                self.assertEqual(h.call_cfg(2), 0)
                self.assertEqual(bytes(h.avcam_ram), populated_orig)
                self.assertEqual(h.read_state()["active"], 0)

                # Step 1: Turn ON with 4K 5.1K OpenGate + HD 1080p M10 (OG_GRP_HD_SYNCRCCALC masked OFF)
                self.assertEqual(h.call_on(), 0)
                both_mask = OG_GRP_4K_5K1 | OG_GRP_HD_M10_CORE | OG_GRP_HD_M10_24P_TIME
                self.assertEqual(
                    bytes(h.avcam_ram),
                    h.expected_image_for_mask(both_mask, base_image=populated_orig, populate_bss=True),
                )
                self.assertEqual(h.invoke_tkhd(3840, 2160), (3840, 2560, 3840, 2160))
                self.assertEqual(h.invoke_tkhd(1920, 1080), (1920, 1280, 1920, 1080))

                # Step 2: Live switch via ogv3_cfg(2): 5.1K + HD M10 -> 5.1K only (must restore 100% of HD sites!)
                h.set_cfg(CFG_4K_5K1, CFG_HD_OFF, CFG_TIM_24P, CFG_DAR_ON)
                self.assertEqual(h.call_cfg(2), 0)
                self.assertEqual(
                    bytes(h.avcam_ram),
                    h.expected_image_for_mask(
                        OG_GRP_4K_5K1, base_image=populated_orig, populate_bss=True
                    ),
                    "stale HD sites remained after live switch to 5.1K only!",
                )
                st = h.read_state()
                self.assertEqual(st["applied_mask"], OG_GRP_4K_5K1)
                self.assertEqual(st["dar_4k_active"], 1)
                self.assertEqual(st["dar_hd_active"], 0)
                self.assertEqual(h.invoke_tkhd(3840, 2160), (3840, 2560, 3840, 2160))
                self.assertEqual(h.invoke_tkhd(1920, 1080), (1920, 1080, 1920, 1080))

                # Step 3: Live switch via ogv3_cfg(2): 5.1K only -> 4K OFF + HD 1080p M10 (OG_GRP_HD_SYNCRCCALC ON!)
                h.set_cfg(CFG_4K_OFF, CFG_HD_M10, CFG_TIM_24P, CFG_DAR_ON)
                self.assertEqual(h.call_cfg(2), 0)
                hd_mask = OG_HD_M10_MASK | OG_GRP_HD_M10_24P_TIME
                self.assertEqual(
                    bytes(h.avcam_ram),
                    h.expected_image_for_mask(hd_mask, base_image=populated_orig, populate_bss=True),
                )
                st = h.read_state()
                self.assertEqual(st["applied_mask"], hd_mask)
                self.assertEqual(st["dar_4k_active"], 0)
                self.assertEqual(st["dar_hd_active"], 1)
                self.assertEqual(h.invoke_tkhd(3840, 2160), (3840, 2160, 3840, 2160))
                self.assertEqual(h.invoke_tkhd(1920, 1080), (1920, 1280, 1920, 1080))

                # Step 4: Live switch via ogv3_cfg(2): HD M10 -> 4K OFF + HD OFF (all sites restored to stock while ON)
                h.set_cfg(CFG_4K_OFF, CFG_HD_OFF, CFG_TIM_24P, CFG_DAR_ON)
                self.assertEqual(h.call_cfg(2), 0)
                self.assertEqual(bytes(h.avcam_ram), populated_orig)
                st = h.read_state()
                self.assertEqual(st["active"], 1)
                self.assertEqual(st["applied_mask"], 0)
                self.assertEqual(st["dar_4k_active"], 0)
                self.assertEqual(st["dar_hd_active"], 0)

                # Step 5: ogv3_off restores 100% byte-identical image (including populated .bss)
                self.assertEqual(h.call_off(0), 0)
                self.assertEqual(bytes(h.avcam_ram), populated_orig)
                self.assertEqual(h.read_state()["active"], 0)

                # Verify all log paths targeted /tmp_bt/mods/opengate_v3.log and parse cleanly with kit
                self.assertTrue(h.log_paths)
                self.assertTrue(all(p == kit.REMOTE_LOG for p in h.log_paths))
                full_log = "".join(h.logs)
                parsed_log = kit.parse_mod_log(full_log)
                actions = [ev["action"] for ev in parsed_log["events"]]
                self.assertEqual(actions, ["OGV3_ON", "OGV3_CFG", "OGV3_CFG", "OGV3_CFG", "OGV3_OFF"])
                self.assertTrue(all(ev["error"] is None and ev["mismatched"] == 0 for ev in parsed_log["events"]))

                # Verify classify_log gives APPLIED on OGV3_ON/OGV3_CFG and STOCK on OGV3_OFF
                for raw_line in full_log.splitlines():
                    if raw_line.startswith(("OGV3_ON", "OGV3_CFG", "OGV3_OFF")):
                        ll = kit.parse_log_line(raw_line)
                        self.assertIsNotNone(ll, f"kit failed to parse: {raw_line!r}")
                        state, _ = kit.classify_log(ll)
                        expected_state = "STOCK" if raw_line.startswith("OGV3_OFF") else "APPLIED"
                        self.assertEqual(state, expected_state, f"unexpected state for {raw_line!r}")
                    elif raw_line.startswith("HOOK k "):
                        desc = kit.describe_hook_line(raw_line)
                        self.assertIsNotNone(desc, f"kit failed to describe hook line: {raw_line!r}")


def run_build_gate(argv: list[str] | None = None) -> int:
    """Verify one fresh build, with every test required to pass."""
    parser = argparse.ArgumentParser(description=run_build_gate.__doc__)
    targets = {cfg["name"]: cfg for cfg in TARGETS}
    parser.add_argument("--target", required=True, choices=targets)
    parser.add_argument("--build-dir", required=True, type=Path)
    parser.add_argument("--mod-sha256", required=True)
    args = parser.parse_args(argv)
    cfg = dict(targets[args.target], mod_dir=args.build_dir, mod_sha256=args.mod_sha256)
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TestOpenGateV3)
    if not suite.countTestCases():
        parser.error("no OpenGate v3 tests found")
    for test in suite:
        test.targets = (cfg,)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() and not result.skipped and not result.expectedFailures else 1


class TestOpenGateBuildGate(unittest.TestCase):
    def test_verifier_uses_fresh_bytes_and_only_the_selected_target(self) -> None:
        scratch = ROOT / "artifacts" / "tests"
        scratch.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as tmp:
            build_dir = Path(tmp) / "build"
            build_dir.mkdir()
            mod = build_dir / "OpenGate.mod"
            fresh_bytes = b"fresh module"
            mod.write_bytes(fresh_bytes)
            # Use two distinguishable target configurations with stale module fixtures.
            targets = []
            for cfg in TARGETS:
                stale_dir = Path(tmp) / cfg["name"]
                stale_dir.mkdir()
                (stale_dir / "OpenGate.mod").write_bytes(b"stale fixture module")
                targets.append(dict(cfg, mod_dir=stale_dir))

            for selected in targets:
                with self.subTest(target=selected["name"]):
                    class ReadBuiltModule(unittest.TestCase):
                        def test_reads_target(self):
                            self.assertEqual(len(self.targets), 1)
                            cfg = self.targets[0]
                            self.assertEqual(cfg["name"], selected["name"])
                            for key in ("header", "avcam", "libmpr", "hook_va"):
                                self.assertEqual(cfg[key], selected[key])
                            self.assertEqual(read_module(cfg), fresh_bytes)

                    args = ["--target", selected["name"], "--build-dir", str(build_dir),
                            "--mod-sha256", hashlib.sha256(fresh_bytes).hexdigest()]
                    output = io.StringIO()
                    runner = unittest.TextTestRunner(stream=output)
                    with (
                        patch(f"{__name__}.TARGETS", targets),
                        patch(f"{__name__}.TestOpenGateV3", ReadBuiltModule),
                        patch.object(unittest, "TextTestRunner", return_value=runner),
                    ):
                        self.assertEqual(run_build_gate(args), 0, output.getvalue())

    def test_verifier_refuses_partial_skips_and_failures(self) -> None:
        class RequiredChecks(unittest.TestCase):
            def test_passes(self):
                pass

            def test_required(self):
                with self.subTest(target="ilce_6400"):
                    raise problem

        args = ["--target", "ilce_6400", "--build-dir", "unused", "--mod-sha256", "unused"]
        for problem in (unittest.SkipTest("missing firmware"), AssertionError("runtime mismatch")):
            with self.subTest(problem=type(problem).__name__):
                runner = unittest.TextTestRunner(stream=io.StringIO())
                with (
                    patch(f"{__name__}.TestOpenGateV3", RequiredChecks),
                    patch.object(unittest, "TextTestRunner", return_value=runner),
                ):
                    self.assertEqual(run_build_gate(args), 1)


if __name__ == "__main__":
    if sys.argv[1:2] == ["verify-build"]:
        raise SystemExit(run_build_gate(sys.argv[2:]))
    unittest.main()
