import unittest

from tools.validate_security_baseline import unexpected_secret_matches


class SecurityBaselineMatchesTest(unittest.TestCase):
    def test_only_exact_known_match_in_expected_file_is_ignored(self):
        known = "sk-" + "nder-brataj-and-blendi-fevziu-to-promote-purported-miracle-cream-in-albania"
        lines = "\n".join([
            f"data/ai-incidents/incident-store.json:12:{known}",
            f"other.json:13:{known}",
            "data/ai-incidents/incident-store.json:14:sk-" + "this-is-a-different-long-token",
        ])
        self.assertEqual(
            unexpected_secret_matches(lines),
            ["other.json:13", "data/ai-incidents/incident-store.json:14"],
        )


if __name__ == "__main__":
    unittest.main()
