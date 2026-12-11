"""Generic Capstone disassembler and direct-reference scanner for a6700 binaries.

Read-only static analysis of AArch64 (``arm64``) or ARM (``arm``/``thumb``) code in
ELF files (``im.elf``, ``av-cam`` wrappers, kernel modules, ``vmlinux-kallsyms.elf``)
and in raw blobs (``cpapp-b.bin``, ``av-cam.bin``; ``--base`` gives the load address).

Address spaces, chosen with ``--space`` (``--vaddr`` is ``--space vaddr``):

* ``file``: file offset. Valid for every input. This is the default for raw blobs.
* ``vaddr``: ELF virtual address from the PT_LOAD headers (pyelftools). ET_REL
  modules use section-relative ``.text`` offsets (the ``llvm-objdump`` convention).
  Raw blobs use ``--base`` + offset and refuse the space without ``--base``.
  This is the default for ELF files.
* ``ghidra``: Ghidra address, converted by ``tools.research.a6700_address_map``.
  Only for files whose name resolves to a table program in that module.

The VA-to-file mapping is computed here from the PT_LOAD headers, the same rule the
address map derives its slides from; the Ghidra conversions call the map's helpers.
Every address outside a known region fails closed with the file, address, space and
reason. Nothing is guessed.

Engines: ``xrefs`` defaults to ``--engine fast``, a candidate search over the raw
instruction words (regex on the high bytes, exact immediate decode, no per-instruction
Capstone call) whose hits are confirmed by Capstone, so match records equal those of
``--engine capstone`` (the original linear sweep, kept for equivalence checks). Without
``--max-bytes`` the fast engine scans every executable byte; the capstone engine keeps
its 8 MiB default.

Limits: ``xrefs`` reports direct B, BL, B.cond, CBZ and TBZ with an immediate target,
and ADRP+ADD pairs (ADD within 8 instructions, unshifted immediate). It does not
follow register-indirect branches, literal loads or stored pointers. It scans only
executable sections, at most ``--max-bytes`` in total; a truncated scan says so and
is not a complete negative result. ``disasm`` never decodes past its region.

Kernel modules (ET_REL ``.ko``, F-129): the relocations that target ``.text`` are read, and each
instruction they patch carries ``reloc`` (type, symbol, addend). A call or jump relocation sets the row's
``symbol`` to the callee name (``bl`` in a ``.ko`` is encoded as a branch to itself) and, for a callee
defined in the module's own ``.text``, its ``target``. Section-relative relocations name the section
(``.rodata+0x120``).

``cp`` as the file (or ``--cp``) is ``cpapp-b.bin`` with ``--base 0x108000 --space ghidra`` unless
those options are given. Without ``--arch``, ``disasm`` takes the mode of the 1 KiB block at the
address (most of the image is Thumb; A32 regions such as 0x5D5C00..0x610800 decode as ``arm``) and
``xrefs`` scans Thumb.

Usage, from the repository root:

    python -m tools.research.a6700_disasm disasm <file> --addr 0x402490 --count 8
    python -m tools.research.a6700_disasm disasm <file> --addr 0x402490 --len 64 --json
    python -m tools.research.a6700_disasm disasm <blob> --base 0x108000 --arch thumb \\
        --vaddr --addr 0x108000
    python -m tools.research.a6700_disasm xrefs <file> 0x402500 --max-bytes 8388608
    python -m tools.research.a6700_disasm disasm backup.ko --addr 0x120 --count 32   # calls by name
    python -m tools.research.a6700_disasm disasm cp --addr 0x19DA1B8 --count 8
    python -m tools.research.a6700_disasm scan-offset cp --imm 0x11c       # F-158, names when known
    python -m tools.research.a6700_disasm strings-at cp 0x591F04 --words 2
"""
from __future__ import annotations

import argparse
import bisect
import functools
import json
import re
import struct
import sys
from array import array
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Sequence

try:
    import capstone
except ImportError as _exc:  # F-178: say which interpreter to use instead of a bare traceback
    raise SystemExit(f"a6700_disasm: {_exc} (interpreter {sys.executable}). Use the repository venv: "
                     "./venv/Scripts/python.exe on Windows, the WSL venv python in WSL.") from None
from elftools.common.exceptions import ELFError
from elftools.elf.elffile import ELFFile
from elftools.elf.relocation import RelocationSection

from project_paths import PROJECT_ROOT
from tools.research import a6700_address_map as amap

SPACES = ("file", "vaddr", "ghidra")
ARCHES = ("arm64", "thumb", "arm")
# arch -> (capstone arch, capstone mode, instruction alignment in bytes)
_CS_MODES = {
    "arm64": (capstone.CS_ARCH_ARM64, capstone.CS_MODE_ARM, 4),
    "arm": (capstone.CS_ARCH_ARM, capstone.CS_MODE_ARM, 4),
    "thumb": (capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB, 2),
}
EM_ARM = "EM_ARM"          # pyelftools reports e_machine as these names
EM_AARCH64 = "EM_AARCH64"
ELF_MAGIC = b"\x7fELF"
SHF_EXECINSTR = 0x4
DEFAULT_COUNT = 16
DEFAULT_MAX_BYTES = 8 * 1024 * 1024  # capstone engine only; the fast engine scans everything
ENGINES = ("fast", "capstone")
CHUNK = 1 << 16
ADRP_WINDOW = 8        # instructions after an ADRP that may hold its ADD
SYMBOL_SCAN = 256      # nearest preceding symbols examined per lookup


class DisasmError(ValueError):
    """A file or address is refused; the message names the file, address and reason."""


@dataclass(frozen=True)
class Region:
    """``size`` bytes at display address ``start`` are file bytes from ``file_start``."""

    start: int
    file_start: int
    size: int


@dataclass(frozen=True)
class Symbol:
    value: int
    size: int
    name: str


@dataclass
class Binary:
    path: Path
    size: int
    elf: bool
    elf_type: str = ""
    machine: str = ""
    segments: tuple[tuple[int, int, int], ...] = ()  # PT_LOAD (file offset, vaddr, size)
    exec_ranges: tuple[tuple[int, int], ...] = ()    # executable sections (file offset, size)
    text_range: tuple[int, int] | None = None        # .text (file offset, size)
    symbols: tuple[Symbol, ...] = ()                 # sorted by value
    symbol_values: tuple[int, ...] = ()
    base: int | None = None                          # raw blob: address of offset 0
    relocs: dict | None = None                       # ET_REL: .text offset -> Reloc (F-129)


@dataclass(frozen=True)
class Reloc:
    type: str
    symbol: str
    addend: int | None
    target: int | None = None    # call/jump to a function defined in this module's .text

    def label(self) -> str:
        if not self.addend:
            return self.symbol
        return f"{self.symbol}{'+' if self.addend > 0 else '-'}0x{abs(self.addend):x}"


#: Relocation types of calls and jumps (the instruction's own immediate is 0 in a .ko).
CALL_RELOCS = frozenset({"R_AARCH64_CALL26", "R_AARCH64_JUMP26", "R_ARM_CALL", "R_ARM_JUMP24",
                         "R_ARM_PC24", "R_ARM_THM_CALL", "R_ARM_THM_JUMP24"})


# ---- loading ---------------------------------------------------------------

def load_binary(path: str | Path, base: int | None = None) -> Binary:
    """Read the header facts of an ELF file, or treat any other file as a raw blob."""
    path = Path(path)
    if not path.is_file():
        raise DisasmError(f"{path}: no such file")
    size = path.stat().st_size
    with path.open("rb") as stream:
        magic = stream.read(4)
    if magic != ELF_MAGIC:
        return Binary(path=path, size=size, elf=False, base=base)
    if base is not None:
        raise DisasmError(f"{path}: --base applies to raw blobs; ELF addresses come "
                          "from the headers")
    return _load_elf(path, size)


def _load_elf(path: Path, size: int) -> Binary:
    try:
        with path.open("rb") as stream:
            elf = ELFFile(stream)
            elf_type = elf["e_type"]
            segments = tuple(
                (seg["p_offset"], seg["p_vaddr"], seg["p_filesz"])
                for seg in elf.iter_segments()
                if seg["p_type"] == "PT_LOAD" and seg["p_filesz"]
            )
            exec_ranges = []
            text_range = None
            text_index = None
            for index, sec in enumerate(elf.iter_sections()):
                if (sec["sh_flags"] & SHF_EXECINSTR and sec["sh_type"] != "SHT_NOBITS"
                        and sec["sh_size"]):
                    exec_ranges.append((sec["sh_offset"], sec["sh_size"]))
                if sec.name == ".text":
                    text_range = (sec["sh_offset"], sec["sh_size"])
                    text_index = index
            machine = elf["e_machine"]
            symbols = _elf_symbols(elf, elf_type == "ET_REL", text_index)
            relocs = _text_relocs(elf, text_index) if elf_type == "ET_REL" else None
            if machine == "EM_AARCH64":
                symbols = tuple(sorted(symbols + _a64_plt_symbols(elf),
                                       key=lambda sym: (sym.value, sym.name)))
    except (ELFError, OSError, ValueError, struct.error) as exc:
        raise DisasmError(f"{path}: not a readable ELF file ({exc})") from exc
    for off, _vaddr, filesz in segments:
        if off + filesz > size:
            raise DisasmError(f"{path}: PT_LOAD at file offset 0x{off:x} runs past the file")
    return Binary(
        path=path, size=size, elf=True, elf_type=elf_type, machine=machine,
        segments=segments, exec_ranges=tuple(exec_ranges), text_range=text_range,
        symbols=symbols, symbol_values=tuple(sym.value for sym in symbols), relocs=relocs,
    )


def _text_relocs(elf: ELFFile, text_index: int | None) -> dict:
    """F-129: relocations that patch ``.text`` of an ET_REL module, keyed by ``.text`` offset."""
    from elftools.elf.descriptions import describe_reloc_type
    out: dict = {}
    if text_index is None:
        return out
    for sec in elf.iter_sections():
        if not isinstance(sec, RelocationSection) or sec["sh_info"] != text_index:
            continue
        symtab = elf.get_section(sec["sh_link"])
        for rel in sec.iter_relocations():
            sym = symtab.get_symbol(rel["r_info_sym"])
            name, shndx = sym.name, sym["st_shndx"]
            if not name and sym["st_info"]["type"] == "STT_SECTION" and isinstance(shndx, int):
                name = elf.get_section(shndx).name
            rtype = describe_reloc_type(rel["r_info_type"], elf)
            addend = rel["r_addend"] if sec.is_RELA() else None
            target = None
            if rtype in CALL_RELOCS and shndx == text_index:
                target = sym["st_value"] + (addend or 0)
            out[rel["r_offset"]] = Reloc(rtype, name or f"sym#{rel['r_info_sym']}", addend, target)
    return out


def _elf_symbols(elf: ELFFile, rel: bool, text_index: int | None) -> tuple[Symbol, ...]:
    found = []
    for name in (".symtab", ".dynsym"):
        section = elf.get_section_by_name(name)
        if section is None:
            continue
        for sym in section.iter_symbols():
            shndx = sym["st_shndx"]
            if (sym["st_info"]["type"] not in ("STT_FUNC", "STT_NOTYPE") or not sym.name
                    or not isinstance(shndx, int) or shndx == 0):
                continue
            # ET_REL symbol values are section-relative; keep only .text symbols.
            if rel and shndx != text_index:
                continue
            found.append(Symbol(sym["st_value"], sym["st_size"], sym.name))
    found.sort(key=lambda sym: (sym.value, sym.name))
    return tuple(found)


def a64_plt_stubs(plt: bytes, plt_vaddr: int, slot_names: dict[int, str]) -> dict[int, str]:
    """F-101: AArch64 PLT stub address -> import name.

    A stub is ``adrp x16, PAGE; ldr x17, [x16, #LO]; [add x16, x16, #LO;] br x17``; the GOT slot
    ``PAGE + LO`` is looked up in ``slot_names`` (``.rela.plt`` r_offset -> symbol name)."""
    stubs = {}
    words = [int.from_bytes(plt[i:i + 4], "little") for i in range(0, len(plt) - 3, 4)]
    for i, w in enumerate(words[:-2]):
        if w & 0x9F00001F != 0x90000010:                 # adrp x16
            continue
        ldr = words[i + 1]
        if ldr & 0xFFC003FF != 0xF9400211:               # ldr x17, [x16, #imm12*8]
            continue
        if 0xD61F0220 not in words[i + 2:i + 4]:         # br x17
            continue
        pc = plt_vaddr + 4 * i
        imm = ((w >> 29) & 3) | (((w >> 5) & 0x7FFFF) << 2)
        page = (pc & ~0xFFF) + (_sext(imm, 21) << 12)
        slot = page + ((ldr >> 10) & 0xFFF) * 8
        if slot in slot_names:
            stubs[pc] = slot_names[slot]
    return stubs


def _a64_plt_symbols(elf: ELFFile) -> tuple[Symbol, ...]:
    rela = elf.get_section_by_name(".rela.plt")
    plt = elf.get_section_by_name(".plt")
    if rela is None or plt is None or plt["sh_type"] == "SHT_NOBITS":
        return ()
    symtab = elf.get_section(rela["sh_link"])
    names = {}
    for reloc in rela.iter_relocations():
        sym = symtab.get_symbol(reloc["r_info_sym"])
        if sym is not None and sym.name:
            names[reloc["r_offset"]] = sym.name
    stubs = a64_plt_stubs(plt.data(), plt["sh_addr"], names)
    return tuple(Symbol(addr, 16, f"{name}@plt") for addr, name in stubs.items())


@functools.lru_cache(maxsize=16)
def _resolve_table(path_str: str) -> amap.Program:
    name = Path(path_str).name
    try:
        prog = amap.resolve(name)
    except (amap.UnknownProgram, amap.AddressError, amap.MissingArtifact,
            amap.MissingDependency) as exc:
        raise DisasmError(f"{path_str}: ghidra space needs an a6700_address_map program "
                          f"({exc})") from exc
    if prog.absolute_path().resolve() != Path(path_str).resolve():
        raise DisasmError(f"{path_str}: name {name!r} resolves to a different table file")
    return prog


def table_program(binary: Binary) -> amap.Program:
    return _resolve_table(str(binary.path.resolve()))


# ---- address spaces --------------------------------------------------------

def _fail(binary: Binary, space: str, addr: int, reason: str) -> DisasmError:
    return DisasmError(f"{binary.path}: address 0x{addr:x} ({space}): {reason}")


def _refuse(binary: Binary, reason: str) -> DisasmError:
    return DisasmError(f"{binary.path}: {reason}")


def regions(binary: Binary, space: str) -> list[Region]:
    """Every mapped range of ``space``, as display start, file start and size."""
    if space == "file":
        return [Region(0, 0, binary.size)]
    if space == "vaddr":
        if not binary.elf:
            if binary.base is None:
                raise _refuse(binary, "a raw blob has no virtual addresses; pass --base")
            return [Region(binary.base, 0, binary.size)]
        if binary.elf_type == "ET_REL":
            if binary.text_range is None:
                raise _refuse(binary, "ET_REL without .text has no section-relative addresses")
            off, size = binary.text_range
            return [Region(0, off, size)]
        return [Region(vaddr, off, size) for off, vaddr, size in binary.segments]
    if space == "ghidra":
        prog = table_program(binary)
        if prog.kind == "flat":
            return [Region(prog.file_offset_to_ghidra, 0, prog.image_size or binary.size)]
        if prog.et_rel:
            if prog.text_file_offset is None or prog.text_size is None:
                raise _refuse(binary, "table entry has no .text placement")
            return [Region(prog.file_offset_to_ghidra + prog.text_file_offset,
                           prog.text_file_offset, prog.text_size)]
        return [Region(vaddr + prog.elf_va_to_ghidra, off, size)
                for off, vaddr, size in prog.segments]
    raise DisasmError(f"unknown address space {space!r}")


def locate(binary: Binary, space: str, addr: int) -> tuple[int, int]:
    """Return ``(file offset of addr, bytes left in its region)`` or refuse."""
    for region in regions(binary, space):
        if region.start <= addr < region.start + region.size:
            off = region.file_start + (addr - region.start)
            if space == "ghidra":
                # The region and the table helper must agree; the helper owns the convention.
                try:
                    helper_off = table_program(binary).file_offset_from_ghidra(addr)
                except amap.AddressError as exc:
                    raise _fail(binary, space, addr, str(exc)) from exc
                if helper_off != off:
                    raise _fail(binary, space, addr,
                                "region and a6700_address_map disagree on the file offset")
            return off, region.start + region.size - addr
    raise _fail(binary, space, addr, "not inside a mapped region")


def vaddr_of(binary: Binary, space: str, addr: int) -> int | None:
    """ELF address (or ET_REL section-relative offset) of a display address, if any."""
    if not binary.elf:
        return None
    try:
        off, _ = locate(binary, space, addr)
    except DisasmError:
        return None
    if binary.elf_type == "ET_REL":
        start, size = binary.text_range or (0, 0)
        return off - start if start <= off < start + size else None
    for seg_off, vaddr, size in binary.segments:
        if seg_off <= off < seg_off + size:
            return vaddr + (off - seg_off)
    return None


def symbol_for(binary: Binary, vaddr: int | None) -> str | None:
    """Name plus offset of the symbol that contains ``vaddr``; no nearest-guessing."""
    if vaddr is None or not binary.symbols:
        return None
    hi = bisect.bisect_right(binary.symbol_values, vaddr)
    for sym in reversed(binary.symbols[max(0, hi - SYMBOL_SCAN):hi]):
        if sym.value <= vaddr < sym.value + max(sym.size, 1):
            offset = vaddr - sym.value
            return sym.name if offset == 0 else f"{sym.name}+0x{offset:x}"
    return None


def _default_space(binary: Binary) -> str:
    return "vaddr" if binary.elf else "file"


def _arch_for(binary: Binary, arch: str | None) -> str:
    if arch is not None:
        return arch
    if not binary.elf:
        return "arm64"
    if binary.machine == EM_AARCH64:
        return "arm64"
    if binary.machine == EM_ARM:
        return "arm"
    raise _refuse(binary, f"e_machine {binary.machine or 'unknown'} is not ARM or AArch64; "
                          "pass --arch")


def _capstone(arch: str) -> capstone.Cs:
    cs_arch, mode, _ = _CS_MODES[arch]
    md = capstone.Cs(cs_arch, mode)
    md.detail = True
    return md


# ---- decoding --------------------------------------------------------------

def _iter_insns(md: capstone.Cs, data: bytes, base: int,
                step: int) -> Iterator[tuple[int, capstone.CsInsn | None]]:
    """Yield ``(address, insn)``; ``insn`` is None where ``step`` bytes do not decode."""
    off = 0
    while off < len(data):
        end = off
        for insn in md.disasm(data[off:off + CHUNK], base + off):
            end = insn.address - base + insn.size
            yield insn.address, insn
        if end == off:
            yield base + off, None
            off += step
        else:
            off = end


def _branch_target(insn: capstone.CsInsn) -> int | None:
    """Immediate target of a direct branch or call, or None."""
    if not (insn.group(capstone.CS_GRP_CALL) or insn.group(capstone.CS_GRP_JUMP)):
        return None
    imms = [op.imm for op in insn.operands if op.type == capstone.CS_OP_IMM]
    # Capstone reports 64-bit immediates as signed: kernel VAs (0xffffffc0...) come back negative (F-202).
    return imms[-1] & 0xFFFFFFFFFFFFFFFF if imms else None


def _reloc_at(binary: Binary, file_off: int, size: int) -> Reloc | None:
    if not binary.relocs or binary.text_range is None:
        return None
    rel_off = file_off - binary.text_range[0]
    return next((binary.relocs[k] for k in range(rel_off, rel_off + size) if k in binary.relocs), None)


def _read(path: Path, offset: int, length: int) -> bytes:
    with path.open("rb") as stream:
        stream.seek(offset)
        return stream.read(length)


def disassemble(path: str | Path, addr: int, *, space: str | None = None,
                count: int | None = None, length: int | None = None,
                arch: str | None = None, base: int | None = None, resync: bool = False) -> dict:
    """Disassemble from ``addr``; stops at ``count`` instructions or ``length`` bytes.

    Without ``resync`` the sweep stops at the first undecodable unit (the default: a stop is never
    hidden). With ``resync`` (F-165, F-166) each undecodable unit becomes a ``.data`` row and the sweep goes on,
    so a data block or literal pool inside code does not end the listing; ``data_rows`` counts them.
    The rows after a data block are only as good as the mode: a region that mixes A32 and Thumb needs
    one call per mode."""
    binary = load_binary(path, base)
    arch = _arch_for(binary, arch)
    explicit_space = space is not None
    space = space or _default_space(binary)
    step = _CS_MODES[arch][2]
    if addr % step:
        raise _fail(binary, space, addr, f"not aligned to the {step}-byte {arch} instruction size")
    warnings = _va_as_offset_warnings(binary, space, explicit_space, addr)
    if count is None and length is None:
        count = DEFAULT_COUNT
    if (count is not None and count < 1) or (length is not None and length < 1):
        raise _refuse(binary, "--count and --len must be at least 1")
    off, room = locate(binary, space, addr)
    limits = [room]
    if length is not None:
        limits.append(length)
    if count is not None:
        limits.append(count * 4)  # 4 bytes bounds any count of AArch64/ARM instructions
    budget = min(limits)
    data = _read(binary.path, off, budget)

    md = _capstone(arch)
    rows = []
    data_rows = 0
    stop = f"read budget exhausted at 0x{addr + budget:x}"
    for insn_addr, insn in _iter_insns(md, data, addr, step):
        if count is not None and len(rows) == count:
            stop = "count reached"
            break
        if insn is None and resync:
            raw = data[insn_addr - addr:insn_addr - addr + step]
            if len(raw) < step:
                break
            rows.append({"address": insn_addr, "file_offset": off + (insn_addr - addr), "bytes": raw.hex(" "),
                         "mnemonic": ".data", "op_str": f"0x{int.from_bytes(raw, 'little'):0{2 * step}x}",
                         "target": None, "symbol": None, "data": True})
            data_rows += 1
            continue
        if insn is None:
            stop = (f"undecodable bytes at 0x{insn_addr:x} (data, or a real instruction after a "
                    "branch: --resync shows it as .data and goes on; a restart with --addr "
                    "also works)")
            break
        target = _branch_target(insn)
        symbol = symbol_for(binary, vaddr_of(binary, space, target)) if target is not None else None
        row = {
            "address": insn_addr,
            "file_offset": off + (insn_addr - addr),
            "bytes": insn.bytes.hex(" "),
            "mnemonic": insn.mnemonic,
            "op_str": insn.op_str,
            "target": target,
            "symbol": symbol,
        }
        rel = _reloc_at(binary, row["file_offset"], insn.size)
        if rel is not None:
            row["reloc"] = {"type": rel.type, "symbol": rel.symbol, "addend": rel.addend}
            if rel.type in CALL_RELOCS:
                row["symbol"] = rel.label()
                row["target"] = None
                if rel.target is not None and space in ("vaddr", "file"):
                    row["target"] = rel.target if space == "vaddr" else rel.target + binary.text_range[0]
        rows.append(row)
    if count is not None and len(rows) == count:
        stop = "count reached"
    elif stop.startswith("read budget") and length is not None and budget == length:
        # F-024: the --len range ended normally; this is not a truncated read.
        nxt = rows[-1]["address"] + len(bytes.fromhex(rows[-1]["bytes"])) if rows else addr
        stop = f"end of --len range at 0x{addr + length:x} (next instruction 0x{nxt:x})"
    if not rows or all(r.get("data") for r in rows):
        raise _fail(binary, space, addr, f"no instruction decodes ({stop}); the address may be data, "
                                         f"mid-instruction, or the other mode ({'--arch arm' if arch == 'thumb' else '--arch thumb'})")
    return {
        "file": str(binary.path),
        "arch": arch,
        "space": space,
        "start": addr,
        "file_offset": off,
        "stop": stop,
        "instructions": rows,
        **({"data_rows": data_rows} if resync else {}),
        **({"warnings": warnings} if warnings else {}),
    }


def _va_as_offset_warnings(binary: Binary, space: str, explicit_space: bool, addr: int) -> list[str]:
    """F-156: a raw blob with ``--base`` and no ``--space`` reads ``--addr`` as a file offset.

    An address past the end of the file is refused before anything is decoded. An address at or
    above ``--base`` is most likely a VA from Ghidra or a note: it still decodes (the file offset
    reading is valid), but the file offset used and the ``--cp`` / ``--space`` fix are named.
    """
    if binary.elf and not explicit_space and space == "vaddr":
        # F-184: an address copied from Ghidra is silently read as an ELF VA otherwise.
        return [f"note: --addr 0x{addr:x} is read as an ELF VA (default space vaddr); a Ghidra "
                "address needs --space ghidra (Ghidra = ELF VA + 0x100000 for appFw.so)"]
    if binary.elf or binary.base is None or space != "file" or explicit_space:
        return []
    hint = ("--addr is read as a FILE OFFSET (the default space of a raw blob); for the CP image "
            "use --cp (Ghidra VA), for another blob --space vaddr (VA = --base + offset)")
    if addr >= binary.size:
        raise _refuse(binary, f"--addr 0x{addr:x} is outside the file (size 0x{binary.size:x}); {hint}")
    if addr >= binary.base:
        return [f"warning: --addr 0x{addr:x} >= --base 0x{binary.base:x} looks like a VA but is read "
                f"as file offset 0x{addr:x}; {hint}; as a VA it would be file offset "
                f"0x{addr - binary.base:x}"]
    return []


# ---- xrefs -----------------------------------------------------------------

def _scan_ranges(binary: Binary) -> tuple[tuple[int, int], ...]:
    """Executable (file offset, size) ranges; a raw blob has no section table, so all of it."""
    if binary.elf:
        return binary.exec_ranges
    return ((0, binary.size),)


def find_xrefs(path: str | Path, target: int, *, space: str | None = None,
               arch: str | None = None, base: int | None = None,
               max_bytes: int | None = None, engine: str = "fast",
               print_space: str | None = None) -> dict:
    """Find direct branches and ADRP+ADD pairs that reach ``target``.

    ``print_space`` (F-046) adds ``print_address`` to every match: the site in that space
    (for example ``ghidra`` = ELF vaddr + 0x100000 for appFw.so). ``address`` keeps the
    meaning it always had: the site in the search ``space``.

    ``max_bytes=None`` scans everything with the fast engine and 8 MiB with ``capstone``.
    """
    if engine not in ENGINES:
        raise DisasmError(f"unknown engine {engine!r}; use one of {', '.join(ENGINES)}")
    if max_bytes is None and engine == "capstone":
        max_bytes = DEFAULT_MAX_BYTES
    if max_bytes is not None and max_bytes < 1:
        raise DisasmError("--max-bytes must be at least 1")
    binary = load_binary(path, base)
    arch = _arch_for(binary, arch)
    space = space or _default_space(binary)
    step = _CS_MODES[arch][2]
    if target % step:
        raise _fail(binary, space, target, f"not aligned to the {step}-byte {arch} instruction size")
    locate(binary, space, target)  # refuse unmapped targets before scanning

    md = _capstone(arch)
    matches: list[dict] = []
    scanned = 0
    truncated = False
    for region in regions(binary, space):
        for ex_off, ex_size in _scan_ranges(binary):
            lo = max(region.file_start, ex_off)
            hi = min(region.file_start + region.size, ex_off + ex_size)
            if lo >= hi:
                continue
            disp = region.start + (lo - region.file_start)
            pos = lo + (-disp) % step  # start on an instruction boundary
            while pos < hi:
                if max_bytes is not None and scanned >= max_bytes:
                    truncated = True
                    break
                n = hi - pos if max_bytes is None else min(hi - pos, max_bytes - scanned)
                block = _read(binary.path, pos, n)
                block_addr = region.start + (pos - region.file_start)
                if engine == "capstone":
                    _scan_block(md, block, block_addr, pos, target, step, matches)
                else:
                    _scan_block_fast(arch, block, block_addr, pos, target, step, matches)
                pos += n
                scanned += n
            if truncated:
                break
        if truncated:
            break
    if scanned == 0:
        # Never report "no matches" for a scan that read nothing.
        raise DisasmError(
            f"{binary.path}: xrefs scanned 0 bytes (file size {binary.size}, "
            f"{'ELF' if binary.elf else 'raw blob'}, space {space}, "
            f"{len(binary.exec_ranges)} executable ranges); nothing to scan")
    if print_space and print_space != space:
        if print_space not in SPACES:
            raise DisasmError(f"unknown address space {print_space!r}")
        for match in matches:
            match["print_address"] = address_in(binary, print_space, match["file_offset"])
    else:
        print_space = space
    return {
        "file": str(binary.path),
        "arch": arch,
        "space": space,
        "print_space": print_space,
        "target": target,
        "scanned_bytes": scanned,
        "max_bytes": max_bytes,
        "truncated": truncated,
        "matches": matches,
    }


def address_in(binary: Binary, space: str, file_off: int) -> int | None:
    """Address of file offset ``file_off`` in ``space``, or None when it is not mapped there."""
    for region in regions(binary, space):
        if region.file_start <= file_off < region.file_start + region.size:
            return region.start + (file_off - region.file_start)
    return None


def _branch_match(insn: capstone.CsInsn, file_off: int) -> dict:
    return {
        "address": insn.address,
        "file_offset": file_off,
        "kind": "call" if insn.group(capstone.CS_GRP_CALL) else "branch",
        "mnemonic": insn.mnemonic,
        "op_str": insn.op_str,
    }


def _scan_block(md: capstone.Cs, block: bytes, block_addr: int, block_file: int,
                target: int, step: int, matches: list[dict]) -> None:
    pending: dict[int, tuple[int, int]] = {}  # ADRP dest register -> (address, page)
    for insn_addr, insn in _iter_insns(md, block, block_addr, step):
        if insn is None:
            continue
        file_off = block_file + (insn_addr - block_addr)
        if _branch_target(insn) == target:
            matches.append(_branch_match(insn, file_off))
        ops = insn.operands
        if (insn.mnemonic == "adrp" and len(ops) == 2
                and ops[0].type == capstone.CS_OP_REG and ops[1].type == capstone.CS_OP_IMM):
            pending[ops[0].reg] = (insn_addr, ops[1].imm & 0xFFFFFFFFFFFFFFFF)
        elif (insn.mnemonic == "add" and len(ops) == 3
              and ops[1].type == capstone.CS_OP_REG and ops[2].type == capstone.CS_OP_IMM
              and ops[2].shift.type == 0 and ops[1].reg in pending):
            page_addr, page = pending[ops[1].reg]
            if insn_addr - page_addr <= 4 * ADRP_WINDOW and (page + ops[2].imm) & 0xFFFFFFFFFFFFFFFF == target:
                matches.append({
                    "address": insn_addr,
                    "file_offset": file_off,
                    "kind": "adrp+add",
                    "mnemonic": insn.mnemonic,
                    "op_str": insn.op_str,
                    "adrp_address": page_addr,
                })


# ---- fast candidate search -------------------------------------------------
#
# Fixed-width ISAs (arm64, A32): every aligned word is decoded independently by the
# linear sweep, so a branch word is a hit exactly when its immediate reaches the target.
# A regex over the high bytes finds words that can be branches; the immediate is decoded
# in Python and each hit is confirmed with Capstone on that single word. Thumb is
# variable width, so a hit also needs the linear sweep to be in sync at that halfword;
# ``_thumb_sweep_hit`` decides that. Only the instruction forms the Capstone engine
# reports are searched: B, BL, BLX (immediate), B.cond, CBZ/CBNZ, TBZ/TBNZ and ADRP+ADD.

_SYNC_WINDOW = 64  # halfwords swept before a Thumb candidate to establish sync
_IT_REACH = 12     # halfwords of context decoded before a hit (an IT block spans at most 9)

_A64_BRANCH_RE = re.compile(rb"[\x14-\x17\x94-\x97\x54\x34\x35\xb4\xb5\x36\x37\xb6\xb7]")
_A64_ADRP_RE = re.compile(rb"[\x90\xb0\xd0\xf0]")
# A32 B/BL/BLX: bits 27..25 are 101, any condition field.
_A32_BRANCH_RE = re.compile(
    b"[" + b"".join(re.escape(bytes([(c << 4) | low])) for c in range(16) for low in (0xA, 0xB)) + b"]")
_T32_PAIR_RE = re.compile(rb"(?=[\xf0-\xf7][\x80-\xff])")
_T16_RE = re.compile(rb"[\xe0-\xe7\xd0-\xdd\xb1\xb3\xb9\xbb]")


def _words(block: bytes, width: int) -> array:
    arr = array("I" if width == 4 else "H")
    arr.frombytes(block[:len(block) - len(block) % width])
    if sys.byteorder == "big":
        arr.byteswap()
    return arr


def _sext(value: int, bits: int) -> int:
    sign = 1 << (bits - 1)
    return (value ^ sign) - sign


def _a64_branch_hits(block: bytes, block_addr: int, target: int) -> list[int]:
    words = _words(block, 4)
    hits = []
    for m in _A64_BRANCH_RE.finditer(block[3:len(words) * 4:4]):
        i = m.start()
        w = words[i]
        if w & 0x7C000000 == 0x14000000:
            off = _sext(w & 0x3FFFFFF, 26) << 2
        elif w & 0xFF000010 == 0x54000000 or w & 0x7E000000 == 0x34000000:
            off = _sext((w >> 5) & 0x7FFFF, 19) << 2
        elif w & 0x7E000000 == 0x36000000:
            off = _sext((w >> 5) & 0x3FFF, 14) << 2
        else:
            continue
        if block_addr + 4 * i + off == target:
            hits.append(i)
    return hits


def _a64_adrp_add_hits(block: bytes, block_addr: int, target: int) -> list[tuple[int, int]]:
    """(ADRP index, ADD index) pairs that may reach ``target``; Capstone confirms them."""
    words = _words(block, 4)
    n = len(words)
    want_page = target & ~0xFFF
    want_imm = target & 0xFFF
    pairs = []
    for m in _A64_ADRP_RE.finditer(block[3:n * 4:4]):
        i = m.start()
        w = words[i]
        if w & 0x9F000000 != 0x90000000 or w & 31 == 31:
            continue
        page = ((block_addr + 4 * i) & ~0xFFF) + (
            _sext(((w >> 5) & 0x7FFFF) << 2 | ((w >> 29) & 3), 21) << 12)
        if page != want_page:
            continue
        rd = w & 31
        for j in range(i + 1, min(n, i + 1 + ADRP_WINDOW)):
            w2 = words[j]
            if w2 & 0x9F000000 == 0x90000000 and w2 & 31 == rd:
                break  # a newer ADRP owns the register; its own page decides
            if (w2 & 0xFFC00000 == 0x91000000 and (w2 >> 5) & 31 == rd
                    and (w2 >> 10) & 0xFFF == want_imm):
                pairs.append((i, j))
    return pairs


def _a32_branch_hits(block: bytes, block_addr: int, target: int) -> list[int]:
    words = _words(block, 4)
    hits = []
    for m in _A32_BRANCH_RE.finditer(block[3:len(words) * 4:4]):
        i = m.start()
        w = words[i]
        off = _sext(w & 0xFFFFFF, 24) << 2
        if w >> 28 == 0xF:  # BLX (immediate): bit 24 is the halfword offset
            off |= (w >> 24 & 1) << 1
        if block_addr + 4 * i + 8 + off == target:
            hits.append(i)
    return hits


def _thumb_candidates(block: bytes, block_addr: int, target: int) -> list[int]:
    """Halfword indexes whose bytes encode a direct branch to ``target`` (sync unchecked)."""
    halves = _words(block, 2)
    n = len(halves)
    hb = block[1:n * 2:2]
    hits = []
    for m in _T32_PAIR_RE.finditer(hb):
        i = m.start()
        h1 = halves[i]
        h2 = halves[i + 1]
        s = (h1 >> 10) & 1
        top = h2 & 0xD000
        pc = block_addr + 2 * i + 4
        if top == 0xD000 or top == 0x9000 or (top == 0xC000 and not h2 & 1):
            i1 = 1 ^ (((h2 >> 13) & 1) ^ s)
            i2 = 1 ^ (((h2 >> 11) & 1) ^ s)
            high = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12)
            if top == 0xC000:  # BLX (immediate): word-aligned PC, imm10L:00
                dest = (pc & ~3) + _sext(high | (((h2 >> 1) & 0x3FF) << 2), 25)
            else:
                dest = pc + _sext(high | ((h2 & 0x7FF) << 1), 25)
        elif top == 0x8000 and ((h1 >> 6) & 0xF) < 0xE:  # B<c>.W
            dest = pc + _sext((s << 20) | (((h2 >> 11) & 1) << 19) | (((h2 >> 13) & 1) << 18)
                              | ((h1 & 0x3F) << 12) | ((h2 & 0x7FF) << 1), 21)
        else:
            continue
        if dest == target:
            hits.append(i)
    for m in _T16_RE.finditer(hb):
        i = m.start()
        h = halves[i]
        if h & 0xF800 == 0xE000:
            off = _sext(h & 0x7FF, 11) << 1
        elif h & 0xF000 == 0xD000:
            if (h >> 8) & 0xF >= 0xE:
                continue
            off = _sext(h & 0xFF, 8) << 1
        elif h & 0xF500 == 0xB100:
            off = (((h >> 9) & 1) << 6) | (((h >> 3) & 0x1F) << 1)
        else:
            continue
        if block_addr + 2 * i + 4 + off == target:
            hits.append(i)
    return sorted(hits)


def _sweep_positions(md: capstone.Cs, data: bytes, base: int, stop: int) -> list[int]:
    """Addresses of the instructions a linear Thumb sweep emits up to ``stop`` (no detail)."""
    positions: list[int] = []
    off = 0
    while off < len(data):
        end = off
        for a, size, _mnemonic, _ops in md.disasm_lite(data[off:], base + off):
            positions.append(a)
            end = a - base + size
            if a >= stop:
                return positions
        if end == off:
            positions.append(base + off)
            off += 2
        else:
            off = end
    return positions


def _thumb_sweep_hit(md: capstone.Cs, lite: capstone.Cs, block: bytes, block_addr: int, i: int,
                     target: int) -> capstone.CsInsn | None:
    """The branch to ``target`` that Capstone's linear sweep emits at halfword ``i``, or None.

    A sweep from the block start is exact. Otherwise two windows of opposite halfword
    parity are swept; when only one reaches ``i``, the sweep from the block start decides.
    The instruction is then decoded with detail from a sweep position a few halfwords
    earlier, so an enclosing IT block still names the instruction as the full sweep does.
    """
    addr = block_addr + 2 * i

    def positions(start: int) -> list[int]:
        return _sweep_positions(lite, block[2 * start:2 * (i + 2)], block_addr + 2 * start, addr)

    lo = i - _SYNC_WINDOW
    if lo <= 0:
        chain = positions(0)
    else:
        first, second = positions(lo), positions(lo + 1)
        chain = first if (addr in first) == (addr in second) else positions(0)
        if addr not in chain:
            return None
    if addr not in chain:
        return None
    anchor = next((p for p in reversed(chain) if p <= addr - 2 * _IT_REACH), chain[0])
    data = block[anchor - block_addr:2 * (i + 2)]
    for a, insn in _iter_insns(md, data, anchor, 2):
        if a == addr:
            return insn if insn is not None and _branch_target(insn) == target else None
        if a > addr:
            break
    return None


def _scan_block_fast(arch: str, block: bytes, block_addr: int, block_file: int,
                     target: int, step: int, matches: list[dict]) -> None:
    found: dict[int, dict] = {}
    if arch == "thumb":
        md, lite = _capstone("thumb"), _capstone("thumb")
        lite.detail = False
        for i in _thumb_candidates(block, block_addr, target):
            insn = _thumb_sweep_hit(md, lite, block, block_addr, i, target)
            if insn is not None:
                found[insn.address] = _branch_match(insn, block_file + (insn.address - block_addr))
    else:
        md = _capstone(arch)
        hits = (_a64_branch_hits if arch == "arm64" else _a32_branch_hits)(block, block_addr, target)
        for i in hits:
            for insn in md.disasm(block[4 * i:4 * i + 4], block_addr + 4 * i):
                if _branch_target(insn) == target:
                    found[insn.address] = _branch_match(insn, block_file + (insn.address - block_addr))
        if arch == "arm64":
            for i, j in _a64_adrp_add_hits(block, block_addr, target):
                window: list[dict] = []
                _scan_block(md, block[4 * i:4 * j + 4], block_addr + 4 * i,
                            block_file + 4 * i, target, step, window)
                for match in window:
                    if match["kind"] == "adrp+add" and match["address"] == block_addr + 4 * j:
                        found[match["address"]] = match
    matches.extend(found[address] for address in sorted(found))


# ---- scan-offset and strings-at (F-158) ------------------------------------

def scan_offset(path: str | Path, imm: int, *, space: str | None = None, arch: str | None = None,
                base: int | None = None) -> dict:
    """Every load or store whose memory operand has displacement ``imm`` (a struct field offset).

    A linear sweep with Capstone detail over the executable ranges (a raw blob: all of it).
    PC-relative literal loads are not field accesses and are skipped (counted). A raw blob that
    mixes Thumb and A32 is swept in one mode: pass ``--arch`` for each mode.
    """
    binary = load_binary(path, base)
    arch = _arch_for(binary, arch)
    space = space or _default_space(binary)
    step = _CS_MODES[arch][2]
    md = _capstone(arch)
    pc_regs = {capstone.arm_const.ARM_REG_PC} if arch != "arm64" else set()
    hits: list[dict] = []
    literal = scanned = 0
    for region in regions(binary, space):
        for ex_off, ex_size in _scan_ranges(binary):
            lo = max(region.file_start, ex_off)
            hi = min(region.file_start + region.size, ex_off + ex_size)
            if lo >= hi:
                continue
            disp = region.start + (lo - region.file_start)
            pos = lo + (-disp) % step
            data = _read(binary.path, pos, hi - pos)
            scanned += len(data)
            block_addr = region.start + (pos - region.file_start)
            for addr, insn in _iter_insns(md, data, block_addr, step):
                if insn is None or not insn.mnemonic.startswith(("ld", "st")):
                    continue
                for op in insn.operands:
                    if op.type == capstone.CS_OP_MEM and op.mem.disp == imm and op.mem.index == 0:
                        if op.mem.base in pc_regs:
                            literal += 1
                            break
                        hits.append({"address": addr, "file_offset": pos + (addr - block_addr),
                                     "mnemonic": insn.mnemonic, "op_str": insn.op_str})
                        break
    if scanned == 0:
        raise DisasmError(f"{binary.path}: scan-offset scanned 0 bytes; nothing to scan")
    return {"file": str(binary.path), "arch": arch, "space": space, "imm": imm,
            "scanned_bytes": scanned, "pc_relative_skipped": literal, "hits": hits}


def _function_namer(path: str | Path, base: int | None):
    """site -> ``fn 0x... <ledger name>`` through the a6700_refs index and the ledger, or None.

    Needs a table program or ``--base``; any failure to build the index means no names, never
    a guess. The index is built on first use (``a6700_refs`` documents its cache)."""
    try:
        from tools.research import a6700_refs as refs
        image, ix_base = refs.resolve_image(str(path), base)
        index_file, _ = refs.ensure_index(image, ix_base)
        ix = refs.Index.load(index_file, image)
        ledger = refs.ledger_name_lookup(image)
    except Exception as exc:  # noqa: BLE001 - names are optional; say why they are absent
        print(f"note: no function names ({exc})", file=sys.stderr)
        return None

    def namer(site: int) -> str | None:
        fn = ix.function_of(site)
        if fn is None or fn.get("far"):
            return None
        entry = fn["entry"]
        name = ledger(entry) if ledger else None
        return f"fn 0x{entry:X}" + (f" <{name}>" if name else "")
    return namer


def strings_at(path: str | Path, addrs: Sequence[int], *, space: str | None = None,
               base: int | None = None, max_len: int = 120, words: int = 0) -> dict:
    """NUL-terminated string (and optionally ``words`` 32-bit words) at each address."""
    binary = load_binary(path, base)
    space = space or _default_space(binary)
    rows = []
    for addr in addrs:
        off, room = locate(binary, space, addr)
        raw = _read(binary.path, off, min(room, max_len + 1))
        end = raw.find(b"\0")
        text = raw[:end] if end >= 0 else raw
        row = {"address": addr, "file_offset": off, "terminated": end >= 0,
               "string": text.decode("ascii", "replace").replace("\ufffd", "?")}
        if words:
            blob = _read(binary.path, off, min(room, 4 * words))
            row["words"] = [int.from_bytes(blob[i:i + 4], "little") for i in range(0, len(blob) - 3, 4)]
        rows.append(row)
    return {"file": str(binary.path), "space": space, "rows": rows}


# ---- output ----------------------------------------------------------------

CALL_MNEMONICS = ("bl", "blx", "blr")


def calls_only(result: dict) -> dict:
    """F-017: the disassembly reduced to its call rows (``stop`` and counts kept)."""
    rows = result["instructions"]
    calls = [r for r in rows if r["mnemonic"].split(".")[0] in CALL_MNEMONICS]
    return dict(result, instructions=calls, filter=f"calls: {len(calls)} of {len(rows)} instructions")


def format_disasm(result: dict) -> str:
    for warning in result.get("warnings", []):
        print(warning, file=sys.stderr)
    lines = [f"{result['file']}: arch {result['arch']} space {result['space']} "
             f"start 0x{result['start']:x} (file offset 0x{result['file_offset']:x})"]
    for row in result["instructions"]:
        line = (f"0x{row['address']:08x}  off 0x{row['file_offset']:06x}  "
                f"{row['bytes']:<11}  {row['mnemonic']:<7} {row['op_str']}").rstrip()
        if row["symbol"]:
            line += f"  ; <{row['symbol']}>"
        rel = row.get("reloc")
        if rel and rel["type"] not in CALL_RELOCS:
            label = Reloc(rel["type"], rel["symbol"], rel["addend"]).label()
            line += f"  ; {rel['type']} {label}"
        lines.append(line)
    if result.get("filter"):
        lines.append(f"filter: {result['filter']}")
    if "data_rows" in result:
        lines.append(f"resync: {result['data_rows']} undecodable unit(s) shown as .data of "
                     f"{len(result['instructions'])} row(s)")
    lines.append(f"stop: {result['stop']}")
    return "\n".join(lines)


def format_scan_offset(result: dict) -> str:
    lines = [f"{result['file']}: loads/stores with immediate 0x{result['imm']:x} "
             f"(space {result['space']}, arch {result['arch']}); scanned {result['scanned_bytes']} bytes, "
             f"{len(result['hits'])} hits, {result['pc_relative_skipped']} pc-relative literal loads skipped"]
    for h in result["hits"]:
        line = f"0x{h['address']:08X}  {h['mnemonic']} {h['op_str']}"
        if h.get("function"):
            line += f"  ; {h['function']}"
        lines.append(line)
    return "\n".join(lines)


def format_strings_at(result: dict) -> str:
    lines = []
    for r in result["rows"]:
        line = f"0x{r['address']:08X} (file offset 0x{r['file_offset']:x}): {r['string']!r}"
        if not r["terminated"]:
            line += "  [no NUL within the limit]"
        if "words" in r:
            line += "  words " + " ".join(f"{w:08X}" for w in r["words"])
        lines.append(line)
    return "\n".join(lines)


# F-188: `a6700_strmap callers`, `a6700_refs` and Ghidra print Ghidra addresses, while an ELF defaults to the
# vaddr space here; the same number then names a different function (appFw.so: Ghidra = ELF VA + 0x100000).
XREFS_SPACE_NOTE = ("note: 0x{target:x} was read as an ELF VA (default space vaddr). An address copied from "
                    "a6700_strmap, a6700_refs or Ghidra is a Ghidra address: rerun with --space ghidra "
                    "(Ghidra = ELF VA + 0x100000 for appFw.so); the two spaces name different functions")


def format_xrefs(result: dict) -> str:
    space, pspace = result["space"], result.get("print_space", result["space"])
    lines = [f"{result['file']}: xrefs to 0x{result['target']:x} (space {space}, "
             f"arch {result['arch']}); scanned {result['scanned_bytes']} bytes"]
    if pspace == space:
        lines.append(f"site addresses and operands: space {space}")
    else:
        lines.append(f"columns: site in {pspace} | site in {space}; operands: space {space}")
    if result["truncated"]:
        lines.append(f"warning: scan stopped at --max-bytes {result['max_bytes']}; "
                     "absence of matches is not a complete result")
    if not result["matches"]:
        lines.append("no matches")
    lines.extend(result.get("notes", ()))
    for match in result["matches"]:
        lead = ""
        if pspace != space:
            pa = match.get("print_address")
            lead = (f"{pspace} 0x{pa:08x}  " if pa is not None else f"{pspace} unmapped     ") + f"{space} "
        line = (lead + f"0x{match['address']:08x}  {match['kind']:<8} "
                f"{match['mnemonic']} {match['op_str']}").rstrip()
        if "adrp_address" in match:
            line += f"  (adrp at 0x{match['adrp_address']:08x})"
        lines.append(line)
    return "\n".join(lines)


# ---- CLI -------------------------------------------------------------------

def _parse_int(text: str) -> int:
    try:
        return int(text, 0)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not an integer: {text!r}") from exc


def _add_common(sub: argparse.ArgumentParser) -> None:
    sub.add_argument("--base", type=_parse_int,
                     help="load address of a raw blob (offset 0); refused for ELF")
    sub.add_argument("--arch", choices=ARCHES,
                     help="default: from the ELF e_machine, arm64 for raw blobs")
    sub.add_argument("--space", choices=SPACES,
                     help="address space (default: vaddr for ELF, file for raw blobs)")
    sub.add_argument("--vaddr", action="store_true", help="shorthand for --space vaddr")
    sub.add_argument("--json", action="store_true", help="print JSON instead of text")
    sub.add_argument("--cp", action="store_true",
                     help="the CP image: file cpapp-b.bin, --base 0x108000 --arch thumb --space ghidra "
                          "(also when the file is given as 'cp'). Needed for CP addresses such as "
                          "0x1BE59C: without it the file-space decode fails as undecodable (F-178)")


CP_ALIAS = {"base": 0x108000, "arch": "thumb", "space": "ghidra"}


REGION_BLOCK = 1024   # bytes per mode decision
A32_AL_RATIO = 0.5    # measured on cpapp-b.bin: per 1 KiB block the share of words with the A32
                      # "always" condition is below 0.2 in Thumb code and above 0.6 in A32 code


def region_arch(data: bytes, offset: int) -> tuple[str, float]:
    """``arm`` or ``thumb`` for the aligned 1 KiB block holding ``offset`` (A32 words carry
    condition 0xE; Thumb halfwords rarely form such words), with the measured ratio."""
    lo = max(0, (offset // REGION_BLOCK) * REGION_BLOCK)
    block = data[lo:lo + REGION_BLOCK]
    n = len(block) // 4
    if not n:
        return "thumb", 0.0
    words = array("I", block[:n * 4])
    if sys.byteorder != "little":
        words.byteswap()
    ratio = sum(1 for w in words if w >> 28 == 0xE) / n
    return ("arm" if ratio >= A32_AL_RATIO else "thumb"), round(ratio, 2)


def block_coverage(data: bytes, offset: int, arch: str) -> float:
    """Share of the aligned 1 KiB block holding ``offset`` that Capstone decodes in ``arch`` before
    the first undecodable unit of each run (F-165): a data block scores low in both modes."""
    lo = max(0, (offset // REGION_BLOCK) * REGION_BLOCK)
    block = data[lo:lo + REGION_BLOCK]
    if not block:
        return 0.0
    md = _capstone(arch)
    good = sum(insn.size for _a, insn in _iter_insns(md, block, 0, _CS_MODES[arch][2]) if insn is not None)
    return round(good / len(block), 2)


DATA_COVERAGE = 0.6   # below this share of decodable bytes in the picked mode the block reads as data


def apply_cp_alias(args) -> None:
    """F-129: ``cp`` (file) or ``--cp`` fills the CP image and its options that are not given.
    The CP image mixes Thumb (most of it) and A32 regions: ``disasm`` without ``--arch`` picks
    the mode of the block at ``--addr`` (``region_arch``, reported on stderr); ``xrefs`` scans
    Thumb unless ``--arch arm`` is given."""
    if not (args.cp or args.file == "cp"):
        return
    args.file = str(PROJECT_ROOT / amap.resolve("cpapp-b.bin").path)
    args.base = CP_ALIAS["base"] if args.base is None else args.base
    if args.space is None and not args.vaddr:
        args.space = CP_ALIAS["space"]
    if args.arch is None and getattr(args, "command", None) == "disasm":
        offset = args.addr - (args.base if (args.space != "file" or args.vaddr) else 0)
        args.arch, ratio = region_arch(Path(args.file).read_bytes(), offset)
        print(f"note: cp mode {args.arch} at {args.addr:#x} (A32 condition ratio {ratio} in its "
              f"{REGION_BLOCK} B block; --arch overrides)", file=sys.stderr)
        cover = block_coverage(Path(args.file).read_bytes(), offset, args.arch)
        if cover < DATA_COVERAGE:
            print(f"warning: only {cover:.0%} of that block decodes as {args.arch}: it holds data, a literal "
                  f"pool or the other mode; try --arch {'arm' if args.arch == 'thumb' else 'thumb'} or --resync",
                  file=sys.stderr)
    args.arch = args.arch or CP_ALIAS["arch"]
    if getattr(args, "command", None) == "disasm" and not getattr(args, "no_resync", False):
        args.resync = True   # F-186: .data rows instead of a stop; --no-resync restores the stop


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tools.research.a6700_disasm",
        description="Read-only Capstone disassembly and direct-reference scan for a6700 "
                    "binaries. Unmapped addresses exit 2 with the file, address and reason.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    dis = sub.add_parser("disasm", help="disassemble from an address")
    dis.add_argument("file")
    dis.add_argument("--addr", "--start", dest="addr", required=True, type=_parse_int,
                     help="start address in the chosen space")
    dis.add_argument("--count", type=_parse_int,
                     help="maximum instructions (default 16 when --len is absent)")
    dis.add_argument("--len", dest="length", type=_parse_int,
                     help="maximum bytes to decode")
    dis.add_argument("--resync", action="store_true",
                     help="show each undecodable unit as a .data row and go on instead of stopping "
                          "(data blocks, literal pools; one --arch per mode in mixed regions) (F-166)")
    dis.add_argument("--no-resync", action="store_true",
                     help="with --cp: stop at the first undecodable unit (default with --cp is "
                          "--resync, F-186)")
    dis.add_argument("--calls", action="store_true",
                     help="print only call instructions (bl, blx, blr) of the range (F-017)")
    _add_common(dis)

    xr = sub.add_parser("xrefs", help="find BL/B and ADRP+ADD references to a target")
    xr.add_argument("file")
    xr.add_argument("target", type=_parse_int, help="target address in the chosen space")
    xr.add_argument("--max-bytes", type=_parse_int, default=None,
                    help="total executable bytes to scan (default: all with --engine fast, "
                         "8 MiB with --engine capstone)")
    xr.add_argument("--engine", choices=ENGINES, default="fast",
                    help="fast: candidate search confirmed by Capstone; capstone: original "
                         "linear sweep (identical results, much slower)")
    xr.add_argument("--print-space", choices=SPACES,
                    help="also print each site in this space (e.g. ghidra = ELF vaddr + "
                         "0x100000 for appFw.so); default: the search space only")
    _add_common(xr)

    so = sub.add_parser("scan-offset", help="every load/store with a given immediate (struct field "
                                            "offset), with the function name when known (F-158)")
    so.add_argument("file")
    so.add_argument("--imm", required=True, type=_parse_int, help="memory-operand displacement")
    so.add_argument("--no-names", action="store_true",
                    help="skip the function-name lookup (a6700_refs index + ledger)")
    _add_common(so)

    sa = sub.add_parser("strings-at", help="NUL-terminated string (and words) at addresses (F-158)")
    sa.add_argument("file")
    sa.add_argument("addrs", nargs="*", type=_parse_int, help="addresses in the chosen space")
    sa.add_argument("--addr", "--addrs", dest="addr_opt", nargs="+", type=_parse_int, default=[],
                    metavar="ADDR", help="the same addresses as an option (F-164)")
    sa.add_argument("--max-len", type=_parse_int, default=120)
    sa.add_argument("--words", type=_parse_int, default=0, help="also print N 32-bit words")
    _add_common(sa)

    args = parser.parse_args(argv)
    if args.command == "strings-at":
        args.addrs = [*args.addrs, *args.addr_opt]
        if not args.addrs:
            parser.error("strings-at needs at least one address: strings-at FILE ADDR [ADDR ...]")
    if args.command in ("scan-offset", "strings-at"):
        args.addr = 0
    apply_cp_alias(args)
    if args.vaddr and args.space not in (None, "vaddr"):
        parser.error("--vaddr conflicts with --space " + args.space)
    space = "vaddr" if args.vaddr else args.space

    try:
        if args.command == "disasm":
            result = disassemble(args.file, args.addr, space=space, count=args.count,
                                 length=args.length, arch=args.arch, base=args.base, resync=args.resync)
            if args.calls:
                result = calls_only(result)
            text = format_disasm(result)
        elif args.command == "scan-offset":
            result = scan_offset(args.file, args.imm, space=space, arch=args.arch, base=args.base)
            namer = None if args.no_names else _function_namer(args.file, args.base)
            if namer is not None:
                for h in result["hits"]:
                    h["function"] = namer(h["address"])
            text = format_scan_offset(result)
        elif args.command == "strings-at":
            result = strings_at(args.file, args.addrs, space=space, base=args.base,
                                max_len=args.max_len, words=args.words)
            text = format_strings_at(result)
        else:
            result = find_xrefs(args.file, args.target, space=space, arch=args.arch,
                                base=args.base, max_bytes=args.max_bytes,
                                engine=args.engine, print_space=args.print_space)
            if space is None and not result["matches"] and result["space"] == "vaddr" and load_binary(args.file, args.base).elf:
                result["notes"] = [XREFS_SPACE_NOTE.format(target=args.target)]
            text = format_xrefs(result)
    except DisasmError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2) if args.json else text)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
