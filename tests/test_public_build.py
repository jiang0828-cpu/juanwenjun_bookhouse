"""Tests that the public static build carries no internal data or login hashes."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import bookhouse_cli as cli  # noqa: E402


class PublicDataTest(unittest.TestCase):
    def test_internal_fields_removed(self) -> None:
        data = cli.public_data(cli.load_all_data())
        for m in data["masters"]:
            for k in ("shame_log", "pain_map", "pleasure_map", "craft"):
                self.assertNotIn(k, m)
        self.assertEqual(data["feedback"], [])
        self.assertEqual(data["handbook"], "")
        self.assertEqual(data["changelog"], "")
        for w in data["weights"]["masters"].values():
            self.assertEqual(set(w), {"weight"})
        self.assertTrue(data["works"])

    def test_missing_masters_raises(self) -> None:
        with self.assertRaises(KeyError):
            cli.public_data({"works": []})

    def test_auth_hashes_blanked(self) -> None:
        html = 'const AUTH_HASHES = {\n  adminPass: "' + "a" * 64 + '",\n};\nconst X = "' + "b" * 64 + '";'
        out = cli.strip_auth_hashes(html)
        self.assertNotIn("a" * 64, out)
        self.assertIn("b" * 64, out)  # only the AUTH_HASHES block is touched


if __name__ == "__main__":
    unittest.main()
