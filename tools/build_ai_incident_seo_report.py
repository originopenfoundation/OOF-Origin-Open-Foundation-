#!/usr/bin/env python3
"""Create local SEO handover files from measured before/after inventories."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PHRASES = [
    'AI Incident Map', 'AI Accident Map', 'Global AI Incident Map', 'Global AI Accident Map',
    'AI Incident Database', 'AI Accident Database', 'AI Incident Tracker', 'AI Failure Database',
    'AI Incident Analysis', 'AI Accident Analysis', 'Historical AI Incidents', 'Historical AI Accidents',
    'AI Incident Prevention', 'AI Risk Analysis', 'AI Safety Incidents', 'AI Governance Intelligence',
    'AI Incident Intelligence', 'Artificial Intelligence Accidents', 'Artificial Intelligence Incidents',
    'AI Incident Statistics',
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--before', required=True, type=Path)
    parser.add_argument('--after', required=True, type=Path)
    parser.add_argument('--output-dir', required=True, type=Path)
    args = parser.parse_args()
    before = json.loads(args.before.read_text(encoding='utf-8'))
    after = json.loads(args.after.read_text(encoding='utf-8'))
    destination = args.output_dir.resolve()
    if destination.is_relative_to(ROOT.resolve()) or destination.exists():
        raise ValueError('Use a new report directory outside the website repository')
    destination.mkdir(parents=False)
    summary = {key: value for key, value in after.items() if key != 'pages'}
    mapping = [{'id': f'SEO-K{number:02}', 'phrase': phrase,
                'potentialDestination': '/ai-incidents/map/' if 'Map' in phrase else '/ai-incidents/incidents/',
                'status': 'intent mapping, not a measured ranking or claim of dedicated content'}
               for number, phrase in enumerate(PHRASES, 1)]
    acceptance = {
        'scope': 'Local generated HTML only unless explicitly stated; not a production or Google indexing certification.',
        'items': [
            {'id': 'SEO-A01', 'status': 'PASS' if before['records'] == after['records'] == after['pagesChecked'] else 'FAIL', 'evidence': 'Public record count and local page inventory.'},
            {'id': 'SEO-A02', 'status': 'PARTIAL', 'evidence': 'Main title and descriptive introduction updated locally; production review remains.'},
            {'id': 'SEO-A03', 'status': 'PARTIAL', 'evidence': 'Map title and location limitations updated locally; complete browser regression remains.'},
            {'id': 'SEO-A04', 'status': 'PASS' if not after['issueCounts'] else 'PARTIAL', 'evidence': 'Local generated page inventory.'},
            {'id': 'SEO-A05', 'status': 'PARTIAL', 'evidence': 'All local canonical pages checked; HTTP responses for the full collection were not checked.'},
            {'id': 'SEO-A06', 'status': 'PARTIAL', 'evidence': 'Static HTML inspected locally; search-engine discovery is not verified.'},
            {'id': 'SEO-A07', 'status': 'PARTIAL', 'evidence': 'Dated static snapshot generated; failure-mode browser validation remains.'},
            {'id': 'SEO-A08', 'status': 'PASS' if not after['issueCounts'].get('missing-map-link') else 'FAIL', 'evidence': 'Map href checked in every local incident page.'},
            {'id': 'SEO-A09', 'status': 'PARTIAL', 'evidence': 'XML parsed and local incident canonical entries checked; full live HTTP validation remains.'},
            {'id': 'SEO-A10', 'status': 'PASS' if not after['issueCounts'].get('canonical-mismatch') else 'FAIL', 'evidence': 'One matching canonical checked per local incident page.'},
            {'id': 'SEO-A11', 'status': 'PARTIAL', 'evidence': 'Live robots.txt was inspected; this is not an access-control verification.'},
            {'id': 'SEO-A12', 'status': 'PASS' if not after['issueCounts'].get('duplicate-title') and not after['issueCounts'].get('duplicate-description') else 'FAIL', 'evidence': 'Local incident titles and descriptions compared.'},
            {'id': 'SEO-A13', 'status': 'PARTIAL', 'evidence': 'Generator and workflow checks updated locally; deployment and future scheduled run not verified.'},
            {'id': 'SEO-A14', 'status': 'PARTIAL', 'evidence': 'Existing crawlable incident index remains; dedicated historical analyses are not established.'},
            {'id': 'SEO-A15', 'status': 'PARTIAL', 'evidence': 'JSON-LD syntax checked; comprehensive schema and rich-result validation not performed.'},
            {'id': 'SEO-A16', 'status': 'NOT TESTED', 'evidence': 'Google Search Console access and sitemap submission not verified.'},
            {'id': 'SEO-A17', 'status': 'NOT TESTED', 'evidence': 'No verified Search Console performance data was available.'},
            {'id': 'SEO-A18', 'status': 'PARTIAL', 'evidence': 'Local interactive map loaded; full mobile and failure-mode regression remains.'},
            {'id': 'SEO-A19', 'status': 'FAIL', 'evidence': 'The existing candidate queue is publicly reachable; private storage migration is not complete.'},
            {'id': 'SEO-A20', 'status': 'NOT TESTED', 'evidence': 'Full website and production regression is not complete.'},
        ],
    }
    files = {
        'OOF_AII_SEO_PAGE_INVENTORY.json': after['pages'],
        'OOF_AII_SEO_KEYWORD_MAPPING.json': mapping,
        'OOF_AII_SEO_INDEXABILITY_REPORT.json': {'before': {k: v for k, v in before.items() if k != 'pages'}, 'after': summary,
                                                  'httpCoverage': 'NOT TESTED for all pages', 'googleIndexing': 'NOT VERIFIED'},
        'OOF_AII_SEO_ACCEPTANCE_MATRIX.json': acceptance,
    }
    for name, value in files.items():
        (destination / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    lines = [
        '# OOF AI Incident SEO Build 001: Local Audit', '',
        f"Generated: {datetime.now(timezone.utc).isoformat(timespec='seconds')}", '',
        '**Overall status: PARTIAL.** Local implementation and checks do not prove Google indexing or production acceptance.', '',
        '| Measurement | Before | After |', '| --- | ---: | ---: |',
    ]
    for key in ('records', 'pagesChecked', 'uniqueTitles', 'uniqueDescriptions'):
        lines.append(f'| {key} | {before.get(key)} | {after.get(key)} |')
    lines.extend(['', f"Before issues: `{json.dumps(before.get('issueCounts', {}), sort_keys=True)}`.",
                  f"After issues: `{json.dumps(after.get('issueCounts', {}), sort_keys=True)}`.", '',
                  'The check inspects local generated HTML, sitemap membership, canonical tags, titles, descriptions, map links, identifiers and JSON-LD syntax. It does not test all HTTP responses, all links, semantic schema validity, Google indexing, ranking or user traffic.', '',
                  'The existing candidate queue is publicly reachable. A private, durable review-state migration is still required. Search Console access, full mobile and failure-mode testing, and production verification remain open.', ''])
    (destination / 'OOF_AII_SEO_BUILD_001_FINAL_AUDIT.md').write_text('\n'.join(lines), encoding='utf-8')
    print(f'Wrote local report files to {destination}')


if __name__ == '__main__':
    main()
