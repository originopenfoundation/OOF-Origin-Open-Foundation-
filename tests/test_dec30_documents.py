import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class RecentDocumentsTests(unittest.TestCase):
    def test_uap_and_umi_are_accessible_and_indexed(self):
        index = json.loads((ROOT / 'search-index.json').read_text(encoding='utf-8'))
        urls = {entry.get('url') for entry in index}
        menu = (ROOT / 'header.html').read_text(encoding='utf-8')
        sitemap = (ROOT / 'sitemap.xml').read_text(encoding='utf-8')
        for acronym, image in (('uap', 'uap-universal-assessment-principles.png'),
                               ('umi', 'universal-methodological-infrastructure.png')):
            path = f'content/u/{acronym}.html'
            page = (ROOT / path).read_text(encoding='utf-8')
            self.assertIn(path, urls)
            self.assertIn(path, menu)
            self.assertIn('https://originopenfoundation.org/' + path, sitemap)
            self.assertIn(image, page)
            self.assertTrue((ROOT / 'assets/images' / image).is_file())
        uap = (ROOT / 'content/u/uap.html').read_text(encoding='utf-8')
        self.assertIn('OOF-UAP-001', uap)
        self.assertIn('Version:</strong> 3.0', uap)
        self.assertIn('Human dignity shall never be reduced to an assessment score.', uap)

    def test_vision_uses_version_five_and_supplied_version_four_image(self):
        page = (ROOT / 'content/declarations/universal-intelligence-ecosystem.html').read_text(encoding='utf-8')
        self.assertIn('Version:</strong> 5.0', page)
        self.assertIn('universal-intelligence-ecosystem-vision-v4.png', page)
        self.assertTrue((ROOT / 'assets/images/universal-intelligence-ecosystem-vision-v4.png').is_file())
        self.assertIn('DEVELOPMENT IN PROGRESS', page)


if __name__ == '__main__':
    unittest.main()
