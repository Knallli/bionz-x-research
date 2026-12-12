"""Tests for the a6700 gate-progress watchdog and its runner integration.

The synthetic sequences replay the real ILCE-6700 line shapes: stamped kernel
UART lines (``[    0.005257] Linux version``), an unstamped BusyBox banner,
model lines on QEMU stderr, and the ``[  333.910611]`` style late timestamp.
No QEMU process, firmware or camera input is involved.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tools.research import a6700_run as r
from tools.research.a6700_gates import COSIM_DEADLINES, GateWatch, cosim_gates


def uart(t: float, text: str) -> str:
    return f"[   {t:.6f}] {text}"


def pre_chain(w: GateWatch, handshake_at: float = 6.2) -> None:
    """Feed the UART gates up to pcie-endpoint and clock the model handshake."""
    for line in (
        uart(0.005257, "Linux version 4.9.337-scel+ (jp10239@build) #1 SMP PREEMPT"),
        uart(4.403145, "dw-pcie f7000000.pcie_i: PCI host bridge to bus 0000:00"),
        uart(4.404060, "pci 0000:00:00.0: PCI bridge to [bus 01-ff]"),
        uart(4.500000, "BusyBox v1.34.1 (2024-07-17 18:09:30 JST) built-in shell (ash)"),
        uart(4.600000, "pci 0000:01:00.0: [1556:1100] type 00 class 0x000000"),
        uart(4.604388, "pci_ep_cp_probe"),  # Sony style: the probe line, no device line
        uart(handshake_at, "noise line that only advances the guest clock"),
    ):
        w.feed_uart(line)
    w.feed_model("a6700-cp: handshake windows done (P17.4 low)")


class GateWatchTests(unittest.TestCase):
    def test_happy_chain_and_snapshot_shape(self) -> None:
        w = GateWatch()
        for source, line in (
            ("uart", uart(0.005257, "Linux version 4.9.337-scel+")),
            ("uart", uart(4.403145, "dw-pcie f7000000.pcie_i: PCI host bridge to bus 0000:00")),
            ("uart", uart(4.404060, "pci 0000:00:00.0: PCI bridge to [bus 01-ff]")),
            ("uart", "BusyBox v1.34.1 (2024-07-17 18:09:30 JST) built-in shell (ash)"),
            ("uart", uart(4.600000, "pci 0000:01:00.0: [1556:1100] type 00 class 0x000000")),
            ("model", "a6700-cp: handshake windows done (P17.4 low)"),
            ("model", "a6700-gpe0: first P18.9 doorbell toggle"),
            ("model", "a6700-pciedma: first copy (src=0x1 dst=0x2 len=0x8)"),
            ("model", "a6700-cp: replied cmd 4 to 0x912503d0 (reply 0, head=1 tail=1)"),
        ):
            w.feed(source, line)
        self.assertEqual(w.reached(), [
            "kernel-boot", "shell-up", "pcie-bridge", "pcie-root-port", "pcie-endpoint",
            "cp-handshake", "pcieif-send", "dma-copy", "cp-reply"])
        state, gate, _ = w.verdict(w.guest_time)
        self.assertEqual((state, gate), ("running", "appfw-past-ufp"))

        payload = w.to_dict()
        self.assertEqual(set(payload), {
            "guest_time", "reached", "gate_reached", "next_gate", "verdict", "deadlines"})
        self.assertEqual(payload["guest_time"], 4.6)
        self.assertEqual(payload["gate_reached"], "cp-reply")
        self.assertEqual(payload["next_gate"], "appfw-past-ufp")
        self.assertEqual(payload["verdict"]["state"], "running")
        self.assertEqual(payload["verdict"]["gate"], "appfw-past-ufp")
        self.assertEqual([g["gate"] for g in payload["reached"]], w.reached())
        self.assertEqual(payload["reached"][0], {
            "gate": "kernel-boot", "source": "uart", "guest_time": 0.005257})
        self.assertEqual(payload["reached"][5]["source"], "model")
        self.assertEqual(payload["reached"][5]["guest_time"], 4.6)
        self.assertEqual(payload["deadlines"]["pcie-endpoint"],
                         {"after": "pcie-root-port", "seconds": 2.0})
        self.assertEqual(payload["deadlines"]["pcieif-send"],
                         {"after": "cp-handshake", "seconds": 240.0})

    def test_stall_names_missing_endpoint(self) -> None:
        w = GateWatch()
        for line in (
            uart(0.005, "Linux version 4.9.337"),
            uart(12.0, "BusyBox v1.34.1 (2024-07-17 18:09:30 JST) built-in shell (ash)"),
            uart(12.1, "dw-pcie f7000000.pcie_i: PCI host bridge to bus 0000:00"),
            uart(12.2, "pci 0000:00:00.0: PCI bridge to [bus 01-ff]"),
        ):
            w.feed_uart(line)
        self.assertEqual(w.verdict(14.1)[0], "running")  # root port + 2.0 s not reached
        state, gate, reason = w.verdict(14.2)
        self.assertEqual((state, gate), ("stalled", "pcie-endpoint"))
        self.assertIn("pcie-endpoint missing", reason)
        self.assertIn("pcie-root-port", reason)
        self.assertNotIn("pcie-endpoint", w.reached())
        self.assertEqual(w.to_dict()["verdict"]["gate"], "pcie-endpoint")

    def test_model_chain_uses_240_s_send_deadline(self) -> None:
        w = GateWatch()
        pre_chain(w)
        self.assertEqual(w.guest_time, 6.2)
        self.assertEqual(w.verdict(246.1)[0], "running")   # 6.2 + 240.0 not yet passed
        self.assertEqual(w.verdict(246.2)[0], "stalled")   # deadline is inclusive
        self.assertEqual(w.verdict(246.2)[1], "pcieif-send")
        w.feed_model("a6700-gpe0: first P18.9 doorbell toggle")
        self.assertEqual(w.verdict(7.0)[0], "running")     # dma-copy due at 8.2 s
        self.assertEqual(w.verdict(8.3)[1], "dma-copy")
        w.feed_model("a6700-pciedma: first copy")
        self.assertEqual(w.verdict(8.3)[1], "cp-reply")
        w.feed_model("a6700-cp: replied cmd 4 to 0x912503d0")
        self.assertEqual(w.verdict(8.3)[:2], ("running", "appfw-past-ufp"))

    def test_sources_are_distinguishable(self) -> None:
        w = GateWatch()
        w.feed_uart("a6700-cp: handshake windows done (P17.4 low)")
        self.assertNotIn("cp-handshake", w.reached())
        w.feed_model("[  333.910611] a6700-cp: handshake windows done (P17.4 low)")
        self.assertIn("cp-handshake", w.reached())
        self.assertIsNone(w.guest_time)  # model lines carry no guest timestamp

    def test_guest_time_parsing(self) -> None:
        w = GateWatch()
        w.feed_uart(uart(0.005257, "Linux version 4.9.337"))
        self.assertEqual(w.guest_time, 0.005257)
        w.feed_uart("[  333.910611] [K]****** uipc_stat_kernel.txt Created.")
        self.assertEqual(w.guest_time, 333.910611)
        w.feed_uart("BusyBox v1.34.1 (built-in shell)")
        self.assertEqual(w.guest_time, 333.910611)  # unstamped line keeps the clock
        self.assertEqual(w.to_dict()["guest_time"], 333.910611)

    def test_appfw_markers_are_configurable(self) -> None:
        w = GateWatch(appfw_markers=(r"appFw server ready",))
        pre_chain(w)
        for line in ("a6700-gpe0: doorbell toggle", "a6700-pciedma: first copy",
                     "a6700-cp: replied cmd 4"):
            w.feed_model(line)
        self.assertEqual(w.next_gate(), "appfw-past-ufp")
        w.feed_model("appFw server ready")
        self.assertIn("appfw-past-ufp", w.reached())
        self.assertEqual(w.verdict(10.0)[:2], ("running", None))


class CosimGateTrackTests(unittest.TestCase):
    """E9850: the --cp-link co-sim track fires on camera-app milestones; the
    boot-chain shell/PCI/stub-model markers never print in a co-sim, so the
    boot-chain list parks at kernel-boot there and the co-sim track replaces it."""

    def test_cosim_track_fires_camera_app_milestones(self) -> None:
        w = GateWatch(gates=cosim_gates(), deadlines=COSIM_DEADLINES)
        # The first captured line is a stamped kernel line (guest 38 s in the e9848 run).
        w.feed_uart("[   38.031902] FAT-fs (cnflasha30): bogus number of reserved sectors")
        self.assertEqual(w.reached(), ["kernel-boot"])
        self.assertEqual(w.next_gate(), "app-first-screen")
        # Camera-app screen transitions carry no kernel timestamp.
        w.feed_uart("open screen: scr0039_boot -> rep_boot")
        self.assertEqual(w.reached(), ["kernel-boot", "app-first-screen"])
        w.feed_uart("[   38.235939] ERROR:pcie_set_link: current Link Speed does not match")
        w.feed_uart("open screen: rep_boot -> rep_shooting")
        self.assertEqual(w.reached(), ["kernel-boot", "app-first-screen", "rep-shooting"])
        self.assertIsNone(w.next_gate())
        state, gate, _reason = w.verdict(w.guest_time)
        self.assertEqual(state, "running")
        self.assertIsNone(gate)

    def test_cosim_track_stalls_when_no_screen_ever_opens(self) -> None:
        w = GateWatch(gates=cosim_gates(), deadlines=COSIM_DEADLINES)
        w.feed_uart("[   38.031902] FAT-fs (cnflasha30): bogus number of reserved sectors")
        w.feed_uart("[  120.000000] AL_SDHCI_EMMC random kernel noise, no camera-app line")
        state, gate, reason = w.verdict(w.guest_time)
        self.assertEqual(state, "stalled")
        self.assertEqual(gate, "app-first-screen")
        self.assertIn("app-first-screen", reason)

    def test_boot_chain_gates_never_fire_on_co_sim_lines(self) -> None:
        # The e9848 co-sim serial shape must NOT advance the boot-chain table past
        # kernel-boot: no BusyBox banner, no PCI enumeration, no stub-model strings.
        w = GateWatch()  # default boot-chain table
        for line in ("[   38.031902] FAT-fs (cnflasha30): bogus number of reserved sectors",
                     "open screen: scr0039_boot -> rep_boot",
                     "open screen: rep_boot -> rep_shooting"):
            w.feed_uart(line)
        self.assertEqual(w.reached(), ["kernel-boot"])
        self.assertEqual(w.next_gate(), "shell-up")


class RunnerGateTests(unittest.TestCase):
    def test_line_tail_handles_partial_lines_and_unlink(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "uart0.log"
            p.write_bytes(b"[  0.1] first\n[  0.2] par")
            tail = r.LineTail(p)
            self.assertEqual(tail.poll(), ["[  0.1] first"])
            with open(p, "ab") as fh:
                fh.write(b"tial\n")
            self.assertEqual(tail.poll(), ["[  0.2] partial"])
            p.unlink()
            self.assertEqual(tail.poll(), [])
            p.write_bytes(b"[  0.3] recreated\n")
            self.assertEqual(tail.poll(), ["[  0.3] recreated"])

    def test_scan_logs_counts_multi_dash_prefixes(self) -> None:
        got = r.scan_logs([
            "a6700-pcie-ep: config read +0x0 is no modelled device\n",
            "a6700-pcie-ep: config write +0x0\n",
            "a6700-pciedma: channel 0 at 0xF7380000\n",
            "a6700-crypt-window: window opened\n",
            "a6700-timer0: tick\n",
            "a6700-gpe0: CMF doorbell\n",
            "no prefix here a6700- at all\n",
        ])
        self.assertEqual(got["device_prefixes"], {
            "a6700-crypt-window": 1, "a6700-gpe0": 1, "a6700-pciedma": 1,
            "a6700-pcie-ep": 2, "a6700-timer0": 1})
        self.assertEqual(got["gic"], {"intid54": 0, "dist write off=104 val=40": 0})

    def test_write_gates_json_is_atomic_and_round_trips(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            w = GateWatch()
            w.feed_uart(uart(0.5, "Linux version 4.9.337"))
            payload = r.write_gates_json(d, w)
            self.assertEqual(json.loads((d / "gates.json").read_text()), payload)
            self.assertFalse((d / "gates.json.tmp").exists())
            self.assertEqual(payload["gate_reached"], "kernel-boot")

    def test_summary_has_gate_lines(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            w = GateWatch()
            for line in (uart(0.005, "Linux version 4.9.337"),
                         uart(1.0, "BusyBox v1.34.1 (built-in shell)"),
                         uart(9.1, "PCI host bridge to bus 0000:00"),
                         uart(9.2, "PCI bridge to [bus 01-ff]")):
                w.feed_uart(line)
            gates = r.write_gates_json(d, w)
            s = r.write_summary(d, {"command": ["q"], "exit_status": "exit 0",
                                    "gates": gates}, True)
            txt = (d / "summary.txt").read_text()
            self.assertEqual(s["gates"]["gate_reached"], "pcie-root-port")
            self.assertIn("gate_reached: pcie-root-port\n", txt)
            self.assertIn("stall_verdict: running\n", txt)
            self.assertEqual(json.loads((d / "summary.json").read_text())["gates"],
                             gates)

    def test_summary_stall_verdict_line(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            w = GateWatch()
            for line in (uart(0.005, "Linux version 4.9.337"),
                         uart(1.0, "BusyBox v1.34.1 (built-in shell)"),
                         uart(9.1, "PCI host bridge to bus 0000:00"),
                         uart(9.2, "PCI bridge to [bus 01-ff]"),
                         uart(11.3, "random: crng init done")):
                w.feed_uart(line)
            gates = r.write_gates_json(d, w)
            r.write_summary(d, {"command": ["q"], "exit_status": "exit 0",
                                "gates": gates}, True)
            txt = (d / "summary.txt").read_text()
            self.assertIn("stall_verdict: ('stalled', 'pcie-endpoint'", txt)


if __name__ == "__main__":
    unittest.main()
