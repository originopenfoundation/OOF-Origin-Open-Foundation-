import json
import unittest
from html.parser import HTMLParser
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / 'content' / 'elga'
STANDARDS = ('eiis', 'eqss', 'edfs', 'edls', 'eeiis', 'esics', 'ecis')


class Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if values.get('id'):
            self.ids.append(values['id'])
        if tag == 'a' and values.get('href'):
            self.links.append(values['href'])


class ELGAPageTests(unittest.TestCase):
    def test_index_links_to_every_available_module(self):
        parser = Links()
        parser.feed((DIR / 'index.html').read_text(encoding='utf-8'))
        modules = [link for link in parser.links if '#module-' in link]
        self.assertEqual(len(modules), 35)
        for link in modules:
            path, fragment = link.split('#', 1)
            target = Links()
            target.feed((DIR / path).read_text(encoding='utf-8'))
            self.assertEqual(target.ids.count(fragment), 1, link)
        index = (DIR / 'index.html').read_text(encoding='utf-8')
        self.assertNotIn('full module text not received', index)
        self.assertNotIn('source incomplete', index)

    def test_parent_documents_include_complete_eiis(self):
        for name in STANDARDS:
            text = (DIR / (name + '.html')).read_text(encoding='utf-8')
            self.assertNotIn('\ufffd', text)
            self.assertIn('ELGA', text)
            self.assertIn('https://originopenfoundation.org/content/elga/' + name + '.html', text)
        eiis = (DIR / 'eiis.html').read_text(encoding='utf-8')
        self.assertNotIn('forwarded source ends during ECIM', eiis)
        self.assertIn('Material and construction.', eiis)
        self.assertIn('Modernize electrical infrastructure because the requirements justify', eiis)
        for module in ('ectm', 'ecim', 'ejim', 'eidm', 'eimm'):
            self.assertIn(f'id="module-{module}"', eiis)

    def test_map_registry_and_header_include_elga(self):
        registry = json.loads((ROOT / 'data/oof-architecture-registry.json').read_text(encoding='utf-8'))
        matches = [item for item in registry['architectures'] if item['acronym'] == 'ELGA']
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]['standardCount'], 7)
        self.assertIn('burgerRefElgaMenu', (ROOT / 'header.html').read_text(encoding='utf-8'))

    def test_search_and_sitemap_contain_all_parent_pages(self):
        search = json.loads((ROOT / 'search-index.json').read_text(encoding='utf-8'))
        urls = {item.get('url') for item in search}
        sitemap = (ROOT / 'sitemap.xml').read_text(encoding='utf-8')
        for name in STANDARDS:
            path = f'content/elga/{name}.html'
            self.assertIn(path, urls)
            self.assertIn('https://originopenfoundation.org/' + path, sitemap)


if __name__ == '__main__':
    unittest.main()
