import unittest
import copy

from tools.incident_intelligence_v2 import assessment_confidence, confidence_dimensions, evidence_snapshot, uncertainty_notes
from tools.ai_incidents import public_automated_analysis


def record(sources):
    return {"id": "TEST-INCIDENT", "summary": "A reported event.", "sources": sources}


class IndependenceEvidenceTests(unittest.TestCase):
    def test_completeness_and_keyword_matches_do_not_prove_confidence(self):
        incident = {"summary": "Reported event", "countryCode": "US", "organization": "Example",
                    "system": "Example", "technology": "AI", "impactTypes": ["impact"],
                    "affectedParties": ["users"]}
        snapshot = evidence_snapshot(record([{"sourceId": "one", "publisher": "A"}]))
        architecture = {"status": "AUTOMATED_ANALYSIS", "primaryArchitecture": {
            "matchedTerms": ["one", "two", "three", "four"],
            "relevantStandardsModules": [{"id": str(n)} for n in range(8)]}}
        self.assertEqual(assessment_confidence(incident, snapshot, architecture), "Limited")
        corroborated = {"corroboration": {"status": "Corroborated", "reviewVerified": True}}
        self.assertEqual(assessment_confidence(incident, corroborated, architecture), "Limited")
        dimension = confidence_dimensions(incident, snapshot, architecture)["methodologicalAssignment"]
        self.assertEqual(dimension["level"], "Not independently verified")
        self.assertIsNone(dimension["score"])

    def test_public_view_limits_uncalibrated_legacy_scores_without_changing_history(self):
        source = {"analysisType": "Automated", "assessmentConfidence": "High",
                  "confidenceDimensions": {"methodologicalAssignment": {"level": "High", "score": 0.95},
                                           "sourceCorroboration": {"level": "Single-source", "score": 1}},
                  "qualityOutcomes": {"publicationEligibility": "PUBLISHABLE"}}
        original = copy.deepcopy(source)
        result = public_automated_analysis(source)
        self.assertEqual(result["assessmentConfidence"], "Limited")
        self.assertEqual(result["confidenceDimensions"]["methodologicalAssignment"]["level"], "Not independently verified")
        self.assertIsNone(result["confidenceDimensions"]["methodologicalAssignment"]["score"])
        self.assertIsNone(result["confidenceDimensions"]["sourceCorroboration"]["score"])
        self.assertEqual(source, original)

    def test_public_projection_corrects_legacy_publisher_counts_without_changing_history(self):
        legacy = {"qualityOutcomes": {"publicationEligibility": "PUBLISHABLE"},
                  "evidenceSnapshot": {"sources": [{"publisher": "A", "independenceKey": "a"}],
                    "corroboration": {"independentSourceCount": 1, "status": "Single-source"},
                    "publicEvidenceStatus": "Source-Reported"},
                  "confidenceDimensions": {"sourceCorroboration": {"independentSourceCount": 1, "score": 0.5}},
                  "incidentEvidence": {"evidenceState": "Single-source"},
                  "preventionGuidance": {"evidenceLimitation": "Only one independent source group is represented; corroboration is not established."},
                  "evidenceGaps": ["Only one independent source group is represented; corroboration is not established."]}
        original = copy.deepcopy(legacy)
        result = public_automated_analysis(legacy)
        self.assertIsNone(result["evidenceSnapshot"]["corroboration"]["independentSourceCount"])
        self.assertEqual(result["evidenceSnapshot"]["sources"][0]["independenceState"], "Not established")
        self.assertNotIn("independenceKey", result["evidenceSnapshot"]["sources"][0])
        self.assertEqual(result["evidenceGaps"], ["Source independence and corroboration require review."])
        self.assertEqual(result["preventionGuidance"]["evidenceLimitation"], "Source independence and corroboration require review.")
        self.assertIsNone(result["confidenceDimensions"]["sourceCorroboration"]["score"])
        self.assertEqual(legacy, original)

    def test_current_documented_independence_is_not_removed(self):
        snapshot = evidence_snapshot(record([{"sourceId": "one", "independenceGroup": "g", "independenceVerified": True, "independenceEvidence": "Reviewed"}]))
        output = public_automated_analysis({"evidenceSnapshot": snapshot})
        self.assertEqual(output["evidenceSnapshot"]["corroboration"]["independentSourceCount"], 1)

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
