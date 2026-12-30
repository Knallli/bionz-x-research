"""ILCE-6700 power-on: boot the simulator from ROM, the way the camera boots (plan B, B.3).

    venv/bin/python -m tools.research.a6700 power-on [--run-dir D] [--budget S] [--set {ap,cp,dw}:OPT=VAL]...

Python rather than Rust: the launcher is QMP and process orchestration over tools.research.a6700_timebase
and a6700_run; its parsers (vmdk descriptor, step records, loader log) are pure functions with unit tests.

Zero flags is the normal run. Every ROM-path value is passed explicitly on each machine's argv, so the
machine defaults stay unchanged. The inputs are the ``[boot] path = "rom"`` set of a6700_inputs.toml.
"""

from __future__ import annotations

import argparse
import datetime as dt
import functools
import json
import os
import platform
import re
import select
import shutil
import signal
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

from project_paths import PROJECT_ROOT, emulator_dir
from tools.research import a6700_boot_ckpt, a6700_inputs, a6700_keys, a6700_run, a6700_scene, a6700_webui_hook
from tools.research.a6700_timebase import CtlClient, QmpClient, QmpClosed, TimebaseError

SCHEMA = "a6700-power-on/1"
DEFAULT_BUDGET_S = 120
DEFAULT_MAX_WALL_S = 1800
#: Guard for one boundary: a machine that does not pause within this wall time is a stall.
STALL_S = 120.0
CONNECT_S = 60.0
#: Start and minimum quantum of the drift guard (see next_quantum_ns). Owner decision 2026-12-14: no fixed
#: 1 ms lockstep; the quantum grows while the chips are quiet and returns to this value when they talk.
QUANTUM_NS = 1_000_000
#: The longest quiet epoch (run cd-board: 64 ms made a CP line late, stop "link-line-late").
Q_MAX_NS = 20_000_000
#: Plan P.2.3: the quantum after an SPI0 frame epoch, one 16-bit word at the 16 MHz SCK (E6700006 Init SPI).
Q_SPI_NS = 1_000
#: Plan U.2.2: the quantum while SIO traffic runs, fixed (no doubling). Equals the emulator's A6700_SIO_CUT_NS
#: (hw/misc/a6700-sio.h): one epoch then holds one frame and a boundary falls between two frames.
Q_SIO_NS = 250_000
#: Plan AR: Darwin's stop at a CP frame lies this much after the CP's (a6700-sio.h A6700_SIO_SETTLE_NS).
SIO_SETTLE_NS = 64
#: A CP cut armed inside an open parallel-time round (emulators patch 0021, PT_ROUND_NS) stops the CP at the round's
#: end, at most this much after stamp + T. Darwin then stops behind the CP, which is causal: its lines carry stamps.
CP_CUT_LATE_NS = 10_000
#: While the CP's link is live (a CP frame within CP_LINK_RECENT_NS) no epoch is longer than this: the CP applies Darwin's
#: P09 line only when it resumes at a boundary, and its handshake runs at every camera V (16.7 ms). With the line up to
#: 19 ms late (one boundary 5 ms after a frame, often already past) the CP ran into Darwin's next slave reset, read a
#: frame of 0xFF and posted it as a Darwin error.
Q_CP_LINK_NS = 500_000
CP_LINK_RECENT_NS = 50_000_000
#: The emulator's limit for a line that follows a CP frame (SIO_LINE_TICK_NS, hw/misc/a6700-sio.c): applied later than one
#: tick after the frame's end it is the stop "link-line-late".  A line is applied when the CP resumes, and Darwin stamps it
#: only after the CP has run the epoch, so with no newer CP frame a boundary has to fall just before that limit.
CP_LINE_TICK_NS = 33_333_333
CP_LINE_MARGIN_NS = 10_000
#: Plan U.2.2: SIO traffic within this much guest time (the AP's clock) keeps the SIO quantum.
SIO_RECENT_NS = 5_000_000
#: Plan P.2.1: host-time limit of one boundary's apply loop (stop reason "link-drain-timeout") and the host pause
#: between two counter reads while a frame is still on its way to the peer's socket.
DRAIN_HOST_S = 10.0
DRAIN_POLL_S = 0.001
#: A frame on its way arrives within some tens of microseconds, the sleep costs a millisecond and more: read again at
#: once for this long before sleeping.
SPIN_S = 0.002
#: The two SPI0 ends (AP and CP). Darwin carries no SPI0 end (plan P.1.7), so the drain reads only these two.
SPI0_ENDS = ("ap", "cp")
#: Start order: Darwin (SIO chardev server), CP (SPI0 chardev server), then the AP (chardev clients).
MACHINES = ("dw", "cp", "ap")
#: The lockstep barrier covers all three machines (J.3). The AP's SIO master answers only when Darwin has
#: answered (hw/misc/a6700-sio.c), so Darwin must sit at the same boundaries as AP and CP. Driven only by this
#: QMP path: the direct two-machine barrier (timebase-barrier) stays unset on all three.
LOCKSTEP = ("dw", "cp", "ap")
#: Frame counters that drive the drift guard, per member, from each boundary sample (a6700-timebase.h).
FRAME_KINDS = ("spi0", "sio")
ZERO_COUNTS = {kind: {"tx": 0, "rx": 0} for kind in FRAME_KINDS}
MACHINE_TYPE = {"dw": "sony-a6700-darwin", "cp": "sony-a6700-cp", "ap": "sony-a6700"}
ICOUNT = {"dw": "shift=5,sleep=off", "cp": "shift=1,sleep=off", "ap": "shift=1,sleep=off"}


def within_stop_grain(vclocks: dict[str, int]) -> bool:
    """True when every member stopped at the same boundary up to its icount grain.

    Under -icount shift=s a machine stops 0..(2**s - 1) ns after the boundary (one instruction is 2**s ns;
    F-161, a6700_timebase.boundary_error); Darwin (shift=5) overshoots by up to 31 ns, AP/CP (shift=1) by 1 ns.
    """
    low = min(vclocks.values())
    for name, ns in vclocks.items():
        shift = int(ICOUNT[name].split("shift=")[1].split(",")[0])
        if ns - low >= (1 << shift):
            return False
    return True


def running_members(gate_reached: bool) -> tuple[str, ...]:
    """K.2 phase 1 (before the gate) runs and waits for Darwin only; phase 2 runs and waits for all three."""
    return LOCKSTEP if gate_reached else ("dw",)


def gate_decision(sample: dict | None, vclock_ns: int) -> str | None:
    """K.2 phase 1 verdict at one Darwin boundary: None keeps going; "seton" when power_gate.seton is set;
    "unavailable" when the boundary JSON has no power_gate (a binary before K.2: stop at once, no wait);
    "timeout" when Darwin reaches PRE_MAX_NS without Seton."""
    gate = sample.get("power_gate") if isinstance(sample, dict) else None
    if not isinstance(gate, dict) or not isinstance(gate.get("seton"), bool):
        return "unavailable"
    if gate["seton"]:
        return "seton"
    if vclock_ns >= PRE_MAX_NS:
        return "timeout"
    return None


@functools.lru_cache(maxsize=16)
def parsed(boundary_text: str) -> dict:
    """The timebase-boundary sample as a dict; several checks read each sample, none changes it."""
    return json.loads(boundary_text)


def supply_cut(boundary_text: str) -> bool:
    """True when Darwin has switched the camera's supply off (power_gate.supply_cut of its boundary JSON)."""
    try:
        return parsed(boundary_text)["power_gate"].get("supply_cut") is True
    except (ValueError, KeyError, TypeError, AttributeError):
        return False


def gate_window_ns(darwin_epochs: int) -> list[int]:
    """Boundary sampling cannot see the exact change, so the window is [T_d - Q_PRE, T_d] with T_d the nominal
    Darwin time E_d * Q_PRE (not the observed vclock, which overshoots by 0..31 ns at shift=5)."""
    t_d = darwin_epochs * QUANTUM_NS
    return [t_d - QUANTUM_NS, t_d]


def power_on_offsets(raw_epochs: dict[str, int], raw_vclocks: dict[str, int], gate: dict) -> tuple[dict, dict]:
    """K.2 phase 2 frame: Darwin counts epochs and time from the gate (E_d, T_d); AP and CP count from their own
    start, which is the gate time. Returns (epochs, vclocks) in that frame for the drift guard."""
    base_epoch = {"dw": gate["darwin_epochs_phase1"], "ap": 0, "cp": 0}
    base_ns = {"dw": gate["darwin_ns_at_ap_power_on"], "ap": 0, "cp": 0}
    return ({n: raw_epochs[n] - base_epoch[n] for n in raw_epochs},
            {n: raw_vclocks[n] - base_ns[n] for n in raw_vclocks})


RTC ="base=2026-01-01T00:00:00,clock=vm"
ESRAM_BASE = 0xFE000000
ESRAM_SIZE = 0x1000000
#: Common step-record table at 0xFE069428 in eSRAM (E6700004, E6700006).
STEP_TABLE_OFF = 0xFE069428 - ESRAM_BASE
STEP_REC = 32
STEP_MAX = 64
#: AP loader log ring [A] (E6700004): VA 0xFE20C000 in eSRAM, cut from the eSRAM dump (ap-esram-end.bin).
LOG_WINDOW = (0xFE20C000, 0x8000)
#: Ring header words recorded in summary.json loader{} (a suppressed ring shows [+8] = 1).
RING_HEADER_BYTES = 0x28
DW_SRAM = (0x20000000, 0x4000)
#: The camera kernel's klog ring in AP DRAM (plan M, [O] m2-dram): "klog" at +0, u32 LE text length at +4 [I],
#: the printk text from +0xC. Read at the stop (ap-klog.bin); the DRAM dump is QMP pmemsave in the emulator only.
KLOG_RING = 0x400040000
KLOG_SIZE = 0x20000
KLOG_HEADER_BYTES = 0xC
KLOG_TAIL_LINES = 20
KLOG_TS_RE = re.compile(r"^\[\s*(\d+\.\d+)\]")
#: K.2 power-on order (owner decision 2026-12-14): Darwin runs alone at QUANTUM_NS until its firmware power state
#: reports Seton (power_gate.seton, [A] stands in for the unknown supply enable); AP and CP then start at Darwin's
#: nominal gate boundary. PRE_MAX_NS bounds phase 1 in Darwin guest time.
POWER_ORDER = "darwin->ap+cp"
PRE_MAX_NS = 10_000_000_000
SOCK_PATH_MAX = 104
RUN_PATH_MAX = 100
RUNS_REL = Path("artifacts") / "a6700-runs"
BUILD_ROOT_REL = Path("artifacts") / "toolchains" / "qemu-a6700-build"
SET_RE = re.compile(r"^(ap|cp|dw):([a-z][a-z0-9-]*)=([^,=\s]+)$")
CODE_RE = re.compile(r"(?<![0-9A-Za-z])-\d{3,4}\b")
EPILOG = (
    "A6700_QBIN=<path> (developer-only): run that QEMU binary instead of the build.json lookup. "
    "No build record is written for it, the summary marks the run as a dev-override, and an uncommitted "
    "emulators tree is allowed. Never use it for a record. "
    "A6700_INPUT_OVERRIDE=role=manifest_key[,...] (developer-only, interim): replace a ROM-boot input, e.g. "
    "emmc_user=emmc_user_xts; the start line and summary.json record it with the input's label."
)


class PowerOnError(RuntimeError):
    """A refusal before anything starts (exit 2)."""


class MachineExit(RuntimeError):
    """A machine process ended before its next boundary."""


# ---- pure helpers (unit-tested) --------------------------------------------------------------------

def vmdk_descriptor(extents: list[tuple[str, int]]) -> str:
    """A monolithicFlat descriptor: one RW FLAT extent per (absolute file path, sector count)."""
    lines = ["# Disk DescriptorFile", "version=1", "CID=ffffffff", "parentCID=ffffffff",
             'createType="monolithicFlat"', "", "# Extent description"]
    for path, sectors in extents:
        if sectors <= 0 or '"' in path:
            raise PowerOnError(f"vmdk extent {path!r} with {sectors} sectors cannot be described")
        lines.append(f'RW {sectors} FLAT "{path}" 0')
    lines += ["", "# The Disk Data Base", "#DDB", ""]
    return "\n".join(lines)


def sectors_of(nbytes: int) -> int:
    """The byte count of a whole-sector input as a 512-byte sector count."""
    if nbytes % 512:
        raise PowerOnError(f"input of {nbytes} bytes is not a whole number of 512-byte sectors")
    return nbytes // 512


#: Plan C: the RPMB partition (512 KiB, zero file in the run dir) and the raw user area of the camera
#: (SEC_COUNT 3817472 = /sys/block/pnflasha/size, read-only input).
RPMB_BYTES = 524288
#: The sd trace events of an RPMB block access (hw/sd/trace-events), counted in the AP logs.
RPMB_EVENTS = ("sdcard_rpmb_read_block", "sdcard_rpmb_write_block")
USER_RAW_BYTES = 3817472 * 512
BOOT_PART_BYTES = 4194304


def check_emmc_composition(boot0: int, boot1: int, rpmb: int, user: int, default_user: bool) -> int:
    """The drive as QEMU composes it: boot0 | boot1 | rpmb | user. Every part is whole sectors; with the default
    raw user input the composed size must be 2 * 4194304 + 524288 + 3817472 * 512 bytes. Returns the total."""
    for part in (boot0, boot1, rpmb, user):
        sectors_of(part)
    total = boot0 + boot1 + rpmb + user
    if default_user and (user != USER_RAW_BYTES or total != 2 * BOOT_PART_BYTES + RPMB_BYTES + USER_RAW_BYTES):
        raise PowerOnError(f"eMMC composition {total} bytes (user {user}) is not the raw-dump layout "
                           f"2*{BOOT_PART_BYTES} + {RPMB_BYTES} + {USER_RAW_BYTES}")
    return total


def parse_input_overrides(text: str) -> dict[str, str]:
    """A6700_INPUT_OVERRIDE=role=manifest_key[,...] (developer-only): replace a ROM-boot input."""
    out: dict[str, str] = {}
    for item in filter(None, (part.strip() for part in text.split(","))):
        role, sep, key = item.partition("=")
        if not sep or not role or not key:
            raise PowerOnError(f"A6700_INPUT_OVERRIDE item {item!r}: expected role=manifest_key")
        out[role] = key
    return out


def start_line(c12: str, build_id: str, inputs: list[dict], run: Path,
               overrides: dict[str, str] | None = None) -> str:
    """The one-line start record; the input labels come from the manifest, not from code."""
    labels = " ".join(item["label"] for item in inputs)
    note = "".join(f" input-override={role}={key}" for role, key in (overrides or {}).items())
    return f"a6700 power-on: boot=rom emulators={c12} build={build_id} inputs {labels}{note} run={run}"


def rom_props(paths: dict[str, str]) -> dict[str, dict[str, str]]:
    """Every ROM-path option per machine, explicit on the argv (no machine default is changed).

    Every member carries the timebase quantum: the three form the barrier (LOCKSTEP, J.3)."""
    tb = {"timebase-quantum-ns": str(QUANTUM_NS)}
    # ap-bootmode (plan O): the power-on value of AP SCU +0xF10. Bits 0-5, 7, 8 come from the live post-boot read
    # 0x171 (E6700012). Bit 6 is cleared [A]: the CP sits in its ROM monitor at loader time, and the only reader of
    # bit 6 in any image checked (loader DOWNLOAD gate 0xFE062068, `snd bin BootRom`) needs 0; the live 1 was read
    # with the CP running its firmware. Not modelled: bit 6 rising when the CP leaves the monitor (no later reader).
    return {
        "dw": {"darwin-image": paths["darwin_fw"], "darwin-link": "dw", "darwin-link-cp": "dwcp", **tb},
        "cp": {"cp-bootrom": paths["cp_bootrom"], "cp-loader": "on", "cp-loader-exec": "on",
               "cp-scu-straps": "on", "cp-bootmode": "0x4", "cp-spi0-slave": "on",
               "cp-spi0-link": "spi0", "cp-sio-link-chardev": "dwcp", **tb},
        "ap": {"ap-bootrom": paths["ap_bootrom"], "ap-rom-boot": "on", "ap-bootmode": "0x131",
               "emmc-boot-op": "on", "spacc-id": "on", "spacc-engine": "on", "crypt-emmc-xts": "on",
               "emmc-boot-size": "0x400000", "emmc-rpmb-size": "0x80000", "emmc-live-regs": "on",
               "spi0-link": "spi0", "spi0-req": "17.8",
               "spi0-ack": "18.1", "darwin-link": "dw", **tb},
    }


#: Darwin input level that tells the CP "card in the SD slot" (RM2): P3E low = present [I], high = empty (the
#: sony-a6700-darwin default). Set together with the card image, which only the AP side attaches.
SD_CARD_DARWIN_PIN = "P3E:0"
SD_OVERLAY_NAME = "sd.qcow2"


def sd_card_setup(image: str | None, run: Path, props: dict[str, dict[str, str]]) -> dict | None:
    """--sd-card IMAGE: the record of the raw image and its qcow2 overlay in the run directory (the image is never written, as
    in a6700_run / a6700_gate_run) and the Darwin card-present pin. Returns the summary record, None without the option."""
    if not image:
        return None
    path = Path(image).expanduser()
    if not path.is_file():
        raise PowerOnError(f"--sd-card: image not found: {image}")
    path = path.resolve()
    overlay = run / SD_OVERLAY_NAME
    if "," in str(overlay):
        raise PowerOnError(f"a comma in the run path would split the -drive option: {overlay}")
    props["dw"]["darwin-pins"] = SD_CARD_DARWIN_PIN
    return {"image": str(path), "overlay": str(overlay), "darwin_pin": SD_CARD_DARWIN_PIN}


def machine_argv(binary: str, name: str, run: Path, props: dict[str, str],
                 window_trace: str | None = None, sd_card: bool = False) -> list[str]:
    """The QEMU argv of one machine. Chardev servers use server=on,wait=off; the AP connects as client.
    window_trace is the -plugin value of the log-only window_trace plugin (None: no plugin, argv unchanged).
    sd_card: the AP also attaches the run's card overlay as IF_SD index 1 (the eMMC is index 0)."""
    for key, value in props.items():
        if "," in value or "=" in value:
            raise PowerOnError(f"{name}: option {key}={value!r} cannot be passed on the -M line")
    machine = ",".join([MACHINE_TYPE[name]] + [f"{k}={v}" for k, v in props.items()])
    if name == "dw":
        chardev = ["-chardev", f"socket,id=dw,path={run}/dw.sock,server=on,wait=off"]
        if "darwin-link-cp" in props:      # plan AR: the CP's second link, Darwin is the server again
            chardev += ["-chardev", f"socket,id=dwcp,path={run}/dwcp.sock,server=on,wait=off"]
        extra = ["-nodefaults"]
    elif name == "cp":
        chardev = ["-chardev", f"socket,id=spi0,path={run}/spi0.sock,server=on,wait=off"]
        if "cp-sio-link-chardev" in props:
            chardev += ["-chardev", f"socket,id=dwcp,path={run}/dwcp.sock"]
        extra = ["-chardev", f"file,id=ser0,path={run}/cp-uart0.log,append=on", "-serial", "chardev:ser0"]
    else:
        chardev = ["-chardev", f"socket,id=dw,path={run}/dw.sock",
                   "-chardev", f"socket,id=spi0,path={run}/spi0.sock"]
        if "ap-keys-live" in props:       # plan AT: the launcher is the client of the AP's key chardev
            chardev += ["-chardev", f"socket,id={props['ap-keys-live']},path={run}/{a6700_keys.AP_SOCK},server=on,wait=off"]
        extra = ["-drive", f"if=sd,format=qcow2,file={run}/emmc.qcow2",
                 "-chardev", f"file,id=ser0,path={run}/ap-uart0.log,append=on", "-serial", "chardev:ser0",
                 "-d", "unimp,guest_errors", "-D", f"{run}/ap-unimp.log",
                 "-trace", "sdcard_rpmb_*"]  # plan C: any guest RPMB access is an open finding (ap.log)
        if sd_card:
            extra += ["-drive", f"if=sd,index=1,format=qcow2,file={run}/{SD_OVERLAY_NAME}"]
    argv = [binary, "-M", machine, "-S", "-display", "none", "-no-reboot",
            "-qmp", f"unix:{run}/qmp-{name}.sock,server=on,wait=off"]
    argv += chardev + extra + ["-icount", ICOUNT[name]]
    if name != "dw":
        argv += ["-rtc", RTC]
    if window_trace is not None:
        argv += ["-plugin", window_trace]
    return argv


#: The log-only window_trace plugin file names (Linux, macOS); a6700_trace builds the same names.
WINDOW_TRACE_LIBS = ("libwindow_trace.so", "libwindow_trace.dylib")


def window_trace_specs(args: argparse.Namespace) -> dict[str, str]:
    """Plugin ARGS per traced machine. --window-trace-{ap,cp,dw} replaces --window-trace for that machine only."""
    specs: dict[str, str] = {}
    for name in MACHINES:
        own = getattr(args, f"window_trace_{name}")
        chosen = own if own is not None else args.window_trace
        if chosen is not None:
            specs[name] = chosen
    return specs


def window_starts_early(specs: dict[str, str]) -> bool:
    """A plugin time window (insn_from_ns=, insn_to_ns=) that begins before the boot checkpoint: only a real boot has it."""
    for text in specs.values():
        window = dict(re.findall(r"\binsn_(from|to)_ns=(\d+)", text))
        if window and int(window.get("from", 0)) < a6700_boot_ckpt.SAVE_NS:
            return True
    return False


def window_trace_lib(explicit: str | None) -> Path:
    """The window_trace plugin: --window-trace-lib PATH, else the file a6700_trace uses (A6700_TRACE_PLUGIN or
    plugins/trace-<sha>/). The launcher never builds it: a missing plugin is a refusal that names the build."""
    if explicit is not None:
        lib = Path(explicit).expanduser()
        if not lib.is_file():
            raise PowerOnError(f"--window-trace-lib {lib} is not a file")
    else:
        from tools.research import a6700_trace
        try:
            lib = a6700_trace.plugin_path(build=False)
        except a6700_trace.TraceError as exc:
            raise PowerOnError(str(exc)) from None
        if not lib.is_file():
            raise PowerOnError(f"window_trace plugin {lib} is not built (run python -m tools.research.a6700_trace "
                               "setup, or pass --window-trace-lib PATH)")
    if lib.name not in WINDOW_TRACE_LIBS:
        raise PowerOnError(f"window_trace plugin {lib}: the file name must be libwindow_trace.so or .dylib")
    if "," in str(lib):
        raise PowerOnError(f"a comma in the plugin path would split the -plugin option: {lib}")
    return lib.resolve()


#: window_trace side= per machine, added when ARGS names none.
WINDOW_TRACE_SIDES = {"dw": "darwin", "cp": "cp", "ap": "ap"}


def window_trace_plugins(specs: dict[str, str], lib: Path, run: Path) -> dict[str, str]:
    """The -plugin value per traced machine: <lib>,ARGS. Unless ARGS names its own out=, the machine writes to
    <run>/window-trace/<machine>; an explicit out= is used as given and no two machines may share it."""
    plugins: dict[str, str] = {}
    explicit: dict[str, str] = {}
    for name, text in specs.items():
        items = text.split(",") if text else []
        if any(not item for item in items):
            raise PowerOnError(f"--window-trace-{name}: empty item in {text!r}")
        if not any(item.startswith("side=") for item in items):
            # The launcher knows which machine this is; the plugin itself defaults to side=cp.
            items.insert(0, f"side={WINDOW_TRACE_SIDES[name]}")
        outs = [item[len("out="):] for item in items if item.startswith("out=")]
        if len(outs) > 1:
            raise PowerOnError(f"--window-trace-{name}: out= is given more than once")
        if outs:
            if not outs[0]:
                raise PowerOnError(f"--window-trace-{name}: out= is empty")
            if outs[0] in explicit.values():
                raise PowerOnError(f"out={outs[0]} is given for two machines; each traced machine needs its own out=")
            explicit[name] = outs[0]
        else:
            out = run / "window-trace" / name
            if "," in out.as_posix():
                raise PowerOnError(f"a comma in the run directory would split the -plugin option: {out}")
            items.append(f"out={out.as_posix()}")
        plugins[name] = ",".join([lib.as_posix(), *items])
    return plugins


def parse_sets(items: list[str]) -> list[tuple[str, str, str]]:
    out = []
    for item in items:
        match = SET_RE.match(item)
        if not match:
            raise PowerOnError(f"--set {item!r}: expected {{ap,cp,dw}}:OPT=VAL with no commas or spaces")
        out.append(match.groups())
    return out


def printable(raw: bytes) -> str:
    return "".join(chr(b) for b in raw if 0x20 <= b < 0x7F)


#: The loader image range (E6700004): a step record's fn pointer must lie inside it to count.
LOADER_LO, LOADER_HI = 0xFE040000, 0xFE070000


#: Step 1 of the common table. The table is located by this name, not by a fixed address: in the dumped
#: loader (2026-12-14) it starts at 0xFE06A000, not at the 0xFE069428 quoted in the evidence records.
STEP_ANCHOR = b"DBG/UPD SW Read"


def _record_ok(blob: bytes, off: int) -> tuple[int, int, str] | None:
    fn, flags = struct.unpack_from("<QQ", blob, off)
    raw = blob[off + 16:off + STEP_REC].split(b"\0", 1)[0]
    name = printable(raw)
    if not (LOADER_LO <= fn < LOADER_HI) or not name.strip() or len(name) != len(raw):
        return None
    return fn, flags, name.rstrip()


def parse_steps(blob: bytes) -> dict:
    """Step records {u64 fn, u64 flags, char name[16]} of the common table, read only once the loader has
    written it: the table starts at the record whose name is STEP_ANCHOR and whose fn lies in the loader
    image (0xFE040000..0xFE06FFFF). Each further record must be valid too; reading stops at the fn == 0
    terminator or at the first invalid record. Status "step table not populated" when there is no table."""
    anchor = None
    for m in re.finditer(re.escape(STEP_ANCHOR), blob):
        rec = m.start() - 16
        if rec >= 0 and _record_ok(blob, rec) is not None:
            anchor = rec
            break
    if anchor is None:
        return {"status": "step table not populated", "stop": "anchor record not found", "table_at": None,
                "steps": []}
    steps = []
    stop = "end of blob"
    for i in range(STEP_MAX):
        off = anchor + i * STEP_REC
        if off + STEP_REC > len(blob):
            break
        if struct.unpack_from("<Q", blob, off)[0] == 0:
            stop = "terminator"
            break
        ok = _record_ok(blob, off)
        if ok is None:
            stop = f"invalid record at index {i + 1}"
            break
        fn, flags, name = ok
        steps.append({"step": i + 1, "fn": f"0x{fn:x}", "flags": f"0x{flags:x}", "name": name})
    status = "populated" if steps else "step table not populated"
    return {"status": status, "stop": stop, "table_at": f"0x{ESRAM_BASE + anchor:x}", "steps": steps}


def log_strings(blob: bytes, min_len: int = 4) -> list[str]:
    return [m.group().decode("ascii") for m in re.finditer(rb"[\x20-\x7e]{%d,}" % min_len, blob)]


def first_failure(lines: list[str], steps: list[dict]) -> dict | None:
    """Heuristic [I]: the first loader-log line with a negative code, attributed to the last step name
    seen before it. The record flags are not decoded here (no semantics recorded yet)."""
    names = [s["name"] for s in steps if s["name"]]
    current = None
    for line in lines:
        for name in names:
            if name in line:
                current = name
        match = CODE_RE.search(line)
        if match:
            return {"step": current, "code": match.group(), "line": line}
    return None


# Drift guard (owner decision 2026-12-14). The fixed 1 ms lockstep is gone: AP and CP may drift as far as the
# firmware tolerates between the chips. Their hardware orders them only by handshakes (SPI0 REQ/ACK, the
# PCIe ring); their waits on a quiet peer are long (E6700003: "SPI 1st" REQ wait 3 s; ring replies time out
# at 0xFFFFFFFF). So the quantum is generous while no SPI0 frame crosses the link and tight while they talk.
# Reviewer finding: with on-arrival delivery every AP<->CP round trip can cost the AP up to one quantum of
# its own time (the emulated CP is about 10x slower), so a firmware timeout spanning k handshakes burns k
# quanta during traffic; hence Q_MIN while traffic flows. Residual gap, accepted: the first handshake after
# a quiet stretch can cost the AP up to Q_MAX_NS (the quantum drops one epoch later). That is safe only
# because no single-handshake wait on either chip is shorter than about 100 ms (scoper's record survey;
# the 1 ms CP_RESET hold is AP-local); the three-run acceptance checks it by experiment.
BOUNDARY_GET = {"path": "/machine", "property": "timebase-boundary"}


#: Epoch-size classes of the host-time record: upper bound of the epoch's quantum in ns, label.
EPOCH_CLASSES = ((1_000, "<=1us"), (250_000, "<=250us"), (1_000_000, "<=1ms"), (float("inf"), ">1ms"))


class HostTime:
    """Where the host seconds of a run go (summary.json "host_time"); always on, a few clock reads per epoch.
    seconds: time blocked on each machine's stop ("wait_<name>") and in each link drain ("drain_<link>"); "sio_cut"
    is the whole time of the SIO cut stops and overlaps both. The waits of a parallel epoch count the CP only for
    what it needs after the AP."""

    def __init__(self) -> None:
        self.seconds: dict[str, float] = {}
        self.classes: dict[str, list] = {}       # label -> [epochs, host_s, guest_ns]
        self.per_100ms: dict[int, float] = {}    # AP guest time // 100 ms -> host_s
        self.last: tuple[float, int] | None = None

    def add(self, key: str, seconds: float) -> None:
        self.seconds[key] = self.seconds.get(key, 0.0) + seconds

    def boundary(self, quantum_ns: int | None, ap_ns: int, now: float | None = None) -> None:
        """A boundary at AP time ap_ns, after an epoch of quantum_ns (None: the start, nothing is counted)."""
        now = time.monotonic() if now is None else now
        if quantum_ns is not None and self.last is not None:
            host, guest = now - self.last[0], ap_ns - self.last[1]
            entry = self.classes.setdefault(next(label for top, label in EPOCH_CLASSES if quantum_ns <= top),
                                            [0, 0.0, 0])
            entry[0] += 1
            entry[1] += host
            entry[2] += guest
            slot = max(self.last[1], 0) // 100_000_000
            self.per_100ms[slot] = self.per_100ms.get(slot, 0.0) + host
        self.last = (now, ap_ns)

    def batch(self, reply: dict) -> None:
        """The epochs of a batch the machines ran among themselves (FastBoundaries)."""
        for (_, label), epochs, host, guest in zip(EPOCH_CLASSES, reply["cls_epochs"], reply["cls_ns"], reply["cls_guest"]):
            if epochs:
                entry = self.classes.setdefault(label, [0, 0.0, 0])
                entry[0] += epochs
                entry[1] += host / 1e9
                entry[2] += guest
        for slot, host in reply["slots"]:
            self.per_100ms[slot] = self.per_100ms.get(slot, 0.0) + host / 1e9

    def report(self) -> dict:
        return {"seconds": {k: round(v, 3) for k, v in sorted(self.seconds.items())},
                "epoch_classes": {k: {"epochs": v[0], "host_s": round(v[1], 3), "guest_s": v[2] / 1e9}
                                  for k, v in self.classes.items()},
                "host_s_per_guest_100ms": [round(self.per_100ms.get(i, 0.0), 3)
                                           for i in range(max(self.per_100ms, default=-1) + 1)]}


#: The record of the current run (lockstep() starts a new one); wait_stop and the drains add to it.
HOST = HostTime()


def timed(key: str):
    """Add the whole time of each call to HOST under key."""
    def wrap(function):
        @functools.wraps(function)
        def timed_call(*args, **kwargs):
            start = time.monotonic()
            try:
                return function(*args, **kwargs)
            finally:
                HOST.add(key, time.monotonic() - start)
        return timed_call
    return wrap


def process_cpu_s(procs: dict) -> dict[str, float]:
    """CPU seconds each machine process has used so far (one ps call); {} when ps fails."""
    pids = {str(p.pid): name for name, p in procs.items()}
    try:
        out = subprocess.run(["ps", "-o", "pid=,time=", "-p", ",".join(pids)], capture_output=True, text=True,
                             timeout=10, check=False).stdout
        cpu = {}
        for line in out.splitlines():
            pid, spent = line.split()
            seconds = 0.0
            for part in spent.replace("-", ":").split(":"):
                seconds = 60 * seconds + float(part)
            cpu[pids[pid]] = round(seconds, 2)
        return cpu
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return {}


def read_boundaries(clients: dict, names) -> dict[str, str]:
    """The timebase-boundary sample of each named (paused) machine. Over the boundary control channel every request
    goes out before the first reply is read, so the machines answer in parallel; over QMP the reads run in turn,
    as before. The values are the same either way: each sample is one machine's own getter, and every decision
    that depends on link arrival re-reads until its counters agree (link_drained, sio_drained, pcie_drained)."""
    names = list(names)
    if all(isinstance(clients[n], CtlClient) for n in names):
        for n in names:
            clients[n].request("S")
        return {n: clients[n].reply("qom-get") for n in names}
    return {n: clients[n].command("qom-get", BOUNDARY_GET) for n in names}


def read_states(clients: dict, names) -> dict[str, tuple[int, int, str]]:
    """(timebase-epoch, vclock-ns, run state) of each named machine; in parallel over the control channel."""
    names = list(names)
    if all(isinstance(clients[n], CtlClient) for n in names):
        for n in names:
            clients[n].request("T")
        return {n: clients[n].tb_state_reply() for n in names}
    return {n: (clients[n].epoch(), clients[n].vclock_ns(), clients[n].status()) for n in names}


def read_stops(clients: dict, names) -> tuple[dict[str, tuple[int, int, str]], dict[str, str]]:
    """({machine: (timebase-epoch, vclock-ns, run state)}, {machine: timebase-boundary sample}) of the named machines; over
    the control channel in one round trip."""
    names = list(names)
    if all(isinstance(clients[n], CtlClient) for n in names):
        for n in names:
            clients[n].request("T")
            clients[n].request("S")
        seen = {n: (clients[n].tb_state_reply(), clients[n].reply("qom-get")) for n in names}
        return {n: v[0] for n, v in seen.items()}, {n: v[1] for n, v in seen.items()}
    return read_states(clients, names), read_boundaries(clients, names)


def stop_epoch(client) -> int:
    """The machine's epoch while it is paused: over the control channel the epoch of its last P line (read right
    after that stop; a paused machine's epoch cannot change), else (no stop yet, or QMP) a timebase-epoch read."""
    if isinstance(client, CtlClient) and client.last_stop is not None:
        return client.last_stop[0]
    return client.epoch()


def set_quantum(clients: dict, names, value: int) -> None:
    """timebase-quantum-ns on each named (paused) machine; in parallel over the control channel."""
    names = list(names)
    args = {"path": "/machine", "property": "timebase-quantum-ns", "value": value}
    if all(isinstance(clients[n], CtlClient) for n in names):
        for n in names:
            clients[n].request(f"Q {value}")
        for n in names:
            clients[n].reply("qom-set")
        return
    for n in names:
        clients[n].command("qom-set", args)


def next_quantum_ns(current_ns: int, traffic: bool, q_min_ns: int, q_max_ns: int) -> int:
    """The quantum of the epoch after a boundary: traffic in the epoch just run returns to q_min_ns, a quiet
    epoch doubles the quantum up to q_max_ns."""
    if traffic:
        return q_min_ns
    return min(2 * current_ns, q_max_ns)


def line_quantum_ns(quantum_ns: int, cp_frame_ns: int | None, boundary_ns: int) -> int:
    """The next quantum, capped at Q_CP_LINK_NS while the last CP frame is recent (see Q_CP_LINK_NS), and ending just
    before CP_LINE_TICK_NS after that frame if that falls inside it. Only that one epoch differs: a run whose CP frames
    come within a tick of each other keeps its boundaries."""
    if cp_frame_ns is None or boundary_ns - cp_frame_ns > CP_LINK_RECENT_NS:
        return quantum_ns
    quantum_ns = min(quantum_ns, Q_CP_LINK_NS)
    left = cp_frame_ns + CP_LINE_TICK_NS - CP_LINE_MARGIN_NS - boundary_ns
    # never shorter than the shortest epoch in use (Q_SPI_NS < CP_LINE_MARGIN_NS): a 1 ns epoch cannot be armed
    return max(left, Q_SPI_NS) if 0 < left < quantum_ns else quantum_ns


def frame_counts_from_boundary(text: str) -> dict | None:
    """The frame counters {"spi0": {"tx", "rx"}, "sio": {"tx", "rx"}} of one timebase-boundary sample, or None
    when the machine lacks either pair (a binary built before the counters): the lockstep then keeps the fixed
    quantum and says so."""
    sample = parsed(text)
    counts = {}
    for kind in FRAME_KINDS:
        pair = sample.get(kind)
        if not (isinstance(pair, dict) and "tx" in pair and "rx" in pair):
            return None
        counts[kind] = {"tx": int(pair["tx"]), "rx": int(pair["rx"])}
    return counts


def link_crossed(previous: dict, current: dict) -> bool:
    """True when a frame crossed a link since the previous boundary: the SPI0 or the SIO counters of any member
    ({machine: {"spi0": {"tx", "rx"}, "sio": {"tx", "rx"}}}) changed."""
    return previous != current


def link_kinds_crossed(previous: dict, current: dict) -> tuple[bool, bool]:
    """(spi0, sio): whether the SPI0 counters and whether the SIO counters of any member changed since the previous
    boundary (the same comparison as link_crossed, split by link for the P.2.3 quantum policy)."""
    spi0 = any(previous[n]["spi0"] != current[n]["spi0"] for n in current)
    sio = previous["ap"]["sio"] != current["ap"]["sio"]     # plan AR: the CP's SIO frames (every 33 ms) keep no quantum
    return spi0, sio


#: Plan AM: the PCIe MEM counters of each end that carry traffic: the forward pair (wr_tx, wr_rx, rd) and the reverse
#: pair (rev_wr_tx, rev_wr_rx, rev_rd); the doorbell pulses (ids 3..6) are counted with the stores in wr_*/rev_wr_*.
MEM_PAIR_KEYS = ("wr_tx", "wr_rx", "rd", "rev_wr_tx", "rev_wr_rx", "rev_rd")


def mem_counts(boundary: dict) -> dict | None:
    """Plan AM: the MEM traffic counters of one boundary as {"ap.wr_tx": n, "cp.wr_rx": n, ...} (both ends, both pairs),
    None when neither end reports pcie_mem (a binary without PCIe MEM counters)."""
    if boundary["ap"] is None and boundary["cp"] is None:
        return None
    return {f"{end}.{key}": int(value) for end in ("ap", "cp") for key, value in (boundary[end] or {}).items()
            if key in MEM_PAIR_KEYS}


def mem_crossed(previous: dict, current: dict | None) -> bool:
    """Plan AC.2 / AM: a PCIe MEM counter moved since the previous boundary (any key of current, a mem_counts dict:
    the forward and the reverse pair of both ends); False when the binary has no PCIe MEM counters (current None)."""
    return current is not None and any(previous.get(key, 0) != value for key, value in current.items())


def spi0_drain_counts(text: str) -> dict | None:
    """The spi0 pair {"tx", "rx", "queued"} of one timebase-boundary sample, or None when the pair has no "queued"
    counter (a binary before the boundary apply, or spi0-boundary-apply=off)."""
    pair = parsed(text).get("spi0")
    if not (isinstance(pair, dict) and all(key in pair for key in ("tx", "rx", "queued"))):
        return None
    return {key: int(pair[key]) for key in ("tx", "rx", "queued")}


def spi0_policy(samples: dict[str, str]) -> str:
    """P.2.2 and P.2.4: "boundary-apply" when both SPI0 ends report the queued counter; "on-arrival" when neither
    does (today's behaviour). One end only is a machine fault: the two ends must run the same binary option."""
    has = {name: spi0_drain_counts(text) is not None for name, text in samples.items()}
    if all(has.values()):
        return "boundary-apply"
    if not any(has.values()):
        return "on-arrival"
    raise TimebaseError(f"spi0 queued counter on {sorted(n for n, v in has.items() if v)} only: "
                        "spi0-boundary-apply differs between ap and cp")


def spi0_drain_due(running: tuple[str, ...]) -> bool:
    """P.2.2: the SPI0 drain runs only while both SPI0 ends run. Phase 1 (Darwin alone) has no frames to drain."""
    return all(name in running for name in SPI0_ENDS)


def links_quiet(samples: dict[str, str]) -> bool:
    """Every frame a paused machine sent on the SPI0, SIO and PCIe MEM links was received: a boot checkpoint holds the
    three processes and nothing that is between them. PCIe MEM reads need no count: the requester's CPU thread waits
    inside the load for its answer (spi0_mem_wait), so a machine never pauses with its own read under way."""
    now = {n: parsed(text) for n, text in samples.items()}
    ap, cp, dw = now["ap"], now["cp"], now["dw"]
    mem_ap, mem_cp = ap.get("pcie_mem") or {}, cp.get("pcie_mem") or {}
    return (ap["spi0"]["tx"] == cp["spi0"]["rx"] and cp["spi0"]["tx"] == ap["spi0"]["rx"]
            and ap["sio"]["tx"] + cp["sio"]["tx"] == dw["sio"]["rx"] and ap["sio"]["rx"] + cp["sio"]["rx"] == dw["sio"]["tx"]
            and mem_ap.get("wr_tx") == mem_cp.get("wr_rx") and mem_cp.get("rev_wr_tx") == mem_ap.get("rev_wr_rx"))


def link_drained(counts: dict) -> bool:
    """P.2.1 predicate over the SPI0 ends ({machine: {"tx", "rx", "queued"}}): in each direction the sender's frames
    have all arrived (sender.tx == receiver.rx + receiver.queued), and no end holds a queued frame."""
    ap, cp = counts["ap"], counts["cp"]
    if ap["queued"] or cp["queued"]:
        return False
    return ap["tx"] == cp["rx"] + cp["queued"] and cp["tx"] == ap["rx"] + ap["queued"]


def spi0_quantum_ns(current_ns: int, spi0_moved: bool, sio_moved: bool, q_min_ns: int, q_max_ns: int,
                    mem_moved: bool = False) -> int:
    """P.2.3 with the boundary apply: SPI0 counters moved in the epoch just run -> Q_SPI_NS; otherwise today's policy
    (SIO or PCIe MEM traffic -> q_min_ns; a quiet epoch doubles up to q_max_ns)."""
    if spi0_moved:
        return Q_SPI_NS
    return next_quantum_ns(current_ns, sio_moved or mem_moved, q_min_ns, q_max_ns)


def sio_counts(text: str) -> dict | None:
    """Plan U.1 counters of one timebase-boundary sample: the sio pair {"tx", "rx", "queued", "applied", "due"}, or None
    when the pair has no queue keys (a binary before the stamped link, or sio-boundary-apply=off). "due" (plan Y
    follow-up) is the frames with an event before the sample's clock that has not fired."""
    pair = parsed(text).get("sio")
    keys = ("tx", "rx", "queued", "applied", "due")
    if not (isinstance(pair, dict) and all(key in pair for key in keys)):
        return None
    return {key: int(pair[key]) for key in keys}


def sio_policy(samples: dict[str, str]) -> str:
    """Plan U.2: "boundary-apply" when the AP and Darwin both report the queue keys; "on-arrival" when neither does. One
    end only is a machine fault: the two ends must run the same option."""
    for name, text in samples.items():
        pair = parsed(text).get("sio")
        if isinstance(pair, dict) and "queued" in pair and sio_counts(text) is None:
            raise TimebaseError(f"sio queue counters on {name} have no \"due\" key: the binary predates the plan Y "
                                "follow-up (emulators ad81327); the drains would be skipped")
    has = {name: sio_counts(text) is not None for name, text in samples.items()}
    if all(has.values()):
        return "boundary-apply"
    if not any(has.values()):
        return "on-arrival"
    raise TimebaseError(f"sio queue counters on {sorted(n for n, v in has.items() if v)} only: "
                        "sio-boundary-apply differs between ap and dw")


SIO_ZERO = {"tx": 0, "rx": 0, "queued": 0, "applied": 0, "due": 0}


def sio_received(counts: dict) -> bool:
    """Plan U.2 pre-check (the masters and Darwin paused, before Darwin's part of a cut stop): every XFER the AP and the
    CP sent has reached Darwin's chardev (ap.tx + cp.tx == dw.rx; plan AR: cp is absent or zero without cp-sio-link).
    Darwin's frames are not applied yet; that is its part."""
    return counts["ap"]["tx"] + counts.get("cp", SIO_ZERO)["tx"] == counts["dw"]["rx"]


def sio_answered(counts: dict) -> bool:
    """Plan AR: Darwin has sent an XFER_RESP for every XFER it received (dw.tx == dw.rx). The CP's answer leaves when
    Darwin has run through the frame, so after Darwin's part of a CP cut stop this holds; at a boundary a frame in flight
    across it is not answered yet."""
    return counts["dw"]["tx"] == counts["dw"]["rx"]


def sio_drained(counts: dict) -> bool:
    """Plan U.2 post-check (after Darwin's part, before the AP continues or the boundary): all frames have arrived and
    Darwin has fired every event due before its clock (dw.due == 0). Plan Y follow-up: a frame in flight across a full
    boundary (dw.queued == 1, its later character events not yet due) is drained; queued alone is not the test."""
    return sio_received(counts) and counts["dw"]["due"] == 0


def sio_quantum_ns(current_ns: int, spi0_moved: bool, sio_recent: bool, q_max_ns: int,
                   mem_moved: bool = False) -> int:
    """Plan U.2.2 with the stamped SIO link: SPI0 traffic in the epoch just run -> Q_SPI_NS (wins); SIO traffic within
    SIO_RECENT_NS of guest time -> Q_SIO_NS (fixed); PCIe MEM traffic (plan AC.2) -> Q_SIO_NS; otherwise the quantum
    doubles up to q_max_ns."""
    if spi0_moved:
        return Q_SPI_NS
    if sio_recent:
        return Q_SIO_NS
    return next_quantum_ns(current_ns, mem_moved, Q_SIO_NS, q_max_ns)


#: Plan U.1.2 / U.2 / Y.1: the stamped SIO link's Darwin-side fail-stops (hw/arm/sony-a6700-darwin.c dw_refuse; plan Y.1
#: sio-frame-past-cut: a frame that reaches the SIO cut). The AP's own SIO stops are SIO_STOP_RE.
SIO_BOUNDARY_STOP_RE = re.compile(
    r"^sony-a6700-darwin: REFUSE (sio-(?:stale-answer|pending-at-answer|unstaggered|offset-unset|frame-past-cut)): .*$",
    re.MULTILINE)


#: Plan U notes 3: the invariant the stamped link relies on (summary.json "sio" invariant, a6700-sio.c comment).
SIO_INVARIANT = ("at most one AP frame per AP epoch (the AP's cut at the frame's stamp plus Q_SIO_NS); a boundary falls "
                 "after Darwin's re-arm (<= ~707 us after a frame) and before the next frame (~1117 us later); its violation "
                 "is visible as sio-stale-answer. A full boundary may fall inside a frame's duration T (plan Y follow-up): "
                 "the frame's later character events keep their stamps and fire when Darwin passes them")


def sio_boundary_stop(run: Path) -> tuple[str, str] | None:
    """The first Darwin SIO fail-stop line in dw.log as (stop reason, line), or None."""
    try:
        text = (run / "dw.log").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    match = SIO_BOUNDARY_STOP_RE.search(text)
    return (match.group(1), match.group(0)) if match else None


@timed("drain_sio")
def drain_sio(clients: dict, budget_s: float = DRAIN_HOST_S, *, pre: bool, first: dict | None = None,
              answered: bool = False) -> dict:
    """Plan U.2 drain of the stamped SIO link with the AP and Darwin paused: pre (before Darwin's part of a cut stop)
    waits for sio_received, the post check (after Darwin's part) for sio_drained. Returns {"polls", "host_s", "timed_out",
    "counts"}; timed_out once budget_s of host time has passed (the run stops as link-drain-timeout). first: boundary
    samples taken just before (they serve as the first poll). Plan AR: the CP is read too (its counters are zero without
    cp-sio-link); answered (after Darwin's part of a CP cut stop) also needs sio_answered."""
    start = time.monotonic()
    polls = 0
    names = tuple(n for n in ("ap", "cp", "dw") if n in clients)
    while True:
        samples = ({n: first[n] for n in names} if (first is not None and polls == 0)
                   else read_boundaries(clients, names))
        counts = {n: sio_counts(text) for n, text in samples.items()}
        if counts.get("cp") is None:
            counts["cp"] = dict(SIO_ZERO)
        if counts["ap"] is None or counts["dw"] is None:
            raise TimebaseError("sio boundary sample has no queue counters during the drain")
        polls += 1
        elapsed = time.monotonic() - start
        if (sio_received(counts) if pre else sio_drained(counts) and (not answered or sio_answered(counts))):
            return {"polls": polls, "host_s": elapsed, "timed_out": False, "counts": counts}
        if elapsed >= budget_s:
            return {"polls": polls, "host_s": elapsed, "timed_out": True, "counts": counts}
        if elapsed > SPIN_S:
            time.sleep(DRAIN_POLL_S)


@timed("drain_spi0")
def drain_spi0(clients: dict, budget_s: float = DRAIN_HOST_S, first: dict | None = None) -> dict:
    """P.2.1 apply loop at one boundary, after both SPI0 ends are paused: read their counters; while the link is not
    drained, write spi0-apply on every end with queued frames. Each write flushes that end's TX FIFO before it
    returns, so its words are counted in the sample after it (over the control channel both go out in one round trip).
    first: samples taken just before, they serve as the first pass. Returns {"iterations": passes that wrote an apply,
    "host_s", "timed_out", "counts", "samples": the last ones}; timed_out once budget_s of host time has passed (the run
    stops as link-drain-timeout)."""
    start = time.monotonic()
    iterations = 0
    ctl = all(isinstance(clients[n], CtlClient) for n in SPI0_ENDS)
    samples = {n: first[n] for n in SPI0_ENDS} if first is not None else read_boundaries(clients, SPI0_ENDS)
    while True:
        counts = {n: spi0_drain_counts(text) for n, text in samples.items()}
        if None in counts.values():
            raise TimebaseError("spi0 boundary sample has no queued counter during the apply loop")
        elapsed = time.monotonic() - start
        if link_drained(counts):
            return {"iterations": iterations, "host_s": elapsed, "timed_out": False, "counts": counts, "samples": samples}
        if elapsed >= budget_s:
            return {"iterations": iterations, "host_s": elapsed, "timed_out": True, "counts": counts, "samples": samples}
        busy = [n for n in SPI0_ENDS if counts[n]["queued"] > 0]
        for name in busy:
            if ctl:
                clients[name].request("A")
            else:
                clients[name].command("qom-set", {"path": "/machine", "property": "spi0-apply", "value": True})
        if busy:
            iterations += 1
        elif elapsed > SPIN_S:
            time.sleep(DRAIN_POLL_S)
        if ctl:
            for name in SPI0_ENDS:
                clients[name].request("S")
            for name in busy:
                clients[name].reply("qom-set")
            samples = {n: clients[n].reply("qom-get") for n in SPI0_ENDS}
        else:
            samples = read_boundaries(clients, SPI0_ENDS)


#: J.2: a stop of the AP's SIO link (hw/misc/a6700-sio.c). Each is fail-closed: the VM is stopped and the run
#: reports stop.reason "sio-timeout" (SIO-TIMEOUT: no answer within the host budget; SIO-PEER-CLOSED: the
#: Darwin side closed the link; LINK-REFUSE: a protocol error).
SIO_STOP_RE = re.compile(r"^a6700-sio(?: ch\d+)?: (?:SIO-TIMEOUT|SIO-PEER-CLOSED|LINK-REFUSE)\b.*$", re.MULTILINE)


def sio_stop_line(text: str) -> str | None:
    """The first SIO link stop line of an AP log, or None."""
    match = SIO_STOP_RE.search(text)
    return match.group(0) if match else None


#: Plan Q.3.2 / Q.4: the AP's PCIe MEM fail-stops. The emulator's exact text is not fixed in plan Q; the stop lines
#: start with "pcie-mem:" and name TIMEOUT (pcie-mem-timeout) or UNSTAGGERED (pcie-mem-unstaggered). Other "pcie-mem:"
#: lines (non-fatal completions, logs) carry neither token and are not stops.
# The emulator prints "a6700-spi0 (<side>): pcie-mem-<reason>: <what>; the VM is stopped"
# (hw/misc/a6700-spi0.c spi0_mem_stop); the CP prints the unstaggered stop for a posted store, the AP the others.
#: The named PCIe MEM fail-stops of the SPI0 endpoint (a6700-spi0.c spi0_mem_stop): the forward ones (timeout,
#: unstaggered) and, plan AM, the reverse ones (reverse, reverse-address, line, ...), each a named stop of the VM.
PCIE_MEM_STOP_RE = re.compile(r"^a6700-spi0 \([^)]*\): (pcie-mem-[a-z-]+): .*$", re.MULTILINE)


def pcie_mem_stop(text: str) -> tuple[str, str] | None:
    """The first PCIe MEM fail-stop line of an AP log as (stop reason, line), or None."""
    match = PCIE_MEM_STOP_RE.search(text)
    return (match.group(1), match.group(0)) if match else None


def pcie_counters(obj) -> dict | None:
    return {key: int(value) for key, value in obj.items()} if isinstance(obj, dict) else None


def pcie_boundary(ap_text: str, cp_text: str) -> dict:
    """Plan Q.4 at one boundary, from the AP and CP samples: the CP's PRSNT net level ("prsnt": 1 driven high by the
    CP after its endpoint init, 0 pulled down, plan R.1; None when the CP has no prsnt), each end's pcie_mem counters
    (None when the binary lacks them) and the AP's mem_window."""
    ap, cp = parsed(ap_text), parsed(cp_text)
    prsnt, window = cp.get("prsnt"), ap.get("mem_window")
    return {"prsnt": prsnt if type(prsnt) is int else None,
            "ap": pcie_counters(ap.get("pcie_mem")), "cp": pcie_counters(cp.get("pcie_mem")),
            "mem_window": window if type(window) is bool else None}


def stagger_due(boundary: dict) -> bool:
    """Plan Q.4.1 (plan R.1 trigger): staggering starts at the first boundary at which the CP reports PRSNT driven high
    (prsnt 1, endpoint ready), when both PCIe MEM ends carry their counters (pcie-mem-link on). Otherwise the epochs
    stay parallel (today's behaviour)."""
    return boundary["prsnt"] == 1 and boundary["ap"] is not None and boundary["cp"] is not None


def pcie_counters_complete(boundary: dict) -> bool:
    """Plan AM: both ends report the forward and the reverse pair (a binary before plan AM lacks the reverse keys)."""
    ap, cp = boundary["ap"], boundary["cp"]
    return ap is not None and cp is not None and all(key in ap for key in ("wr_tx", "rev_wr_rx")) and \
        all(key in cp for key in ("wr_rx", "rev_wr_tx"))


def pcie_drained(boundary: dict) -> bool:
    """Plan Q.4.1 (b) / AM predicate: every posted write and doorbell pulse the AP sent has arrived at the CP (AP wr_tx ==
    CP wr_rx), and every reverse one the CP sent has arrived at the AP (CP rev_wr_tx == AP rev_wr_rx)."""
    return boundary["ap"]["wr_tx"] == boundary["cp"]["wr_rx"] and \
        boundary["cp"]["rev_wr_tx"] == boundary["ap"]["rev_wr_rx"]


def reverse_applied(boundary: dict) -> bool:
    """Plan AM: the AP has applied every reverse record that arrived (none pending; the apply runs at its boundary)."""
    return boundary["ap"]["rev_pending"] == 0 and boundary["cp"]["rev_wr_tx"] == boundary["ap"]["rev_wr_rx"]


@timed("drain_pcie")
def drain_pcie(clients: dict, budget_s: float = DRAIN_HOST_S) -> dict:
    """Plan Q.4.1 (b) at one staggered boundary, with the AP and the CP paused: poll both PCIe MEM views until the AP's
    posted writes have all arrived at the CP (its chardev handler receives them while it is paused). Returns {"polls",
    "host_s", "timed_out", "counts"}; timed_out once budget_s of host time has passed (link-drain-timeout)."""
    start = time.monotonic()
    polls = 0
    while True:
        samples = read_boundaries(clients, ("ap", "cp"))
        boundary = pcie_boundary(samples["ap"], samples["cp"])
        polls += 1
        if not pcie_counters_complete(boundary):
            raise TimebaseError("pcie_mem counters missing during the staggered drain")
        elapsed = time.monotonic() - start
        counts = {"ap": boundary["ap"], "cp": boundary["cp"]}
        if pcie_drained(boundary):
            return {"polls": polls, "host_s": elapsed, "timed_out": False, "counts": counts}
        if elapsed >= budget_s:
            return {"polls": polls, "host_s": elapsed, "timed_out": True, "counts": counts}
        if elapsed > SPIN_S:
            time.sleep(DRAIN_POLL_S)


@timed("drain_pcie")
def drain_rev(clients: dict, budget_s: float = DRAIN_HOST_S) -> dict:
    """Plan AM at one staggered boundary, after the CP's epoch with the AP paused: the CP's reverse posted writes and
    doorbell pulses are received by the AP's chardev handler; once they all have arrived, spi0-apply on the AP applies
    them at its boundary, in stamp order (the start of the AP's next epoch). Returns {"polls", "host_s", "timed_out",
    "counts"}; timed_out once budget_s of host time has passed (link-drain-timeout)."""
    start = time.monotonic()
    polls = 0
    while True:
        samples = read_boundaries(clients, ("ap", "cp"))
        boundary = pcie_boundary(samples["ap"], samples["cp"])
        polls += 1
        if not pcie_counters_complete(boundary):
            raise TimebaseError("pcie_mem counters missing during the reverse drain")
        elapsed = time.monotonic() - start
        counts = {"ap": boundary["ap"], "cp": boundary["cp"]}
        if reverse_applied(boundary):
            return {"polls": polls, "host_s": elapsed, "timed_out": False, "counts": counts}
        if elapsed >= budget_s:
            return {"polls": polls, "host_s": elapsed, "timed_out": True, "counts": counts}
        if boundary["cp"]["rev_wr_tx"] == boundary["ap"]["rev_wr_rx"]:
            clients["ap"].command("qom-set", {"path": "/machine", "property": "spi0-apply", "value": True})
        else:
            time.sleep(DRAIN_POLL_S)


# ---- binary and inputs -----------------------------------------------------------------------------

def sha256_file(path: Path) -> str:
    return a6700_inputs.sha256_file(path)


def git_out(directory: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(directory), *args], check=True,
                          capture_output=True, text=True).stdout.strip()


def build_root() -> Path:
    return Path(os.environ.get("A6700_QEMU_BUILD") or PROJECT_ROOT / BUILD_ROOT_REL)


def find_build(bins: Path, head: str) -> Path | None:
    """The newest bins/<C12>-*/build.json whose emulators_commit is HEAD and whose binary is intact."""
    found = []
    for meta in bins.glob(f"{head[:12]}-*/build.json"):
        data = json.loads(meta.read_text(encoding="utf-8"))
        binary = meta.parent / "qemu-system-aarch64"
        if data.get("emulators_commit") == head and binary.is_file():
            found.append((data.get("created_utc", ""), meta))
    return max(found)[1] if found else None


def run_build(emu: Path) -> str:
    proc = subprocess.run(["sh", str(emu / "a6700-build")], cwd=str(emu), capture_output=True, text=True)
    sys.stderr.write(proc.stderr[-3000:])
    if proc.returncode != 0:
        raise PowerOnError(f"a6700-build failed with exit {proc.returncode} (see its output above)")
    for line in proc.stdout.splitlines():
        if line.startswith("BUILD_ID="):
            return line.split("=", 1)[1].strip()
    raise PowerOnError("a6700-build printed no BUILD_ID= line")


def resolve_binary(emu: Path) -> dict:
    head = git_out(emu, "rev-parse", "HEAD")
    dirty = bool(git_out(emu, "status", "--porcelain", "--untracked-files=no", "--", "."))
    override = os.environ.get("A6700_QBIN")
    if override:
        path = Path(override)
        if not path.is_file():
            raise PowerOnError(f"A6700_QBIN={override} is not a file")
        return {"mode": "dev-override", "path": str(path), "sha256": sha256_file(path),
                "bytes": path.stat().st_size, "build_id": None, "build_json": None,
                "emulators_commit": head, "emulators_dirty": dirty}
    if dirty:
        raise PowerOnError("emulators/qemu-a6700 has uncommitted changes: power-on runs the binary built "
                           "from HEAD (commit first, or A6700_QBIN=<path> for a developer run)")
    bins = build_root() / "bins"
    meta = find_build(bins, head) if bins.is_dir() else None
    if meta is None:
        build_id = run_build(emu)
        meta = bins / build_id / "build.json"
        if not meta.is_file():
            raise PowerOnError(f"a6700-build reported {build_id} but {meta} is missing")
    data = json.loads(meta.read_text(encoding="utf-8"))
    binary = meta.parent / "qemu-system-aarch64"
    if sha256_file(binary) != data["binary"]["sha256"]:
        raise PowerOnError(f"{binary} differs from its build.json: the frozen binary was changed")
    return {"mode": "build", "path": str(binary), "sha256": data["binary"]["sha256"],
            "bytes": data["binary"]["bytes"], "build_id": data["build_id"], "build_json": str(meta),
            "emulators_commit": data["emulators_commit"], "emulators_dirty": False,
            "series_commit": data.get("series_commit"), "created_utc": data.get("created_utc")}


# ---- run directory and drive -----------------------------------------------------------------------

def earlier_storage(arg: str, input_overrides: dict[str, str]) -> Path:
    """--storage-from RUN: that run's writable eMMC image. It becomes the read-only backing of the new overlay, so
    RUN stays unchanged (and RUN has to be kept as long as the new run is). An override of an eMMC part would be
    recorded and then hidden by that image, so the two together are refused."""
    hidden = sorted(role for role in input_overrides if role.startswith("emmc_"))
    if hidden:
        raise PowerOnError(f"--storage-from {arg}: the input override of {', '.join(hidden)} would have no effect")
    image = Path(arg).resolve() / "emmc.qcow2"
    if not image.is_file():
        raise PowerOnError(f"--storage-from {arg}: {image} is missing (not a power-on run directory)")
    return image


def make_run_dir(arg: str | None) -> Path:
    run = Path(arg).resolve() if arg else PROJECT_ROOT / RUNS_REL / ("p-" + dt.datetime.now().strftime("%y%m%d%H%M%S"))
    if run.exists():
        raise PowerOnError(f"run directory {run} exists; a run directory is never reused")
    if len(os.fsencode(str(run))) >= RUN_PATH_MAX:
        raise PowerOnError(f"run directory path is {len(os.fsencode(str(run)))} bytes (limit {RUN_PATH_MAX}); "
                           "pass a shorter --run-dir")
    for sock in ("qmp-dw.sock", "qmp-cp.sock", "qmp-ap.sock", "dw.sock", "dwcp.sock", "spi0.sock", CTL_SOCK,
                 a6700_keys.PANEL_SOCK, a6700_keys.AP_SOCK):
        if len(os.fsencode(f"{run}/{sock}")) >= SOCK_PATH_MAX:
            raise PowerOnError(f"socket path {run}/{sock} exceeds {SOCK_PATH_MAX} bytes; pass a shorter --run-dir")
    run.mkdir(parents=True)
    return run


def wait_stop(client: QmpClient, proc: subprocess.Popen, name: str, end: float) -> None:
    start = time.monotonic()
    while True:
        client.pump()
        if client.take_events("STOP"):
            HOST.add(f"wait_{name}", time.monotonic() - start)
            return
        if proc.poll() is not None:
            raise MachineExit(f"{name} exited with status {proc.returncode} before its next boundary")
        if time.monotonic() > end:
            raise TimebaseError(f"{name}: no timebase STOP within {STALL_S:.0f} s (stall)")
        if isinstance(client, CtlClient):
            client.wait(0.2)
        else:
            select.select([client.fileno()], [], [], 0.2)


def stop_machine(proc: subprocess.Popen) -> None:
    """Terminate one machine's process group; when the group signal is refused, kill our own child."""
    try:
        a6700_run.terminate_tree(proc)
    except OSError as exc:
        print(f"a6700 power-on: group stop of pid {proc.pid} refused ({exc}); killing the child",
              file=sys.stderr)
        if proc.poll() is None:
            proc.kill()
        proc.wait()


def darwin_power_gate(clients: dict, procs: dict, end_wall: float, flags: dict, result: dict) -> None:
    """K.2 phase 1: only Darwin runs, one boundary per QUANTUM_NS, until its power_gate reports Seton. On success
    result["power_on"] holds the gate (E_d, T_d, the window, the sample). Otherwise result["reason"] is set:
    "signal", "wall", "darwin-power-gate-unavailable" (no power_gate in the boundary JSON: stop at once) or
    "darwin-power-gate-timeout" (PRE_MAX_NS of Darwin time without Seton). AP and CP are not continued here."""
    names = running_members(False)
    client = clients["dw"]
    client.pump()
    client.take_events("STOP")
    client.command("cont")
    while True:
        if flags["signal"]:
            result["reason"] = "signal"
            return
        if time.monotonic() > end_wall:
            result["reason"] = "wall"
            return
        for name in names:
            wait_stop(clients[name], procs[name], name, time.monotonic() + STALL_S)
        epoch = client.epoch()
        vclock = client.vclock_ns()
        text = client.command("qom-get", BOUNDARY_GET)
        try:
            sample = json.loads(text)
        except ValueError:
            sample = None
        decision = gate_decision(sample, vclock)
        if decision == "unavailable":
            result["reason"] = "darwin-power-gate-unavailable"
            result["detail"] = "the Darwin boundary JSON has no power_gate (a binary before K.2)"
            return
        if decision == "timeout":
            result["reason"] = "darwin-power-gate-timeout"
            result["detail"] = (f"Darwin reached {vclock} ns (PRE_MAX_NS {PRE_MAX_NS}) without power_gate.seton: "
                                f"state {sample['power_gate']['state']}")
            return
        if decision == "seton":
            t_d = epoch * QUANTUM_NS
            result["power_on"] = {"gate": "darwin power state 0x200026D4 >= 1 (Seton) [A]",
                                  "darwin_ns_at_ap_power_on": t_d, "darwin_epochs_phase1": epoch,
                                  "gate_window_ns": gate_window_ns(epoch), "quantum_ns": QUANTUM_NS,
                                  "power_gate": sample["power_gate"], "darwin_vclock_ns": vclock}
            return
        client.send_requests([("cont", None)], expect_reply=False)


@timed("sio_cut")
def sio_follow(clients: dict, procs: dict, gate: dict, result: dict, master: str = "ap") -> bool:
    """Plan U.2 at one SIO cut stop of a master (its epoch goes on, no boundary): the XFERs must have reached Darwin
    (pre drain); Darwin then runs to the same stop (it cuts its own stop at the frame's stamp plus the offset); its
    due frames must all be applied (post drain: dw.due == 0); and its epoch and clock must match the master's (the
    phase-1 offset frame).
    Plan AR, master "cp": the CP stops at stamp + T, Darwin A6700_SIO_SETTLE_NS later (SIO_SETTLE_NS), after its last
    character event; its answer must have been sent (sio_answered).
    Returns False when result holds the stop."""
    pre = drain_sio(clients, pre=True)
    result["sio_drain_host_s_max"] = max(result["sio_drain_host_s_max"], pre["host_s"])
    if pre["timed_out"]:
        result["reason"] = "link-drain-timeout"
        result["detail"] = (f"AP XFERs not received by Darwin within {DRAIN_HOST_S:.0f} s host time at an SIO cut: "
                            f"counts {pre['counts']}")
        return False
    clients["dw"].send_requests([("cont", None)], expect_reply=False)
    wait_stop(clients["dw"], procs["dw"], "dw", time.monotonic() + STALL_S)
    # A cut Darwin dropped just before the last boundary is asked for again (up to SIO_SETTLE_NS into this epoch); if
    # Darwin stopped there, short of the master, this stop is not the frame's: continue it once more.
    boundary_ns = result.get("vclock_ns", {}).get("dw")
    if boundary_ns is not None:
        now = {n: state[:2] for n, state in read_states(clients, (master, "dw")).items()}
        epochs, vclocks = power_on_offsets({n: v[0] for n, v in now.items()}, {n: v[1] for n, v in now.items()}, gate)
        if (epochs["dw"] == epochs[master] and now["dw"][1] - boundary_ns < SIO_SETTLE_NS + 32
                and vclocks[master] - vclocks["dw"] > 32
                and (master != "cp" or not sio_answered({"dw": sio_counts(read_boundaries(clients, ("dw",))["dw"])}))):
            clients["dw"].send_requests([("cont", None)], expect_reply=False)
            wait_stop(clients["dw"], procs["dw"], "dw", time.monotonic() + STALL_S)
    post = drain_sio(clients, pre=False, answered=master == "cp")
    result["sio_drain_host_s_max"] = max(result["sio_drain_host_s_max"], post["host_s"])
    result["sio_counters"] = post["counts"]
    if post["timed_out"]:
        result["reason"] = "link-drain-timeout"
        result["detail"] = (f"Darwin holds SIO frame events due before its clock {DRAIN_HOST_S:.0f} s after an SIO cut: "
                            f"counts {post['counts']}")
        return False
    seen = {n: state[:2] for n, state in read_states(clients, (master, "dw")).items()}
    epochs, vclocks = power_on_offsets({n: v[0] for n, v in seen.items()}, {n: v[1] for n, v in seen.items()}, gate)
    if master == "cp":
        result["cp_frame_ns"] = vclocks["cp"]      # keeps the epochs short (line_quantum_ns)
        # A frame ending in [B - SIO_SETTLE_NS, B) before the boundary B: the CP cuts inside its epoch, Darwin's cut
        # (SIO_SETTLE_NS later) is at or after B, so a6700_timebase_cut drops it and Darwin runs to B. No drift: Darwin
        # is exactly at the boundary the CP reaches next (darwin_boundary does not run it again), its frame events are
        # all fired (post drain), and the CP takes the answer and Darwin's lines by stamp at its own resumes.
        ahead = vclocks["dw"] - vclocks["cp"]      # < SIO_SETTLE_NS + the two icount grains (shift=5, shift=1)
        if epochs["dw"] == epochs["cp"] + 1 and -2 < ahead < SIO_SETTLE_NS + 32:
            result["sio_cuts"] += 1
            return True
        vclocks["dw"] -= SIO_SETTLE_NS
        if -2 < vclocks["cp"] - vclocks["dw"] <= CP_CUT_LATE_NS:    # the CP's stop came at the end of its round
            vclocks["cp"] = vclocks["dw"]
    if len(set(epochs.values())) != 1:
        result["reason"], result["detail"] = "skew", f"epochs differ at an SIO cut: {epochs}"
        return False
    if not within_stop_grain(vclocks):
        result["reason"], result["detail"] = "skew", f"virtual clocks differ at an SIO cut: {vclocks}"
        return False
    result["sio_cuts"] += 1
    return True


def ap_epoch(clients: dict, procs: dict, gate: dict, result: dict, *, cp_parallel: bool) -> bool:
    """Plan U.2 (reviewer rounds 1 and 2): one epoch from the AP's stop to the next full boundary. The AP runs alone; each
    of its SIO cut stops is followed by sio_follow (Darwin runs to that same stop) before the AP continues, so Darwin
    never runs while the AP runs. Darwin's run to the boundary is darwin_boundary, after the CP (plan AR). cp_parallel
    (before the PRSNT switch) runs the CP alongside the AP from the epoch's start; the CP is waited at the boundary, and
    its SIO cut stops are followed by Darwin (cp_sio_cuts). Returns False when result holds the stop."""
    cont = [("cont", None)]
    ap = clients["ap"]
    start = stop_epoch(ap)
    cp_start = stop_epoch(clients["cp"])
    ap.send_requests(cont, expect_reply=False)
    if cp_parallel:
        clients["cp"].send_requests(cont, expect_reply=False)
    while True:
        wait_stop(ap, procs["ap"], "ap", time.monotonic() + STALL_S)
        if stop_epoch(ap) != start:
            break
        if not sio_follow(clients, procs, gate, result):
            return False
        ap.send_requests(cont, expect_reply=False)
    if cp_parallel:
        wait_stop(clients["cp"], procs["cp"], "cp", time.monotonic() + STALL_S)
        return cp_sio_cuts(clients, procs, gate, result, cp_start)
    return True


def cp_sio_cuts(clients: dict, procs: dict, gate: dict, result: dict, start: int) -> bool:
    """Plan AR: the CP is paused after a run. A stop that did not end its epoch (start) is the cut at the end of its SIO frame
    (stamp + T): Darwin runs to it (sio_follow, master cp) and the CP goes on, until it reaches the boundary. Returns False when
    result holds the stop."""
    cp = clients["cp"]
    while stop_epoch(cp) == start:
        if not sio_follow(clients, procs, gate, result, master="cp"):
            return False
        cp.send_requests([("cont", None)], expect_reply=False)
        wait_stop(cp, procs["cp"], "cp", time.monotonic() + STALL_S)
    return True


def darwin_boundary(clients: dict, procs: dict, gate: dict) -> None:
    """Plan AR: Darwin runs to the boundary after the AP and the CP (their SIO frames come first, at their own cuts).
    Darwin may be there already (a CP cut just before the boundary, sio_follow), and may stop once inside the epoch
    first: a dropped cut is asked for again at its next resume (dw_sio_vm_change), up to SIO_SETTLE_NS after it.
    At most two continues; a Darwin still short of the epoch is left to the drift guard, which reports the state.
    A frame whose cut lies in the next epoch was sent without a sio_follow: it must have reached Darwin before Darwin runs
    (on a busy host it arrived after the continue, stop sio-unstaggered). The counts come with the stop lines."""
    target = stop_epoch(clients["cp"]) + gate["darwin_epochs_phase1"]
    ap, cp, dw = (getattr(clients.get(n), "sio", None) for n in ("ap", "cp", "dw"))
    if ap and cp and dw and ap[0] + cp[0] != dw[1]:
        drained = drain_sio(clients, pre=True)
        if drained["timed_out"]:
            raise TimebaseError(f"SIO frames not received by Darwin within {DRAIN_HOST_S:.0f} s at a boundary: "
                                f"counts {drained['counts']}")
    for _ in range(2):
        if stop_epoch(clients["dw"]) >= target:
            break
        clients["dw"].send_requests([("cont", None)], expect_reply=False)
        wait_stop(clients["dw"], procs["dw"], "dw", time.monotonic() + STALL_S)


def staggered_tail(clients: dict, procs: dict, last_epoch: int, result: dict, gate: dict | None = None) -> bool:
    """Plan Q.4.1 (b)-(c) at the boundary of a staggered epoch, after ap_epoch brought the AP and Darwin there: drain the
    AP's posted writes at the CP while the CP is paused; then cont the CP and wait for it. Returns False when the drain
    timed out (result then holds link-drain-timeout). Plan AM: after the CP's epoch, the AP applies the CP's reverse posted
    writes and pulses at its next boundary (drain_rev)."""
    drained = drain_pcie(clients)
    result["pcie_drain_host_s_max"] = max(result["pcie_drain_host_s_max"], drained["host_s"])
    if drained["timed_out"]:
        result["reason"] = "link-drain-timeout"
        result["detail"] = (f"AP posted writes not drained at the CP within {DRAIN_HOST_S:.0f} s host time in the "
                            f"staggered epoch after boundary {last_epoch}: counts {drained['counts']}")
        return False
    cp_start = stop_epoch(clients["cp"])
    clients["cp"].send_requests([("cont", None)], expect_reply=False)
    wait_stop(clients["cp"], procs["cp"], "cp", time.monotonic() + STALL_S)
    if not cp_sio_cuts(clients, procs, gate, result, cp_start):         # plan AR: the CP's SIO frames, Darwin follows
        return False
    # Plan AM: the CP's epoch posted reverse writes and pulses; the AP (paused) applies them at its next boundary.
    reverse = drain_rev(clients)
    result["pcie_drain_host_s_max"] = max(result["pcie_drain_host_s_max"], reverse["host_s"])
    if reverse["timed_out"]:
        result["reason"] = "link-drain-timeout"
        result["detail"] = (f"CP reverse posted writes not applied at the AP within {DRAIN_HOST_S:.0f} s host time after "
                            f"the CP epoch of boundary {last_epoch}: counts {reverse['counts']}")
        return False
    return True


class FastBoundaries:
    """Batches of boundaries that the machines run among themselves (emulators hw/arm/a6700-tbfast.h): shared slots, and
    a thread of the Darwin process that goes through the sequence of lockstep() below. After a batch all machines are
    paused at a boundary, and lockstep() does that boundary's remaining work (keys, budget, checkpoint, quantum)."""

    TIMES = ("wait_ap", "wait_cp", "wait_dw", "drain_pcie", "drain_sio", "drain_spi0", "sio_cut")
    HOST_NS = 200_000_000        # one batch: signals, the wall limit and live keys wait at most this long
    MAX_EPOCHS = 100_000

    def __init__(self, clients: dict, run: Path):
        self.clients, self.path, self.on = clients, run / FAST_FILE, False
        self.path.write_bytes(bytes(1 << 16))

    def _enter(self) -> None:
        for i, name in enumerate(("ap", "cp", "dw")):
            self.clients[name].request(f"F {self.path} {i}")
        for client in self.clients.values():
            client.reply("fast boundaries")
        self.on = True

    def leave(self) -> None:
        """The machines take their next cont from the control channel again."""
        if self.on:
            for client in self.clients.values():
                client.request("L")
            for client in self.clients.values():
                client.reply("fast boundaries")
            self.on = False

    def batch(self, result: dict, until_ns: int, quantum: int, last_sio_ns: int | None, last_mem: dict,
              last_counts: dict) -> dict:
        """Runs up to the first boundary at or after until_ns (AP) and adds the counts to result. Returns the reply."""
        if not self.on:
            self._enter()
        gate = result["power_on"]
        none = lambda value: -1 if value is None else value
        numbers = [until_ns, self.HOST_NS, self.MAX_EPOCHS, quantum, none(last_sio_ns), none(result.get("cp_frame_ns")),
                   gate["darwin_epochs_phase1"], gate["darwin_ns_at_ap_power_on"],
                   none(result["vclock_ns"].get("dw")), int(result["stagger"] is not None)]
        numbers += [last_counts[n]["spi0"][k] for n in ("ap", "cp", "dw") for k in ("tx", "rx")]
        numbers += [last_counts["ap"]["sio"][k] for k in ("tx", "rx")]
        numbers += [last_mem.get(f"{n}.{k}", 0) for n in ("ap", "cp") for k in MEM_PAIR_KEYS]
        self.clients["dw"].request("B " + " ".join(map(str, numbers)))
        reply = json.loads(self.clients["dw"].reply("boundary batch", STALL_S * 2))
        for key, spent in zip(self.TIMES, reply["time"]):
            HOST.add(key, spent / 1e9)
        HOST.batch(reply)
        result["sio_cuts"] += reply["sio_cuts"]
        result["apply_total"] += reply["applies"]
        result["apply_max"] = max(result["apply_max"], reply["applies_max"])
        result["max_skew_ns"] = max(result["max_skew_ns"], reply["skew_max"])
        for key, spent in zip(("pcie_drain_host_s_max", "sio_drain_host_s_max", "drain_host_s_max"), reply["drain_max"]):
            result[key] = max(result[key], spent / 1e9)
        for q, n in reply["quanta"]:
            result["epochs_by_quantum"][str(q)] = result["epochs_by_quantum"].get(str(q), 0) + n
        if reply["cp_frame"] >= 0:
            result["cp_frame_ns"] = reply["cp_frame"]
        return reply


def ap_log_text(run: Path) -> str:
    """The AP's and then the CP's log, where the PCIe MEM stop lines are; "" when there is none."""
    text = ""
    for name in ("ap.log", "cp.log"):
        try:
            text += (run / name).read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass
    return text


def lockstep(clients: dict, procs: dict, budget_ns: int, end_wall: float, flags: dict, run: Path,
             boot: a6700_boot_ckpt.BootCheckpoint | None = None, qmp: dict | None = None,
             resumed: dict | None = None, fast: FastBoundaries | None = None) -> dict:
    """K.2 power-on order. Phase 1 (darwin_power_gate): Darwin alone until its power state reports Seton. Phase 2:
    AP and CP start at Darwin's nominal gate boundary and the three run in lockstep; the drift guard counts in the
    power_on_offsets frame and the AP budget counts AP time from its own t = 0. A member that exits before its
    boundary ends the run as "machine"; an AP SIO link stop (J.2) ends it as "sio-timeout".
    The quantum follows the SPI0 and SIO traffic (next_quantum_ns); a binary without the counters keeps QUANTUM_NS.
    Plan P.2: with the boundary apply (spi0_policy "boundary-apply") each boundary first drains the SPI0 link
    (drain_spi0), and the SPI0 quantum is Q_SPI_NS (spi0_quantum_ns).
    Plan Q.4 (trigger: prsnt 1, plan R.1): at the first boundary where the CP reports prsnt 1 (stagger_due) the epochs are staggered from then on:
    Plan U.2: every epoch runs the AP first and Darwin after it (ap_epoch); an SIO cut stop of the AP is followed by Darwin
    to the same stop (sio_follow), so Darwin never runs while the AP runs. Stamped SIO link (sio-boundary-apply): the
    quantum is Q_SIO_NS during SIO traffic (sio_quantum_ns). Staggered: staggered_tail drains the AP's posted writes, then
    runs the CP; the SPI0 apply and the quantum
    decision stay at the boundary. Before that the epochs are parallel. A stop line of the AP's PCIe MEM link ends the
    run as pcie-mem-timeout or pcie-mem-unstaggered (pcie_mem_stop).
    boot (with the machines' qmp clients): a real boot stores its boot checkpoint at the end of a boundary's work; resumed is
    this function's state from such a checkpoint, and the loop goes on where it was taken.
    fast: the epochs run in batches without this loop (FastBoundaries); it sees only the boundaries that end one."""
    global HOST
    HOST = HostTime()
    names = list(LOCKSTEP)
    result = {"reason": None, "detail": "", "boundaries": 0, "max_skew_ns": 0, "epoch": 0,
              "vclock_ns": {}, "history": [], "drift_policy": "adaptive", "quantum_ns": QUANTUM_NS,
              "epochs_by_quantum": {}, "frame_counts": {}, "power_on": {}, "spi0_policy": None,
              "apply_total": 0, "apply_max": 0, "drain_host_s_max": 0.0,
              "stagger": None, "pcie_mem": {}, "pcie_drain_host_s_max": 0.0,
              "sio_policy": None, "sio_cuts": 0, "sio_drain_host_s_max": 0.0, "sio_counters": {}}
    quantum = QUANTUM_NS
    last_sio_ns = None
    last_mem = {}  # plan AC.2 / AM: the PCIe MEM counters start at zero with the processes (missing keys read 0)
    last_epoch = 0
    last_counts = {n: dict(ZERO_COUNTS) for n in names}  # the counters start at zero with the processes
    if resumed is not None:
        result, quantum = resumed["result"], resumed["quantum"]
        last_sio_ns, last_mem = resumed["last_sio_ns"], resumed["last_mem"]
        last_epoch, last_counts = resumed["last_epoch"], resumed["last_counts"]
    try:
        if resumed is None:
            darwin_power_gate(clients, procs, end_wall, flags, result)
            if result["reason"] is not None:
                return result
        gate = result["power_on"]
        for name in names:                 # phase 2: AP, CP and Darwin start at Darwin's gate boundary (T_d), paused
            clients[name].pump()
            clients[name].take_events("STOP")
        result["sio_policy"] = sio_policy(read_boundaries(clients, ("ap", "dw")))
        if result["sio_policy"] == "boundary-apply" and resumed is None:
            # Plan U.2: Darwin's clock is the AP's plus the phase-1 offset (the gate's nominal Darwin time); set while paused.
            clients["dw"].command("qom-set", {"path": "/machine", "property": "sio-vclock-offset-ns",
                                              "value": gate["darwin_ns_at_ap_power_on"]})
        HOST.boundary(None, result["vclock_ns"].get("ap", 0))
        while True:
            if flags["signal"]:
                result["reason"] = "signal"
                break
            if time.monotonic() > end_wall:
                result["reason"] = "wall"
                break
            running = running_members(True)
            batched = (fast is not None and result["drift_policy"] == "adaptive"
                       and result["spi0_policy"] == result["sio_policy"] == "boundary-apply")
            if batched:
                due = flags["keys"].next_ns() if flags.get("keys") is not None else None
                until = min(ns for ns in (budget_ns, due, a6700_boot_ckpt.SAVE_NS if boot is not None and boot.save else None)
                            if ns is not None)
                reply = fast.batch(result, until, quantum, last_sio_ns, last_mem, last_counts)
                if reply["reason"] == "machine":
                    raise TimebaseError(reply["detail"])
                if reply["reason"] not in ("batch", "prsnt"):
                    result["reason"], result["detail"] = reply["reason"], reply["detail"]
                    break
                quantum = result["quantum_ns"] = reply["quantum"]
                last_epoch += reply["boundaries"]
                last_sio_ns = reply["last_sio"] if reply["last_sio"] >= 0 else None
                for name in ("ap", "cp", "dw"):
                    last_counts[name]["spi0"] = dict(zip(("tx", "rx"), reply[f"last_{name}"]))
                last_counts["ap"]["sio"] = dict(zip(("tx", "rx"), reply["last_sio_ap"]))
                last_mem = dict(zip((f"{n}.{k}" for n in ("ap", "cp") for k in MEM_PAIR_KEYS), reply["last_mem"]))
                ok = True
            elif result["stagger"] is None:
                ok = ap_epoch(clients, procs, gate, result, cp_parallel=True)
            else:
                ok = ap_epoch(clients, procs, gate, result, cp_parallel=False) and \
                    staggered_tail(clients, procs, last_epoch, result, gate)
            if not ok:
                break
            if not batched:
                darwin_boundary(clients, procs, gate)    # plan AR: after the AP and the CP, whose frames Darwin followed at their cuts
            seen, samples = read_stops(clients, names)
            raw_epochs = {n: v[0] for n, v in seen.items()}
            raw_vclocks = {n: v[1] for n, v in seen.items()}
            epochs, vclocks = power_on_offsets(raw_epochs, raw_vclocks, gate)
            result["epoch"] = raw_epochs["ap"]
            result["vclock_ns"] = raw_vclocks
            result["history"] = (result["history"] + [{"epochs": raw_epochs, "vclock_ns": raw_vclocks,
                                                       "status": {n: v[2] for n, v in seen.items()}}])[-4:]
            if len(set(epochs.values())) != 1:
                result["reason"], result["detail"] = "skew", f"epochs differ: {epochs}"
                break
            skew = max(vclocks.values()) - min(vclocks.values())
            result["max_skew_ns"] = max(result["max_skew_ns"], skew)
            if not within_stop_grain(vclocks):
                result["reason"], result["detail"] = "skew", f"virtual clocks differ at a boundary: {vclocks}"
                break
            paused = {n: v[2] for n, v in seen.items() if v[2] != "paused"}
            if paused:
                result["reason"], result["detail"] = "status", f"not paused at a boundary: {paused}"
                break
            if result["spi0_policy"] is None:      # P.2.2: the binary decides once, at the first boundary
                result["spi0_policy"] = spi0_policy(read_boundaries(clients, SPI0_ENDS))
                print(f"a6700 power-on: spi0 policy {result['spi0_policy']} "
                      + ("(boundary JSON has the queued counter: SPI0 frames apply at the boundary)"
                         if result["spi0_policy"] == "boundary-apply"
                         else "(boundary JSON has no queued counter: today's on-arrival delivery)"),
                      file=sys.stderr, flush=True)
            if result["spi0_policy"] == "boundary-apply" and spi0_drain_due(running):
                # P.2.1: the apply loop runs before the quantum is set and before cont, while all members are paused
                drained = drain_spi0(clients, first=samples)
                samples.update(drained["samples"])
                result["apply_total"] += drained["iterations"]
                result["apply_max"] = max(result["apply_max"], drained["iterations"])
                result["drain_host_s_max"] = max(result["drain_host_s_max"], drained["host_s"])
                if drained["timed_out"]:
                    result["reason"] = "link-drain-timeout"
                    result["detail"] = (f"SPI0 link not drained within {DRAIN_HOST_S:.0f} s host time at boundary "
                                        f"{epochs['ap']}: counts {drained['counts']}")
                    break
            # With both links applied at the boundary, nothing is in flight once the SPI0 drain is done and the SIO
            # drain passes (the AP issues PCIe MEM traffic only while it runs), so the last sample per machine serves the SIO
            # check, the PCIe read and the frame counters; a SIO drain that needs a second poll reads afresh below.
            merged = (samples
                      if result["spi0_policy"] == "boundary-apply" and result["sio_policy"] == "boundary-apply" else None)
            if result["sio_policy"] == "boundary-apply":      # plan U.2 / Y follow-up: no frame event is due before the boundary
                drained = drain_sio(clients, pre=False, first=merged)
                if drained["polls"] > 1:
                    merged = None
                result["sio_drain_host_s_max"] = max(result["sio_drain_host_s_max"], drained["host_s"])
                result["sio_counters"] = drained["counts"]
                if drained["timed_out"]:
                    result["reason"] = "link-drain-timeout"
                    result["detail"] = (f"SIO link not drained within {DRAIN_HOST_S:.0f} s host time at boundary "
                                        f"{epochs['ap']}: counts {drained['counts']}")
                    break
            result["boundaries"] = epochs["ap"]
            HOST.boundary(None if batched else quantum, vclocks["ap"])
            by_quantum = result["epochs_by_quantum"]
            by_quantum[str(quantum)] = by_quantum.get(str(quantum), 0) + epochs["ap"] - last_epoch
            last_epoch = epochs["ap"]
            samples = merged or read_boundaries(clients, ("ap", "cp"))
            pcie = pcie_boundary(samples["ap"], samples["cp"])
            result["pcie_mem"] = pcie
            if result["stagger"] is None and stagger_due(pcie):
                result["stagger"] = {"from_epoch": epochs["ap"], "epochs": 0}
                print(f"a6700 power-on: staggered epochs from boundary {epochs['ap']} (CP PRSNT driven high, plan R.1): "
                      "AP and Darwin run first, the AP's posted writes drain, then the CP runs",
                      file=sys.stderr, flush=True)
            elif result["stagger"] is not None:
                result["stagger"]["epochs"] = epochs["ap"] - result["stagger"]["from_epoch"]
            if supply_cut((merged or read_boundaries(clients, ("dw",)))["dw"]):
                result["reason"] = "powered-off"         # Darwin cut the rails: nothing runs after this
                break
            if vclocks["ap"] >= budget_ns:
                if merged and result["drift_policy"] == "adaptive":
                    result["frame_counts"] = {n: frame_counts_from_boundary(text) for n, text in merged.items()}
                result["reason"] = "budget"
                break
            if flags.get("keys") is not None:      # plan AT: queued key requests are taken only here, all paused
                flags["keys"].boundary(epochs["ap"], raw_vclocks["ap"], clients["ap"], clients["dw"],
                                       clients["cp"])
            if result["drift_policy"] == "adaptive":
                # All machines are paused here, so the new quantum is set before cont and applies from the
                # next epoch (a6700-timebase.h, timebase-quantum-ns setter).
                counts = {n: frame_counts_from_boundary(text)
                          for n, text in (merged or read_boundaries(clients, names)).items()}
                if None in counts.values():
                    result["drift_policy"] = "fixed-fallback"
                    result["drift_note"] = ("timebase-boundary has no spi0/sio counters (a binary before "
                                            f"J.2): the fixed quantum {QUANTUM_NS} ns is kept")
                else:
                    result["frame_counts"] = counts
                    spi0_moved, sio_moved = link_kinds_crossed(last_counts, counts)
                    if sio_moved:
                        last_sio_ns = vclocks["ap"]
                    sio_recent = last_sio_ns is not None and vclocks["ap"] - last_sio_ns <= SIO_RECENT_NS
                    mem_now = mem_counts(pcie)                                   # plan AC.2 / AM: both ends, both pairs
                    mem_moved = mem_crossed(last_mem, mem_now)
                    last_mem = mem_now or last_mem
                    if result["sio_policy"] == "boundary-apply":      # plan U.2.2
                        nxt = sio_quantum_ns(quantum, spi0_moved, sio_recent, Q_MAX_NS, mem_moved)
                    elif result["spi0_policy"] == "boundary-apply":
                        nxt = spi0_quantum_ns(quantum, spi0_moved, sio_moved, QUANTUM_NS, Q_MAX_NS, mem_moved)
                    else:
                        nxt = next_quantum_ns(quantum, link_crossed(last_counts, counts), QUANTUM_NS, Q_MAX_NS)
                    last_counts = counts
                    nxt = line_quantum_ns(nxt, result.get("cp_frame_ns"), vclocks["cp"])
                    if nxt != quantum:
                        set_quantum(clients, names, nxt)
                        quantum = nxt
                        result["quantum_ns"] = quantum
            if (boot is not None and boot.save and vclocks["ap"] >= a6700_boot_ckpt.SAVE_NS
                    and links_quiet(read_boundaries(clients, names))):       # else at the next boundary
                if fast is not None:
                    fast.leave()
                boot.store(qmp, run, {"result": result, "quantum": quantum, "last_sio_ns": last_sio_ns, "last_mem": last_mem,
                                      "last_epoch": last_epoch, "last_counts": last_counts}, vclocks["ap"], flags.get("keys"))
            # Plan U.2: the next epoch's continues are issued by ap_epoch (the AP first, Darwin after it, the CP as staggered)
    except (TimebaseError, QmpClosed, MachineExit, OSError) as exc:
        result["reason"], result["detail"] = "machine", str(exc)
        # J.2: the AP's SIO master stops the VM on a link failure; its log names the stop, so it is not a
        # timebase or machine fault.
        # Plan U.1.2 / U.2: Darwin names its own stamped-link stop (sio-stale-answer, ...); the AP then sees its peer close.
        boundary_stop = sio_boundary_stop(run)
        sio_line = sio_stop_line(ap_log_text(run))
        if boundary_stop is not None:
            result["reason"], result["detail"] = boundary_stop
        elif sio_line:
            # plan AV: a CP line applied more than one tick after its frame is its own named stop
            result["reason"], result["detail"] = ("link-line-late" if "link-line-late" in sio_line else "sio-timeout"), sio_line
    # Plan Q.3.2 / Q.4: the AP's PCIe MEM fail-stops name themselves in its log (the stop, not a timebase fault).
    pcie_stop = pcie_mem_stop(ap_log_text(run))
    if pcie_stop is not None and result["reason"] != "sio-timeout":
        result["reason"], result["detail"] = pcie_stop
    return result


def collect_stop(clients: dict, run: Path, errors: list[str]) -> dict:
    """At the stop: each machine's counters, then the state dumps (the AP eSRAM and log window, the Darwin SRAM)."""
    state = {}
    for name in MACHINES:
        try:
            state[name] = {"status": clients[name].status(), "icount": clients[name].icount()}
        except (TimebaseError, QmpClosed, OSError) as exc:
            state[name] = {"error": str(exc)}
            errors.append(f"{name} counters: {exc}")
    # QMP pmemsave (val, size, filename): the HMP form would read the unquoted path as an expression.
    dumps = {
        "ap": [("pmemsave", {"val": ESRAM_BASE, "size": ESRAM_SIZE, "filename": str(run / "ap-esram-end.bin")}, None),
               ("human-monitor-command", {"command-line": "info registers -a"}, run / "ap-regs.txt"),
               ("pmemsave", {"val": KLOG_RING, "size": KLOG_SIZE, "filename": str(run / "ap-klog.bin")}, None)],
        "cp": [("human-monitor-command", {"command-line": "info registers -a"}, run / "cp-regs.txt")],
        "dw": [("pmemsave", {"val": DW_SRAM[0], "size": DW_SRAM[1], "filename": str(run / "dw-sram.bin")}, None)],
    }
    for name, commands in dumps.items():
        for command, args, out_file in commands:
            try:
                reply = clients[name].command(command, args)
                if out_file is not None:
                    out_file.write_text(reply, encoding="utf-8")
            except (TimebaseError, QmpClosed, OSError) as exc:
                errors.append(f"{name} {command} {args}: {exc}")
    return state


def loader_report(run: Path) -> dict:
    report = {"step_table": "step table not populated", "table_stop": None, "table_at": None, "steps": [],
              "failure": None, "log_lines": 0, "log_tail": [], "ring_at": "0x%08x" % LOG_WINDOW[0],
              "ring_header": None}
    esram = run / "ap-esram-end.bin"
    window = b""
    if esram.is_file():
        dump = esram.read_bytes()
        parsed = parse_steps(dump)
        report.update(step_table=parsed["status"], table_stop=parsed["stop"], steps=parsed["steps"],
                      table_at=parsed["table_at"])
        # The log ring is a slice of the eSRAM dump (no separate pmemsave); ap-log-window.bin keeps its name.
        start = LOG_WINDOW[0] - ESRAM_BASE
        window = dump[start:start + LOG_WINDOW[1]]
        (run / "ap-log-window.bin").write_bytes(window)
        if len(dump) >= start + RING_HEADER_BYTES:
            words = struct.unpack_from("<%dI" % (RING_HEADER_BYTES // 4), dump, start)
            report["ring_header"] = ["0x%08x" % word for word in words]
    lines = log_strings(window)
    (run / "loader-log.txt").write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    report["log_lines"] = len(lines)
    report["log_tail"] = lines[-40:]
    report["failure"] = first_failure(lines, report["steps"])
    return report


def kernel_log_report(run: Path) -> dict:
    """The camera kernel's klog ring from ap-klog.bin (plan M). "empty" with a reason when there is no log:
    no-dump (the pmemsave failed), bad-dump (short file), all-zero (the ring was never written), no-klog-magic
    (a wrong ring address or the kernel has not started) or no-text (the header length is 0). A wrong address
    is therefore not reported as a plain empty log."""
    ring_at = "0x%x" % KLOG_RING
    dump_file = run / "ap-klog.bin"
    if not dump_file.is_file():
        return {"status": "empty", "reason": "no-dump", "ring_at": ring_at}
    blob = dump_file.read_bytes()
    if len(blob) != KLOG_SIZE:
        return {"status": "empty", "reason": "bad-dump", "ring_at": ring_at, "bytes_read": len(blob)}
    header = ["0x%08x" % word for word in struct.unpack_from("<3I", blob, 0)]
    if not any(blob):
        return {"status": "empty", "reason": "all-zero", "ring_at": ring_at, "header": header}
    if blob[:4] != b"klog":
        return {"status": "empty", "reason": "no-klog-magic", "ring_at": ring_at, "header": header}
    length = struct.unpack_from("<I", blob, 4)[0]
    data = blob[KLOG_HEADER_BYTES:]
    # A length beyond the data area means the ring has wrapped; its line order is then rotated [U], so the whole
    # data area is kept as-is.
    wrapped = length > len(data)
    text_bytes = data if wrapped else data[:length]
    nul = data.find(b"\0")
    # Latin-1 maps every byte to one character. The file gets the ring bytes themselves, with no newline translation.
    decoded = text_bytes.decode("latin-1")
    (run / "ap-klog.txt").write_bytes(text_bytes)
    lines = [ln for ln in (s.replace("\0", "") for s in decoded.splitlines()) if ln]
    last_ts = None
    for ln in reversed(lines):
        match = KLOG_TS_RE.match(ln)
        if match:
            last_ts = float(match.group(1))
            break
    if not lines:
        return {"status": "empty", "reason": "no-text", "ring_at": ring_at, "header": header}
    return {"status": "ok", "ring_at": ring_at, "header": header, "bytes": len(text_bytes), "lines": len(lines),
            "last_timestamp_s": last_ts, "tail": lines[-KLOG_TAIL_LINES:], "wrapped": wrapped,
            "length_field": length, "text_to_first_nul": len(data) if nul < 0 else nul}


def recheck_inputs(inputs: list[dict]) -> dict:
    """Re-hash every input after the run (the dumps are read-only; the guest writes only the qcow2 overlay).
    Any size or SHA-256 difference from the manifest fails the run."""
    changed = []
    for item in inputs:
        try:
            size = item["abs"].stat().st_size
            sha = sha256_file(item["abs"])
        except OSError as exc:
            changed.append({"name": item["name"], "error": str(exc)})
            continue
        if size != item["bytes"] or sha != item["sha256"]:
            changed.append({"name": item["name"], "bytes": size, "sha256": sha, "expected": item["sha256"]})
    return {"checked": [item["name"] for item in inputs], "changed": changed, "ok": not changed}


def write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")


def now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


# ---- boundary control channel ---------------------------------------------------------------------

#: The launcher's listening socket for the machines' boundary control channels (emulators a6700-tbctl.h).
CTL_SOCK = "ctl.sock"
RESUMED_UNIMP = "ap-unimp.resumed.log"
BOUNDARY_CHANNELS = ("fast", "ctl", "qmp")
FAST_FILE = "boundary.shm"


def arm_boundary_channel(qmp: dict, run: Path, mode: str) -> tuple[dict, dict, socket.socket | None]:
    """The clients the lockstep drives and the channel record. mode "fast" (default) and "ctl": every machine connects its
    timebase-ctl to <run>/ctl.sock while paused, and the boundary requests use that channel; a binary without the
    property keeps QMP (recorded with the reason). Any other failure (a refused property, no connection, a wrong
    hello) is a refusal, never a silent fallback. mode "qmp" is the =off control: QMP only, as before.
    "fast" also needs the machines' timebase-fast; a binary without it is driven as "ctl"."""
    if mode == "qmp":
        return dict(qmp), {"mode": "qmp", "reason": "--boundary-channel qmp"}, None
    path = run / CTL_SOCK
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(str(path))
    listener.listen(len(MACHINES))
    clients: dict = {}
    try:
        for name in MACHINES:
            try:
                qmp[name].command("qom-set", {"path": "/machine", "property": "timebase-ctl",
                                              "value": f"connect:{path}"})
            except TimebaseError as exc:
                if not clients and "timebase-ctl" in str(exc) and "not found" in str(exc):
                    listener.close()
                    return dict(qmp), {"mode": "qmp", "reason": "the binary has no timebase-ctl"}, None
                raise
            clients[name] = CtlClient.accept(listener, qmp[name], name, f"{MACHINE_TYPE[name]}-machine")
    except BaseException:
        for client in clients.values():
            client.close()
        listener.close()
        raise
    record = {"mode": mode, "socket": str(path)}
    if mode == "fast":
        try:
            qmp["dw"].command("qom-get", {"path": "/machine", "property": "timebase-fast"})
        except TimebaseError:
            record.update(mode="ctl", reason="the binary has no timebase-fast")
    return clients, record, listener


def remove_path(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def start_machines(run: Path, argv: dict, props: dict, resume: bool, procs: dict, logs: dict, qmp: dict) -> None:
    """Start the three paused machines (Darwin, CP, AP; each waits for the sockets it connects to) and their QMP clients.
    resume: the logs already hold the stored boot; the machines append to them, and QEMU's -D log (always written from
    its start) goes to a second file that is joined at the end of the run."""
    for sock in ("dw.sock", "dwcp.sock", "spi0.sock", *(f"qmp-{n}.sock" for n in MACHINES)):
        (run / sock).unlink(missing_ok=True)
    for name in MACHINES:
        for sock in (("dwcp.sock",) if name == "cp" and "cp-sio-link-chardev" in props["cp"] else
                     ("dw.sock", "spi0.sock") if name == "ap" else ()):
            deadline = time.monotonic() + CONNECT_S
            while not (run / sock).exists() and time.monotonic() < deadline:
                time.sleep(0.05)
        args = argv[name]
        if resume:
            args = [a.replace("/ap-unimp.log", f"/{RESUMED_UNIMP}") for a in args]
        logs[name] = open(run / f"{name}.log", "ab")
        procs[name] = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=logs[name],
                                       stderr=subprocess.STDOUT, **a6700_run._detach_kwargs())
    for name in MACHINES:
        qmp[name] = QmpClient(run / f"qmp-{name}.sock", name)
        qmp[name].connect(time.monotonic() + CONNECT_S)


def join_resumed_log(run: Path) -> None:
    """The -D log of a resumed run goes behind the stored boot's."""
    tail = run / RESUMED_UNIMP
    if tail.is_file():
        with open(run / "ap-unimp.log", "ab") as out, open(tail, "rb") as src:
            shutil.copyfileobj(src, out)
        tail.unlink()


# ---- command ---------------------------------------------------------------------------------------

def cmd_power_on(args: argparse.Namespace) -> int:
    emu = emulator_dir("qemu-a6700")
    started = now_utc()
    wall_start = time.monotonic()
    try:
        binary = resolve_binary(emu)
        input_overrides = parse_input_overrides(os.environ.get("A6700_INPUT_OVERRIDE", ""))
        if input_overrides:
            print("a6700 power-on: DEVELOPER-ONLY A6700_INPUT_OVERRIDE active: "
                  + ", ".join(f"{role} -> {key}" for role, key in input_overrides.items()), file=sys.stderr)
        inputs = a6700_inputs.boot_inputs(verify=True, overrides=input_overrides)
        overrides = parse_sets(args.set)
        by_name = {item["name"]: item for item in inputs}
        check_emmc_composition(by_name["emmc_boot0"]["bytes"], by_name["emmc_boot1"]["bytes"], RPMB_BYTES,
                               by_name["emmc_user"]["bytes"], default_user="emmc_user" not in input_overrides)
        try:
            key_script = a6700_keys.parse_script(Path(args.keys).read_text(encoding="utf-8")) if args.keys else []
        except (OSError, ValueError) as exc:
            raise PowerOnError(f"--keys {args.keys}: {exc}") from None
        storage_from = earlier_storage(args.storage_from, input_overrides) if args.storage_from else None
        run = make_run_dir(args.run_dir)
    except (PowerOnError, a6700_inputs.InputError) as exc:
        print(f"a6700 power-on: refused: {exc}", file=sys.stderr)
        return 2

    paths = {"ap_bootrom": by_name["ap_bootrom"]["abs"], "cp_bootrom": by_name["cp_bootrom"]["abs"],
             "darwin_fw": by_name["darwin_fw"]["abs"]}
    props = rom_props({k: str(v) for k, v in paths.items()})
    if key_script:
        props["ap"]["ap-keys-live"] = a6700_keys.AP_CHARDEV
    webui_off = a6700_webui_hook.disabled_reason(args.no_webui)
    if webui_off is None:    # plan AT: web UI by default; the AP gets its key chardev and the scanout tap
        # THE panel picture is the CP's (cp-panel: the VPH buffer the CP latched), written to <run>/scanout, the
        # directory the web UI and the summaries read.  The AP's GPE draw tap is a debug source in its own directory.
        (run / "scanout").mkdir(exist_ok=True)
        (run / "scanout-gpe0").mkdir(exist_ok=True)
        props["cp"]["scanout-dir"] = f"{run}/scanout"
        props["ap"].update({"ap-keys-live": a6700_keys.AP_CHARDEV, "scanout-dir": f"{run}/scanout-gpe0",
                            "scanout-max-frames": "512"})
    try:
        sd_card = sd_card_setup(args.sd_card, run, props)
    except PowerOnError as exc:
        print(f"a6700 power-on: refused: {exc}", file=sys.stderr)
        return 2
    for name, key, value in overrides:
        if sd_card and (name, key) == ("dw", "darwin-pins"):      # other pins must not drop the card
            value = f"{SD_CARD_DARWIN_PIN}/{value}"
        props[name][key] = value
    if props["cp"].get("cp-sio-link") == "off":      # plan AR: no second link without the option
        props["cp"].pop("cp-sio-link-chardev")
        props["dw"].pop("darwin-link-cp")
    if props["ap"].get("spi0-boundary-apply") != props["cp"].get("spi0-boundary-apply"):
        print("a6700 power-on: refused: spi0-boundary-apply must be the same on ap and cp (the SPI0 link is "
              "applied at the boundary on both ends or on neither)", file=sys.stderr)
        return 2
    if props["ap"].get("sio-boundary-apply") != props["dw"].get("sio-boundary-apply"):
        print("a6700 power-on: refused: sio-boundary-apply must be the same on ap and dw (the SIO link is stamped on both "
              "ends or on neither; HELLO version 2 vs 1)", file=sys.stderr)
        return 2
    specs = window_trace_specs(args)
    window: dict[str, str] = {}
    scene_helper = None          # --scene webcam: the helper program; it runs while the machines do
    if args.scene == "webcam":
        try:
            scene_helper = a6700_scene.build(emu)
        except (a6700_scene.SceneError, OSError) as exc:
            print(f"a6700 power-on: refused: {exc}", file=sys.stderr)
            return 2
        props["cp"]["cp-scene-file"] = f"{run}/scene.rgb"
    window_lib = None
    if specs or args.window_trace_lib is not None:
        try:
            if not specs:
                raise PowerOnError("--window-trace-lib needs --window-trace or --window-trace-{ap,cp,dw}")
            window_lib = window_trace_lib(args.window_trace_lib)
            window = window_trace_plugins(specs, window_lib, run)
        except PowerOnError as exc:
            print(f"a6700 power-on: refused: {exc}", file=sys.stderr)
            return 2
    head = binary["emulators_commit"]
    c12 = head[:12] + ("-dirty" if binary["emulators_dirty"] else "")
    build_id = binary["build_id"] or f"dev-override:{binary['sha256'][:8]}"
    line = start_line(c12, build_id, inputs, run, input_overrides) + f" order={POWER_ORDER}"
    print(line, flush=True)
    (run / "start.txt").write_text(line + "\n", encoding="utf-8")

    # eMMC: boot0 and boot1 (4 MiB each), then the user area; the inputs are read-only, the qcow2 takes writes.
    # Plan C: QEMU's order boot0 | boot1 | rpmb | user. The RPMB extent is a zero file in the run dir [A]
    # (RPMB content is authenticated and not dumpable); the inputs are only read, through the qcow2 backing.
    (run / "rpmb-zero.bin").write_bytes(bytes(RPMB_BYTES))
    extents = [(str(by_name["emmc_boot0"]["abs"]), sectors_of(by_name["emmc_boot0"]["bytes"])),
               (str(by_name["emmc_boot1"]["abs"]), sectors_of(by_name["emmc_boot1"]["bytes"])),
               (str(run / "rpmb-zero.bin"), sectors_of(RPMB_BYTES)),
               (str(by_name["emmc_user"]["abs"]), sectors_of(by_name["emmc_user"]["bytes"]))]
    (run / "emmc.vmdk").write_text(vmdk_descriptor(extents), encoding="utf-8")
    # The storage images of the run (name: what it is based on); the bases are only read.
    overlays = {"emmc.qcow2": (storage_from, "qcow2") if storage_from else (run / "emmc.vmdk", "vmdk")}
    storage = {}
    try:
        if storage_from:
            storage["from"] = [a6700_inputs.content_sha(p) for p in a6700_boot_ckpt.storage_files(storage_from)]
        if sd_card:
            overlays[SD_OVERLAY_NAME] = (Path(sd_card["image"]), "raw")
            storage["sd_card"] = sd_card["sha256"] = a6700_inputs.content_sha(Path(sd_card["image"]))
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"a6700 power-on: refused: the storage cannot be read: {exc}", file=sys.stderr)
        return 2

    camera = None            # it ends by itself when this process does
    if scene_helper:         # before the machines: no camera, no run
        try:
            camera = a6700_scene.start(scene_helper, run / "scene.rgb")
        except (a6700_scene.SceneError, OSError) as exc:
            print(f"a6700 power-on: refused: {exc}", file=sys.stderr)
            return 2
    # A host picture is not guest state: such a run neither loads nor stores a boot checkpoint.
    host_scene = props["cp"].get("cp-scene-file")
    boot_mode = "real" if host_scene else args.boot
    argv = {name: machine_argv(binary["path"], name, run, props[name], window.get(name),
                               sd_card=sd_card is not None and name == "ap") for name in MACHINES}
    summary = {"schema": SCHEMA, "started_utc": started, "run_dir": str(run), "host": platform.platform(),
               "budget_s": args.budget, "max_wall_s": args.max_wall, "overrides": overrides,
               "input_overrides": input_overrides, "sd_card": sd_card,
               "storage_from": str(storage_from) if storage_from else None,
               "binary": binary, "start_line": line, "snapshot_blockers": ["no snapshots on the ROM path "
                                                                            "(accepted for now)"],
               "inputs": [{k: (str(v) if k == "abs" else v) for k, v in item.items()} for item in inputs],
               "machines": {}, "errors": []}
    blocker = ("the instruction trace has a time window that begins before the checkpoint"
               if boot_mode == "auto" and window_starts_early(specs) else None)
    boot = a6700_boot_ckpt.BootCheckpoint(
        boot_mode, a6700_boot_ckpt.key_parts(binary["sha256"], argv, run, inputs, key_script, args.boundary_channel, storage),
        key_script, int(args.budget * 1_000_000_000), blocker, observed=bool(window))
    if window:
        summary["window_trace"] = {"lib": str(window_lib), "sha256": sha256_file(window_lib), "plugin": window}
    errors: list[str] = summary["errors"]
    procs: dict[str, subprocess.Popen] = {}
    logs: dict[str, object] = {}
    qmp: dict[str, QmpClient] = {}
    clients: dict = {}           # the drive clients: CtlClient (boundary control channel) or the QmpClient
    listener = None
    flags = {"signal": False, "keys": None}
    webui = None

    def on_signal(signum, _frame):
        flags["signal"] = True

    old = {s: signal.signal(s, on_signal) for s in (signal.SIGINT, signal.SIGTERM)}
    result: dict = {}
    state: dict = {}
    setup_s = lockstep_s = None
    cpu_s: dict = {}
    try:
        if webui_off is None or key_script:
            flags["keys"] = a6700_keys.KeyServer(run, key_script)
        if webui_off is None:
            webui = a6700_webui_hook.start(run, side="power-on", no_webui=False, keys_socket=flags["keys"].path)
            summary["webui"] = {"url": webui.url, "skipped": webui.skipped, "keys_socket": str(flags["keys"].path)}
        else:
            summary["webui"] = {"url": None, "skipped": webui_off}
        resumed = None

        def back_to_rom(why: str) -> None:
            """The stored boot is refused, before or after the machines started: the run directory as for a real boot."""
            boot.refused(why)
            for name in MACHINES:
                if name in procs:
                    stop_machine(procs[name])
                    qmp[name].close()
                    logs[name].close()
                if (run / f"{name}.log").exists():
                    (run / f"{name}.log").rename(run / f"{name}.refused.log")
            for name in a6700_boot_ckpt.CLONED:
                remove_path(run / name)
            for name in ("scanout", "scanout-gpe0") if webui_off is None else ():
                (run / name).mkdir()

        while True:
            print(f"a6700 power-on: {boot.describe()}", file=sys.stderr, flush=True)
            if boot.resume:
                try:
                    boot.place(run, overlays)
                except a6700_boot_ckpt.CheckpointRefused as exc:
                    back_to_rom(str(exc))
                    continue
                if flags["keys"] is not None:       # those events are in the stored boot
                    flags["keys"].script = [ev for ev in key_script if ev[0] * 1_000_000 > boot.meta["ap_ns"]]
            else:
                if flags["keys"] is not None:
                    flags["keys"].script = list(key_script)
                for name, (base, form) in overlays.items():
                    subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-b", str(base), "-F", form,
                                    str(run / name)], check=True)
            start_machines(run, argv, props, boot.resume, procs, logs, qmp)
            missing = None
            if boot.resume or boot.save:
                missing = a6700_boot_ckpt.wait_links(run, "darwin-link-cp" in props["dw"])
            if not boot.resume:
                if boot.save and missing:
                    boot.save, boot.reason = False, f"{boot.reason}; none will be stored: {missing}"
                elif boot.save:
                    boot.base(qmp)
                break
            try:
                if missing:
                    raise a6700_boot_ckpt.CheckpointRefused(f"links not up: {missing}")
                resumed = boot.load(qmp)
                break
            except (a6700_boot_ckpt.CheckpointRefused, OSError, ValueError) as exc:
                back_to_rom(str(exc))
        summary["boot"] = boot.report()
        if window:
            summary["window_trace"]["from_ap_ns"] = summary["boot"]["from_ap_ns"]
        clients, summary["boundary_channel"], listener = arm_boundary_channel(qmp, run, args.boundary_channel)
        print(f"a6700 power-on: boundary channel {summary['boundary_channel']['mode']}"
              + (f" ({summary['boundary_channel']['reason']})" if "reason" in summary["boundary_channel"] else ""),
              file=sys.stderr, flush=True)
        end_wall = time.monotonic() + args.max_wall
        setup_s = time.monotonic() - wall_start
        result = lockstep(clients, procs, int(args.budget * 1_000_000_000), end_wall, flags, run,
                          boot, qmp, resumed,
                          FastBoundaries(clients, run) if summary["boundary_channel"]["mode"] == "fast" else None)
        lockstep_s = time.monotonic() - wall_start - setup_s
        cpu_s = process_cpu_s(procs)
        print(f"lockstep: reason={result['reason']} epoch={result.get('epoch')} "
              f"detail={result.get('detail', '')}", file=sys.stderr, flush=True)
        # Every member is paused at a boundary when the barrier ended on the budget; anything else pauses them now.
        to_stop = () if result["reason"] == "budget" else MACHINES
        for name in to_stop:
            try:
                qmp[name].command("stop")
            except (TimebaseError, QmpClosed, OSError) as exc:
                errors.append(f"{name} stop: {exc}")
        state = collect_stop(qmp, run, errors)
    except (TimebaseError, QmpClosed, MachineExit, OSError) as exc:
        result["reason"] = result.get("reason") or "machine"
        errors.append(f"startup or drive: {exc}")
    finally:
        for name in MACHINES:
            if name in qmp and qmp[name].sock is not None:
                try:
                    qmp[name].command("quit")
                except (TimebaseError, QmpClosed, OSError):
                    pass
        for name in MACHINES:
            if name in procs:
                stop_machine(procs[name])
            if name in logs:
                logs[name].close()
        # The control channels close after the machines are gone: an EOF while a machine runs would log a line.
        for client in clients.values():
            if isinstance(client, CtlClient):
                client.close()
        if listener is not None:
            listener.close()
        if camera is not None:
            a6700_scene.stop(camera, run / "scene.rgb")
        if flags["keys"] is not None:
            flags["keys"].close()
        for s, handler in old.items():
            signal.signal(s, handler)
        join_resumed_log(run)

    for name in MACHINES:
        text = (run / f"{name}.log").read_text(encoding="utf-8", errors="replace") if (run / f"{name}.log").is_file() else ""
        options = [ln for ln in text.splitlines() if ln.startswith("a6700-options:")]
        summary["machines"][name] = {"type": MACHINE_TYPE[name], "argv": argv[name],
                                     "options_line": options[-1] if options else None,
                                     "exit_status": procs[name].returncode if name in procs else None,
                                     "state": state.get(name)}
    ap_ns = result.get("vclock_ns", {}).get("ap")
    pcie = result.get("pcie_mem") or {}
    boundary_apply = result.get("spi0_policy") == "boundary-apply"
    summary["timebase"] = {"quantum_ns": QUANTUM_NS, "drift_policy": result.get("drift_policy"),
                           "q_min_ns": QUANTUM_NS, "q_max_ns": Q_MAX_NS,
                           "quantum_ns_at_stop": result.get("quantum_ns"),
                           "epochs_by_quantum_ns": result.get("epochs_by_quantum", {}),
                           "spi0_policy": result.get("spi0_policy"),
                           "q_spi_ns": Q_SPI_NS if boundary_apply else None,
                           "apply_iterations_total": result.get("apply_total", 0),
                           "apply_iterations_max_per_boundary": result.get("apply_max", 0),
                           "drain_host_s_max": round(result.get("drain_host_s_max", 0.0), 6),
                           "delivery": ("boundary-apply (SPI0), stamped boundary-apply (SIO)"
                                        if boundary_apply and result.get("sio_policy") == "boundary-apply" else
                                        "boundary-apply (SPI0), on-arrival (SIO)" if boundary_apply else "on-arrival"),
                           "delivery_note": ("SPI0 frames are applied only at the shared timebase boundaries "
                                             "(spi0-apply drain, plan P): SPI0 is deterministic across host loads. "
                                             "SIO frames are stamped (plan U.1): the AP stops at an SIO cut and Darwin "
                                             "applies each frame at its stamp, so the SIO path is paused-time too.")
                           if boundary_apply else
                           "frames are applied in the receiver's chardev read handler on arrival, "
                           "so the application time depends on host scheduling; runs are not "
                           "bit-identical across host loads",
                           "lockstep_members": list(LOCKSTEP),
                           "frame_counts_at_stop": result.get("frame_counts", {}),
                           "boundaries": result.get("boundaries", 0),
                           "max_skew_ns": result.get("max_skew_ns", 0), "epoch": result.get("epoch", 0),
                           "stagger": result.get("stagger") or {"from_epoch": None, "epochs": 0},
                           "pcie_mem": {"prsnt": pcie.get("prsnt"), "mem_window": pcie.get("mem_window"),
                                        "ap": pcie.get("ap"), "cp": pcie.get("cp"),
                                        "drain_host_s_max": round(result.get("pcie_drain_host_s_max", 0.0), 6)}}
    if "drift_note" in result:
        summary["timebase"]["drift_note"] = result["drift_note"]
    # Plan U: the stamped SIO link. stale-answer stops are expected to be 0; the invariant is stated in the code comment too.
    summary["timebase"]["sio"] = {"policy": result.get("sio_policy"), "cut_ns": Q_SIO_NS, "recent_ns": SIO_RECENT_NS,
                                  "cut_stops": result.get("sio_cuts", 0),
                                  "counters_at_stop": result.get("sio_counters", {}),
                                  "drain_host_s_max": round(result.get("sio_drain_host_s_max", 0.0), 6),
                                  "stale_answer_stops": 1 if result.get("reason") == "sio-stale-answer" else 0,
                                  "invariant": SIO_INVARIANT}
    summary["stop"] = {"reason": result.get("reason"), "detail": result.get("detail", ""),
                       "history": result.get("history", []),
                       "ap_guest_ns": ap_ns, "vclock_ns": result.get("vclock_ns", {}),
                       "icount": {n: (state.get(n) or {}).get("icount") for n in MACHINES}}
    # K.2: the gate record, the Darwin power word at the first MFS5 slave enable (Darwin log) and the I2C lines
    # (the 0x6B stand-in and the addressed devices), so the gate run reports them without a second read.
    dw_log = (run / "dw.log").read_text(encoding="utf-8", errors="replace") if (run / "dw.log").is_file() else ""
    dw_lines = dw_log.splitlines()
    summary["power_on"] = {"order": POWER_ORDER, **result.get("power_on", {}),
                           "mfs5_first_enable": next((ln for ln in dw_lines if "mfs5 CSIO slave armed #1" in ln),
                                                     None),
                           "i2c_lines": [ln for ln in dw_lines if "0x6B stand-in" in ln or "mfs3 address" in ln][:64]}
    summary["input_recheck"] = recheck_inputs(inputs)
    if not summary["input_recheck"]["ok"]:
        errors.append("input changed during the run: "
                      + ", ".join(c["name"] for c in summary["input_recheck"]["changed"]))
    summary["loader"] = loader_report(run)
    summary["kernel_log"] = kernel_log_report(run)
    # Plan C RPMB caveat: the AP runs with -trace sdcard_rpmb_*; the log backend writes the trace to the -D file
    # (ap-unimp.log), so both logs are read. Any RPMB block access is an OPEN FINDING (the model has no RPMB key).
    rpmb_lines: list[str] = []
    per_log: dict[str, int] = {}
    for log in (run / "ap-unimp.log", run / "ap.log"):
        hits = [ln for ln in (log.read_text(encoding="utf-8", errors="replace").splitlines() if log.is_file() else [])
                if any(event in ln for event in RPMB_EVENTS)]
        per_log[log.name] = len(hits)
        rpmb_lines += hits
    (run / "ap-rpmb-trace.log").write_text("\n".join(rpmb_lines) + ("\n" if rpmb_lines else ""), encoding="utf-8")
    summary["rpmb"] = {"trace": str(run / "ap-rpmb-trace.log"), "events": list(RPMB_EVENTS),
                       "lines_per_log": per_log, "guest_accesses": len(rpmb_lines),
                       "open_finding": bool(rpmb_lines)}
    summary["errors"] = errors
    summary["finished_utc"] = now_utc()
    summary["wall_host_s"] = round(time.monotonic() - wall_start, 3)
    # setup: inputs and process start; lockstep: Darwin's phase 1 and all epochs; teardown: dumps and reports.
    summary["host_time"] = {"setup_s": None if setup_s is None else round(setup_s, 3),
                            "lockstep_s": None if lockstep_s is None else round(lockstep_s, 3),
                            "teardown_s": None if lockstep_s is None else
                            round(summary["wall_host_s"] - setup_s - lockstep_s, 3),
                            "process_cpu_s": cpu_s, **HOST.report()}
    summary["boot"] = boot.report()
    write_json(run / "summary.json", summary)
    a6700_webui_hook.stop(webui)

    loader = summary["loader"]
    print(f"power-on: stop={summary['stop']['reason']} ap_guest_ns={ap_ns} "
          f"icount={summary['stop']['icount']} boundaries={summary['timebase']['boundaries']} "
          f"max_skew_ns={summary['timebase']['max_skew_ns']}")
    print(boot.describe())
    print(f"timebase: drift_policy={summary['timebase']['drift_policy']} "
          f"epochs_by_quantum_ns={summary['timebase']['epochs_by_quantum_ns']}")
    names = [s["name"] for s in loader["steps"]]
    if names:
        print(f"loader steps reached ({len(names)}, table at {loader['table_at']}, stop: {loader['table_stop']}): "
              + " | ".join(f"{s['step']}:{s['name']}" for s in loader["steps"]))
    else:
        print(f"loader steps: {loader['step_table']} (stop: {loader['table_stop']})")
    if loader["failure"]:
        f = loader["failure"]
        print(f"first failure: step {f['step']!r} code {f['code']} in: {f['line'][:160]}")
    else:
        print("first failure: none in the loader log (last recorded step: "
              f"{names[-1] if names else 'none'})")
    kl = summary["kernel_log"]
    if kl["status"] == "ok":
        # the last line is printed as it is: a printk line already starts with its own [timestamp]
        print(f"kernel log: {kl['lines']} lines, last {kl['tail'][-1][:160]}")
    else:
        print(f"kernel log: empty ({kl['reason']})")
    for err in errors:
        print(f"error: {err[:200]}", file=sys.stderr)
    print(f"wall: {summary['wall_host_s']} s host, boundaries={summary['timebase']['boundaries']} "
          f"spi0_policy={summary['timebase']['spi0_policy']} "
          f"apply_iterations_total={summary['timebase']['apply_iterations_total']}")
    print(f"summary: {run / 'summary.json'}")
    return 0 if summary["stop"]["reason"] in ("budget", "signal", "powered-off") and not errors else 1


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="python -m tools.research.a6700", description=__doc__.splitlines()[0],
                                 epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    po = sub.add_parser("power-on", help="boot the ROM path (Darwin, CP, AP) and run to the budget",
                        epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    po.add_argument("--run-dir", help="a fresh run directory (default artifacts/a6700-runs/p-<time>)")
    po.add_argument("--budget", type=float, default=DEFAULT_BUDGET_S,
                    help=f"AP guest seconds before the stop (default {DEFAULT_BUDGET_S})")
    po.add_argument("--boot", choices=("auto", "resume", "real"), default="auto",
                    help=f"auto (default): continue from the boot checkpoint of an earlier real boot with the same binary, "
                         f"options, inputs, storage and key script up to {a6700_boot_ckpt.SAVE_NS / 1e9:.0f} s, when there is one; "
                         f"otherwise boot from ROM and store one. A --window-trace then records only what follows the checkpoint "
                         f"(a traced boot stores none). resume: the same, also when the trace has a time window before the "
                         f"checkpoint. real: always boot from ROM, store nothing. The start, "
                         f"summary.json (boot) and the last lines say which way was used")
    po.add_argument("--max-wall", type=float, default=DEFAULT_MAX_WALL_S,
                    help=f"wall-clock backstop in seconds (default {DEFAULT_MAX_WALL_S})")
    po.add_argument("--boundary-channel", choices=BOUNDARY_CHANNELS, default="fast",
                    help="lockstep boundary transport: fast (default; the machines run batches of boundaries among "
                         "themselves, a6700-tbfast.h), ctl (every boundary from here over the timebase-ctl channel; also the "
                         "way of a binary without fast) or qmp (every request over QMP). The guest sees the same")
    po.add_argument("--no-webui", action="store_true",
                    help="no web UI, key socket or scanout tap (also A6700_WEBUI=0); the default starts the panel")
    po.add_argument("--keys", metavar="FILE", default=None,
                    help="key script: one '<AP guest ms> <key> press|release' or '<AP guest ms> <key> tap <hold_ms>' "
                         "per line, # comments; applied at lockstep boundaries, answers in <run>/keys.script.jsonl. "
                         "Keys: the names of the web panel (enter up down left right custom = AP wheel and C1; play menu "
                         "shutter-half af-on = Darwin pins; fn movie c2 c3 shutter-full eye = CP pins; state controls "
                         "mode-dial-{p,auto,a,s,m,mr1,mr2,mr3} lever-{photo,movie,sq} hinge-* take only 'press'). "
                         "Dials: 'dial-front +1', 'dial-rear -1', 'wheel -2' (detents, + = clockwise). Touch: "
                         "'touch X Y tap|press|move|release [tap hold ms]' on the 720x480 panel. "
                         "Works beside the web panel")
    po.add_argument("--set", action="append", default=[], metavar="{ap,cp,dw}:OPT=VAL",
                    help="override one option of a machine's ROM path (repeatable)")
    po.add_argument("--scene", choices=("pattern", "webcam"), default="pattern",
                    help="what the simulated sensor looks at: the test pattern (default) or this Mac's webcam "
                         "(macOS; always boots from ROM, not deterministic; the run directory keeps what the camera "
                         "model made of the pictures)")
    po.add_argument("--sd-card", metavar="IMAGE", default=None,
                    help="raw SD card image: the AP attaches a qcow2 overlay of it in the run directory (the file is "
                         "not changed) and Darwin reports the SD slot as occupied (darwin-pins=P3E:0); without the "
                         "option the slot is empty")
    po.add_argument("--storage-from", metavar="RUN", default=None,
                    help="continue on the internal storage of an earlier run directory: the new eMMC overlay is based "
                         "on RUN/emmc.qcow2 (RUN is only read). Without it the storage is the dumps")
    po.add_argument("--window-trace", metavar="ARGS", default=None,
                    help="load the log-only window_trace plugin on all three machines with these plugin arguments "
                         "(e.g. insn=LO-HI; side=ap/cp/darwin is added per machine unless ARGS names one). Each machine writes "
                         "<run>/window-trace/<machine> unless ARGS has out=")
    for name, label in (("ap", "AP"), ("cp", "CP"), ("dw", "Darwin")):
        po.add_argument(f"--window-trace-{name}", metavar="ARGS", default=None,
                        help=f"window_trace arguments for the {label} only (replaces --window-trace for that machine)")
    po.add_argument("--window-trace-lib", metavar="PATH", default=None,
                    help="the window_trace plugin (libwindow_trace.so or .dylib); default: the file "
                         "python -m tools.research.a6700_trace setup builds (A6700_TRACE_PLUGIN overrides it)")
    po.set_defaults(func=cmd_power_on)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
