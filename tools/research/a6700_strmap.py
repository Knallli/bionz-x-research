#!/usr/bin/env python3
"""Read-only query CLI for the A6700 string maps (strmaps).

  python -m tools.research.a6700_strmap programs
  python -m tools.research.a6700_strmap search "Sugilite" --limit 20
  python -m tools.research.a6700_strmap search "dmm_module.*init" --regex --program cpapp-b.bin
  python -m tools.research.a6700_strmap func FUN_00129a30 --program a6700-headless:/cp/cpapp-b.bin
  python -m tools.research.a6700_strmap func 0x00129a30
  python -m tools.research.a6700_strmap refs 0x0012a0c0
  python -m tools.research.a6700_strmap export --json "Sugilite" > hits.json
  python -m tools.research.a6700_strmap export --json            # program catalog as JSON

Inputs: the ``*.sqlite`` strmaps in ``artifacts/a6700-boot/analysis/strmap/``. They are local-only
(``artifacts/`` is gitignored) and must be rebuilt on each machine with the tracked builders
``tools.research.a6700_string_index`` (``ghidra__<project>__<path>.sqlite``, with ``meta``) and
``tools.research.string_xref_index`` (legacy ``<dir>__<name>.sqlite``, no project identity). The
recipe is in docs/A6700_SESSION_SETUP.md, section 2.10.

Every open is read-only (``file:...?mode=ro``). Nothing is written to the strmap directory, and no
Ghidra server, QEMU, USB or camera is contacted. Each program is opened and closed one at a time, so
a search over the whole directory stays bounded in memory.

Identity: every result names its program as a label. Ghidra strmaps are labelled
``<project>:<program path>`` (for example ``a6700-cp:/cpapp-b.bin``), so the three ``cpapp-b.bin``
copies (two bases, two languages) stay distinct. Legacy strmaps are labelled ``legacy:<input path>``.
``--program`` accepts a label, a file name, a program path or a bare name; a bare name that matches
more than one strmap is refused with the list of labels, never resolved by guess, except that one
Ghidra strmap among legacy copies of the same name is taken (stderr note; F-047).

Addresses: a Ghidra strmap's addresses are Ghidra addresses; a legacy strmap's are ELF virtual
addresses. Each hit is converted with ``tools.research.a6700_address_map`` only when the program is in
that table for the same project and image base. Otherwise the hit says why it is unmapped.

A zero-reference string is not proof that nothing references it (H24). The strmap itself has no call
graph; ``callers`` and ``callees`` read the ``<strmap>.calls.sqlite`` side-car built by
``tools.research.a6700_calls`` and say so when it is missing. ``a6700_disasm xrefs`` remains the
byte-level check (direct BL/B and ADRP+ADD) for one target.
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import os
import re
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from project_paths import PROJECT_ROOT, repo_python
from tools.research import a6700_address_map as amap

TOOL_VERSION = "a6700_strmap/1"
DEFAULT_DIR = PROJECT_ROOT / "artifacts" / "a6700-boot" / "analysis" / "strmap"
REBUILD_HINT = (
    "Strmaps are local-only and must be rebuilt on this machine. Rebuild the Ghidra strmaps with "
    "`python -m tools.research.a6700_string_index build --port <8089|8090|8091> --program <path>` "
    "(see docs/A6700_SESSION_SETUP.md section 2.10 for the full recipe)."
)
USR_FULL = "artifacts/a6700-boot/analysis/usr_full"
DEFAULT_LIMIT = 50
REFS_PER_HIT = 5
TEXT_WIDTH = 160
META_KEYS = ("tool", "tool_version", "project", "program_path", "program_name", "language",
             "image_base", "executable_sha256", "executable_path", "analysis_state",
             "functions_total", "strings_total", "refs", "strings_truncated", "input_path",
             "sha256", "va_mode", "elf_type", "port")


class StrmapError(Exception):
    """A query cannot be answered; the message says what to do instead."""


@dataclass
class Program:
    file: Path
    kind: str  # "ghidra" (ghidra__ with project/program_path meta) or "legacy"
    label: str
    name: str  # basename, used for the address-map table lookup
    selectors: tuple[str, ...]
    meta: dict = field(default_factory=dict)
    counts: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)

    @property
    def image_base(self) -> int | None:
        text = self.meta.get("image_base")
        try:
            return int(text, 16) if text is not None else None
        except ValueError:
            return None

    def as_json(self) -> dict:
        return {"label": self.label, "file": self.file.name, "kind": self.kind,
                "name": self.name, "project": self.meta.get("project"),
                "program_path": self.meta.get("program_path") or self.meta.get("input_path"),
                "language": self.meta.get("language"), "image_base": self.meta.get("image_base"),
                "executable_sha256": self.meta.get("executable_sha256") or self.meta.get("sha256"),
                "analysis_state": self.meta.get("analysis_state"),
                "va_mode": self.meta.get("va_mode"), "counts": self.counts,
                "warnings": self.warnings}


# ---- discovery and read-only access ---------------------------------------

def open_ro(path: Path) -> sqlite3.Connection:
    """Open a strmap read-only. Any write attempt raises sqlite3.OperationalError."""
    return sqlite3.connect(f"{path.absolute().as_uri()}?mode=ro", uri=True, timeout=10)


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def _read_meta(conn: sqlite3.Connection) -> dict:
    if "meta" not in _tables(conn):
        return {}
    return {k: v for k, v in conn.execute("SELECT key, value FROM meta") if k in META_KEYS}


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _count(conn: sqlite3.Connection, table: str) -> int | None:
    if table not in _tables(conn):
        return None
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def _read_identity(path: Path):
    """(meta, counts) of one strmap, or the sqlite3.Error that made it unreadable."""
    try:
        conn = open_ro(path)
        try:
            tables = _tables(conn)  # one catalog read per file (was four)
            meta = ({k: v for k, v in conn.execute("SELECT key, value FROM meta") if k in META_KEYS}
                    if "meta" in tables else {})
            counts = {t: (conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] if t in tables else None)
                      for t in ("strings", "functions", "refs")}
        finally:
            conn.close()
    except sqlite3.Error as error:
        return error
    return meta, counts


def discover(directory: Path) -> tuple[list[Program], list[str]]:
    """Every strmap in ``directory``, read once for identity and counts; plus unreadable-file notes."""
    if not directory.is_dir():
        raise StrmapError(f"strmap directory not found: {directory}. {REBUILD_HINT}")
    programs: list[Program] = []
    problems: list[str] = []
    paths = [p for p in sorted(directory.glob("*.sqlite")) if not p.name.endswith(".calls.sqlite")]
    # Each file is opened independently and sqlite3 releases the GIL, so the catalog scan runs on a
    # small thread pool; pool.map keeps the sorted order, so output is unchanged.
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(paths)))) as pool:
        read = list(pool.map(_read_identity, paths))
    for path, result in zip(paths, read):
        if isinstance(result, sqlite3.Error):
            problems.append(f"{path.name}: unreadable ({result})")
            continue
        meta, counts = result
        if path.name.startswith("ghidra__") and meta.get("project") and meta.get("program_path"):
            label = f"{meta['project']}:{meta['program_path']}"
            name = meta["program_path"].rsplit("/", 1)[-1]
            selectors = (label, path.name, name, meta["program_path"])
            kind = "ghidra"
        else:
            input_path = meta.get("input_path") or path.stem
            name = input_path.rsplit("/", 1)[-1]
            label = f"legacy:{input_path}"
            selectors = (label, path.name, name, input_path)
            kind = "legacy"
        program = Program(file=path, kind=kind, label=label, name=name, selectors=selectors,
                          meta=meta, counts=counts)
        if kind == "legacy" and not meta:
            program.warnings.append("no meta table: identity is the file name only")
        programs.append(program)
    _add_cross_warnings(programs)
    return programs, problems


def _add_cross_warnings(programs: list[Program]) -> None:
    by_name: dict[str, list[Program]] = {}
    by_sha: dict[str, list[Program]] = {}
    for p in programs:
        by_name.setdefault(p.name, []).append(p)
        sha = p.meta.get("executable_sha256") or p.meta.get("sha256")
        if sha:
            by_sha.setdefault(sha, []).append(p)
    for group in by_name.values():
        if len(group) > 1:
            for p in group:
                others = [o.label for o in group if o is not p]
                p.warnings.append(f"same name as {len(others)} other strmap(s): select by label "
                                  f"(e.g. {others[0]})")
    for group in by_sha.values():
        if len(group) > 1:
            for p in group:
                others = [o for o in group if o is not p]
                bases = sorted({o.meta.get("image_base", "legacy ELF VA") for o in others})
                p.warnings.append(f"same executable sha256 as {len(others)} other strmap(s) "
                                  f"(their image bases: {', '.join(bases)})")
    for p in programs:
        state = p.meta.get("analysis_state")
        if p.kind == "ghidra" and state and state != "analysed":
            p.warnings.append(f"analysis_state={state} at build time")
        if p.meta.get("strings_truncated") == "true":
            p.warnings.append("strings truncated at build time (--max-strings)")


def select(programs: list[Program], text: str | None) -> list[Program]:
    if text is None:
        return programs
    wanted = text.strip().lower()
    hits = [p for p in programs if any(s.lower() == wanted for s in p.selectors)]
    if not hits:
        raise StrmapError(f"no strmap matches {text!r}; known: "
                          + ", ".join(sorted(p.label for p in programs)) + " (see `programs`)")
    ghidra = [p for p in hits if p.kind == "ghidra"]
    if len(hits) > 1 and len(ghidra) == 1:
        # F-047: one Ghidra strmap (project identity) and legacy copies of the same binary
        print(f"note: {text!r} -> {ghidra[0].label} (the only Ghidra strmap; legacy: "
              f"{', '.join(p.label for p in hits if p is not ghidra[0])})", file=sys.stderr)
        return ghidra
    if len(hits) > 1:
        labels = ", ".join(p.label for p in hits)
        raise StrmapError(f"{text!r} matches {len(hits)} strmaps ({labels}); pass the full label")
    return hits


# ---- address placement -----------------------------------------------------

_TABLE_ERRORS = (amap.UnknownProgram, amap.MissingArtifact, amap.MissingDependency, OSError, ValueError)


@functools.lru_cache(maxsize=None)
def _table_sha256(path: str) -> str | None:
    """SHA-256 of a table program's file, or None when the file is not on this checkout."""
    target = Path(path)
    if not target.is_file():
        return None
    digest = hashlib.sha256()
    with target.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


@functools.lru_cache(maxsize=None)
def _table_program(name: str):
    """The address-map table entry for ``name``, or the exception that says why there is none."""
    try:
        return amap.resolve(name)
    except _TABLE_ERRORS as error:
        return error


def locate(program: Program, va: int) -> dict:
    """Where ``va`` sits in ELF, file and Ghidra space, or why it cannot be placed."""
    out = {"ghidra": None, "file_offset": None, "elf_va": None, "mapped": False, "reason": ""}
    if program.meta.get("va_mode") not in (None, "elf_va") and program.kind == "legacy":
        out["reason"] = f"va_mode {program.meta.get('va_mode')}: section-relative, no table mapping"
        return out
    table = _table_program(program.name)
    if isinstance(table, Exception):
        out["reason"] = f"no address-map entry for {program.name}: {table}"
        return out
    try:
        if program.kind == "ghidra":
            same_project = table.ghidra_project == program.meta.get("project")
            same_bytes = (program.meta.get("executable_sha256") is not None
                          and _table_sha256(str(table.absolute_path())) == program.meta.get("executable_sha256"))
            if program.image_base != table.ghidra_image_base or not (same_project or same_bytes):
                out["reason"] = (f"address-map entry {table.ghidra_project} base "
                                 f"0x{table.ghidra_image_base:x} differs from this strmap "
                                 f"{program.meta.get('project')} base {program.meta.get('image_base')} "
                                 "(other base, or other bytes)")
                return out
            if not same_project:
                out["reason"] = f"same executable bytes as address-map entry {table.ghidra_project}"
            ghidra = va
            elf = table.elf_va_from_ghidra(ghidra)
        else:
            elf = va
            ghidra = table.ghidra_from_elf_va(elf)
        file_offset = table.file_offset_from_ghidra(ghidra)
    except amap.AddressError as error:
        out["reason"] = f"outside the mapped program: {error}"
        return out
    if not out["reason"]:
        derived = "" if table.name in amap.PROGRAMS else " (derived convention: not a live Ghidra program)"
        out["reason"] = f"address-map table {table.name}{derived}"
    out.update(ghidra=ghidra, elf_va=elf, file_offset=file_offset, mapped=True)
    return out


def _local_executable(program: Program) -> Path | None:
    candidates = []
    if program.meta.get("executable_path"):
        candidates.append(Path(program.meta["executable_path"]))
    table = _table_program(program.name)
    if not isinstance(table, Exception):
        candidates.append(table.absolute_path())
    if program.kind == "legacy" and program.meta.get("input_path"):
        candidates.append(PROJECT_ROOT / USR_FULL / program.meta["input_path"])
    for path in candidates:
        if path.is_file():
            return path
    return None


def _display_path(path: Path) -> str:
    try:
        return str(path.relative_to(PROJECT_ROOT))
    except ValueError:
        return str(path)


def _ghidra_arch(language: str | None) -> str | None:
    """a6700_disasm architecture for a Ghidra language; the flat ARM32 images are Thumb-2 bodies."""
    if not language:
        return None
    if "AARCH64" in language:
        return "arm64"
    if language.startswith("ARM:LE:32"):
        return "thumb"
    return None


def next_step(program: Program, code_addr: int | None, placed: dict) -> str:
    """One runnable a6700_disasm command at ``code_addr`` (a function start), or the reason there is none."""
    if code_addr is None:
        return ("no referencing function in the strmap (not proof of none, H24); confirm with Ghidra "
                f"get_xrefs_to on port {program.meta.get('port', 'of its server')}")
    exe = _local_executable(program)
    if exe is None:
        return (f"no local executable for {program.label}; decompile 0x{code_addr:x} in the Ghidra server "
                f"of project {program.meta.get('project', 'legacy')}")
    python = _display_path(repo_python())
    if program.kind == "ghidra":
        if not placed["mapped"]:
            return f"(not mapped: disasm needs a table program; {placed['reason']})"
        arch = _ghidra_arch(program.meta.get("language"))
        if arch is None:
            return f"(no disasm arch for language {program.meta.get('language')})"
        return (f"{python} -m tools.research.a6700_disasm disasm {_display_path(exe)} "
                f"--space ghidra --arch {arch} --addr 0x{code_addr:x} --count 8")
    return (f"{python} -m tools.research.a6700_disasm disasm {_display_path(exe)} "
            f"--vaddr --addr 0x{code_addr:x} --count 8")


# ---- queries ---------------------------------------------------------------

def _refs_for_string(conn: sqlite3.Connection, va: int, limit: int) -> tuple[int, list]:
    total = conn.execute("SELECT COUNT(*) FROM refs WHERE string_va = ?", (va,)).fetchone()[0]
    has_from = "from_function" in _columns(conn, "refs")
    cols = "r.site_va, r.kind, f.start, f.name, f.source" + (", r.from_function" if has_from else "")
    rows = conn.execute(
        f"SELECT {cols} FROM refs r LEFT JOIN functions f ON f.start = r.func_start "
        "WHERE r.string_va = ? ORDER BY r.site_va LIMIT ?", (va, limit)).fetchall()
    refs = []
    for row in rows:
        site, kind, start, name, source = row[:5]
        refs.append({"site": site, "kind": kind, "function_start": start,
                     "function": name or (row[5] if has_from else None), "source": source})
    return total, refs


def search(programs: list[Program], pattern: str, *, regex: bool, ignore_case: bool,
           limit: int, ref_limit: int = REFS_PER_HIT) -> tuple[list[dict], bool]:
    """Strings matching ``pattern`` across the given strmaps; (hits, truncated)."""
    if regex:
        try:
            rx = re.compile(pattern, re.IGNORECASE if ignore_case else 0)
        except re.error as error:
            raise StrmapError(f"bad regex {pattern!r}: {error}") from error
    needle = pattern.lower() if ignore_case else pattern
    hits: list[dict] = []
    for program in programs:
        if "strings" in program.counts and program.counts["strings"] is None:
            continue  # discover() saw no strings table; skip the open
        conn = open_ro(program.file)
        try:
            if program.counts.get("strings") is None and "strings" not in _tables(conn):
                continue
            if regex:
                rows = (r for r in conn.execute("SELECT va, section, text FROM strings ORDER BY va")
                        if rx.search(r[2]))
            else:
                column = "lower(text)" if ignore_case else "text"
                rows = conn.execute(f"SELECT va, section, text FROM strings WHERE instr({column}, ?) > 0 "
                                    "ORDER BY va", (needle,))
            for va, section, text in rows:
                if len(hits) >= limit:
                    return hits, True
                total, refs = _refs_for_string(conn, va, ref_limit)
                placed = locate(program, va)
                hits.append({"label": program.label, "va": va, "section": section, "text": text,
                             "refs_total": total, "refs": refs, "placed": placed,
                             "next": next_step(program, _code_addr(refs), placed)})
        finally:
            conn.close()
    return hits, False


def func(programs: list[Program], query: str, *, limit: int) -> list[dict]:
    """Functions whose start or name matches ``query``, with the strings each one references."""
    addr = _parse_addr(query)
    out: list[dict] = []
    for program in programs:
        if "functions" in program.counts and program.counts["functions"] is None:
            continue  # discover() saw no functions table; skip the open
        conn = open_ro(program.file)
        try:
            if program.counts.get("functions") is None and "functions" not in _tables(conn):
                continue
            xrefs = "xref_count" if "xref_count" in _columns(conn, "functions") else "NULL"
            cols = f"start, name, source, {xrefs} FROM functions"
            if addr is not None:
                rows = conn.execute(f"SELECT {cols} WHERE start = ?", (addr,)).fetchall()
            else:
                rows = conn.execute(f"SELECT {cols} WHERE instr(lower(name), lower(?)) > 0 "
                                    "ORDER BY start LIMIT ?", (query, limit)).fetchall()
            for start, name, source, xrefs in rows:
                if len(out) >= limit:
                    return out
                strings = conn.execute(
                    "SELECT r.site_va, r.kind, r.string_va, s.text FROM refs r "
                    "LEFT JOIN strings s ON s.va = r.string_va WHERE r.func_start = ? "
                    "ORDER BY r.site_va LIMIT ?", (start, REFS_PER_HIT * 4)).fetchall()
                placed = locate(program, start)
                out.append({"label": program.label, "start": start, "name": name, "source": source,
                            "xref_count": xrefs, "placed": placed,
                            "strings": [{"site": s, "kind": k, "va": v, "text": t}
                                        for s, k, v, t in strings],
                            "next": next_step(program, start, placed)})
        finally:
            conn.close()
    return out


def string_refs(programs: list[Program], addr: int, *, limit: int) -> list[dict]:
    """Strings defined at ``addr`` in each strmap, with the functions that reference them."""
    out: list[dict] = []
    for program in programs:
        conn = open_ro(program.file)
        try:
            row = None
            if "strings" in _tables(conn):
                row = conn.execute("SELECT va, section, text FROM strings WHERE va = ?", (addr,)).fetchone()
            if row is None:
                continue
            total, found = _refs_for_string(conn, addr, limit)
            placed = locate(program, addr)
            out.append({"label": program.label, "va": addr, "section": row[1], "text": row[2],
                        "refs_total": total, "refs": found, "placed": placed,
                        "next": next_step(program, _code_addr(found), placed)})
        finally:
            conn.close()
    return out


def _code_addr(refs_list: list) -> int | None:
    """The first referencing function's start: the code to disassemble (a reference site may be data)."""
    for ref in refs_list:
        if ref["function_start"] is not None:
            return ref["function_start"]
    return None


def _parse_addr(text: str) -> int | None:
    if re.fullmatch(r"0x[0-9a-fA-F]+", text.strip()):
        return int(text.strip(), 16)
    return None


# ---- output ----------------------------------------------------------------

def _clip(text: str, width: int = TEXT_WIDTH) -> str:
    flat = text.replace("\n", "\\n").replace("\t", "\\t")
    return flat if len(flat) <= width else flat[: width - 3] + "..."


def _placed_line(placed: dict) -> str:
    if not placed["mapped"]:
        return f"unmapped ({placed['reason']})"
    return (f"ghidra 0x{placed['ghidra']:x} | file-offset 0x{placed['file_offset']:x} | "
            f"elf-va 0x{placed['elf_va']:x}")


def format_hits(hits: list[dict], *, compact: bool, truncated: bool, limit: int, kind: str) -> str:
    if not hits:
        return f"no {kind} hits"
    lines = []
    for h in hits:
        if compact:
            first = h["refs"][0] if h["refs"] else None
            fn = f"{first['function']}@0x{first['function_start']:x}" if first and first["function_start"] is not None else "-"
            lines.append(f"{h['label']}\t0x{h['va']:x}\trefs={h['refs_total']}\t{fn}\t{_clip(h['text'], 90)}")
            continue
        lines.append(f"[{h['label']}] 0x{h['va']:x} ({h['section']}) refs={h['refs_total']}")
        lines.append(f"  text: {_clip(h['text'])!r}")
        lines.append(f"  map:  {_placed_line(h['placed'])}")
        for r in h["refs"]:
            where = (f"{r['function']}@0x{r['function_start']:x} ({r['source']})"
                     if r["function_start"] is not None else f"unresolved ({r.get('function') or '?'})")
            lines.append(f"  <- site 0x{r['site']:x} [{r['kind']}] {where}")
        if h["refs_total"] > len(h["refs"]):
            lines.append(f"  ... {h['refs_total'] - len(h['refs'])} more refs; list them with "
                         f"`refs 0x{h['va']:x} --program '{h['label']}' --limit N`")
        lines.append(f"  next: {h['next']}")
    if truncated:
        lines.append(f"-- stopped at --limit {limit}; narrow the pattern or raise --limit")
    return "\n".join(lines)


def format_funcs(items: list[dict], *, compact: bool) -> str:
    if not items:
        return "no function matches"
    lines = []
    for f in items:
        if compact:
            lines.append(f"{f['label']}\t0x{f['start']:x}\t{f['name']}\tstrings={len(f['strings'])}")
            continue
        lines.append(f"[{f['label']}] {f['name']} @0x{f['start']:x} ({f['source']}, xrefs {f['xref_count']})")
        lines.append(f"  map: {_placed_line(f['placed'])}")
        for s in f["strings"]:
            text = _clip(s["text"] or "?", 120)
            lines.append(f"  -> site 0x{s['site']:x} [{s['kind']}] 0x{s['va']:x} {text!r}")
        lines.append("  callers: not in strmap (no call graph); find them with a6700_disasm xrefs")
        lines.append(f"  next: {f['next']}")
    return "\n".join(lines)


def format_programs(programs: list[Program], problems: list[str], *, compact: bool) -> str:
    lines = []
    if not compact:
        lines.append(f"{'label':<46} {'kind':<7} {'base':>9} {'lang':<18} {'funcs':>7} {'strings':>8} {'refs':>7}")
    for p in programs:
        c = p.counts
        if compact:
            lines.append(f"{p.label}\t{p.file.name}\t{p.meta.get('image_base', '-')}\t"
                         f"{c.get('functions')}\t{c.get('strings')}\t{c.get('refs')}")
        else:
            lines.append(f"{p.label[:46]:<46} {p.kind:<7} {str(p.meta.get('image_base', '-')):>9} "
                         f"{str(p.meta.get('language', '-'))[:18]:<18} {str(c.get('functions')):>7} "
                         f"{str(c.get('strings')):>8} {str(c.get('refs')):>7}")
            for w in p.warnings:
                lines.append(f"    warning: {w}")
    for problem in problems:
        lines.append(f"problem: {problem}")
    legacy = sum(1 for p in programs if p.kind == "legacy")
    lines.append(f"{len(programs)} strmap(s): {len(programs) - legacy} ghidra (project and path in meta), "
                 f"{legacy} legacy (identity by input path; no project)")
    return "\n".join(lines)


# ---- CLI -------------------------------------------------------------------

def _limit(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("--limit must be at least 1")
    return value


# ---- call graph (side-car, built by tools.research.a6700_calls) ------------

CALLS_LIMIT = 60
CALLS_DEPTH_MAX = 5


def _resolve_function(program: Program, text: str) -> tuple[int, str]:
    """(start, name) of a function named ``text`` or starting at the address ``text``."""
    addr = _parse_addr(text)
    conn = open_ro(program.file)
    try:
        if addr is not None:
            row = conn.execute("SELECT start, name FROM functions WHERE start = ?", (addr,)).fetchone()
            if row is None:
                raise StrmapError(f"0x{addr:x} is not a function start in {program.label} "
                                  "(the strmap stores Ghidra function starts only)")
            return row[0], row[1]
        rows = conn.execute("SELECT start, name FROM functions WHERE lower(name) = lower(?)",
                            (text,)).fetchall()
    finally:
        conn.close()
    if not rows:
        raise StrmapError(f"no function named {text!r} in {program.label}")
    if len(rows) > 1:
        raise StrmapError(f"{text!r} names {len(rows)} functions in {program.label}; pass the address")
    return rows[0][0], rows[0][1]


def _function_names(program: Program, starts: set[int]) -> dict[int, str]:
    if not starts:
        return {}
    conn = open_ro(program.file)
    try:
        marks = ",".join("?" * len(starts))
        return dict(conn.execute(f"SELECT start, name FROM functions WHERE start IN ({marks})",
                                 tuple(starts)).fetchall())
    finally:
        conn.close()


def callgraph(programs: list[Program], target: str, *, direction: str, depth: int, limit: int,
              program_text: str | None) -> list[dict]:
    """Callers or callees of ``target`` per strmap. A strmap without a side-car is reported, not skipped."""
    from tools.research import a6700_calls as calls  # lazy: capstone/pyelftools only when used

    if not 1 <= depth <= CALLS_DEPTH_MAX:
        raise StrmapError(f"--depth must be 1..{CALLS_DEPTH_MAX}")
    if limit < 1:
        raise StrmapError("--limit must be at least 1")
    candidates = select(programs, program_text) if program_text else programs
    out: list[dict] = []
    for program in candidates:
        side = calls.open_calls(program.file)
        if side is None:
            if program_text:
                out.append({"label": program.label, "error": calls.NO_GRAPH})
            continue
        try:
            reason = calls.stale_reason(program.file, side)
            if reason:
                out.append({"label": program.label, "error": f"{reason}; rebuild the side-car"})
                continue
            try:
                start, name = _resolve_function(program, target)
            except StrmapError:
                if program_text:
                    raise
                continue
            edges, truncated = calls.callers_or_callees(side, start, direction, depth, limit)
            for edge in edges:
                if edge["kind"] == calls.DATA_REF_KIND:
                    # A pointer slot is not code: its table (vtable or pointer run) is the context.
                    edge["table"] = calls.pointer_table(side, edge["site"])
            members = {m["target"] for e in edges for m in (e.get("table") or {}).get("members", [])
                       if m["target"] is not None}
            names = _function_names(program, {e["caller"] for e in edges if e["caller"] is not None}
                                    | {e["callee"] for e in edges} | members)
            for edge in edges:
                if edge["kind"] == calls.DATA_REF_KIND:
                    edge["placed"] = None
                    edge["next"] = None
                    edge["caller_name"] = None
                    edge["callee_name"] = names.get(edge["callee"])
                    continue
                edge["placed"] = locate(program, edge["site"])
                edge["next"] = next_step(program, edge["site"], edge["placed"])
                edge["caller_name"] = names.get(edge["caller"]) if edge["caller"] is not None else None
                edge["callee_name"] = names.get(edge["callee"])
            for edge in edges:
                for member in (edge.get("table") or {}).get("members", []):
                    member["name"] = names.get(member["target"]) if member["target"] is not None else None
            indirect_here = calls.indirect_count(side, start) if direction == "callees" else None
            side_meta = dict(side.execute("SELECT key, value FROM meta WHERE key IN "
                                          "('method_source', 'limits', 'built_utc')").fetchall())
            out.append({"label": program.label, "target": {"start": start, "name": name},
                        "direction": direction, "depth": depth, "edges": edges, "truncated": truncated,
                        "indirect_program_wide": calls.indirect_count(side),
                        "indirect_in_target": indirect_here, "method": side_meta.get("method_source"),
                        "limits": side_meta.get("limits", "")})
        finally:
            side.close()
    if not out:
        raise StrmapError(f"no strmap with a call graph has a function {target!r}; "
                          f"{calls.NO_GRAPH}")
    return out


def _data_ref_lines(edge: dict, *, compact: bool, window: int = 6) -> list[str]:
    """A data-ref edge is a relocated pointer slot (no call site); show its table and neighbours."""
    slot, target = edge["site"], edge["callee"]
    label = f"{edge['callee_name'] or 'not a function start'} @0x{target:x}"
    table = edge.get("table")
    if table is None:
        return [f"  d{edge['depth']} slot 0x{slot:x} data-ref ({edge['mnemonic']}) via pointer table slot "
                f"0x{slot:x} -> {label} (no table recovered around the slot)"]
    where = table["kind"] + (f" of {table['class_name']}" if table["class_name"] else "")
    head = (f"  d{edge['depth']} slot 0x{slot:x} data-ref ({edge['mnemonic']}) via pointer table slot "
            f"0x{slot:x} -> {label}; table {where}, base 0x{table['base']:x}, index {table['index']} "
            f"of {table['entries']}")
    if compact:
        return [head]
    lines = [head + " (a pointer, not a call site)"]
    by_index = {m["index"]: m for m in table["members"]}
    low = max(0, table["index"] - window)
    high = min(table["entries"] - 1, table["index"] + window)
    for index in range(low, high + 1):
        member = by_index.get(index)
        if member is None:
            lines.append(f"        [{index}] (no relocation in this slot)")
            continue
        if member["target"] is None:
            text = f"import {member['symbol']}"
        else:
            text = f"{member['name'] or 'not a function start'} @0x{member['target']:x}"
        mark = "   <- this slot" if index == table["index"] else ""
        lines.append(f"        [{index}] 0x{member['slot']:x} -> {text}{mark}")
    return lines


def format_callgraph(results: list[dict], *, compact: bool) -> str:
    lines: list[str] = []
    for result in results:
        if "error" in result:
            lines.append(f"[{result['label']}] {result['error']}")
            continue
        target = result["target"]
        verb = "callers of" if result["direction"] == "callers" else "callees of"
        lines.append(f"[{result['label']}] {verb} {target['name']} @0x{target['start']:x} "
                     f"(depth {result['depth']}, {len(result['edges'])} edge(s)"
                     f"{', TRUNCATED at --limit' if result['truncated'] else ''})")
        for edge in result["edges"]:
            if edge["kind"] == "data-ref":
                lines.extend(_data_ref_lines(edge, compact=compact))
                continue
            if result["direction"] == "callees":
                other = edge["callee"]
                other_label = f"-> {edge['callee_name'] or 'not a function start'} @0x{other:x}"
                if not edge["callee_is_start"]:
                    other_label += " (mid-function or unnamed target)"
            else:
                other = edge["caller"]
                other_label = (f"<- {edge['caller_name']} @0x{other:x}" if other is not None
                               else "<- no containing function in Ghidra (data or entry)")
            if compact:
                lines.append(f"  d{edge['depth']}	site 0x{edge['site']:x}	{edge['kind']}	{other_label}")
                continue
            lines.append(f"  d{edge['depth']} site 0x{edge['site']:x} {edge['kind']} ({edge['mnemonic']}) {other_label}")
            lines.append(f"      map: {_placed_line(edge['placed'])}")
            lines.append(f"      disasm: {edge['next']}")
        if result["direction"] == "callers" and not result["edges"]:
            lines.append("  no direct call edge (not proof of none, H24): the target may be reached through a "
                         "pointer table; check Ghidra get_xrefs_to on the port for DATA references")
        lines.append(f"  indirect sites: {result['indirect_program_wide']} program-wide"
                     + (f", {result['indirect_in_target']} in target" if result["indirect_in_target"] is not None else "")
                     + " (calls through pointers are not in this graph)")
        lines.append(f"  limits: {result['limits']}")
    return "\n".join(lines) if lines else "no call-graph results"


def main(argv=None) -> int:
    # The same two options work before or after the subcommand. Subparsers use SUPPRESS so their
    # defaults cannot overwrite a value given before the subcommand.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--dir", type=Path, default=DEFAULT_DIR, help="strmap directory (default: artifacts)")
    common.add_argument("--compact", action="store_true", help="one line per result, for agents")
    after = argparse.ArgumentParser(add_help=False)
    after.add_argument("--dir", type=Path, default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    after.add_argument("--compact", action="store_true", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    parser = argparse.ArgumentParser(prog="python -m tools.research.a6700_strmap", parents=[common],
                                     description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("search", parents=[after], help="strings matching a text or regex, with refs and placement")
    s.add_argument("pattern")
    s.add_argument("--regex", action="store_true", help="treat the pattern as a Python regex")
    s.add_argument("-i", "--ignore-case", action="store_true")
    s.add_argument("--program", help="label, file name, program path or bare name")
    s.add_argument("--limit", type=_limit, default=DEFAULT_LIMIT)

    f = sub.add_parser("func", parents=[after], help="a function (name or start address) and the strings it references")
    f.add_argument("query", help="function name (substring) or 0x start address")
    f.add_argument("--program")
    f.add_argument("--limit", type=_limit, default=DEFAULT_LIMIT)

    r = sub.add_parser("refs", parents=[after], help="functions referencing the string at an address")
    r.add_argument("addr", help="string address, 0x..")
    r.add_argument("--program")
    r.add_argument("--limit", type=_limit, default=DEFAULT_LIMIT)

    sub.add_parser("programs", parents=[after], help="list strmaps with identity, counts and warnings")
    for name, text in (("callers", "functions that call (BL/B) the target, with depth"),
                       ("callees", "functions the target calls (BL/B), with depth")):
        g = sub.add_parser(name, parents=[after], help=text)
        g.add_argument("target", help="function name (FUN_...) or its 0x start address")
        g.add_argument("--depth", type=int, default=1)
        g.add_argument("--limit", type=int, default=CALLS_LIMIT)
        g.add_argument("--program", help="label, file name or bare name; omitted = every strmap with a side-car")

    e = sub.add_parser("export", parents=[after], help="JSON for agents: the catalog, or the hits of a search")
    e.add_argument("pattern", nargs="?")
    e.add_argument("--json", action="store_true", required=True, help="required: JSON output")
    e.add_argument("--regex", action="store_true")
    e.add_argument("-i", "--ignore-case", action="store_true")
    e.add_argument("--program")
    e.add_argument("--limit", type=_limit, default=DEFAULT_LIMIT)

    args = parser.parse_args(argv)
    args.dir = getattr(args, "dir", DEFAULT_DIR)
    args.compact = getattr(args, "compact", False)
    try:
        programs, problems = discover(args.dir)
        if args.cmd == "programs":
            print(format_programs(programs, problems, compact=args.compact))
        elif args.cmd == "search":
            hits, truncated = search(select(programs, args.program), args.pattern, regex=args.regex,
                                     ignore_case=args.ignore_case, limit=args.limit)
            print(format_hits(hits, compact=args.compact, truncated=truncated, limit=args.limit, kind="string"))
            if not hits and not args.regex:
                # F-185: an alternation or ".*" pattern silently matched nothing
                print("note: search is plain text unless --regex is given", file=sys.stderr)
        elif args.cmd == "func":
            print(format_funcs(func(select(programs, args.program), args.query, limit=args.limit),
                               compact=args.compact))
        elif args.cmd == "refs":
            addr = _parse_addr(args.addr)
            if addr is None:
                raise StrmapError("refs takes a 0x-prefixed string address")
            hits = string_refs(select(programs, args.program), addr, limit=args.limit)
            print(format_hits(hits, compact=args.compact, truncated=False, limit=args.limit, kind="string"))
        elif args.cmd in ("callers", "callees"):
            results = callgraph(programs, args.target, direction=args.cmd, depth=args.depth,
                                limit=args.limit, program_text=args.program)
            print(format_callgraph(results, compact=args.compact))
        elif args.cmd == "export":
            if args.pattern is None:
                payload = {"tool_version": TOOL_VERSION, "dir": str(args.dir),
                           "programs": [p.as_json() for p in select(programs, args.program)],
                           "problems": problems}
            else:
                hits, truncated = search(select(programs, args.program), args.pattern, regex=args.regex,
                                         ignore_case=args.ignore_case, limit=args.limit)
                payload = {"tool_version": TOOL_VERSION, "query": args.pattern, "truncated": truncated,
                           "hits": hits}
            print(json.dumps(payload, indent=1, sort_keys=True, default=str))
    except StrmapError as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    except BrokenPipeError:  # piped into head: the reader closed early, not an error
        sys.stdout = open(os.devnull, "w")
    return 0


if __name__ == "__main__":
    sys.exit(main())
