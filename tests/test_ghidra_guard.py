"""F-118: the read-only guard of the shared Ghidra ports forwards only read-only paths."""
import unittest

from tools.research import ghidra_guard as gg
from tools.research import ghidra_mcp as gm

SCHEMA = {"data": {"tools": [
    {"path": "/get_xrefs_to", "method": "GET", "read_only": True},
    {"path": "/get_field_access_context", "method": "POST", "read_only": True},
    {"path": "/save_program", "method": "GET", "read_only": False},
    {"path": "/rename_function", "method": "POST", "read_only": False, "destructive": False},
    {"path": "/unclassified", "method": "GET"},
]}}


class GuardPolicyTests(unittest.TestCase):
    def test_policy(self):
        allowed = gg.read_only_paths(SCHEMA)
        self.assertEqual(allowed, {"/get_xrefs_to", "/get_field_access_context"})
        for ok in ("/get_xrefs_to?address=0x10", "/get_field_access_context", "/mcp/schema",
                   "/mcp/instance_info", "/open_program", "/switch_program?name=x",
                   "/get_function_containing?address=0x10"):
            self.assertIsNone(gg.refusal(ok, allowed), ok)
        for bad in ("/save_program", "/save_all_programs", "/rename_function", "/unclassified",
                    "/exit_ghidra", "/delete_project"):
            self.assertIn("read-only guard", gg.refusal(bad, allowed) or "", bad)

    def test_scripts_forwarded_only_on_opt_in(self):
        from tools.research.ghidra_guard import Guard, refusal
        for flag in (False, True):
            guard = Guard(1, allow_scripts=flag)
            guard._allowed = {"/list_functions"}
            self.assertEqual(refusal("/run_script_inline", guard.allowed()) is None, flag)
            self.assertIsNotNone(refusal("/save_program", guard.allowed()))

    def test_shared_ports_guarded(self):
        for port in (8089, 8090, 8091, 8092):
            self.assertTrue(gm.is_guarded_port(port))
            self.assertEqual(gm.guard_backend_port(port), port + gg.BACKEND_OFFSET)
        self.assertFalse(gm.is_guarded_port(8199))


if __name__ == "__main__":
    unittest.main()
