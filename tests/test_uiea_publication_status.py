import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CANONICAL = ROOT / 'content/u/uiea-universal-independent-execution-authorization-principle.html'
ALIAS = ROOT / 'content/uiea/index.html'


class UIEAStatusTest(unittest.TestCase):
    def test_public_status_is_consistent_in_both_pages_and_metadata(self):
        for path in (CANONICAL, ALIAS):
            source = path.read_text(encoding='utf-8')
            self.assertIn('<strong>Status:</strong> Canonical · Open<br>', source)
            self.assertNotIn('Consolidated — Pending Founder Ratification', source)
        html = CANONICAL.read_text(encoding='utf-8')
        metadata = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(metadata)
        article = json.loads(metadata.group(1))
        self.assertEqual(article['creativeWorkStatus'], 'Canonical · Open')
        self.assertIn({'@type': 'PropertyValue', 'name': 'Status', 'value': 'Canonical · Open'}, article['additionalProperty'])


if __name__ == '__main__':
    unittest.main()
