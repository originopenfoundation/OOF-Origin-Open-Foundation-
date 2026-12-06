import unittest

from tools.incident_intelligence_v2 import confidence_dimensions, evidence_snapshot, uncertainty_notes


def record(sources):
    return {"id": "TEST-INCIDENT", "summary": "A reported event.", "sources": sources}


class IndependenceEvidenceTests(unittest.TestCase):
    def test_different_publishers_do_not_establish_independence(self):
        result = evidence_snapshot(record([
            {"sourceId": "one", "publisher": "First publisher", "url": "https://example.org/a"},
            {"sourceId": "two", "publisher": "Another publisher", "url": "https://example.net/b"},
        ]))
        self.assertEqual(result["publicEvidenceStatus"], "Source-Reported")
        self.assertEqual(result["corroboration"]["independentSourceCount"], 0)
        self.assertEqual(result["corroboration"]["status"], "Independence unverified")

    def test_documented_independence_alone_does_not_prove_agreement(self):
        sources = [{"sourceId": str(n), "publisher": str(n), "independenceGroup": str(n),
                    "independenceVerified": True, "independenceEvidence": "Recorded assessment"} for n in (1, 2)]
        result = evidence_snapshot(record(sources))
        self.assertEqual(result["corroboration"]["independentSourceCount"], 2)
        self.assertEqual(result["corroboration"]["contradictionState"], "Not evaluated")
        self.assertEqual(result["publicEvidenceStatus"], "Source-Reported")
        dimensions = confidence_dimensions(record(sources), result, {"primaryArchitecture": None})
        self.assertNotEqual(dimensions["sourceCorroboration"]["level"], "Corroborated")
        self.assertIn("Independent corroboration is not established", uncertainty_notes(record(sources), result, {"status": "INSUFFICIENT_EVIDENCE"})[0])

    def test_official_wording_is_not_a_verification_of_the_claim(self):
        result = evidence_snapshot(record([{"sourceId": "one", "publisher": "Government news", "sourceType": "Official statement"}]))
        self.assertEqual(result["publicEvidenceStatus"], "Source-Reported")

    def test_disputed_sources_remain_disputed(self):
        result = evidence_snapshot(record([{"sourceId": "one", "verificationStatus": "Disputed"}]))
        self.assertEqual(result["publicEvidenceStatus"], "Contradicted / Disputed")


if __name__ == "__main__":
    unittest.main()
