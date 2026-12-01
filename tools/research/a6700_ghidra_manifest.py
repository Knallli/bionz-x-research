"""Read-only manifest of the programs in the shared Ghidra MCP projects.

  python -m tools.research.a6700_ghidra_manifest              # write a new manifest
  python -m tools.research.a6700_ghidra_manifest --stdout     # print the JSON instead
  python -m tools.research.a6700_ghidra_manifest --offline <manifest.json> --stdout

Talks to the running GhidraMCP servers over their loopback HTTP port with GET requests to
three endpoints only: ``/get_project_info``, ``/list_open_programs`` and ``/list_project_files``
(walked recursively, one call per project folder). It never calls ``/get_metadata``, open,
import, save or close endpoints, because ``get_metadata`` opens a program on first use.

Language and image base are reported only for programs that are already open
(``list_open_programs``). Every other program gets null metadata and ``needs_open: true``.
Strmap SQLite files built by ``a6700_string_index`` (``ghidra__<project>__<path>.sqlite``) are
matched by the project and program path in their ``meta``, so two programs with the same name
(the three ``cpapp-b.bin``) stay distinct. Older ``<dir>__<name>.sqlite`` files have no meta and
are matched by bare program name, marked ``match: "name"``. Each program row also carries an
``analysis`` record: live ``function_count`` when the program is open, the state a strmap recorded
at build time when it is closed, and ``unknown`` otherwise. Closed programs are never opened here.

Fail closed: when no configured server answers, nothing is written and the exit code is 2.
A server that answers with an error or is missing is recorded as such and the exit code is 1.
``--offline`` rebuilds the manifest from the ``raw`` listings of a saved manifest, with no network.
"""
from __future__ import annotations

import argparse
import http.client
import json
import sqlite3
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

from project_paths import PROJECT_ROOT
from tools.research.ghidra_mcp import A6700_SERVERS

TOOL_VERSION = "a6700_ghidra_manifest/1"
HOST = "127.0.0.1"
TIMEOUT = 10
MAX_FOLDERS = 512
DEFAULT_SERVERS = tuple((s.port, s.name) for s in A6700_SERVERS if s.shared)
EXPECTED_PROJECTS = dict(DEFAULT_SERVERS)
STRMAP_DIR_REL = Path("artifacts") / "a6700-boot" / "analysis" / "strmap"
OUT_DIR_REL = Path("artifacts") / "a6700-boot" / "analysis" / "ghidra-manifest"
ALLOWED_PATHS = frozenset({"/get_project_info", "/list_open_programs", "/list_project_files"})


class ManifestError(RuntimeError):
    """A server answered, but not with a usable listing, or a call was refused."""


def _join(folder: str, name: str) -> str:
    """Project path of ``name`` inside ``folder``; names that are already paths are kept."""
    if name.startswith("/"):
        return name
    return folder.rstrip("/") + "/" + name


def _get(port: int, path: str, params: dict | None = None) -> dict:
    """One read-only GET; the ``data`` wrapper is removed when present (as in mcp_workspace)."""
    if path not in ALLOWED_PATHS:
        raise ManifestError(f"refusing non-listing endpoint {path}")
    query = urllib.parse.urlencode(params or {})
    connection = http.client.HTTPConnection(HOST, port, timeout=TIMEOUT)
    try:
        connection.request("GET", f"{path}?{query}" if query else path)
        response = connection.getresponse()
        body = response.read()
    finally:
        connection.close()
    if response.status != 200:
        raise ManifestError(f"HTTP {response.status} from {path} on port {port}")
    payload = json.loads(body.decode("utf-8"))
    if isinstance(payload, dict) and isinstance(payload.get("data"), dict):
        payload = payload["data"]
    if not isinstance(payload, dict):
        raise ManifestError(f"unexpected response shape from {path} on port {port}")
    return payload


def walk_project(port: int, fetch=_get) -> dict:
    """``list_project_files`` for the root and every folder below it, keyed by folder path."""
    listings: dict[str, dict] = {}
    pending = ["/"]
    while pending:
        folder = pending.pop()
        if folder in listings:
            continue
        if len(listings) >= MAX_FOLDERS:
            raise ManifestError(f"more than {MAX_FOLDERS} folders on port {port}; not walking further")
        listing = fetch(port, "/list_project_files", {"folder": folder})
        listings[folder] = listing
        for name in listing.get("folders", []):
            pending.append(_join(folder, str(name)))
    return listings


def collect_live(ports, fetch=_get) -> dict:
    """Raw listings per port. Unreachable servers get status ``unreachable``, not a guess."""
    raw: dict[str, dict] = {}
    for port in ports:
        entry = {"port": port, "status": "ok", "error": None,
                 "project_info": None, "open_programs": None, "folders": {}}
        try:
            entry["project_info"] = fetch(port, "/get_project_info")
            entry["open_programs"] = fetch(port, "/list_open_programs")
            entry["folders"] = walk_project(port, fetch)
        except OSError as error:
            entry["status"] = "unreachable" if entry["project_info"] is None else "error"
            entry["error"] = f"{type(error).__name__}: {error}"
        except (ManifestError, ValueError) as error:
            entry["status"] = "error"
            entry["error"] = str(error)
        raw[str(port)] = entry
    return raw


def load_saved_raw(path: Path) -> dict:
    """Raw listings from a saved manifest (its ``raw`` key) or from a bare raw mapping."""
    data = json.loads(path.read_text(encoding="utf-8"))
    raw = data.get("raw", data) if isinstance(data, dict) else None
    if not isinstance(raw, dict) or not raw:
        raise ManifestError(f"no raw Ghidra listings in {path}")
    return raw


def strmap_index(directory: Path) -> tuple[dict[str, list[str]], int]:
    """Program name -> strmap file names, plus the number of ``*.sqlite`` files seen."""
    index: dict[str, list[str]] = {}
    total = 0
    if not directory.is_dir():
        return index, total
    for path in sorted(directory.glob("*.sqlite")):
        total += 1
        _, separator, rest = path.name.partition("__")
        if not separator:
            continue
        index.setdefault(rest[: -len(".sqlite")], []).append(path.name)
    return index, total


_GHIDRA_META_KEYS = ("project", "program_path", "analysis_state", "function_count_at_open", "strings_total")


def ghidra_strmap_index(directory: Path) -> dict[tuple[str, str], dict]:
    """(project, program path) -> strmap file and build-time state, from the ``meta`` of each
    ``ghidra__*.sqlite`` (written by ``a6700_string_index``). Read-only; unreadable files are skipped."""
    index: dict[tuple[str, str], dict] = {}
    if not directory.is_dir():
        return index
    for path in sorted(directory.glob("ghidra__*.sqlite")):
        try:
            connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            try:
                meta = dict(connection.execute(
                    "SELECT key, value FROM meta WHERE key IN (%s)"
                    % ",".join("?" * len(_GHIDRA_META_KEYS)), _GHIDRA_META_KEYS).fetchall())
            finally:
                connection.close()
        except sqlite3.Error:
            continue
        project, program_path = meta.get("project"), meta.get("program_path")
        if not project or not program_path:
            continue
        index[(project, program_path)] = {
            "file": path.name, "analysis_state": meta.get("analysis_state"),
            "function_count": _as_int(meta.get("function_count_at_open")),
            "strings_total": _as_int(meta.get("strings_total")),
        }
    return index


def _as_int(value) -> int | None:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def _analysis_row(open_info: dict | None, built: dict | None) -> dict:
    """Analysis state of one program: live when open, else what a strmap recorded, else unknown."""
    if open_info is not None:
        count = open_info.get("function_count")
        if not isinstance(count, int):
            return {"state": "unknown", "function_count": None, "source": "list_open_programs"}
        return {"state": "analysed" if count > 0 else "raw", "function_count": count,
                "source": "list_open_programs"}
    if built is not None and built.get("analysis_state"):
        return {"state": built["analysis_state"], "function_count": built.get("function_count"),
                "source": "strmap_meta"}
    return {"state": "unknown", "function_count": None, "source": None}


def _hex_base(value) -> str | None:
    if value is None or value == "":
        return None
    try:
        return f"0x{int(str(value), 16):08x}"
    except ValueError:
        return str(value)


def _server_record(port: int, entry: dict, strmap: dict[str, list[str]],
                   ghidra: dict[tuple[str, str], dict] | None = None) -> dict:
    record = {"port": port, "expected_project": EXPECTED_PROJECTS.get(port),
              "status": entry.get("status", "error"), "error": entry.get("error"),
              "project_name": None, "project_name_matches": None,
              "reported_file_count": None, "walked_files": None, "walked_programs": None,
              "reconciled": None, "open_program_count": None, "open_not_listed": [],
              "folders": [], "programs": []}
    if record["status"] != "ok":
        return record
    info = entry.get("project_info") or {}
    name = info.get("project_name")
    record["project_name"] = name
    record["project_name_matches"] = name == record["expected_project"] if record["expected_project"] else None
    opened = {item.get("path"): item for item in (entry.get("open_programs") or {}).get("programs", [])}
    listings = entry.get("folders") or {}
    programs: list[dict] = []
    folders: list[dict] = []
    seen_paths: set[str] = set()
    for folder in sorted(listings):
        files = listings[folder].get("files", [])
        rows = []
        for item in files:
            file_name = str(item.get("name", ""))
            path = item.get("path") or _join(folder, file_name)
            seen_paths.add(path)
            is_program = item.get("content_type") == "Program"
            open_info = opened.get(path) if is_program else None
            built = (ghidra or {}).get((name, path)) if is_program else None
            if built is not None:
                # A strmap whose meta names this project and path is the only match for it.
                matches, match_by = [built["file"]], "meta"
            else:
                # Legacy strmaps have no meta: matched by bare name, which can be ambiguous.
                matches = strmap.get(file_name, []) if is_program else []
                match_by = "name" if matches else None
            rows.append({
                "name": file_name, "path": path, "folder": folder, "project": name, "port": port,
                "content_type": item.get("content_type"), "is_program": is_program,
                "open": open_info is not None,
                "language": open_info.get("language") if open_info else None,
                "image_base": _hex_base(open_info.get("image_base")) if open_info else None,
                "metadata_source": "list_open_programs" if open_info else None,
                "needs_open": is_program and open_info is None,
                "strmap": {"present": bool(matches), "files": matches, "match": match_by},
                "analysis": _analysis_row(open_info, built) if is_program else None,
            })
        programs.extend(rows)
        folders.append({"folder": folder, "files": len(rows),
                        "programs": sum(1 for row in rows if row["is_program"]),
                        "subfolders": sorted(str(name) for name in listings[folder].get("folders", []))})
    walked = len(programs)
    reported = info.get("file_count")
    record.update(
        reported_file_count=reported if isinstance(reported, int) else None,
        walked_files=walked,
        walked_programs=sum(1 for row in programs if row["is_program"]),
        reconciled=(reported == walked) if isinstance(reported, int) else None,
        open_program_count=len(opened),
        open_not_listed=sorted(path for path in opened if path not in seen_paths),
        folders=folders,
        programs=programs,
    )
    return record


def build_manifest(raw: dict, *, strmap_dir: Path, generated: str) -> dict:
    """Manifest from raw listings only (no network), so live and offline runs share one path."""
    strmap, sqlite_total = strmap_index(strmap_dir)
    ghidra = ghidra_strmap_index(strmap_dir)
    servers = [_server_record(int(key), raw[key], strmap, ghidra) for key in sorted(raw, key=int)]
    ok = [server for server in servers if server["status"] == "ok"]
    matched = sum(1 for server in ok for row in server["programs"] if row["strmap"]["present"])
    states: dict[str, int] = {}
    for server in ok:
        for row in server["programs"]:
            if row.get("analysis"):
                state = row["analysis"]["state"]
                states[state] = states.get(state, 0) + 1
    return {
        "tool": TOOL_VERSION,
        "generated_utc": generated,
        "read_only": True,
        "endpoints": sorted(ALLOWED_PATHS),
        "strmap": {"dir": str(strmap_dir), "sqlite_files": sqlite_total,
                   "ghidra_meta_files": len(ghidra), "matched_program_rows": matched},
        "servers": servers,
        "totals": {
            "servers_requested": len(servers),
            "servers_ok": len(ok),
            "walked_files": sum(server["walked_files"] for server in ok),
            "walked_programs": sum(server["walked_programs"] for server in ok),
            "reported_file_count": sum(server["reported_file_count"] or 0 for server in ok),
            "program_analysis_states": dict(sorted(states.items())),
        },
        "raw": raw,
    }


def write_new(path: Path, text: str) -> None:
    """Create ``path`` and fail if it exists; a manifest is never overwritten."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        handle.write(text)


def summary_table(manifest: dict) -> str:
    lines = [f"{'port':<6}{'project':<20}{'status':<12}{'reported':>9}{'walked':>8}"
             f"{'programs':>9}{'open':>6}{'reconciled':>12}"]
    for server in manifest["servers"]:
        lines.append(f"{server['port']:<6}{str(server['project_name'] or '-'):<20}"
                     f"{server['status']:<12}{str(server['reported_file_count'] or '-'):>9}"
                     f"{str(server['walked_files'] if server['walked_files'] is not None else '-'):>8}"
                     f"{str(server['walked_programs'] if server['walked_programs'] is not None else '-'):>9}"
                     f"{str(server['open_program_count'] if server['open_program_count'] is not None else '-'):>6}"
                     f"{str(server['reconciled'] if server['reconciled'] is not None else '-'):>12}")
        for folder in server["folders"]:
            lines.append(f"    {folder['folder']:<40} files {folder['files']:>4}  programs {folder['programs']:>4}"
                         f"  subfolders {len(folder['subfolders'])}")
    totals = manifest["totals"]
    lines.append(f"totals: servers ok {totals['servers_ok']}/{totals['servers_requested']}, "
                 f"walked files {totals['walked_files']}, walked programs {totals['walked_programs']}, "
                 f"reported file_count sum {totals['reported_file_count']}")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, action="append", dest="ports", default=None,
                        help="server port to query; repeat to override the default 8089, 8090, 8091")
    parser.add_argument("--offline", metavar="MANIFEST", default="",
                        help="rebuild from the raw listings of a saved manifest; no network")
    parser.add_argument("--stdout", action="store_true", help="print the JSON instead of writing a file")
    args = parser.parse_args(argv)
    generated = datetime.now(timezone.utc)
    try:
        if args.offline:
            raw = load_saved_raw(Path(args.offline))
            source = f"offline:{args.offline}"
        else:
            ports = args.ports or [port for port, _ in DEFAULT_SERVERS]
            raw = collect_live(ports)
            if all(entry["status"] == "unreachable" for entry in raw.values()):
                print("error: no Ghidra MCP server answers on " + ", ".join(
                    f"{HOST}:{port}" for port in ports) + "; start one with "
                    "`python -m tools.research.ghidra_mcp start`. Nothing written.", file=sys.stderr)
                return 2
            source = "live"
        manifest = build_manifest(raw, strmap_dir=PROJECT_ROOT / STRMAP_DIR_REL,
                                  generated=generated.isoformat(timespec="seconds"))
        manifest["source"] = source
        text = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
        if args.stdout:
            sys.stdout.write(text)
        else:
            path = PROJECT_ROOT / OUT_DIR_REL / f"{generated.strftime('%Y%m%dT%H%M%SZ')}.json"
            write_new(path, text)
            print(f"wrote {path}")
            print(summary_table(manifest))
            matched = manifest["strmap"]["matched_program_rows"]
            if matched:
                print(f"strmap hint: {matched} program row(s) have a strmap; query them with "
                      "`python -m tools.research.a6700_strmap search <text>` (or `programs`)")
    except (OSError, ManifestError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    failed = [server for server in manifest["servers"] if server["status"] != "ok"]
    if failed:
        print("warning: not ok: " + ", ".join(f"port {server['port']} ({server['status']})"
                                              for server in failed), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
