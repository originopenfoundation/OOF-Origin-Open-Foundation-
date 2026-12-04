import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import build_ai_compatibility as build


class MetadataEscapingTest(unittest.TestCase):
    def test_title_and_json_backslashes_are_not_treated_as_replacement_escapes(self):
        with tempfile.TemporaryDirectory() as directory:
            page = Path(directory) / "incident.html"
            page.write_text("<html><head><title>Old</title></head><body></body></html>", encoding="utf-8")
            title = r"Incident involving D:\data\archive"
            data = json.dumps({"name": title})
            block = '<script type="application/ld+json">' + data + '</script>'
            with patch.object(build, "metadata_block", return_value=block):
                build.inject_metadata({"path": page, "title": title})
            source = page.read_text(encoding="utf-8")
            self.assertIn("<title>" + title + "</title>", source)
            script = re.search(r'<script type="application/ld\+json">(.*?)</script>', source).group(1)
            self.assertEqual(json.loads(script)["name"], title)


if __name__ == "__main__":
    unittest.main()
