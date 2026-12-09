import json
from pathlib import Path
import unittest

from tools.incident_intelligence_v2 import conditional_control_guidance, system_failure_classification


class ProtectionVerificationTests(unittest.TestCase):
    def test_negated_domain_does_not_create_applicability_or_control(self):
        record = {'id': 'SYNTHETIC', 'title': 'Reported unauthorized action',
                  'summary': 'No AI agent was involved in the reported action.',
                  'sources': [{'sourceId': 'synthetic-source'}]}
        result = system_failure_classification(record)
        self.assertNotIn('AI agents', result['systemDomains'])
        self.assertIsNone(conditional_control_guidance(result, None))

    def test_positive_domain_reference_remains_eligible(self):
        record = {'id': 'SYNTHETIC', 'title': 'Reported unauthorized action',
                  'summary': 'An AI agent reportedly took an unauthorized action.',
                  'sources': [{'sourceId': 'synthetic-source'}]}
        result = system_failure_classification(record)
        self.assertIn('AI agents', result['systemDomains'])
        self.assertIsNotNone(conditional_control_guidance(result, None))

    def test_negation_does_not_cross_sentences_or_source_fields(self):
        record = {'id': 'SYNTHETIC', 'title': 'Reported unauthorized action',
                  'summary': 'The data was never shared. An AI agent was used.',
                  'system': 'AI agent systems', 'sources': [{'sourceId': 'synthetic-source'}]}
        self.assertIn('AI agents', system_failure_classification(record)['systemDomains'])
        record['summary'] = 'The data was never shared.'
        self.assertIn('AI agents', system_failure_classification(record)['systemDomains'])

    def test_plural_system_descriptions_remain_indicated(self):
        record = {'id': 'SYNTHETIC', 'title': 'Reported incident',
                  'summary': 'A participant denied using generative AI.',
                  'system': 'Large language models', 'sources': [{'sourceId': 'synthetic-source'}]}
        self.assertIn('Generative AI', system_failure_classification(record)['systemDomains'])

    def classification(self, label, domains=None, evidence=None):
        return {
            "candidateFailureMechanisms": [{"label": label, "technicalContextIndicated": True, "evidenceReferences": evidence if evidence is not None else [{"url": "https://example.org/source"}]}],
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

    def test_copyright_dispute_does_not_create_access_control_recommendation(self):
        record = {'id': 'SYNTHETIC', 'title': 'Copyright dispute',
                  'summary': 'A company allegedly copied copyrighted song lyrics without permission to train a model.',
                  'system': 'Large language models', 'sources': [{'sourceId': 'synthetic-source'}]}
        classification = system_failure_classification(record)
        self.assertIn('Generative AI', classification['systemDomains'])
        self.assertFalse(classification['candidateFailureMechanisms'][0]['technicalContextIndicated'])
        self.assertIsNone(conditional_control_guidance(classification, None))

    def test_reported_copyright_case_does_not_imply_technical_intrusion(self):
        root = Path(__file__).resolve().parents[1] / 'data' / 'ai-incidents' / 'public' / 'incident-details'
        paths = list(root.glob('oof-aii-962115-*.json'))
        self.assertEqual(len(paths), 1)
        record = json.loads(paths[0].read_text(encoding='utf-8'))
        classification = system_failure_classification(record)
        self.assertIn('Generative AI', classification['systemDomains'])
        self.assertIsNone(conditional_control_guidance(classification, None))

    def test_unscoped_legacy_unauthorized_signal_is_not_enough(self):
        classification = self.classification('Unauthorized action')
        del classification['candidateFailureMechanisms'][0]['technicalContextIndicated']
        self.assertIsNone(conditional_control_guidance(classification, None))

    def test_physical_classification_case_is_not_generalized(self):
        self.assertIsNone(conditional_control_guidance(self.classification("Incorrect classification", ["Robotics"]), None))

    def test_public_records_support_local_candidate_procedures(self):
        root = Path(__file__).resolve().parents[1] / "data" / "ai-incidents" / "public" / "incident-details"
        for incident_id in ("oof-aii-002922", "oof-aii-285308"):
            with self.subTest(incident=incident_id):
                paths = list(root.glob(incident_id + "-*.json"))
                self.assertEqual(len(paths), 1)
                record = json.loads(paths[0].read_text(encoding="utf-8"))
                analysis = record["automatedAnalysis"]
                result = conditional_control_guidance(system_failure_classification(record), analysis["architectureAnalysis"].get("primaryArchitecture"))
                self.assertEqual(result["howCanProtectionBeVerified"]["protectionStatus"], "NOT_TESTED")
                self.assertTrue(result["supportingEvidence"])


if __name__ == "__main__":
    unittest.main()
