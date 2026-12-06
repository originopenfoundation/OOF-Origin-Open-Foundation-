from datetime import datetime, timezone
import unittest

from tools.write_global_interest_publication_status import status_for


class PublicationStatusTests(unittest.TestCase):
    def test_records_only_revision_and_verification_time(self):
        status = status_for({"dataRevision": "a" * 64, "private": "ignored"}, datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc))
        self.assertEqual(status, {"dataRevision": "a" * 64, "verifiedAt": "2026-12-06T12:00:00Z"})

    def test_rejects_missing_revision_or_naive_time(self):
        with self.assertRaises(ValueError):
            status_for({}, datetime.now(timezone.utc))
        with self.assertRaises(ValueError):
            status_for({"dataRevision": "a" * 64}, datetime(2026, 12, 6))


if __name__ == "__main__":
    unittest.main()
