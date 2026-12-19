import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / 'content/v/vericycle-universal-reference-model.html'


class VericycleReferenceModelTest(unittest.TestCase):
    def test_reference_model_has_complete_numbered_sections_and_image(self):
        html = PAGE.read_text(encoding='utf-8')
        self.assertIn('OOF-VERICYCLE-URM-001', html)
        self.assertIn('<strong>Version:</strong> 3.0', html)
        numbers = {int(number) for number in re.findall(r'<h2[^>]*>\s*(\d+)\.', html)}
        self.assertEqual(numbers, set(range(1, 36)))
        self.assertIn('oof-vericycle-universal-reference-model.png', html)
        self.assertTrue((ROOT / 'assets/images/oof-vericycle-universal-reference-model.png').is_file())
        self.assertIn('VERIFICATION WITHOUT CORRECTION IS INCOMPLETE GOVERNANCE.', html)

    def test_reference_is_linked_from_menu_and_methodology_index(self):
        menu = (ROOT / 'header.html').read_text(encoding='utf-8')
        index = (ROOT / 'content/m/methodology-index.html').read_text(encoding='utf-8')
        self.assertIn('content/v/vericycle-universal-reference-model.html', menu)
        self.assertIn('../v/vericycle-universal-reference-model.html', index)


if __name__ == '__main__':
    unittest.main()
