import unittest
import copy

from tools.incident_intelligence_v2 import KnowledgeLayer, assessment_confidence, build_assessment, confidence_dimensions, evidence_snapshot, quality_outcomes, scenario_reconstruction, severity_assessment, uncertainty_notes
from tools.ai_incidents import public_automated_analysis


def record(sources):
    return {"id": "TEST-INCIDENT", "summary": "A reported event.", "sources": sources}


class IndependenceEvidenceTests(unittest.TestCase):
    def test_scenario_reconstruction_preserves_attributed_fields_and_unknowns(self):
        incident = {'id': 'TEST', 'summary': 'A malfunction was reported.', 'organization': 'Example',
                    'system': 'AI system', 'country': 'Unknown', 'impactTypes': ['Service disruption'],
                    'sources': [{'sourceId': 'report-1'}]}
        original = copy.deepcopy(incident)
        scenario = scenario_reconstruction(incident)
        self.assertEqual(scenario['status'], 'SOURCE_REPORTED')
        self.assertEqual(scenario['fields']['reportedAccount'], [incident['summary']])
        self.assertEqual(scenario['fields']['reportedLocation'], [])
        self.assertEqual(scenario['sourceReferences'], ['report-1'])
        self.assertIn('not independently verified', scenario['disclosure'])
        self.assertTrue(any('causal mechanism' in value for value in scenario['unknowns']))
        self.assertEqual(incident, original)

    def test_scenario_without_summary_or_sources_remains_incomplete(self):
        scenario = scenario_reconstruction({'summary': 'Not specified', 'sources': []})
        self.assertEqual(scenario['status'], 'INSUFFICIENT_SOURCE_INFORMATION')
        self.assertEqual(scenario['fields']['reportedAccount'], [])
        self.assertTrue(any('summary' in value for value in scenario['unknowns']))

    def test_severity_does_not_count_negated_harm_or_claim_calibrated_confidence(self):
        incident = {'title': 'Reported AI incident', 'summary': 'There were no deaths and no injury.', 'system': 'AI system'}
        result = severity_assessment(incident, {})
        self.assertEqual(result['dimensions']['actualHarm'], 0)
        self.assertEqual(result['dimensions']['physicalImpact'], 0)
        self.assertIsNone(result['confidence'])
        self.assertIn('not verified harm', result['rationale'])

    def test_severity_harm_signal_remains_indicated_in_another_sentence(self):
        incident = {'title': 'Reported AI incident', 'summary': 'There was no injury. A death was later reported.', 'system': 'AI system'}
        result = severity_assessment(incident, {})
        self.assertEqual(result['dimensions']['actualHarm'], 3)
        self.assertEqual(result['dimensions']['physicalImpact'], 3)

    def test_severity_matches_whole_words_not_substrings(self):
        incident = {'title': 'Reported incident', 'summary': 'A massive message was shared.', 'system': 'AI system'}
        result = severity_assessment(incident, {})
        self.assertEqual(result['dimensions']['scale'], 0)

    def test_potential_harm_is_not_counted_as_reported_harm(self):
        incident = {'title': 'AI safety report', 'summary': 'Researchers warned of a risk of death and possible injury.', 'system': 'AI'}
        result = severity_assessment(incident, {})
        self.assertEqual(result['dimensions']['actualHarm'], 0)
        self.assertEqual(result['dimensions']['physicalImpact'], 0)
        self.assertEqual(result['dimensions']['reversibility'], 0)
        self.assertEqual(result['level'], 'Insufficient Evidence')
        self.assertIn('death', result['prospectiveHarmSignals'])
        self.assertIn('injury', result['prospectiveHarmSignals'])

    def test_reported_and_potential_harm_in_same_sentence_are_separated(self):
        incident = {'title': 'AI safety report', 'summary': 'A death was reported and the system could cause injury.', 'system': 'AI'}
        result = severity_assessment(incident, {})
        self.assertEqual(result['dimensions']['actualHarm'], 3)
        self.assertIn('death', result['matchedEvidence']['actualHarm'])
        self.assertIn('injury', result['prospectiveHarmSignals'])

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

    def test_public_view_withholds_legacy_severity_confidence_without_rewriting_history(self):
        source = {'analysisType': 'Automated', 'severityAssessment': {
            'level': 'High', 'confidence': 0.88, 'rubricVersion': 'OOF-AII-SEV-1.0',
            'rationale': 'Automated evidence-based severity is High from supported dimensions.'}}
        original = copy.deepcopy(source)
        projected = public_automated_analysis(source)
        self.assertIsNone(projected['severityAssessment']['confidence'])
        self.assertEqual(projected['severityAssessment']['level'], 'High')
        self.assertIn('require review', projected['severityAssessment']['rationale'])
        self.assertIn('No calibrated confidence', projected['severityAssessment']['confidenceLimitation'])
        self.assertEqual(source, original)

    def test_public_view_does_not_change_human_severity_assessment(self):
        source = {'analysisType': 'Human', 'severityAssessment': {'confidence': 0.7}}
        self.assertEqual(public_automated_analysis(source)['severityAssessment']['confidence'], 0.7)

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
        self.assertTrue(result['corroboration']['reassessmentRequired'])
        self.assertEqual(result['corroboration']['disputeFlaggedSourceIds'], ['one'])
        assessment = {'assessmentIdentity': 'a', 'incidentId': 'i', 'assessmentDisclosure': 'disclosed',
                      'architectureAnalysis': {'primaryArchitecture': {'canonicalUrl': 'https://example.org'}},
                      'evidenceSnapshot': result}
        outcomes = quality_outcomes(assessment)
        self.assertEqual(outcomes['publicationEligibility'], 'PENDING')
        self.assertEqual(outcomes['preventionGuidanceEligibility'], 'WITHHELD')
        self.assertEqual(outcomes['sourceRecordEligibility'], 'PUBLISHABLE')

    def test_negated_or_unrelated_status_is_not_a_dispute(self):
        for status in ('Not disputed', 'No contradiction found', 'Disputed status not assessed'):
            with self.subTest(status=status):
                result = evidence_snapshot(record([{'sourceId': 'one', 'verificationStatus': status}]))
                self.assertEqual(result['publicEvidenceStatus'], 'Source-Reported')
                self.assertFalse(result['corroboration']['reassessmentRequired'])

    def test_dispute_without_source_identifier_still_requires_review(self):
        result = evidence_snapshot(record([{'verificationStatus': 'Contradicted / Disputed'}]))
        self.assertTrue(result['corroboration']['reassessmentRequired'])
        self.assertEqual(result['publicEvidenceStatus'], 'Contradicted / Disputed')

    def test_disputed_record_stays_public_but_automated_guidance_is_withheld(self):
        incident = record([{'sourceId': 'one', 'verificationStatus': 'Disputed'}])
        incident.update({'title': 'Reported AI incident', 'system': 'AI agent systems',
                         'summary': 'An AI agent reportedly took an unauthorized action.'})
        analysis = build_assessment(incident, KnowledgeLayer(), 1, None, 'test', '2026-12-09T00:00:00Z')
        self.assertEqual(analysis['scenarioReconstruction']['fields']['reportedAccount'], [incident['summary']])
        result = public_automated_analysis(analysis, incident)
        self.assertEqual(result['evidenceStatus'], 'Contradicted / Disputed')
        self.assertEqual(result['analysisStatus'], 'GOVERNANCE_ANALYSIS_PENDING')
        self.assertFalse(result['preventionGuidance'])
        self.assertEqual(result['qualityOutcomes']['sourceRecordEligibility'], 'PUBLISHABLE')


if __name__ == "__main__":
    unittest.main()
