import json
import copy
import sys
from pathlib import Path
import unittest

from tools.incident_intelligence_v2 import conditional_control_guidance, system_failure_classification
from tools.ai_incidents import public_automated_analysis
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from tools.build_ai_incident_pages import applicability_check_markup, prevention_markup, scenario_markup, build_incident_detail, source_evidence_markup


class ProtectionVerificationTests(unittest.TestCase):
    def test_public_detail_does_not_claim_problem_identification_without_evidence(self):
        record = {'id': 'OOF-AII-000001', 'slug': 'oof-aii-000001-example', 'title': 'Example',
                  'sources': [{'sourceId': 'example', 'url': 'https://example.test/'}],
                  'automatedAnalysis': {'analysisStatus': 'GOVERNANCE_ANALYSIS_PENDING'}}
        page = build_incident_detail(record)
        self.assertIn('insufficient for reliable problem identification', page)
        self.assertIn('does not constitute an independent investigation', page)

    def test_diddled_source_credit_and_original_link_are_displayed_without_corroboration_claim(self):
        record = {'sources': [{'sourceId': 'diddledbyai:example', 'publisher': 'Diddled By AI',
                    'url': 'https://diddledby.ai/events/example', 'license': 'CC BY 4.0',
                    'originalEvidenceUrls': ['https://example.test/report', 'javascript:alert(1)']}]}
        markup = source_evidence_markup(record, {})
        self.assertIn('creativecommons.org/licenses/by/4.0/', markup)
        self.assertIn('https://example.test/report', markup)
        self.assertNotIn('javascript:alert', markup)
        self.assertIn('does not establish independent corroboration', markup)

    def test_comparison_requires_source_candidate_and_marks_disputes_unavailable(self):
        analysis = {'systemFailureClassification': {'systemDomains': ['AI agents'],
                    'candidateFailureMechanisms': [{'label': '<Unverified>', 'evidenceReferences': ['source']}]},
                    'evidenceSnapshot': {'sources': [{'sourceId': 'source'}], 'publicEvidenceStatus': 'Source-Reported'}}
        markup = applicability_check_markup(analysis)
        self.assertIn('data-source-context="available"', markup)
        self.assertIn('&lt;Unverified&gt;', markup)
        self.assertNotIn('<Unverified>', markup)
        analysis['systemFailureClassification']['candidateFailureMechanisms'][0]['evidenceReferences'] = ['unrelated']
        self.assertIn('data-source-context="unavailable"', applicability_check_markup(analysis))
        analysis['systemFailureClassification']['candidateFailureMechanisms'][0]['evidenceReferences'] = ['source']
        analysis['evidenceSnapshot']['publicEvidenceStatus'] = 'Contradicted / Disputed'
        self.assertIn('data-source-context="unavailable"', applicability_check_markup(analysis))

    def test_existing_record_receives_a_source_bounded_scenario(self):
        record = {'summary': 'A system reportedly malfunctioned.', 'organization': '<Unknown>',
                  'sources': [{'sourceId': 'one'}]}
        analysis = {'qualityOutcomes': {'publicationEligibility': 'PENDING'}}
        original = copy.deepcopy(analysis)
        result = public_automated_analysis(analysis, record)
        scenario = result['scenarioReconstruction']
        self.assertEqual(scenario['fields']['reportedAccount'], [record['summary']])
        markup = scenario_markup(result)
        self.assertIn('Source-reported; not independently verified.', markup)
        self.assertIn('A system reportedly malfunctioned.', markup)
        self.assertNotIn('<Unknown>', markup)
        self.assertEqual(analysis, original)

    def test_legacy_copyright_guidance_is_withheld_without_changing_history(self):
        root = Path(__file__).resolve().parents[1] / 'data' / 'ai-incidents' / 'public' / 'incident-details'
        for incident_id in ('312669', '437009', '582143', '832470'):
            with self.subTest(incident=incident_id):
                record = json.loads(next(root.glob('oof-aii-' + incident_id + '-*.json')).read_text(encoding='utf-8'))
                original = copy.deepcopy(record['automatedAnalysis'])
                projected = public_automated_analysis(record['automatedAnalysis'], record)
                self.assertFalse(projected['preventionGuidance'])
                self.assertIn('copyright', projected['preventionGuidanceReviewReason'])
                self.assertIn('copyright', prevention_markup(projected))
                self.assertEqual(original, record['automatedAnalysis'])

    def test_unrelated_copyright_claim_does_not_hide_technical_access_case(self):
        record = {'title': 'AI agent reportedly accessed a server without permission.',
                  'summary': 'A separate copyright dispute was also reported.',
                  'system': 'AI agent systems', 'sources': [{'sourceId': 'synthetic-source'}]}
        guidance = {'whatShouldBeImplemented': {'controlObjective': 'Conditionally enforce scoped, current authorization'},
                    'howCanProtectionBeVerified': {'testObjective': 'Test the boundary'}}
        analysis = {'preventionGuidance': guidance, 'qualityOutcomes': {}}
        result = public_automated_analysis(analysis, record)
        self.assertTrue(result['preventionGuidance'])
        self.assertNotIn('preventionGuidanceReviewReason', result)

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
