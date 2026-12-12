"""Gate-progress watchdog for the ILCE-6700 (sony-a6700) QEMU boot chain.

A stalled chain is a chain of guest/emulator milestones that stops advancing:
the kernel boots, the shell comes up, the PCIe endpoint never enumerates, the
pciedma channel is never armed in time and the CP reply never arrives.  Waiting
for the wall timeout hides that for minutes, so this module names the first
milestone that misses its deadline.

Pure logic: no QEMU imports, no file, process or clock access, so every rule is
unit-tested with synthetic line sequences.  The runner feeds two streams and
they must stay distinguishable:

  - ``feed_uart``  lines from the guest serial log (``-serial file:uart0.log``).
    Kernel lines carry ``[  x.xxxxxx]`` guest timestamps that advance the clock.
  - ``feed_model`` lines from the machine model on QEMU stderr (``run.out``).
    They have no timestamp and are stamped at the latest known guest time.

Gates and deadlines (guest seconds, measured from the predecessor's stamp):

  gate            source  marker                                   deadline
  kernel-boot     uart    first "Linux version" or "[  x.xxxxxx]"  -
  shell-up        uart    "BusyBox v1.34.1"                        -
  pcie-bridge     uart    "PCI host bridge to bus 0000:00"         8.0 s after shell-up
  pcie-root-port  uart    "PCI bridge to [bus 01-ff]"              2.0 s after pcie-bridge
  pcie-endpoint   uart    "pci 0000:01:00.0"                       2.0 s after pcie-root-port
  cp-handshake    model   "handshake windows done"                 -
  pcieif-send     model   "doorbell toggle"                        240 s after cp-handshake
  dma-copy        model   "a6700-pciedma: first copy"              2.0 s after pcieif-send
  cp-reply        model   "a6700-cp: replied cmd 4"                2.0 s after dma-copy
  appfw-past-ufp  model   (none yet; configurable, open-ended)     -

The declared order is the dependency order, not necessarily the arrival order:
a healthy endpoint run logs the PCI host bridge and root port before the
BusyBox banner (initramfs modules probe before the shell).  Reached gates are
therefore reported in declared order, and a gate that never arrived counts as
missing only after its predecessor was reached and its deadline passed; gates
before it are assumed to have arrived too.

The table describes the endpoint chain (`pcie-ep=on,pciedma=on,cp-stub`): a run
with the endpoint model off legitimately never reaches pcie-endpoint/pcieif-send
and is reported stalled at the first missing PCI gate.

The co-sim track (``COSIM_GATES`` / ``cosim_gates()``) is the milestone table for
AP+CP co-sim runs (``--cp-link``), where the camera-app firmware boots instead of
an interactive shell and the stub-CP endpoint-chain model strings are never
printed: none of shell-up / the PCI kernel gates / cp-handshake / pcieif-send /
dma-copy / cp-reply ever fires in that configuration (E9850), so the boot-chain
list parks permanently at kernel-boot.  The co-sim track names the camera-app
milestones the co-sim actually reaches on the guest serial - kernel boot, the
first ``open screen:`` transition and the shooting screen - so the gate list stays
an applicable progress metric there.  The boot-chain table above is unchanged and
is still the table for standalone AP runs.

``verdict(guest_time)`` returns ``("running", gate, reason)`` or
``("stalled", gate, reason)``; ``to_dict()`` is the ``gates.json`` payload.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Mapping

# Guest timestamp on kernel serial lines: "[    0.005257]" (the shell banner and
# model lines carry none).  A line with this prefix is also a kernel-boot marker.
UART_TS = re.compile(r"^\[\s*(\d+\.\d+)\]")


@dataclass(frozen=True)
class Gate:
    """One milestone: its name, the stream that carries it and its markers."""

    name: str
    source: str  # "uart" (guest serial) or "model" (QEMU stderr)
    markers: tuple[re.Pattern[str], ...]


def _gate(name: str, source: str, *patterns: str) -> Gate:
    return Gate(name, source, tuple(re.compile(p) for p in patterns))


GATES: tuple[Gate, ...] = (
    _gate("kernel-boot", "uart", r"Linux version", UART_TS.pattern),
    _gate("shell-up", "uart", r"BusyBox v1\.34\.1"),
    _gate("pcie-bridge", "uart", r"PCI host bridge to bus 0000:00"),
    _gate("pcie-root-port", "uart", r"PCI bridge to \[bus 01-ff\]"),
    _gate("pcie-endpoint", "uart", r"pci 0000:01:00\.0", r"pci_ep_cp_probe"),
    _gate("cp-handshake", "model", r"a6700-cp: handshake windows done"),
    _gate("pcieif-send", "model", r"doorbell toggle"),
    _gate("dma-copy", "model", r"a6700-pciedma: first copy"),
    _gate("cp-reply", "model", r"a6700-cp: replied cmd 4"),
    _gate("appfw-past-ufp", "model"),
)

# gate -> (predecessor gate, allowed guest seconds after the predecessor stamp)
DEADLINES: dict[str, tuple[str, float]] = {
    "pcie-bridge": ("shell-up", 8.0),
    "pcie-root-port": ("pcie-bridge", 2.0),
    "pcie-endpoint": ("pcie-root-port", 2.0),
    "pcieif-send": ("cp-handshake", 240.0),
    "dma-copy": ("pcieif-send", 2.0),
    "cp-reply": ("dma-copy", 2.0),
}


def default_gates(appfw_markers: Iterable[str] = ()) -> tuple[Gate, ...]:
    """The declared gate table with optional appfw-past-ufp markers."""
    extra = tuple(re.compile(p) for p in appfw_markers)
    return tuple(Gate(g.name, g.source, extra) if g.name == "appfw-past-ufp" else g
                 for g in GATES)


# Co-sim milestone track (E9850): the AP+CP co-sim (``--cp-link``) boots the
# camera-app firmware, which prints no BusyBox banner, whose PCIe enumeration
# falls in the un-captured pre-serial window and whose cp-link peer never prints
# the stub-CP endpoint-chain model strings.  These are the guest-serial
# milestones the co-sim actually reaches; the boot-chain GATES are untouched.
COSIM_GATES: tuple[Gate, ...] = (
    _gate("kernel-boot", "uart", r"Linux version", UART_TS.pattern),
    _gate("app-first-screen", "uart", r"open screen:"),
    _gate("rep-shooting", "uart", r"open screen:.*rep_shooting"),
)

# gate -> (predecessor gate, allowed guest seconds after the predecessor stamp)
COSIM_DEADLINES: dict[str, tuple[str, float]] = {
    "app-first-screen": ("kernel-boot", 60.0),
    "rep-shooting": ("app-first-screen", 60.0),
}


def cosim_gates() -> tuple[Gate, ...]:
    """The co-sim milestone track (camera-app boot) for ``--cp-link`` runs."""
    return COSIM_GATES


class GateWatch:
    """Accumulates milestone evidence and reports the first missed deadline."""

    def __init__(self, gates: Iterable[Gate] | None = None,
                 deadlines: Mapping[str, tuple[str, float]] | None = None,
                 appfw_markers: Iterable[str] = ()) -> None:
        self.gates: tuple[Gate, ...] = (
            tuple(gates) if gates is not None else default_gates(appfw_markers))
        self.deadlines: dict[str, tuple[str, float]] = dict(
            DEADLINES if deadlines is None else deadlines)
        self._stamps: dict[str, float] = {}
        self._guest_time: float | None = None

    # -- feeding -------------------------------------------------------------

    @property
    def guest_time(self) -> float | None:
        """Latest guest timestamp parsed from a UART line, if any."""
        return self._guest_time

    def feed(self, source: str, line: str) -> str | None:
        """Feed a line from ``"uart"`` or ``"model"``; return a newly reached gate."""
        if source == "uart":
            return self.feed_uart(line)
        if source == "model":
            return self.feed_model(line)
        raise ValueError(f"unknown source {source!r}; use 'uart' or 'model'")

    def feed_uart(self, line: str) -> str | None:
        """Feed one guest-serial line; advances the guest clock if it is stamped."""
        m = UART_TS.match(line)
        if m:
            t = float(m.group(1))
            if self._guest_time is None or t > self._guest_time:
                self._guest_time = t
        return self._match("uart", line)

    def feed_model(self, line: str) -> str | None:
        """Feed one machine-model (QEMU stderr) line; it carries no timestamp."""
        return self._match("model", line)

    def _match(self, source: str, line: str) -> str | None:
        for g in self.gates:
            if g.source != source or g.name in self._stamps:
                continue
            if any(p.search(line) for p in g.markers):
                self._stamps[g.name] = (
                    self._guest_time if self._guest_time is not None else 0.0)
                return g.name
        return None

    # -- queries -------------------------------------------------------------

    def reached(self) -> list[str]:
        """Reached gate names in declared order."""
        return [g.name for g in self.gates if g.name in self._stamps]

    def last_reached(self) -> str | None:
        reached = self.reached()
        return reached[-1] if reached else None

    def stamp(self, gate: str) -> float | None:
        return self._stamps.get(gate)

    def next_gate(self) -> str | None:
        """First gate in declared order that has not been reached yet."""
        for g in self.gates:
            if g.name not in self._stamps:
                return g.name
        return None

    def verdict(self, guest_time: float | None = None) -> tuple[str, str | None, str]:
        """``("running"|"stalled", gate, reason)`` for the awaited gate."""
        if guest_time is None:
            guest_time = self._guest_time
        gate = self.next_gate()
        if gate is None:
            return ("running", None, "all gates reached")
        if guest_time is None:
            return ("running", gate, f"waiting for {gate}; no guest timestamp yet")
        deadline = self.deadlines.get(gate)
        if deadline is None:
            return ("running", gate, f"waiting for {gate}; no deadline")
        predecessor, seconds = deadline
        if predecessor not in self._stamps:
            return ("running", gate, f"waiting for {gate}; {predecessor} not reached")
        stamp = self._stamps[predecessor]
        due = stamp + seconds
        if guest_time < due:
            return ("running", gate, f"waiting for {gate}; due at {due:.3f} s guest")
        return ("stalled", gate,
                f"{gate} missing: {predecessor} at {stamp:.3f} s + {seconds:g} s "
                f"deadline passed (guest {guest_time:.3f} s)")

    # -- serialisation -------------------------------------------------------

    def to_dict(self) -> dict:
        """JSON-ready snapshot: reached gates, next gate, verdict and deadlines."""
        state, gate, reason = self.verdict(self._guest_time)
        return {
            "guest_time": self._guest_time,
            "reached": [{"gate": g.name, "source": g.source,
                         "guest_time": round(self._stamps[g.name], 6)}
                        for g in self.gates if g.name in self._stamps],
            "gate_reached": self.last_reached(),
            "next_gate": self.next_gate(),
            "verdict": {"state": state, "gate": gate, "reason": reason},
            "deadlines": {name: {"after": pred, "seconds": secs}
                          for name, (pred, secs) in self.deadlines.items()},
        }
