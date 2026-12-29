"""Inventory ELGA's existing documents before targeted source retrieval.

This command never searches mail or modifies the website. A document being
present is not proof that its text matches the authoritative source.
"""
from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / 'content' / 'elga' / 'index.html'
REGISTRY = ROOT / 'data' / 'oof-architecture-registry.json'
MODULE = re.compile(r'^([A-Z][A-Z0-9]{1,9})\s+[—–-]\s+(.+?\bModule)\b')


class IndexParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.active = False
        self.nav_depth = 0
        self.item = None
        self.modules = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'nav' and attrs.get('aria-label') == 'ELGA standards and modules':
            self.active = True
            self.nav_depth = 1
            return
        if not self.active:
            return
        if tag == 'nav':
            self.nav_depth += 1
        if tag == 'li' and self.item is None:
            self.item = {'text': '', 'href': None}
        elif tag == 'a' and self.item is not None and self.item['href'] is None:
            self.item['href'] = attrs.get('href')

    def handle_data(self, data):
        if self.active and self.item is not None:
            self.item['text'] += data

    def handle_endtag(self, tag):
        if not self.active:
            return
        if tag == 'li' and self.item is not None:
            label = ' '.join(self.item['text'].split())
            match = MODULE.match(label)
            if match:
                self.modules.append({'id': match.group(1), 'name': match.group(2),
                                     'href': self.item['href'], 'label': label})
            self.item = None
        elif tag == 'nav':
            self.nav_depth -= 1
            if not self.nav_depth:
                self.active = False


def inspect(root: Path = ROOT) -> dict:
    registry = json.loads((root / REGISTRY.relative_to(ROOT)).read_text(encoding='utf-8'))
    architectures = registry.get('architectures', []) + registry.get('developmentArchitectures', [])
    matches = [item for item in architectures if item.get('id', '').lower() == 'elga']
    if len(matches) != 1:
        raise ValueError('ELGA registry entry is missing or ambiguous')
    architecture = matches[0]
    standards = []
    for standard in architecture.get('standards', []):
        target = (root / standard['url']).resolve()
        if not target.is_relative_to(root.resolve()):
            raise ValueError('Standard path escapes the repository')
        standards.append({'name': standard['name'], 'path': standard['url'],
                          'status': 'PRESENT_REQUIRES_SOURCE_COMPARISON' if target.is_file() else 'MISSING'})
    index = root / INDEX.relative_to(ROOT)
    parser = IndexParser()
    parser.feed(index.read_text(encoding='utf-8'))
    if not parser.modules:
        raise ValueError('ELGA module index is missing or unrecognizable')
    modules = []
    for module in parser.modules:
        href = module['href']
        status = 'PRESENT_REQUIRES_SOURCE_COMPARISON'
        if not href:
            status = 'MISSING_FULL_MODULE'
        else:
            parsed = urlsplit(href)
            if parsed.scheme or parsed.netloc:
                raise ValueError('ELGA module link is not local')
            target = (index.parent / unquote(parsed.path)).resolve()
            if not target.is_relative_to(root.resolve()):
                raise ValueError('ELGA module link escapes the repository')
            if not target.is_file():
                status = 'MISSING_DOCUMENT'
            elif not parsed.fragment or not re.search(r'\bid=["\']' + re.escape(parsed.fragment) + r'["\']', target.read_text(encoding='utf-8')):
                status = 'MISSING_MODULE_ANCHOR'
            elif 'source incomplete' in module['label'].lower():
                status = 'INCOMPLETE_SOURCE'
        modules.append({**module, 'status': status})
    deficiencies = [item for item in standards + modules if item['status'] not in {'PRESENT_REQUIRES_SOURCE_COMPARISON'}]
    return {'architecture': 'ELGA', 'standards': standards, 'modules': modules,
            'deficiencies': deficiencies,
            'limitation': 'Presence and anchors do not establish completeness, closing statements, or source fidelity. Search historical mail only for a specifically identified deficiency.'}


if __name__ == '__main__':
    result = inspect()
    print(json.dumps(result, ensure_ascii=False, indent=2))
