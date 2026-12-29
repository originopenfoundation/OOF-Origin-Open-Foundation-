import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from tools import incident_watch as watch


FEED = b'<rss><channel><item><description>https://incidentdatabase.ai/cite/42#88</description></item></channel></rss>'
PAGE = b'''<title>Incident 42: Test incident</title><meta name="description" content="Test report">
<div data-testid="Incident Date">2025-01-01</div><div id="r88" data-testid="incident-report-card"></div>'''


class WatchTests(unittest.TestCase):
    def test_only_unchanged_review_and_unique_verified_records_pass(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'queue.json'
            rows = []
            for n, title in enumerate(['Case A', 'Case B', 'Case C', 'Case C'], 1):
                row = watch.ai.AIIDWeeklyExcelAdapter().normalize({'Incident ID': n, 'title': title})
                if n <= 2:
                    row['sourceReviewRequired'] = True
                else:
                    row['evidenceConfidence'] = 'Verified'
                rows.append(row)
            watch.ai.queue_candidates(rows, [], path)
            for n in (1, 2):
                watch.ai.review_source_candidate(f'aiid:{n}', 'accept', 'reviewer', 'checked', [], path)
            payload = watch.ai.read_json(path, {})
            for item in payload['candidates']:
                if item['record']['title'] == 'Case B':
                    item['record']['title'] = 'Modified'
            watch.ai.write_atomic_json(path, payload)
            watch.ai.check_publication_queue([], path)
            ready = [i['record']['title'] for i in watch.ai.read_json(path, {})['candidates']
                     if i['candidateKind'] == 'new']
            self.assertCountEqual(ready, ['Case A', 'Case C'])

    def test_feed_and_citation_are_not_independent(self):
        with patch.object(watch, 'fetch', side_effect=[FEED, PAGE]):
            record, = watch.rss_candidates(set())
        self.assertTrue(record['sourceReviewRequired'])
        self.assertEqual(record['publicationStatus'], 'Pending Review')
        self.assertEqual(record['sources'][0]['sourceId'], 'aiid:42')

    def test_mismatch_and_replay(self):
        with patch.object(watch, 'fetch', side_effect=[FEED, PAGE.replace(b'r88', b'r89')]):
            self.assertEqual(list(watch.rss_candidates(set())), [])
        with patch.object(watch, 'fetch', side_effect=[FEED]):
            self.assertEqual(list(watch.rss_candidates({'aiid:42'})), [])

    def test_missing_event_date_is_queued_for_review(self):
        page = PAGE.replace(b'<div data-testid="Incident Date">2025-01-01</div>', b'')
        with patch.object(watch, 'fetch', side_effect=[FEED, page]):
            record, = watch.rss_candidates(set())
        self.assertIsNone(record['occurredAt'])
        self.assertTrue(record['sourceReviewRequired'])
        self.assertEqual(record['publicationStatus'], 'Pending Review')

    def test_invalid_or_future_event_date_is_held(self):
        for value in (b'not-a-date', b'9999-12-31'):
            page = PAGE.replace(b'2025-01-01', value)
            with self.subTest(value=value), patch.object(watch, 'fetch', side_effect=[FEED, page]):
                self.assertEqual(list(watch.rss_candidates(set())), [])

    def test_new_records_need_verification_and_unique_identity(self):
        record = watch.ai.AIIDWeeklyExcelAdapter().normalize({'Incident ID': 42, 'title': 'Test incident'})
        self.assertTrue(watch.ai.require_source_review(record, {})['sourceReviewRequired'])
        record['evidenceConfidence'] = 'Verified'
        self.assertIs(watch.ai.require_source_review(record, {}), record)
        other = dict(record, id='other', sources=[{'sourceId': 'other'}])
        self.assertTrue(watch.ai.require_source_review(record, {'other': other})['sourceReviewRequired'])

    def test_bad_record_does_not_hide_later_new_source_record(self):
        class Adapter:
            name = 'TestSource'
            def fetch_new_records(self, since):
                return ['bad', 'known', 'new']
            def normalize(self, row):
                if row == 'bad':
                    raise ValueError('malformed')
                return {'sources': [{'sourceId': row}]}
        self.assertTrue(watch.has_unseen_record(Adapter(), {'known'}))
        self.assertFalse(watch.has_unseen_record(Adapter(), {'known', 'new'}))

    def test_source_fetch_error_is_not_treated_as_no_updates(self):
        class Adapter:
            name = 'TestSource'
            def fetch_new_records(self, since):
                raise OSError('source unavailable')
        with self.assertRaises(OSError):
            watch.has_unseen_record(Adapter(), set())
