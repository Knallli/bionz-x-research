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

Limits: ``xrefs`` reports direct B, BL, B.cond, CBZ and TBZ with an immediate target,
and ADRP+ADD pairs (ADD within 8 instructions, unshifted immediate). It does not
follow register-indirect branches, literal loads or stored pointers. It scans only
executable sections, at most ``--max-bytes`` in total; a truncated scan says so and
is not a complete negative result. ``disasm`` never decodes past its region.

Usage, from the repository root:

    python -m tools.research.a6700_disasm disasm <file> --addr 0x402490 --count 8
    python -m tools.research.a6700_disasm disasm <file> --addr 0x402490 --len 64 --json
    python -m tools.research.a6700_disasm disasm <blob> --base 0x108000 --arch thumb \\
        --vaddr --addr 0x108000
    python -m tools.research.a6700_disasm xrefs <file> 0x402500 --max-bytes 8388608
"""
from __future__ import annotations

import argparse
import bisect
import functools
import json
import struct
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Sequence

import capstone
from elftools.common.exceptions import ELFError
from elftools.elf.elffile import ELFFile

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
DEFAULT_MAX_BYTES = 8 * 1024 * 1024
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
            symbols = _elf_symbols(elf, elf_type == "ET_REL", text_index)
            machine = elf["e_machine"]
    except (ELFError, OSError, ValueError, struct.error) as exc:
        raise DisasmError(f"{path}: not a readable ELF file ({exc})") from exc
    for off, _vaddr, filesz in segments:
        if off + filesz > size:
            raise DisasmError(f"{path}: PT_LOAD at file offset 0x{off:x} runs past the file")
    return Binary(
        path=path, size=size, elf=True, elf_type=elf_type, machine=machine,
        segments=segments, exec_ranges=tuple(exec_ranges), text_range=text_range,
        symbols=symbols, symbol_values=tuple(sym.value for sym in symbols),
    )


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
    return imms[-1] if imms else None


def _read(path: Path, offset: int, length: int) -> bytes:
    with path.open("rb") as stream:
        stream.seek(offset)
        return stream.read(length)


def disassemble(path: str | Path, addr: int, *, space: str | None = None,
                count: int | None = None, length: int | None = None,
                arch: str | None = None, base: int | None = None) -> dict:
    """Disassemble from ``addr``; stops at ``count`` instructions or ``length`` bytes."""
    binary = load_binary(path, base)
    arch = _arch_for(binary, arch)
    space = space or _default_space(binary)
    step = _CS_MODES[arch][2]
    if addr % step:
        raise _fail(binary, space, addr, f"not aligned to the {step}-byte {arch} instruction size")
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
    stop = f"read budget exhausted at 0x{addr + budget:x}"
    for insn_addr, insn in _iter_insns(md, data, addr, step):
        if insn is None:
            stop = f"undecodable bytes at 0x{insn_addr:x}"
            break
        if count is not None and len(rows) == count:
            stop = "count reached"
            break
        target = _branch_target(insn)
        symbol = symbol_for(binary, vaddr_of(binary, space, target)) if target is not None else None
        rows.append({
            "address": insn_addr,
            "file_offset": off + (insn_addr - addr),
            "bytes": insn.bytes.hex(" "),
            "mnemonic": insn.mnemonic,
            "op_str": insn.op_str,
            "target": target,
            "symbol": symbol,
        })
    if count is not None and len(rows) == count:
        stop = "count reached"
    if not rows:
        raise _fail(binary, space, addr, f"no instruction decodes ({stop})")
    return {
        "file": str(binary.path),
        "arch": arch,
        "space": space,
        "start": addr,
        "file_offset": off,
        "stop": stop,
        "instructions": rows,
    }


# ---- xrefs -----------------------------------------------------------------

def _scan_ranges(binary: Binary) -> tuple[tuple[int, int], ...]:
    """Executable (file offset, size) ranges; a raw blob has no section table, so all of it."""
    if binary.elf:
        return binary.exec_ranges
    return ((0, binary.size),)


def find_xrefs(path: str | Path, target: int, *, space: str | None = None,
               arch: str | None = None, base: int | None = None,
               max_bytes: int = DEFAULT_MAX_BYTES) -> dict:
    """Find direct branches and ADRP+ADD pairs that reach ``target``."""
    if max_bytes < 1:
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
                if scanned >= max_bytes:
                    truncated = True
                    break
                n = min(hi - pos, max_bytes - scanned)
                block = _read(binary.path, pos, n)
                _scan_block(md, block, region.start + (pos - region.file_start), pos,
                            target, step, matches)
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
    return {
        "file": str(binary.path),
        "arch": arch,
        "space": space,
        "target": target,
        "scanned_bytes": scanned,
        "max_bytes": max_bytes,
        "truncated": truncated,
        "matches": matches,
    }


def _scan_block(md: capstone.Cs, block: bytes, block_addr: int, block_file: int,
                target: int, step: int, matches: list[dict]) -> None:
    pending: dict[int, tuple[int, int]] = {}  # ADRP dest register -> (address, page)
    for insn_addr, insn in _iter_insns(md, block, block_addr, step):
        if insn is None:
            continue
        file_off = block_file + (insn_addr - block_addr)
        if _branch_target(insn) == target:
            matches.append({
                "address": insn_addr,
                "file_offset": file_off,
                "kind": "call" if insn.group(capstone.CS_GRP_CALL) else "branch",
                "mnemonic": insn.mnemonic,
                "op_str": insn.op_str,
            })
        ops = insn.operands
        if (insn.mnemonic == "adrp" and len(ops) == 2
                and ops[0].type == capstone.CS_OP_REG and ops[1].type == capstone.CS_OP_IMM):
            pending[ops[0].reg] = (insn_addr, ops[1].imm)
        elif (insn.mnemonic == "add" and len(ops) == 3
              and ops[1].type == capstone.CS_OP_REG and ops[2].type == capstone.CS_OP_IMM
              and ops[2].shift.type == 0 and ops[1].reg in pending):
            page_addr, page = pending[ops[1].reg]
            if insn_addr - page_addr <= 4 * ADRP_WINDOW and page + ops[2].imm == target:
                matches.append({
                    "address": insn_addr,
                    "file_offset": file_off,
                    "kind": "adrp+add",
                    "mnemonic": insn.mnemonic,
                    "op_str": insn.op_str,
                    "adrp_address": page_addr,
                })


# ---- output ----------------------------------------------------------------

def format_disasm(result: dict) -> str:
    lines = [f"{result['file']}: arch {result['arch']} space {result['space']} "
             f"start 0x{result['start']:x} (file offset 0x{result['file_offset']:x})"]
    for row in result["instructions"]:
        line = (f"0x{row['address']:08x}  off 0x{row['file_offset']:06x}  "
                f"{row['bytes']:<11}  {row['mnemonic']:<7} {row['op_str']}").rstrip()
        if row["symbol"]:
            line += f"  ; <{row['symbol']}>"
        lines.append(line)
    lines.append(f"stop: {result['stop']}")
    return "\n".join(lines)


def format_xrefs(result: dict) -> str:
    lines = [f"{result['file']}: xrefs to 0x{result['target']:x} (space {result['space']}, "
             f"arch {result['arch']}); scanned {result['scanned_bytes']} bytes"]
    if result["truncated"]:
        lines.append(f"warning: scan stopped at --max-bytes {result['max_bytes']}; "
                     "absence of matches is not a complete result")
    if not result["matches"]:
        lines.append("no matches")
    for match in result["matches"]:
        line = (f"0x{match['address']:08x}  {match['kind']:<8} "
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
    _add_common(dis)

    xr = sub.add_parser("xrefs", help="find BL/B and ADRP+ADD references to a target")
    xr.add_argument("file")
    xr.add_argument("target", type=_parse_int, help="target address in the chosen space")
    xr.add_argument("--max-bytes", type=_parse_int, default=DEFAULT_MAX_BYTES,
                    help="total executable bytes to scan (default 8 MiB)")
    _add_common(xr)

    args = parser.parse_args(argv)
    if args.vaddr and args.space not in (None, "vaddr"):
        parser.error("--vaddr conflicts with --space " + args.space)
    space = "vaddr" if args.vaddr else args.space

    try:
        if args.command == "disasm":
            result = disassemble(args.file, args.addr, space=space, count=args.count,
                                 length=args.length, arch=args.arch, base=args.base)
            text = format_disasm(result)
        else:
            result = find_xrefs(args.file, args.target, space=space, arch=args.arch,
                                base=args.base, max_bytes=args.max_bytes)
            text = format_xrefs(result)
    except DisasmError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2) if args.json else text)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
