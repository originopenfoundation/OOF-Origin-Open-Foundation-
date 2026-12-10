import copy
import subprocess
import sys
import unittest
from unittest.mock import patch

from tools import incident_modernization as planner


class ModernizationPlanTests(unittest.TestCase):
    def setUp(self):
        self.records = [
            {'id': 'NEW', 'title': 'New case', 'sources': []},
            {'id': 'CRITICAL', 'title': 'Critical case', 'sources': []},
            {'id': 'CHANGED', 'title': 'Changed case', 'sources': []},
            {'id': 'EXCLUDED', 'title': 'Excluded case', 'sources': []},
        ]
        self.assessments = [
            {'incidentId': 'CRITICAL', 'analysisVersion': 1, 'assessmentIdentity': 'c1',
             'evidenceSnapshot': {'incidentSourceHash': planner.engine.content_hash(planner.engine.immutable_source_view(self.records[1]))},
             'systemFailureClassification': {'classificationVersion': 'old', 'candidateFailureMechanisms': []},
             'severityAssessment': {'level': 'Critical', 'rubricVersion': 'old'}},
            {'incidentId': 'CHANGED', 'analysisVersion': 2, 'assessmentIdentity': 'a2',
             'evidenceSnapshot': {'incidentSourceHash': planner.engine.content_hash(planner.engine.immutable_source_view(self.records[2]))},
             'systemFailureClassification': {'classificationVersion': 'old', 'candidateFailureMechanisms': []},
             'severityAssessment': {'level': 'Low', 'rubricVersion': 'old'}},
        ]

    def test_priority_differences_and_no_input_mutation(self):
        records, assessments = copy.deepcopy(self.records), copy.deepcopy(self.assessments)
        classification = {'classificationVersion': 'new', 'candidateFailureMechanisms': [{'label': 'Candidate'}]}
        severity = {'rubricVersion': 'new', 'level': 'Moderate'}
        with patch.object(planner.engine, 'system_failure_classification', return_value=classification), \
             patch.object(planner.engine, 'severity_assessment', return_value=severity):
            result = planner.build_plan(records, assessments, {'EXCLUDED': {'status': 'EXCLUDED'}})
            self.assertEqual(result, planner.build_plan(records, assessments, {'EXCLUDED': {'status': 'EXCLUDED'}}))
        self.assertEqual([item['incidentId'] for item in result['items']], ['NEW', 'CRITICAL', 'CHANGED'])
        self.assertTrue(result['items'][2]['candidateDifferenceDetected'])
        self.assertFalse(result['automatedApprovalPermitted'])
        self.assertEqual(result['items'][2]['previousAssessment'], 'a2')
        self.assertEqual(records, self.records)
        self.assertEqual(assessments, self.assessments)

    def test_current_rules_do_not_requeue_unchanged_source(self):
        item = copy.deepcopy(self.assessments[1])
        item['systemFailureClassification']['classificationVersion'] = 'current'
        item['severityAssessment']['rubricVersion'] = 'current'
        with patch.object(planner.engine, 'system_failure_classification', return_value={'classificationVersion': 'current', 'candidateFailureMechanisms': []}), \
             patch.object(planner.engine, 'severity_assessment', return_value={'rubricVersion': 'current', 'level': 'Low'}):
            result = planner.build_plan([self.records[2]], [item])
        self.assertEqual(result['reviewRequired'], 0)
        self.assertEqual(result['skipped'], 1)

    def test_same_level_but_changed_harm_dimension_is_flagged(self):
        item = copy.deepcopy(self.assessments[1])
        item['severityAssessment']['dimensions'] = {'actualHarm': 3}
        with patch.object(planner.engine, 'system_failure_classification', return_value={'classificationVersion': 'new', 'candidateFailureMechanisms': []}), \
             patch.object(planner.engine, 'severity_assessment', return_value={'rubricVersion': 'new', 'level': 'Low', 'dimensions': {'actualHarm': 0}}):
            result = planner.build_plan([self.records[2]], [item])
        self.assertTrue(result['items'][0]['candidateDifferenceDetected'])

    def test_incomplete_methodological_references_receive_priority(self):
        item = copy.deepcopy(self.assessments[1])
        item['architectureAnalysis'] = {'primaryArchitecture': {'relevantStandardsModules': []}}
        with patch.object(planner.engine, 'system_failure_classification', return_value={'classificationVersion': 'new', 'candidateFailureMechanisms': []}), \
             patch.object(planner.engine, 'severity_assessment', return_value={'rubricVersion': 'new', 'level': 'Low'}):
            result = planner.build_plan([self.records[2]], [item])
        self.assertTrue(result['items'][0]['methodologicalReferencesIncomplete'])
        self.assertEqual(result['items'][0]['priority'], 3)

    def test_changed_authorization_context_is_flagged_without_changing_label(self):
        item = copy.deepcopy(self.assessments[1])
        item['systemFailureClassification']['candidateFailureMechanisms'] = [{'label': 'Unauthorized action'}]
        classification = {'classificationVersion': 'new', 'candidateFailureMechanisms': [{'label': 'Unauthorized action', 'technicalContextIndicated': False}]}
        with patch.object(planner.engine, 'system_failure_classification', return_value=classification), \
             patch.object(planner.engine, 'severity_assessment', return_value={'rubricVersion': 'new', 'level': 'Low'}):
            result = planner.build_plan([self.records[2]], [item])
        self.assertTrue(result['items'][0]['candidateDifferenceDetected'])

    def test_cli_rejects_output_inside_public_repository(self):
        result = subprocess.run([sys.executable, str(planner.engine.ROOT / 'tools' / 'incident_modernization.py'),
                                 '--output', str(planner.engine.ROOT / 'private-plan.json')],
                                text=True, capture_output=True, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('outside the public repository', result.stderr)

    def test_decision_is_bound_to_source_assessment_and_rules(self):
        classification = {'classificationVersion': 'new', 'candidateFailureMechanisms': []}
        severity = {'rubricVersion': 'new', 'level': 'Low'}
        with patch.object(planner.engine, 'system_failure_classification', return_value=classification), \
             patch.object(planner.engine, 'severity_assessment', return_value=severity):
            initial = planner.build_plan([self.records[2]], [self.assessments[1]])
            decision = {'reviewKey': initial['items'][0]['reviewKey'], 'incidentId': 'CHANGED',
                        'outcome': 'DOCUMENTED_NO_CHANGE', 'reviewer': 'Reviewer',
                        'reviewedAt': '2026-12-10T12:00:00Z', 'basis': 'Source review', 'note': 'No change recorded.'}
            recorded = planner.build_plan([self.records[2]], [self.assessments[1]], decisions=[decision])
            self.assertEqual(recorded['reviewRequired'], 0)
            self.assertEqual(recorded['documentedNoChange'], 1)
            changed_record = {**self.records[2], 'summary': 'New source evidence.'}
            reopened = planner.build_plan([changed_record], [self.assessments[1]], decisions=[decision])
            self.assertEqual(reopened['reviewRequired'], 1)
            self.assertEqual(reopened['unmatchedDecisionCount'], 1)
            self.assertNotEqual(initial['items'][0]['reviewKey'], reopened['items'][0]['reviewKey'])
            revised_assessment = {**self.assessments[1], 'analysisVersion': 3, 'assessmentIdentity': 'a3'}
            revised = planner.build_plan([self.records[2]], [revised_assessment], decisions=[decision])
            self.assertEqual(revised['reviewRequired'], 1)
            self.assertEqual(revised['unmatchedDecisionCount'], 1)
            with patch.object(planner.engine, 'severity_assessment', return_value={'rubricVersion': 'newer', 'level': 'High'}):
                revised_rules = planner.build_plan([self.records[2]], [self.assessments[1]], decisions=[decision])
            self.assertEqual(revised_rules['reviewRequired'], 1)
            self.assertEqual(revised_rules['unmatchedDecisionCount'], 1)

    def test_decisions_require_explicit_metadata_and_never_approve(self):
        with self.assertRaises(ValueError):
            planner.validate_decisions([{'reviewKey': 'a' * 64, 'outcome': 'APPROVED'}])
        with self.assertRaises(ValueError):
            planner.validate_decisions([{'reviewKey': 'a' * 64, 'outcome': 'DOCUMENTED_NO_CHANGE',
                                        'incidentId': 'X', 'reviewer': 'R', 'reviewedAt': '2026-12-10T12:00:00',
                                        'basis': 'B', 'note': 'N'}])

    def test_missing_assessment_cannot_be_recorded_as_no_change(self):
        initial = planner.build_plan([self.records[0]], [])
        decision = {'reviewKey': initial['items'][0]['reviewKey'], 'incidentId': 'NEW',
                    'outcome': 'DOCUMENTED_NO_CHANGE', 'reviewer': 'R', 'reviewedAt': '2026-12-10T12:00:00Z',
                    'basis': 'B', 'note': 'N'}
        with self.assertRaises(ValueError):
            planner.build_plan([self.records[0]], [], decisions=[decision])


if __name__ == '__main__':
    unittest.main()
