"""Run-controller self-test on tiny guests (RUN_TERMINATION_PLAN section 6, issues 1-5).

Runs only with A6700_QEMU_TESTS=1.  Each case starts one private QEMU, runs a tiny AArch32 guest on
the sony-a6700-cp machine (tests/qemu_integration/guests/runctl_selftest_cp.S, assembled with clang)
and ends at a declared condition decided inside QEMU; there are no guest-time waits.  Every case runs
TWICE and the two results must be identical (verdict, event, pc, icount, guest_ns, stop pcs).

Environment:
  A6700_QEMU_TESTS=1            enable
  A6700_RUNCTL_QBIN             patched QEMU (plugin-runctl.h, runctl property); default ~/qemu-a6700-build/rc4/...
  A6700_RUNCTL_PLUGIN           libpc_gate_trace.dylib|so; default ~/qemu-a6700-build/rc4/plugins/...
  A6700_RUNCTL_QBIN_UNPATCHED   a QEMU build without plugin-runctl.h (option B); default ~/qemu-a6700-build/m1/...
  A6700_RUNCTL_OUT              receipts directory; default artifacts/tests/a6700_runctl_selftest
Receipts: <OUT>/<case>-<n>/{cmd.txt,qemu.log,uart.log,rc.jsonl,plug.txt} and <OUT>/results.json.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from runctl_harness import Qemu, run_to_stop  # noqa: E402


def _load_build():
    spec = importlib.util.spec_from_file_location("runctl_guest_build", HERE / "guests" / "build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


HOME = Path.home()
EXT = "dylib" if sys.platform == "darwin" else "so"
QBIN = Path(os.environ.get("A6700_RUNCTL_QBIN",
                           HOME / "qemu-a6700-build/rc4/qemu-10.0.0/build/qemu-system-aarch64"))
PLUGIN = Path(os.environ.get("A6700_RUNCTL_PLUGIN", HOME / f"qemu-a6700-build/rc4/plugins/libpc_gate_trace.{EXT}"))
QBIN_OLD = Path(os.environ.get("A6700_RUNCTL_QBIN_UNPATCHED",
                               HOME / "qemu-a6700-build/m1/qemu-10.0.0/build/qemu-system-aarch64"))
OUT = Path(os.environ.get("A6700_RUNCTL_OUT", ROOT / "artifacts/tests/a6700_runctl_selftest"))
ICOUNT = "shift=1,sleep=off"        # 2 ns of guest time per instruction
GUARD_S = 120.0                     # host guard only: a run beyond it is invalid, never a guest result


def _clang_ok() -> bool:
    try:
        import subprocess
        subprocess.run(["clang", "--target=armv7a-none-eabi", "-march=armv7-a", "-x", "assembler", "-c",
                        "/dev/null", "-o", "/dev/null"], check=True, capture_output=True)
        return True
    except Exception:
        return False


@unittest.skipUnless(os.environ.get("A6700_QEMU_TESTS") == "1",
                     "real-QEMU receipts; set A6700_QEMU_TESTS=1 to run")
class RunctlSelfTest(unittest.TestCase):
    results: dict = {}
    guests: dict = {}

    @classmethod
    def setUpClass(cls):
        if not QBIN.is_file() or not PLUGIN.is_file():
            raise unittest.SkipTest(f"patched QEMU/plugin missing: {QBIN} {PLUGIN}")
        if not _clang_ok():
            raise unittest.SkipTest("clang with the ARM target is needed to assemble the guest")
        if OUT.exists():
            shutil.rmtree(OUT)
        OUT.mkdir(parents=True)
        cls.guests = _load_build().build_all(OUT / "guest")
        cls.sym = cls.guests[""]["syms"]
        cls.n_boot = (cls.sym["loop_a"] - cls.sym["start"]) // 4      # insns before loop_a
        # instructions executed BEFORE the instruction at the label (loops expanded)
        cls.before_gate_a = cls.n_boot + 3 * 1000
        cls.before_gate_b = cls.before_gate_a + (cls.sym["loop_b"] - cls.sym["gate_a"]) // 4 + 3 * 2_000_000

    @classmethod
    def tearDownClass(cls):
        (OUT / "results.json").write_text(json.dumps(cls.results, indent=1, sort_keys=True))

    # ------------------------------------------------------------------ helpers
    def machine(self, rd: Path, suffix: str = "", **props) -> str:
        opts = {"cp-image": self.guests[suffix]["bin"], "cp-cores": 1, "runctl": "on", "runctl-until": "*",
                "runctl-out": rd / "rc.jsonl"}
        opts.update({k.replace("_", "-"): v for k, v in props.items()})
        return "sony-a6700-cp," + ",".join(f"{k}={v}" for k, v in opts.items())

    def args(self, rd: Path, machine: str, gates: str | None = None, icount=ICOUNT) -> list[str]:
        a = ["-M", machine, "-smp", "1", "-display", "none", "-serial", f"file:{rd / 'uart.log'}",
             "-no-reboot", "-monitor", "none"]
        if icount:
            a += ["-icount", icount]
        rd.mkdir(parents=True, exist_ok=True)
        if gates:
            (rd / "gates.txt").write_text(gates)
            a += ["-plugin", f"{PLUGIN},gates={rd / 'gates.txt'},out={rd / 'plug.txt'}"]
        return a

    def run_case(self, name: str, n: int = 2, builder=None) -> list[dict]:
        """Run `builder(rd) -> (machine, gates, extra_args)` n times; returns the per-run results."""
        out = []
        for i in range(n):
            rd = OUT / f"{name}-{i + 1}"
            machine, gates, extra, kw = builder(rd)
            q = Qemu(str(kw.get("qbin", QBIN)), rd, self.args(rd, machine, gates, kw.get("icount", ICOUNT)) + extra,
                     guard_s=GUARD_S)
            try:
                how = run_to_stop(q)
                self.assertEqual(how, "STOP", f"{name}: expected a runctl STOP, got {how}")
                v = q.verdict()
                v["replay_icount"] = q.replay_icount()
                v["windows"] = [json.loads(x) for x in (rd / "rc.jsonl").read_text().splitlines()
                                if x.startswith('{"window"')]
                v["first_line"] = json.loads((rd / "rc.jsonl").read_text().splitlines()[0])
                v["uart"] = (rd / "uart.log").read_bytes().decode(errors="replace")
                out.append(v)
            finally:
                q.stop()
            self.assertFalse(q.alive(), f"{name}: QEMU still alive")
        self.results[name] = out
        key = [self.key(v) for v in out]
        for k in key[1:]:
            self.assertEqual(k, key[0], f"{name}: runs differ")
        return out

    @staticmethod
    def key(v: dict) -> tuple:
        e = v["event"]
        return (v["verdict"], e["name"], e["pc"], e["icount"], e["guest_ns"], tuple(v["wait_pcs"]),
                v["stop_icount"], v["stop_guest_ns"], v["end_guest_ns"], v["uart"],
                tuple((h["pc"], h["polls"], h["idle_polls"]) for h in v["hot_pcs"]))

    def gates(self, **kinds) -> str:
        return "".join(f"{label} abs {self.sym[label]:x} stop={kind}\n" for label, kind in kinds.items())

    def common_exact(self, v: dict) -> None:
        self.assertTrue(v["wait_exact"])
        self.assertEqual(v["stop_icount"], v["replay_icount"], "query-replay icount equals the stop icount")
        self.assertEqual(v["first_line"]["runctl"], "run")
        self.assertFalse(v["first_line"]["loaded_from_snapshot"])

    # ------------------------------------------------------------------ (a) patched build, plugin gates
    def test_a1_plugin_target_gate_reaches(self):
        s = self.sym

        def b(rd):
            return (self.machine(rd), self.gates(gate_a="target", gate_b="fault"), [], {})
        for v in self.run_case("a1-plugin-target", builder=b):
            self.common_exact(v)
            self.assertEqual(v["verdict"], "reached")
            self.assertEqual(v["event"]["name"], "gate_a")
            self.assertEqual(int(v["event"]["pc"], 16), s["gate_a"])
            # instructions executed through the gate instruction (itself included)
            self.assertEqual(v["event"]["icount"], self.before_gate_a + 1)
            self.assertEqual(v["event"]["guest_ns"], 2 * (self.before_gate_a + 1))
            # the stop lands at the end of the gate's own TB (8 nops + b = 9 insns): 8 after the gate insn
            self.assertEqual(int(v["wait_pcs"][0], 16), s["mark_a"])
            self.assertEqual(v["insns_after_event"], (s["mark_a"] - s["gate_a"]) // 4 - 1)
            self.assertNotEqual(v["event"]["plugin_icount"], v["event"]["icount"],
                                "the plugin counter drifts under -icount (documented), the machine count does not")
            self.assertNotIn("MARK-A", v["uart"])        # stopped before the next TB printed anything

    def test_a2_plugin_fault_gate(self):
        s = self.sym

        def b(rd):
            return (self.machine(rd), self.gates(gate_b="fault"), [], {})
        for v in self.run_case("a2-plugin-fault", builder=b):
            self.common_exact(v)
            self.assertEqual(v["verdict"], "fault")
            self.assertEqual(v["event"]["kind"], "fault")
            self.assertEqual(int(v["event"]["pc"], 16), s["gate_b"])
            self.assertEqual(v["event"]["icount"], self.before_gate_b + 1)
            self.assertLessEqual(v["insns_after_event"], 16)   # at most the rest of the gate TB
            self.assertGreaterEqual(v["insns_after_event"], 0)

    def test_a3_stop_race_is_closed(self):
        """A plugin event in a compute loop: the stop must land within the event's TB (<= 2 insns here).

        With runctl-early-stop=off (the plain BH stop, the behaviour before this fix) the vCPU runs on
        for thousands of instructions and the count differs from run to run: recorded, not asserted.
        """
        s = self.sym

        def on(rd):
            return (self.machine(rd), self.gates(loop_b="target"), [], {})

        def off(rd):
            return (self.machine(rd, runctl_early_stop="off"), self.gates(loop_b="target"), [], {})
        for v in self.run_case("a3-race-fixed", builder=on):
            self.common_exact(v)
            self.assertEqual(int(v["event"]["pc"], 16), s["loop_b"])
            self.assertLessEqual(v["insns_after_event"], 2)     # loop TB = 3 insns, the gate is its first
        unfixed = []
        for i in range(4):
            rd = OUT / f"a3-race-unfixed-{i + 1}"
            machine, gates, extra, _ = off(rd)
            q = Qemu(str(QBIN), rd, self.args(rd, machine, gates) + extra, guard_s=GUARD_S)
            try:
                self.assertEqual(run_to_stop(q), "STOP")
                unfixed.append(q.verdict()["insns_after_event"])
            finally:
                q.stop()
        self.results["a3-race-unfixed-insns-after-event"] = unfixed
        self.assertTrue(all(x >= 0 for x in unfixed))

    # ------------------------------------------------------------------ (c) budget, (d) idle
    def test_c_budget(self):
        s = self.sym

        def b(rd):
            return (self.machine(rd, runctl_budget_ns=5_000_000, runctl_idle_poll_ns=500_000,
                                 runctl_idle_ns=20_000_000), None, [], {})
        for v in self.run_case("c-budget", builder=b):
            self.common_exact(v)
            self.assertEqual(v["verdict"], "budget")
            self.assertEqual(v["event"]["guest_ns"], 5_000_000)
            self.assertEqual(v["event"]["icount"], 2_500_000)
            loop = {s["loop_b"], s["loop_b"] + 4, s["loop_b"] + 8}
            self.assertIn(int(v["wait_pcs"][0], 16), loop)
            self.assertFalse(v["waiting"][0]["halted"])
            self.assertTrue({int(h["pc"], 16) for h in v["hot_pcs"]} <= loop)
            self.assertTrue(v["hot_pcs"], "hot_pcs lists the polled loop PCs")
            self.assertEqual(sum(h["idle_polls"] for h in v["hot_pcs"]), 0)

    def test_d_idle_waiting_pc(self):
        s = self.sym

        def b(rd):
            return (self.machine(rd, runctl_idle_ns=20_000_000, runctl_idle_poll_ns=2_000_000), None, [], {})
        for v in self.run_case("d-idle", builder=b):
            self.common_exact(v)
            self.assertEqual(v["verdict"], "idle")
            self.assertEqual(int(v["wait_pcs"][0], 16), s["idle_next"], "halted PC is the insn after the WFI")
            self.assertTrue(v["waiting"][0]["halted"])
            expect = self.before_gate_b + (s["idle_loop"] - s["gate_b"]) // 4 + 1      # through the WFI
            self.assertEqual(v["event"]["icount"], expect)
            self.assertEqual(v["insns_after_event"], 0)
            idle_hot = [h for h in v["hot_pcs"] if int(h["pc"], 16) == s["idle_next"]]
            self.assertTrue(idle_hot and idle_hot[0]["idle_polls"] == idle_hot[0]["polls"] > 0)
            self.assertFalse(v["windows"][0]["ratio_ok"])     # the busy window is rejected ...
            self.assertTrue(v["windows"][-1]["ratio_ok"] and v["windows"][-1]["insns"] == 0)  # ... the quiet one ends the run

    # ------------------------------------------------------------------ (e) UART tee
    def test_e1_uart_marker(self):
        s = self.sym

        def b(rd):
            return (self.machine(rd, runctl_uart_stop="MARK-A"), None, [], {})
        for v in self.run_case("e1-uart-stop", builder=b):
            self.common_exact(v)
            self.assertEqual(v["verdict"], "reached")
            self.assertEqual(v["event"]["name"], "uart-stop")
            strb = s["mark_a_nl"] + 4
            # exact: every instruction up to and including the strb of the newline (MMIO event)
            self.assertEqual(v["event"]["icount"], self.before_gate_a + (strb - s["gate_a"]) // 4 + 1)
            self.assertEqual(v["event"]["guest_ns"], 2 * v["event"]["icount"])
            self.assertEqual(v["uart"], "BOOT\nMARK-A\n", "the tee forwarded every byte to the serial backend")
            self.results.setdefault("e1-event-pc-vs-strb", []).append(
                {"event_pc": v["event"]["pc"], "strb_pc": hex(strb), "tb_start_pc": hex(strb - 4)})

    def test_e3_uart_input_reaches_the_guest_through_the_tee(self):
        for i in range(2):
            rd = OUT / f"e3-uart-input-{i + 1}"
            machine = self.machine(rd, "_echo", runctl_uart_stop="GOT:q")
            args = ["-M", machine, "-smp", "1", "-display", "none", "-no-reboot", "-monitor", "none",
                    "-icount", ICOUNT]
            q = Qemu(str(QBIN), rd, args, guard_s=GUARD_S, serial_unix=True)
            try:
                q.serial_open()
                q.qmp_open()
                q.cmd_qmp("cont")
                got = q.serial_read_until(b"READY\n")
                self.assertTrue(got.endswith(b"MARK-B\nREADY\n"), got)
                q.serial.sendall(b"q")
                self.assertEqual(q.wait_event(("STOP",)), "STOP")
                v = q.verdict()
                self.assertEqual(v["verdict"], "reached")
                self.assertEqual(v["event"]["name"], "uart-stop")
                echoed = q.serial_read_until(b"GOT:q\n")
                self.assertTrue(echoed.endswith(b"GOT:q\n"), echoed)
                self.results[f"e3-uart-input-{i + 1}"] = {"verdict": v["verdict"], "event": v["event"]}
            finally:
                q.stop()

    # ------------------------------------------------------------------ (b) option B on an unpatched QEMU
    def test_b_option_b_exit_codes(self):
        if not QBIN_OLD.is_file():
            self.skipTest(f"no unpatched QEMU at {QBIN_OLD}")
        s = self.sym
        res = {}
        for label, gates, want_rc, want_kind in (
                ("target", self.gates(gate_a="target", gate_b="fault"), 0, "target"),
                ("fault", self.gates(gate_b="fault"), 20, "fault")):
            for i in range(2):
                rd = OUT / f"b-optionb-{label}-{i + 1}"
                machine = f"sony-a6700-cp,cp-image={self.guests['']['bin']},cp-cores=1"
                (rd).mkdir(parents=True, exist_ok=True)
                (rd / "gates.txt").write_text(gates)
                args = ["-M", machine, "-smp", "1", "-display", "none", "-serial", f"file:{rd / 'uart.log'}",
                        "-no-reboot", "-monitor", "none", "-icount", ICOUNT,
                        "-plugin", f"{PLUGIN},gates={rd / 'gates.txt'},out={rd / 'plug.txt'}"]
                q = Qemu(str(QBIN_OLD), rd, args, guard_s=GUARD_S, qmp=False)
                try:
                    rc = q.wait_exit()
                finally:
                    q.stop()
                self.assertEqual(rc, want_rc, f"{label}: exit code")
                plug = (rd / "plug.txt").read_text()
                ev = [ln for ln in plug.splitlines() if ln.startswith("EVENT")]
                self.assertEqual(len(ev), 1, plug)
                self.assertIn(f"kind={want_kind}", ev[0])
                self.assertIn("via=exit", ev[0])
                self.assertIn(f"pc=0x{s['gate_a'] if label == 'target' else s['gate_b']:x}", ev[0])
                self.assertTrue(any(ln.startswith("GATE") for ln in plug.splitlines()), "tables flushed at exit")
                res.setdefault(label, []).append({"rc": rc, "event": ev[0]})
            self.assertEqual(res[label][0], res[label][1], f"{label}: option B is deterministic")
        self.results["b-option-b"] = res


if __name__ == "__main__":
    unittest.main()
