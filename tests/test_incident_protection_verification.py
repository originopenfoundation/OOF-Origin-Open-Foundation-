import json
from pathlib import Path
import unittest

from tools.incident_intelligence_v2 import conditional_control_guidance


class ProtectionVerificationTests(unittest.TestCase):
    def classification(self, label, domains=None, evidence=None):
        return {
            "candidateFailureMechanisms": [{"label": label, "evidenceReferences": evidence if evidence is not None else [{"url": "https://example.org/source"}]}],
            "components": [{"label": "System component"}],
            "systemDomains": domains or ["AI agents"],
        }

    def test_evidenced_scenarios_offer_distinct_candidate_tests(self):
        for label in ("Unauthorized action", "Incorrect classification", "Missing safety intervention"):
            with self.subTest(label=label):
                result = conditional_control_guidance(self.classification(label), None)
                check = result["howCanProtectionBeVerified"]
                self.assertEqual(check["protectionStatus"], "NOT_TESTED")
                self.assertTrue(all(check.get(key) for key in ("positiveTest", "negativeTest", "boundaryTest", "evidenceOfExistence", "evidenceOfEffectiveness", "residualRisk")))
                self.assertNotEqual(check["positiveTest"], check["negativeTest"])
                self.assertIn("not a verified cause", result["evidenceLimitation"])

    def test_no_procedure_without_required_evidence(self):
        self.assertIsNone(conditional_control_guidance(self.classification("Unauthorized action", evidence=[]), None))
        self.assertIsNone(conditional_control_guidance(self.classification("Unknown mechanism"), None))

    def test_physical_classification_case_is_not_generalized(self):
        self.assertIsNone(conditional_control_guidance(self.classification("Incorrect classification", ["Robotics"]), None))

    def test_public_records_support_local_candidate_procedures(self):
        root = Path(__file__).resolve().parents[1] / "data" / "ai-incidents" / "public" / "incident-details"
        for incident_id in ("oof-aii-002922", "oof-aii-285308"):
            with self.subTest(incident=incident_id):
                paths = list(root.glob(incident_id + "-*.json"))
                self.assertEqual(len(paths), 1)
                analysis = json.loads(paths[0].read_text(encoding="utf-8"))["automatedAnalysis"]
                result = conditional_control_guidance(analysis["systemFailureClassification"], analysis["architectureAnalysis"].get("primaryArchitecture"))
                self.assertEqual(result["howCanProtectionBeVerified"]["protectionStatus"], "NOT_TESTED")
                self.assertTrue(result["supportingEvidence"])


if __name__ == "__main__":
    unittest.main()
