import unittest

from tools.ai_incidents import source_queue_metrics


class SourceMetricsTests(unittest.TestCase):
    def test_rejections_and_unchanged_are_not_asserted_to_be_duplicates(self):
        metrics = source_queue_metrics(10, 2, {'added': 3, 'refreshed': 1})
        self.assertEqual(metrics['recordsNormalized'], 8)
        self.assertEqual(metrics['recordsRejected'], 2)
        self.assertEqual(metrics['recordsNotNewOrRefreshed'], 4)
        self.assertIsNone(metrics['duplicatesDetected'])
        self.assertEqual(metrics['duplicatesStatus'], 'NOT_MEASURED')

    def test_inconsistent_counts_are_rejected(self):
        for retrieved, rejected, added, refreshed in [(2, 3, 0, 0), (3, 1, 2, 1), (-1, 0, 0, 0)]:
            with self.subTest(retrieved=retrieved), self.assertRaises(ValueError):
                source_queue_metrics(retrieved, rejected, {'added': added, 'refreshed': refreshed})


if __name__ == '__main__':
    unittest.main()
