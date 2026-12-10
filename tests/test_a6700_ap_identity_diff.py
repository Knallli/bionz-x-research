"""F-175: AP identity diff lines for a refused pair rung load (diagnostic output only)."""
import unittest

from tools.research import a6700_cosim_snapshot as cs


class ApIdentityDiffTest(unittest.TestCase):
    def test_backing_difference_names_key_and_hint(self):
        rec = {"qbin": {"sha256": "a" * 64}, "backing": {"path": "/x/emmc-a.img", "size": 1}}
        cur = {"qbin": {"sha256": "a" * 64}, "backing": {"path": "/x/emmc-b.img", "size": 1}}
        lines = cs.ap_identity_diff_lines(rec, cur)
        self.assertEqual(lines[0], "ap identity backing/path: '/x/emmc-a.img' -> '/x/emmc-b.img'")
        self.assertEqual(len(lines), 2)
        self.assertIn("A6700_EMMC=/x/emmc-a.img", lines[1])

    def test_other_key_has_no_hint_and_values_truncate(self):
        lines = cs.ap_identity_diff_lines({"k": {"v": "1" * 200}}, {"k": {"v": "2"}}, width=20)
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("ap identity k/v: '111"))
        self.assertIn("...", lines[0])

    def test_equal_identities_give_no_lines(self):
        self.assertEqual(cs.ap_identity_diff_lines({"a": 1}, {"a": 1}), [])


if __name__ == "__main__":
    unittest.main()
