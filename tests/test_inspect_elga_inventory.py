import unittest
from tools.inspect_elga_inventory import inspect


class ElgaInventoryTests(unittest.TestCase):
    def test_inventory_identifies_known_source_gaps_without_claiming_completeness(self):
        result = inspect()
        self.assertEqual(len(result['standards']), 7)
        self.assertEqual(len(result['modules']), 35)
        statuses = {item['id']: item['status'] for item in result['modules']}
        self.assertEqual(statuses['ECIM'], 'INCOMPLETE_SOURCE')
        for module in ('EJIM', 'EIDM', 'EIMM'):
            self.assertEqual(statuses[module], 'MISSING_FULL_MODULE')
        self.assertEqual(statuses['ECTM'], 'PRESENT_REQUIRES_SOURCE_COMPARISON')

    def test_inventory_contains_no_false_complete_status(self):
        result = inspect()
        self.assertFalse(any(item['status'] == 'COMPLETE' for item in result['standards'] + result['modules']))
