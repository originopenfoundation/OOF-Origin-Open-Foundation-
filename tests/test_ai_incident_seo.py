import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from tools.build_ai_incident_pages import architecture_markup, build_incident_detail, build_snapshot_markup, category_markup, universal_intelligence_markup, related_index, related_incidents, related_markup
from tools.audit_ai_incident_seo import audit
from tools.ai_incidents import FileIncidentRepository, public_incident_slug


class IncidentSeoTests(unittest.TestCase):
    def test_category_disclosure_links_to_filter(self):
        record = {'title': 'Ransomware affected a hospital', 'sources': [{'sourceId': 'one'}]}
        page = category_markup(record)
        self.assertIn('/ai-incidents/?category=IC03', page)
        self.assertIn('not independently verified', page)
        self.assertEqual(category_markup({'title': 'Unknown issue'}), '')

    def test_static_architecture_candidate_is_not_presented_as_confirmed(self):
        candidate = {'role': 'Primary', 'label': 'Example architecture'}
        analysis = {'analysisType': 'Automated', 'reviewStatus': 'Not reviewed',
                    'architectureAnalysis': {'primaryArchitecture': candidate}}
        page = architecture_markup(analysis)
        self.assertIn('Candidate architecture', page)
        self.assertIn('review required', page)
        self.assertNotIn('Primary architecture', page)
        analysis.update(analysisType='Manual', reviewStatus='Completed')
        self.assertIn('Primary architecture', architecture_markup(analysis))

    def test_related_incidents_use_specific_shared_names_not_generic_architectures(self):
        base = {'id': 'OOF-AII-000001', 'organization': 'Example Corp', 'system': 'Example Model', 'title': 'First', 'summary': 'Example Corp used Example Model.'}
        same = {'id': 'OOF-AII-000002', 'organization': 'Example Corp', 'system': 'Example Model', 'title': 'Second', 'summary': 'Example Corp used Example Model.'}
        other = {'id': 'OOF-AII-000003', 'organization': 'Other Corp', 'system': 'Other Model', 'title': 'Third'}
        unknown = {'id': 'OOF-AII-000004', 'organization': 'Unknown', 'system': 'AI system', 'title': 'Fourth'}
        matches = related_incidents(base, related_index([base, same, other, unknown]))
        self.assertEqual([item['id'] for item in matches], ['OOF-AII-000002'])
        self.assertEqual(matches[0]['relationshipReasons'], ['Shared organization name', 'Shared named system'])
        page = related_markup(matches)
        self.assertIn('/ai-incidents/incidents/oof-aii-000002-second/', page)
        self.assertIn('do not establish a shared cause', page)
        self.assertEqual(related_markup([]), '')
        self.assertEqual(related_incidents(unknown, related_index([unknown, {**other, 'system': 'AI system', 'organization': 'Unknown'}])), [])
        uncertain = {'id': 'OOF-AII-000005', 'system': 'maybe', 'title': 'An unrelated event', 'summary': 'A bot failed.'}
        self.assertEqual(related_incidents(uncertain, related_index([uncertain, {**other, 'system': 'maybe'}])), [])

    def test_snapshot_includes_ten_escaped_source_summaries(self):
        records = [{'id': f'OOF-AII-{n:06}', 'title': f'Reported incident {n}',
                    'reportedAt': f'2023-02-{n:02}', 'summary': f'Source reported event {n} <script>'}
                   for n in range(1, 13)]
        page = build_snapshot_markup(records, {'totalIncidents': 12, 'generatedAt': '2026-12-22T09:05:56Z'})
        self.assertEqual(page.count('<li>'), 10)
        self.assertIn('Source reported event 12 &lt;script&gt;', page)
        self.assertNotIn('Source reported event 1 &lt;script&gt;', page)
        self.assertNotIn('<script>', page)

    def test_snapshot_is_dated_crawlable_and_source_bounded(self):
        records = [{'id': 'OOF-AII-123456', 'title': 'A reported AI incident', 'reportedAt': '2023-02-01'}]
        page = build_snapshot_markup(records, {'totalIncidents': 1, 'generatedAt': '2026-12-22T09:05:56Z'})
        self.assertIn('1 public incident records', page)
        self.assertIn('2026-12-22T09:05:56Z', page)
        self.assertIn('/ai-incidents/incidents/oof-aii-123456-a-reported-ai-incident/', page)
        self.assertIn('/ai-incidents/map/', page)
        self.assertIn('not necessarily an accident', page)
        self.assertIn('oof-incident-static-snapshot', page)
        self.assertNotIn('class="oof-incident-operations"', page)
        with self.assertRaises(ValueError):
            build_snapshot_markup(records, {'totalIncidents': 0, 'generatedAt': '2026-12-22T09:05:56Z'})
        with self.assertRaises(ValueError):
            build_snapshot_markup(records, {'totalIncidents': 1})

    def test_detail_links_to_map_and_excludes_null_structured_context(self):
        record = {'id': 'OOF-AII-123456', 'title': 'A reported incident',
                  'sources': [{'sourceId': 'one', 'url': 'https://example.test/'}]}
        page = build_incident_detail(record)
        self.assertIn('href="/ai-incidents/map/"', page)
        self.assertIn('not a ranking of national risk', page)
        self.assertIn('Record reported date', page)
        structured = json.loads(page.split('<script type="application/ld+json">', 1)[1].split('</script>', 1)[0])
        self.assertEqual(structured['about'], ['AI incident intelligence'])

    def test_inventory_detects_missing_map_link_and_canonical(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / 'ai-incidents/incidents/example/index.html'
            target.parent.mkdir(parents=True)
            data = root / 'data/ai-incidents/public/incident-index.json'
            data.parent.mkdir(parents=True)
            data.write_text(json.dumps({'total': 1, 'items': [{'id': 'OOF-AII-1', 'detailUrl': '/ai-incidents/incidents/example/'}]}), encoding='utf-8')
            (root / 'sitemap.xml').write_text('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://originopenfoundation.org/ai-incidents/incidents/example/</loc></url></urlset>', encoding='utf-8')
            target.write_text('<html><head><title>Example</title><meta name="description" content="Description"><script type="application/ld+json">{}</script></head><body><h1>OOF-AII-1</h1></body></html>', encoding='utf-8')
            self.assertEqual(audit(root)['issueCounts'], {'canonical-mismatch': 1, 'missing-map-link': 1})

    def test_six_intelligence_layers_preserve_unknowns_and_withhold_unavailable_analysis(self):
        record = {'summary': 'A & B were reported', 'country': None, 'occurredAt': None}
        hidden = {'analysisStatus': 'GOVERNANCE_ANALYSIS_PENDING', 'primaryGovernanceProblem': 'Do not publish',
                  'preventionGuidance': {'whatShouldBeImplemented': {'protectiveMechanism': 'Do not publish'}}}
        page = universal_intelligence_markup(record, hidden, {})
        for heading in ('Incident Overview', 'Technical Intelligence', 'OOF® Analysis', 'Risk Applicability',
                        'Solutions &amp; Prevention', 'Protection Verification', 'Sources &amp; Evidence'):
            self.assertIn(heading, page)
        self.assertIn('A &amp; B were reported', page)
        self.assertIn('Event date:</b> Not established', page)
        self.assertNotIn('Do not publish', page)
        self.assertIn('does not mean that protection has been tested or verified', page)
        self.assertIn('href="#incident-sources"', page)
        available = {'analysisStatus': 'AUTOMATED_ANALYSIS_AVAILABLE', 'primaryGovernanceProblem': '<script>unsafe</script>'}
        rendered = universal_intelligence_markup(record, available, {})
        self.assertIn('&lt;script&gt;unsafe&lt;/script&gt;', rendered)
        self.assertNotIn('<script>unsafe</script>', rendered)

    def test_title_update_preserves_public_incident_address(self):
        record = {'id': 'OOF-AII-123456', 'slug': 'source-slug', 'title': 'Original incident title',
                  'eventType': 'Incident', 'evidenceConfidence': 'Unverified', 'publicationStatus': 'Monitored',
                  'createdAt': '2026-01-01', 'updatedAt': '2026-01-01',
                  'architectureRelevance': {'status': 'NOT_ASSESSED'},
                  'sources': [{'sourceId': 'one', 'url': 'https://example.test/'}]}
        with tempfile.TemporaryDirectory() as directory:
            repo = FileIncidentRepository(Path(directory) / 'store.json')
            repo.upsert_sources([record])
            original = public_incident_slug(repo.list()[0])
            repo.upsert_sources([{**record, 'title': 'Corrected incident title', 'updatedAt': '2026-01-02'}])
            updated = repo.list()[0]
            self.assertEqual(updated['title'], 'Corrected incident title')
            self.assertEqual(public_incident_slug(updated), original)
            self.assertIn(f'/ai-incidents/incidents/{original}/', build_incident_detail(updated))
            repo.upsert_sources([{**updated, 'canonicalSlug': 'oof-aii-123456-untrusted-replacement'}])
            self.assertEqual(public_incident_slug(repo.list()[0]), original)
            with self.assertRaises(ValueError):
                public_incident_slug({**updated, 'canonicalSlug': '../invalid'})


if __name__ == '__main__':
    unittest.main()
