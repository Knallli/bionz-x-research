#!/usr/bin/env python3
"""Direct call graph sidecars for the A6700 Ghidra strmaps (offline, Capstone; no Ghidra needed).

  python -m tools.research.a6700_calls build --strmap <strmap.sqlite> --binary <image> --arch arm64
  python -m tools.research.a6700_calls summary --strmap <strmap.sqlite>
  python -m tools.research.a6700_calls sample --strmap <strmap.sqlite> --port 8090 --program /appFw.so --n 200

A call graph is a side-car ``<strmap>.calls.sqlite`` next to each ``ghidra__*.sqlite`` strmap. The
strmap itself is never opened for writing and never rewritten; a strmap without a side-car keeps
working for strings and references, and the query tool says ``no call graph in this strmap``.

Method. The image bytes are the ones the strmap was built from: the builder refuses a binary whose
SHA-256 differs from the strmap ``executable_sha256``. Every executable section is decoded with
Capstone (linear sweep, ``detail`` off). A direct ``bl``/``blx`` immediate is a ``call`` edge; an
unconditional ``b`` (or ``b.w``) is a ``branch`` edge. The caller is the nearest preceding function
start in the same section, because the strmap stores function starts only (its ``end`` is NULL).
Indirect transfers (``blr``, ``br``, ``blx reg``, ``bx`` other than ``lr``, ``tbb``/``tbh``) are kept
as sites without a target. ``sample`` compares the call edges with Ghidra's own function bodies
(``disassemble_function``, read-only GET) on a seeded random sample.

Limits (printed with every query): indirect calls and function pointers (vtables, tables, ADRP+ADD or
literal-pool addresses taken as data) are not resolved; a function Ghidra did not start is not a
caller; conditional branches are not edges; the caller of a site after the last function start in a
section is that last function even if the bytes there are data. Zero edges is not proof of no call
(H24). Addresses are the strmap's Ghidra addresses; file offsets come from the ELF section table.
"""
from __future__ import annotations

import argparse
import bisect
import json
import os
import random
import re
import sqlite3
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import capstone
from elftools.elf.elffile import ELFFile

from tools.research import a6700_disasm as dis
from tools.research.a6700_string_index import sha256_file

TOOL_VERSION = "a6700_calls/1"
SIDECAR_SUFFIX = ".calls.sqlite"
NO_GRAPH = "no call graph in this strmap, rebuild or use a6700_disasm xrefs"
LIMITS = ("indirect calls are not resolved; callers are nearest preceding function starts (Ghidra "
          "starts only); conditional branches are not edges; data-ref edges (kind data-ref) are only "
          "ELF dynamic relocations (R_AARCH64_RELATIVE pointers to function starts; ADRP+ADD address "
          "computations are not resolved); zero edges is not proof of no call (H24)")
SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE calls (site_va INTEGER NOT NULL, caller_start INTEGER, callee_va INTEGER NOT NULL,
                    callee_is_start INTEGER NOT NULL, kind TEXT NOT NULL, mnemonic TEXT NOT NULL,
                    PRIMARY KEY (site_va, callee_va, kind));
CREATE INDEX calls_callee ON calls(callee_va);
CREATE INDEX calls_caller ON calls(caller_start);
CREATE TABLE indirect_sites (site_va INTEGER PRIMARY KEY, caller_start INTEGER, mnemonic TEXT NOT NULL,
                             op_str TEXT NOT NULL);
CREATE INDEX indirect_caller ON indirect_sites(caller_start);
CREATE TABLE relocs (slot_va INTEGER PRIMARY KEY, reloc TEXT NOT NULL, symbol TEXT, addend INTEGER NOT NULL,
                     target_va INTEGER, section TEXT NOT NULL);
CREATE TABLE vtables (address_point INTEGER PRIMARY KEY, typeinfo_va INTEGER NOT NULL,
                      class_name TEXT NOT NULL, entries INTEGER NOT NULL);
"""
ARCHES = ("arm64", "arm", "thumb")
GHIDRA_GET_PATHS = frozenset({"/disassemble_function"})
HOST = "127.0.0.1"
_IMM = re.compile(r"^#0x([0-9a-fA-F]+)$")
_ARM_CALL = re.compile(r"^(bl|blx)(eq|ne|cs|hs|cc|lo|mi|pl|vs|vc|hi|ls|ge|lt|gt|le|al)?$")
_GHIDRA_EDGE = re.compile(r"^(bl|blx|b|b\.w)\s+0x([0-9a-fA-F]+)\b")


class CallsError(RuntimeError):
    """A side-car cannot be built or read; the message names the file and the reason."""


# ---- side-car paths and strmap reads ---------------------------------------

def sidecar_path(strmap: Path) -> Path:
    name = strmap.name
    if not name.endswith(".sqlite") or name.endswith(SIDECAR_SUFFIX):
        raise CallsError(f"{strmap.name}: not a strmap file name")
    return strmap.with_name(name[:-len(".sqlite")] + SIDECAR_SUFFIX)


def _open_ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def strmap_meta(strmap: Path) -> dict:
    conn = _open_ro(strmap)
    try:
        return dict(conn.execute("SELECT key, value FROM meta"))
    finally:
        conn.close()


def strmap_functions(strmap: Path) -> list[tuple[int, str, int, int]]:
    """(start, name, is_external, is_thunk) rows in address order."""
    conn = _open_ro(strmap)
    try:
        return list(conn.execute("SELECT start, name, is_external, is_thunk FROM functions ORDER BY start"))
    finally:
        conn.close()


# ---- image ranges ----------------------------------------------------------

def exec_ranges(binary: Path, meta: dict) -> list[tuple[int, int, int, str]]:
    """(file offset, strmap address, size, section name) of every executable byte range.

    A raw blob is one range at the strmap image base. An ELF maps sections at their virtual address
    plus ``image_base - lowest PT_LOAD vaddr``, the same bias the strmap's Ghidra program uses.
    """
    image_base = int(meta["image_base"], 16)
    with binary.open("rb") as stream:
        magic = stream.read(4)
        if magic != dis.ELF_MAGIC:
            return [(0, image_base, binary.stat().st_size, "raw")]
        stream.seek(0)
        elf = ELFFile(stream)
        loads = [seg["p_vaddr"] for seg in elf.iter_segments() if seg["p_type"] == "PT_LOAD"]
        if not loads:
            raise CallsError(f"{binary.name}: ELF has no PT_LOAD segment")
        bias = image_base - min(loads)
        out = []
        for sec in elf.iter_sections():
            if sec["sh_flags"] & dis.SHF_EXECINSTR and sec["sh_type"] != "SHT_NOBITS" and sec["sh_size"]:
                out.append((sec["sh_offset"], sec["sh_addr"] + bias, sec["sh_size"], sec.name))
        return out


# ---- classification --------------------------------------------------------

def _imm(op: str) -> int | None:
    match = _IMM.match(op.strip())
    return int(match.group(1), 16) if match else None


def classify(arch: str, mnemonic: str, op_str: str) -> tuple[str, int | None] | None:
    """('call'|'branch'|'indirect-call'|'indirect-jump', direct target or None), or None."""
    op = op_str.strip()
    if arch == "arm64":
        if mnemonic == "bl":
            return ("call", _imm(op))
        if mnemonic == "b":
            return ("branch", _imm(op))
        if mnemonic == "blr":
            return ("indirect-call", None)
        if mnemonic == "br":
            return ("indirect-jump", None)
        return None
    if arch == "thumb":
        if mnemonic == "bl" or (mnemonic == "blx" and _imm(op) is not None):
            return ("call", _imm(op))
        if mnemonic == "blx":
            return ("indirect-call", None)
        if mnemonic in ("b", "b.w"):
            return ("branch", _imm(op))
        if mnemonic == "bx" and op != "lr":
            return ("indirect-jump", None)
        if mnemonic in ("tbb", "tbh"):
            return ("indirect-jump", None)
        return None
    # arm (A32): conditional BL/BLX are calls; only unconditional B is a branch edge
    if _ARM_CALL.match(mnemonic):
        return ("call", _imm(op)) if _imm(op) is not None else ("indirect-call", None)
    if mnemonic == "b":
        return ("branch", _imm(op))
    if mnemonic == "bx" and op != "lr":
        return ("indirect-jump", None)
    return None


def _caller(addr: int, starts: list[int], section_lo: int) -> int | None:
    index = bisect.bisect_right(starts, addr) - 1
    if index >= 0 and starts[index] >= section_lo:
        return starts[index]
    return None


# ---- scanning --------------------------------------------------------------

def scan(binary: Path, ranges: list[tuple[int, int, int, str]], arch: str,
         starts: list[int]) -> tuple[list[tuple], list[tuple], dict]:
    """Decode every range; return (call rows, indirect rows, counters)."""
    cs_arch, mode, step = dis._CS_MODES[arch]
    md = capstone.Cs(cs_arch, mode)
    start_set = set(starts)
    calls: list[tuple] = []
    indirect: list[tuple] = []
    counts = {"bytes": 0, "instructions": 0, "undecoded_steps": 0, "calls": 0, "branches": 0,
              "indirect_sites": 0, "calls_to_function_starts": 0, "unattributed": 0}
    with binary.open("rb") as stream:
        for file_off, base, size, _name in ranges:
            stream.seek(file_off)
            data = stream.read(size)
            counts["bytes"] += len(data)
            for addr, insn in dis._iter_insns(md, data, base, step):
                if insn is None:
                    counts["undecoded_steps"] += 1
                    continue
                counts["instructions"] += 1
                hit = classify(arch, insn.mnemonic, insn.op_str)
                if hit is None:
                    continue
                kind, target = hit
                caller = _caller(addr, starts, base)
                if caller is None:
                    counts["unattributed"] += 1
                if target is None:
                    indirect.append((addr, caller, insn.mnemonic, insn.op_str.strip()))
                    counts["indirect_sites"] += 1
                    continue
                calls.append((addr, caller, target, int(target in start_set), kind, insn.mnemonic))
                if kind == "call":
                    counts["calls"] += 1
                    counts["calls_to_function_starts"] += int(target in start_set)
                else:
                    counts["branches"] += 1
    return calls, indirect, counts


# ---- build -----------------------------------------------------------------

def build(strmap: Path, binary: Path, arch: str, *, replace: bool = False) -> dict:
    """Write the side-car next to ``strmap``. The strmap itself is only read."""
    if arch not in ARCHES:
        raise CallsError(f"--arch must be one of {', '.join(ARCHES)}; there is no default")
    if not strmap.is_file():
        raise CallsError(f"{strmap}: no such strmap")
    if not binary.is_file():
        raise CallsError(f"{binary}: no such image")
    meta = strmap_meta(strmap)
    if meta.get("tool") != "a6700_string_index" or not meta.get("program_path"):
        raise CallsError(f"{strmap.name}: not a Ghidra strmap with program identity")
    digest = sha256_file(binary)
    if digest != meta.get("executable_sha256"):
        raise CallsError(f"{binary}: SHA-256 {digest} differs from the strmap "
                         f"executable_sha256 {meta.get('executable_sha256')}; refusing the image")
    out = sidecar_path(strmap)
    if out.exists() and not replace:
        raise CallsError(f"refusing to overwrite existing side-car {out} (pass --replace; it is derived "
                         "data, the strmap is never touched)")
    functions = strmap_functions(strmap)
    starts = sorted({row[0] for row in functions})
    ranges = exec_ranges(binary, meta)
    began = time.monotonic()
    calls, indirect, counts = scan(binary, ranges, arch, starts)
    relocs, data_edges, vtables, reloc_counts = [], [], [], {}
    with binary.open("rb") as stream:
        is_elf = stream.read(4) == dis.ELF_MAGIC
    if is_elf:
        relocs, data_edges, vtables, reloc_counts = scan_relocs(
            binary, ranges, int(meta["image_base"], 16), starts)
        calls = calls + data_edges
    elapsed = time.monotonic() - began
    info = {
        "tool": "a6700_calls", "tool_version": TOOL_VERSION,
        "built_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "strmap_file": strmap.name, "strmap_built_utc": meta.get("built_utc", ""),
        "program": f"{meta.get('project')}:{meta.get('program_path')}",
        "language": meta.get("language", ""), "image_base": meta.get("image_base", ""),
        "executable_sha256": digest, "method_source": "capstone-linear-sweep", "arch": arch,
        "function_starts": str(len(starts)),
        "ranges": json.dumps([{"section": n, "file_offset": f, "address": a, "size": s}
                              for f, a, s, n in ranges]),
        "counts": json.dumps(counts), "elapsed_seconds": f"{elapsed:.1f}",
        "method": "Capstone linear sweep of executable ranges; caller = nearest preceding "
                  "function start in the same range; direct bl/blx imm = call, b/b.w = branch",
        "reloc_method": RELOC_METHOD if is_elf else "none (not an ELF image; no relocation table)",
        "reloc_counts": json.dumps(reloc_counts), "limits": LIMITS,
    }
    _write_sidecar(out, info, calls, indirect, relocs=relocs, vtables=vtables)
    return {"sidecar": str(out), "counts": counts, "reloc_counts": reloc_counts,
            "elapsed_seconds": round(elapsed, 1), "program": info["program"], "arch": arch}


def _write_sidecar(out: Path, info: dict, calls: list[tuple], indirect: list[tuple], *,
                   relocs: list[tuple] = (), vtables: list[tuple] = ()) -> None:
    tmp = out.with_suffix(".sqlite.tmp")
    if tmp.exists():
        tmp.unlink()
    connection = sqlite3.connect(tmp)
    try:
        connection.executescript(SCHEMA)
        connection.executemany("INSERT INTO meta VALUES (?, ?)", sorted(info.items()))
        connection.executemany("INSERT INTO calls VALUES (?, ?, ?, ?, ?, ?)", sorted(
            calls, key=lambda r: (r[0], r[2], r[4])))
        connection.executemany("INSERT INTO indirect_sites VALUES (?, ?, ?, ?)", sorted(indirect))
        connection.executemany("INSERT INTO relocs VALUES (?, ?, ?, ?, ?, ?)", sorted(relocs))
        connection.executemany("INSERT INTO vtables VALUES (?, ?, ?, ?)", sorted(vtables))
        connection.commit()
    finally:
        connection.close()
    os.replace(tmp, out)


# ---- relocations and pointer tables (ELF, offline) ---------------------------

R_AARCH64_ABS64 = 257
R_AARCH64_RELATIVE = 1027
RELOC_NAMES = {R_AARCH64_ABS64: "R_AARCH64_ABS64", R_AARCH64_RELATIVE: "R_AARCH64_RELATIVE"}
RELOC_METHOD = ("every .rela.dyn entry; R_AARCH64_RELATIVE target = addend + bias; R_AARCH64_ABS64 target "
                "from .dynsym (only when defined; imports keep their symbol name); a data-ref edge is a "
                "slot whose target is a function start; a vtable is a run of slots after a pointer to an "
                "Itanium typeinfo struct (its vptr is an ABS64 to _ZTVN10__cxxabiv1*, its name slot is a "
                "pointer to a printable string), the address point is the slot after that typeinfo pointer "
                "and the run ends at a data pointer, a typeinfo vptr or a gap")
VTABLE_VPTR_PREFIX = "_ZTVN10__cxxabiv1"
MAX_VTABLE_ENTRIES = 512
MAX_RUN = 64
DATA_REF_KIND = "data-ref"


def scan_relocs(binary: Path, ranges: list[tuple[int, int, int, str]], image_base: int,
                starts: list[int]) -> tuple[list[tuple], list[tuple], list[tuple], dict]:
    """Dynamic relocations as pointer slots, and the vtables recovered from them (strmap addresses).

    Returns (relocs rows, data-ref rows for the calls table, vtable rows, counters). The rows are
    keyed by the strmap address (ELF address plus the strmap bias). Reads only .rela.dyn, .dynsym,
    the section table and the string bytes of typeinfo names; no instruction is decoded.
    """
    start_set = set(starts)
    exec_bounds = sorted((base, base + size) for _f, base, size, _n in ranges)
    exec_lo = [lo for lo, _hi in exec_bounds]

    def in_exec(addr: int) -> bool:
        index = bisect.bisect_right(exec_lo, addr) - 1
        return index >= 0 and addr < exec_bounds[index][1]

    counts = {"entries": 0, "relative": 0, "abs64_defined": 0, "abs64_import": 0, "abs64_no_symbol": 0,
              "other": 0, "data_ref_edges": 0, "typeinfo": 0, "vtables": 0, "vtable_entries": 0}
    with binary.open("rb") as stream:
        elf = ELFFile(stream)
        bias = _bias(elf, image_base)
        rela = elf.get_section_by_name(".rela.dyn")
        dynsym = elf.get_section_by_name(".dynsym")
        if rela is None or dynsym is None:
            raise CallsError(f"{binary.name}: no .rela.dyn or .dynsym section (not a dynamic object)")
        sections = sorted((s.header.sh_addr, s.header.sh_addr + s.header.sh_size, s.header.sh_offset, s.name)
                          for s in elf.iter_sections()
                          if s.header.sh_addr and s.header.sh_size and s.header.sh_type != "SHT_NOBITS")
        sec_lo = [row[0] for row in sections]

        def section_of(va: int) -> tuple[int, str] | None:
            index = bisect.bisect_right(sec_lo, va) - 1
            if index < 0 or va >= sections[index][1]:
                return None
            lo, _hi, offset, name = sections[index]
            return offset + va - lo, name

        def cstring(va: int) -> str | None:
            found = section_of(va)
            if found is None:
                return None
            stream.seek(found[0])
            text = stream.read(256).split(b"\0", 1)[0]
            if not text or any(not 0x21 <= byte <= 0x7E for byte in text):
                return None
            return text.decode("ascii")

        raw = rela.data()
        rel_target: dict[int, int] = {}   # strmap slot -> strmap target (RELATIVE or defined ABS64)
        abs_symbol: dict[int, str] = {}   # strmap slot -> symbol name (ABS64)
        relocs: list[tuple] = []
        data_edges: list[tuple] = []
        for offset in range(0, len(raw) - 23, 24):
            r_offset, r_info, addend = struct.unpack_from("<QQq", raw, offset)
            kind = r_info & 0xFFFFFFFF
            counts["entries"] += 1
            slot = r_offset + bias
            where = section_of(r_offset)
            section = where[1] if where else "?"
            symbol: str | None = None
            if kind == R_AARCH64_RELATIVE:
                counts["relative"] += 1
                target: int | None = addend + bias
            elif kind == R_AARCH64_ABS64:
                sym_index = r_info >> 32
                sym = dynsym.get_symbol(sym_index)
                if sym_index == 0:
                    counts["abs64_no_symbol"] += 1
                    target = addend + bias
                elif sym["st_shndx"] == "SHN_UNDEF":
                    counts["abs64_import"] += 1
                    target = None
                    symbol = sym.name
                else:
                    counts["abs64_defined"] += 1
                    target = sym["st_value"] + addend + bias
                    symbol = sym.name
                if symbol is not None:
                    abs_symbol[slot] = symbol
            else:
                counts["other"] += 1
                continue
            reloc = RELOC_NAMES[kind]
            relocs.append((slot, reloc, symbol, addend, target, section))
            if target is not None:
                rel_target[slot] = target
                if target in start_set:
                    data_edges.append((slot, None, target, 1, DATA_REF_KIND, reloc))
        counts["data_ref_edges"] = len(data_edges)

        # Itanium typeinfo structs of abi class types: [vptr -> _ZTVN10__cxxabiv1..+16, name, base...].
        names: dict[int, str] = {}
        for slot, symbol in abs_symbol.items():
            if symbol.startswith(VTABLE_VPTR_PREFIX) and slot + 8 in rel_target:
                name = cstring(rel_target[slot + 8] - bias)
                if name:
                    names[slot] = name
        counts["typeinfo"] = len(names)
        vtables: list[tuple] = []
        for slot, target in rel_target.items():
            if target not in names:
                continue
            point = slot + 8   # vtable address point: [offset-to-top (no relocation)][typeinfo][entries...]
            if point - 16 in rel_target or point - 16 in abs_symbol:
                continue
            entries = 0
            while entries < MAX_VTABLE_ENTRIES:
                addr = point + 8 * entries
                if addr in rel_target and in_exec(rel_target[addr]):
                    entries += 1
                elif addr in abs_symbol and not abs_symbol[addr].startswith(VTABLE_VPTR_PREFIX):
                    entries += 1
                else:
                    break
            if entries:
                vtables.append((point, target, names[target], entries))
                counts["vtable_entries"] += entries
        counts["vtables"] = len(vtables)
    return relocs, data_edges, vtables, counts


def _bias(elf: ELFFile, image_base: int) -> int:
    loads = [seg["p_vaddr"] for seg in elf.iter_segments() if seg["p_type"] == "PT_LOAD"]
    if not loads:
        raise CallsError("ELF has no PT_LOAD segment")
    return image_base - min(loads)


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                        (name,)).fetchone() is not None


def pointer_table(conn: sqlite3.Connection, slot: int) -> dict | None:
    """The pointer table holding ``slot``: a recovered vtable, else the run of relocated slots around it.

    Returns None for a side-car without relocation tables (a Ghidra-built CP side-car).
    """
    if not _table_exists(conn, "relocs"):
        return None
    row = None
    if _table_exists(conn, "vtables"):
        row = conn.execute("SELECT address_point, typeinfo_va, class_name, entries FROM vtables "
                           "WHERE address_point <= ? AND ? < address_point + 8 * entries "
                           "ORDER BY address_point DESC LIMIT 1", (slot, slot)).fetchone()

    def has_reloc(addr: int) -> bool:
        return conn.execute("SELECT 1 FROM relocs WHERE slot_va = ?", (addr,)).fetchone() is not None

    if row:
        base, typeinfo, class_name, entries = row
        kind = "vtable"
    else:
        base, typeinfo, class_name, kind = slot, None, None, "pointer run"
        steps = 0
        while steps < MAX_RUN and has_reloc(base - 8):
            base -= 8
            steps += 1
        last = slot
        steps = 0
        while steps < MAX_RUN and has_reloc(last + 8):
            last += 8
            steps += 1
        entries = (last - base) // 8 + 1
    members = conn.execute("SELECT slot_va, reloc, symbol, target_va FROM relocs "
                           "WHERE slot_va BETWEEN ? AND ? ORDER BY slot_va",
                           (base, base + 8 * (entries - 1))).fetchall()
    return {"kind": kind, "base": base, "entries": entries, "index": (slot - base) // 8,
            "typeinfo": typeinfo, "class_name": class_name,
            "members": [{"index": (addr - base) // 8, "slot": addr, "reloc": reloc, "symbol": symbol,
                         "target": target} for addr, reloc, symbol, target in members]}


# ---- build from Ghidra references (read-only) -------------------------------

_REF_KIND = (("COMPUTED", "computed"), ("CALL", "call"), ("JUMP", "branch"))  # COMPUTED first: COMPUTED_JUMP


def ref_kind(ref_type: str) -> str:
    """Strmap-independent kind of a Ghidra reference type; anything else is a data reference."""
    for needle, kind in _REF_KIND:
        if needle in ref_type:
            return kind
    return "data"


def build_ghidra(strmap: Path, port: int, program: str, *, replace: bool = False) -> dict:
    """Side-car from Ghidra ``get_xrefs_to`` on every function start (read-only GET, batched).

    Used for images that mix ARM and Thumb functions (the CP image): a linear sweep needs one mode,
    while Ghidra knows the mode of each function. Only edges whose target is a function start are
    recorded; branches into the middle of a function are not. Indirect sites are not enumerated.
    """
    # Imported here so the Capstone path has no dependency on the Ghidra builder's client.
    from tools.research import a6700_string_index as si

    meta = strmap_meta(strmap)
    if meta.get("tool") != "a6700_string_index" or not meta.get("program_path"):
        raise CallsError(f"{strmap.name}: not a Ghidra strmap with program identity")
    if meta.get("program_path") != program:
        raise CallsError(f"--program {program} does not match the strmap program {meta.get('program_path')}")
    if si.SERVER_PROJECTS.get(port) != meta.get("project"):
        raise CallsError(f"port {port} serves {si.SERVER_PROJECTS.get(port)}, strmap project is "
                         f"{meta.get('project')}")
    out = sidecar_path(strmap)
    if out.exists() and not replace:
        raise CallsError(f"refusing to overwrite existing side-car {out} (pass --replace)")
    client = si.Client(port)
    try:
        entry = si._open_entry(client, program)
        if entry is None:
            raise CallsError(f"{program} is not open on port {port}; open it first (the builder never opens programs)")
        if entry.get("image_base") != meta.get("image_base") or entry.get("language") != meta.get("language"):
            raise CallsError(f"open program identity differs from the strmap (image_base "
                             f"{entry.get('image_base')} vs {meta.get('image_base')}, language "
                             f"{entry.get('language')} vs {meta.get('language')})")
        token_before = si._token(client, program)
        functions = strmap_functions(strmap)
        starts = sorted({row[0] for row in functions})
        names: dict[str, int] = {}
        ambiguous: set[str] = set()
        for start, name, _ext, _thunk in functions:
            if name in names:
                ambiguous.add(name)
            names[name] = start
        for name in ambiguous:
            names.pop(name, None)
        began = time.monotonic()
        by_start: dict[int, list] = {}
        for index in range(0, len(starts), si.XREF_BATCH):
            chunk = starts[index:index + si.XREF_BATCH]
            refs = si._refs_for_batch(client, program, [f"{s:08x}" for s in chunk], si.XREF_LIMIT)
            for start in chunk:
                by_start[start] = refs.get(f"{start:08x}", [])
        token_after = si._token(client, program)
        elapsed = time.monotonic() - began
    except si.StrmapError as error:
        raise CallsError(str(error)) from error
    if token_before.get("unsaved_changes") != token_after.get("unsaved_changes") or \
            token_before.get("token") != token_after.get("token"):
        raise CallsError("program changed during the read (change token moved); rebuild the side-car")

    calls: dict[tuple, tuple] = {}
    counts = {"references": 0, "edges": 0, "unattributed": 0, "by_kind": {}}
    for target, refs in by_start.items():
        for ref in refs:
            site = si._parse_va(str(ref.get("from_address", "")))
            if site is None:
                continue
            counts["references"] += 1
            kind = ref_kind(str(ref.get("type", "")))
            caller = names.get(str(ref.get("from_function", "")))
            if caller is None:
                counts["unattributed"] += 1
            key = (site, target, kind)
            if key not in calls:
                calls[key] = (site, caller, target, 1, kind, str(ref.get("type", "")))
                counts["by_kind"][kind] = counts["by_kind"].get(kind, 0) + 1
    counts["edges"] = len(calls)
    info = {
        "tool": "a6700_calls", "tool_version": TOOL_VERSION,
        "built_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "strmap_file": strmap.name, "strmap_built_utc": meta.get("built_utc", ""),
        "program": f"{meta.get('project')}:{meta.get('program_path')}",
        "language": meta.get("language", ""), "image_base": meta.get("image_base", ""),
        "executable_sha256": meta.get("executable_sha256", ""), "method_source": "ghidra-xrefs",
        "arch": meta.get("language", ""), "function_starts": str(len(starts)),
        "ghidra_port": str(port), "token_before": json.dumps(token_before, sort_keys=True),
        "token_after": json.dumps(token_after, sort_keys=True),
        "counts": json.dumps(counts, sort_keys=True), "elapsed_seconds": f"{elapsed:.1f}",
        "method": "Ghidra get_xrefs_to batched over every function start (read-only GET); caller = "
                  "Ghidra from_function name resolved through the strmap (unique names only); "
                  "kind = call/branch/computed from the reference type, else data",
        "limits": "only edges whose target is a function start; branches into function bodies and "
                  "indirect sites are not enumerated; caller NULL when from_function is ambiguous; "
                  "zero edges is not proof of no call (H24)",
    }
    _write_sidecar(out, info, list(calls.values()), [])
    return {"sidecar": str(out), "counts": counts, "elapsed_seconds": round(elapsed, 1),
            "program": info["program"], "method": "ghidra-xrefs"}


# ---- query -----------------------------------------------------------------

def open_calls(strmap: Path) -> sqlite3.Connection | None:
    """Read-only side-car handle, or None when the strmap has no call graph (or it is stale)."""
    path = sidecar_path(strmap)
    if not path.is_file():
        return None
    return _open_ro(path)


def stale_reason(strmap: Path, conn: sqlite3.Connection) -> str | None:
    """Why the side-car does not belong to this strmap build, or None when it does."""
    side = dict(conn.execute("SELECT key, value FROM meta"))
    meta = strmap_meta(strmap)
    if side.get("strmap_built_utc") != meta.get("built_utc"):
        return (f"side-car was built from a different build of {strmap.name} "
                f"({side.get('strmap_built_utc')} != {meta.get('built_utc')})")
    return None


def callers_or_callees(conn: sqlite3.Connection, start: int, direction: str, depth: int,
                       limit: int) -> tuple[list[dict], bool]:
    """Breadth-first walk. Returns (edges with depth, truncated). Each edge is one call site."""
    seen = {start}
    frontier = [start]
    edges: list[dict] = []
    query = ("SELECT site_va, caller_start, callee_va, kind, mnemonic, callee_is_start FROM calls "
             f"WHERE {'callee_va' if direction == 'callers' else 'caller_start'} = ? ORDER BY site_va")
    for level in range(1, depth + 1):
        nxt: list[int] = []
        for node in frontier:
            for site, caller, callee, kind, mnemonic, is_start in conn.execute(query, (node,)).fetchall():
                if len(edges) >= limit:
                    return edges, True
                edges.append({"depth": level, "site": site, "caller": caller, "callee": callee,
                              "kind": kind, "mnemonic": mnemonic, "callee_is_start": bool(is_start)})
                # Only a named neighbour (a function start) is expanded at the next level.
                neighbour = caller if direction == "callers" else callee
                if neighbour is not None and neighbour not in seen:
                    seen.add(neighbour)
                    nxt.append(neighbour)
        frontier = nxt
        if not frontier:
            break
    return edges, False


def indirect_count(conn: sqlite3.Connection, start: int | None = None) -> int:
    if start is None:
        return int(conn.execute("SELECT count(*) FROM indirect_sites").fetchone()[0])
    return int(conn.execute("SELECT count(*) FROM indirect_sites WHERE caller_start = ?",
                            (start,)).fetchone()[0])


def side_summary(conn: sqlite3.Connection) -> dict:
    meta = dict(conn.execute("SELECT key, value FROM meta"))
    out = {"meta": meta,
           "calls": int(conn.execute("SELECT count(*) FROM calls").fetchone()[0]),
           "data_ref_edges": int(conn.execute("SELECT count(*) FROM calls WHERE kind = ?",
                                              (DATA_REF_KIND,)).fetchone()[0]),
           "indirect_sites": indirect_count(conn)}
    if _table_exists(conn, "relocs"):
        out["relocs"] = int(conn.execute("SELECT count(*) FROM relocs").fetchone()[0])
    if _table_exists(conn, "vtables"):
        out["vtables"] = int(conn.execute("SELECT count(*) FROM vtables").fetchone()[0])
    return out


# ---- Ghidra cross-check (read-only GET) -------------------------------------

def _ghidra_get(port: int, path: str, **params) -> dict:
    if path not in GHIDRA_GET_PATHS:
        raise CallsError(f"refusing GET {path}: not on the read allowlist")
    query = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    url = f"http://{HOST}:{port}{path}?{query}"
    try:
        with urllib.request.urlopen(url, timeout=120) as reply:
            payload = json.loads(reply.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as error:
        raise CallsError(f"Ghidra GET {path} on port {port} failed: {error}") from error
    if payload.get("error"):
        raise CallsError(f"Ghidra {path}: {payload['error']}")
    return payload


def ghidra_edges(port: int, program: str, start: int) -> set[tuple[int, int, str]]:
    body = _ghidra_get(port, "/disassemble_function", program=program, address=f"{start:08x}")
    edges: set[tuple[int, int, str]] = set()
    for insn in body.get("instructions", []):
        match = _GHIDRA_EDGE.match(str(insn.get("instruction", "")))
        if match:
            site = int(insn["address"], 16)
            kind = "call" if match.group(1) in ("bl", "blx") else "branch"
            edges.add((site, int(match.group(2), 16), kind))
    return edges


def sample_check(strmap: Path, port: int, program: str, n: int, seed: int) -> dict:
    conn = open_calls(strmap)
    if conn is None:
        raise CallsError(NO_GRAPH)
    try:
        functions = [r for r in strmap_functions(strmap) if not r[2] and not r[3]]
        rng = random.Random(seed)
        picked = rng.sample(functions, min(n, len(functions)))
        start_list = sorted(r[0] for r in functions)
        start_set = set(start_list)
        exact = exact_to_starts = agree_calls = missing_to_starts = missing_other = extra = 0
        beyond_next_start = 0
        mismatches: list[dict] = []
        for start, name, _ext, _thunk in picked:
            index = bisect.bisect_right(start_list, start)
            next_start = start_list[index] if index < len(start_list) else float("inf")
            body = {e for e in ghidra_edges(port, program, start) if e[2] == "call"}
            # Same attribution as the side-car: a site belongs to the nearest preceding start, so a
            # Ghidra body that runs past the next start (data, or a body Ghidra extended) is counted.
            ghidra = {e for e in body if e[0] < next_start}
            beyond_next_start += len(body) - len(ghidra)
            side = {(site, target, "call") for site, target in conn.execute(
                "SELECT site_va, callee_va FROM calls WHERE caller_start = ? AND kind = 'call'",
                (start,)).fetchall()}
            # The side-car records only calls whose target is a function start; compare on that set.
            ghidra_to_starts = {e for e in ghidra if e[1] in start_set}
            if ghidra_to_starts == side:
                exact += 1
            if ghidra == side:
                exact_to_starts += 1
            agree_calls += len(ghidra_to_starts & side)
            missing_to_starts += len(ghidra_to_starts - side)
            missing_other += len(ghidra - ghidra_to_starts)
            extra += len(side - ghidra_to_starts)
            if ghidra_to_starts != side and len(mismatches) < 10:
                mismatches.append({"start": f"0x{start:x}", "name": name,
                                   "ghidra_only": sorted(f"0x{s:x}->0x{t:x}" for s, t, _ in ghidra_to_starts - side)[:5],
                                   "side_only": sorted(f"0x{s:x}->0x{t:x}" for s, t, _ in side - ghidra_to_starts)[:5]})
        return {"sampled": len(picked), "seed": seed,
                "functions_exact_on_function_start_calls": exact,
                "functions_exact_on_all_bl_calls": exact_to_starts,
                "agreeing_call_sites_to_starts": agree_calls,
                "ghidra_only_call_sites_to_starts": missing_to_starts,
                "side_only_call_sites": extra,
                "ghidra_calls_to_non_starts_not_in_side_car": missing_other,
                "ghidra_call_sites_past_next_start_excluded": beyond_next_start,
                "mismatches": mismatches}
    finally:
        conn.close()


# ---- CLI -------------------------------------------------------------------

def data_sample_check(strmap: Path, port: int, program: str, n: int, seed: int,
                      extra: list[int] = ()) -> dict:
    """Compare data-ref slots with Ghidra DATA references to a sample of function starts (read-only GET).

    The sample is ``n`` seeded starts plus ``extra`` (always checked). A slot counts as agreeing when
    Ghidra reports a DATA reference from the same address to the same start.
    """
    from tools.research import a6700_string_index as si  # lazy: only the Ghidra check needs the client

    conn = open_calls(strmap)
    if conn is None:
        raise CallsError(NO_GRAPH)
    if not _table_exists(conn, "relocs"):
        raise CallsError("side-car has no relocation table; rebuild with build (ELF)")
    client = None
    try:
        functions = [r[0] for r in strmap_functions(strmap) if not r[2] and not r[3]]
        picked = set(random.Random(seed).sample(functions, min(n, len(functions)))) | set(extra)
        if si.SERVER_PROJECTS.get(port) != strmap_meta(strmap).get("project"):
            raise CallsError(f"port {port} does not serve this strmap's project")
        ordered = sorted(picked)
        offline: dict[int, set[int]] = {start: set() for start in ordered}
        for start in ordered:
            for (slot,) in conn.execute("SELECT site_va FROM calls WHERE callee_va = ? AND kind = ?",
                                        (start, DATA_REF_KIND)):
                offline[start].add(slot)
        client = si.Client(port)
        reply = client.get("/get_xrefs_to", program=program,
                           addresses=",".join(f"0x{start:x}" for start in ordered), limit=200)
        by_address = reply.get("references_by_address")
        if not isinstance(by_address, dict):
            raise CallsError("get_xrefs_to batch reply has no references_by_address")
        agree = disagree = ghidra_only = offline_only = 0
        mismatches: list[dict] = []
        for start in ordered:
            refs = by_address.get(f"0x{start:x}")
            if refs is None:
                raise CallsError(f"get_xrefs_to reply has no entry for 0x{start:x}")
            ghidra = {int(ref["from_address"], 16) for ref in refs if ref.get("type") == "DATA"}
            if ghidra == offline[start]:
                agree += 1
                continue
            disagree += 1
            ghidra_only += len(ghidra - offline[start])
            offline_only += len(offline[start] - ghidra)
            if len(mismatches) < 10:
                mismatches.append({"start": start, "ghidra": sorted(ghidra), "offline": sorted(offline[start])})
        return {"program": program, "sample": len(ordered), "seed": seed, "extra": list(extra),
                "agree": agree, "disagree": disagree, "ghidra_only_slots": ghidra_only,
                "offline_only_slots": offline_only, "mismatches": mismatches,
                "offline_slots_checked": sum(len(v) for v in offline.values())}
    finally:
        conn.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.research.a6700_calls",
                                     description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="write <strmap>.calls.sqlite from the image bytes (offline)")
    b.add_argument("--strmap", type=Path, required=True)
    b.add_argument("--binary", type=Path, required=True)
    b.add_argument("--arch", choices=ARCHES, required=True)
    b.add_argument("--replace", action="store_true", help="replace an existing side-car (never the strmap)")
    g = sub.add_parser("build-ghidra", help="side-car from read-only Ghidra xrefs on each function start")
    g.add_argument("--strmap", type=Path, required=True)
    g.add_argument("--port", type=int, required=True)
    g.add_argument("--program", required=True)
    g.add_argument("--replace", action="store_true")
    s = sub.add_parser("summary", help="side-car counts and method (read-only)")
    s.add_argument("--strmap", type=Path, required=True)
    k = sub.add_parser("sample", help="compare side-car call edges with Ghidra bodies on a random sample")
    k.add_argument("--strmap", type=Path, required=True)
    k.add_argument("--port", type=int, required=True)
    k.add_argument("--program", required=True)
    k.add_argument("--n", type=int, default=200)
    k.add_argument("--seed", type=int, default=1)
    d = sub.add_parser("sample-data", help="compare data-ref slots with Ghidra DATA xrefs (read-only GET)")
    d.add_argument("--strmap", type=Path, required=True)
    d.add_argument("--port", type=int, required=True)
    d.add_argument("--program", required=True)
    d.add_argument("--n", type=int, default=100, help="seeded sample size (at most 190 with --extra)")
    d.add_argument("--seed", type=int, default=1)
    d.add_argument("--extra", type=lambda text: int(text, 0), action="append", default=[],
                   help="function start to check in addition (repeatable), e.g. 0x3548814")
    args = parser.parse_args(argv)
    try:
        if args.cmd == "build":
            print(json.dumps(build(args.strmap, args.binary, args.arch, replace=args.replace), indent=2))
        elif args.cmd == "build-ghidra":
            print(json.dumps(build_ghidra(args.strmap, args.port, args.program, replace=args.replace), indent=2))
        elif args.cmd == "summary":
            conn = open_calls(args.strmap)
            if conn is None:
                print(NO_GRAPH)
                return 2
            try:
                print(json.dumps(side_summary(conn), indent=2, sort_keys=True))
            finally:
                conn.close()
        elif args.cmd == "sample":
            print(json.dumps(sample_check(args.strmap, args.port, args.program, args.n, args.seed), indent=2))
        elif args.cmd == "sample-data":
            if args.n + len(args.extra) > 190:
                raise CallsError("--n plus --extra must be at most 190 (one batched get_xrefs_to request)")
            print(json.dumps(data_sample_check(args.strmap, args.port, args.program, args.n, args.seed,
                                               args.extra), indent=2))
    except CallsError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
