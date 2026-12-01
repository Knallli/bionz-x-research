import json
import re
import tempfile
import unittest
from pathlib import Path

from tools.research import a6700_run as r


class A6700RunTests(unittest.TestCase):
    def test_overlay_command(self):
        cmd = r.make_overlay_cmd(r.EMMC_BASE, Path("/x/emmc.qcow2"))
        self.assertEqual(cmd[cmd.index("-b") + 1], str(r.EMMC_BASE))
        self.assertEqual(cmd[cmd.index("-F") + 1], "raw")
        self.assertEqual(cmd[cmd.index("-f") + 1], "qcow2")

    def test_qemu_command_has_no_observers(self):
        cmd = r.build_qemu_cmd(Path("/x"), Path("/x/emmc.qcow2"), "gpe-execute=on", True, False)
        self.assertNotIn("-gdb", cmd)
        self.assertEqual(cmd[cmd.index("-monitor") + 1], "none")
        self.assertIn("sony-a6700,gpe-execute=on", cmd)
        self.assertIn("unimp,guest_errors", cmd)
        hmp = r.build_qemu_cmd(Path("/x"), Path("/x/emmc.qcow2"), "a=on", False, True, "t5")
        self.assertTrue(hmp[hmp.index("-monitor") + 1].startswith("unix:"))
        self.assertEqual(hmp[-2:], ["-loadvm", "t5"])

    def test_refuses_raw_base(self):
        with self.assertRaises(ValueError):
            r.build_qemu_cmd(Path("/x"), r.EMMC_BASE, "a=on", False, False)
        with self.assertRaises(ValueError):
            r.build_qemu_cmd(Path("/x"), Path("/x/emmc.img"), "a=on", False, False)

    def test_summary_and_big_log_deletion(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "uart0.log").write_text("[    1.000000] a\n[   13.250000] last line\n\n")
            (d / "run.out").write_text("A6700GICDBG dist write off=104 val=40\n")
            (d / "unimp.log").write_text(
                "a6700-timer0: x\na6700-timer0: y\na6700-gpe0: z\nintid54 set\n")
            (d / "huge.log").write_text("x")
            (d / "emmc.qcow2").write_text("keep")
            old = r.BIG_LOG_BYTES
            r.BIG_LOG_BYTES = 0  # any non-empty log counts as big
            try:
                s = r.write_summary(d, {"command": ["q"], "exit_status": "exit 0"}, False)
            finally:
                r.BIG_LOG_BYTES = old
            self.assertEqual(s["last_uart_line"], "[   13.250000] last line")
            self.assertEqual(s["last_uart_guest_time"], 13.25)
            self.assertEqual(s["device_prefixes"], {"a6700-gpe0": 1, "a6700-timer0": 2})
            self.assertEqual(s["gic"], {"intid54": 1, "dist write off=104 val=40": 1})
            self.assertEqual(set(s["deleted_logs"]), {"unimp.log", "huge.log", "run.out", "uart0.log"})
            self.assertTrue((d / "emmc.qcow2").exists())
            self.assertEqual(json.loads((d / "summary.json").read_text())["exit_status"], "exit 0")
            self.assertTrue((d / "summary.txt").exists())

    def test_keep_big_logs(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "unimp.log").write_text("x")
            self.assertEqual(r.delete_big_logs(Path(d), True), {})
            self.assertTrue((Path(d) / "unimp.log").exists())

    def test_uart_guest_time(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "u.log"
            p.write_text("[    2.5] a\nno stamp\n")
            self.assertEqual(r.uart_guest_time(p), 2.5)

    def test_stop_rules_on_synthetic_streams(self):
        rules = r.StopRules(t0=0.0, success=re.compile("DONE"),
                            fail=(re.compile("Oops"),), stall_after=20.0, max_wall=120.0)
        self.assertIsNone(rules.on_uart_lines(["[ 1.0] boot", "[ 2.0] nothing"]))
        rules.on_uart_growth(10.0)
        self.assertIsNone(rules.check(29.9, {}))  # 19.9 s of silence
        self.assertEqual(rules.check(30.0, {})[0], "stall")  # 20 s of silence
        self.assertEqual(rules.on_uart_lines(["[ 3.0] DONE"])[0], "success-marker")
        self.assertEqual(rules.on_uart_lines(["Oops: x", "DONE"])[0], "fail-marker")
        self.assertEqual(rules.check(119.0, {"uart0.log": 1})[0], "stall")  # stall wins
        self.assertEqual(r.StopRules(t0=0.0, max_wall=120.0).check(121.0, {})[0], "max-wall")
        self.assertEqual(rules.check(5.0, {"run.out": r.LOG_CAP_BYTES + 1})[0], "log-cap")
        self.assertEqual(rules.check(5.0, {}, head_freeze="gate missed")[0], "head-freeze")
        self.assertIsNone(r.StopRules(t0=0.0).check(1e6, {}))  # all rules off by default


if __name__ == "__main__":
    unittest.main()
