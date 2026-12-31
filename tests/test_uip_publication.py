import json
import unittest
from pathlib import Path
from xml.etree import ElementTree


ROOT = Path(__file__).resolve().parents[1]


class UipPublicationTests(unittest.TestCase):
    def test_uip_document_and_reference_diagram(self):
        page = (ROOT / 'content/u/uip.html').read_text(encoding='utf-8')
        self.assertIn('OOF-UIP-001', page)
        self.assertIn('Version:</strong> 1.0', page)
        self.assertIn('Reference diagram: version 2.0.', page)
        self.assertIn('INTEROPERABILITY WITHOUT DEPENDENCY.', page)
        self.assertIn('External Reference Register', page)
        self.assertTrue((ROOT / 'assets/images/uip-universal-interoperability-principles-v2.png').is_file())

    def test_uip_navigation_and_discovery(self):
        path = 'content/u/uip.html'
        self.assertIn(path, (ROOT / 'header.html').read_text(encoding='utf-8'))
        self.assertIn('../u/uip.html', (ROOT / 'content/m/methodology-index.html').read_text(encoding='utf-8'))
        self.assertIn(path, (ROOT / 'oof-site-index.html').read_text(encoding='utf-8'))
        index = json.loads((ROOT / 'search-index.json').read_text(encoding='utf-8'))
        self.assertEqual(sum(entry.get('url') == path for entry in index), 1)
        sitemap = ElementTree.parse(ROOT / 'sitemap.xml')
        urls = {node.text for node in sitemap.iter('{http://www.sitemaps.org/schemas/sitemap/0.9}loc')}
        self.assertIn('https://originopenfoundation.org/' + path, urls)


if __name__ == '__main__':
    unittest.main()
