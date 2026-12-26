import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import build_ai_compatibility as build


class MetadataEscapingTest(unittest.TestCase):
    def test_incident_home_description_is_specific_and_does_not_claim_news(self):
        record = {'relative': 'ai-incidents/index.html', 'existingDescription': '',
                  'title': 'AI Incident Map™', 'visibleText': 'AI Incident Map™'}
        build.assign_descriptions([record])
        self.assertIn('AI safety risks', record['description'])
        self.assertNotIn('News', record['description'])
        self.assertLessEqual(len(record['description']), 160)

    def test_semantic_wrapper_is_idempotent_for_generated_pages(self):
        bodies = ('<div id="header"></div>\n  <section>Body</section><div id="footer"></div>',
                  '<div id="header"></div><main class="oof-discovery-shell">\n  <section>Body</section></main>')
        with tempfile.TemporaryDirectory() as directory:
            localized = Path(directory) / 'de'
            localized.mkdir()
            for body in bodies:
                page = localized / 'index.html'
                page.write_text('<html><body>' + body + '</body></html>', encoding='utf-8')
                build.inject_semantic_structure(page)
                once = page.read_text(encoding='utf-8')
                build.inject_semantic_structure(page)
                self.assertEqual(once, page.read_text(encoding='utf-8'))

    def test_existing_reference_page_preserves_source_text(self):
        source = build.ROOT / 'content/rsga/rsga-rpas.html'
        with tempfile.TemporaryDirectory() as directory:
            page = Path(directory) / 'reference.html'
            before = source.read_text(encoding='utf-8')
            page.write_text(before, encoding='utf-8')
            build.inject_semantic_structure(page)
            self.assertEqual(before, page.read_text(encoding='utf-8'))

    def test_title_and_json_backslashes_are_not_treated_as_replacement_escapes(self):
        with tempfile.TemporaryDirectory() as directory:
            page = Path(directory) / "incident.html"
            page.write_text("<html><head><title>Old</title></head><body></body></html>", encoding="utf-8")
            title = r"Incident involving D:\data\archive"
            data = json.dumps({"name": title})
            block = '<script type="application/ld+json">' + data + '</script>'
            with patch.object(build, "metadata_block", return_value=block):
                build.inject_metadata({"path": page, "title": title})
            source = page.read_text(encoding="utf-8")
            self.assertIn("<title>" + title + "</title>", source)
            script = re.search(r'<script type="application/ld\+json">(.*?)</script>', source).group(1)
            self.assertEqual(json.loads(script)["name"], title)


if __name__ == "__main__":
    unittest.main()
