"""Tests for the opt-in CP catch-all access log (mmio-trace, E9350)."""

import unittest
from pathlib import Path

from tools.research import a6700_cp_run as cp


def machine_opts(cmd: list[str]) -> str:
    return cmd[cmd.index("-M") + 1]


class MmioTraceOptionTests(unittest.TestCase):
    def test_default_command_has_no_trace_option(self) -> None:
        # Default off: every earlier receipt's machine string stays byte-identical.
        self.assertNotIn("mmio-trace", machine_opts(cp.build_cmd(Path("/x.bin"), "off")))

    def test_flag_appends_the_trace_option_last(self) -> None:
        cmd = cp.build_cmd(Path("/x.bin"), "off", 4, zpd_window=True, mmio_trace=True)
        self.assertTrue(machine_opts(cmd).endswith(",cp-zpd-window=on,mmio-trace=on"),
                        machine_opts(cmd))

    def test_trace_does_not_change_the_stop_setting(self) -> None:
        # The option only logs; the runner still passes its own mmio-stop value.
        cmd = cp.build_cmd(Path("/x.bin"), "off", 4, mmio_trace=True)
        self.assertIn("mmio-stop=off", machine_opts(cmd))


if __name__ == "__main__":
    unittest.main()
