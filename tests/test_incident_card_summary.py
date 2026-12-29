import unittest
from tools.ai_incidents import _search_projection


class IncidentCardSummaryTests(unittest.TestCase):
    def test_search_projection_keeps_a_bounded_source_summary(self):
        value = _search_projection({'summary': 'A ' * 300})['summary']
        self.assertLessEqual(len(value), 240)
        self.assertTrue(value.endswith('...'))

    def test_missing_summary_stays_unknown(self):
        self.assertIsNone(_search_projection({})['summary'])
