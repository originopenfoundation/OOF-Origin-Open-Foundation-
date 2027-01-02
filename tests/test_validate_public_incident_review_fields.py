import json
import tempfile
import unittest
from pathlib import Path

from tools.validate_public_incident_review_fields import validate


class PublicIncidentReviewFieldTests(unittest.TestCase):
    def check_review(self, review):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'assessments.json'
            path.write_text(json.dumps({'assessments': [{'humanReview': review}]}), encoding='utf-8')
            validate(path)

    def test_empty_reviewer_is_allowed(self):
        self.check_review({'status': 'Not performed', 'reviewer': None, 'reviewedAt': None})

    def test_nonempty_reviewer_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'reviewer identity'):
            self.check_review({'status': 'Completed', 'reviewer': 'private name', 'reviewedAt': None})

    def test_unknown_review_fields_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'unknown review fields'):
            self.check_review({'status': 'Completed', 'reviewer': None, 'notes': 'private'})

    def test_missing_review_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'missing or invalid'):
            self.check_review(None)


if __name__ == '__main__':
    unittest.main()
