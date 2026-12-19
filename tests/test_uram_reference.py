import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / 'content/u/uram-universal-responsibility-assignment-mechanism.html'


class UramReferenceTest(unittest.TestCase):
    def test_reference_has_all_sections_and_current_metadata(self):
        text = PAGE.read_text(encoding='utf-8')
        self.assertIn('OOF-URAM-001', text)
        self.assertRegex(text, r'Version:</strong>\s*2\.0')
        self.assertIn('FINAL — CANONICAL OPEN', text)
        self.assertEqual([int(n) for n in re.findall(r'<h2\b[^>]*>\s*(\d+)\.', text)], list(range(1, 45)))
        self.assertIn('ACCOUNTABILITY MAY BE DISTRIBUTED. IT SHALL NEVER BE DISSOLVED.', text)

    def test_reference_is_linked_from_models_and_maps(self):
        header = (ROOT / 'header.html').read_text(encoding='utf-8')
        self.assertIn('content/u/uram-universal-responsibility-assignment-mechanism.html', header)


if __name__ == '__main__':
    unittest.main()
