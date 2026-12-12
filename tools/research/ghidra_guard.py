"""Read-only guard in front of a shared headless GhidraMCP server (F-118).

The GhidraMCP server (external: ``artifacts/tools/ghidra-mcp``, not part of this repository) opens
programs read-write and serves save and edit tools. The shared A6700 projects on ports 8089-8092 must
never be changed by an agent, so ``ghidra_mcp start`` runs the Java server on an internal port
(``port + BACKEND_OFFSET``, bound to 127.0.0.1) and this guard on the public port. The guard forwards a
request only when the server's own ``/mcp/schema`` classifies the path as read-only
(``read_only: true``), or the path is one of the session paths in :data:`ALLOW_EXTRA` (opening or
switching a program changes nothing on disk while every save and edit is refused). Every other path,
including ``save_program``, ``save_all_programs``, ``exit_ghidra`` and all edit tools, gets HTTP 403
with a message. Unknown paths are refused (fail closed).

Stays in Python: a small stdlib HTTP forwarder; no hot path.

    python -m tools.research.ghidra_guard --listen 8089 --backend 9089
"""
from __future__ import annotations

import argparse
import http.client
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Iterable, Optional
from urllib.parse import urlsplit

BACKEND_OFFSET = 1000
#: Paths that change only the server session, never the project on disk.
ALLOW_EXTRA = frozenset({"/open_program", "/close_program", "/switch_program"})
#: Pure address or name lookups that some schemas mark ``read_only`` wrongly or omit (F-148).
ALLOW_LOOKUPS = frozenset({"/get_function_containing", "/get_function_by_address"})
#: Script tools, forwarded only with ``--allow-scripts`` (``ghidra_mcp start --allow-scripts``).
#: A script can change the program in the server's memory; ``save_program`` stays refused, so the
#: guard still keeps the project on disk unchanged unless the script itself saves. Scripts on a
#: shared port must therefore be queries (batch xrefs, listings), never edits or saves.
SCRIPT_PATHS = frozenset({"/run_script_inline", "/run_ghidra_script"})
#: Meta paths the bridge needs before it knows the schema.
ALLOW_META_PREFIX = ("/mcp/",)
ALLOW_META = frozenset({"/check_connection", "/list_projects", "/"})
HOP_HEADERS = {"connection", "keep-alive", "transfer-encoding", "te", "trailer", "upgrade",
               "proxy-authorization", "proxy-authenticate", "host", "content-length"}


def read_only_paths(schema: dict) -> set:
    """Paths the server's ``/mcp/schema`` marks ``read_only: true``."""
    data = schema.get("data", schema) if isinstance(schema, dict) else schema
    tools = data.get("tools", []) if isinstance(data, dict) else data
    return {t["path"] for t in tools or [] if isinstance(t, dict) and t.get("read_only") is True
            and isinstance(t.get("path"), str)}


def refusal(path: str, allowed: Iterable[str]) -> Optional[str]:
    """None when the guard forwards ``path``, else the refusal message."""
    path = urlsplit(path).path or "/"
    if path in ALLOW_META or path.startswith(ALLOW_META_PREFIX) or path in ALLOW_EXTRA \
            or path in ALLOW_LOOKUPS or path in allowed:
        return None
    return (f"refused by the read-only guard (F-118): {path} is not a read-only tool of this shared "
            "Ghidra project; saves and edits are not allowed on the shared ports 8089-8092. Work on a "
            "derived copy (python -m tools.research.annotations / derived_ghidra) or start a private "
            "server with: python -m tools.research.ghidra_mcp start --port <free port> --writable")


class Guard:
    def __init__(self, backend_port: int, backend_host: str = "127.0.0.1", allow_scripts: bool = False):
        self.backend = (backend_host, backend_port)
        self.allow_scripts = allow_scripts
        self._allowed: Optional[set] = None
        self._lock = threading.Lock()

    def allowed(self) -> set:
        with self._lock:
            if self._allowed is None:
                status, body, _ = self.forward("GET", "/mcp/schema", b"", {})
                if status != 200:
                    return set()          # not loaded yet: only meta paths pass, retry next request
                self._allowed = read_only_paths(json.loads(body.decode("utf-8", errors="replace")))
            return self._allowed | SCRIPT_PATHS if self.allow_scripts else self._allowed

    def forward(self, method: str, path: str, body: bytes, headers: dict):
        conn = http.client.HTTPConnection(*self.backend, timeout=3600)
        try:
            conn.request(method, path, body=body or None, headers=headers)
            resp = conn.getresponse()
            return resp.status, resp.read(), resp.getheaders()
        finally:
            conn.close()


def make_handler(guard: Guard):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _handle(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            why = refusal(self.path, guard.allowed())
            if why is not None:
                self._send(403, why.encode("utf-8"), [("Content-Type", "text/plain; charset=utf-8")])
                return
            headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP_HEADERS}
            try:
                status, data, resp_headers = guard.forward(self.command, self.path, body, headers)
            except OSError as exc:
                self._send(502, f"ghidra_guard: backend {guard.backend} unreachable: {exc}".encode(),
                           [("Content-Type", "text/plain; charset=utf-8")])
                return
            self._send(status, data, [(k, v) for k, v in resp_headers if k.lower() not in HOP_HEADERS])

        def _send(self, status: int, data: bytes, headers) -> None:
            self.send_response(status)
            for k, v in headers:
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = do_PUT = do_DELETE = _handle

        def log_message(self, fmt, *args):  # quiet: refusals are returned to the caller
            pass

    return Handler


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--listen", type=int, required=True)
    parser.add_argument("--backend", type=int, required=True)
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--allow-scripts", action="store_true",
                        help="also forward run_script_inline and run_ghidra_script (query scripts only)")
    args = parser.parse_args(argv)
    server = ThreadingHTTPServer((args.bind, args.listen),
                                 make_handler(Guard(args.backend, allow_scripts=args.allow_scripts)))
    print(f"ghidra_guard: {args.bind}:{args.listen} -> 127.0.0.1:{args.backend} (read-only"
          f"{', scripts forwarded' if args.allow_scripts else ''})", flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
