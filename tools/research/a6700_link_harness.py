"""Repeatable host harness for the ILCE-6700 AP<->CP typed socket link.

Offline host tooling only: no camera, USB, SD or host ``/dev/mem`` access, no
gdbstub and no monitor.  The harness owns one fresh run directory, one UNIX
socket path and at most two child process groups, and it kills only those
(never by name or by pattern).

Topology for ``--side ap``::

    harness process
     |-- spawn (own group)  runner: python -m tools.research.a6700_run <dir>/ap
     |                          `-- spawn (own group) QEMU sony-a6700
     |                              -chardev socket,id=chl,path=SOCK,server=on,wait=off
     |                              -M sony-a6700,<opts>,cp-link=chl
     `-- peer on SOCK:  --peer fake spawns artifacts/.../a6700-link/peer.py
                        (own group), or --peer protocol drives
                        tools.research.a6700_link.Peer in this process.

Topology for ``--side both`` - one server socket per machine with the host
bridge in the middle (two shadows, two pages; the single-buffer loopback of
E9215 8 stays forbidden)::

    harness process
     |-- spawn (own group)  AP runner: python -m tools.research.a6700_run <dir>/ap
     |                          `-- QEMU sony-a6700, 4G,  -chardev ...,path=SOCK_AP
     |-- spawn (own group)  CP runner: python -m tools.research.a6700_cp_run <dir>/cp
     |                          `-- QEMU sony-a6700-cp, ~2G, -chardev ...,path=SOCK_CP
     `-- bridge in this process: two a6700_link.Peer endpoints
            AP QEMU SOCK_AP <-> Peer(role CP) [bridge] Peer(role AP) <-> CP QEMU SOCK_CP

    Routing (the wire space names the receiver's memory):
      AP  WRITE space CP_RING PA 0x03F80000..0x03FFFFFF -> CP guest ring pages
      AP  WRITE space AP                              -> refused (AP self-shadow loop)
      CP  WRITE space AP     PA 0x403F80000..0x403FFFFFF -> AP peer shadow
      CP  WRITE space CP_RING                          -> refused (CP self-DRAM loop)
      AP  READ_REQ CP_RING/CP_POOL -> CP transport answers READ_RESP -> AP
      CP  READ_RESP -> the AP request it answers; no outstanding id is refused
      BELL -> the opposite machine's bell input
              (CP: INTID 290 ch 0 / 289 ch 1 edge; AP: P17.4/INTID 92 event)

``--side cp`` runs only the CP machine and drives the reference
``a6700_link.Peer`` as the AP role in this process (the E9225 ``peer.py`` is a
CP-role peer for the AP machine and is not used here).

QEMU listens on each SOCK (``server=on,wait=off``); each peer connects and
retries until the listening socket appears.

The harness validates both ends against the documented contract
(docs/evidence/9242-a6700-link-protocol.md, docs/evidence/9241-a6700-cp-link-ap.md, E9225) and writes one
JSON receipt at ``<harness-dir>/harness.json``:

  * HELLO: the AP endpoint's role and payload bound, and the peer's HELLO;
  * sequence: strict per-direction order (the protocol Peer enforces
    expected == received on every frame; the fake peer refuses a gap; both end
    the link closed on a violation);
  * frames: every bank-A publish is 3 parts (32/4/4) at a real slot, the LOW
    tail word and the LOW flag word of one AP-produced CP ring window; the ack
    is applied by the AP and one BELL raises P17.4;
  * no ERROR frame, no out-of-allow-list write, no ``PCIeDMAC transfer fail``.

Fail-closed rules: a refusal is terminal and the receipt records it; nothing
is synthesised (the protocol session never answers a READ_REQ - the fake peer
remains the only serving test double); every wait is bounded by an explicit
deadline, so there is no unbounded sleep anywhere in this module.

Usage (from the repository root)::

  python -m tools.research.a6700_link_harness <harness-dir> [--side ap]
      [--peer fake|protocol] [--machine-opts OPTS] [--socket PATH]
      [--qemu-timeout 35] [--connect-timeout 40] [--peer-timeout 70] [--dry-run]

Exit codes: 0 pass or dry-run, 1 a run that failed validation or refused
mid-run, 2 a pre-flight refusal (CP endpoint absent, missing inputs, an
existing harness directory) - nothing was started.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import os
import re
import select
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path
from typing import Callable, Optional

from project_paths import PROJECT_ROOT
from tools.research import a6700_cp_run
from tools.research import a6700_link as link
from tools.research import a6700_run
from tools.research import a6700_timebase as tbase

__all__ = [
    "HarnessError",
    "HarnessPlan",
    "SidePlan",
    "ProtocolPeerSession",
    "ProtocolAPSession",
    "BridgeRouter",
    "BridgeSession",
    "RouteDecision",
    "ProcessSet",
    "AP_MACHINE_OPTS",
    "CP_ENDPOINT_IMPLEMENTED",
    "CP_IMAGE",
    "CP_BACKUP",
    "CP_TOMCO",
    "CP_PRELOADS",
    "CP_OPTION_FLAGS",
    "CP_AIF_FAMILY",
    "CP_CAMTDL_PORTS",
    "CP_TDLAIF_PORTS",
    "GOLDEN_WRITE",
    "build_plan",
    "connect_bounded",
    "default_socket_dir",
    "parse_ap_model_log",
    "parse_cp_model_log",
    "prepare_socket_path",
    "run_harness",
    "validate_publish_geometry",
    "main",
]

#: Receipts live under this git-ignored root (one directory per run).
HARNESS_ROOT = PROJECT_ROOT / "artifacts" / "a6700-boot" / "analysis" / "a6700-link-harness"

#: The E9225 fake CP peer (a git-ignored artifact; --peer protocol needs none).
PEER_SCRIPT = PROJECT_ROOT / "artifacts" / "a6700-boot" / "analysis" / "a6700-link" / "peer.py"

#: The E9225 section 5.2 opt-in machine set of run-cp-link-5.  ``cp-link``
#: requires ``gpio-model=on,cp-stub=on`` and routes only with
#: ``pcie-ep=on,pciedma=on``; the runner appends ``cp-link=chl`` itself.
AP_MACHINE_OPTS = ",".join([
    "gpe-execute=on", "gpe-draw=on", "hwtimer-irq=on", "sfifo-complete=on",
    "sysv-clock=on", "adc-complete=on", "gpio-model=on", "cp-stub=on",
    "pcie-ep=on", "pciedma=on", "crypt-window-wait=on",
])

#: The CP machine (sony-a6700-cp) now has the typed ``cp-link`` endpoint
#: (E9254) and ``a6700_cp_run --cp-link``; the constant stays as the explicit
#: gate so a build without that endpoint still refuses --side cp|both.
CP_ENDPOINT_IMPLEMENTED = True

#: CP-machine inputs of the E9254 receipt (docs/evidence/9254-... section 8).
CP_IMAGE = PROJECT_ROOT / "artifacts" / "a6700-boot" / "cp-fw" / "cpapp-b.bin"
CP_TOMCO = PROJECT_ROOT / "artifacts" / "a6700-boot" / "cp-fw" / "tomco.txt"
CP_BACKUP = (PROJECT_ROOT / "artifacts" / "a6700-boot" / "analysis"
             / "cp-preload-smoke" / "Backup-mapB.bin")
CP_PRELOADS = (
    (0x09A08E00, PROJECT_ROOT / "artifacts" / "a6700-boot" / "cp-fw" / "DmmCfg.bin"),
    (0xFE040050, PROJECT_ROOT / "artifacts" / "a6700-boot" / "analysis"
                  / "cp-loader-exec" / "rec-table.bin"),
    (0xFE048800, PROJECT_ROOT / "artifacts" / "a6700-boot" / "analysis"
                  / "cp-loader-exec" / "bksb.bin"),
    (0xFE049000, PROJECT_ROOT / "artifacts" / "a6700-boot" / "cp-fw" / "loader_spi.bin"),
    (0xFE080000, PROJECT_ROOT / "artifacts" / "a6700-boot" / "cp-fw" / "MIS.bin"),
)
#: CP runner flags of the E9254 command (besides --cp-link/--cp-dmac-model),
#: extended with the measured AIF window set (E9228/E9245/E9257) and the
#: measured CamCore windows (E9258 F348, E9261 ZPD, E9263 CamTdl) so the CP
#: survives past the AIF walk for the live link test; the TdlAif page count
#: (E9281) is passed separately as ``--cp-tdlaif-ports``.
CP_OPTION_FLAGS = ("--loader-exec", "--pcie-ep-respond", "--cp-timer-irq",
                   "--cp-dma-window", "--cp-aif-window", "--cp-aif-window2",
                   "--cp-f348-window", "--cp-zpd-window", "--cp-camtdl-window")
#: E9257 AIF family page count passed as ``--cp-aif-family N``.
CP_AIF_FAMILY = 9
#: E9269 counted CamTdl port pages passed as ``--cp-camtdl-ports N`` (0..5).
CP_CAMTDL_PORTS = 1
#: E9281 counted TdlAif pages passed as ``--cp-tdlaif-ports N`` (0..3); it
#: replaces the E9265 boolean ``--cp-tdlaif-window``, which the runner refuses.
CP_TDLAIF_PORTS = 1
CP_CORES = 4

#: Address ranges of the routing table (inclusive lower, exclusive upper).
CP_RING_LOW = link.RING_PAGE_BASE[link.Side.CP]              # 0x03F80000
CP_RING_HIGH = CP_RING_LOW + 4 * link.RING_PAGE_SIZE         # 0x04000000
AP_RING_LOW = link.RING_PAGE_BASE[link.Side.AP]              # 0x403F80000
AP_RING_HIGH = AP_RING_LOW + 4 * link.RING_PAGE_SIZE         # 0x404000000

DEFAULT_QEMU_TIMEOUT = 35.0     # the run-cp-link-5 wall timeout
DEFAULT_CONNECT_TIMEOUT = 40.0  # peer connect window (QEMU listens within seconds)
DEFAULT_PEER_TIMEOUT = 70.0     # fake peer frame window (E9225 section 4)
#: Absolute wall backstop.  The runner kills its own QEMU group at
#: --qemu-timeout and exits within seconds; the margin only has to cover the
#: runner's summary writing and the peer's receipt flush after the QEMU exit.
RUNNER_MARGIN_S = 30.0
#: How long the fake peer may take to notice the QEMU exit and write its receipt.
PEER_EXIT_WAIT_S = 10.0
#: One bounded receive step for the in-process protocol peer.
READ_STEP_S = 2.0
#: One bounded select step of the bridge relay loop (both sockets at once).
RELAY_STEP_S = 0.25
#: Bound on the per-frame records kept in a receipt (the ring bounds traffic
#: anyway; this only caps the receipt size against a flood).
FRAME_LOG_CAP = 256
RECEIPT_SCHEMA = "a6700-link-harness/1"

#: [O] AP-DRAM mirror of a CP ring page: exactly the ``0x4_0000_0000``
#: translation of 9242-a6700-link-protocol.md 5.1 (page base difference).
CP_TO_AP_OFF = link.RING_PAGE_BASE[link.Side.AP] - link.RING_PAGE_BASE[link.Side.CP]

#: [O] Descriptor status word an ack overwrites (E9215 3.2; peer.py ack).
ACK_STATUS_OFFSET = 0x14

#: [O] The first AP bank-A publish captured by the fake peer in run-cp-link-5
#: (112 bytes: 16-byte header + 96-byte WRITE body; 9241-a6700-cp-link-ap.md 5.5,
#: E9225 4.1).  Recorded, not gated: a first WRITE that differs is evidence,
#: not a harness refusal.
GOLDEN_WRITE = bytes.fromhex(
    "414c013000001000010000006000000000030000000000002020f80300000000"
    "20000000000000000420f803000000000400000000000000e83cf80300000000"
    "0400000000000000c0f81f080400000060000000fc08a292a5a5a5a501000000"
    "00000000000000000100000001000000"
)


class HarnessError(Exception):
    """A fail-closed harness refusal (pre-flight or mid-run)."""


# ---------------------------------------------------------------------------
# Plan
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class SidePlan:
    """One QEMU side of the link: its run directory, socket and commands."""

    name: str
    rundir: Path
    socket_path: Path
    runner_command: list
    qemu_command: list
    expected_hello_role: link.Role
    qmp_path: Optional[Path] = None   # M1: QMP socket (timebase icount/lockstep, side both)


@dataclasses.dataclass(frozen=True)
class HarnessPlan:
    """Everything the harness runs, recorded verbatim in the receipt."""

    harness_dir: Path
    side: str
    peer_mode: str
    effective_peer: str
    dry_run: bool
    machine_opts: str
    qemu_timeout: float
    connect_timeout: float
    peer_timeout: float
    socket_path: Path
    socket_cp: Optional[Path]
    ap: Optional[SidePlan]
    cp: Optional[SidePlan]
    peer_command: Optional[list]
    log_path: Path
    receipt_path: Path
    timebase: str = "host"            # M1: host | icount | lockstep
    quantum_ns: int = 0               # lockstep barrier quantum (guest ns)

    @property
    def sides(self) -> list:
        return [side for side in (self.ap, self.cp) if side is not None]


def default_socket_dir() -> Path:
    """Approved temp directory for link sockets (short UNIX paths).

    A socket inside the repository artifacts tree can exceed the macOS
    ``sun_path`` limit (~104 bytes); the pre-approved ``$TMPDIR/opencode``
    directory keeps the default path short.
    """
    return Path(os.environ.get("TMPDIR") or tempfile.gettempdir()) / "opencode"


def _sha256(path: Path) -> Optional[str]:
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


def _check_socket_path_length(path: Path) -> None:
    # sockaddr_un.sun_path is 104 bytes on macOS (103 usable + NUL); a longer
    # path would make QEMU's bind fail with an unrelated-looking error.
    if len(str(path)) >= 104:
        raise HarnessError(
            f"socket path {path} is {len(str(path))} bytes; the macOS "
            "sun_path limit is 104 - pass a shorter --socket or a shorter harness "
            "directory name")


def _cp_runner_command(rundir: Path, socket_path: Path, qemu_timeout: float,
                       extra: tuple = (), timebase: str = "host", quantum_ns: int = 0,
                       qmp_path: Optional[Path] = None) -> list:
    """The exact ``a6700_cp_run`` command of the E9254 receipt, plus the link."""
    cmd = [sys.executable, "-m", "tools.research.a6700_cp_run", str(rundir),
           "--image", str(CP_IMAGE),
           "--tomco", str(CP_TOMCO),
           "--backup", str(CP_BACKUP),
           "--cores", str(CP_CORES),
           "--timeout", str(qemu_timeout)]
    cmd += list(CP_OPTION_FLAGS)
    cmd += ["--cp-aif-family", str(CP_AIF_FAMILY)]
    cmd += ["--cp-camtdl-ports", str(CP_CAMTDL_PORTS)]
    cmd += ["--cp-tdlaif-ports", str(CP_TDLAIF_PORTS)]
    cmd += ["--no-hmp-sample"]
    for addr, path in CP_PRELOADS:
        cmd += ["--preload", f"{addr:#x}={path}"]
    cmd += ["--cp-dmac-model", "--cp-link", str(socket_path)]
    if timebase != "host":
        cmd += ["--icount", tbase.ICOUNT_SPEC]
    if qmp_path is not None:
        cmd += ["--qmp", str(qmp_path)]
    if timebase == "lockstep":
        cmd += ["--timebase-quantum-ns", str(quantum_ns)]
    # E9361: extra CP runner arguments, appended last (argparse keeps the last value).
    cmd += list(extra)
    return cmd


def _cp_qemu_command(rundir: Path, socket_path: Path, timebase: str = "host",
                     quantum_ns: int = 0, qmp_path: Optional[Path] = None) -> list:
    """The QEMU command ``a6700_cp_run`` expands for the same options."""
    return a6700_cp_run.build_cmd(
        image=CP_IMAGE, mmio_stop="on", cores=CP_CORES, tomco=CP_TOMCO,
        uart=rundir / "cp-uart.log", backup=CP_BACKUP, preload=CP_PRELOADS,
        loader_exec=True, pcie_ep_respond=True, timer_irq=True,
        dma_window=True, aif_window=True, aif_window2=True,
        aif_family=CP_AIF_FAMILY, f348_window=True, zpd_window=True,
        camtdl_window=True, camtdl_ports=CP_CAMTDL_PORTS,
        tdlaif_ports=CP_TDLAIF_PORTS,
        dmac_model=True, cp_link=str(socket_path),
        icount=tbase.ICOUNT_SPEC if timebase != "host" else None, qmp=qmp_path,
        timebase_quantum_ns=quantum_ns if timebase == "lockstep" else 0)


def _check_cp_inputs() -> None:
    for label, path in (("CP image", CP_IMAGE), ("CP tomco", CP_TOMCO),
                        ("CP Backup", CP_BACKUP)):
        if not path.is_file():
            raise HarnessError(f"{label} not found: {path}")
    for _, path in CP_PRELOADS:
        if not path.is_file():
            raise HarnessError(f"CP preload not found: {path}")


def build_plan(harness_dir, side: str = "ap", peer_mode: str = "fake",
               machine_opts: str = AP_MACHINE_OPTS, socket_path=None,
               socket_cp=None,
               qemu_timeout: float = DEFAULT_QEMU_TIMEOUT,
               connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
               peer_timeout: float = DEFAULT_PEER_TIMEOUT,
               dry_run: bool = False, cp_extra: tuple = (),
               ap_extra: tuple = (), timebase: str = "host",
               quantum_ns: int = tbase.DEFAULT_QUANTUM_NS) -> HarnessPlan:
    """Validate the configuration and build every command, starting nothing.

    Raises :class:`HarnessError` (pre-flight refusal, exit 2) for an
    unsupported side, the CP endpoint gate, a cp-link already present in the
    machine options, an existing harness directory, non-positive timeouts, or -
    outside dry-run - a missing QEMU binary, eMMC base, fake-peer script or CP
    input.
    """
    harness_dir = Path(harness_dir)
    if side not in ("ap", "cp", "both"):
        raise HarnessError(f"--side must be ap, cp or both, got {side!r}")
    if peer_mode not in ("fake", "protocol"):
        raise HarnessError(f"--peer must be fake or protocol, got {peer_mode!r}")
    if side in ("cp", "both") and not CP_ENDPOINT_IMPLEMENTED:
        raise HarnessError(
            "--side cp/both: the sony-a6700-cp machine has no cp-link endpoint "
            "(CP_ENDPOINT_IMPLEMENTED is False); only --side ap starts a machine")
    if timebase not in tbase.MODES:
        raise HarnessError(f"--timebase must be one of {tbase.MODES}, got {timebase!r}")
    if timebase == "lockstep" and side != "both":
        raise HarnessError("--timebase lockstep needs --side both (it couples two machines)")
    if timebase == "lockstep" and quantum_ns <= 0:
        raise HarnessError(f"--quantum-us must be positive, got {quantum_ns / 1000}")
    if "timebase-quantum-ns" in machine_opts:
        raise HarnessError("--machine-opts must not contain timebase-quantum-ns; use --timebase")
    if "cp-link=" in machine_opts:
        raise HarnessError(
            "--machine-opts must not contain cp-link=; the runner adds cp-link=chl "
            "from --cp-link and refuses a second source itself")
    if harness_dir.exists():
        raise HarnessError(f"{harness_dir} exists; refusing to reuse a harness directory")
    for name, value in (("qemu-timeout", qemu_timeout), ("connect-timeout", connect_timeout),
                        ("peer-timeout", peer_timeout)):
        if value <= 0:
            raise HarnessError(f"--{name} must be positive, got {value}")

    # Which in-process endpoint drives the link:
    #   ap + fake       -> the E9225 peer.py script (a CP-role test double)
    #   ap + protocol   -> ProtocolPeerSession (CP role, reference Peer)
    #   cp              -> ProtocolAPSession (AP role, reference Peer)
    #   both            -> BridgeSession (one Peer per machine, the middle)
    if side == "both":
        effective_peer = "bridge"
    elif side == "cp":
        effective_peer = "protocol-ap"
    else:
        effective_peer = peer_mode

    if not dry_run:
        if not a6700_run.QBIN.is_file():
            raise HarnessError(f"QEMU binary not found: {a6700_run.QBIN} (set QBIN)")
        if side in ("ap", "both") and not a6700_run.EMMC_BASE.is_file():
            raise HarnessError(f"eMMC base image not found: {a6700_run.EMMC_BASE} (set A6700_EMMC)")
        if side in ("cp", "both"):
            _check_cp_inputs()
        if effective_peer == "fake" and not PEER_SCRIPT.is_file():
            raise HarnessError(
                f"fake peer script not found: {PEER_SCRIPT} (a git-ignored artifact; "
                "use --peer protocol or restore the a6700-link artifacts)")

    name_stem = f"a6700-link-harness-{harness_dir.name}"
    if side == "cp":
        socket_cp_path = (Path(socket_path) if socket_path is not None
                          else default_socket_dir() / f"{name_stem}-cp.sock")
        socket_ap_path = None
    else:
        socket_ap_path = (Path(socket_path) if socket_path is not None
                          else default_socket_dir() / f"{name_stem}.sock")
        socket_cp_path = None
        if side == "both":
            socket_cp_path = (Path(socket_cp) if socket_cp is not None
                              else socket_ap_path.with_name(socket_ap_path.stem + "-cp.sock"))
    for path in (socket_ap_path, socket_cp_path):
        if path is not None:
            _check_socket_path_length(path)

    # M1: QMP sockets (clock reads, lockstep cont) only when the harness uses a clock.
    qmp_ap = qmp_cp = None
    if side == "both" and timebase != "host":
        qmp_ap = socket_ap_path.with_name(socket_ap_path.stem + "-qmp.sock")
        qmp_cp = socket_cp_path.with_name(socket_cp_path.stem + "-qmp.sock")
        _check_socket_path_length(qmp_ap)
        _check_socket_path_length(qmp_cp)
    ap_machine_opts = machine_opts
    if timebase == "lockstep":
        ap_machine_opts += f",timebase-quantum-ns={quantum_ns}"

    ap_plan = None
    if side in ("ap", "both"):
        rundir = harness_dir / "ap"
        runner_command = [sys.executable, "-m", "tools.research.a6700_run", str(rundir),
                          "--machine-opts", ap_machine_opts,
                          "--cp-link", str(socket_ap_path),
                          "--timeout", str(qemu_timeout),
                          "--keep-big-logs"]
        if qmp_ap is not None:
            runner_command += ["--qmp", str(qmp_ap)]
        # Extra a6700_run arguments (gates such as --stop-on-uart/--stall-after), last.
        runner_command += list(ap_extra)
        # The exact QEMU command the runner will expand (observer-free: no -gdb,
        # -monitor none unless a snapshot is requested, which this harness never does).
        qemu_command = a6700_run.build_qemu_cmd(
            rundir, rundir / "emmc.qcow2", ap_machine_opts, False, False, None,
            str(socket_ap_path), qmp=str(qmp_ap) if qmp_ap else None)
        ap_plan = SidePlan(name="ap", rundir=rundir, socket_path=socket_ap_path,
                           runner_command=runner_command, qemu_command=qemu_command,
                           expected_hello_role=link.Role.AP, qmp_path=qmp_ap)

    cp_plan = None
    if side in ("cp", "both"):
        rundir = harness_dir / "cp"
        cp_plan = SidePlan(name="cp", rundir=rundir, socket_path=socket_cp_path,
                           runner_command=_cp_runner_command(
                               rundir, socket_cp_path, qemu_timeout, cp_extra,
                               timebase, quantum_ns, qmp_cp),
                           qemu_command=_cp_qemu_command(rundir, socket_cp_path, timebase,
                                                         quantum_ns, qmp_cp),
                           expected_hello_role=link.Role.CP, qmp_path=qmp_cp)

    peer_command = None
    if effective_peer == "fake":
        peer_command = [sys.executable, str(PEER_SCRIPT),
                        "--socket", str(socket_ap_path),
                        "--timeout", str(peer_timeout),
                        "--connect-timeout", str(connect_timeout),
                        "--receipt", str(harness_dir / "peer.json")]
    return HarnessPlan(
        harness_dir=harness_dir, side=side, peer_mode=peer_mode,
        effective_peer=effective_peer, dry_run=dry_run,
        machine_opts=machine_opts, qemu_timeout=qemu_timeout,
        connect_timeout=connect_timeout, peer_timeout=peer_timeout,
        socket_path=socket_ap_path if socket_ap_path is not None else socket_cp_path,
        socket_cp=socket_cp_path if side == "both" else None,
        ap=ap_plan, cp=cp_plan,
        peer_command=peer_command,
        log_path=harness_dir / "harness.log",
        receipt_path=harness_dir / "harness.json",
        timebase=timebase, quantum_ns=quantum_ns if timebase == "lockstep" else 0)


# ---------------------------------------------------------------------------
# Socket and process ownership
# ---------------------------------------------------------------------------


def prepare_socket_path(path) -> Path:
    """Make ``path`` creatable by the QEMU server: parent exists, no stale entry.

    Only a stale socket or regular file is removed (the runner unlinks the
    path again before it starts QEMU); anything else - a directory, a FIFO -
    is a refusal, never a silent overwrite.
    """
    if not isinstance(path, Path):
        path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not (path.is_socket() or path.is_file()):
        raise HarnessError(
            f"{path} exists and is neither a socket nor a file; refusing to remove it")
    if path.exists():
        path.unlink()
    return path


def connect_bounded(path, deadline: float, poll_s: float = 0.1) -> socket.socket:
    """Connect a client UNIX socket to the QEMU server before ``deadline``.

    The server appears seconds after the runner starts; a missing path or a
    not-yet-listening path is retried inside the deadline (a bounded wait),
    and a deadline miss is a :class:`HarnessError`.
    """
    path = Path(path)
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            sock.close()
            raise HarnessError(f"cannot connect to {path} before the deadline")
        try:
            sock.connect(str(path))
            return sock
        except (FileNotFoundError, ConnectionRefusedError):
            time.sleep(min(poll_s, remaining))


class ProcessSet:
    """The harness's own child process groups; nothing else is ever signalled.

    Every child leads its own process group (``a6700_run._detach_kwargs``).  A kill
    is SIGTERM to that group first, then SIGKILL after ``TERM_GRACE_S``: the runners
    start QEMU in a group of its own, so only a TERMed runner (``install_term_handler``)
    can still stop its QEMU on the way out; a bare SIGKILL would orphan it.  On Windows
    the kill is ``taskkill /T /F`` on the child tree.  A child that already exited is
    left alone.
    """

    TERM_GRACE_S = 10.0  # longer than the runners' own TERM->KILL grace for QEMU

    def __init__(self) -> None:
        self._children: list = []

    def spawn(self, name: str, command: list, log_path: Path) -> subprocess.Popen:
        fh = open(log_path, "w", encoding="utf-8")
        proc = subprocess.Popen(command, stdout=fh, stderr=subprocess.STDOUT,
                                cwd=str(PROJECT_ROOT), **a6700_run._detach_kwargs())
        self._children.append({"name": name, "proc": proc, "log": log_path,
                                "fh": fh, "killed_by_harness": False})
        return proc

    def _kill_child(self, child: dict) -> bool:
        proc = child["proc"]
        if proc.poll() is not None:
            return False
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                           capture_output=True, check=False)
        else:
            for sig, grace in ((signal.SIGTERM, self.TERM_GRACE_S), (signal.SIGKILL, 5)):
                try:
                    os.killpg(proc.pid, sig)   # own child's group only
                except ProcessLookupError:
                    break
                try:
                    proc.wait(timeout=grace)
                    break
                except subprocess.TimeoutExpired:
                    continue
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        child["killed_by_harness"] = True
        return True

    def kill(self, name: str) -> bool:
        """Kill one child's group; True if this call ended the process."""
        for child in self._children:
            if child["name"] == name:
                return self._kill_child(child)
        return False

    def kill_all(self) -> list:
        """Kill every child group (the finally path); return the receipt rows.

        ``killed`` is True when the harness ended the process at any point -
        an earlier :meth:`kill` call counts, so a receipt never understates
        what the harness signalled.
        """
        outcomes = []
        for child in self._children:
            self._kill_child(child)
            try:
                child["fh"].close()
            except OSError:
                pass
            proc = child["proc"]
            outcomes.append({"name": child["name"], "pid": proc.pid,
                             "killed": bool(child.get("killed_by_harness")),
                             "returncode": proc.returncode,
                             "log": str(child["log"])})
        return outcomes

    def snapshot(self) -> list:
        return [{"name": c["name"], "pid": c["proc"].pid, "running": c["proc"].poll() is None}
                for c in self._children]


# ---------------------------------------------------------------------------
# AP-side model log parsing and publish geometry
# ---------------------------------------------------------------------------

RE_HELLO_SENT = re.compile(
    r"a6700-cp-link: chardev opened; sending HELLO \(AP role, max payload (\d+)\)")
RE_HANDSHAKE_OPEN = re.compile(
    r"a6700-cp-link: handshake open \(CP role, max payload (\d+)\)")
RE_PUBLISH = re.compile(
    r"a6700-cp-link: WRITE #(\d+) to peer: parts (\d+) bytes (\d+)")
RE_PART = re.compile(
    r"a6700-cp-link:\s+part (\d+) PA (0x[0-9a-fA-F]+) len (\d+)")
RE_APPLIED = re.compile(
    r"a6700-cp-link: WRITE #(\d+) space AP parts (\d+):(.*)$")
RE_APPLIED_PART = re.compile(r"\[PA (0x[0-9a-fA-F]+) len (\d+)\]")
RE_FIRST_BYTES = re.compile(r"first 32 bytes: ((?:[0-9a-f]{2} )*[0-9a-f]{2})")
RE_BELL = re.compile(
    r"a6700-cp-link: BELL ch (\d+) kind (\d+) level (\d+)")
RE_LINK_ERROR = re.compile(r"a6700-cp-link: ERROR: (.*)$")
RE_CHARDEV_CLOSED = re.compile(r"a6700-cp-link: chardev closed")


def parse_ap_model_log(text: str) -> dict:
    """One-pass parse of the AP machine's ``model.log`` link lines.

    The line formats are the recorded [O] formats of E9225 4.1/4.2 and the
    fail-closed probe of E9225 5 (run-cp-link-5 / run-cp-link-bad-3).  The
    ``part`` lines always follow their ``WRITE #N to peer`` line directly;
    any other line ends that block.
    """
    out = {"hello_sent": None, "handshake_open": None, "publishes": [], "applied": [],
           "bells": [], "errors": [], "chardev_closed": False}
    current_publish = None
    for line in text.splitlines():
        m = RE_HELLO_SENT.search(line)
        if m:
            out["hello_sent"] = int(m.group(1))
            continue
        m = RE_HANDSHAKE_OPEN.search(line)
        if m:
            out["handshake_open"] = int(m.group(1))
            continue
        m = RE_BELL.search(line)
        if m:
            out["bells"].append({"ch": int(m.group(1)), "kind": int(m.group(2)),
                                 "level": int(m.group(3))})
            continue
        m = RE_LINK_ERROR.search(line)
        if m:
            out["errors"].append(m.group(1).strip())
            continue
        if RE_CHARDEV_CLOSED.search(line):
            out["chardev_closed"] = True
            continue
        m = RE_APPLIED.search(line)
        if m:
            parts = [[int(pa, 16), int(n)]
                     for pa, n in RE_APPLIED_PART.findall(m.group(3))]
            first = RE_FIRST_BYTES.search(m.group(3))
            out["applied"].append({"seq": int(m.group(1)), "parts": parts,
                                   "first_bytes": first.group(1) if first else None})
            continue
        m = RE_PUBLISH.search(line)
        if m:
            current_publish = {"seq": int(m.group(1)), "parts": []}
            out["publishes"].append(current_publish)
            continue
        m = RE_PART.search(line)
        if m and current_publish is not None:
            current_publish["parts"].append([int(m.group(2), 16), int(m.group(3))])
            continue
        current_publish = None
    return out


RE_CP_HELLO_SENT = re.compile(
    r"a6700-cp-link: chardev opened; sending HELLO \(CP role, max payload (\d+)\)")
RE_CP_HANDSHAKE_OPEN = re.compile(
    r"a6700-cp-link: handshake open \(AP role, max payload (\d+)\)")
RE_CP_WRITE = re.compile(
    r"a6700-cp-link: WRITE #(\d+) space (CP_RING|AP\(shadow\)) parts (\d+):(.*)$")
RE_CP_PART = re.compile(r"\[PA (0x[0-9a-fA-F]+) len (\d+)\]")
RE_CP_READ = re.compile(
    r"a6700-cp-link: READ_REQ id (\d+) space (\d+) PA (0x[0-9a-fA-F]+) "
    r"len (\d+) -> READ_RESP #(\d+)")
RE_CP_BELL = re.compile(
    r"a6700-cp-link: BELL ch (\d+) -> INTID (\d+) \(GIC input line (\d+)\), "
    r"(edge|level); bell (\d+)")
RE_CP_ERROR = re.compile(r"a6700-cp-link: ERROR: (.*)$")
RE_CP_CHARDEV_CLOSED = re.compile(r"a6700-cp-link: chardev closed")


def parse_cp_model_log(text: str) -> dict:
    """One-pass parse of the CP machine's ``stderr.log`` link lines (E9254 3/4).

    The CP endpoint writes its model lines to ``stderr.log`` and appends
    ``first N bytes`` after the part list, so a write is one logical line.
    """
    out = {"hello_sent": None, "handshake_open": None, "writes": [],
           "reads": [], "bells": [], "errors": [], "chardev_closed": False}
    for line in text.splitlines():
        m = RE_CP_HELLO_SENT.search(line)
        if m:
            out["hello_sent"] = int(m.group(1))
            continue
        m = RE_CP_HANDSHAKE_OPEN.search(line)
        if m:
            out["handshake_open"] = int(m.group(1))
            continue
        m = RE_CP_WRITE.search(line)
        if m:
            out["writes"].append({
                "seq": int(m.group(1)),
                "space": m.group(2),
                "parts": [[int(pa, 16), int(n)]
                          for pa, n in RE_CP_PART.findall(m.group(4))],
            })
            continue
        m = RE_CP_READ.search(line)
        if m:
            out["reads"].append({"id": int(m.group(1)), "space": int(m.group(2)),
                                 "pa": int(m.group(3), 16), "length": int(m.group(4)),
                                 "resp": int(m.group(5))})
            continue
        m = RE_CP_BELL.search(line)
        if m:
            out["bells"].append({"ch": int(m.group(1)), "intid": int(m.group(2)),
                                 "gic_line": int(m.group(3)), "kind": m.group(4),
                                 "count": int(m.group(5))})
            continue
        m = RE_CP_ERROR.search(line)
        if m:
            out["errors"].append(m.group(1).strip())
            continue
        if RE_CP_CHARDEV_CLOSED.search(line):
            out["chardev_closed"] = True
    return out


def cp_ring_window(pa: int):
    """The CP ring window holding ``pa``: (RingWindow, window-relative offset).

    ``None`` when ``pa`` is outside the four CP ring pages
    (``0x03F80000 .. +0x80000``, 9242-a6700-link-protocol.md 5.1).
    """
    base = link.RING_PAGE_BASE[link.Side.CP]
    off = pa - base
    if not 0 <= off < 4 * link.RING_PAGE_SIZE:
        return None
    page_index, win_off = divmod(off, link.RING_PAGE_SIZE)
    if win_off < link.Window.HIGH.base_offset:
        window, rel = link.Window.LOW, win_off
    else:
        window = link.Window.HIGH
        rel = win_off - link.Window.HIGH.base_offset
    ch, mode = link.ring_of_index(page_index)
    return link.RingWindow(link.Side.CP, ch, mode, window), rel


def validate_publish_geometry(parts) -> dict:
    """Fail-closed geometry of one bank-A publish: slot, tail and flag words.

    ``parts`` is a list of ``(pa, len)`` pairs.  The contract (E9225 4.1,
    9241-a6700-cp-link-ap.md 3.3) is exactly three parts - a 32-byte descriptor at
    a real slot offset, the 4-byte tail word ``+0x4`` and the 4-byte flag word
    ``+0x1CE8`` - all inside one window of one CP ring page whose producer is
    the AP (the CP LOW window is scratch, not a descriptor ring).
    """
    result = {"ok": False, "failures": [], "window": None, "slot_index": None}

    def fail(message: str) -> None:
        result["failures"].append(message)

    if not isinstance(parts, (list, tuple)) or len(parts) != 3:
        fail(f"expected 3 parts (slot, tail, flag), got {len(parts) if hasattr(parts, '__len__') else parts!r}")
        return result
    lens = [n for _, n in parts]
    if lens != [link.RING_SLOT_SIZE, 4, 4]:
        fail(f"part lengths must be (32, 4, 4), got {tuple(lens)}")
        return result
    windows = [cp_ring_window(pa) for pa, _ in parts]
    if any(w is None for w in windows):
        fail(f"a part is outside the CP ring pages: {[(hex(pa), n) for pa, n in parts]}")
        return result
    if len({w.key for w, _ in windows}) != 1:
        fail(f"parts span more than one ring window: "
             f"{[hex(pa) for pa, _ in parts]}")
        return result
    window = windows[0][0]
    slot_off, tail_off, flag_off = (windows[i][1] for i in range(3))
    slot_index = link.ring_slot_index(slot_off)
    if slot_index is None:
        fail(f"part 0 offset 0x{slot_off:x} is not a slot offset")
    if tail_off != link.RING_TAIL_OFFSET:
        fail(f"part 1 offset 0x{tail_off:x} is not the tail word +0x{link.RING_TAIL_OFFSET:x}")
    if flag_off != link.RING_FLAG_OFFSET:
        fail(f"part 2 offset 0x{flag_off:x} is not the flag word +0x{link.RING_FLAG_OFFSET:x}")
    if link.ring_producer(window.side, window.window) is not link.Role.AP:
        fail(f"({window.side.name}, {window.window.name}) is not an AP-produced "
             "descriptor ring")
    result["window"] = {"side": window.side.name, "ch": window.ch, "mode": window.mode,
                        "window": window.window.name, "page": f"0x{window.page:x}"}
    result["slot_index"] = slot_index
    result["ok"] = not result["failures"]
    return result


def expected_ack_parts(first_publish_parts) -> list:
    """The ack shape the peer owes for the first publish (E9215 3.6, E9225 4.2).

    One 32-byte echo of the published descriptor with the status word zeroed,
    the LOW tail word set to 1 and the LOW flag word set to 1, all translated
    into the matching AP ring page.
    """
    slot_pa = first_publish_parts[0][0]
    page = slot_pa & ~(link.RING_PAGE_SIZE - 1)
    ap_page = page + CP_TO_AP_OFF
    return [[ap_page + link.RING_SLOT_BASE_OFFSET, link.RING_SLOT_SIZE],
            [ap_page + link.RING_TAIL_OFFSET, 4],
            [ap_page + link.RING_FLAG_OFFSET, 4]]


def describe_geometry(geometry: Optional[dict]) -> str:
    if geometry is None:
        return "none"
    if geometry["ok"]:
        return (f"ok ({geometry['window']['side']} ch {geometry['window']['ch']} "
                f"mode {geometry['window']['mode']} {geometry['window']['window']} "
                f"slot {geometry['slot_index']})")
    return "refused: " + "; ".join(geometry["failures"])


# ---------------------------------------------------------------------------
# In-process protocol peer
# ---------------------------------------------------------------------------


class ProtocolPeerSession:
    """The reference ``a6700_link.Peer`` driven as the CP side against the AP endpoint.

    The C endpoint sends HELLO when the chardev opens, so the session receives
    first and answers with its own HELLO (both are sequence 0; the wire order
    is the documented either-order).  Every inbound frame then passes the
    Peer state machine - magic, version, body shape, strict sequence - and any
    refusal is terminal and lands in ``summary["error"]``.

    The session acks exactly the first HIGH-window bank-A publish with the
    E9215 ack shape (descriptor echo with status zeroed, LOW tail, LOW flag)
    and one BELL, mirroring the proven fake peer.  It never answers a
    READ_REQ: serving reads needs a CP-side model, and fabricating one would
    hide the missing endpoint (E9225 section 8).
    """

    def __init__(self, sock: socket.socket, deadline: float,
                 log: Callable[[str], None]):
        self._sock = sock
        self.deadline = deadline
        self._log = log
        self.peer = link.Peer(sock, link.Role.CP, name="protocol-peer")
        self.summary = {
            "mode": "protocol",
            "connected": True,
            "remote_hello": None,
            "frames_rx": 0,
            "frames_tx": 0,
            "rx_log": [],
            "tx_log": [],
            "writes_received": 0,
            "publish_geometry_ok": None,
            "acked_first_publish": False,
            "ack_parts": None,
            "bell_sent": False,
            "first_write": None,
            "read_reqs_received": 0,
            "closed_by": None,
            "error": None,
        }

    # -- helpers -----------------------------------------------------------

    def _remaining(self) -> float:
        return self.deadline - time.monotonic()

    def _arm_timeout(self) -> None:
        self._sock.settimeout(max(0.05, min(READ_STEP_S, self._remaining())))

    def _record(self, key: str, frame) -> None:
        log = self.summary[key]
        if len(log) < FRAME_LOG_CAP:
            log.append({"seq": frame.sequence, "type": frame.ftype.name})

    def _on_write(self, body: link.Write) -> None:
        s = self.summary
        s["writes_received"] += 1
        if body.space is not link.Space.CP_RING:
            s["error"] = (f"AP WRITE names space {body.space.name}, but the AP "
                          "outbound policy is CP_RING only (9242-a6700-link-protocol.md 8.4)")
            return
        geometry = validate_publish_geometry([(p.pa, p.length) for p in body.parts])
        if not geometry["ok"]:
            s["error"] = "bank-A publish geometry refused: " + "; ".join(geometry["failures"])
            return
        if s["first_write"] is None:
            frame = self.peer.last_frame
            first = {"sequence": frame.sequence,
                     "parts": [[p.pa, p.length] for p in body.parts],
                     "geometry": geometry}
            try:
                desc = link.RingDescriptor.from_bytes(body.parts[0].data)
                first["descriptor"] = {
                    "payload_pa": f"0x{desc.payload_pa:x}", "length": desc.length,
                    "dst_qid": f"0x{desc.dst_qid:x}", "src_qid": f"0x{desc.src_qid:x}",
                    "status": desc.status, "waiter": desc.waiter}
            except link.FrameError as exc:
                first["descriptor"] = f"decode refused: {exc}"
            # Recorded, never gated: a first WRITE that drifts from the pinned
            # frame is a finding about the machine, not a harness success claim.
            first["matches_golden"] = (link.encode_frame(frame.body, frame.sequence,
                                                         frame.flags) == GOLDEN_WRITE)
            s["first_write"] = first
            s["publish_geometry_ok"] = True
            self._log(f"first bank-A publish received: slot {geometry['slot_index']} "
                      f"of the {geometry['window']['window']} window; "
                      f"matches the golden frame: {first['matches_golden']}")
        if (not s["acked_first_publish"]
                and geometry["window"]["window"] == link.Window.HIGH.name):
            self._ack_first_publish(body)

    def _ack_first_publish(self, body: link.Write) -> None:
        s = self.summary
        page = body.parts[0].pa & ~(link.RING_PAGE_SIZE - 1)
        ap_page = page + CP_TO_AP_OFF
        record = bytearray(body.parts[0].data)
        struct.pack_into("<I", record, ACK_STATUS_OFFSET, 0)   # ack overwrites status
        parts = (link.WritePart(ap_page + link.RING_SLOT_BASE_OFFSET, bytes(record)),
                 link.WritePart(ap_page + link.RING_TAIL_OFFSET, struct.pack("<I", 1)),
                 link.WritePart(ap_page + link.RING_FLAG_OFFSET, struct.pack("<I", 1)))
        self.peer.write(link.Space.AP, parts)
        s["frames_tx"] += 1
        self._record("tx_log", self.peer.last_sent)
        self.peer.doorbell(0, link.DoorbellKind.EDGE, 1)
        s["frames_tx"] += 1
        self._record("tx_log", self.peer.last_sent)
        s["acked_first_publish"] = True
        s["ack_parts"] = [[p.pa, p.length] for p in parts]
        s["bell_sent"] = True
        self._log(f"acked the first publish into the AP page 0x{ap_page:x} and rang the bell (ch 0)")

    # -- session ------------------------------------------------------------

    def run(self) -> dict:
        s = self.summary
        self._arm_timeout()
        try:
            hello = self.peer.recv_hello()
        except link.LinkError as exc:
            s["error"] = f"handshake refused: {type(exc).__name__}: {exc}"
            return s
        except OSError as exc:
            s["error"] = f"handshake stream error: {exc}"
            return s
        s["remote_hello"] = {"role": hello.role.name, "max_payload": hello.max_payload}
        s["frames_rx"] += 1
        self._record("rx_log", self.peer.last_frame)
        self.peer.send_hello()
        s["frames_tx"] += 1
        self._record("tx_log", self.peer.last_sent)
        self._log(f"AP HELLO role {hello.role.name} max payload {hello.max_payload}; link open")
        while True:
            if self._remaining() <= 0:
                s["closed_by"] = "deadline"
                break
            self._arm_timeout()
            try:
                body = self.peer.recv()
            except (socket.timeout, TimeoutError):
                continue
            except link.StreamClosed:
                s["closed_by"] = "peer closed the stream at a frame boundary (QEMU exit)"
                break
            except link.LinkError as exc:
                s["error"] = f"{type(exc).__name__}: {exc}"
                break
            except OSError as exc:
                s["error"] = f"stream error: {exc}"
                break
            s["frames_rx"] += 1
            self._record("rx_log", self.peer.last_frame)
            if isinstance(body, link.Write):
                self._on_write(body)
                if s["error"]:
                    break
            elif isinstance(body, link.ReadReq):
                s["read_reqs_received"] += 1
                self._log("READ_REQ received; not served (no CP-side model: "
                          "E9225 section 8, nothing is fabricated)")
        return s


# ---------------------------------------------------------------------------
# The both-sides bridge: routing and translation
# ---------------------------------------------------------------------------


def _span_ok(pa: int, length: int, low: int, high: int) -> bool:
    return low <= pa and pa + length <= high


def _parts_in(parts, low: int, high: int) -> bool:
    return all(_span_ok(part.pa, part.length, low, high) for part in parts)


@dataclasses.dataclass(frozen=True)
class RouteDecision:
    """One routing decision of the middle: forward, refuse or ignore."""

    action: str          # "forward" | "refuse" | "ignore"
    kind: str            # frame type name (WRITE, READ_REQ, ...)
    source: str          # "ap" | "cp" machine the frame came from
    target: Optional[str]
    reason: str
    translation: Optional[str] = None


def classify_route(source: str, body, pending_reads=()) -> RouteDecision:
    """Decide where one machine's frame goes.  Pure; never sends anything.

    The wire space names the *receiver's* memory (E9241 3.4, E9254 3):
    ``CP_RING`` is CP guest DRAM, ``AP`` is the AP peer shadow.  A frame is
    forwarded only when both its space and every part's PA lie inside the
    documented range; everything else is refused, never remapped or merged.
    """
    kind = getattr(getattr(body, "frame_type", None), "name", type(body).__name__)
    if source not in ("ap", "cp"):
        return RouteDecision("refuse", kind, source, None,
                             f"unknown source {source!r}")

    if isinstance(body, link.Write):
        if source == "ap":
            if body.space is link.Space.CP_RING:
                if _parts_in(body.parts, CP_RING_LOW, CP_RING_HIGH):
                    return RouteDecision(
                        "forward", kind, source, "cp",
                        "AP bank-A publish -> CP guest ring page",
                        "space CP_RING kept; PA 0x03F80000..0x03FFFFFF")
                return RouteDecision(
                    "refuse", kind, source, None,
                    "AP WRITE space CP_RING is outside 0x03F80000..0x03FFFFFF: "
                    f"{[(hex(p.pa), p.length) for p in body.parts]}")
            if body.space is link.Space.AP:
                return RouteDecision(
                    "refuse", kind, source, None,
                    "AP WRITE into space AP is the AP peer-shadow side; refusing "
                    "to loop it back into the AP's own DRAM")
            return RouteDecision("refuse", kind, source, None,
                                 "AP WRITE into CP_POOL has no decoded route")
        # source == "cp"
        if body.space is link.Space.AP:
            if _parts_in(body.parts, AP_RING_LOW, AP_RING_HIGH):
                return RouteDecision(
                    "forward", kind, source, "ap",
                    "CP bank-A publish -> AP peer shadow",
                    "space AP kept; PA 0x403F80000..0x403FFFFFF")
            return RouteDecision(
                "refuse", kind, source, None,
                "CP WRITE space AP is outside 0x403F80000..0x403FFFFFF: "
                f"{[(hex(p.pa), p.length) for p in body.parts]}")
        if body.space is link.Space.CP_RING:
            return RouteDecision(
                "refuse", kind, source, None,
                "CP WRITE into CP_RING would loop back into the CP's own DRAM")
        return RouteDecision("refuse", kind, source, None,
                             "CP WRITE into CP_POOL has no decoded route")

    if isinstance(body, link.ReadReq):
        if source != "ap":
            return RouteDecision(
                "refuse", kind, source, None,
                "the CP endpoint sends no READ_REQ (E9254 section 2)")
        if body.request_id in pending_reads:
            return RouteDecision(
                "refuse", kind, source, None,
                f"duplicate READ_REQ id {body.request_id} while it is outstanding")
        if body.space in (link.Space.CP_RING, link.Space.CP_POOL):
            # The CP transport is the address authority (E9254 3): it answers
            # from CP DRAM or refuses the PA itself.  The bridge only routes by
            # space, so an undecoded pool name such as the AP's 0x6_... reaches
            # the receiver and its refusal is the visible receipt.
            return RouteDecision(
                "forward", kind, source, "cp",
                f"AP bank-B pull -> CP {body.space.name}",
                f"space {body.space.name}; answered by the CP machine's transport")
        return RouteDecision(
            "refuse", kind, source, None,
            f"AP READ_REQ space {body.space.name} is not a CP memory space")

    if isinstance(body, link.ReadResp):
        if source != "cp":
            return RouteDecision(
                "refuse", kind, source, None,
                "READ_RESP from the AP machine has no outstanding CP read")
        if body.request_id not in pending_reads:
            return RouteDecision(
                "refuse", kind, source, None,
                f"READ_RESP id {body.request_id} has no outstanding AP READ_REQ")
        return RouteDecision(
            "forward", kind, source, "ap",
            "CP transport answer -> the AP pull it serves",
            "request id kept; status and length carried verbatim")

    if isinstance(body, link.Doorbell):
        if source == "ap":
            return RouteDecision(
                "forward", kind, source, "cp",
                "AP doorbell -> CP bell input",
                f"ch {body.ch} ({'INTID 290' if body.ch == 0 else 'INTID 289'}), "
                f"{body.kind.name.lower()}, level {body.level}")
        return RouteDecision(
            "forward", kind, source, "ap",
            "CP doorbell -> AP bell input",
            f"ch {body.ch}, {body.kind.name.lower()}, level {body.level} "
            "(P17.4/INTID 92 event)")

    if isinstance(body, link.Ack):
        return RouteDecision("ignore", kind, source, None,
                             "ACK of a frame the bridge sent; nothing to relay")

    return RouteDecision("refuse", kind, source, None,
                         f"{kind} is not a routable frame in the both-sides bridge")


class BridgeRouter:
    """The validating middle: one decision per frame, bounded counters, no synthesis.

    ``ap_endpoint`` and ``cp_endpoint`` are the two ``a6700_link.Peer`` objects
    (or test doubles with the same ``write``/``read_req``/``read_resp``/
    ``doorbell`` methods).  A refusal sets :attr:`error` and is terminal; the
    caller stops the relay and records the receipt.
    """

    def __init__(self, ap_endpoint, cp_endpoint,
                 log: Optional[Callable[[str], None]] = None):
        self.endpoints = {"ap": ap_endpoint, "cp": cp_endpoint}
        self._log = log or (lambda message: None)
        self.pending_reads: dict = {}
        self.decisions: list = []
        self.refusals: list = []
        self.error: Optional[str] = None
        self.counters = {
            "frames_in": {"ap": 0, "cp": 0},
            "frames_out": {"ap": 0, "cp": 0},
            "writes": {"ap->cp": 0, "cp->ap": 0},
            "reads": {"ap->cp": 0, "cp->ap": 0},
            "bells": {"ap->cp": 0, "cp->ap": 0},
            "ignored": 0,
        }

    def _record(self, decision: RouteDecision) -> None:
        if len(self.decisions) < FRAME_LOG_CAP:
            self.decisions.append(dataclasses.asdict(decision))

    def unserved_reads(self) -> list:
        return [{"request_id": rid, **info}
                for rid, info in sorted(self.pending_reads.items())]

    def handle(self, source: str, body) -> RouteDecision:
        self.counters["frames_in"][source] = (
            self.counters["frames_in"].get(source, 0) + 1)
        decision = classify_route(source, body, self.pending_reads.keys())
        if decision.action == "refuse":
            self.refusals.append(dataclasses.asdict(decision))
            self.error = f"{decision.kind} from {source}: {decision.reason}"
            self._record(decision)
            self._log(f"bridge refused: {self.error}")
            return decision
        if decision.action == "ignore":
            self.counters["ignored"] += 1
            self._record(decision)
            return decision
        target = self.endpoints[decision.target]
        try:
            if isinstance(body, link.Write):
                target.write(body.space, body.parts)
                self.counters["writes"][f"{source}->{decision.target}"] += 1
            elif isinstance(body, link.ReadReq):
                target.read_req(body.request_id, body.space, body.pa, body.length)
                self.pending_reads[body.request_id] = {
                    "space": body.space.name, "pa": body.pa, "length": body.length}
                self.counters["reads"][f"{source}->{decision.target}"] += 1
            elif isinstance(body, link.ReadResp):
                target.read_resp(body.request_id, body.data, body.status)
                self.pending_reads.pop(body.request_id, None)
                self.counters["reads"][f"{source}->{decision.target}"] += 1
            elif isinstance(body, link.Doorbell):
                target.doorbell(body.ch, body.kind, body.level)
                self.counters["bells"][f"{source}->{decision.target}"] += 1
        except (link.LinkError, OSError) as exc:
            self.error = (f"forwarding {decision.kind} {source}->{decision.target} "
                          f"failed: {type(exc).__name__}: {exc}")
            self.refusals.append({"action": "refuse", "kind": decision.kind,
                                  "source": source, "target": decision.target,
                                  "reason": self.error, "translation": None})
            self._record(decision)
            self._log(f"bridge refused: {self.error}")
            return decision
        self.counters["frames_out"][decision.target] += 1
        self._record(decision)
        self._log(f"bridge {source}->{decision.target}: {decision.kind} "
                  f"({decision.translation or decision.reason})")
        return decision


class ProtocolAPSession:
    """The reference ``a6700_link.Peer`` as AP against the CP endpoint (--side cp).

    Mirrors :class:`ProtocolPeerSession` for the other machine: it may receive
    the CP's bank-A publishes (space AP), READ_RESP answers and BELLs; it
    answers nothing and synthesises nothing.  A CP READ_REQ would be recorded
    and not served (the CP endpoint sends none).
    """

    def __init__(self, sock: socket.socket, deadline: float,
                 log: Callable[[str], None]):
        self._sock = sock
        self.deadline = deadline
        self._log = log
        self.peer = link.Peer(sock, link.Role.AP, name="protocol-ap")
        self.summary = {
            "mode": "protocol-ap",
            "connected": True,
            "remote_hello": None,
            "frames_rx": 0,
            "frames_tx": 0,
            "rx_log": [],
            "writes_received": 0,
            "bells_received": 0,
            "read_resps_received": 0,
            "read_reqs_received": 0,
            "first_write": None,
            "closed_by": None,
            "error": None,
        }

    def _remaining(self) -> float:
        return self.deadline - time.monotonic()

    def _arm_timeout(self) -> None:
        self._sock.settimeout(max(0.05, min(READ_STEP_S, self._remaining())))

    def _record(self, key: str, frame) -> None:
        log = self.summary[key]
        if len(log) < FRAME_LOG_CAP:
            log.append({"seq": frame.sequence, "type": frame.ftype.name})

    def run(self) -> dict:
        s = self.summary
        self._sock.settimeout(max(0.05, self._remaining()))
        try:
            self.peer.send_hello()
            s["frames_tx"] += 1
            hello = self.peer.recv_hello()
        except (link.LinkError, OSError) as exc:
            s["error"] = f"handshake refused: {type(exc).__name__}: {exc}"
            return s
        s["remote_hello"] = {"role": hello.role.name, "max_payload": hello.max_payload}
        s["frames_rx"] += 1
        self._log(f"CP HELLO role {hello.role.name} max payload {hello.max_payload}; "
                  "link open (AP-role reference peer)")
        while True:
            if self._remaining() <= 0:
                s["closed_by"] = "deadline"
                break
            self._arm_timeout()
            try:
                body = self.peer.recv()
            except (socket.timeout, TimeoutError):
                continue
            except link.StreamClosed:
                s["closed_by"] = "peer closed the stream at a frame boundary (QEMU exit)"
                break
            except (link.LinkError, OSError) as exc:
                s["error"] = f"{type(exc).__name__}: {exc}"
                break
            s["frames_rx"] += 1
            self._record("rx_log", self.peer.last_frame)
            if isinstance(body, link.Write):
                s["writes_received"] += 1
                if s["first_write"] is None:
                    s["first_write"] = {
                        "sequence": self.peer.last_frame.sequence,
                        "space": body.space.name,
                        "parts": [[p.pa, p.length] for p in body.parts]}
            elif isinstance(body, link.Doorbell):
                s["bells_received"] += 1
            elif isinstance(body, link.ReadResp):
                s["read_resps_received"] += 1
            elif isinstance(body, link.ReadReq):
                s["read_reqs_received"] += 1
        return s


class BridgeSession:
    """Two peers in the middle: AP machine --(role CP)-- bridge --(role AP)-- CP.

    The relay is ordered per socket (``select`` then one whole frame) and every
    wait is bounded by ``deadline``.  A refuse, a sequence violation, a
    duplicate frame or a stream error ends the loop and lands in
    ``summary["error"]``; nothing is synthesised.
    """

    def __init__(self, ap_sock: socket.socket, cp_sock: socket.socket,
                 deadline: float, log: Callable[[str], None], clock=None):
        self.clock = clock  # M1 a6700_timebase.LockstepClock (None: no clock, frames at once)
        self.ap_sock = ap_sock
        self.cp_sock = cp_sock
        self.deadline = deadline
        self._log = log
        self.ap = link.Peer(ap_sock, link.Role.CP, name="bridge->ap")
        self.cp = link.Peer(cp_sock, link.Role.AP, name="bridge->cp")
        self.deferred = None
        if clock is not None and clock.lockstep:
            # Lockstep: the router forwards into queues; the clock releases them at a boundary.
            self.deferred = {"ap": tbase.DeferredEndpoint(self.ap, "ap"),
                             "cp": tbase.DeferredEndpoint(self.cp, "cp")}
            self.router = BridgeRouter(self.deferred["ap"], self.deferred["cp"], log)
        else:
            self.router = BridgeRouter(self.ap, self.cp, log)
        self.summary = {
            "mode": "bridge",
            "connected": True,
            "handshakes": {},
            "frames_rx": {"ap": 0, "cp": 0},
            "frames_tx": {"ap": 0, "cp": 0},
            "closed_by": {},
            "decisions": [],
            "refusals": [],
            "unserved_reads": [],
            "counters": {},
            "error": None,
        }

    def _remaining(self) -> float:
        return self.deadline - time.monotonic()

    def _handshake(self) -> bool:
        for name, peer, sock in (("ap", self.ap, self.ap_sock),
                                 ("cp", self.cp, self.cp_sock)):
            sock.settimeout(max(0.05, self._remaining()))
            try:
                peer.send_hello()
                hello = peer.recv_hello()
            except (link.LinkError, OSError) as exc:
                self.summary["error"] = (
                    f"{name} handshake refused: {type(exc).__name__}: {exc}")
                return False
            self.summary["handshakes"][name] = {
                "role": hello.role.name, "max_payload": hello.max_payload}
            self._log(f"{name} machine HELLO role {hello.role.name} "
                      f"max payload {hello.max_payload}; link open")
        return True

    def _service(self, socks: dict, ready: list) -> bool:
        """Read one frame from each ready link socket and route it; False ends the relay."""
        for sock in ready:
            name, peer = socks[sock]
            sock.settimeout(max(0.05, min(READ_STEP_S, self._remaining())))
            try:
                body = peer.recv()
            except (socket.timeout, TimeoutError):
                self.summary["error"] = (
                    f"{name}: read timed out inside a frame; the partial "
                    "frame is not resynchronised")
                self.summary["closed_by"][name] = "mid-frame timeout"
                return False
            except link.StreamClosed:
                self.summary["closed_by"][name] = (
                    "stream closed by the machine (QEMU exit)")
                self._log(f"{name} machine closed the link")
                return False
            except (link.LinkError, OSError) as exc:
                self.summary["error"] = f"{name}: {type(exc).__name__}: {exc}"
                self.summary["closed_by"][name] = "refused a frame"
                return False
            self.summary["frames_rx"][name] += 1
            self.router.handle(name, body)
            if self.router.error:
                self.summary["error"] = self.router.error
                self.summary["closed_by"][name] = "refused a frame"
                return False
        return True

    def _held(self) -> int:
        return sum(d.held for d in self.deferred.values()) if self.deferred else 0

    def _drain_links(self) -> int:
        """Lockstep boundary: read every frame already in the sockets; return frames held."""
        socks = self._socks
        while True:
            ready, _, _ = select.select(list(socks), [], [], 0)
            if not ready:
                return self._held()
            if not self._service(socks, ready):
                raise tbase.TimebaseError(
                    f"link ended inside a boundary: {self.summary['error'] or self.summary['closed_by']}")

    def _flush_held(self) -> int:
        try:
            return sum(self.deferred[n].flush() for n in ("ap", "cp"))
        except (link.LinkError, OSError) as exc:
            raise tbase.TimebaseError(f"releasing held frames failed: {exc}") from exc

    def _relay(self) -> None:
        socks = {self.ap_sock: ("ap", self.ap), self.cp_sock: ("cp", self.cp)}
        self._socks = socks
        open_socks = list(socks)
        clock = self.clock
        qmp_socks = ({c: n for n, c in clock.clients.items()}
                     if clock is not None and clock.lockstep else {})
        while open_socks:
            remaining = self._remaining()
            if remaining <= 0:
                self.summary["closed_by"]["both"] = "deadline"
                return
            try:
                ready, _, _ = select.select(open_socks + list(qmp_socks), [], [],
                                            min(RELAY_STEP_S, remaining))
            except (OSError, ValueError) as exc:
                self.summary["error"] = f"select: {exc}"
                return
            links = [s for s in ready if s in socks]
            try:
                for client in [s for s in ready if s in qmp_socks]:
                    clock.pump(qmp_socks[client])
                if not self._service(socks, links):
                    return
                if clock is not None:
                    if clock.lockstep:
                        if clock.both_paused():
                            clock.advance(self._drain_links, self._flush_held)
                    else:
                        clock.sample_if_due()
            except tbase.TimebaseError as exc:
                if "closed by the machine" in str(exc):  # QEMU exit, not a failure
                    self.summary["closed_by"]["qmp"] = str(exc)
                else:
                    self.summary["error"] = f"timebase: {exc}"
                return

    def run(self) -> dict:
        try:
            if self._handshake():
                self._relay()
        finally:
            self.ap.close()
            self.cp.close()
            s = self.summary
            s["frames_rx"] = dict(self.router.counters["frames_in"])
            s["frames_tx"] = dict(self.router.counters["frames_out"])
            s["counters"] = self.router.counters
            if self.deferred:
                s["deferred"] = {n: {"max_held": d.max_held, "released": d.released}
                                 for n, d in self.deferred.items()}
            s["decisions"] = list(self.router.decisions)
            s["refusals"] = list(self.router.refusals)
            s["unserved_reads"] = self.router.unserved_reads()
            if self.router.error and not s["error"]:
                s["error"] = self.router.error
        return self.summary


# ---------------------------------------------------------------------------
# Receipt pieces
# ---------------------------------------------------------------------------


def input_identities(plan: HarnessPlan) -> dict:
    """Tool and input identities for the receipt (AGENTS.md evidence rules)."""
    emmc = a6700_run.EMMC_BASE
    out = {
        "qemu_binary": str(a6700_run.QBIN),
        "qemu_present": a6700_run.QBIN.is_file(),
        "qemu_sha256": _sha256(a6700_run.QBIN),
        "peer_script": str(PEER_SCRIPT),
        "peer_script_present": PEER_SCRIPT.is_file(),
        "peer_script_sha256": (_sha256(PEER_SCRIPT)
                               if plan.effective_peer == "fake" else None),
        "a6700_run_sha256": _sha256(Path(a6700_run.__file__)),
        "a6700_cp_run_sha256": _sha256(Path(a6700_cp_run.__file__)),
        "a6700_link_sha256": _sha256(Path(link.__file__)),
        "harness_sha256": _sha256(Path(__file__)),
        "emmc_base": str(emmc),
        "emmc_present": emmc.is_file(),
        "emmc_bytes": emmc.stat().st_size if emmc.is_file() else None,
    }
    if plan.cp is not None:
        out["cp_inputs"] = {
            "image": str(CP_IMAGE), "image_sha256": _sha256(CP_IMAGE),
            "tomco": str(CP_TOMCO), "tomco_sha256": _sha256(CP_TOMCO),
            "backup": str(CP_BACKUP), "backup_sha256": _sha256(CP_BACKUP),
            "preloads": [{"addr": f"{addr:#x}", "path": str(path),
                          "sha256": _sha256(path)}
                         for addr, path in CP_PRELOADS],
        }
    return out


def tail_line(path: Path) -> Optional[str]:
    """Last non-empty line of a log, message part after the ``[epoch] `` stamp."""
    try:
        lines = [ln for ln in Path(path).read_text(errors="replace").splitlines() if ln.strip()]
    except OSError:
        return None
    if not lines:
        return None
    return lines[-1].split("] ", 1)[-1]


def acceptable_peer_tail(message: Optional[str]) -> bool:
    """The fake peer's documented endings: a QEMU-exit disconnect or its own timeout.

    An optional ``[epoch]`` log stamp is stripped first.  E9225 4.3 records
    status 1 with ``refused/closed: peer disconnected`` as the normal end when
    the runner kills QEMU; a genuine protocol refusal (NACK, bad magic, a
    sequence gap) is a different line and fails here.
    """
    if message is None:
        return False
    if message.startswith("[") and "] " in message:
        message = message.split("] ", 1)[1]
    return (message == "refused/closed: peer disconnected"
            or message.startswith("timeout: no more frames"))


def collect_ap_side(plan: HarnessPlan) -> dict:
    """Read the runner's receipt, the AP model log and the UART failure count."""
    rundir = plan.ap.rundir
    out = {"rundir": str(rundir)}
    summary_path = rundir / "summary.json"
    if summary_path.is_file():
        try:
            out["summary"] = json.loads(summary_path.read_text())
        except (OSError, ValueError) as exc:
            out["summary_error"] = f"summary.json unreadable: {exc}"
    else:
        out["summary_error"] = "summary.json missing (the runner did not complete)"
    model_path = rundir / "model.log"
    out["model_log_present"] = model_path.is_file()
    out["model_log"] = parse_ap_model_log(
        model_path.read_text(errors="replace") if model_path.is_file() else "")
    uart_path = rundir / "uart0.log"
    out["uart_transfer_fail"] = (uart_path.read_text(errors="replace")
                                 .count("PCIeDMAC transfer fail")
                                 if uart_path.is_file() else None)
    return out


def collect_cp_side(plan: HarnessPlan) -> dict:
    """Read the CP runner's summary and the CP endpoint's ``stderr.log`` lines."""
    rundir = plan.cp.rundir
    out = {"rundir": str(rundir)}
    summary_path = rundir / "summary.json"
    if summary_path.is_file():
        try:
            out["summary"] = json.loads(summary_path.read_text())
        except (OSError, ValueError) as exc:
            out["summary_error"] = f"summary.json unreadable: {exc}"
    else:
        out["summary_error"] = "summary.json missing (the runner did not complete)"
    log_path = rundir / "stderr.log"
    out["model_log_present"] = log_path.is_file()
    out["model_log"] = parse_cp_model_log(
        log_path.read_text(errors="replace") if log_path.is_file() else "")
    uart_path = rundir / "cp-uart.log"
    out["cp_uart_present"] = uart_path.is_file()
    return out


def collect_fake_peer(plan: HarnessPlan) -> dict:
    """The fake peer's JSON receipt plus its documented log-tail classification."""
    out = {"mode": "fake"}
    receipt_path = plan.harness_dir / "peer.json"
    if receipt_path.is_file():
        try:
            out["receipt"] = json.loads(receipt_path.read_text())
        except (OSError, ValueError) as exc:
            out["receipt_error"] = f"peer.json unreadable: {exc}"
    else:
        out["receipt_error"] = "peer.json missing (the peer never completed its run)"
    out["log_tail"] = tail_line(plan.harness_dir / "peer.log")
    out["log_tail_ok"] = acceptable_peer_tail(out["log_tail"])
    return out


def validate_run(receipt: dict, plan: HarnessPlan) -> None:
    """Fill ``receipt["validation"]``/``["failures"]``; pass iff every check ok."""
    checks = receipt["validation"]
    failures = receipt["failures"]
    ap = receipt.get("ap") or {}
    model = ap.get("model_log") or {}
    peer = receipt.get("peer") or {}

    def check(name: str, ok, detail: str) -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": str(detail)})
        if not ok:
            failures.append(f"{name}: {detail}")

    summary = ap.get("summary") or {}
    check("runner-summary", "exit_status" in summary,
          summary.get("exit_status") or ap.get("summary_error") or "summary.json missing")
    check("handshake", model.get("handshake_open") is not None,
          f"model.log handshake open: {model.get('handshake_open')}")
    if plan.effective_peer == "fake":
        peer_receipt = peer.get("receipt") or {}
        check("hello", peer_receipt.get("hellos") == 1,
              f"peer hellos={peer_receipt.get('hellos')}")
    else:
        hello = peer.get("remote_hello") or {}
        check("hello", hello.get("role") == "AP",
              f"remote HELLO {hello if hello else 'was never received'}")
    if plan.effective_peer == "fake":
        check("sequence", peer.get("log_tail_ok") is True,
              f"the fake peer enforces the sequence; log tail: {peer.get('log_tail')}")
    else:
        error = peer.get("error")
        check("sequence", error is None and peer.get("frames_rx", 0) >= 1,
              "a6700_link.Peer validates every frame; "
              + (str(error) if error else f"{peer.get('frames_rx')} frames validated"))
    publishes = model.get("publishes") or []
    first_parts = publishes[0]["parts"] if publishes else None
    geometry = (validate_publish_geometry([(pa, n) for pa, n in first_parts])
                if first_parts else None)
    check("first-publish", bool(geometry and geometry["ok"]),
          f"first bank-A publish geometry: {describe_geometry(geometry)}")
    if plan.effective_peer == "protocol":
        first = peer.get("first_write") or {}
        check("peer-frames", bool(first) and bool(first.get("geometry", {}).get("ok")),
              f"session first WRITE: {first if first else 'no WRITE frame was received'}")
    expected = expected_ack_parts(first_parts) if first_parts else None
    applied = model.get("applied") or []
    got = applied[0]["parts"] if applied else None
    check("ack-applied", got is not None and got == expected,
          f"the AP applied {got}, expected the ack shape {expected}")
    bells = model.get("bells") or []
    check("bell-raised", bool(bells) and bells[0]["ch"] == 0,
          f"model.log bells: {bells}")
    check("no-link-error", not model.get("errors"),
          f"link ERROR lines: {model.get('errors')}")
    transfer_fail = ap.get("uart_transfer_fail")
    check("no-dma-fail", transfer_fail == 0,
          f"PCIeDMAC transfer fail lines in uart0.log: {transfer_fail}")
    if plan.effective_peer == "fake":
        peer_receipt = peer.get("receipt") or {}
        ok = (peer_receipt.get("hellos") == 1
              and peer_receipt.get("acked_first_publish") is True
              and peer_receipt.get("bad_writes") == 0
              and peer_receipt.get("error_received") is None)
        check("peer-receipt", ok,
              f"hellos={peer_receipt.get('hellos')} "
              f"acked_first_publish={peer_receipt.get('acked_first_publish')} "
              f"bad_writes={peer_receipt.get('bad_writes')} "
              f"error_received={peer_receipt.get('error_received')}")
    else:
        ok = (peer.get("error") is None
              and peer.get("acked_first_publish") is True
              and peer.get("bell_sent") is True)
        check("peer-acks", ok,
              f"acked_first_publish={peer.get('acked_first_publish')} "
              f"bell_sent={peer.get('bell_sent')} error={peer.get('error')}")


def validate_cp_run(receipt: dict, plan: HarnessPlan) -> None:
    """Fill validation for ``--side cp``: the CP endpoint plus the AP-role peer."""
    checks = receipt["validation"]
    failures = receipt["failures"]
    cp = receipt.get("cp") or {}
    model = cp.get("model_log") or {}
    peer = receipt.get("peer") or {}

    def check(name: str, ok, detail: str) -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": str(detail)})
        if not ok:
            failures.append(f"{name}: {detail}")

    summary = cp.get("summary") or {}
    check("runner-summary", "exit_status" in summary,
          summary.get("exit_status") or cp.get("summary_error") or "summary.json missing")
    check("cp-hello-sent", model.get("hello_sent") is not None,
          f"CP endpoint HELLO: {model.get('hello_sent')}")
    check("handshake", model.get("handshake_open") is not None,
          f"CP model.log handshake open (AP role): {model.get('handshake_open')}")
    hello = peer.get("remote_hello") or {}
    check("hello", hello.get("role") == "CP",
          f"remote HELLO {hello if hello else 'was never received'}")
    check("sequence", peer.get("error") is None and peer.get("frames_rx", 0) >= 1,
          "a6700_link.Peer validates every frame; "
          + (str(peer.get("error")) if peer.get("error")
             else f"{peer.get('frames_rx')} frames validated"))
    check("no-link-error", not model.get("errors"),
          f"CP link ERROR lines: {model.get('errors')}")
    check("peer-no-error", peer.get("error") is None,
          f"AP-role peer error: {peer.get('error')}")


def validate_both_run(receipt: dict, plan: HarnessPlan) -> None:
    """Fill validation for ``--side both``: both machines plus the middle."""
    checks = receipt["validation"]
    failures = receipt["failures"]
    ap = receipt.get("ap") or {}
    cp = receipt.get("cp") or {}
    ap_log = ap.get("model_log") or {}
    cp_log = cp.get("model_log") or {}
    bridge = receipt.get("bridge") or {}
    counters = bridge.get("counters") or {}

    def check(name: str, ok, detail: str) -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": str(detail)})
        if not ok:
            failures.append(f"{name}: {detail}")

    ap_summary = ap.get("summary") or {}
    cp_summary = cp.get("summary") or {}
    check("ap-runner-summary", "exit_status" in ap_summary,
          ap_summary.get("exit_status") or ap.get("summary_error")
          or "AP summary.json missing")
    check("cp-runner-summary", "exit_status" in cp_summary,
          cp_summary.get("exit_status") or cp.get("summary_error")
          or "CP summary.json missing")
    check("ap-handshake", ap_log.get("handshake_open") is not None,
          f"AP model.log handshake open (CP role): {ap_log.get('handshake_open')}")
    check("cp-handshake", cp_log.get("handshake_open") is not None,
          f"CP model.log handshake open (AP role): {cp_log.get('handshake_open')}")
    handshakes = bridge.get("handshakes") or {}
    check("bridge-handshake",
          (handshakes.get("ap") or {}).get("role") == "AP"
          and (handshakes.get("cp") or {}).get("role") == "CP",
          f"bridge machine HELLOs: {handshakes}")
    check("bridge-no-error", bridge.get("error") is None,
          f"bridge error: {bridge.get('error')}")
    refusals = bridge.get("refusals") or []
    unserved = bridge.get("unserved_reads") or []
    check("bridge-routes", not refusals and not unserved,
          f"refusals: {refusals}; unserved reads: {unserved}")
    publishes = ap_log.get("publishes") or []
    first_parts = publishes[0]["parts"] if publishes else None
    geometry = (validate_publish_geometry([(pa, n) for pa, n in first_parts])
                if first_parts else None)
    check("ap-first-publish", bool(geometry and geometry["ok"]),
          f"AP first bank-A publish geometry: {describe_geometry(geometry)}")
    writes = (counters.get("writes") or {})
    check("ap-to-cp-publish", writes.get("ap->cp", 0) >= 1,
          f"AP->CP WRITE frames forwarded: {writes.get('ap->cp', 0)}")
    cp_applied = [w for w in (cp_log.get("writes") or []) if w.get("space") == "CP_RING"]
    check("cp-applied", len(cp_applied) >= 1,
          f"CP applied WRITE lines (space CP_RING): {len(cp_applied)}")
    check("no-link-error", not ap_log.get("errors") and not cp_log.get("errors"),
          f"link ERROR lines: AP {ap_log.get('errors')}, CP {cp_log.get('errors')}")
    transfer_fail = ap.get("uart_transfer_fail")
    check("no-dma-fail", transfer_fail == 0,
          f"PCIeDMAC transfer fail lines in AP uart0.log: {transfer_fail}")


def write_receipt(path: Path, payload: dict) -> None:
    """Atomic JSON receipt (tmp + rename) so a killed run still leaves one."""
    tmp = Path(str(path) + ".tmp")
    try:
        tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
        os.replace(tmp, path)
    except OSError as exc:
        print(f"a6700-link-harness: cannot write {path}: {exc}", file=sys.stderr)


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------


def run_harness(plan: HarnessPlan) -> dict:
    """Execute one harness run and always leave a receipt and no own process.

    Every wait below is bounded by an explicit deadline; the runner kills its
    own QEMU group at ``--qemu-timeout``, the harness kills the peer group if
    it outlives the QEMU exit, and the finally path kills every group this
    harness spawned - nothing is ever signalled by name or pattern.
    """
    try:
        plan.harness_dir.mkdir(parents=True)
    except FileExistsError:
        print(f"a6700-link-harness: {plan.harness_dir} appeared after the plan check",
              file=sys.stderr)
        return {"schema": RECEIPT_SCHEMA, "verdict": "fail",
                "failures": ["harness directory appeared after the plan check"]}
    t0_wall = time.time()
    t0 = time.monotonic()
    receipt = {
        "schema": RECEIPT_SCHEMA,
        "dry_run": plan.dry_run,
        "side": plan.side,
        "peer_mode": plan.peer_mode,
        "effective_peer": plan.effective_peer,
        "harness_dir": str(plan.harness_dir),
        "socket_path": str(plan.socket_path),
        "socket_cp": str(plan.socket_cp) if plan.socket_cp else None,
        "machine_opts": plan.machine_opts,
        "timeouts": {"qemu_timeout_s": plan.qemu_timeout,
                     "connect_timeout_s": plan.connect_timeout,
                     "peer_timeout_s": plan.peer_timeout},
        "commands": {
            "runner": (plan.ap or plan.cp).runner_command,
            "qemu": plan.ap.qemu_command if plan.ap else None,
            "cp_runner": plan.cp.runner_command if plan.cp else None,
            "cp_qemu": plan.cp.qemu_command if plan.cp else None,
            "peer": plan.peer_command,
        },
        "inputs": input_identities(plan),
        "started_epoch": t0_wall,
        "validation": [],
        "failures": [],
    }
    log_fh = open(plan.log_path, "a", encoding="utf-8")

    def log(message: str) -> None:
        print(f"[{time.time():.3f}] {message}", file=log_fh, flush=True)

    def wait_runner(name: str, proc, label: str) -> None:
        try:
            rc = proc.wait(timeout=max(0.1, end_deadline - time.monotonic()))
            receipt[f"{label}_exit"] = f"exit {rc}"
        except subprocess.TimeoutExpired:
            procs.kill(name)
            receipt[f"{label}_exit"] = "killed by the harness (it did not exit)"
            receipt["failures"].append(
                f"the {label} runner did not exit before the harness deadline; its "
                "group was killed and QEMU may still be running - check the "
                f"{label} run directory")
        log(f"{label} runner exit: {receipt[f'{label}_exit']}")

    procs = ProcessSet()
    peer_proc = None
    try:
        prepare_socket_path(plan.socket_path)
        log(f"socket path prepared: {plan.socket_path}")
        if plan.socket_cp is not None:
            prepare_socket_path(plan.socket_cp)
            log(f"CP socket path prepared: {plan.socket_cp}")
        if plan.dry_run:
            receipt["verdict"] = "dry-run"
            log("dry-run: no process started")
            return receipt
        connect_deadline = t0 + plan.connect_timeout
        end_deadline = t0 + plan.connect_timeout + plan.qemu_timeout + RUNNER_MARGIN_S

        if plan.side == "ap":
            # Documented order (E9225 4): the peer first; it retries the connect
            # until QEMU's listening socket appears.
            if plan.effective_peer == "fake":
                peer_proc = procs.spawn("peer", plan.peer_command,
                                        plan.harness_dir / "peer.out")
                log("fake peer spawned; it retries the connect until QEMU listens")
            runner_proc = procs.spawn("runner", plan.ap.runner_command,
                                      plan.harness_dir / "runner.out")
            log("runner spawned; QEMU owns the listening socket and its own group")
            if plan.effective_peer == "protocol":
                sock = connect_bounded(plan.socket_path, connect_deadline)
                session = ProtocolPeerSession(sock, end_deadline, log)
                log("connected; driving the in-process protocol peer")
                try:
                    receipt["peer"] = session.run()
                finally:
                    sock.close()
                log(f"session ended: {receipt['peer'].get('closed_by') or receipt['peer'].get('error')}")
            wait_runner("runner", runner_proc, "ap")
            if peer_proc is not None:
                try:
                    peer_rc = peer_proc.wait(timeout=PEER_EXIT_WAIT_S)
                    receipt["peer_exit"] = f"exit {peer_rc}"
                except subprocess.TimeoutExpired:
                    procs.kill("peer")
                    receipt["peer_exit"] = "killed after the runner exit (receipt may be incomplete)"
                log(f"peer exit: {receipt['peer_exit']}")
            receipt["ap"] = collect_ap_side(plan)
            if plan.effective_peer == "fake":
                receipt["peer"] = collect_fake_peer(plan)
            validate_run(receipt, plan)

        elif plan.side == "cp":
            cp_proc = procs.spawn("cp-runner", plan.cp.runner_command,
                                  plan.harness_dir / "cp-runner.out")
            log("CP runner spawned; QEMU owns the listening socket and its own group")
            sock = connect_bounded(plan.socket_path, connect_deadline)
            session = ProtocolAPSession(sock, end_deadline, log)
            log("connected to the CP machine; driving the AP-role reference peer")
            try:
                receipt["peer"] = session.run()
            finally:
                sock.close()
            log(f"session ended: {receipt['peer'].get('closed_by') or receipt['peer'].get('error')}")
            wait_runner("cp-runner", cp_proc, "cp")
            receipt["cp"] = collect_cp_side(plan)
            validate_cp_run(receipt, plan)

        else:  # both
            ap_proc = procs.spawn("runner", plan.ap.runner_command,
                                  plan.harness_dir / "runner.out")
            log("AP runner spawned; QEMU owns the AP listening socket")
            cp_proc = procs.spawn("cp-runner", plan.cp.runner_command,
                                  plan.harness_dir / "cp-runner.out")
            log("CP runner spawned; QEMU owns the CP listening socket")
            ap_sock = cp_sock = None
            clock = None
            receipt["timebase"] = {"mode": plan.timebase,
                                   "determinism": tbase.describe_mode(plan.timebase)}
            try:
                ap_sock = connect_bounded(plan.ap.socket_path, connect_deadline)
                cp_sock = connect_bounded(plan.cp.socket_path, connect_deadline)
                if plan.timebase != "host":
                    clock = tbase.LockstepClock(
                        tbase.QmpClient(plan.ap.qmp_path, "ap-qmp"),
                        tbase.QmpClient(plan.cp.qmp_path, "cp-qmp"),
                        plan.quantum_ns, log, lockstep=plan.timebase == "lockstep")
                    clock.connect(connect_deadline)
                    log(f"timebase {plan.timebase}: QMP connected to both machines")
                bridge = BridgeSession(ap_sock, cp_sock, end_deadline, log, clock)
                log("both sockets connected; driving the bridge")
                receipt["bridge"] = bridge.run()
            except tbase.TimebaseError as exc:
                receipt["failures"].append(f"timebase: {exc}")
            finally:
                if clock is not None:
                    receipt["timebase"] = clock.summary(plan.timebase)
                    clock.close()
                for sock in (ap_sock, cp_sock):
                    if sock is not None:
                        try:
                            sock.close()
                        except OSError:
                            pass
            log(f"bridge ended: {receipt['bridge'].get('closed_by')} "
                f"error={receipt['bridge'].get('error')}")
            wait_runner("runner", ap_proc, "ap")
            wait_runner("cp-runner", cp_proc, "cp")
            receipt["ap"] = collect_ap_side(plan)
            receipt["cp"] = collect_cp_side(plan)
            validate_both_run(receipt, plan)
            for err in (receipt.get("timebase") or {}).get("errors", []):
                receipt["failures"].append(f"timebase: {err}")

        receipt["verdict"] = "pass" if not receipt["failures"] else "fail"
    except HarnessError as exc:
        receipt["failures"].append(f"harness refusal: {exc}")
        receipt["verdict"] = "fail"
    except Exception:
        receipt["failures"].append(
            "unexpected harness error:\n" + traceback.format_exc(limit=8))
        receipt["verdict"] = "fail"
    finally:
        outcomes = procs.kill_all()
        if outcomes:
            receipt["processes"] = outcomes
        for path in (plan.socket_path, plan.socket_cp,
                     *(s.qmp_path for s in plan.sides)):
            if path is None:
                continue
            try:
                Path(path).unlink(missing_ok=True)   # our own paths only
            except OSError:
                pass
        log_fh.close()
        receipt["finished_epoch"] = time.time()
        receipt["wall_seconds"] = round(receipt["finished_epoch"] - t0_wall, 1)
        write_receipt(plan.receipt_path, receipt)
    return receipt


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("harness_dir",
                    help="fresh run directory the harness owns (refused if it exists)")
    ap.add_argument("--side", choices=("ap", "cp", "both"), default="ap")
    ap.add_argument("--peer", choices=("fake", "protocol"), default="fake",
                    help="ap side only: fake spawns the E9225 peer.py, protocol "
                         "drives a6700_link.Peer in this process; cp/both always "
                         "use the in-process reference endpoint(s)")
    ap.add_argument("--machine-opts", default=AP_MACHINE_OPTS,
                    help="sony-a6700 machine options (cp-link is appended by the runner)")
    ap.add_argument("--socket", metavar="PATH", default=None,
                    help="AP link socket path (or the CP socket with --side cp; "
                         "default: $TMPDIR/opencode/a6700-link-harness-<dir>.sock)")
    ap.add_argument("--socket-cp", metavar="PATH", default=None,
                    help="CP link socket path for --side both (default: the AP "
                         "socket with -cp before .sock)")
    ap.add_argument("--qemu-timeout", type=float, default=DEFAULT_QEMU_TIMEOUT)
    ap.add_argument("--connect-timeout", type=float, default=DEFAULT_CONNECT_TIMEOUT)
    ap.add_argument("--peer-timeout", type=float, default=DEFAULT_PEER_TIMEOUT,
                    help="fake peer frame window (--peer fake only)")
    ap.add_argument("--cp-extra", default="", metavar="ARGS",
                    help="E9361: extra a6700_cp_run arguments (shell-split), appended after "
                         "the harness CP set; the QEMU command receipt does not show them")
    ap.add_argument("--ap-extra", default="", metavar="ARGS",
                    help="extra a6700_run arguments (shell-split), appended after the harness "
                         "AP set, e.g. \"--stall-after 60 --fail-on-uart 'Kernel panic'\"")
    ap.add_argument("--timebase", choices=tbase.MODES, default="host",
                    help="M1 AP/CP time base (--side both for icount sampling and lockstep): "
                         "host = CP on host time (default, uncoupled [U]); icount = both under "
                         "-icount, skew sampled over QMP; lockstep = icount plus a virtual-time "
                         "barrier, frames delivered at boundaries")
    ap.add_argument("--quantum-us", type=float, default=tbase.DEFAULT_QUANTUM_NS / 1000,
                    help="lockstep barrier quantum in guest microseconds (default 1000)")
    ap.add_argument("--dry-run", action="store_true",
                    help="write the plan receipt without starting any process")
    args = ap.parse_args(argv)
    try:
        import shlex
        plan = build_plan(Path(args.harness_dir), side=args.side, peer_mode=args.peer,
                          cp_extra=tuple(shlex.split(args.cp_extra)),
                          ap_extra=tuple(shlex.split(args.ap_extra)),
                          machine_opts=args.machine_opts, socket_path=args.socket,
                          socket_cp=args.socket_cp,
                          qemu_timeout=args.qemu_timeout,
                          connect_timeout=args.connect_timeout,
                          peer_timeout=args.peer_timeout, dry_run=args.dry_run,
                          timebase=args.timebase, quantum_ns=int(args.quantum_us * 1000))
    except HarnessError as exc:
        print(f"a6700-link-harness: {exc}", file=sys.stderr)
        return 2
    a6700_run.install_term_handler()  # a TERMed harness still runs its finally cleanup
    receipt = run_harness(plan)
    if receipt.get("verdict") == "dry-run":
        print(f"dry-run plan written to {plan.receipt_path}; no process started")
        return 0
    failed = [c for c in receipt.get("validation", []) if not c["ok"]]
    print(f"{receipt.get('verdict')}: {len(failed)} of {len(receipt.get('validation', []))} "
          f"checks failed; receipt {plan.receipt_path}")
    for failure in receipt.get("failures", []):
        print(f"  {str(failure).splitlines()[0]}")
    return 0 if receipt.get("verdict") == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
