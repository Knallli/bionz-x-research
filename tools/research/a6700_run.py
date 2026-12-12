"""Single runner for the ILCE-6700 QEMU machine (sony-a6700).

Observer-free by construction: fresh qcow2 overlay on the raw eMMC image, no
gdbstub, no monitor (an HMP unix socket exists only for --snapshot-at /
--load-snapshot).  Command shape: artifacts/a6700-boot/analysis/hwtimer-irq-model.md
section 4.  Runs end at stop gates; --max-wall is only the backstop, not the end condition.

  python -m tools.research.a6700_run <rundir> [--machine-opts gpe-execute=on,hwtimer-irq=on]
      [--max-wall 120] [--stop-on-uart REGEX] [--fail-on-uart REGEX]... [--stall-after SECONDS]
      [--stall-kill] [--unimp] [--snapshot-at SECONDS | --load-snapshot TAG] [--keep-big-logs]

Default mode is the in-machine run controller (docs/a6700-cp/RUN_TERMINATION_PLAN.md): --budget GUEST_S,
--idle GUEST_S, --until/--fault-on/--gates, literal --stop-on-uart/--fail-on-uart; the process exit code
is the verdict code (0 reached, 10 idle, 11 budget, 20 fault, 30 refused, 40 guard, 2 error) and
summary.json is schema v2 (`run_verdict`). --max-wall is then only the host guard. Everything below
is the v1 host-time monitor, selected with --legacy (implied by --qmp, --cp-link, snapshot flags).

Stop gates (observer-free: they only read uart0.log, run.out and the QEMU process state):
  --stop-on-uart REGEX   success marker; a matching uart0.log line ends the run (verdict success-marker)
  --fail-on-uart REGEX   failure marker, repeatable; a matching line ends the run (fail-marker)
  --stall-after S        no new uart bytes for S seconds ends the run (stall); off by default
  --stall-kill           a gate-table milestone misses its guest-time deadline (head-freeze)
  --max-wall S           hard wall cap (default 120 s; --timeout is the old alias)
  run.out, uart0.log and the CP stderr.log above 256 MiB (env A6700_LOG_CAP_BYTES) end the run (log-cap); QEMU exiting on its own is exited.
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
import shutil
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
from tools.research import a6700_runctl_run as rcr
from tools.research import a6700_snapshot as snapshots
from tools.research import a6700_verdict as verdicts
from tools.research import log_store
from tools.research.a6700_gates import COSIM_DEADLINES, GateWatch, cosim_gates

BOOT = PROJECT_ROOT / "artifacts" / "a6700-boot"


def _qemu_binary() -> Path:
    """QBIN override, else QEMU 11.1.4 (the default since E9453), else the frozen 10.0.0 build.

    Order: ``QBIN``; with a host config ``qemu_build`` root (``artifacts/.host-state/<platform>/hostconfig.json``,
    a Windows/WSL checkout's own build) ``<build>/bins/current/`` then ``<build>/q11.1.4/qemu-11.1.4/build/``;
    then ``~/qemu-a6700-build/bins/current/`` (a symlink to the immutable ``bins/q11-a-<sha8>/``, resolved so
    that the plugin lookup by build id works).  Only when no 11.1.4 binary exists does the 10.0.0 build
    (host-config root first, then the literal) answer, with a notice on stderr.  The 10.0.0 trees are frozen
    and kept to reproduce records before E9453.
    """
    override = os.environ.get("QBIN")
    if override:
        return Path(override)
    exe = "qemu-system-aarch64"
    home_root = Path(host_config().get("a6700_qemu_build") or os.path.expanduser("~/qemu-a6700-build"))
    build = host_config().get("qemu_build")
    new: list[Path] = []
    if build:
        new += [Path(build) / "bins" / "current" / exe, Path(build) / "q11.1.4" / "qemu-11.1.4" / "build" / exe]
    new.append(home_root / "bins" / "current" / exe)
    for cand in new:
        if cand.is_file():
            return cand.resolve() if cand.parent.is_symlink() else cand
    old = [Path(build) / "qemu-10.0.0" / "build" / exe] if build else []
    old.append(home_root / "qemu-10.0.0" / "build" / exe)
    for cand in old:
        if cand.is_file():
            print(f"a6700_run: QEMU 11.1.4 not found, falling back to the frozen 10.0.0 build {cand}",
                  file=sys.stderr)
            return cand
    return home_root / "bins" / "current" / exe


QBIN = _qemu_binary()
EMMC_BASE = Path(os.environ.get(
    "A6700_EMMC", str(BOOT / "emmc-full.img")))
KERNEL = BOOT / "vmlinux.bin"
DTB = BOOT / "cxd90057.dtb"
INITRD = BOOT / "initrd.img"
BACKUP = Path(os.environ.get(
    "A6700_BACKUP", str(BOOT / "run" / "fat" / "Backup.bin")))
AVCAM = BOOT / "av-cam.bin"
# E9453: optional removable SD card image (raw, never written).  The run attaches a qcow2 overlay of it,
# ``sd.qcow2`` next to ``emmc.qcow2`` (created for a cold start, cloned with the eMMC overlay for a
# snapshot load), as IF_SD index 1 for the opt-in sd-slot machine property.  QEMU refuses read-only SD
# cards, and savevm needs a snapshot-capable format.  Unset = no second drive (default command unchanged).
SD_CARD = Path(os.environ["A6700_SD"]) if os.environ.get("A6700_SD") else None
SD_OVERLAY_NAME = "sd.qcow2"
KEMCO = BOOT / "kemco.txt"
DEFAULT_OPTS = "gpe-execute=on,hwtimer-irq=on"
DEFAULT_LADDER = PROJECT_ROOT / "tools" / "research" / "a6700_snapshot_ladder.toml"
SNAPSHOT_ICOUNT = "shift=1,sleep=off"  # the -icount mode of build_qemu_cmd; part of a snapshot's identity
# E9463: fixed guest RTC base (QEMU otherwise starts the RTC at host UTC).  Neither machine has an RTC
# device today, so this is not a guest input yet; it is passed so that no future RTC model reads host
# time.  Override with A6700_RTC_BASE or --rtc-base (a6700_run, a6700_cp_run, a6700_link_harness);
# part of every snapshot and pair identity.
RTC_BASE_DEFAULT = "2026-01-01T00:00:00"
RTC_BASE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2})?$")
BIG_LOG_BYTES = 50 * 1024 * 1024
UART_TS = re.compile(r"^\[\s*(\d+\.\d+)\]")
# The prefix itself may contain dashes (a6700-pcie-ep, a6700-crypt-window); a
# name-only class silently dropped every multi-dash prefix from the counters.
DEV_PREFIX = re.compile(r"\b(a6700-[A-Za-z0-9_-]+):")
GIC_PATTERNS = ("intid54", "dist write off=104 val=40")
MAX_WALL_DEFAULT = 120.0  # seconds; the long E9316/E9334/E9342 runs need gates, not this cap
# E9861: raised 64 -> 256 MiB.  The CP stderr is bounded normal model trace (cp-dmac/cp-link,
# ~251 KB/s guest; E9860, F-245), so 64 MiB ended every legitimate long run at ~267 s guest.
# 256 MiB fits ~1000 s guest and stays a bounded host-protection guard.  Override:
# A6700_LOG_CAP_BYTES (bytes).
LOG_CAP_BYTES = int(os.environ.get("A6700_LOG_CAP_BYTES", 256 * 1024 * 1024))  # uart0.log / run.out / stderr.log above this end the run (log-cap)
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


PC_GATE_PLUGIN = BOOT / "plugins" / ("libpc_gate_trace.so" if sys.platform != "darwin"
                                     else "libpc_gate_trace.dylib")


def default_gate_plugin() -> Path:
    """The pc_gate_trace plugin built with QBIN: plugins/<build-id>/ (build_qemu.sh), else the flat legacy path."""
    return rcr.find_gate_plugin(BOOT / "plugins", QBIN)


def pc_gate_plugin_arg(plugin: Path, gates: Path, out: Path) -> str:
    """Value of -plugin for the log-only AP gate plugin (emulators/qemu-a6700/tools/pc_gate_trace.c)."""
    for part in (plugin, gates, out):
        if "," in str(part):
            raise ValueError(f"a comma in the plugin path would split the -plugin option: {part}")
    # as_posix: the plugin runs under QEMU on Linux/macOS/WSL, never with backslash separators.
    return f"{Path(plugin).as_posix()},gates={Path(gates).as_posix()},out={Path(out).as_posix()}"


def parse_pc_gates(path: Path) -> dict:
    """Parse a pc_gates.log: GATE lines (written at exit) else the HIT lines (a killed run)."""
    gates: dict[str, dict] = {}
    try:
        text = path.read_text(errors="replace")
    except OSError:
        return {}
    for line in text.splitlines():
        kind, _, rest = line.partition(" ")
        if kind not in ("HIT", "GATE"):
            continue
        fields = dict(f.split("=", 1) for f in rest.split() if "=" in f)
        name = fields.get("name", "")
        if kind == "GATE" or name not in gates:
            gates[name] = dict(fields, source=kind)
    return gates


def rtc_base() -> str:
    """The guest RTC base date: ``A6700_RTC_BASE`` or :data:`RTC_BASE_DEFAULT` (ISO date, no host time)."""
    base = os.environ.get("A6700_RTC_BASE") or RTC_BASE_DEFAULT
    if not RTC_BASE_RE.match(base):
        raise ValueError(f"A6700_RTC_BASE must be YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS, got {base!r}")
    return base


def rtc_spec() -> str:
    """The ``-rtc`` argument of every a6700 runner: fixed base, guest RTC on the virtual clock."""
    return f"base={rtc_base()},clock=vm"


def set_rtc_base(base: str | None) -> None:
    """Apply a ``--rtc-base`` option: validated, and exported so child runners use the same base."""
    if base:
        if not RTC_BASE_RE.match(base):
            raise SystemExit(f"--rtc-base must be YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS, got {base!r}")
        os.environ["A6700_RTC_BASE"] = base


def check_trace_plugin(value: str | None) -> str | None:
    """``--trace-plugin`` accepts only the log-only window_trace plugin (no other -plugin goes in
    this way: a plugin that writes guest state belongs to the fenced probe tooling)."""
    if not value:
        return None
    lib = value.split(",", 1)[0]
    if Path(lib).name != "libwindow_trace.so" or not Path(lib).is_file():
        raise SystemExit(f"--trace-plugin: {lib} is not an existing libwindow_trace.so")
    return value


def build_qemu_cmd(rundir: Path, drive: Path, opts: str, unimp: bool, hmp: bool,
                   load_tag: str | None = None,
                   cp_link: str | None = None,
                   qmp: str | None = None,
                   pc_gates: tuple[Path, Path] | None = None,
                   runctl_opts: str = "", start_paused: bool = False,
                   loop_watch: tuple[Path, list[str]] | None = None,
                   trace_plugin: str | None = None) -> list[str]:
    if Path(drive).resolve() == EMMC_BASE.resolve() or Path(drive).suffix != ".qcow2":
        raise ValueError(f"refusing to boot the raw base image or a non-overlay drive: {drive}")
    machine = f"sony-a6700,{opts}{runctl_opts}"
    chardev: list[str] = []
    if cp_link:
        if "cp-link=" in opts:
            raise ValueError("--cp-link adds cp-link=chl; do not pass cp-link in --machine-opts")
        machine += ",cp-link=chl"
        chardev = ["-chardev",
                   f"socket,id=chl,path={cp_link},server=on,wait=off,telnet=off"]
    cmd = [str(QBIN), "-M", machine, "-smp", "4", "-m", "4G", "-display", "none",
           "-no-reboot", "-rtc", rtc_spec(), "-serial", f"file:{rundir}/uart0.log",
           "-monitor", f"unix:{rundir}/hmp.sock,server,nowait" if hmp else "none",
           "-kernel", str(KERNEL), "-dtb", str(DTB),
           "-device", f"loader,file={rundir}/kemco.emu.txt,addr=0x400001000,force-raw=on",
           "-device", f"loader,file={INITRD},addr=0x408000000,force-raw=on",
           "-drive", f"if=sd,format=qcow2,file={drive}",
           "-device", f"loader,file={BACKUP},addr=0x404000000,force-raw=on",
           "-device", f"loader,file={AVCAM},addr=0x401000000,force-raw=on"] + chardev
    if SD_CARD is not None:
        cmd += ["-drive", f"if=sd,index=1,format=qcow2,file={Path(drive).parent / SD_OVERLAY_NAME}"]
    # icount forces single-threaded TCG ("No MTTCG when icount is enabled").
    # A6700_MTTCG=1 is an opt-in speed experiment without the deterministic clock.
    if os.environ.get("A6700_MTTCG") == "1":
        cmd += ["-accel", "tcg,thread=multi"]
    else:
        cmd += ["-icount", "shift=1,sleep=off"]
    if qmp:
        cmd += ["-qmp", f"unix:{qmp},server=on,wait=off"]  # M1 harness clock access
    if pc_gates:
        cmd += ["-plugin", pc_gate_plugin_arg(*pc_gates, rundir / "pc_gates.log")]
    if loop_watch:  # E9501: opt-in spin detector (a second -plugin next to the gate plugin)
        cmd += ["-plugin", rcr.loop_watch_plugin_arg(loop_watch[0], loop_watch[1], rundir / "loop_watch.log")]
    if trace_plugin:  # Rec 1: the log-only window_trace plugin (a6700_gate_run --trace ap), checked in main
        cmd += ["-plugin", trace_plugin]
    if unimp:
        # A6700_QEMU_TRACE=ev1,ev2: extra QEMU trace events in the same log (diagnostic, E9453)
        extra = "".join(f",trace:{ev}" for ev in os.environ.get("A6700_QEMU_TRACE", "").split(",")
                        if ev)
        cmd += ["-d", "unimp,guest_errors" + extra, "-D", f"{rundir}/unimp.log"]
    if load_tag:
        cmd += ["-loadvm", load_tag]
    if start_paused:  # P4: the runner sends `cont` over QMP after the snapshot is loaded
        cmd += ["-S"]
    return cmd


def kemco_emu_text() -> str:
    """The kernel command-line loader file written to <rundir>/kemco.emu.txt (console on the PL011)."""
    return KEMCO.read_text().replace(
        "console=ttynull0", "console=ttyAMA0,460800 earlycon=pl011,0xf1000000")


def ap_snapshot_identity(machine_opts: str, *, kemco_text: str | None = None,
                         plugin: Path | None = None, gates_source: Path | None = None) -> dict:
    """Identity of everything an AP snapshot depends on (P4): QBIN hash, machine options, icount mode,
    kernel/dtb/initrd/backup/av-cam hashes, the generated kemco text and the raw eMMC base.  The same
    function serves the runner and the ladder helper, so a manifest compares like for like."""
    return snapshots.collect_identity(
        machine="sony-a6700", machine_opts=machine_opts, icount=SNAPSHOT_ICOUNT, rtc=rtc_spec(), qbin=QBIN,
        inputs={"kernel": KERNEL, "dtb": DTB, "initrd": INITRD, "backup": BACKUP, "av-cam": AVCAM,
                **({"sd": SD_CARD} if SD_CARD is not None else {})},
        generated={"kemco.emu.txt": kemco_text if kemco_text is not None else kemco_emu_text()},
        backing=EMMC_BASE, plugin=plugin, gates_source=gates_source)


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


def clone_overlay(src: Path, dst: Path) -> str:
    """Copy-on-write copy of a qcow2 overlay; returns the method used."""
    if dst.exists():
        raise SystemExit(f"{dst} exists; refusing to reuse a run directory")
    if sys.platform == "darwin":
        if subprocess.run(["cp", "-c", str(src), str(dst)]).returncode == 0:
            return "clonefile"
    elif os.name == "posix":
        if subprocess.run(["cp", "--reflink=auto", str(src), str(dst)]).returncode == 0:
            return "reflink-or-copy"
    shutil.copy2(src, dst)
    return "copy"


LADDER_HINT = "venv/bin/python -m tools.research.a6700_snapshot_ladder build"


def run_target_keys(args: argparse.Namespace, until: list[str], gate_kinds: dict) -> list[str]:
    """The run's target events as ladder keys (gate/machine names, ``uart:<text>``)."""
    uart = f"uart:{args.stop_on_uart.pattern}" if getattr(args, "stop_on_uart", None) else None
    keys = []
    for name in list(until) + [n for n, k in gate_kinds.items() if k == rcr.STOP_TARGET]:
        keys.append(uart if name == "uart-stop" and uart else name)
    if uart:
        keys.append(uart)
    return list(dict.fromkeys(keys))


def choose_start(args: argparse.Namespace, runctl_mode: bool, until: list[str], gate_kinds: dict,
                 gates_src, rundir: Path) -> dict:
    """Cold or snapshot start (owner order, E9396).  Sets args.load_snapshot/snapshot_dir/budget when a
    ladder rung is used; returns the summary block ``{start, reason, ...}``."""
    if getattr(args, "cold", None):
        return {"start": "cold", "reason": f"--cold: {args.cold}", "auto": False}
    if args.load_snapshot:
        return {"start": f"snapshot:{args.load_snapshot}", "reason": "explicit --load-snapshot",
                "auto": False}
    if args.cp_link or getattr(args, "qmp_external", False):
        return {"start": "cold (co-sim)", "auto": False,
                "reason": "co-sim: the link harness owns pair snapshots (E9413, lockstep); "
                          "no AP ladder enforcement"}
    if not runctl_mode:
        return {"start": "cold", "reason": "legacy mode (no run controller, no ladder)", "auto": False}
    if getattr(args, "snapshot_on", None):
        return {"start": "cold", "reason": "--snapshot-on without a parent (ladder base build)",
                "auto": False}
    if os.environ.get("A6700_MTTCG") == "1":
        return {"start": "cold", "reason": "A6700_MTTCG=1 (no -icount, snapshots need it)", "auto": False}
    from tools.research import a6700_snapshot_ladder as ladders
    targets = run_target_keys(args, until, gate_kinds)
    budget_ns = int(args.budget * 1e9) if args.budget is not None else None
    detail: dict = {"auto": True, "targets": targets, "ladder": str(args.ladder)}
    try:
        ladder = ladders.load_ladder(args.ladder)
        if snapshots.machine_option_tokens(ladder.machine_opts) != snapshots.machine_option_tokens(
                args.machine_opts):
            rung, manifest, reasons = None, None, [
                f"the ladder {ladder.name!r} is built for other machine options"]
        else:
            plugin = None
            if gates_src:
                plugin = Path(getattr(args, "pc_gate_plugin", None) or default_gate_plugin()).resolve()
            identity = ap_snapshot_identity(args.machine_opts,
                                            kemco_text=(rundir / "kemco.emu.txt").read_text(),
                                            plugin=plugin, gates_source=gates_src)
            rung, manifest, reasons = ladders.select_start(
                ladder, identity, targets, budget_ns=budget_ns,
                from_rung=getattr(args, "from_rung", None))
    except (ladders.LadderError, snapshots.SnapshotError, OSError) as exc:
        rung, manifest, reasons = None, None, [f"ladder unusable: {exc}"]
    detail["rejected"] = reasons
    if rung is None:
        why = "; ".join(reasons) or "no fresh rung"
        msg = (f"a6700_run: NOTICE: cold boot, no usable snapshot rung for this run ({why[:400]}). "
               f"Build the ladder once per QEMU build: {LADDER_HINT}; pass --cold REASON when the boot "
               "itself is under test.")
        if getattr(args, "require_snapshot", False):
            raise SystemExit(msg.replace("NOTICE: cold boot", "REFUSED (--require-snapshot)"))
        print(msg, file=sys.stderr)
        return dict(detail, start="cold", reason=f"no usable ladder rung: {why}")
    args.load_snapshot = rung.tag
    args.snapshot_dir = str(ladder.snapshot_dir)
    detail.update(start=f"snapshot:{rung.tag}", rung=rung.name, snapshot_dir=str(ladder.snapshot_dir),
                  rung_guest_ns=manifest.get("guest_ns"), rung_icount=manifest.get("icount"),
                  reason=f"auto: latest fresh rung {rung.name!r} before the run's targets/budget")
    if args.budget is not None:
        # The cold run's budget ends at guest time `budget`; runctl counts from the load point.
        detail["budget_s_requested"] = args.budget
        args.budget = (budget_ns - int(manifest["guest_ns"])) / 1e9
        detail["budget_s_effective"] = args.budget
    if args.fault_on or args.fail_on_uart:
        detail["note"] = ("--fault-on/--fail-on-uart watch only the part after the load point; the rung "
                          "chain reached its events without these watches")
    print(f"a6700_run: start from snapshot rung {rung.name!r} (guest {manifest.get('guest_ns')} ns, "
          f"icount {manifest.get('icount')}); --cold REASON boots cold", file=sys.stderr)
    return detail


def run(args: argparse.Namespace) -> dict:
    rundir = Path(args.rundir).resolve()
    # P4: --snapshot-dir keeps the qcow2 overlay (one per rung chain) and the manifests apart from
    # the run outputs; without it the overlay lives in the run directory as before.
    snap_dir = Path(args.snapshot_dir).resolve() if getattr(args, "snapshot_dir", None) else rundir
    overlay = snap_dir / snapshots.OVERLAY_NAME
    snap_on = getattr(args, "snapshot_on", None)
    if args.load_snapshot:
        if not overlay.exists():
            raise SystemExit(f"--load-snapshot needs {overlay} from a --snapshot-at/--snapshot-on run")
        rundir.mkdir(parents=True, exist_ok=True)
    else:
        if overlay.exists():
            raise SystemExit(f"{overlay} exists; refusing to reuse a run/snapshot directory "
                             "(extend an existing chain with --load-snapshot TAG)")
        rundir.mkdir(parents=True, exist_ok=True)
        snap_dir.mkdir(parents=True, exist_ok=True)
    (rundir / "kemco.emu.txt").write_text(kemco_emu_text())
    for stale in ("uart0.log", "run.out", "unimp.log", "hmp.sock",
                  "gates.json", "gates.json.tmp", "pc_gates.log", "loop_watch.log", "runctl.jsonl",
                  "qmp.sock", "gates.effective.txt"):
        (rundir / stale).unlink(missing_ok=True)
    if args.cp_link:
        Path(args.cp_link).unlink(missing_ok=True)
    tag = f"t{int(args.snapshot_at)}" if args.snapshot_at is not None else None
    machine_opts = args.machine_opts
    if getattr(args, "log_level", ""):
        machine_opts += f",log-level={args.log_level}"
    scanout_dir = rundir / "scanout"
    if args.scanout:
        # Log-only display-scanout tap (E9271, per-draw log E9392); never reuse a directory.
        if "display-scanout" in machine_opts or "scanout-" in machine_opts:
            raise SystemExit("--scanout adds display-scanout; do not pass it in --machine-opts")
        if scanout_dir.exists():
            raise SystemExit(f"{scanout_dir} exists; refusing to reuse a scanout directory")
        scanout_dir.mkdir()
        machine_opts += f",display-scanout=on,scanout-dir={scanout_dir},scanout-console=off"
        if getattr(args, "scanout_max_frames", None):
            machine_opts += f",scanout-max-frames={args.scanout_max_frames}"
    # runctl mode (default): the machine's run controller ends the run; legacy: the v1 monitor.
    runctl_mode = not getattr(args, "legacy", True)
    until = rcr.split_names(getattr(args, "until", None))
    fault_on = rcr.split_names(getattr(args, "fault_on", None))
    snap_tag = None
    if snap_on:  # P4: the snapshot event must end the run, so it is a target event
        if not runctl_mode:
            raise SystemExit("--snapshot-on needs the run controller (runctl mode)")
        if args.cp_link or getattr(args, "qmp_external", False):
            raise SystemExit("--snapshot-on does not support --cp-link/--qmp-external (the link harness "
                             "owns QMP; the AP machine blocks snapshots with cp-link)")
        snap_tag = snapshots.validate_tag(getattr(args, "snapshot_tag", None)
                                          or snapshots.default_tag(snap_on))
        until = list(dict.fromkeys(until + [snap_on]))
    if (snap_on or args.load_snapshot) and runctl_mode and os.environ.get("A6700_MTTCG") == "1":
        raise SystemExit("snapshots need -icount (deterministic clock): unset A6700_MTTCG")
    pc_gates = None
    gates_src = getattr(args, "pc_gates", None)
    gate_kinds: dict = {}
    plugin_sha = None
    if gates_src:
        plugin = Path(getattr(args, "pc_gate_plugin", None) or default_gate_plugin()).resolve()
        gate_file = Path(gates_src).resolve()
        for need in (plugin, gate_file):
            if not need.is_file():
                raise SystemExit(f"--gates/--pc-gates needs {need} "
                                 "(build: emulators/qemu-a6700/build_qemu.sh writes plugins/<build-id>/)")
        plugin_sha = rcr.sha256_file(plugin)
        if runctl_mode:
            effective = rundir / "gates.effective.txt"
            gate_kinds = rcr.effective_gates(gate_file, effective, until, fault_on)
            pc_gates = (plugin, effective)
        else:
            pc_gates = (plugin, gate_file)
    elif runctl_mode and fault_on:
        raise SystemExit("--fault-on names PC gates: it needs --gates FILE")
    loop_watch = None
    if getattr(args, "loop_watch", None) is not None:
        lw_tokens = rcr.parse_loop_watch_spec(args.loop_watch)
        lw_plugin = Path(getattr(args, "loop_watch_plugin", None)
                         or rcr.find_gate_plugin(BOOT / "plugins", QBIN, "loop_watch")).resolve()
        if not lw_plugin.is_file():
            raise SystemExit(f"--loop-watch needs {lw_plugin} "
                             "(build: emulators/qemu-a6700/build_qemu.sh writes plugins/<build-id>/)")
        loop_watch = (lw_plugin, lw_tokens)
    # Owner order (E9396): AP runs start from the snapshot ladder; a cold boot needs --cold REASON.
    start = choose_start(args, runctl_mode, until, gate_kinds, gates_src, rundir)
    if start["start"].startswith("snapshot:") and start.get("auto"):
        snap_dir = Path(start["snapshot_dir"])
        overlay = snap_dir / snapshots.OVERLAY_NAME
    runctl_opts = ""
    jsonl = rundir / "runctl.jsonl"
    qmp_path = getattr(args, "qmp", None)
    uart_stop = [rcr.literal_marker(args.stop_on_uart, "--stop-on-uart")] if (
        runctl_mode and args.stop_on_uart) else []
    uart_fail = [rcr.literal_marker(p, "--fail-on-uart") for p in args.fail_on_uart] if runctl_mode else []
    if runctl_mode:
        qmp_path = str(rcr.qmp_socket_path(rundir, qmp_path))
        until_all = list(dict.fromkeys(
            until + [n for n, k in gate_kinds.items() if k == rcr.STOP_TARGET]
            + (["uart-stop"] if uart_stop else [])))
        runctl_opts = rcr.runctl_machine_opts(
            out=jsonl, budget_s=args.budget, idle_s=args.idle,
            idle_max_insns=args.idle_max_insns, until=until_all,
            uart_stop=uart_stop, uart_fail=uart_fail)
    # P4: identity of everything a snapshot depends on; a --load-snapshot run verifies the manifest first.
    snap_identity: dict | None = None
    snap_manifest: dict | None = None
    snap_load = bool(args.load_snapshot and runctl_mode)
    if snap_on or snap_load:
        try:
            if snap_on:
                snapshots.check_event_known(snap_on, gate_kinds, bool(uart_stop))
            snap_identity = ap_snapshot_identity(
                args.machine_opts, kemco_text=(rundir / "kemco.emu.txt").read_text(),
                plugin=pc_gates[0] if pc_gates else None, gates_source=gates_src)
            if snap_load:
                snap_manifest = snapshots.verify_for_load(snap_dir, args.load_snapshot, snap_identity)
        except snapshots.SnapshotError as exc:
            raise SystemExit(f"a6700_run: {exc}")
    if snap_load and not snap_on and snap_dir != rundir:
        # A load-only run never writes the ladder/chain overlay: it boots a clone (APFS clonefile or
        # reflink where possible), so the rung tags stay immutable and parallel runs do not collide.
        clone = rundir / snapshots.OVERLAY_NAME
        start["overlay_clone"] = {"source": str(overlay), "path": str(clone),
                                  "method": clone_overlay(overlay, clone)}
        if SD_CARD is not None:
            sd_src = overlay.parent / SD_OVERLAY_NAME
            if not sd_src.exists():
                raise SystemExit(f"a6700_run: A6700_SD is set but {sd_src} is missing")
            start["sd_overlay_clone"] = {"source": str(sd_src),
                                         "method": clone_overlay(sd_src, rundir / SD_OVERLAY_NAME)}
        overlay = clone
    elif not args.load_snapshot:
        subprocess.run(make_overlay_cmd(EMMC_BASE, overlay), check=True)
        if SD_CARD is not None:
            sd_ov = overlay.parent / SD_OVERLAY_NAME
            if sd_ov.exists():
                sd_ov.unlink()
            subprocess.run(make_overlay_cmd(SD_CARD, sd_ov), check=True)
    cmd = build_qemu_cmd(rundir, overlay, machine_opts, args.unimp,
                         hmp=(tag is not None or bool(args.load_snapshot)) and not runctl_mode,
                         load_tag=args.load_snapshot, cp_link=args.cp_link,
                         qmp=qmp_path,
                         pc_gates=pc_gates, runctl_opts=runctl_opts, start_paused=snap_load,
                         loop_watch=loop_watch, trace_plugin=check_trace_plugin(getattr(args, "trace_plugin", None)))
    qsha = hashlib.sha256(QBIN.read_bytes()).hexdigest()
    t0 = time.time()
    snap: dict = {}
    snap_state: dict = {}
    gate_state: dict = {}
    # E9850: an AP+CP co-sim run (--cp-link) boots the camera-app firmware, for which
    # the boot-chain gate table never advances past kernel-boot (no BusyBox banner, the
    # PCIe enumeration is in the un-captured pre-serial window, the cp-link peer never
    # prints the stub-CP endpoint-chain model strings).  Use the co-sim milestone track
    # there; standalone AP runs keep the boot-chain table.
    if getattr(args, "cp_link", None):
        watch = GateWatch(gates=cosim_gates(), deadlines=COSIM_DEADLINES)
    else:
        watch = GateWatch()
    rules = StopRules(t0=t0, success=args.stop_on_uart, fail=tuple(args.fail_on_uart),
                      stall_after=args.stall_after, max_wall=args.max_wall)
    outcome = None
    with open(rundir / "run.out", "w") as out:
        proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, **_detach_kwargs())
        try:
            if runctl_mode:
                guard = args.max_wall if getattr(args, "max_wall_set", False) else rcr.RUNCTL_GUARD_AP_S
                if getattr(args, "qmp_external", False):  # P3: the link harness owns QMP
                    outcome = rcr.wait_external(proc, jsonl, guard, t0, terminate_tree,
                                                [rundir / "uart0.log", rundir / "run.out"])
                else:
                    outcome = rcr.drive(proc, Path(qmp_path), jsonl, guard, t0, terminate_tree,
                                        [rundir / "uart0.log", rundir / "run.out"],
                                        on_final=snapshots.make_on_final(snap_on, snap_tag, snap_state)
                                        if snap_on else None,
                                        cont_on_connect=snap_load)
                verdict, reason = outcome.verdict["name"], outcome.reason
            else:
                if tag:
                    threading.Thread(target=snapshot_watcher, daemon=True,
                                     args=(rundir, args.snapshot_at, tag, proc, snap)).start()
                verdict, reason = monitor(rundir, proc, watch, rules, args.stall_kill, gate_state)
        finally:
            # Ctrl-C, SIGTERM (install_term_handler) or a monitor error: never leave QEMU.
            terminate_tree(proc)
        wall = round(time.time() - t0, 1)
    if runctl_mode:
        # QEMU is gone: feed the finished logs to the gate table (post hoc, observer-free) and keep
        # the model lines, which run.out loses when the big logs are deleted.
        for line in LineTail(rundir / "uart0.log").poll():
            watch.feed("uart", line)
        mtail = LineTail(rundir / "run.out")
        with open(rundir / "model.log", "a", encoding="utf-8") as fh:
            for line in mtail.poll():
                watch.feed("model", line)
                if line.startswith("a6700-"):
                    fh.write(line + "\n")
        state, gate, why = watch.verdict(watch.guest_time)
        gate_state["gate_verdict"] = [state, gate, why]
        wall = outcome.wall_seconds
        status = rcr.summary_fields(outcome)["exit_status"]
    elif verdict == "exited":
        status = f"exit {proc.returncode}"
    else:
        status = f"{verdict} at {wall} s wall: {reason}; QEMU terminated"
    info = {"qemu_binary": str(QBIN), "qemu_sha256": qsha, "qemu_pid": proc.pid, "rtc": rtc_spec(),
            "command": cmd, "exit_status": status,
            "verdict": verdict, "verdict_reason": reason, "returncode": proc.returncode,
            "wall_seconds": wall, "gate_verdict": gate_state.get("gate_verdict"),
            "stop_rules": {"stop_on_uart": args.stop_on_uart and args.stop_on_uart.pattern,
                           "fail_on_uart": [p.pattern for p in args.fail_on_uart],
                           "stall_after": args.stall_after, "max_wall": args.max_wall,
                           "stall_kill": args.stall_kill, "log_cap_bytes": rules.log_cap},
            "gates": write_gates_json(rundir, watch)}
    if runctl_mode:
        info["mode"] = "runctl"
        info["runctl_config"] = {"budget_s": args.budget, "idle_s": args.idle,
                                 "idle_max_insns": args.idle_max_insns, "until": until,
                                 "fault_on": fault_on, "guard_wall_s": guard,
                                 "ended_by": outcome.ended_by, "qmp_error": outcome.qmp_error,
                                 "qmp_socket": qmp_path, "runctl_out": str(jsonl),
                                 "qmp_owner": "harness" if getattr(args, "qmp_external", False)
                                 else "runner"}
        info = verdicts.summary_v2(info, outcome.verdict, outcome.runctl)
    else:
        info["mode"] = "legacy"
    info["start"] = start["start"]
    info["start_reason"] = start["reason"]
    info["start_detail"] = start
    if snap or tag:
        info["snapshot"] = dict(snap, tag=tag)
    if snap_on:
        # QEMU is gone: pin the qcow2 snapshot entry and write the manifest (never before the exit).
        snapshots.finalize_manifest(state=snap_state, snapdir=snap_dir, identity=snap_identity,
                                    verdict=outcome.verdict, parent=args.load_snapshot or None)
        if not snap_state:
            snap_state.update(requested=snap_on, tag=snap_tag, saved=False,
                              reason="the run ended before a verdict hook ran")
        info["snapshot"] = dict(snap_state, snapshot_dir=str(snap_dir))
    if snap_load:
        info["snapshot_loaded"] = {"tag": args.load_snapshot, "snapshot_dir": str(snap_dir),
                                   "manifest": str(snapshots.manifest_path(snap_dir, args.load_snapshot)),
                                   "identity_sha256": snap_manifest.get("identity_sha256"),
                                   "event": snap_manifest.get("event"),
                                   "guest_ns": snap_manifest.get("guest_ns"),
                                   "icount": snap_manifest.get("icount"),
                                   "first_runctl_line": snapshots.first_runctl_line(jsonl),
                                   "connect_wall_s": outcome.connect_wall_s}
    if pc_gates:
        info["pc_gates"] = {"plugin": str(pc_gates[0]), "plugin_sha256": plugin_sha,
                            "gates_file": str(pc_gates[1]),
                            "gates_source": str(gates_src), "gates_source_sha256": rcr.sha256_file(Path(gates_src)),
                            "gates": parse_pc_gates(rundir / "pc_gates.log")}
    if loop_watch:
        info["loop_watch"] = rcr.loop_watch_summary(loop_watch[0], loop_watch[1], rundir / "loop_watch.log")
    if getattr(args, "trace_plugin", None):
        info["trace_plugin"] = args.trace_plugin
    if args.scanout:
        from tools.research import a6700_scanout
        info["scanout"] = a6700_scanout.summarize(scanout_dir)
        if args.scanout_png:
            info["scanout"]["png"] = a6700_scanout.write_pngs(scanout_dir, info["scanout"])
    summary = write_summary(rundir, info, args.keep_big_logs)
    # QEMU is gone and summary.json/verdict are final: only now compress the large logs.
    return log_store.finish_run(rundir, summary, getattr(args, "no_compress_logs", False))


class _MaxWallAction(argparse.Action):
    """Store --max-wall and remember that it was given (runctl mode has its own guard default)."""

    def __call__(self, parser, namespace, values, option_string=None):
        setattr(namespace, self.dest, values)
        namespace.max_wall_set = True


def resolve_legacy(args: argparse.Namespace, ap: argparse.ArgumentParser) -> bool:
    """Mode selection: runctl by default, ``--legacy`` for v1.

    A caller that owns the QMP socket (``--qmp``, the link harness) or uses the HMP snapshot
    flags keeps the v1 behaviour unless ``--runctl`` forces runctl.  The v1-only stall flags are
    refused in runctl mode.
    """
    from tools.research import probe_fence  # Rec 4: the probe plugin only in probe-* run directories
    qargs = getattr(args, "qemu_arg", None)
    if isinstance(qargs, (list, tuple)) and probe_fence.argv_is_probe(qargs) \
            and not probe_fence.is_probe_name(Path(str(args.rundir)).resolve().as_posix()):
        ap.error("FENCE: the probe_poke plugin is loaded only in a probe run directory "
                 "(name probe-* or *-probe-*; use a6700_gate_run --probe-poke)")
    if args.legacy and args.runctl:
        ap.error("--legacy and --runctl exclude each other")
    if getattr(args, "qmp_external", False) is True:
        # P3: the link harness owns QMP; runctl mode with --qmp/--cp-link allowed.
        if args.legacy:
            ap.error("--qmp-external is a runctl mode option; it excludes --legacy")
        if not args.qmp:
            ap.error("--qmp-external needs --qmp SOCKET (the socket the harness connects to)")
        args.runctl = True
    if getattr(args, "snapshot_on", None):
        # P4: --snapshot-on is a runctl feature (savevm at the controller's stop, manifest after the exit).
        if args.legacy:
            ap.error("--snapshot-on needs the run controller; it excludes --legacy")
        args.runctl = True
    elif (getattr(args, "snapshot_tag", None) or getattr(args, "snapshot_dir", None)) and not (
            args.load_snapshot or args.snapshot_at is not None):
        ap.error("--snapshot-tag/--snapshot-dir need --snapshot-on, --load-snapshot or --snapshot-at")
    implied = bool(args.qmp or args.cp_link or args.snapshot_at is not None or args.load_snapshot)
    legacy = args.legacy or (implied and not args.runctl)
    if not legacy:
        if args.stall_after is not None or args.stall_kill:
            ap.error("--stall-after/--stall-kill are host-time gates: use --legacy (verdict "
                     "legacy-stall), or --idle/--budget in runctl mode")
        if args.snapshot_at is not None:
            ap.error("--snapshot-at needs HMP: use --legacy (runctl mode: --snapshot-on EVENT)")
    elif not args.legacy:
        print("a6700_run: --qmp/--cp-link/--snapshot flag given: v1 (legacy) monitor; pass --runctl to force "
              "the run controller", file=sys.stderr)
    return legacy


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__.split("\n")[0],
        epilog="Stop gates are observer-free (uart0.log, run.out and process state only). "
               "Recommended: --stall-after 120 --stop-on-uart REGEX --fail-on-uart REGEX, "
               "and a small --max-wall. The verdict is written as `verdict` in summary.json.")
    ap.add_argument("rundir")
    ap.add_argument("--machine-opts", default=DEFAULT_OPTS)
    ap.add_argument("--max-wall", "--timeout", dest="max_wall", type=float, action=_MaxWallAction,
                    default=MAX_WALL_DEFAULT, metavar="SECONDS",
                    help=f"host guard in wall seconds (verdict `guard`, exit 40, never a guest result). "
                         f"Default: runctl mode {rcr.RUNCTL_GUARD_AP_S:g}, --legacy {MAX_WALL_DEFAULT:g} "
                         "(the v1 hard cap); --timeout is the old name")
    ap.add_argument("--legacy", action="store_true",
                    help="v1 host-time monitor (uart0.log tail, --stall-after, --stall-kill, wall cap, "
                         "exit code 0) instead of the run controller; implied by --qmp, --cp-link "
                         "(link harness, P3) and --snapshot-at/--load-snapshot")
    ap.add_argument("--runctl", action="store_true",
                    help="force runctl mode even with --qmp/--snapshot flags (the runner then owns the "
                         "QMP socket)")
    ap.add_argument("--qmp-external", action="store_true",
                    help="P3 runctl mode where the link harness owns QMP (needs --qmp): the runner only "
                         "launches QEMU, waits for the exit and reads the verdict from runctl.jsonl; "
                         "implies --runctl")
    ap.add_argument("--budget", type=float, default=None, metavar="GUEST_S",
                    help="runctl: guest-time budget since machine start (verdict `budget`, exit 11); "
                         "WFE/busy-poll spins end here, not as idle")
    ap.add_argument("--idle", type=float, default=None, metavar="GUEST_S",
                    help="runctl: idle window in guest seconds (verdict `idle`, exit 10; machine "
                         "default 5, 0 = off)")
    ap.add_argument("--idle-max-insns", type=int, default=None, metavar="N",
                    help="runctl: idle needs fewer than N guest instructions per window (machine "
                         "default 50000000, 0 = off; tuning value)")
    ap.add_argument("--until", action="append", default=[], metavar="EVENT[,EVENT]",
                    help="runctl: target events that end the run as `reached` (exit 0): gate names of "
                         "--gates (gets stop=target), content-frame, uart-stop, ...; repeatable")
    ap.add_argument("--fault-on", action="append", default=[], metavar="GATE[,GATE]",
                    help="runctl: gate names of --gates that end the run as `fault` (exit 20; "
                         "gets stop=fault)")
    ap.add_argument("--stop-on-uart", type=_regex, metavar="REGEX",
                    help="success marker: a matching uart0.log line ends the run")
    ap.add_argument("--fail-on-uart", type=_regex, action="append", default=[], metavar="REGEX",
                    help="fail marker, repeatable: a matching uart0.log line ends the run")
    ap.add_argument("--stall-after", type=float, default=None, metavar="SECONDS",
                    help="end the run when no new uart bytes arrive for SECONDS (off by default; "
                         "use 120 or more for kernel boots: 20 s stops a slow phase)")
    ap.add_argument("--unimp", action="store_true", help="enable -d unimp,guest_errors log (default off)")
    ap.add_argument("--log-level", choices=("full", "summary"), default="",
                    help="append log-level=... to the machine options: summary (the model default) "
                         "caps high-frequency -d unimp lines at 64 per site plus an exit summary; "
                         "full writes every line. Not passed unless given (older binaries lack it)")
    ap.add_argument("--cp-link", metavar="SOCKET",
                    help="typed CP link peer: adds -chardev socket,id=chl,path=SOCKET "
                         "(server) and cp-link=chl to --machine-opts; the fake peer "
                         "is artifacts/a6700-boot/analysis/a6700-link/peer.py")
    ap.add_argument("--qmp", metavar="SOCKET",
                    help="M1: add -qmp unix:SOCKET,server=on,wait=off (link harness clock access)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--snapshot-at", type=float, metavar="GUEST_SECONDS",
                   help="legacy (HMP, host UART time): savevm t<N> once the UART guest clock passes N")
    g.add_argument("--load-snapshot", metavar="TAG",
                   help="resume from TAG (-loadvm). Legacy: <rundir>/emmc.qcow2 from --snapshot-at. With "
                        "--runctl (or --snapshot-on): the manifest <snapshot-dir>/TAG.manifest.json is verified "
                        "first (QEMU binary hash, machine options, icount, input hashes, qcow2 snapshot "
                        "entry; any mismatch refuses), budget/idle then count from the load point")
    ap.add_argument("--snapshot-on", metavar="EVENT",
                    help="runctl: end the run at EVENT (a --gates name, content-frame or uart-stop), take one "
                         "savevm over QMP while paused there, write <snapshot-dir>/<tag>.manifest.json and "
                         "quit (exit 50 if the verdict was fine but no snapshot was written). Combine with "
                         "--load-snapshot PARENT to extend a chain in the same overlay")
    ap.add_argument("--snapshot-tag", metavar="TAG", default=None,
                    help="tag for --snapshot-on (1..32 chars [A-Za-z0-9_.-]; default ev-<event>)")
    ap.add_argument("--snapshot-dir", metavar="DIR", default=None,
                    help="directory holding emmc.qcow2 (the overlay with all tags of a chain) and the "
                         "manifests; default: the run directory. Run outputs always go to <rundir>")
    ap.add_argument("--cold", metavar="REASON", default=None,
                    help="runctl: boot cold instead of from the snapshot ladder (only when the boot itself "
                         "is under test); REASON goes into summary.json `start_reason`")
    ap.add_argument("--require-snapshot", action="store_true",
                    help="runctl: refuse to boot cold when no usable ladder rung exists (agents)")
    ap.add_argument("--from-rung", metavar="RUNG", default=None,
                    help="runctl: the run's targets lie after ladder rung RUNG (for targets the ladder's "
                         "event_order does not know, e.g. a new gate after G7b)")
    ap.add_argument("--ladder", type=Path, default=None, metavar="FILE",
                    help="snapshot ladder definition for the automatic start (default "
                         "tools/research/a6700_snapshot_ladder.toml)")
    ap.add_argument("--scanout", action="store_true",
                    help="log-only display-scanout tap: <rundir>/scanout/draws.jsonl and "
                         "snapshots; summary.json gets a `scanout` block (draws_logged, "
                         "non_clear_draws, content_frame_reached, ...)")
    ap.add_argument("--scanout-png", action="store_true",
                    help="with --scanout: PNGs for the first non-clear, first content and "
                         "last snapshots")
    ap.add_argument("--scanout-max-frames", type=int, default=None, metavar="N",
                    help="with --scanout: raw snapshot files kept (machine default 64, "
                         "clamped to 1..1024)")
    ap.add_argument("--pc-gates", "--gates", dest="pc_gates", metavar="FILE", type=Path,
                    help="AP PC-gate plugin: first hit, hit count, icount per gate listed in "
                         "FILE (pc_gate_trace.c syntax, appFw gates are module-relative; a "
                         "`stop=target|fault` token ends the run in runctl mode); output "
                         "<rundir>/pc_gates.log and a `pc_gates` block (plugin SHA-256) in "
                         "summary.json; off by default")
    ap.add_argument("--pc-gate-plugin", metavar="PATH", type=Path, default=None,
                    help="plugin library for --gates (default: plugins/<build-id>/ next to QBIN's "
                         "build, see build_qemu.sh)")
    ap.add_argument("--loop-watch", dest="loop_watch", nargs="?", const="", default=None, metavar="SPEC",
                    help="opt-in spin detector plugin (loop_watch.c, E9501): SPEC = comma separated "
                         "key=value (w=50M,k=8,cover=80,allow=PC:PC,max=16,action=report|stop,"
                         "stop_after=1,mem=N,resets=4,regs=on|off; empty = defaults); report in "
                         "<rundir>/loop_watch.log and a `loop_watch` block (plugin SHA-256, args) in "
                         "summary.json; action=stop ends the run as a runctl `fault` event; action=ff "
                         "(E9505, needs ram=LO-HI:...; stores=none|fixpoint, mmio=PAGE:..., ffset=N, "
                         "skiplog=all|N) skips verified spin iterations exactly; off by default")
    ap.add_argument("--loop-watch-plugin", dest="loop_watch_plugin", metavar="PATH", type=Path, default=None,
                    help="plugin library for --loop-watch (default: plugins/<build-id>/ next to QBIN)")
    ap.add_argument("--trace-plugin", dest="trace_plugin", metavar="LIB,ARGS", default=None,
                    help="Rec 1: load the log-only window_trace plugin (LIB must be libwindow_trace.so; "
                         "a6700_gate_run --trace ap passes it). Not part of the snapshot or pair identity")
    ap.add_argument("--keep-big-logs", action="store_true")
    ap.add_argument("--no-compress-logs", action="store_true",
                    help="keep large logs uncompressed (default: gzip logs >= 8 MiB after the run, "
                         "verified, SHA-256 in compressed.json; summary.json `compressed_logs`)")
    ap.add_argument("--rtc-base", metavar="ISO", default=None,
                    help=f"guest RTC base date, -rtc base=ISO,clock=vm (default A6700_RTC_BASE or "
                         f"{RTC_BASE_DEFAULT}; part of the snapshot identity, E9463)")
    ap.add_argument("--stall-kill", action="store_true",
                    help="head-freeze stop: end QEMU when a gate misses its guest-time deadline")
    args = ap.parse_args(argv)
    set_rtc_base(args.rtc_base)
    if args.scanout_png and not args.scanout:
        ap.error("--scanout-png needs --scanout")
    args.legacy = resolve_legacy(args, ap)
    if args.cold and (args.load_snapshot or args.require_snapshot or args.from_rung):
        ap.error("--cold excludes --load-snapshot, --require-snapshot and --from-rung")
    if args.ladder is None:
        args.ladder = DEFAULT_LADDER
    install_term_handler()
    s = run(args)
    print(f"verdict={s['verdict']} ({s['verdict_reason']}); {s['exit_status']}; "
          f"last UART t={s['last_uart_guest_time']}")
    if args.legacy:
        return 0  # v1 behaviour: the exit code never carried the verdict
    code = (s.get("run_verdict") or {"exit_code": 0})["exit_code"]
    snap = s.get("snapshot") or {}
    if getattr(args, "snapshot_on", None):
        print(f"snapshot: {'saved ' + snap.get('tag', '') if snap.get('saved') else 'NOT TAKEN: ' + str(snap.get('reason'))}"
              f" ({snap.get('manifest') or 'no manifest'})")
        if code == 0 and not snap.get("saved"):
            return snapshots.EXIT_SNAPSHOT_FAILED
    return code


if __name__ == "__main__":
    sys.exit(main())
