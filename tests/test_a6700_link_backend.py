"""Runner plumbing for the a6700 cp-link chardev.

Offline only: no QEMU, camera, USB, SD or /dev/mem.  The frame codec and the
C guard mirrors that used to live here were independent re-implementations
of the C machine and proved nothing about the emulator; the protocol itself is
covered by tests/test_a6700_link.py and tests/test_a6700_link_both.py against
tools/research/a6700_link.py.
"""

import unittest
from pathlib import Path

from tools.research import a6700_run as run


class RunnerPlumbingTests(unittest.TestCase):
    def _cmd(self, **kwargs):
        return run.build_qemu_cmd(Path("/x"), Path("/x/emmc.qcow2"),
                                  "gpio-model=on,cp-stub=on", False, False,
                                  **kwargs)

    def test_default_command_has_no_link_chardev(self):
        cmd = self._cmd()
        self.assertNotIn("-chardev", cmd)
        self.assertIn("sony-a6700,gpio-model=on,cp-stub=on", cmd)

    def test_cp_link_adds_one_server_chardev_and_the_property(self):
        cmd = self._cmd(cp_link="/tmp/a6700-link.sock")
        chardev = cmd[cmd.index("-chardev") + 1]
        self.assertEqual(chardev,
                         "socket,id=chl,path=/tmp/a6700-link.sock,server=on,"
                         "wait=off,telnet=off")
        self.assertIn("sony-a6700,gpio-model=on,cp-stub=on,cp-link=chl", cmd)

    def test_cp_link_refuses_a_second_property_source(self):
        with self.assertRaises(ValueError):
            run.build_qemu_cmd(Path("/x"), Path("/x/emmc.qcow2"),
                               "cp-link=other", False, False,
                               cp_link="/tmp/a6700-link.sock")


if __name__ == "__main__":
    unittest.main()
