"""Runner for the ILCE-6700 co-processor machine (sony-a6700-cp).

Default mode is the in-machine run controller (docs/a6700-cp/RUN_TERMINATION_PLAN.md): the CP runs under
-icount shift=1,sleep=off (--no-icount opts out), --budget/--idle/--until/--fault-on/--gates end the run on
a guest event, no HMP sampler, exit code = verdict code (0 reached, 10 idle, 11 budget, 20 fault, 30
refused, 40 guard, 2 error), summary.json schema v2.  --max-wall is then only the host guard.  The text
below describes the v1 behaviour, which --legacy restores (also implied by --qmp, --cp-link,
--timebase-quantum-ns, --dump-klog).

Observer-free: no gdbstub, no monitor.  The machine is fail-closed, so a run ends
at the first unmapped access (exit 2, UNMAPPED line on stderr), at QEMU's own exit,
or at the hard wall timeout; only this runner's own process group is killed.

  python -m tools.research.a6700_cp_run <rundir> [--image PATH] [--max-wall 20]
      [--stop-on-uart REGEX] [--fail-on-uart REGEX]... [--stall-after SECONDS]
      [--mmio-stop on|off] [--cores 1..4] [--loader] [--loader-exec]
      [--pcie-ep-respond] [--preload ADDR=PATH ...] [--dump-klog [--dump-after 40]]
      [--dump-mem ADDR:SIZE:NAME ...]
      [--no-hmp-sample] [--sample-interval 3] [--tomco PATH|none] [--backup PATH|none] [--trace-int]

--dump-klog opens a private HMP unix socket, and after --dump-after seconds
pmemsaves the tomco.txt boottime (0xC0000, 0x20000 B) and klog (0xE0000, 0x20000 B)
windows into the rundir, writes their printable strings to *.strings.txt and quits.
--dump-mem adds further pmemsave windows (repeatable); --loader maps the two 5 MiB
0xFE000000/0xFE800000 loader windows as RAM, and --preload adds reset-time blobs
there or inside DRAM. A preload inside the CP image patches the image buffer before
the image blob is registered; every other target is a reset-time blob after the
image and Backup. The guest may still zero a region during its own init (the
0x019D8070 registry is one such case).

--loader-exec is the AArch64 loader stage (docs/evidence/9244-a6700-cp-loader-exec.md): it passes
cp-loader=on,cp-loader-exec=on, so the machine resets cortex-a53 cores with EL3/EL2 at
0xFE049000 and aliases 0x8_00000000 over the first 256 MiB of DRAM. --cores selects
the core count (1..4, default 4); every core starts at the loader base and the loader
releases cores 2..4 through its own 0xFE005000 mailbox before all of them eret to
0x00108000. The image (--image, default cpapp-b.bin) is loaded there as the eret
target; --preload supplies loader_spi.bin, MIS.bin and the declared record fixtures.
--pcie-ep-respond adds cp-pcie-ep=respond, the declared AP-handshake stand-in at PA
0x00107F00 (answers JUMP 0x504D554A while it holds STBY 0x59425453) that the loader's
"CM:wait com fin" step waits on; it is off by default and needs --loader-exec.

--cp-timer-irq passes cp-timer-irq=on: the a6700-timer compare-match event on GIC
INTIDs 413..416 (the PBL timer channels 0..3 the image's static INTNO table names),
instead of plain storage that never produces a compare event. It is a delivery
contract only; the counter, the compare programming and the ISRs stay the guest's.
Default off, which keeps every earlier receipt's "no reload/irq" behaviour.

--cp-dma-window passes cp-dma-window=on: the two PL330/DMA330 controller pages
0xF1056000/0xF1057000 (4 KiB each) the entry-0x96 initialiser resets and probes, as
plain storage with reset 0 = idle. No command/descriptor execution and no completion
interrupt; the per-channel config page 0xF1058000 stays unmapped. Default off.

--cp-aif-window passes cp-aif-window=on: the single AIF/AIC port register page
0xF3411000 (4 KiB; port rows 6/16/30/32 of the image's own table at 0x010E391C) as
plain storage with reset 0. The first post-tsk_init MMIO is the read-modify-write of
+0x8 for port row 16 at 0x00B44894 (FUN_0076F654 -> 0x00B45542 -> 0x00B4486E). No port
status bit, clock gate, transfer or interrupt is modelled, and every other AIF port
page stays unmapped. Default off.

--cp-aif-window2 passes cp-aif-window2=on: the AIF/AIC port register page 0xF3511000
(4 KiB; port rows 7/17/31/33, the CAM1 copy of the 0xF3411000 page) as plain storage
with reset 0, an opt-in independent from --cp-aif-window. The walk's next measured
stop is the read-modify-write of +0x8 for port row 17 at 0x00B44894 (E9228
cp-run-116). No port status bit, clock gate, transfer or interrupt is modelled, and
every other AIF port page stays unmapped. Default off.

--cp-aif-family N (0..9) passes cp-aif-family=N: map the first N pages of the
measured remaining AIF/AIC port order 0xF3C11000, 0xF3822000, 0xF3922000,
0xF3C22000, 0xF3832000, 0xF3932000, 0xF3C32000, 0xF3580000, 0xF3582000 as plain
4 KiB storage with reset 0, independent of --cp-aif-window/--cp-aif-window2. Only
the pages up to N exist; page N+1 stays unmapped and fail-closed, so each increment
moves the stop by one measured page (E9237 §8.2, E9245). Default 0 maps nothing and
keeps the command byte-identical.

--cp-f348-window passes cp-f348-window=on: exactly the four measured 4 KiB
sub-pages of the CamCore IIF/SGC group 0xF3480000, 0xF3481000, 0xF3483000,
0xF3485000 (E9247 §7, the 50-word boot census over those four pages) as plain
storage with reset 0, one page at a time. No side effect, no hardware-set
status, no interrupt, no clock, no transfer; 0xF3482000, 0xF3484000 and
everything above 0xF3485FFF stay unmapped and fail-closed. Default off keeps
the command byte-identical.

--cp-zpd-window passes cp-zpd-window=on: exactly the one measured 4 KiB page of
the ZPD CamCore group, 0xF5800000 (E9258 §3/§4, E9260 §4.1: one word, +0x818 =
1 written at PC 0x00774F96), as plain storage with reset 0. One explicit
exception: the +0x904 status/ack word reads 0 and discards writes (logged once,
no storage), because the 0x772690 ack reads it back and would re-dispatch. No
status bit, interrupt, clock or transfer is modelled; 0xF5801000, 0xF5807000
and 0xF5808000..0xF580FFFF stay unmapped and fail-closed. Default off keeps the
command byte-identical.

--cp-camtdl-window passes cp-camtdl-window=on: exactly the one measured 4 KiB
page of the CamTdl CamCore group, 0xF3400000 (E9262 §4.1: eight writes,
+0x00 = 8, +0x08 = 8, +0xA0/+0xAC = 2, +0xA4/+0xB0 = 3, +0xA8/+0xB4 = 2; no
read of the page anywhere in the image), as plain storage with reset 0, writes
read back, no exception word and no side effect. No status bit, interrupt,
clock or transfer is modelled; 0xF3401000, 0xF3402000 and 0xF3403000..
0xF340FFFF stay unmapped and fail-closed. Default off keeps the command
byte-identical.

--cp-tdlaif-ports N passes cp-tdlaif-ports=N: the first N (0..3) pages of the
measured TDL group AIF order 0xF3A2E000, 0xF3A2F000, 0xF3A58000 (E9264, E9277
section 6), each one 4 KiB plain-storage region with reset 0, writes read back,
no exception word and no side effect. N=1 answers the E9264/E9265 stop at
0xF3A2E008, so the fail-closed stop moves to the AIC page 0xF382E008. When
--cp-camtdl-ports also covers the same group, the AIF and AIC pages of that
pair are ONE storage behind two views (E9272 [I], E9277 section 5). No hardware
status, descriptor producer, transfer, clock or interrupt is modelled. Default
0 maps nothing and keeps the command byte-identical.

--cp-camtdl-ports N passes cp-camtdl-ports=N: the first N (0..5) pages of the
measured AIC port family order 0xF382E000, 0xF382F000, 0xF3858000, 0xF40A0000,
0xF3C80000 (E9268 §7, E9266 for the first page), each one 4 KiB plain-storage
region with reset 0, writes read back, no exception word and no side effect.
N=1 answers the E9265 stop at 0xF382E008, so the fail-closed stop moves to the
sibling AIF page 0xF3A2F804; N=2..5 are observable in the --mmio-stop off
list/dumps because 0xF3A2F804 is not in the family. No hardware-set status bit
(AIF_INT_*/_STAT/_FIFO), interrupt, clock or transfer is modelled, the two
dual-role pages are mapped once (no alias region), and the AIF pages
0xF3A2E000/0xF3A2F000/0xF3A58000 stay unmapped and fail-closed. Default 0 maps
nothing and keeps the command byte-identical.

--cp-rdcl0-groups N passes cp-rdcl0-groups=N for N in 0..2: the first N RdcL0 groups
(E9291 §8), CAM0 at 0xF3410000 and CAM1 at 0xF3510000. Each group maps exactly two 4 KiB
plain-storage pages, B and B+0x2000 (the measured pages 0 and 2 of the 11-entry census,
cp-run-251), reset 0, writes read back, no side effect. B+0x1000, the AIF port page of
cp-aif-window / cp-aif-window2, is never mapped by this family. Default 0 maps nothing and
keeps the command byte-identical. Note: the class of this block is RdcL0 (E9291 §2.1);
the older "AIF control block" label (E9237 §6, E9262 §2) is superseded.

--cp-dmac-model passes cp-dmac-model=on: the CP-side PCIe DMAC contract at 0xF6780000
(E9239 C1-C16) replaces the plain-storage window: measured register set 0x1200 bytes,
W1C never stored, synchronous list executor (kinds 1/9 copy, 6 stops), peer operands
0x8_03F8xxxx resolved into a separate model-internal shadow, completions/aborts on GIC
INTID 403, unmodelled words logged once and answered 0. Default off keeps the
plain-storage behaviour of E9228 byte-identical.

--cp-ospi-model passes cp-ospi-model=on (E9351): the CONFIG word at 0xF1054000 reads
bit 31 as idle and stores the other bits; every other offset stays fail-closed (catch-all
UNMAPPED path). Default off keeps the block unmapped.

--cp-link SOCKET passes cp-link=chl_2 and adds
-chardev socket,id=chl_2,path=SOCKET,server=on,wait=off,telnet=off: the typed CP<->AP
link transport (docs/evidence/9254-a6700-cp-link-transport.md). QEMU is the socket
server; a host test peer connects and speaks HELLO (role AP), WRITE, READ_REQ/READ_RESP
and BELL. A stale socket at SOCKET is removed only if it is a socket; any other file or
directory is refused. Default off keeps the command byte-identical.

Default: `info registers -a` samples every --sample-interval (3 s) over a private
HMP socket (read-only), recorded as pc_samples/lr_samples; 3 identical samples on all
cores end the run early with verdict `stalled` (stop.kind = stalled). The QEMU process
group is killed on every exit path.

Writes stderr.log, stdout.log and summary.json into the new <rundir>.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import signal
import socket
import stat
import subprocess
import sys
import time
from pathlib import Path

from project_paths import PROJECT_ROOT
from tools.research import a6700_runctl_run as rcr
from tools.research import a6700_verdict as verdicts
from tools.research import log_store
from tools.research.a6700_cp_backup_overlay import verify_overlay_pin
from tools.research.a6700_run import (QBIN, RTC_BASE_DEFAULT, LineTail, StopRules, _detach_kwargs,
                                      _MaxWallAction, _regex, rtc_spec, set_rtc_base, default_gate_plugin, install_term_handler,
                                      parse_pc_gates, pc_gate_plugin_arg, terminate_tree)
from tools.research.a6700_timebase import ICOUNT_SPEC

GATE_POLL_S = 0.5  # how often the gate rules read the CP UART while a gate is armed

DEFAULT_TOMCO = PROJECT_ROOT / "artifacts" / "a6700-boot" / "cp-fw" / "tomco.txt"
DEFAULT_BACKUP = Path(os.environ.get(
    "A6700_BACKUP", str(PROJECT_ROOT / "artifacts" / "a6700-boot" / "run" / "fat" / "Backup.bin")))
DEFAULT_IMAGE = PROJECT_ROOT / "artifacts" / "a6700-boot" / "cp-fw" / "cpapp-b.bin"
# E9353: an undecoded polled OSPI status read ends the run (cp-ospi-model refusal).
OSPI_REFUSE = re.compile(r"a6700-cp: OSPI-REFUSE .*")
# E9428: an adam-stub contract refusal (runctl reason adam-refuse).
ADAM_REFUSE = re.compile(r"adam-stub: REFUSE .*")


def parse_adam_status(text: str) -> list[tuple[int, int | None, int]]:
    """Validate an adam-stub-status script (E9428): lines ``boot polls value``, ``#`` comments.

    ``boot`` is 1 or 2, ``polls`` a positive count or ``-`` (every later poll), ``value`` a
    32-bit word. The script is a declared [A] input: the runner refuses a malformed one before
    QEMU starts, so the machine never reads a half-understood script.
    """
    out: list[tuple[int, int | None, int]] = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) != 3:
            raise SystemExit(f"adam-stub-status line {n}: expected 'boot polls value': {line!r}")
        try:
            boot, value = int(parts[0], 0), int(parts[2], 0)
            polls = None if parts[1] == "-" else int(parts[1], 0)
        except ValueError:
            raise SystemExit(f"adam-stub-status line {n}: not a number: {line!r}") from None
        if boot not in (1, 2):
            raise SystemExit(f"adam-stub-status line {n}: boot must be 1 or 2")
        if polls is not None and polls <= 0:
            raise SystemExit(f"adam-stub-status line {n}: polls must be > 0 or '-'")
        if not 0 <= value <= 0xFFFFFFFF:
            raise SystemExit(f"adam-stub-status line {n}: value is not a 32-bit word")
        if out and out[-1][0] == boot and out[-1][1] is None:
            raise SystemExit(f"adam-stub-status line {n}: boot {boot} already ends with '-'")
        out.append((boot, polls, value))
    if len(out) > 32:
        raise SystemExit("adam-stub-status: more than 32 lines (machine limit)")
    if not out:
        raise SystemExit("adam-stub-status: no entries")
    return out
UNMAPPED = re.compile(
    r"a6700-cp: UNMAPPED (read|write) addr=(0x[0-9a-fA-F]+) size=(\d+) "
    r"val=0x[0-9a-fA-F]+ pc=(0x[0-9a-fA-F]+)")


def parse_stop(stderr_text: str) -> dict | None:
    """First UNMAPPED line as {kind, addr, size, pc}, or None."""
    m = UNMAPPED.search(stderr_text)
    if not m:
        return None
    return {"kind": m[1], "addr": m[2], "size": int(m[3]), "pc": m[4]}


# [O] tomco.txt: boottime_addr/size and klog_addr/size.
DUMP_WINDOWS = (("boottime", 0x000C0000, 0x20000), ("klog", 0x000E0000, 0x20000))


def dump_commands(extra: tuple[tuple[str, int, int], ...] = ()) -> list[str]:
    """Relative file names: QEMU runs with cwd=rundir (HMP echoes long lines slowly)."""
    return [f"pmemsave 0x{addr:x} {size} {name}.bin"
            for name, addr, size in DUMP_WINDOWS + extra]


def parse_dump_mem(items: list[str]) -> tuple[tuple[str, int, int], ...]:
    """``ADDR:SIZE:NAME`` entries for one extra HMP pmemsave window each."""
    out = []
    for item in items:
        try:
            addr, size, name = item.split(":")
        except ValueError:
            raise SystemExit(f"--dump-mem needs ADDR:SIZE:NAME: {item}") from None
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
            raise SystemExit(f"--dump-mem name must match [A-Za-z0-9_.-]+: {item}")
        out.append((name, int(addr, 0), int(size, 0)))
    return tuple(out)


def parse_preload(items: list[str]) -> tuple[tuple[int, Path], ...]:
    """``ADDR=PATH`` entries loaded into guest RAM before reset."""
    out = []
    for item in items:
        addr, sep, path = item.partition("=")
        if not sep or not addr or not path:
            raise SystemExit(f"--preload needs ADDR=PATH: {item}")
        if "," in path or ";" in path:
            raise SystemExit(f"--preload path must not contain ',' or ';': {item}")
        out.append((int(addr, 0), Path(path).resolve()))
    return tuple(out)


def extract_strings(data: bytes, min_len: int = 6) -> list[str]:
    return [m.group().decode("ascii") for m in re.finditer(
        rb"[\x20-\x7e]{%d,}" % min_len, data)]


def parse_regs(text: str) -> dict[int, dict[str, str]]:
    """{core: {pc, lr}} from `info registers -a` output (escape codes ignored)."""
    text = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", text)
    return {int(m[1]): {"pc": m[3], "lr": m[2]} for m in re.finditer(
        r"CPU#(\d+).*?R14=([0-9a-f]{8}) R15=([0-9a-f]{8})", text, re.S)}


def parse_pcs(text: str) -> dict[int, str]:
    return {k: v["pc"] for k, v in parse_regs(text).items()}


def stalled(samples: list[dict]) -> bool:
    """True if the last 3 samples have identical PCs on every core (2 repeats)."""
    return len(samples) >= 3 and samples[-1] == samples[-2] == samples[-3]


def sample_regs(rundir: Path, cores: int) -> dict[int, dict[str, str]]:
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(10)
    s.connect(str(rundir / "hmp.sock"))
    s.recv(65536)  # banner
    s.sendall(b"info registers -a\n")
    out = ""
    while len(parse_regs(out)) < cores:
        out += s.recv(65536).decode(errors="replace")
    s.close()
    return parse_regs(out)


def dump_klog(rundir: Path, extra: tuple[tuple[str, int, int], ...] = ()) -> None:
    """One HMP connection: pmemsave all windows, wait for the files, then quit.

    a6700_run.hmp_command is not used: it can return on the banner prompt and
    close the socket before QEMU has read the command.
    """
    windows = DUMP_WINDOWS + extra
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(30)
    s.connect(str(rundir / "hmp.sock"))
    s.recv(65536)  # banner
    for cmd, (name, _, size) in zip(dump_commands(extra), windows):
        s.sendall((cmd + "\n").encode())
        out, deadline = rundir / f"{name}.bin", time.time() + 30
        while not (out.exists() and out.stat().st_size == size):
            if time.time() > deadline:
                raise RuntimeError(f"pmemsave did not produce {out}")
            time.sleep(0.2)
    for name, _, _ in windows:
        lines = extract_strings((rundir / f"{name}.bin").read_bytes())
        (rundir / f"{name}.strings.txt").write_text("\n".join(lines) + "\n")
    s.sendall(b"quit\n")
    s.close()


def trace_args(log: Path) -> list[str]:
    return ["-d", "int,guest_errors,cpu_reset", "-D", str(log)]


def append_cp_link(opts: str, cp_link: str) -> str:
    """Append cp-link=chl_2 to a machine option string, refusing duplicates."""
    if "cp-link=" in opts:
        raise SystemExit("--cp-link adds cp-link=chl_2; do not also pass "
                         "cp-link in the machine options")
    if "," in cp_link or ";" in cp_link:
        raise SystemExit(f"--cp-link socket path must not contain ',' or ';': {cp_link}")
    return opts + ",cp-link=chl_2"


def build_cmd(image: Path, mmio_stop: str, cores: int = 4,
              monitor: Path | None = None, tomco: Path | None = None,
              uart: Path | None = None, trace_int: Path | None = None,
              backup: Path | None = None, loader: bool = False,
              preload: tuple[tuple[int, Path], ...] = (),
              loader_exec: bool = False,
              pcie_ep_respond: bool = False,
              timer_irq: bool = False,
              dma_window: bool = False,
              aif_window: bool = False,
              aif_window2: bool = False,
              aif_family: int = 0,
              dmac_model: bool = False,
              cp_link: str | None = None,
              f348_window: bool = False,
              zpd_window: bool = False,
              camtdl_window: bool = False,
              tdlaif_ports: int = 0,
              camtdl_ports: int = 0,
              rdcl0_groups: int = 0,
              mmio_trace: bool = False,
              ospi_model: bool = False,
              ospi_flash: Path | None = None,
              pc_sample: bool = False,
              link_bell_out: bool = False,
              link_peer_pull: bool = False,
              dram_window: bool = False,
              qemu_args: tuple = (), pc_probe: str = "", pc_window: str = "",
              icount: str | None = None, qmp: Path | str | None = None,
              timebase_quantum_ns: int = 0,
              runctl_opts: str = "",
              pc_gates: tuple[Path, Path] | None = None,
              gates_out: Path | None = None,
              loop_watch: tuple[Path, list[str]] | None = None,
              loop_watch_out: Path | None = None,
              log_level: str = "",
              link_snap: bool = False,
              snapshot_drive: Path | str | None = None,
              load_tag: str | None = None,
              adam_opts: str = "") -> list[str]:
    uart = uart or Path(os.devnull)
    if load_tag and not snapshot_drive:
        raise SystemExit("--load-snapshot needs --snapshot-drive")
    if not 0 <= aif_family <= 9:
        raise SystemExit(f"--cp-aif-family must be 0..9, not {aif_family}")
    if not 0 <= tdlaif_ports <= 3:
        raise SystemExit(f"--cp-tdlaif-ports must be 0..3, not {tdlaif_ports}")
    if not 0 <= camtdl_ports <= 5:
        raise SystemExit(f"--cp-camtdl-ports must be 0..5, not {camtdl_ports}")
    if not 0 <= rdcl0_groups <= 2:
        raise SystemExit(f"--cp-rdcl0-groups must be 0..2, not {rdcl0_groups}")
    if loader_exec:
        # The loader stage needs its windows; every core resets at 0xFE049000 and
        # the loader releases cores 2..4 itself (cp-run-073+), so --cores is kept.
        loader = True
    opts = (f"sony-a6700-cp,cp-image={image},mmio-stop={mmio_stop},cp-cores={cores}"
            + (f",tomco={tomco}" if tomco else "")
            + (f",backup={backup}" if backup else "")
            + (",cp-loader=on" if loader else "")
            + (",cp-loader-exec=on" if loader_exec else "")
            + (",cp-pcie-ep=respond" if pcie_ep_respond else "")
            + (",cp-timer-irq=on" if timer_irq else "")
            + (",cp-dma-window=on" if dma_window else "")
            + (",cp-aif-window=on" if aif_window else "")
            + (",cp-aif-window2=on" if aif_window2 else "")
            + (f",cp-aif-family={aif_family}" if aif_family else "")
            + (",cp-f348-window=on" if f348_window else "")
            + (",cp-zpd-window=on" if zpd_window else "")
            + (",cp-camtdl-window=on" if camtdl_window else "")
            + (f",cp-tdlaif-ports={tdlaif_ports}" if tdlaif_ports else "")
            + (f",cp-camtdl-ports={camtdl_ports}" if camtdl_ports else "")
            + (f",cp-rdcl0-groups={rdcl0_groups}" if rdcl0_groups else "")
            + (",cp-dmac-model=on" if dmac_model else "")
            + (",mmio-trace=on" if mmio_trace else "")
            # Only when asked: an older QBIN without the log-level property would refuse it.
            + (f",log-level={log_level}" if log_level else "")
            + (",cp-ospi-model=on" if ospi_model else "")
            + (f",cp-ospi-flash=on,cp-ospi-flash-image={ospi_flash}" if ospi_flash else "")
            + (",cp-pc-sample=on" if pc_sample else "")
            + (",cp-link-bell-out=on" if link_bell_out else "")
            + (",cp-link-peer-pull=on" if link_peer_pull else "")
            + (",cp-dram-window=on" if dram_window else "")
            + (f",cp-pc-sample-probe={pc_probe}" if pc_probe else "")
            + (f",cp-pc-sample-window={pc_window}" if pc_window else "")
            + (f",timebase-quantum-ns={timebase_quantum_ns}" if timebase_quantum_ns else "")
            + (",cp-link-snap=on" if link_snap else "")
            + adam_opts
            + runctl_opts)
    if cp_link:
        opts = append_cp_link(opts, cp_link)
    if preload:
        opts += ",cp-preload=" + ";".join(f"{addr:#x}={path}" for addr, path in preload)
    cmd = [str(QBIN), "-M", opts,
           "-smp", str(cores), "-display", "none", "-serial", f"file:{uart}", "-no-reboot",
           "-rtc", rtc_spec(),   # E9463: fixed RTC base, never host time
           "-monitor", f"unix:{monitor.name},server,nowait" if monitor else "none",
           *(trace_args(trace_int) if trace_int else [])]
    if cp_link:
        cmd += ["-chardev",
                f"socket,id=chl_2,path={cp_link},server=on,wait=off,telnet=off"]
    if icount:
        # M1: same instruction clock as the AP (a6700_timebase.ICOUNT_SPEC); forces
        # single-threaded TCG.  Default off: the CP clock then follows host time.
        cmd += ["-icount", icount]
    if qmp:
        cmd += ["-qmp", f"unix:{qmp},server=on,wait=off"]  # M1 harness clock access
    if pc_gates:
        # P2: log/stop PC-gate plugin (AArch32 CP code works with abs gates); needs the build's plugin.
        cmd += ["-plugin", pc_gate_plugin_arg(*pc_gates, gates_out or Path("pc_gates.log"))]
    if loop_watch:
        # E9501: opt-in spin detector (a second -plugin; the CP vCPU spin of E9492 is its first target).
        cmd += ["-plugin", rcr.loop_watch_plugin_arg(loop_watch[0], loop_watch[1],
                                                     loop_watch_out or Path("loop_watch.log"))]
    if qemu_args:
        cmd += list(qemu_args)  # E9362: raw QEMU options, log-only use (e.g. -trace events)
    if snapshot_drive:
        # E9413: savevm needs a snapshot-capable block device; if=none keeps it off the guest bus.
        if "," in str(snapshot_drive):
            raise SystemExit("--snapshot-drive path must not contain ','")
        cmd += ["-drive", f"if=none,id=cpsnap,format=qcow2,file={snapshot_drive}"]
    if load_tag:
        cmd += ["-loadvm", load_tag, "-S"]  # the harness verifies the pair, then sends cont
    return cmd


def poll_gates(rules: StopRules, tail: LineTail, uart: Path, now: float) -> tuple[str, str] | None:
    """One observer-free gate check: new cp-uart.log lines, then the stall and size rules.

    The size rule (log-cap) also covers stderr.log, where --mmio-trace and --qemu-arg -trace
    output lands.
    """
    before = tail.offset
    lines = tail.poll()
    if tail.offset != before:
        rules.on_uart_growth(now)
    hit = rules.on_uart_lines(lines)
    if hit is None:
        sizes = {p.name: p.stat().st_size for p in (uart, uart.with_name("stderr.log"))
                 if p.exists()}
        hit = rules.check(now, sizes)
    return hit


def run(args: argparse.Namespace) -> dict:
    rundir, image = Path(args.rundir).resolve(), Path(args.image).resolve()
    if rundir.exists():
        raise SystemExit(f"{rundir} exists; refusing to reuse a run directory")
    if not image.is_file():
        raise SystemExit(f"image not found: {image}")
    tomco = None if args.tomco in (None, "none") else Path(args.tomco).resolve()
    if tomco and not tomco.is_file():
        raise SystemExit(f"tomco not found: {tomco}")
    overlay = verify_overlay_pin(getattr(args, "cp_backup_overlay", None),
                                 getattr(args, "cp_backup_overlay_sha256", None),
                                 stock=DEFAULT_BACKUP)
    if overlay is not None:
        if args.backup != str(DEFAULT_BACKUP):
            raise SystemExit("--cp-backup-overlay replaces the Backup input; do not also pass --backup")
        backup = overlay  # a separate, pinned, read-only input; the stock file is not touched
    else:
        backup = None if args.backup in (None, "none") else Path(args.backup).resolve()
        if backup and not backup.is_file():
            raise SystemExit(f"backup not found: {backup}")
    preload = parse_preload(getattr(args, "preload", []))
    for _, path in preload:
        if not path.is_file():
            raise SystemExit(f"preload not found: {path}")
    dumps = parse_dump_mem(getattr(args, "dump_mem", []))
    loader = getattr(args, "loader", False)
    loader_exec = getattr(args, "loader_exec", False)
    pcie_ep_respond = getattr(args, "pcie_ep_respond", False)
    timer_irq = getattr(args, "cp_timer_irq", False)
    dma_window = getattr(args, "cp_dma_window", False)
    aif_window = getattr(args, "cp_aif_window", False)
    aif_window2 = getattr(args, "cp_aif_window2", False)
    aif_family = getattr(args, "cp_aif_family", 0)
    dmac_model = getattr(args, "cp_dmac_model", False)
    mmio_trace = getattr(args, "mmio_trace", False)
    cp_link = getattr(args, "cp_link", None)
    f348_window = getattr(args, "cp_f348_window", False)
    zpd_window = getattr(args, "cp_zpd_window", False)
    camtdl_window = getattr(args, "cp_camtdl_window", False)
    tdlaif_ports = getattr(args, "cp_tdlaif_ports", 0)
    camtdl_ports = getattr(args, "cp_camtdl_ports", 0)
    rdcl0_groups = getattr(args, "cp_rdcl0_groups", 0)
    ospi_flash = getattr(args, "cp_ospi_flash", None)
    ospi_model = getattr(args, "cp_ospi_model", False) or ospi_flash is not None
    if ospi_flash is not None:
        # E9356: the flash device needs the controller model and a comma-free path (QEMU option).
        if not ospi_flash.is_file():
            raise SystemExit(f"--cp-ospi-flash image not found: {ospi_flash}")
        if "," in str(ospi_flash):
            raise SystemExit("--cp-ospi-flash path must not contain ','")
    # E9428: cp-dma330 / adam-stub / adam-stub-status (all default off)
    dma330 = getattr(args, "cp_dma330", False)
    adam_stub = getattr(args, "adam_stub", False)
    adam_status = getattr(args, "adam_stub_status", None)
    adam_status_sha = None
    if adam_stub and (ospi_flash is None or not dma330):
        raise SystemExit("--adam-stub needs --cp-ospi-flash and --cp-dma330 (E9423 section 5)")
    if adam_status is not None:
        if not adam_stub:
            raise SystemExit("--adam-stub-status needs --adam-stub")
        adam_status = Path(adam_status).resolve()
        if "," in str(adam_status) or ";" in str(adam_status):
            raise SystemExit("--adam-stub-status path must not contain ',' or ';'")
        data = adam_status.read_bytes()
        parse_adam_status(data.decode("ascii"))
        adam_status_sha = hashlib.sha256(data).hexdigest()
    adam_opts = ((",cp-dma330=on" if dma330 else "") + (",adam-stub=on" if adam_stub else "")
                 + (f",adam-stub-status={adam_status}" if adam_status else ""))
    # E9432: opt-in virtual deadline grid that bounds the -icount round-robin slices
    rr_slice_ns = getattr(args, "rr_slice_ns", 0) or 0
    if rr_slice_ns:
        adam_opts += f",cp-rr-slice-ns={rr_slice_ns}"
    cores = args.cores
    if loader_exec:
        loader = True
    if pcie_ep_respond and not loader_exec:
        raise SystemExit("--pcie-ep-respond needs --loader-exec")
    if cp_link:
        sock = Path(cp_link)
        if sock.exists() and not stat.S_ISSOCK(sock.stat().st_mode):
            raise SystemExit(f"--cp-link refuses to remove a non-socket path: {sock}")
        sock.unlink(missing_ok=True)
    if not QBIN.is_file():
        raise SystemExit(f"QEMU binary not found: {QBIN}")
    rundir.mkdir(parents=True)
    # runctl mode (default, args.legacy False): the machine's run controller ends the run.
    runctl_mode = not getattr(args, "legacy", True)
    until = rcr.split_names(getattr(args, "until", None))
    fault_on = rcr.split_names(getattr(args, "fault_on", None))
    gates_src = getattr(args, "pc_gates", None)
    pc_gates, gate_kinds, plugin_sha = None, {}, None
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
                         or rcr.find_gate_plugin(default_gate_plugin().parent.parent, QBIN, "loop_watch")).resolve()
        if not lw_plugin.is_file():
            raise SystemExit(f"--loop-watch needs {lw_plugin} "
                             "(build: emulators/qemu-a6700/build_qemu.sh writes plugins/<build-id>/)")
        loop_watch = (lw_plugin, lw_tokens)
    runctl_opts, qmp_path, icount = "", getattr(args, "qmp", None), getattr(args, "icount", None)
    jsonl = rundir / "runctl.jsonl"
    stop_on_uart = getattr(args, "stop_on_uart", None)
    fail_on_uart = tuple(getattr(args, "fail_on_uart", None) or ())
    if runctl_mode:
        qmp_path = str(rcr.qmp_socket_path(rundir, qmp_path))
        if not getattr(args, "no_icount", False):
            icount = icount or ICOUNT_SPEC  # same instruction clock as the AP; idle/budget need it
        uart_stop = [rcr.literal_marker(stop_on_uart, "--stop-on-uart")] if stop_on_uart else []
        uart_fail = [rcr.literal_marker(p, "--fail-on-uart") for p in fail_on_uart]
        until_all = list(dict.fromkeys(
            until + [n for n, k in gate_kinds.items() if k == rcr.STOP_TARGET]
            + (["uart-stop"] if uart_stop else [])))
        if (icount and loader_exec and not args.idle and not rr_slice_ns
                and not (getattr(args, "timebase_quantum_ns", 0) or 0)):
            print("a6700_cp_run: WARNING: -icount with no idle poll, no time-base quantum and no "
                  "--rr-slice-ns: core 0 can finish both loader releases before cores 1..3 start "
                  "and they stay in the pen 0xFE0494CC (E9432); pass --rr-slice-ns 1000000",
                  file=sys.stderr)
        runctl_opts = rcr.runctl_machine_opts(
            out=jsonl, budget_s=args.budget, idle_s=args.idle,
            idle_max_insns=args.idle_max_insns, until=until_all,
            uart_stop=uart_stop, uart_fail=uart_fail)
    sample_hmp = bool(args.hmp_sample) and not runctl_mode  # runctl: no HMP sampling (observer)
    snap_drive = getattr(args, "snapshot_drive", None)
    load_tag = getattr(args, "load_snapshot", None)
    if snap_drive:
        snap_drive = Path(snap_drive).resolve()
        if load_tag:
            if not snap_drive.is_file():
                raise SystemExit(f"--load-snapshot needs {snap_drive} (the pair rung's CP state clone)")
        else:
            if snap_drive.exists():
                raise SystemExit(f"{snap_drive} exists; refusing to reuse a CP snapshot drive")
            # E9413: an empty qcow2 that only stores the savevm state (no guest data).
            subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", str(snap_drive), "1M"],
                           check=True)
    cmd = build_cmd(image, args.mmio_stop, cores,
                    rundir / "hmp.sock" if args.dump_klog or sample_hmp else None, tomco,
                    rundir / "cp-uart.log", rundir / "qemu.log" if args.trace_int else None, backup,
                    loader, preload, loader_exec, pcie_ep_respond, timer_irq,
                    dma_window, aif_window, aif_window2, aif_family, dmac_model,
                    cp_link, f348_window, zpd_window, camtdl_window,
                    tdlaif_ports, camtdl_ports, rdcl0_groups, mmio_trace,
                    ospi_model=ospi_model, ospi_flash=ospi_flash,
                    pc_sample=getattr(args, "cp_pc_sample", False),
                    link_bell_out=getattr(args, "cp_link_bell_out", False),
                    link_peer_pull=getattr(args, "cp_link_peer_pull", False),
                    dram_window=getattr(args, "cp_dram_window", False),
                    qemu_args=tuple(getattr(args, "qemu_arg", None) or ()),
                    pc_probe=getattr(args, "cp_pc_sample_probe", "") or "",
                    pc_window=getattr(args, "cp_pc_sample_window", "") or "",
                    icount=icount,
                    qmp=qmp_path,
                    timebase_quantum_ns=getattr(args, "timebase_quantum_ns", 0) or 0,
                    runctl_opts=runctl_opts, pc_gates=pc_gates,
                    log_level=getattr(args, "log_level", "") or "",
                    gates_out=rundir / "pc_gates.log",
                    loop_watch=loop_watch, loop_watch_out=rundir / "loop_watch.log",
                    link_snap=getattr(args, "cp_link_snap", False),
                    snapshot_drive=snap_drive, load_tag=load_tag, adam_opts=adam_opts)
    pcs: list = []
    lrs: list = []
    verdict = "exited"
    t0 = time.time()
    # Early-exit gates (shared with a6700_run: the same StopRules, reading cp-uart.log).
    # The wall cap below stays the backstop; the gates end the run at the event.
    stall_after = getattr(args, "stall_after", None)
    rules = StopRules(t0=t0, success=stop_on_uart, fail=fail_on_uart, stall_after=stall_after)
    uart_tail = LineTail(rundir / "cp-uart.log")
    gated = True  # the log-cap size rule is always armed; the UART rules only when given
    outcome = None
    with open(rundir / "stdout.log", "w") as out, open(rundir / "stderr.log", "w") as err:
        proc = subprocess.Popen(cmd, stdout=out, stderr=err, cwd=rundir, **_detach_kwargs())
        status = None
        dumped = False
        try:
            if runctl_mode:
                guard = args.timeout if getattr(args, "max_wall_set", False) else rcr.RUNCTL_GUARD_CP_S
                if getattr(args, "qmp_external", False):  # P3: the link harness owns QMP
                    outcome = rcr.wait_external(proc, jsonl, guard, t0, terminate_tree,
                                                [rundir / "cp-uart.log", rundir / "stderr.log"])
                else:
                    outcome = rcr.drive(proc, Path(qmp_path), jsonl, guard, t0, terminate_tree,
                                        [rundir / "cp-uart.log", rundir / "stderr.log"])
                verdict, status = outcome.verdict["name"], rcr.summary_fields(outcome)["exit_status"]
            while status is None:
                el = time.time() - t0
                if el >= args.timeout:
                    verdict, status = "timeout", f"timeout after {args.timeout} s (killed)"
                    break
                step = args.timeout - el
                if args.hmp_sample:
                    step = min(step, args.sample_interval)
                if gated:
                    step = min(step, GATE_POLL_S)
                if args.dump_klog and not dumped:
                    step = min(step, max(args.dump_after - el, 0.05))
                try:
                    status = proc.wait(timeout=step)
                    break
                except subprocess.TimeoutExpired:
                    pass
                if gated:
                    hit = poll_gates(rules, uart_tail, rundir / "cp-uart.log", time.time())
                    if hit is not None:
                        verdict, status = hit
                        break
                if args.hmp_sample:
                    try:
                        regs = sample_regs(rundir, cores)
                    except OSError:
                        regs = None  # QEMU is exiting
                    if regs:
                        pcs.append({str(k): v["pc"] for k, v in regs.items()})
                        lrs.append({str(k): v["lr"] for k, v in regs.items()})
                        if stalled(pcs):
                            verdict, status = "stalled", "stalled (killed)"
                            break
                if args.dump_klog and not dumped and time.time() - t0 >= args.dump_after:
                    dump_klog(rundir, dumps)
                    dumped = True
        finally:
            # Own child's tree only (TERM, then KILL; taskkill /T on Windows). Also runs on
            # Ctrl-C and on SIGTERM (install_term_handler), so a killed runner leaves no QEMU.
            terminate_tree(proc)
    if gated and verdict == "exited":
        # A marker printed just before QEMU exited still counts.
        late = rules.on_uart_lines(uart_tail.poll())
        if late is not None:
            verdict, status = late
    stderr_text = (rundir / "stderr.log").read_text(errors="replace")
    stop = parse_stop(stderr_text)
    refusals = [m.group(0) for m in OSPI_REFUSE.finditer(stderr_text)]
    if refusals and verdict == "exited":
        verdict = "ospi-refuse"
    adam_refusals = [m.group(0) for m in ADAM_REFUSE.finditer(stderr_text)]
    if adam_refusals and verdict == "exited":
        verdict = "adam-refuse"
    if verdict == "stalled" and stop is None:
        stop = {"kind": "stalled", "pcs": pcs[-1], "lrs": lrs[-1]}
    summary = {"exit_status": status, "verdict": verdict,
               "gates": {"stop_on_uart": stop_on_uart.pattern if stop_on_uart else None,
                         "fail_on_uart": [p.pattern for p in rules.fail],
                         "stall_after": stall_after, "max_wall": args.timeout,
                         "uart_log": str(rundir / "cp-uart.log")},
               "stop": stop, "lr_samples": lrs,
               "image_sha256": hashlib.sha256(image.read_bytes()).hexdigest(),
               "qemu_sha256": hashlib.sha256(QBIN.read_bytes()).hexdigest(), "rtc": rtc_spec(),
               "cores": cores, "backup": str(backup) if backup else None,
               "backup_sha256": hashlib.sha256(backup.read_bytes()).hexdigest() if backup else None, "qemu_log": str(rundir / "qemu.log") if args.trace_int else None, "uart_log": str(rundir / "cp-uart.log"), "tomco": str(tomco) if tomco else None,
               "tomco_sha256": hashlib.sha256(tomco.read_bytes()).hexdigest() if tomco else None, "dump_klog": args.dump_klog, "pc_samples": pcs, "command": cmd,
               "loader": loader,
               "loader_exec": loader_exec,
               "pcie_ep_respond": pcie_ep_respond,
               "cp_timer_irq": timer_irq,
               "cp_dma_window": dma_window,
               "cp_aif_window": aif_window,
               "cp_aif_window2": aif_window2,
               "cp_aif_family": aif_family,
               "cp_f348_window": f348_window,
               "cp_zpd_window": zpd_window,
               "cp_camtdl_window": camtdl_window,
               "cp_tdlaif_ports": tdlaif_ports,
               "cp_camtdl_ports": camtdl_ports,
               "cp_rdcl0_groups": rdcl0_groups,
                "cp_backup_overlay": str(overlay) if overlay else None,
               "cp_dmac_model": dmac_model,
               "cp_ospi_model": ospi_model,
               "cp_ospi_flash": str(ospi_flash) if ospi_flash else None,
               "cp_ospi_flash_sha256": (hashlib.sha256(ospi_flash.read_bytes()).hexdigest()
                                        if ospi_flash else None),
               "ospi_refuse": refusals[-1] if refusals else None,
               "cp_dma330": dma330,
               "cp_rr_slice_ns": rr_slice_ns,
               "adam_stub": adam_stub,
               "adam_stub_status": str(adam_status) if adam_status else None,
               "adam_stub_status_sha256": adam_status_sha,
               "adam_refuse": adam_refusals[0] if adam_refusals else None,
               "mmio_trace": mmio_trace,
               "cp_link": cp_link,
               "cp_link_chardev": "chl_2" if cp_link else None,
               "preload": [{"addr": f"{addr:#x}", "path": str(path),
                            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
                           for addr, path in preload],
               "dump_mem": [{"name": name, "addr": f"{addr:#x}", "size": size}
                            for name, addr, size in dumps]}
    summary["icount"] = icount
    if snap_drive:
        summary["snapshot_drive"] = {"path": str(snap_drive), "load_tag": load_tag,
                                     "start": f"snapshot:{load_tag}" if load_tag else "cold"}
    if pc_gates:
        summary["pc_gates"] = {"plugin": str(pc_gates[0]), "plugin_sha256": plugin_sha,
                               "gates_file": str(pc_gates[1]), "gates_source": str(gates_src),
                               "gates_source_sha256": rcr.sha256_file(Path(gates_src)),
                               "gates": parse_pc_gates(rundir / "pc_gates.log")}
    if loop_watch:
        summary["loop_watch"] = rcr.loop_watch_summary(loop_watch[0], loop_watch[1], rundir / "loop_watch.log")
    if runctl_mode:
        summary["mode"] = "runctl"
        summary["verdict_reason"] = outcome.reason
        summary["returncode"] = proc.returncode
        summary["wall_seconds"] = outcome.wall_seconds
        summary["runctl_config"] = {"budget_s": args.budget, "idle_s": args.idle,
                                    "idle_max_insns": args.idle_max_insns, "until": until,
                                    "fault_on": fault_on, "guard_wall_s": guard,
                                    "ended_by": outcome.ended_by, "qmp_error": outcome.qmp_error,
                                    "qmp_socket": qmp_path, "runctl_out": str(jsonl),
                                    "qmp_owner": "harness" if getattr(args, "qmp_external", False)
                                    else "runner"}
        summary = verdicts.summary_v2(summary, outcome.verdict, outcome.runctl)
    else:
        summary["mode"] = "legacy"
    (rundir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    # QEMU is gone and summary.json/verdict are final: only now compress the large logs.
    return log_store.finish_run(rundir, summary, getattr(args, "no_compress_logs", False))


class _HmpSampleAction(argparse.BooleanOptionalAction):
    """--hmp-sample/--no-hmp-sample, remembering that the flag was given."""

    def __call__(self, parser, namespace, values, option_string=None):
        super().__call__(parser, namespace, values, option_string)
        namespace.hmp_sample_set = True


def resolve_legacy(args: argparse.Namespace, ap: argparse.ArgumentParser) -> bool:
    """Mode selection: runctl by default, ``--legacy`` for v1 (same rules as a6700_run)."""
    from tools.research import probe_fence  # Rec 4: the probe plugin only in probe-* run directories
    qargs = getattr(args, "qemu_arg", None)
    if isinstance(qargs, (list, tuple)) and probe_fence.argv_is_probe(qargs) \
            and not probe_fence.is_probe_name(Path(str(args.rundir)).resolve().as_posix()):
        ap.error("FENCE: the probe_poke plugin is loaded only in a probe run directory "
                 "(name probe-* or *-probe-*; use a6700_gate_run --probe-poke)")
    if args.legacy and args.runctl:
        ap.error("--legacy and --runctl exclude each other")
    external = getattr(args, "qmp_external", False) is True
    if external:
        # P3: the link harness owns QMP (and the lockstep quantum); runctl mode with
        # --qmp/--cp-link/--timebase-quantum-ns allowed.
        if args.legacy:
            ap.error("--qmp-external is a runctl mode option; it excludes --legacy")
        if not args.qmp:
            ap.error("--qmp-external needs --qmp SOCKET (the socket the harness connects to)")
        args.runctl = True
    implied = bool(args.qmp or args.cp_link or args.timebase_quantum_ns or args.dump_klog)
    legacy = args.legacy or (implied and not args.runctl)
    if not legacy:
        if args.stall_after is not None:
            ap.error("--stall-after is a host-time gate: use --legacy (verdict legacy-stall), or "
                     "--idle/--budget in runctl mode")
        if getattr(args, "hmp_sample_set", False) and args.hmp_sample:
            ap.error("--hmp-sample is an observer: use --legacy")
        if args.dump_klog:
            ap.error("--dump-klog needs HMP: use --legacy")
        if args.timebase_quantum_ns and not external:
            ap.error("--timebase-quantum-ns is harness-driven lockstep: use --qmp-external (harness "
                     "owns QMP) or --legacy")
    if getattr(args, "load_snapshot", None):
        if not external:
            ap.error("--load-snapshot starts paused (-S): it needs --qmp-external (the harness conts)")
        if not getattr(args, "snapshot_drive", None):
            ap.error("--load-snapshot needs --snapshot-drive QCOW2 (the file holding the CP state)")
    if getattr(args, "cp_link_snap", False) and not args.cp_link:
        ap.error("--cp-link-snap needs --cp-link")
    elif not args.legacy:
        print("a6700_cp_run: --qmp/--cp-link/--timebase/--dump-klog given: v1 (legacy) monitor; "
              "pass --runctl to force the run controller", file=sys.stderr)
    return legacy


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("rundir")
    ap.add_argument("--image", default=str(DEFAULT_IMAGE))
    ap.add_argument("--mmio-stop", choices=("on", "off"), default="on")
    ap.add_argument("--tomco", default=str(DEFAULT_TOMCO), help="tomco.txt path or none")
    ap.add_argument("--backup", default=str(DEFAULT_BACKUP), help="Backup.bin path or none")
    ap.add_argument("--cores", type=int, choices=range(1, 5), default=4)
    ap.add_argument("--dump-klog", action="store_true")
    ap.add_argument("--dump-mem", action="append", default=[], metavar="ADDR:SIZE:NAME",
                    help="extra HMP pmemsave window (repeatable; needs --dump-klog)")
    ap.add_argument("--loader", action="store_true",
                    help="map the CP loader windows 0xFE000000/0xFE800000 (5 MiB each)")
    ap.add_argument("--loader-exec", action="store_true",
                    help="AArch64 loader stage: cp-loader=on,cp-loader-exec=on, cortex-a53 "
                         "cores reset at 0xFE049000 (--cores 1..4; the loader releases "
                         "cores 2..4 itself)")
    ap.add_argument("--pcie-ep-respond", action="store_true",
                    help="declare the AP handshake stand-in: PA 0x00107F00 answers JUMP "
                         "while it holds STBY (passes cp-pcie-ep=respond; needs --loader-exec)")
    ap.add_argument("--cp-timer-irq", action="store_true",
                    help="pass cp-timer-irq=on: PBL timer channels 0..3 raise their "
                         "compare-match IRQ on GIC INTIDs 413..416 instead of plain "
                         "storage with no compare event (default off)")
    ap.add_argument("--cp-dma-window", action="store_true",
                    help="pass cp-dma-window=on: map the two PL330/DMA330 controller "
                         "pages 0xF1056000/0xF1057000 as plain storage, reset 0 = idle, "
                         "no command execution and no completion IRQ (default off)")
    ap.add_argument("--cp-aif-window", action="store_true",
                    help="pass cp-aif-window=on: map the AIF/AIC port register page "
                         "0xF3411000 (4 KiB, port rows 6/16/30/32) as plain storage, "
                         "reset 0, no status bit, clock gate or transfer; the other "
                         "port pages stay unmapped (default off)")
    ap.add_argument("--cp-aif-window2", action="store_true",
                    help="pass cp-aif-window2=on: map the AIF/AIC port register page "
                         "0xF3511000 (4 KiB, port rows 7/17/31/33, the CAM1 copy of "
                         "the 0xF3411000 page) as plain storage, reset 0, no status "
                         "bit, clock gate or transfer; independent from "
                         "--cp-aif-window, the other port pages stay unmapped "
                         "(default off)")
    ap.add_argument("--cp-aif-family", type=int, choices=range(0, 10), default=0,
                    metavar="N",
                    help="pass cp-aif-family=N: map the first N (0..9) pages of the "
                         "measured remaining AIF/AIC port order 0xF3C11000, "
                         "0xF3822000, 0xF3922000, 0xF3C22000, 0xF3832000, "
                         "0xF3932000, 0xF3C32000, 0xF3580000, 0xF3582000 as plain "
                         "4 KiB storage, reset 0; only the pages up to N exist and "
                         "page N+1 stays fail-closed (E9237 §8.2, E9245; default 0)")
    ap.add_argument("--cp-f348-window", action="store_true",
                    help="pass cp-f348-window=on: map exactly the four measured "
                         "4 KiB sub-pages of the CamCore IIF/SGC group 0xF3480000, "
                         "0xF3481000, 0xF3483000, 0xF3485000 (E9247 §7) as plain "
                         "storage, reset 0, one page at a time; 0xF3482000, "
                         "0xF3484000 and everything above 0xF3485FFF stay "
                         "unmapped and fail-closed (default off)")
    ap.add_argument("--cp-zpd-window", action="store_true",
                    help="pass cp-zpd-window=on: map exactly the one measured "
                         "ZPD CamCore 4 KiB page 0xF5800000 (E9260) as plain "
                         "storage, reset 0; the +0x904 status/ack word reads 0 "
                         "and discards writes, and 0xF5801000, 0xF5807000, "
                         "0xF5808000..0xF580FFFF stay unmapped and fail-closed "
                         "(default off)")
    ap.add_argument("--cp-camtdl-window", action="store_true",
                    help="pass cp-camtdl-window=on: map exactly the one "
                         "measured 4 KiB CamTdl control page 0xF3400000 "
                         "(E9262) as plain storage, reset 0, writes read "
                         "back, no exception word and no side effect; "
                         "0xF3401000, 0xF3402000 and 0xF3403000..0xF340FFFF "
                         "stay unmapped and fail-closed (default off)")
    ap.add_argument("--cp-tdlaif-ports", type=int, default=0, metavar="N",
                    help="pass cp-tdlaif-ports=N for N in 0..3: map the first N "
                         "pages of the measured TDL group AIF order "
                         "0xF3A2E000, 0xF3A2F000, 0xF3A58000 (E9264, E9277) "
                         "as plain 4 KiB storage, reset 0, writes read back, "
                         "no exception word and no side effect; when "
                         "--cp-camtdl-ports covers the same group, the AIF "
                         "and AIC pages are one storage behind two views "
                         "(E9272 [I], E9277 section 5) (default 0)")
    ap.add_argument("--cp-camtdl-ports", type=int, default=0, metavar="N",
                    help="pass cp-camtdl-ports=N for N in 0..5: map the first N "
                         "pages of the measured AIC port family order "
                         "0xF382E000, 0xF382F000, 0xF3858000, 0xF40A0000, "
                         "0xF3C80000 (E9268) as plain 4 KiB storage, reset 0, "
                         "writes read back, no exception word and no side "
                         "effect; the hardware-set status bits stay out, and "
                         "a page whose AIF group is also covered by "
                         "--cp-tdlaif-ports is that one storage's alias "
                         "(E9272 [I], E9277 section 5) (default 0)")
    ap.add_argument("--cp-rdcl0-groups", type=int, default=0, metavar="N",
                    help="pass cp-rdcl0-groups=N for N in 0..2: map the first N "
                         "RdcL0 groups 0xF3410000 (CAM0) and 0xF3510000 (CAM1) "
                         "as two 4 KiB plain-storage pages each, B and B+0x2000 "
                         "(E9291); B+0x1000 is never mapped here (default 0)")
    ap.add_argument("--cp-backup-overlay", metavar="PATH",
                    help="use this derived Backup instead of --backup (E9297 option A, E9300: "
                         "stock item 0xFA/0x6C sentinel replaced by 0x5_00000000); needs "
                         "--cp-backup-overlay-sha256 and must not be combined with --backup; "
                         "the stock file is never written (default off)")
    ap.add_argument("--cp-backup-overlay-sha256", metavar="HEX64",
                    help="pinned sha256 of the --cp-backup-overlay file; a mismatch refuses "
                         "the run before any output directory is created")
    ap.add_argument("--cp-dmac-model", action="store_true",
                    help="pass cp-dmac-model=on: replace the plain-storage "
                         "0xF6780000 window with the E9239 CP-side PCIe DMAC "
                         "contract (C1-C16, synchronous list executor, peer "
                         "shadow separate from guest DRAM, INTID 403 "
                         "completions, fail-closed unmodelled words); default "
                         "off keeps the plain-storage path")
    ap.add_argument("--max-wall", "--timeout", dest="timeout", type=float, default=20,
                    action=_MaxWallAction, metavar="SECONDS",
                    help="host guard in wall seconds (verdict `guard`, exit 40, never a guest "
                         f"result). Default: runctl mode {rcr.RUNCTL_GUARD_CP_S:g}, --legacy 20 "
                         "(the v1 hard cap); --timeout is the old name")
    ap.add_argument("--legacy", action="store_true",
                    help="v1 host-time monitor (cp-uart.log tail, --stall-after, HMP stalled "
                         "sampler, wall cap, exit code 0) instead of the run controller; implied "
                         "by --qmp, --cp-link, --timebase-quantum-ns and --dump-klog")
    ap.add_argument("--runctl", action="store_true",
                    help="force runctl mode even with --qmp/--cp-link (the runner then owns the "
                         "QMP socket)")
    ap.add_argument("--qmp-external", action="store_true",
                    help="P3 runctl mode where the link harness owns QMP (needs --qmp; also allows "
                         "--timebase-quantum-ns): the runner only launches QEMU, waits for the exit and "
                         "reads the verdict from runctl.jsonl; implies --runctl")
    ap.add_argument("--budget", type=float, default=None, metavar="GUEST_S",
                    help="runctl: guest-time budget since machine start (verdict `budget`, exit 11)")
    ap.add_argument("--idle", type=float, default=None, metavar="GUEST_S",
                    help="runctl: idle window in guest seconds (verdict `idle`, exit 10; machine "
                         "default 5, 0 = off)")
    ap.add_argument("--idle-max-insns", type=int, default=None, metavar="N",
                    help="runctl: idle needs fewer than N guest instructions per window (machine "
                         "default 50000000, 0 = off; tuning value)")
    ap.add_argument("--until", action="append", default=[], metavar="EVENT[,EVENT]",
                    help="runctl: target events that end the run as `reached` (exit 0): gate names "
                         "of --gates (gets stop=target), uart-stop, ...; repeatable")
    ap.add_argument("--fault-on", action="append", default=[], metavar="GATE[,GATE]",
                    help="runctl: gate names of --gates that end the run as `fault` (exit 20; "
                         "gets stop=fault)")
    ap.add_argument("--loop-watch", dest="loop_watch", nargs="?", const="", default=None, metavar="SPEC",
                    help="opt-in spin detector plugin (loop_watch.c, E9501): comma separated key=value "
                         "(w=50M,k=8,cover=80,allow=PC:PC,max=16,action=report|stop,stop_after=1,mem=N; "
                         "empty = defaults); <rundir>/loop_watch.log and a `loop_watch` block in "
                         "summary.json; off by default")
    ap.add_argument("--loop-watch-plugin", dest="loop_watch_plugin", metavar="PATH", type=Path, default=None,
                    help="plugin library for --loop-watch (default: plugins/<build-id>/ next to QBIN)")
    ap.add_argument("--gates", "--pc-gates", dest="pc_gates", metavar="FILE", type=Path,
                    help="PC-gate plugin (pc_gate_trace.c syntax; CP code is AArch32, use abs "
                         "gates, e.g. `cp_fault_store abs 44c536 stop=fault`): <rundir>/pc_gates.log "
                         "and a `pc_gates` block with the plugin SHA-256 in summary.json; off by default")
    ap.add_argument("--pc-gate-plugin", metavar="PATH", type=Path, default=None,
                    help="plugin library for --gates (default: plugins/<build-id>/ next to QBIN's "
                         "build, see build_qemu.sh)")
    ap.add_argument("--no-icount", action="store_true",
                    help="runctl: do not add the default -icount shift=1,sleep=off (CP clock then "
                         "follows host time; idle/budget are then host-dependent)")
    ap.add_argument("--stop-on-uart", type=_regex, metavar="REGEX",
                    help="success marker: a matching cp-uart.log line ends the run")
    ap.add_argument("--fail-on-uart", type=_regex, action="append", default=[], metavar="REGEX",
                    help="fail marker, repeatable: a matching cp-uart.log line ends the run")
    ap.add_argument("--stall-after", type=float, default=None, metavar="SECONDS",
                    help="end the run when no new cp-uart.log bytes arrive for SECONDS "
                         "(off by default). cp-uart.log has been empty in every receipt, so "
                         "this is a wall gate, not a guest-stall claim")
    ap.add_argument("--cp-ospi-model", action="store_true",
                    help="pass cp-ospi-model=on: model the CONFIG word at 0xF1054000 "
                         "(bit 31 idle reads 1, other offsets fail-closed); default off")
    ap.add_argument("--cp-link-bell-out", action="store_true",
                    help="M5c: pass cp-link-bell-out=on (needs --cp-link): every CP P18.3/P18.2 "
                         "doorbell latch level change sends one BELL frame to the AP; default off")
    ap.add_argument("--cp-link-peer-pull", action="store_true",
                    help="M6a (E9422 section 4): pass cp-link-peer-pull=on (needs --cp-link and "
                         "--dmac-model): a bank-B list whose source equals an AP request slot "
                         "the AP wrote into the CP ring is served by a READ_REQ in space "
                         "AP_DRAM; done bit and INTID 403 wait for the READ_RESP; default off")
    ap.add_argument("--cp-link-snap", action="store_true",
                    help="E9413: pass cp-link-snap=on (needs --cp-link): the link endpoint is in "
                         "vmstate and a save is allowed only while the link is quiescent (the link "
                         "harness owns pair snapshots); default off (cp-link blocks snapshots)")
    ap.add_argument("--snapshot-drive", metavar="QCOW2", default=None,
                    help="E9413: add -drive if=none,id=cpsnap,format=qcow2,file=QCOW2, the store for "
                         "the CP's savevm state (the CP has no disk of its own).  Created empty "
                         "(qemu-img create, 1 MiB) unless --load-snapshot is given; an existing file "
                         "without --load-snapshot is refused (no reuse)")
    ap.add_argument("--load-snapshot", metavar="TAG", default=None,
                    help="E9413: start with -loadvm TAG -S from --snapshot-drive; needs --qmp-external "
                         "(the link harness verifies the pair manifest and sends cont)")
    ap.add_argument("--cp-pc-sample", action="store_true",
                    help="E9358 log only: pass cp-pc-sample=on (PC, LR, SP and 16 bytes at PC "
                         "per CPU every 0.5 s guest time); default off")
    ap.add_argument("--cp-pc-sample-window", default="", metavar="START:END",
                    help="E9369 log only: guest ns window sampled every 1 ms (needs --cp-pc-sample)")
    ap.add_argument("--cp-pc-sample-probe", default="", metavar="A;B;...",
                    help="E9364 log only: semicolon list of guest addresses printed at each "
                         "--cp-pc-sample tick (needs --cp-pc-sample); default none")
    ap.add_argument("--qemu-arg", action="append", default=[], metavar="ARG",
                    help="E9362: raw extra QEMU command-line argument (repeatable); log-only use, "
                         "e.g. --qemu-arg=-trace --qemu-arg=gic_*; default none")
    ap.add_argument("--cp-dram-window", action="store_true",
                    help="E9358 opt-in: pass cp-dram-window=on (back PA [0x10000000, 0x80000000) "
                         "as RAM, window table row 1); default off")
    ap.add_argument("--rr-slice-ns", type=int, default=0, metavar="NS",
                    help="E9432: pass cp-rr-slice-ns=NS, a no-op virtual timer grid that bounds "
                         "-icount round-robin slices so cores 1..3 start with core 0 (loader pen "
                         "release); 0 = off (default); the lockstep co-sim quantum is 1000000")
    ap.add_argument("--cp-dma330", action="store_true",
                    help="E9428: pass cp-dma330=on (QEMU pl330 pair with the image's INTIDs; "
                         "replaces cp-dma-window); default off")
    ap.add_argument("--adam-stub", action="store_true",
                    help="E9428: pass adam-stub=on (E9423 section 5 contract; needs "
                         "--cp-ospi-flash and --cp-dma330); default off")
    ap.add_argument("--adam-stub-status", metavar="PATH", default=None,
                    help="E9428: declared [A] status script (lines 'boot polls value'); "
                         "validated before QEMU starts")
    ap.add_argument("--cp-ospi-flash", type=Path, metavar="IMAGE", default=None,
                    help="E9356: pass cp-ospi-flash=on with the constructed NOR image "
                         "(implies --cp-ospi-model): STIG RDSR, PHY-ready; default off")
    ap.add_argument("--log-level", choices=("full", "summary"), default="",
                    help="pass log-level=...: summary (the model default) writes the first 64 "
                         "MMIO-TRACE lines per (op, addr, pc) and a count summary at exit; full "
                         "writes every line. Not passed unless given (older binaries lack it)")
    ap.add_argument("--mmio-trace", action="store_true",
                    help="pass mmio-trace=on: log every catch-all access to stderr as an "
                         "MMIO-TRACE line (virtual clock ns, op, address, size, value, PC); "
                         "logging only, results are unchanged (default off)")
    ap.add_argument("--cp-link", metavar="SOCKET",
                    help="typed CP<->AP link peer: adds -chardev "
                         "socket,id=chl_2,path=SOCKET (server, wait=off) and "
                         "cp-link=chl_2; a stale socket at SOCKET is removed, "
                         "any other file is refused (default off)")
    ap.add_argument("--icount", nargs="?", const="shift=1,sleep=off", default=None,
                    metavar="SPEC",
                    help="M1: run the CP under -icount SPEC (bare flag: shift=1,sleep=off, the AP "
                         "spec); default off = CP clock follows host time")
    ap.add_argument("--qmp", metavar="SOCKET",
                    help="M1: add -qmp unix:SOCKET,server=on,wait=off (harness clock access)")
    ap.add_argument("--timebase-quantum-ns", type=int, default=0, metavar="NS",
                    help="M1 lockstep: pause the VM at every NS virtual ns until the harness "
                         "sends cont (needs --icount; default 0 = off)")
    ap.add_argument("--preload", action="append", default=[], metavar="ADDR=PATH",
                    help="load a file into guest RAM before reset (repeatable)")
    ap.add_argument("--trace-int", action="store_true", help="-d int,guest_errors,cpu_reset")
    ap.add_argument("--no-compress-logs", action="store_true",
                    help="keep large logs uncompressed (default: gzip logs >= 8 MiB after the run, "
                         "verified, SHA-256 in compressed.json; summary.json `compressed_logs`)")
    ap.add_argument("--hmp-sample", action=_HmpSampleAction, default=True,
                    help="legacy only: sample core PCs/LRs over HMP; 3 equal samples end the run "
                         "as stalled (an observer; never on in runctl mode)")
    ap.add_argument("--sample-interval", type=float, default=3)
    ap.add_argument("--dump-after", type=float, default=40)
    ap.add_argument("--rtc-base", metavar="ISO", default=None,
                    help=f"guest RTC base date, -rtc base=ISO,clock=vm (default A6700_RTC_BASE or "
                         f"{RTC_BASE_DEFAULT}, E9463)")
    args = ap.parse_args(argv)
    set_rtc_base(args.rtc_base)
    args.legacy = resolve_legacy(args, ap)
    install_term_handler()
    s = run(args)
    stop = s["stop"]
    if stop and "addr" in stop:
        what = f"stop {stop['kind']} addr={stop['addr']} size={stop['size']} pc={stop['pc']}"
    elif stop:
        what = f"stalled pcs={stop['pcs']}"
    else:
        what = "no UNMAPPED stop"
    print(f"{s['exit_status']}; verdict {s['verdict']}; {what}")
    if args.legacy:
        return 0  # v1 behaviour: the exit code never carried the verdict
    return (s.get("run_verdict") or {"exit_code": 0})["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
