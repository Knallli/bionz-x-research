"""Single runner for the ILCE-6700 QEMU machine (sony-a6700).

Observer-free by construction: fresh qcow2 overlay on the raw eMMC image, no
gdbstub, no monitor (an HMP unix socket exists only for --snapshot-at /
--load-snapshot).  Command shape: artifacts/a6700-boot/analysis/hwtimer-irq-model.md
section 4.  Runs end at stop gates; --max-wall is only the backstop, not the end condition.

  python -m tools.research.a6700_run <rundir> [--machine-opts gpe-execute=on,hwtimer-irq=on]
      [--max-wall 120] [--stop-on-uart REGEX] [--fail-on-uart REGEX]... [--stall-after SECONDS]
      [--stall-kill] [--unimp] [--snapshot-at SECONDS | --load-snapshot TAG] [--keep-big-logs]

Stop gates (observer-free: they only read uart0.log, run.out and the QEMU process state):
  --stop-on-uart REGEX   success marker; a matching uart0.log line ends the run (verdict success-marker)
  --fail-on-uart REGEX   failure marker, repeatable; a matching line ends the run (fail-marker)
  --stall-after S        no new uart bytes for S seconds ends the run (stall); off by default
  --stall-kill           a gate-table milestone misses its guest-time deadline (head-freeze)
  --max-wall S           hard wall cap (default 120 s; --timeout is the old alias)
  run.out and uart0.log above 64 MiB end the run (log-cap); QEMU exiting on its own is exited.
The verdict and reason are written to summary.json/summary.txt as `verdict` and `verdict_reason`.
Prefer gates over large caps: a bounded run that stops on a stall reports the stall in seconds.

--snapshot-at saves HMP `savevm t<SECONDS>` into the run's qcow2 once the UART shows
the guest clock past SECONDS (skips the ~13 s boot later).  --load-snapshot TAG
resumes from that snapshot: <rundir> must already hold the emmc.qcow2 written by
the --snapshot-at run, and the same --machine-opts must be given.

A gate watchdog (tools/research/a6700_gates.py) tails uart0.log and run.out while
QEMU runs, writes gates.json on progress and puts gate_reached/stall_verdict into
summary.txt.  The monitor terminates the QEMU process tree (TERM, then KILL after a
grace period) as soon as a stop gate fires.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Iterator

from project_paths import PROJECT_ROOT, host_config
from tools.research.a6700_gates import GateWatch

BOOT = PROJECT_ROOT / "artifacts" / "a6700-boot"


def _qemu_binary() -> Path:
    """QBIN override, else the pinned host build root, else the historical default.

    The host config (``artifacts/.host-state/<platform>/hostconfig.json``) lets a Windows/WSL
    checkout point at its own patched build without editing this file; the literal
    default keeps an unconfigured clone working exactly as before.
    """
    override = os.environ.get("QBIN")
    if override:
        return Path(override)
    literal = Path(os.path.expanduser("~/qemu-a6700-build/qemu-10.0.0/build/qemu-system-aarch64"))
    build = host_config().get("qemu_build")
    if build:
        candidate = Path(build) / "qemu-10.0.0" / "build" / "qemu-system-aarch64"
        if candidate.is_file():
            return candidate
    return literal


QBIN = _qemu_binary()
EMMC_BASE = Path(os.environ.get(
    "A6700_EMMC", str(BOOT / "emmc-full.img")))
KERNEL = BOOT / "vmlinux.bin"
DTB = BOOT / "cxd90057.dtb"
INITRD = BOOT / "initrd.img"
BACKUP = Path(os.environ.get(
    "A6700_BACKUP", str(BOOT / "run" / "fat" / "Backup.bin")))
AVCAM = BOOT / "av-cam.bin"
KEMCO = BOOT / "kemco.txt"
DEFAULT_OPTS = "gpe-execute=on,hwtimer-irq=on"
BIG_LOG_BYTES = 50 * 1024 * 1024
UART_TS = re.compile(r"^\[\s*(\d+\.\d+)\]")
# The prefix itself may contain dashes (a6700-pcie-ep, a6700-crypt-window); a
# name-only class silently dropped every multi-dash prefix from the counters.
DEV_PREFIX = re.compile(r"\b(a6700-[A-Za-z0-9_-]+):")
GIC_PATTERNS = ("intid54", "dist write off=104 val=40")
MAX_WALL_DEFAULT = 120.0  # seconds; the long E9316/E9334/E9342 runs need gates, not this cap
LOG_CAP_BYTES = 64 * 1024 * 1024  # uart0.log / run.out above this end the run (log-cap)
TERM_GRACE_S = 5.0  # seconds between TERM and KILL for the QEMU process tree


@dataclass
class StopRules:
    """Early-exit rules for one run.  Pure: the caller supplies every clock reading."""

    t0: float
    success: re.Pattern | None = None
    fail: tuple[re.Pattern, ...] = ()
    stall_after: float | None = None
    max_wall: float | None = None
    log_cap: int = LOG_CAP_BYTES
    last_growth: float = field(init=False)

    def __post_init__(self) -> None:
        self.last_growth = self.t0

    def on_uart_growth(self, now: float) -> None:
        """Record that uart0.log gained bytes (partial lines count)."""
        self.last_growth = now

    def on_uart_lines(self, lines: Iterable[str]) -> tuple[str, str] | None:
        """Fail markers win over the success marker when one line matches both."""
        for line in lines:
            for p in self.fail:
                if p.search(line):
                    return "fail-marker", f"{p.pattern!r} matched: {line[:200]}"
            if self.success is not None and self.success.search(line):
                return "success-marker", f"{self.success.pattern!r} matched: {line[:200]}"
        return None

    def check(self, now: float, log_sizes: dict[str, int],
              head_freeze: str | None = None) -> tuple[str, str] | None:
        """Time and size rules; ``head_freeze`` is the gate reason when a gate missed."""
        if head_freeze is not None:
            return "head-freeze", head_freeze
        if self.stall_after is not None and now - self.last_growth >= self.stall_after:
            return "stall", (f"no uart bytes for {now - self.last_growth:.1f} s "
                             f"(limit {self.stall_after:g} s)")
        if self.max_wall is not None and now - self.t0 >= self.max_wall:
            return "max-wall", f"reached --max-wall {self.max_wall:g} s"
        for name, size in sorted(log_sizes.items()):
            if size > self.log_cap:
                return "log-cap", f"{name} is {size} bytes (cap {self.log_cap})"
        return None


def _regex(text: str) -> re.Pattern:
    try:
        return re.compile(text)
    except re.error as e:
        raise argparse.ArgumentTypeError(f"invalid regex {text!r}: {e}") from e


def install_term_handler() -> None:
    """Turn SIGTERM/SIGHUP into SystemExit so ``finally`` blocks stop the QEMU tree.

    QEMU runs in its own process group (see ``_detach_kwargs``), so a harness that signals
    the runner's group never reaches QEMU itself; without this handler a TERMed runner
    would die at once and leave QEMU running with no wall cap.  Main thread only.
    """
    def _exit(signum, _frame):
        raise SystemExit(128 + signum)
    for name in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            try:
                signal.signal(getattr(signal, name), _exit)
            except ValueError:  # not the main thread
                pass


def _detach_kwargs() -> dict:
    """Own process group (POSIX) or own process group flag (Windows) for the QEMU child."""
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def terminate_tree(proc: subprocess.Popen) -> None:
    """Stop the QEMU process tree: TERM the group, then KILL it after a grace period."""
    if proc.poll() is None:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                           capture_output=True, check=False)
        else:
            try:
                os.killpg(proc.pid, signal.SIGTERM)  # own child's group only
                proc.wait(timeout=TERM_GRACE_S)
            except subprocess.TimeoutExpired:
                pass
            except ProcessLookupError:
                pass
            try:
                os.killpg(proc.pid, signal.SIGKILL)  # also reaps children left behind
            except ProcessLookupError:
                pass
    proc.wait()


def make_overlay_cmd(base: Path, overlay: Path) -> list[str]:
    return ["qemu-img", "create", "-q", "-f", "qcow2", "-b", str(base), "-F", "raw", str(overlay)]


def build_qemu_cmd(rundir: Path, drive: Path, opts: str, unimp: bool, hmp: bool,
                   load_tag: str | None = None,
                   cp_link: str | None = None,
                   qmp: str | None = None) -> list[str]:
    if Path(drive).resolve() == EMMC_BASE.resolve() or Path(drive).suffix != ".qcow2":
        raise ValueError(f"refusing to boot the raw base image or a non-overlay drive: {drive}")
    machine = f"sony-a6700,{opts}"
    chardev: list[str] = []
    if cp_link:
        if "cp-link=" in opts:
            raise ValueError("--cp-link adds cp-link=chl; do not pass cp-link in --machine-opts")
        machine += ",cp-link=chl"
        chardev = ["-chardev",
                   f"socket,id=chl,path={cp_link},server=on,wait=off,telnet=off"]
    cmd = [str(QBIN), "-M", machine, "-smp", "4", "-m", "4G", "-display", "none",
           "-no-reboot", "-serial", f"file:{rundir}/uart0.log",
           "-monitor", f"unix:{rundir}/hmp.sock,server,nowait" if hmp else "none",
           "-kernel", str(KERNEL), "-dtb", str(DTB),
           "-device", f"loader,file={rundir}/kemco.emu.txt,addr=0x400001000,force-raw=on",
           "-device", f"loader,file={INITRD},addr=0x408000000,force-raw=on",
           "-drive", f"if=sd,format=qcow2,file={drive}",
           "-device", f"loader,file={BACKUP},addr=0x404000000,force-raw=on",
           "-device", f"loader,file={AVCAM},addr=0x401000000,force-raw=on"] + chardev
    # icount forces single-threaded TCG ("No MTTCG when icount is enabled").
    # A6700_MTTCG=1 is an opt-in speed experiment without the deterministic clock.
    if os.environ.get("A6700_MTTCG") == "1":
        cmd += ["-accel", "tcg,thread=multi"]
    else:
        cmd += ["-icount", "shift=1,sleep=off"]
    if qmp:
        cmd += ["-qmp", f"unix:{qmp},server=on,wait=off"]  # M1 harness clock access
    if unimp:
        cmd += ["-d", "unimp,guest_errors", "-D", f"{rundir}/unimp.log"]
    if load_tag:
        cmd += ["-loadvm", load_tag]
    return cmd


def last_uart(path: Path) -> tuple[str | None, float | None]:
    """Last non-empty UART line and its guest timestamp (None if untimestamped)."""
    if not path.exists():
        return None, None
    last = None
    for line in path.read_text(errors="replace").splitlines():
        if line.strip():
            last = line
    m = UART_TS.match(last) if last else None
    return last, float(m.group(1)) if m else None


def uart_guest_time(path: Path) -> float | None:
    """Newest timestamp in the last 64 KiB of the UART log."""
    if not path.exists():
        return None
    with open(path, "rb") as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 65536))
        tail = f.read().decode(errors="replace")
    stamps = [float(m.group(1)) for line in tail.splitlines() if (m := UART_TS.match(line))]
    return stamps[-1] if stamps else None


def count_logs(files: list[Path]) -> dict:
    return scan_logs(_log_lines(files))


def _log_lines(files: Iterable[Path]) -> Iterator[str]:
    for f in files:
        if not f.exists():
            continue
        with open(f, errors="replace") as fh:
            yield from fh


def scan_logs(lines: Iterable[str]) -> dict:
    """Pure one-pass counter over log lines (device prefixes and GIC patterns)."""
    prefixes: Counter = Counter()
    gic = {p: 0 for p in GIC_PATTERNS}
    for line in lines:
        prefixes.update(DEV_PREFIX.findall(line))
        for p in GIC_PATTERNS:
            gic[p] += p in line
    return {"device_prefixes": dict(sorted(prefixes.items())), "gic": gic}


class LineTail:
    """Incremental line reader for an append-only file that may be unlinked.

    QEMU writes uart0.log and run.out while it runs; run.out is deleted at the
    end of the run unless --keep-big-logs.  A missing file simply yields no
    lines, and a shrinking file (recreated) restarts from zero.
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self.offset = 0
        self.buf = ""

    def poll(self) -> list[str]:
        try:
            with open(self.path, "rb") as f:
                f.seek(0, 2)
                size = f.tell()
                if size < self.offset:  # truncated or replaced by a fresh file
                    self.offset, self.buf = 0, ""
                f.seek(self.offset)
                data = f.read()
                self.offset = f.tell()
        except OSError:  # not created yet, or unlinked at the end of the run
            return []
        lines = (self.buf + data.decode(errors="replace")).split("\n")
        self.buf = lines.pop()  # keep the unterminated remainder for the next poll
        return lines


def write_gates_json(rundir: Path, watch: GateWatch) -> dict:
    """Atomically rewrite gates.json with the current watchdog snapshot."""
    payload = watch.to_dict()
    tmp = rundir / "gates.json.tmp"
    tmp.write_text(json.dumps(payload, indent=2) + "\n")
    os.replace(tmp, rundir / "gates.json")
    return payload


def monitor(rundir: Path, proc: subprocess.Popen, watch: GateWatch, rules: StopRules,
            stall_kill: bool, result: dict) -> tuple[str, str]:
    """Watch the run until QEMU exits or a stop rule fires; return (verdict, reason).

    Feeds uart0.log/run.out into the gate watch, rewrites gates.json on progress and
    applies the stop rules.  Reads files and the process state only (no observer).
    A stop rule terminates the QEMU process tree; the final drain catches a marker
    printed just before QEMU exits.
    """
    # Both streams go through watch.feed(source, line); the source is named here
    # because bound methods do not compare by identity.
    uart, model = LineTail(rundir / "uart0.log"), LineTail(rundir / "run.out")
    # run.out is deleted unless --keep-big-logs; the model lines are the only
    # per-run receipts for the machine's fail-closed decisions, so keep them.
    model_log = rundir / "model.log"
    reached: set[str] = set()
    last_state = "running"
    while True:
        rc = proc.poll()  # read before draining: the drain then sees the last bytes
        before = uart.offset
        now = time.time()
        ulines = uart.poll()
        if uart.offset != before:
            rules.on_uart_growth(now)
        for line in ulines:
            watch.feed("uart", line)
        for line in model.poll():
            watch.feed("model", line)
            if line.startswith("a6700-"):
                with open(model_log, "a", encoding="utf-8") as fh:
                    fh.write(line if line.endswith("\n") else line + "\n")
        current = set(watch.reached())
        state, gate, reason = watch.verdict(watch.guest_time)
        if current != reached or state != last_state:
            reached, last_state = current, state
            result["gates"] = write_gates_json(rundir, watch)
        result["gate_verdict"] = [state, gate, reason]
        hit = rules.on_uart_lines(ulines)
        if hit is None and rc is None:
            sizes = {p.name: p.stat().st_size for p in (uart.path, model.path) if p.exists()}
            hit = rules.check(now, sizes, reason if state == "stalled" and stall_kill else None)
        if hit is None and rc is not None:
            hit = "exited", f"qemu exited with status {rc}"
        if hit is not None:
            if rc is None:
                terminate_tree(proc)
            return hit
        time.sleep(0.5)


def delete_big_logs(rundir: Path, keep: bool) -> dict[str, int]:
    """Delete unimp.log and any *.log/*.out above 50 MB; return deleted name -> bytes."""
    deleted: dict[str, int] = {}
    if keep:
        return deleted
    for f in sorted(rundir.iterdir()):
        if f.is_file() and f.suffix in (".log", ".out") and (
                f.name == "unimp.log" or f.stat().st_size > BIG_LOG_BYTES):
            deleted[f.name] = f.stat().st_size
            f.unlink()
    return deleted


def write_summary(rundir: Path, info: dict, keep_big: bool) -> dict:
    uart_line, uart_ts = last_uart(rundir / "uart0.log")
    summary = dict(info, last_uart_line=uart_line, last_uart_guest_time=uart_ts,
                   **count_logs([rundir / "run.out", rundir / "unimp.log"]))
    summary["deleted_logs"] = delete_big_logs(rundir, keep_big)
    (rundir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    lines = [f"{k}: {v}" for k, v in summary.items() if not isinstance(v, (dict, list))]
    lines += [f"command: {' '.join(summary['command'])}"]
    lines += [f"{k}: {json.dumps(summary[k])}" for k in ("device_prefixes", "gic", "deleted_logs")]
    gates = summary.get("gates") or {}
    if gates:
        lines.append(f"gate_reached: {gates.get('gate_reached') or 'none'}")
        verdict = gates.get("verdict") or {}
        if verdict.get("state") == "stalled":
            lines.append("stall_verdict: "
                         f"('stalled', {verdict.get('gate')!r}, {verdict.get('reason')!r})")
        else:
            lines.append("stall_verdict: running")
    (rundir / "summary.txt").write_text("\n".join(lines) + "\n")
    return summary


def hmp_command(sock_path: Path, command: str, wait: float = 120.0) -> str:
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(wait)
    s.connect(str(sock_path))
    s.recv(65536)  # banner
    s.sendall((command + "\n").encode())
    out = b""
    while not out.rstrip().endswith(b"(qemu)"):
        d = s.recv(65536)
        if not d:
            break
        out += d
    s.close()
    return out.decode(errors="replace")


def snapshot_watcher(rundir: Path, at: float, tag: str, proc: subprocess.Popen, result: dict) -> None:
    while proc.poll() is None:
        t = uart_guest_time(rundir / "uart0.log")
        if t is not None and t >= at and (rundir / "hmp.sock").exists():
            try:
                result["output"] = hmp_command(rundir / "hmp.sock", f"savevm {tag}")
                result["saved_at_guest_time"] = t
            except OSError as e:
                result["error"] = str(e)
            return
        time.sleep(0.5)


def run(args: argparse.Namespace) -> dict:
    rundir = Path(args.rundir).resolve()
    overlay = rundir / "emmc.qcow2"
    if args.load_snapshot:
        if not overlay.exists():
            raise SystemExit(f"--load-snapshot needs {overlay} from a --snapshot-at run")
    else:
        if overlay.exists():
            raise SystemExit(f"{overlay} exists; refusing to reuse a run directory")
        rundir.mkdir(parents=True, exist_ok=True)
        subprocess.run(make_overlay_cmd(EMMC_BASE, overlay), check=True)
    (rundir / "kemco.emu.txt").write_text(KEMCO.read_text().replace(
        "console=ttynull0", "console=ttyAMA0,460800 earlycon=pl011,0xf1000000"))
    for stale in ("uart0.log", "run.out", "unimp.log", "hmp.sock",
                  "gates.json", "gates.json.tmp"):
        (rundir / stale).unlink(missing_ok=True)
    if args.cp_link:
        Path(args.cp_link).unlink(missing_ok=True)
    tag = f"t{int(args.snapshot_at)}" if args.snapshot_at is not None else None
    machine_opts = args.machine_opts
    scanout_dir = rundir / "scanout"
    if args.scanout:
        # Log-only display-scanout tap (E9271, per-draw log E9392); never reuse a directory.
        if "display-scanout" in machine_opts or "scanout-" in machine_opts:
            raise SystemExit("--scanout adds display-scanout; do not pass it in --machine-opts")
        if scanout_dir.exists():
            raise SystemExit(f"{scanout_dir} exists; refusing to reuse a scanout directory")
        scanout_dir.mkdir()
        machine_opts += f",display-scanout=on,scanout-dir={scanout_dir},scanout-console=off"
    cmd = build_qemu_cmd(rundir, overlay, machine_opts, args.unimp,
                         hmp=tag is not None or bool(args.load_snapshot),
                         load_tag=args.load_snapshot, cp_link=args.cp_link,
                         qmp=getattr(args, "qmp", None))
    qsha = hashlib.sha256(QBIN.read_bytes()).hexdigest()
    t0 = time.time()
    snap: dict = {}
    gate_state: dict = {}
    watch = GateWatch()
    rules = StopRules(t0=t0, success=args.stop_on_uart, fail=tuple(args.fail_on_uart),
                      stall_after=args.stall_after, max_wall=args.max_wall)
    with open(rundir / "run.out", "w") as out:
        proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, **_detach_kwargs())
        try:
            if tag:
                threading.Thread(target=snapshot_watcher, daemon=True,
                                 args=(rundir, args.snapshot_at, tag, proc, snap)).start()
            verdict, reason = monitor(rundir, proc, watch, rules, args.stall_kill, gate_state)
        finally:
            # Ctrl-C, SIGTERM (install_term_handler) or a monitor error: never leave QEMU.
            terminate_tree(proc)
        wall = round(time.time() - t0, 1)
    if verdict == "exited":
        status = f"exit {proc.returncode}"
    else:
        status = f"{verdict} at {wall} s wall: {reason}; QEMU terminated"
    info = {"qemu_binary": str(QBIN), "qemu_sha256": qsha, "qemu_pid": proc.pid,
            "command": cmd, "exit_status": status,
            "verdict": verdict, "verdict_reason": reason, "returncode": proc.returncode,
            "wall_seconds": wall, "gate_verdict": gate_state.get("gate_verdict"),
            "stop_rules": {"stop_on_uart": args.stop_on_uart and args.stop_on_uart.pattern,
                           "fail_on_uart": [p.pattern for p in args.fail_on_uart],
                           "stall_after": args.stall_after, "max_wall": args.max_wall,
                           "stall_kill": args.stall_kill, "log_cap_bytes": rules.log_cap},
            "gates": write_gates_json(rundir, watch)}
    if snap or tag:
        info["snapshot"] = dict(snap, tag=tag)
    if args.scanout:
        from tools.research import a6700_scanout
        info["scanout"] = a6700_scanout.summarize(scanout_dir)
        if args.scanout_png:
            info["scanout"]["png"] = a6700_scanout.write_pngs(scanout_dir, info["scanout"])
    return write_summary(rundir, info, args.keep_big_logs)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__.split("\n")[0],
        epilog="Stop gates are observer-free (uart0.log, run.out and process state only). "
               "Recommended: --stall-after 120 --stop-on-uart REGEX --fail-on-uart REGEX, "
               "and a small --max-wall. The verdict is written as `verdict` in summary.json.")
    ap.add_argument("rundir")
    ap.add_argument("--machine-opts", default=DEFAULT_OPTS)
    ap.add_argument("--max-wall", "--timeout", dest="max_wall", type=float,
                    default=MAX_WALL_DEFAULT, metavar="SECONDS",
                    help=f"hard wall cap in seconds (default {MAX_WALL_DEFAULT:g}; "
                         "--timeout is the old name)")
    ap.add_argument("--stop-on-uart", type=_regex, metavar="REGEX",
                    help="success marker: a matching uart0.log line ends the run")
    ap.add_argument("--fail-on-uart", type=_regex, action="append", default=[], metavar="REGEX",
                    help="fail marker, repeatable: a matching uart0.log line ends the run")
    ap.add_argument("--stall-after", type=float, default=None, metavar="SECONDS",
                    help="end the run when no new uart bytes arrive for SECONDS (off by default; "
                         "use 120 or more for kernel boots: 20 s stops a slow phase)")
    ap.add_argument("--unimp", action="store_true", help="enable -d unimp,guest_errors log")
    ap.add_argument("--cp-link", metavar="SOCKET",
                    help="typed CP link peer: adds -chardev socket,id=chl,path=SOCKET "
                         "(server) and cp-link=chl to --machine-opts; the fake peer "
                         "is artifacts/a6700-boot/analysis/a6700-link/peer.py")
    ap.add_argument("--qmp", metavar="SOCKET",
                    help="M1: add -qmp unix:SOCKET,server=on,wait=off (link harness clock access)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--snapshot-at", type=float, metavar="GUEST_SECONDS")
    g.add_argument("--load-snapshot", metavar="TAG")
    ap.add_argument("--scanout", action="store_true",
                    help="log-only display-scanout tap: <rundir>/scanout/draws.jsonl and "
                         "snapshots; summary.json gets a `scanout` block (draws_logged, "
                         "non_clear_draws, content_frame_reached, ...)")
    ap.add_argument("--scanout-png", action="store_true",
                    help="with --scanout: PNGs for the first non-clear, first content and "
                         "last snapshots")
    ap.add_argument("--keep-big-logs", action="store_true")
    ap.add_argument("--stall-kill", action="store_true",
                    help="head-freeze stop: end QEMU when a gate misses its guest-time deadline")
    args = ap.parse_args(argv)
    if args.scanout_png and not args.scanout:
        ap.error("--scanout-png needs --scanout")
    install_term_handler()
    s = run(args)
    print(f"verdict={s['verdict']} ({s['verdict_reason']}); {s['exit_status']}; "
          f"last UART t={s['last_uart_guest_time']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
