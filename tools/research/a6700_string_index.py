#!/usr/bin/env python3
"""Ghidra-sourced string -> function strmap for programs in the shared A6700 Ghidra MCP servers.

  python -m tools.research.a6700_string_index build --port 8089 --program /cp/cpapp-b.bin
  python -m tools.research.a6700_string_index build --port 8091 --program /cpapp-b.bin --open
  python -m tools.research.a6700_string_index build --port 8089 --program /vmlinux-kallsyms.elf --open --analyze
  python -m tools.research.a6700_string_index summary

Sources (all observations of the live Ghidra state, never of files on disk):
  ``list_strings``      defined strings of the program, paginated.
  ``find_functions``    function start, name and xref count, paginated.
  ``get_xrefs_to``      references to each string; ``from_function`` is Ghidra's own containing
                        function, so no containment is guessed here.

Read-only contract. Every program is read with GET endpoints only, and the program's change
token is read before and after the reads: a token that moved during the build fails the build,
so nothing is written. Two POST endpoints exist and nothing else is sent:
  ``open_program``   only with an explicit ``auto_analyze`` value; used for closed programs.
  ``close_program``  only with ``save=false``, and only for a program this tool opened.
A closed program is opened with analysis off first. ``--analyze`` runs auto-analysis on the
in-memory copy only when that copy is raw (0 functions) and this tool opened it. Analysis
changes exist only in memory: the tool never saves, and it closes its own program with
``save=false`` afterwards. A program already open on the server (someone else's analysis) is
never closed, analysed or changed.

Zero references is not proof of no references (H24): a string with no ``refs`` row only says
Ghidra reported no reference to it. Each output file is new; an existing file is never replaced.

Outputs: ``artifacts/a6700-boot/analysis/strmap/ghidra__<project>__<path>.sqlite`` with tables
``meta``, ``strings``, ``functions`` and ``refs`` (the ``string_xref_index`` names). ``functions.end``
is NULL here: find_functions gives starts only, and no body range is guessed. ``meta`` carries
the program identity: project, port, program path and name, language, image base, the
``sha256`` of the executable file when it is on disk, and the analysis state at build time.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import re
import sqlite3
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

from project_paths import PROJECT_ROOT
from tools.research.ghidra_mcp import A6700_SERVERS, DERIVED_PORT, instance_info

TOOL_VERSION = "a6700_string_index/1"
HOST = "127.0.0.1"
DEFAULT_OUT = PROJECT_ROOT / "artifacts" / "a6700-boot" / "analysis" / "strmap"
SERVER_PROJECTS = {s.port: s.name for s in A6700_SERVERS if s.shared}
# Rec 3: a derived annotation project served on DERIVED_PORT; its name is read from the server.
SERVER_PROJECTS[DERIVED_PORT] = "derived"
GET_PATHS = frozenset({
    "/get_project_info", "/list_open_programs", "/get_change_token", "/list_strings",
    "/find_functions", "/get_xrefs_to", "/get_program_options",
})
POST_PATHS = frozenset({"/open_program", "/close_program"})
GET_TIMEOUT = 120
POST_TIMEOUT = 7200
PAGE = 5000
XREF_BATCH = 200
XREF_LIMIT = 1000
SECTION = "ghidra:list_strings"
# Kernel VAs (0xffffff80...) do not fit SQLite's signed INTEGER; they are stored as va - 2**64.
VA_ENCODING = "int64_twos_complement: stored = va - 2**64 when va >= 2**63; decode with va & (2**64 - 1)"

SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE strings (va INTEGER PRIMARY KEY, section TEXT NOT NULL, text TEXT NOT NULL, length INTEGER);
CREATE TABLE functions (start INTEGER PRIMARY KEY, end INTEGER, name TEXT, source TEXT NOT NULL,
                        xref_count INTEGER, is_external INTEGER, is_thunk INTEGER);
CREATE TABLE refs (func_start INTEGER, site_va INTEGER NOT NULL, string_va INTEGER NOT NULL,
                   kind TEXT NOT NULL, from_function TEXT, PRIMARY KEY (site_va, string_va, kind));
CREATE INDEX refs_func ON refs(func_start);
CREATE INDEX refs_string ON refs(string_va);
"""

_HEX = re.compile(r"^[0-9a-fA-F]+$")


class StrmapError(RuntimeError):
    """The build cannot continue safely; nothing is written."""


class Client:
    """Allowlisted HTTP access to one Ghidra MCP server. ``transport`` replaces the socket in tests."""

    def __init__(self, port: int, transport=None):
        self.port = port
        self.calls: list[tuple[str, str, dict]] = []
        self._transport = transport or self._http

    def _http(self, method: str, path: str, params: dict) -> dict:
        query = urllib.parse.urlencode(params)
        timeout = GET_TIMEOUT if method == "GET" else POST_TIMEOUT
        connection = http.client.HTTPConnection(HOST, self.port, timeout=timeout)
        try:
            connection.request(method, f"{path}?{query}" if query else path)
            response = connection.getresponse()
            body = response.read()
        finally:
            connection.close()
        if response.status != 200:
            raise StrmapError(f"HTTP {response.status} from {method} {path} on port {self.port}: "
                              f"{body[:200]!r}")
        payload = json.loads(body.decode("utf-8"))
        if isinstance(payload, dict) and isinstance(payload.get("data"), dict):
            payload = payload["data"]
        if not isinstance(payload, dict):
            raise StrmapError(f"unexpected response shape from {path}")
        if payload.get("error"):
            raise StrmapError(f"{path} error: {payload['error']}")
        return payload

    def get(self, path: str, **params) -> dict:
        if path not in GET_PATHS:
            raise StrmapError(f"refusing GET {path}: not on the read allowlist")
        params = {k: v for k, v in params.items() if v is not None}
        self.calls.append(("GET", path, dict(params)))
        return self._transport("GET", path, params)

    def post(self, endpoint: str, **params) -> dict:
        if endpoint == "/open_program":
            if params.get("auto_analyze") not in ("true", "false"):
                raise StrmapError("open_program needs an explicit auto_analyze value")
        elif endpoint == "/close_program":
            if params.get("save") != "false":
                raise StrmapError("close_program is only allowed with save=false")
        else:
            raise StrmapError(f"refusing POST {endpoint}: not on the write allowlist")
        self.calls.append(("POST", endpoint, dict(params)))
        return self._transport("POST", endpoint, params)


def db_int(value: int | None) -> int | None:
    """SQLite storage form of an address (see VA_ENCODING); None stays None."""
    if value is None:
        return None
    return value - (1 << 64) if value >= (1 << 63) else value


def _parse_va(text: str) -> int | None:
    """Default-space hex address (no 0x). Prefixed (space:offset) forms return None and are counted."""
    value = str(text).strip()
    if not value or ":" in value or not _HEX.match(value):
        return None
    return int(value, 16)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def db_name(project: str, program_path: str) -> str:
    flat = program_path.strip("/").replace("/", "__")
    return f"ghidra__{project}__{flat}.sqlite"


def _open_entry(client: Client, program: str) -> dict | None:
    listing = client.get("/list_open_programs")
    for item in listing.get("programs", []):
        if item.get("path") == program:
            return item
    return None


def ghidra_executable_sha256(client: Client, program: str) -> str | None:
    """``Executable SHA256`` recorded by Ghidra at import (program option, read-only GET)."""
    try:
        reply = client.get("/get_program_options", program=program, group="Program Information")
    except StrmapError:
        return None
    for option in reply.get("options", []):
        if option.get("name") == "Executable SHA256" and option.get("value"):
            return str(option["value"]).lower()
    return None


def executable_identity(ghidra_sha: str | None, exe_path: str | None, local: Path | None) -> dict:
    """Compare the Ghidra program with a local file by SHA-256, never by path (F-020).

    Ghidra projects are shared read-only across hosts, so ``executable_path`` often names
    another host's checkout; the bytes decide whether the program is this host's file.
    """
    local_sha = sha256_file(local) if local is not None and local.is_file() else None
    path_here = bool(exe_path) and Path(exe_path).is_file()
    if ghidra_sha and local_sha:
        if ghidra_sha == local_sha:
            verdict = "same file" if path_here else "same file (sha matches) at another host's path"
        else:
            verdict = "different file (sha differs)"
    elif local_sha is None:
        verdict = "no local file to compare"
    else:
        verdict = "unverified: Ghidra reports no executable SHA-256"
    return {"verdict": verdict, "ghidra_sha256": ghidra_sha, "local_path": str(local) if local else None,
            "local_sha256": local_sha}


def _local_copy(program: str, exe: str | None) -> Path | None:
    if exe and Path(exe).is_file():
        return Path(exe)
    try:
        from tools.research import a6700_address_map as amap
        path = amap.resolve(Path(program).name).absolute_path()
    except Exception:  # no address-map row for this program
        return None
    return path if path.is_file() else None


def _token(client: Client, program: str) -> dict:
    token = client.get("/get_change_token", program=program)
    for key in ("token", "unsaved_changes"):
        if key not in token:
            raise StrmapError(f"get_change_token reply has no {key!r}")
    return token


def _paged(fetch, total_key: str, items_key: str, page: int, cap: int | None):
    """Offset-paged collection of ``items_key``; returns (items, total, truncated)."""
    items: list = []
    offset = 0
    total = None
    while True:
        limit = page if cap is None else min(page, cap - len(items))
        if limit <= 0:
            return items, total, True
        reply = fetch(offset, limit)
        total = reply.get(total_key)
        if not isinstance(total, int):
            raise StrmapError(f"no integer {total_key!r} in reply")
        batch = reply.get(items_key)
        if not isinstance(batch, list):
            raise StrmapError(f"no list {items_key!r} in reply")
        items.extend(batch)
        offset += len(batch)
        if not batch or offset >= total:
            return items, total, False


def _refs_for_batch(client: Client, program: str, addresses: list[str], limit: int) -> dict[str, list]:
    """Reference lists keyed by address. An address that fills ``limit`` is paged on its own."""
    reply = client.get("/get_xrefs_to", program=program, addresses=",".join(addresses), limit=limit)
    by_address = reply.get("references_by_address")
    if not isinstance(by_address, dict):
        raise StrmapError("get_xrefs_to batch reply has no references_by_address")
    result: dict[str, list] = {}
    for address in addresses:
        refs = by_address.get(address)
        if refs is None:
            raise StrmapError(f"get_xrefs_to batch reply has no entry for {address}")
        if len(refs) >= limit:
            refs = _refs_single(client, program, address, limit)
        result[address] = refs
    return result


def _refs_single(client: Client, program: str, address: str, limit: int) -> list:
    collected: list = []
    offset = 0
    while True:
        reply = client.get("/get_xrefs_to", program=program, address=address, offset=offset, limit=limit)
        refs = reply.get("references")
        if not isinstance(refs, list):
            raise StrmapError(f"get_xrefs_to single reply for {address} has no 'references' list")
        collected.extend(refs)
        offset += len(refs)
        if not refs or len(refs) < limit:
            return collected


def _analysis_state(function_count, *, analyzed_here: bool) -> str:
    if not isinstance(function_count, int):
        return "unknown"
    if function_count > 0:
        return "analysed-by-tool" if analyzed_here else "analysed"
    return "raw"


def collect(client: Client, program: str, *, max_strings: int | None, page: int, xref_batch: int,
            xref_limit: int, identity: dict, analysis: dict) -> dict:
    """Read strings, functions and references under a token guard. Pure reads; returns rows."""
    before = _token(client, program)
    if before["unsaved_changes"] is None:
        raise StrmapError("token reply unreadable")
    strings, s_total, s_trunc = _paged(
        lambda off, lim: client.get("/list_strings", program=program, offset=off, limit=lim),
        "total", "strings", page, max_strings)
    functions, f_total, _ = _paged(
        lambda off, lim: client.get("/find_functions", program=program, offset=off, limit=lim),
        "total", "functions", page, None)

    string_rows: dict[int, tuple] = {}
    duplicate_strings = 0
    skipped_space = 0
    for item in strings:
        va = _parse_va(item.get("address", ""))
        if va is None:
            skipped_space += 1
            continue
        text = str(item.get("value", ""))
        if va in string_rows:
            # Two defined strings at one address: the first is kept, the collision is counted.
            duplicate_strings += 1
            continue
        string_rows[va] = (va, SECTION, text, int(item.get("length", len(text))))

    function_rows: dict[int, tuple] = {}
    duplicate_function_addresses = 0
    name_to_start: dict[str, int] = {}
    ambiguous: set[str] = set()
    duplicate_names = 0
    for item in functions:
        start = _parse_va(item.get("address", ""))
        if start is None:
            skipped_space += 1
            continue
        name = str(item.get("name", ""))
        if start in function_rows:
            duplicate_function_addresses += 1
            continue
        function_rows[start] = (start, None, name, "ghidra:find_functions",
                                int(item.get("xref_count") or 0),
                                int(bool(item.get("is_external"))), int(bool(item.get("is_thunk"))))
        if name in name_to_start:
            # A duplicated name cannot name one function; refs from it keep NULL func_start.
            duplicate_names += 1
            ambiguous.add(name)
        else:
            name_to_start[name] = start
    for name in ambiguous:
        name_to_start.pop(name, None)

    addresses = [f"{va:08x}" for va in sorted(string_rows)]
    ref_rows: dict[tuple, tuple] = {}
    ref_total = unresolved = ambiguous_refs = dup_ref = non_address_refs = 0
    for index in range(0, len(addresses), xref_batch):
        chunk = addresses[index:index + xref_batch]
        for address, refs in _refs_for_batch(client, program, chunk, xref_limit).items():
            string_va = int(address, 16)
            for ref in refs:
                site = _parse_va(ref.get("from_address", ""))
                kind = str(ref.get("type", ""))
                if not kind:
                    raise StrmapError(f"reference for {address} without a type: {ref!r}")
                if site is None:
                    # Pseudo sources such as "Entry Point" (EXTERNAL) are not code addresses.
                    non_address_refs += 1
                    continue
                from_function = ref.get("from_function") or None
                func_start = name_to_start.get(from_function) if from_function else None
                if from_function and func_start is None:
                    if from_function in ambiguous:
                        ambiguous_refs += 1
                    else:
                        unresolved += 1
                key = (site, string_va, kind)
                if key in ref_rows:
                    dup_ref += 1
                    continue
                ref_rows[key] = (func_start, site, string_va, kind, from_function)
                ref_total += 1

    after = _token(client, program)
    if after["token"] != before["token"]:
        raise StrmapError(f"change token moved during reads: {before['token']} -> {after['token']}")
    return {
        "strings": string_rows, "functions": function_rows, "refs": list(ref_rows.values()),
        "counts": {
            "strings_total": s_total, "strings_read": len(strings), "strings_truncated": s_trunc,
            "strings_in_default_space": len(string_rows),
            "strings_duplicate_address_skipped": duplicate_strings,
            "functions_total": f_total, "functions_read": len(functions),
            "functions_in_default_space": len(function_rows),
            "functions_duplicate_address_skipped": duplicate_function_addresses,
            "functions_duplicate_names": duplicate_names,
            "refs": ref_total, "refs_duplicate_skipped": dup_ref,
            "refs_from_function_unresolved": unresolved,
            "refs_from_function_ambiguous_name": ambiguous_refs,
            "refs_non_address_source_skipped": non_address_refs,
            "non_default_space_items_skipped": skipped_space,
            "xref_batch": xref_batch, "xref_limit": xref_limit,
            "xref_calls": sum(1 for m, p, _ in client.calls if p == "/get_xrefs_to"),
        },
        "token_before": before["token"], "token_after": after["token"],
        "unsaved_changes_before": before["unsaved_changes"],
        "identity": identity, "analysis": analysis,
    }


def write_strmap(path: Path, result: dict, meta_extra: dict) -> None:
    if path.exists():
        raise StrmapError(f"refusing to overwrite existing strmap {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".sqlite.tmp")
    if tmp.exists():
        tmp.unlink()
    connection = sqlite3.connect(tmp)
    try:
        connection.executescript(SCHEMA)
        meta = {"tool": "a6700_string_index", "tool_version": TOOL_VERSION,
                "built_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "source": "ghidra list_strings + find_functions + get_xrefs_to (read-only)",
                "unset_fields": "functions.end is NULL: find_functions gives starts only",
                "string_section": SECTION, "zero_refs_note": "not proof of no references (H24)",
                "va_encoding": VA_ENCODING,
                **{k: json.dumps(v) if not isinstance(v, str) else v
                   for k, v in {**result["identity"], **result["analysis"], **result["counts"],
                                "token_before": result["token_before"],
                                "token_after": result["token_after"],
                                "unsaved_changes_before": result["unsaved_changes_before"],
                                **meta_extra}.items()}}
        connection.executemany("INSERT INTO meta VALUES (?, ?)", sorted(meta.items()))
        connection.executemany("INSERT INTO strings VALUES (?, ?, ?, ?)",
                               [(db_int(r[0]), *r[1:]) for r in
                                (result["strings"][va] for va in sorted(result["strings"]))])
        connection.executemany("INSERT INTO functions VALUES (?, ?, ?, ?, ?, ?, ?)",
                               [(db_int(r[0]), db_int(r[1]), *r[2:]) for r in
                                (result["functions"][s] for s in sorted(result["functions"]))])
        connection.executemany("INSERT INTO refs VALUES (?, ?, ?, ?, ?)",
                               [(db_int(r[0]), db_int(r[1]), db_int(r[2]), r[3], r[4]) for r in
                                sorted(result["refs"], key=lambda r: (r[2], r[1], r[3]))])
        connection.commit()
    finally:
        connection.close()
    os.replace(tmp, path)


def _program_state(client: Client, program: str, *, open_if_closed: bool, analyze: bool) -> tuple[dict, dict, bool]:
    """Returns (identity, analysis, opened_by_tool). Opens a closed program only when asked."""
    entry = _open_entry(client, program)
    opened_here = False
    analyzed_here = False
    if entry is None:
        if not open_if_closed:
            raise StrmapError(f"{program} is not open on port {client.port}; pass --open to open it")
        reply = client.post("/open_program", path=program, auto_analyze="false")
        if not reply.get("success"):
            raise StrmapError(f"open_program failed: {reply}")
        opened_here = True
        entry = _open_entry(client, program)
        if entry is None:
            raise StrmapError(f"{program} did not appear in list_open_programs after open")
        if analyze and entry.get("function_count") == 0:
            token = _token(client, program)
            if token["unsaved_changes"]:
                raise StrmapError("opened program reports unsaved changes before analysis; refusing")
            client.post("/close_program", name=program, save="false")
            reply = client.post("/open_program", path=program, auto_analyze="true")
            if not reply.get("success"):
                raise StrmapError(f"open_program with analysis failed: {reply}")
            analyzed_here = True
            entry = _open_entry(client, program)
            if entry is None:
                raise StrmapError(f"{program} missing after analysed open")
    elif analyze:
        raise StrmapError(f"{program} is already open on the server; --analyze only runs on a copy this tool opened")
    exe = entry.get("executable_path")
    ghidra_sha = ghidra_executable_sha256(client, program)
    check = executable_identity(ghidra_sha, exe, _local_copy(program, exe))
    if check["verdict"].startswith("different file"):
        print(f"warning: {program}: {check['verdict']}: Ghidra {ghidra_sha}, "
              f"local {check['local_path']} {check['local_sha256']}", file=sys.stderr)
    sha = ghidra_sha or (check["local_sha256"] if exe and Path(exe).is_file() else None)
    project = SERVER_PROJECTS.get(client.port)
    if client.port == DERIVED_PORT:
        project = (instance_info(DERIVED_PORT) or {}).get("project") or project
    identity = {"port": client.port, "project": project,
                "program_path": program, "program_name": entry.get("name"),
                "language": entry.get("language"), "image_base": entry.get("image_base"),
                "executable_path": exe, "executable_sha256": sha,
                "executable_identity": check["verdict"]}
    analysis = {"analysis_state": _analysis_state(entry.get("function_count"), analyzed_here=analyzed_here),
                "function_count_at_open": entry.get("function_count"),
                "opened_by_tool": opened_here, "analysed_by_tool": analyzed_here}
    return identity, analysis, opened_here


def build(client: Client, program: str, out_dir: Path, *, open_if_closed: bool, analyze: bool,
          max_strings: int | None, page: int, xref_batch: int, xref_limit: int) -> dict:
    identity, analysis, opened_here = _program_state(
        client, program, open_if_closed=open_if_closed, analyze=analyze)
    path = out_dir / db_name(identity["project"], program)
    if path.exists():
        raise StrmapError(f"refusing to overwrite existing strmap {path}")
    try:
        result = collect(client, program, max_strings=max_strings, page=page, xref_batch=xref_batch,
                         xref_limit=xref_limit, identity=identity, analysis=analysis)
        write_strmap(path, result, {"max_strings": max_strings if max_strings is not None else "none"})
    finally:
        if opened_here:
            _close_if_safe(client, program, analysed=analysis["analysed_by_tool"])
    return {"path": str(path), **result["counts"], **analysis, "identity": identity}


def _close_if_safe(client: Client, program: str, *, analysed: bool) -> None:
    """Close a program this tool opened. Without its own analysis, unsaved changes leave it open."""
    token = _token(client, program)
    if token["unsaved_changes"] and not analysed:
        print(f"left {program} open: unsaved changes present and not created by this tool", file=sys.stderr)
        return
    client.post("/close_program", name=program, save="false")


def summary(out_dir: Path) -> list[dict]:
    rows = []
    for path in sorted(out_dir.glob("ghidra__*.sqlite")):
        if path.name.endswith(".calls.sqlite"):  # call-graph side-car (tools.research.a6700_calls)
            continue
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            meta = dict(connection.execute("SELECT key, value FROM meta").fetchall())
            counts = {table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                      for table in ("strings", "functions", "refs")}
        finally:
            connection.close()
        rows.append({"file": path.name, "project": meta.get("project"),
                     "program_path": meta.get("program_path"), "language": meta.get("language"),
                     "image_base": meta.get("image_base"), "sha256": meta.get("executable_sha256"),
                     "analysis_state": meta.get("analysis_state"), **counts,
                     "strings_truncated": meta.get("strings_truncated")})
    return rows


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="tools.research.a6700_string_index", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="build one program's strmap from the live server")
    b.add_argument("--port", type=int, required=True, choices=sorted(SERVER_PROJECTS))
    b.add_argument("--program", required=True, help="project path, e.g. /cp/cpapp-b.bin")
    b.add_argument("--out", type=Path, default=DEFAULT_OUT)
    b.add_argument("--open", action="store_true", help="open the program if closed (analysis off)")
    b.add_argument("--analyze", action="store_true", help="auto-analyse a raw copy this tool opened")
    b.add_argument("--max-strings", type=int, default=None, help="bound the string count; truncation is recorded")
    b.add_argument("--page", type=int, default=PAGE)
    b.add_argument("--xref-batch", type=int, default=XREF_BATCH)
    b.add_argument("--xref-limit", type=int, default=XREF_LIMIT)
    s = sub.add_parser("summary", help="list the ghidra__ strmaps and their counts (read-only)")
    s.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    if args.cmd == "summary":
        print(json.dumps(summary(args.out), indent=1))
        return 0
    client = Client(args.port)
    try:
        report = build(client, args.program, args.out, open_if_closed=args.open, analyze=args.analyze,
                       max_strings=args.max_strings, page=args.page, xref_batch=args.xref_batch,
                       xref_limit=args.xref_limit)
    except StrmapError as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
