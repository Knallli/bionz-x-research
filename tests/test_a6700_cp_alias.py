"""Tests for the coupled AIF/CAMTDL0 aliased view (E9272 [I], E9264, E9268).

The TDL::TdlAif page 0xF3A2E000 and the CAMTDL0 port page 0xF382E000 are one
register file behind two apertures (E9272 section 2.3, [I]). When both windows
are enabled the model must hold ONE storage, mapped at both addresses through a
QEMU alias, never two independent 4 KiB storages.
"""

import unittest
from pathlib import Path

from tools.research import a6700_cp_run as cp


def machine_opts(cmd: list[str]) -> str:
    return cmd[cmd.index("-M") + 1]


class AliasOptionTests(unittest.TestCase):
    def test_default_command_stays_free_of_both_windows(self) -> None:
        opts = machine_opts(cp.build_cmd(Path("/x.bin"), "on"))
        self.assertNotIn("cp-tdlaif-window", opts)
        self.assertNotIn("cp-camtdl-ports", opts)

    # E9281: the boolean cp-tdlaif-window is replaced by the counted
    # cp-tdlaif-ports=N; the pins below use the count (2 = the measured pairs 0..1).
    def test_both_flags_emit_both_machine_options(self) -> None:
        # The coupling is a machine-side decision: the runner passes the two
        # existing options unchanged, in the existing order.
        opts = machine_opts(cp.build_cmd(Path("/x.bin"), "on", 4,
                                         tdlaif_ports=2, camtdl_ports=1))
        self.assertTrue(opts.endswith(",cp-tdlaif-ports=2,cp-camtdl-ports=1"),
                        opts)

    def test_each_flag_alone_is_unchanged(self) -> None:
        only_tdl = machine_opts(cp.build_cmd(Path("/x.bin"), "on", 4,
                                             tdlaif_ports=2))
        only_port = machine_opts(cp.build_cmd(Path("/x.bin"), "on", 4,
                                              camtdl_ports=1))
        self.assertIn(",cp-tdlaif-ports=2", only_tdl)
        self.assertNotIn("cp-camtdl-ports", only_tdl)
        self.assertIn(",cp-camtdl-ports=1", only_port)
        self.assertNotIn("cp-tdlaif-ports", only_port)


if __name__ == "__main__":
    unittest.main()
