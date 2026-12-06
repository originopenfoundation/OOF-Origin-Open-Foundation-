from datetime import datetime, timezone
import unittest

from tools.write_global_interest_publication_status import status_for


class PublicationStatusTests(unittest.TestCase):
    def test_records_only_revision_and_verification_time(self):
        dataset = {"dataRevision": "a" * 64, "private": "ignored", "windowStart": "2026-11-29T00:00:00Z", "windowEnd": "2026-12-06T00:00:00Z", "generatedAt": "2026-12-06T10:00:00Z", "lastSuccessfulCloudflareRetrievalAt": "2026-12-06T10:00:00Z"}
        status = status_for(dataset, datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc))
        self.assertEqual(status["verifiedAt"], "2026-12-06T12:00:00Z")
        self.assertEqual(status["windowEnd"], dataset["windowEnd"])
        self.assertNotIn("private", status)

    def test_rejects_missing_revision_or_naive_time(self):
        with self.assertRaises(ValueError):
            status_for({}, datetime.now(timezone.utc))
        with self.assertRaises(ValueError):
            status_for({"dataRevision": "a" * 64}, datetime(2026, 12, 6))


if __name__ == "__main__":
    unittest.main()
