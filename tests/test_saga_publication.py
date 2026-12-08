"""Checks for the public SAGA index and its module navigation."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAGA = ROOT / "content" / "saga"


class SagaPublicationTests(unittest.TestCase):
    def test_all_module_links_resolve(self):
        index = (SAGA / "saga-complete-index.html").read_text(encoding="utf-8")
        links = re.findall(r'href="(saga-[a-z]+\.html)#(module-[a-z]+)"', index)
        self.assertEqual(len(links), 60)
        self.assertEqual(len(set(links)), 60)
        for path, anchor in links:
            with self.subTest(path=path, anchor=anchor):
                self.assertIn(f'id="{anchor}"', (SAGA / path).read_text(encoding="utf-8"))

    def test_draft_status_and_navigation_are_present(self):
        architecture_index = (ROOT / "oof-structured-architecture-index.html").read_text(encoding="utf-8")
        header = (ROOT / "header.html").read_text(encoding="utf-8")
        self.assertRegex(architecture_index, r'data-oof-status="development"[^>]*>SAGA')
        self.assertIn("saga-complete-index.html", header)
        self.assertIn("Canonical Adoption Pending", architecture_index)

    def test_eoir_image_and_previous_version_exist(self):
        page = (ROOT / "content/e/eoir-end-to-end-operational-integrity-reference-model-v2.html").read_text(encoding="utf-8")
        self.assertIn("OOF-EOIR-final-2026-12-08.png", page)
        self.assertTrue((ROOT / "assets/images/OOF-EOIR-final-2026-12-08.png").is_file())
        self.assertTrue((ROOT / "content/e/eoir-end-to-end-operational-integrity-reference-model.html").is_file())


if __name__ == "__main__":
    unittest.main()
