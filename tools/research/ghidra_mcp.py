"""Cross-platform launcher for the shared headless GhidraMCP server.

  python -m tools.research.ghidra_mcp env
  python -m tools.research.ghidra_mcp command --project ~/ghidra-projects/a6700-headless.gpr
  python -m tools.research.ghidra_mcp start  --project ~/ghidra-projects/a6700-headless.gpr
  python -m tools.research.ghidra_mcp status --port 8089
  python -m tools.research.ghidra_mcp stop   --port 8089
  python -m tools.research.ghidra_mcp headless-import --file <binary> --project-dir <dir> --project-name <name>

It replaces the former host-specific ``artifacts/tools/ghidra-mcp/run-headless*.sh``
scripts: the Ghidra home, Java, jar and project paths come from
:func:`project_paths.host_config`, and the pid/log files are written to the
non-synced host state directory so a machine hand-off never carries a stale pid.
Only ``start``/``stop`` mutate anything; ``env`` and ``command`` are read-only.
``headless-import`` prints the analyzeHeadless command and only runs it with ``--run``.

F-118: the shared registry ports (8089-8092) are always started behind
``tools.research.ghidra_guard``: Java listens on ``port + 1000`` (127.0.0.1) and the guard on the
public port forwards only paths the server's ``/mcp/schema`` marks read-only (plus open, close and
switch program), so saves and edits of the shared projects are refused. ``--writable`` is accepted
only for a private server on another port. ``status --all`` shows ``guard on|OFF`` per port; a
server started before this change shows ``OFF`` until it is restarted (when no one else uses it).
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import urllib.request

from project_paths import PROJECT_ROOT, host_config, host_platform, host_state_dir
from tools.research.host_check import BOOTSTRAP_HINT, port_is_free

DEFAULT_PORT = 8089
DEFAULT_BIND = "127.0.0.1"
DEFAULT_HEAP = "4g"
DEFAULT_PROJECT = "a6700-headless.gpr"


@dataclass(frozen=True)
class Server:
    """One A6700 headless GhidraMCP server: its port, project file and start options."""

    port: int
    project: str  # project file under the host's ghidra_projects root
    program: str = ""  # program opened at start ("" = none)
    heap: str = DEFAULT_HEAP
    role: str = ""
    shared: bool = True  # part of the standing trio that every session expects

    @property
    def name(self) -> str:
        return self.project.removesuffix(".gpr")


# The single source of truth for which program lives on which port. The preflight, the
# readiness check, the program manifest, the strmap builder and the MCP client config
# all read this table; change a port or a project here only.
A6700_SERVERS = (
    Server(8089, "a6700-headless.gpr", "", "4g",
           "147 programs: /cp/cpapp-b.bin, im.elf, kernel, 120 .ko, libraries"),
    Server(8090, "a6700-appfw-full.gpr", "appFw.so", "5g", "/appFw.so fully analysed"),
    Server(8091, "a6700-cp.gpr", "cpapp-b.bin", "3g", "/cpapp-b.bin, CP image (ARM/Thumb)"),
    Server(8092, "a6700-cp-loader.gpr", "loader_spi.bin", DEFAULT_HEAP,
           "AArch64 CP loaders (on demand)", shared=False),
)


def server_for(port: int) -> Server | None:
    return next((s for s in A6700_SERVERS if s.port == port), None)
# Generic ARMv8.5-A LE (Ghidra AARCH64.ldefs, cspec AARCH64.cspec). Not AARCH64:LE:64:AppleSilicon,
# which adds Apple AMX extensions and the Apple cspec (AppleSilicon.ldefs); the A6700 Linux
# binaries are plain AArch64 ELF. The v8A import is verified (E9318); the choice over AppleSilicon
# is inferred from the language definitions.
DEFAULT_PROCESSOR = "AARCH64:LE:64:v8A"
LARGE_PROGRAM_BYTES = 64 * 1024 * 1024
JAR_RELATIVE = Path("artifacts") / "tools" / "ghidra-mcp" / "src" / "target" / "GhidraMCP-7.1.0.jar"
MAIN_CLASS = "com.xebyte.headless.GhidraMCPHeadlessServer"
_JAVA_ENV = "A6400_GHIDRA_MCP_JAVA"
_JAR_ENV = "A6400_GHIDRA_MCP_JAR"
_HEADLESS_NAME = "analyzeHeadless.bat" if os.name == "nt" else "analyzeHeadless"


def _executable(path: str) -> str | None:
    candidate = Path(path)
    if candidate.is_file():
        return str(candidate)
    return shutil.which(path)


def _jdk_locations(platform: str) -> list[tuple[Path, str]]:
    """(directory, glob) pairs whose children may be a JDK home with ``bin/java``."""
    if platform == "macos":
        return [(Path("/opt/homebrew/opt"), "openjdk*"), (Path("/usr/local/opt"), "openjdk*")]
    if platform in ("linux", "wsl"):
        return [(Path("/usr/lib/jvm"), "*")]
    if platform == "windows":
        programs = Path(os.environ.get("ProgramFiles") or r"C:\Program Files")
        return [(programs / "Java", "jdk*"), (programs / "Eclipse Adoptium", "jdk*"),
                (programs / "Microsoft", "jdk*")]
    return []


def installed_jdks(platform: str = "") -> list[str]:
    """Java launchers under the usual JDK install roots for ``platform``, newest first.

    Unversioned directories sort first (for example Homebrew's plain ``openjdk``).
    """
    platform = platform or host_platform()
    launcher = "java.exe" if platform == "windows" else "java"
    found: list[tuple[int, str]] = []
    for root, pattern in _jdk_locations(platform):
        if not root.is_dir():
            continue
        for directory in root.glob(pattern):
            if found_java := _executable(str(directory / "bin" / launcher)):
                match = re.search(r"(\d+)", directory.name)
                found.append((int(match.group(1)) if match else 999, found_java))
    return [path for _, path in sorted(found, key=lambda item: item[0], reverse=True)]


def resolve_java(config: dict, override: str = "") -> str | None:
    """First usable Java launcher.

    An explicit ``override``/``A6400_GHIDRA_MCP_JAVA`` always wins. On macOS the
    Homebrew JDKs (newest first) come before ``JAVA_HOME``/``PATH`` because the
    Homebrew default ``openjdk@17`` is too old for Ghidra 12. Elsewhere ``JAVA_HOME``
    wins, matching the pinned REA toolchain, and the JDKs under the system roots
    (``/usr/lib/jvm``, ``%ProgramFiles%``) are only a fallback when nothing is found first.
    """
    for candidate in (override, os.environ.get(_JAVA_ENV, "")):
        if candidate and (found := _executable(candidate)):
            return found
    java_home = Path(os.environ["JAVA_HOME"]) / "bin" / ("java.exe" if os.name == "nt" else "java") \
        if os.environ.get("JAVA_HOME") else None
    platform = config.get("platform") or host_platform()
    ordered: list[str | None] = []
    if platform == "macos":
        ordered += installed_jdks(platform)
        ordered.append(str(java_home) if java_home else None)
        ordered.append(shutil.which("java"))
    else:
        ordered.append(str(java_home) if java_home else None)
        ordered.append(os.environ.get("JAVA", ""))
        ordered.append(shutil.which("java"))
        ordered += installed_jdks(platform)
    for candidate in ordered:
        if candidate and (found := _executable(candidate)):
            return found
    return _executable("java")


JAVA_FALLBACK_MIN = 21  # used only when the Ghidra install does not declare a minimum
_JAVA_MIN_RE = re.compile(r"^application\.java\.min\s*=\s*(\d+)\s*$", re.MULTILINE)


def ghidra_java_min(ghidra_home: str | Path | None) -> int:
    """Minimum JDK feature release declared by ``<ghidra_home>/Ghidra/application.properties``.

    Ghidra 12.2 declares ``application.java.min=25``; the fallback applies only when the
    file is missing or unreadable, or does not declare the key.
    """
    if not ghidra_home:
        return JAVA_FALLBACK_MIN
    properties = Path(ghidra_home).expanduser() / "Ghidra" / "application.properties"
    try:
        text = properties.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return JAVA_FALLBACK_MIN
    match = _JAVA_MIN_RE.search(text)
    return int(match.group(1)) if match else JAVA_FALLBACK_MIN


def resolve_jar(override: str = "") -> Path:
    for candidate in (override, os.environ.get(_JAR_ENV, "")):
        if candidate:
            return Path(candidate).expanduser()
    return PROJECT_ROOT / JAR_RELATIVE


DERIVED_PORT = 8093  # suggested port for a derived annotation project (annotations build)


def resolve_project(config: dict, project: str = "") -> Path:
    """A project path; a bare file name (``a6700-cp.gpr``) is taken from ``ghidra_projects``;
    ``derived:<program>`` is the latest derived annotation project (``annotations build``)."""
    if project.startswith("derived:"):
        from tools.research import annotations
        record = annotations.read_latest(PROJECT_ROOT, project.split(":", 1)[1])
        if record is None:
            raise SystemExit(f"error: no derived project for {project}; run annotations build")
        return Path(record["gpr"])
    root = Path(config.get("ghidra_projects") or str(Path.home() / "ghidra-projects")).expanduser()
    if project:
        path = Path(project).expanduser()
        return path if len(path.parts) > 1 or path.is_absolute() else root / path
    return root / DEFAULT_PROJECT


def instance_info(port: int, timeout: float = 2.0) -> dict | None:
    """``/mcp/instance_info`` of a listening server (read-only; opens no program), else None."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/mcp/instance_info",
                                    timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8", errors="replace"))
    except (OSError, ValueError):
        return None
    if isinstance(data, dict) and isinstance(data.get("data"), dict):
        data = data["data"]
    return data if isinstance(data, dict) else None


def classpath(ghidra_home: Path, jar: Path) -> str:
    """Ghidra runtime jars + the GhidraMCP jar, joined with the host separator."""
    entries = [str(jar)]
    for sub in ("Framework", "Features", "Processors"):
        for directory in sorted((ghidra_home / "Ghidra" / sub).glob("*/lib")):
            entries.extend(str(lib) for lib in sorted(directory.glob("*.jar")))
    return os.pathsep.join(entries)


def build_command(config: dict, *, java: str, jar: Path, project: Path, program: str = "",
                  port: int = DEFAULT_PORT, bind: str = DEFAULT_BIND,
                  heap: str = DEFAULT_HEAP) -> list[str]:
    """Full java argv for the headless server (no existence checks; see start)."""
    ghidra_home = Path(config["ghidra_home"]).expanduser()
    command = [
        java, f"-Xmx{heap}", "-XX:+UseG1GC",
        f"-Dghidra.home={ghidra_home}",
        "-Dapplication.name=GhidraMCP",
        "-classpath", classpath(ghidra_home, jar),
        MAIN_CLASS, "--bind", bind, "--port", str(port),
        "--project", str(project),
    ]
    if program:
        command += ["--program", program]
    return command


def state_files(port: int) -> tuple[Path, Path]:
    directory = host_state_dir(PROJECT_ROOT)
    return directory / f"ghidra-mcp-{port}.pid", directory / f"ghidra-mcp-{port}.log"


def read_pid(port: int) -> int | None:
    pid_file, _ = state_files(port)
    try:
        return int(pid_file.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def _windows_task_listed(pid: int) -> bool:
    """True when ``tasklist`` lists ``pid``; a failed query counts as alive (fail closed)."""
    try:
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"],
                             capture_output=True, timeout=15, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return True
    # Decode leniently: tasklist output follows the console code page and may not be UTF-8.
    return f'"{pid}"' in (out or b"").decode("utf-8", errors="replace")


def process_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        # On Windows os.kill(pid, 0) is not a probe: signal 0 is CTRL_C_EVENT.
        return _windows_task_listed(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def server_defaults(args) -> None:
    """Fill --project/--program/--heap from the A6700 registry for a known --port.

    An explicit --project wins and then takes no registry program; an unknown port keeps
    the historical defaults (a6700-headless, no program, 4g).
    """
    srv = server_for(args.port)
    if args.port == DERIVED_PORT and not args.project:
        # Rec 3 loop: the derived port serves the latest derived CP build by default.
        args.project = "derived:cp"
        args.program = args.program or "cpapp-b.bin"
    if srv is not None and not args.project:
        args.project = srv.project
        args.program = args.program or srv.program
    if not getattr(args, "heap", None):
        args.heap = srv.heap if srv is not None else DEFAULT_HEAP


def start(args) -> int:
    if getattr(args, "all", False):
        return start_all(args)
    server_defaults(args)
    config = host_config()
    if not config.get("ghidra_home"):
        print(f"error: GHIDRA_HOME / host_config ghidra_home is unset; run {BOOTSTRAP_HINT}",
              file=sys.stderr)
        return 2
    ghidra_home = Path(config["ghidra_home"]).expanduser()
    if not ghidra_home.is_dir():
        print(f"error: Ghidra home not found: {ghidra_home}", file=sys.stderr)
        return 2
    jar = resolve_jar(args.jar)
    if not jar.is_file():
        print(f"error: GhidraMCP jar not found: {jar}", file=sys.stderr)
        return 2
    java = resolve_java(config, args.java)
    if not java:
        print("error: no Java found; set JAVA_HOME or A6400_GHIDRA_MCP_JAVA", file=sys.stderr)
        return 2
    project = resolve_project(config, args.project)
    if not project.exists():
        print(f"error: Ghidra project not found: {project}", file=sys.stderr)
        return 2
    if read_pid(args.port) and process_alive(read_pid(args.port)):
        print(f"error: a server for port {args.port} is already running (pid {read_pid(args.port)})",
              file=sys.stderr)
        return 2
    if not port_is_free(args.port):
        print(f"error: port {args.port} is already in use (status --all names the project)",
              file=sys.stderr)
        return 2

    guarded = is_guarded_port(args.port)
    if guarded and getattr(args, "writable", False):
        print(f"error: port {args.port} serves a shared project and is always read-only (F-118); "
              "start a private server on another port for --writable", file=sys.stderr)
        return 2
    java_port = guard_backend_port(args.port) if guarded else args.port
    java_bind = "127.0.0.1" if guarded else args.bind
    if guarded and not port_is_free(java_port):
        print(f"error: guard backend port {java_port} is already in use", file=sys.stderr)
        return 2

    pid_file, log_file = state_files(args.port)
    command = build_command(config, java=java, jar=jar, project=project,
                            program=args.program, port=java_port, bind=java_bind, heap=args.heap)
    # The derived port's backend (127.0.0.1 only) runs scripts for `annotations add/apply/drift`;
    # agents reach it only through the read-only guard, which refuses script and edit paths.
    scripts = getattr(args, "allow_scripts", False)
    extra_env = {"GHIDRA_MCP_ALLOW_SCRIPTS": "1"} if args.port == DERIVED_PORT or scripts else None
    process = _spawn(command, log_file, extra_env)
    pid_file.write_text(f"{process.pid}\n", encoding="utf-8")
    print(f"started pid {process.pid} on {java_bind}:{java_port}")
    if guarded:
        guard = _spawn([sys.executable, "-m", "tools.research.ghidra_guard", "--listen", str(args.port),
                        "--backend", str(java_port), "--bind", args.bind]
                       + (["--allow-scripts"] if scripts and args.port != DERIVED_PORT else []), log_file)
        guard_pid_file(args.port).write_text(f"{guard.pid}\n", encoding="utf-8")
        print(f"read-only guard pid {guard.pid} on {args.bind}:{args.port} -> {java_port} (F-118: saves and "
              "edits refused)")
    print(f"log  {log_file}")
    return 0


#: F-118: the shared registry ports are served through tools.research.ghidra_guard (read-only).
def is_guarded_port(port: int) -> bool:
    """Shared ports (F-118) and the derived port: its only write path is the ledger apply
    (`annotations add`/`apply`), which talks to the 127.0.0.1 backend, never the guard."""
    return server_for(port) is not None or port == DERIVED_PORT


def guard_backend_port(port: int) -> int:
    from tools.research.ghidra_guard import BACKEND_OFFSET
    return port + BACKEND_OFFSET


def guard_running(port: int) -> bool:
    try:
        pid = int(guard_pid_file(port).read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return False
    return process_alive(pid)


def guard_pid_file(port: int) -> Path:
    return host_state_dir(PROJECT_ROOT) / f"ghidra-guard-{port}.pid"


def _spawn(command: list[str], log_file: Path, extra_env: dict | None = None) -> subprocess.Popen:
    kwargs = {"stdout": log_file.open("a", encoding="utf-8"), "stderr": subprocess.STDOUT,
              "stdin": subprocess.DEVNULL, "cwd": str(PROJECT_ROOT)}
    if extra_env:
        kwargs["env"] = dict(os.environ, **extra_env)
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen(command, **kwargs)


def stop(args) -> int:
    try:
        gpid = int(guard_pid_file(args.port).read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        gpid = None
    if gpid and process_alive(gpid):
        try:
            os.kill(gpid, 15)
            print(f"signalled guard pid {gpid}")
        except OSError as error:
            print(f"warning: could not signal guard pid {gpid}: {error}", file=sys.stderr)
    pid = read_pid(args.port)
    if not pid or not process_alive(pid):
        print(f"no running server registered for port {args.port}")
        return 0
    try:
        os.kill(pid, 15)
    except OSError as error:
        print(f"error: could not signal pid {pid}: {error}", file=sys.stderr)
        return 2
    print(f"signalled pid {pid}")
    return 0


def start_all(args) -> int:
    """Start every shared registry server whose port is free; leave running ones alone."""
    worst = 0
    for srv in A6700_SERVERS:
        if not srv.shared:
            continue
        if not port_is_free(srv.port):
            print(f"{srv.port}: already listening, left alone")
            continue
        child = argparse.Namespace(port=srv.port, project="", program="", heap="",
                                   java=args.java, jar=args.jar, bind=args.bind, all=False,
                                   writable=False)
        print(f"{srv.port}: starting {srv.project}")
        worst = max(worst, start(child))
    # Rec 3 loop: the latest derived CP build (agents read the current ledger knowledge).
    from tools.research import annotations
    if annotations.read_latest(PROJECT_ROOT, "cp") is not None:
        if port_is_free(DERIVED_PORT):
            print(f"{DERIVED_PORT}: starting derived:cp")
            child = argparse.Namespace(port=DERIVED_PORT, project="", program="", heap="",
                                       java=args.java, jar=args.jar, bind=args.bind, all=False,
                                       writable=False)
            worst = max(worst, start(child))
        else:
            print(f"{DERIVED_PORT}: already listening, left alone")
    return worst


def status_rows(servers=A6700_SERVERS, info=None) -> list[dict]:
    """One row per registry server: listening state and the project it actually serves."""
    query = info or instance_info
    rows = []
    for srv in servers:
        data = query(srv.port)
        served = (data or {}).get("project")
        if data is None:
            state = "down" if srv.shared else "off (on demand)"
        elif served == srv.name:
            state = "ok"
        else:
            state = f"WRONG PROJECT {served!r}"
        rows.append({"port": srv.port, "expected": srv.name, "served": served,
                     "pid": (data or {}).get("pid"), "state": state, "role": srv.role,
                     "guard": guard_running(srv.port) if data is not None else None})
    return rows


def status(args) -> int:
    if getattr(args, "all", False):
        rows = status_rows()
        for row in rows:
            guard = {True: "guard on", False: "guard OFF", None: ""}[row.get("guard")]
            print(f"{row['port']}  {row['state']:<16} {row['expected']:<18} "
                  f"pid {row['pid'] or '-':<7} {guard:<9} {row['role']}")
        for line in derived_status_lines():
            print(line)
        bad = [r for r in rows if r["state"] not in ("ok", "off (on demand)")]
        return 1 if bad else 0
    pid = read_pid(args.port)
    alive = bool(pid and process_alive(pid))
    free = port_is_free(args.port)
    _, log_file = state_files(args.port)
    print(f"pid       {pid if alive else 'none'}")
    print(f"port      {args.port} {'free' if free else 'in use'}")
    print(f"log       {log_file}")
    return 0 if (alive or free) else 1


def derived_status_lines(info=None) -> list[str]:
    """Derived annotation projects (read-only Rec 3 copies) and whether DERIVED_PORT serves one."""
    from tools.research import annotations
    try:
        lines = annotations.status_lines(PROJECT_ROOT)
    except Exception as exc:  # status must never fail on a ledger problem
        return [f"derived   unavailable: {exc}"]
    data = (info or instance_info)(DERIVED_PORT)
    served = (data or {}).get("project")
    lines.append(f"{DERIVED_PORT}  {'ok' if served else 'off (on demand)':<16} derived project "
                 f"{served or '-'} (start: ghidra_mcp start --port {DERIVED_PORT})")
    latest = annotations.read_latest(PROJECT_ROOT, "cp")
    if served and latest and served != latest["project_name"]:
        lines.append(f"{DERIVED_PORT}  STALE: serves {served}, latest is {latest['project_name']}; "
                     f"refresh: python -m tools.research.ghidra_mcp stop --port {DERIVED_PORT} && "
                     f"python -m tools.research.ghidra_mcp start --port {DERIVED_PORT}")
    return lines


def env_report(args) -> int:
    server_defaults(args)
    config = host_config()
    jar = resolve_jar(args.jar)
    java = resolve_java(config, args.java) or ""
    project = resolve_project(config, args.project)
    report = {
        "platform": config["platform"],
        "ghidra_home": config["ghidra_home"] or None,
        "ghidra_home_exists": bool(config["ghidra_home"]) and Path(config["ghidra_home"]).is_dir(),
        "java": java or None,
        "java_min": ghidra_java_min(config["ghidra_home"]),
        "jar": str(jar),
        "jar_exists": jar.is_file(),
        "project": str(project),
        "project_exists": project.exists(),
        "state_dir": config["state_dir"],
    }
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for key, value in report.items():
            print(f"{key:<18} {value}")
    return 0


def command_report(args) -> int:
    server_defaults(args)
    config = host_config()
    command = build_command(config, java=resolve_java(config, args.java) or "java",
                            jar=resolve_jar(args.jar), project=resolve_project(config, args.project),
                            program=args.program, port=args.port, bind=args.bind, heap=args.heap)
    if args.json:
        print(json.dumps(command, indent=2))
    else:
        print(display_command(command))
    return 0


def display_command(argv: list[str]) -> str:
    """argv rendered for the host shell: cmd-style quoting on Windows, POSIX quoting elsewhere."""
    return subprocess.list2cmdline(argv) if os.name == "nt" else shlex.join(argv)


def resolve_analyze_headless(config: dict) -> Path:
    if not config.get("ghidra_home"):
        raise ValueError(f"GHIDRA_HOME / host_config ghidra_home is unset; run {BOOTSTRAP_HINT}")
    return Path(config["ghidra_home"]).expanduser() / "support" / _HEADLESS_NAME


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tracked_paths(root: Path, relative: Path) -> list[str] | None:
    """Git-tracked files under ``relative``; None when git cannot answer (fail closed)."""
    try:
        result = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--", str(relative)],
                                capture_output=True, text=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return [name for name in result.stdout.split("\0") if name]


def check_project_dir(root: Path, target: Path) -> str:
    """Refusal reason for a resolved project directory, or '' when it may be written.

    Outside the repository anything goes. Inside it only ``artifacts/`` is writable,
    and only while no git-tracked path lies under the target.
    """
    repo = root.resolve()
    artifacts = (repo / "artifacts").resolve()
    if target != repo and repo not in target.parents:
        return ""
    if target != artifacts and artifacts not in target.parents:
        return f"refusing project dir inside the repository outside artifacts/: {target}"
    tracked = tracked_paths(repo, target.relative_to(repo))
    if tracked is None:
        return f"cannot verify that no tracked paths exist under {target}; refusing"
    if tracked:
        return f"refusing project dir that contains git-tracked paths: {tracked[0]}"
    return ""


def plan_headless_import(config: dict, *, source_file: str, project_dir: str, project_name: str,
                         sha256: str = "", processor: str = DEFAULT_PROCESSOR,
                         analysis: bool | None = None, max_cpu: int = 0, timeout: int = 0,
                         post_script: str = "", script_args: list[str] | tuple = (),
                         overwrite: bool = False, java: str = "") -> tuple[list[str], dict]:
    """analyzeHeadless argv and environment, or ValueError naming the refusal.

    Nothing is executed or written here. Auto-analysis defaults to off for programs of
    ``LARGE_PROGRAM_BYTES`` or more. Without ``overwrite`` the import is never given
    ``-overwrite``, so analyzeHeadless keeps any existing program of the same name.
    """
    source = Path(source_file).expanduser().resolve()
    if not source.is_file():
        raise ValueError(f"import file not found: {source}")
    if sha256:
        actual = sha256_file(source)
        if actual != sha256.strip().lower():
            raise ValueError(f"sha256 mismatch for {source}: expected {sha256}, got {actual}")
    if not project_name or project_name in (".", "..") or "/" in project_name or "\\" in project_name:
        raise ValueError(f"project name must be a plain name, got {project_name!r}")
    target = Path(project_dir).expanduser().resolve()
    reason = check_project_dir(Path(config.get("repo_root") or PROJECT_ROOT), target)
    if reason:
        raise ValueError(reason)
    if max_cpu < 0 or timeout < 0:
        raise ValueError("--max-cpu and --timeout must be >= 0")
    if script_args and not post_script:
        raise ValueError("--script-arg requires --post-script")
    analyze = resolve_analyze_headless(config)
    if not analyze.is_file():
        raise ValueError(f"analyzeHeadless not found: {analyze}")
    java_path = resolve_java(config, java)
    if not java_path:
        raise ValueError("no Java found; set JAVA_HOME or A6400_GHIDRA_MCP_JAVA")

    if analysis is None:
        analysis = source.stat().st_size < LARGE_PROGRAM_BYTES
    argv = [str(analyze), str(target), project_name, "-import", str(source),
            "-processor", processor]
    if not analysis:
        argv.append("-noanalysis")
    if max_cpu:
        argv += ["-max-cpu", str(max_cpu)]
    if timeout:
        argv += ["-analysisTimeoutPerFile", str(timeout)]
    if overwrite:
        argv.append("-overwrite")
    if post_script:
        script = Path(post_script)
        script_name = post_script
        if len(script.parts) > 1:
            resolved = script.expanduser().resolve()
            if not resolved.is_file():
                raise ValueError(f"post script not found: {resolved}")
            argv += ["-scriptPath", str(resolved.parent)]
            script_name = resolved.name
        # -postScript consumes every following token as a script argument, so it goes last.
        argv += ["-postScript", script_name, *script_args]
    env = dict(os.environ)
    env["JAVA_HOME"] = str(Path(java_path).parent.parent)
    return argv, env


def headless_import(args) -> int:
    config = host_config()
    try:
        argv, env = plan_headless_import(
            config, source_file=args.file, project_dir=args.project_dir,
            project_name=args.project_name, sha256=args.sha256, processor=args.processor,
            analysis=args.analysis, max_cpu=args.max_cpu, timeout=args.timeout,
            post_script=args.post_script, script_args=args.script_args,
            overwrite=args.overwrite, java=args.java)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(f"JAVA_HOME={env['JAVA_HOME']}")
    print(display_command(argv))
    if not args.run:
        print("dry-run: nothing executed; add --run to import")
        return 0
    # analyzeHeadless aborts ("Directory not found") unless the project directory exists.
    Path(args.project_dir).expanduser().resolve().mkdir(parents=True, exist_ok=True)
    return run_headless(argv, env)


# analyzeHeadless exits 0 even when it refuses an import (for example a duplicate program
# name without -overwrite), so the launcher also reads its log for these markers.
HEADLESS_FAILURE_MARKERS = ("Import failed for file", "Analysis failed for file",
                            "Abort due to error")


def run_headless(argv: list[str], env: dict, echo: bool = True) -> int:
    """Run analyzeHeadless, echoing its output live (``echo``; error lines always);
    nonzero on a failure marker or exit."""
    process = subprocess.Popen(argv, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               stdin=subprocess.DEVNULL,   # the .bat launcher pauses on an error
                               text=True, encoding="utf-8", errors="replace")
    failed = False
    try:
        for line in process.stdout or []:
            marked = any(marker in line for marker in HEADLESS_FAILURE_MARKERS)
            failed = failed or marked
            if not (echo or marked or line.startswith("ERROR")):
                continue
            try:
                sys.stdout.write(line)
            except UnicodeEncodeError:   # a cp1252 console and a non-ASCII Ghidra log line
                sys.stdout.write(line.encode("ascii", "replace").decode("ascii"))
        code = process.wait()
    except KeyboardInterrupt:
        process.kill()
        process.wait()
        raise
    if code:
        return code
    if failed:
        print("error: analyzeHeadless logged a failure although it exited 0", file=sys.stderr)
        return 1
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)
    for name, handler in (("env", env_report), ("command", command_report),
                          ("start", start), ("stop", stop), ("status", status)):
        child = sub.add_parser(name)
        child.add_argument("--port", type=int, default=DEFAULT_PORT,
                           help="a registry port (8089-8092) also selects its project, "
                                "program and heap; see status --all")
        child.add_argument("--project", default="",
                           help="project path, or a bare .gpr name under ghidra_projects")
        child.add_argument("--program", default="")
        child.add_argument("--java", default="")
        child.add_argument("--jar", default="")
        if name in ("start", "command"):
            child.add_argument("--bind", default=DEFAULT_BIND)
            child.add_argument("--heap", default="", help="JVM -Xmx (default: the registry value)")
        if name == "start":
            child.add_argument("--writable", action="store_true",
                               help="no read-only guard; refused on the shared ports 8089-8092 (F-118)")
            child.add_argument("--allow-scripts", action="store_true",
                               help="enable run_script_inline / run_ghidra_script on this server and "
                                    "forward them through the guard; saves and edit tools stay refused. "
                                    "For query scripts only (batch xrefs, listings); not for port 8093")
        if name in ("start", "status"):
            child.add_argument("--all", action="store_true",
                               help="every shared A6700 server (8089 headless, 8090 appFw, "
                                    "8091 CP): start the missing ones / show what each serves")
        if name in ("env", "command"):
            child.add_argument("--json", action="store_true")
        child.set_defaults(func=handler)
    headless = sub.add_parser("headless-import", help="print (and with --run execute) an analyzeHeadless import")
    headless.add_argument("--file", required=True, help="binary to import")
    headless.add_argument("--sha256", default="", help="expected SHA-256 of --file")
    headless.add_argument("--project-dir", required=True,
                          help="Ghidra project directory: outside the repo, or under artifacts/")
    headless.add_argument("--project-name", required=True)
    headless.add_argument("--processor", default=DEFAULT_PROCESSOR)
    mode = headless.add_mutually_exclusive_group()
    mode.add_argument("--analysis", dest="analysis", action="store_true", default=None,
                      help="force auto-analysis on")
    mode.add_argument("--no-analysis", dest="analysis", action="store_false", default=None,
                      help="force -noanalysis (default for programs of 64 MiB or more)")
    headless.add_argument("--max-cpu", type=int, default=0, help="analyzeHeadless -max-cpu")
    headless.add_argument("--timeout", type=int, default=0,
                          help="analyzeHeadless -analysisTimeoutPerFile, seconds")
    headless.add_argument("--overwrite", action="store_true",
                          help="replace an existing program of the same name")
    headless.add_argument("--post-script", default="", help="-postScript name or path")
    headless.add_argument("--script-arg", action="append", default=[], dest="script_args")
    headless.add_argument("--java", default="")
    headless.add_argument("--run", action="store_true", help="execute instead of dry-run")
    headless.set_defaults(func=headless_import)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
