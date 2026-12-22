#!/usr/bin/env python3
"""Check generated public incident pages without accessing private data."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = 'https://originopenfoundation.org'


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ''
        self.description = ''
        self.canonicals = []
        self.links = []
        self.robots = []
        self.headings = []
        self.jsonld = []
        self._title = False
        self._heading = False
        self._script = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'title':
            self._title = True
        if tag == 'h1':
            self._heading = True
            self.headings.append('')
        if tag == 'meta' and attrs.get('name', '').lower() == 'description':
            self.description = attrs.get('content', '').strip()
        if tag == 'meta' and attrs.get('name', '').lower() in {'robots', 'googlebot'}:
            self.robots.append(attrs.get('content', '').lower())
        if tag == 'link' and 'canonical' in attrs.get('rel', '').lower().split():
            self.canonicals.append(attrs.get('href', ''))
        if tag == 'a' and attrs.get('href'):
            self.links.append(attrs['href'])
        if tag == 'script' and attrs.get('type', '').lower() == 'application/ld+json':
            self._script = True
            self.jsonld.append('')

    def handle_endtag(self, tag):
        if tag == 'title':
            self._title = False
        if tag == 'h1':
            self._heading = False
        if tag == 'script':
            self._script = False

    def handle_data(self, data):
        if self._title:
            self.title += data
        if self._heading:
            self.headings[-1] += data
        if self._script:
            self.jsonld[-1] += data


def audit(root: Path = ROOT) -> dict:
    index = json.loads((root / 'data/ai-incidents/public/incident-index.json').read_text(encoding='utf-8'))
    sitemap = ElementTree.parse(root / 'sitemap.xml')
    urls = {node.text for node in sitemap.iter() if node.tag.rsplit('}', 1)[-1] == 'loc'}
    pages, titles, descriptions = [], Counter(), Counter()
    for item in index.get('items', []):
        url = item.get('detailUrl') or ''
        path = urlsplit(url).path
        entry = {'id': item.get('id'), 'path': path, 'issues': []}
        issues = entry['issues']
        if not path.startswith('/ai-incidents/incidents/') or '..' in path.split('/'):
            issues.append('invalid-detail-path')
            pages.append(entry)
            continue
        target = root / path.lstrip('/') / 'index.html'
        if not target.is_file():
            issues.append('missing-page')
            pages.append(entry)
            continue
        source = target.read_text(encoding='utf-8')
        parser = PageParser()
        parser.feed(source)
        title = ' '.join(parser.title.split())
        description = ' '.join(parser.description.split())
        canonical = ORIGIN + path
        if title:
            titles[title] += 1
        else:
            issues.append('missing-title')
        if description:
            descriptions[description] += 1
        else:
            issues.append('missing-description')
        if len(parser.headings) != 1 or not parser.headings[0].strip():
            issues.append('missing-or-duplicate-h1')
        if parser.canonicals != [canonical]:
            issues.append('canonical-mismatch')
        if canonical not in urls:
            issues.append('missing-sitemap-entry')
        if '/ai-incidents/map/' not in parser.links:
            issues.append('missing-map-link')
        if any('noindex' in value for value in parser.robots):
            issues.append('noindex')
        if str(item.get('id') or '') not in source:
            issues.append('missing-incident-id')
        if not parser.jsonld:
            issues.append('missing-structured-data')
        for value in parser.jsonld:
            try:
                json.loads(value)
            except json.JSONDecodeError:
                issues.append('invalid-json-ld')
                break
        entry.update({'title': title, 'description': description})
        pages.append(entry)
    for entry in pages:
        if entry.get('title') and titles[entry['title']] > 1:
            entry['issues'].append('duplicate-title')
        if entry.get('description') and descriptions[entry['description']] > 1:
            entry['issues'].append('duplicate-description')
    counts = Counter(issue for entry in pages for issue in entry['issues'])
    if index.get('total') != len(pages):
        counts['record-count-mismatch'] += 1
    identifiers = [entry.get('id') for entry in pages]
    if any(not identifier for identifier in identifiers) or len(set(identifiers)) != len(identifiers):
        counts['missing-or-duplicate-incident-id'] += 1
    return {'records': index.get('total'), 'pagesChecked': len(pages),
            'uniqueTitles': len(titles), 'uniqueDescriptions': len(descriptions),
            'issueCounts': dict(sorted(counts.items())), 'pages': pages}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='Write a local report outside the website repository')
    parser.add_argument('--strict', action='store_true', help='Fail if any checked page has an issue')
    args = parser.parse_args()
    result = audit()
    if args.output:
        output = args.output.resolve()
        if output.is_relative_to(ROOT.resolve()) or output.exists():
            raise ValueError('Use a new report path outside the website repository')
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: value for key, value in result.items() if key != 'pages'}, indent=2))
    if args.strict and result['issueCounts']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
