import hashlib
import json
import unittest

from tools import verify_incident_publication as publication


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.files = {path: ('data for ' + path).encode() for path in publication.CHECKED}
        self.manifest = {'datasetVersion': 'release-1', 'artifactsSha256': {
            path: hashlib.sha256(data).hexdigest() for path, data in self.files.items()
        }}
        self.files['data/ai-incidents/public/release-manifest.json'] = json.dumps(self.manifest).encode()

    def test_matching_release(self):
        self.assertTrue(publication.matches(self.manifest, self.files.__getitem__))

    def test_stale_manifest_or_partial_deployment_is_not_accepted(self):
        self.files[publication.CHECKED[0]] = b'stale data'
        self.assertFalse(publication.matches(self.manifest, self.files.__getitem__))
        self.files['data/ai-incidents/public/release-manifest.json'] = b'{"datasetVersion":"old"}'
        self.assertFalse(publication.matches(self.manifest, self.files.__getitem__))

    def test_missing_hash_is_not_accepted(self):
        del self.manifest['artifactsSha256'][publication.CHECKED[0]]
        self.assertFalse(publication.matches(self.manifest, self.files.__getitem__))


if __name__ == '__main__':
    unittest.main()
