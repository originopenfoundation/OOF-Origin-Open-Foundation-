import copy
import unittest

from tools.incident_benchmark import CRITERIA, build_manifest, review_material, score_reviews
from tools.incident_intelligence_v2 import content_hash, immutable_source_view


def examples(count=34):
    records, assessments = [], []
    for i in range(count):
        record = {'id': f'OOF-AII-{i:06}', 'title': f'Reported AI event {i}', 'summary': 'A reported AI event.',
                  'publicationStatus': 'Published', 'sources': [{'sourceId': f'test:{i}', 'url': 'https://example.org'}]}
        records.append(record)
        source_hash = content_hash(immutable_source_view(record))
        for version in (1, 2):
            assessments.append({'incidentId': record['id'], 'assessmentIdentity': f'{record["id"]}-V{version}',
                                'analysisVersion': version, 'evidenceSnapshot': {'incidentSourceHash': source_hash}})
    return records, assessments


class BenchmarkTests(unittest.TestCase):
    def test_selection_is_repeatable_and_keeps_case_versions_together(self):
        records, assessments = examples()
        first = build_manifest(records, assessments)
        second = build_manifest(list(reversed(records)), list(reversed(assessments)))
        self.assertEqual(first, second)
        self.assertEqual(len(first['cases']), 30)
        self.assertEqual(sum(case['split'] == 'held_out' for case in first['cases']), 6)
        self.assertEqual(len({case['incidentId'] for case in first['cases']}), 30)
        self.assertTrue(first['coverageHintsMissing'])

    def test_changed_source_is_not_compared_as_the_same_input(self):
        records, assessments = examples(30)
        records[0]['summary'] = 'A changed source record.'
        with self.assertRaisesRegex(ValueError, 'Only 29'):
            build_manifest(records, assessments)

    def test_empty_reviews_do_not_create_quality_scores(self):
        manifest = build_manifest(*examples())
        result = score_reviews(manifest, [])
        self.assertEqual(result['status'], 'INCOMPLETE')
        self.assertEqual(result['results'], [])
        self.assertEqual(result['requiredRatings'], 30 * len(CRITERIA))
        invalid = {'version': 'OOF-INCIDENT-BENCHMARK-1', 'criteria': list(CRITERIA), 'cases': []}
        invalid['manifestHash'] = content_hash(invalid)
        with self.assertRaisesRegex(ValueError, 'at least 30'):
            score_reviews(invalid, [])

    def test_review_material_uses_exact_frozen_assessments(self):
        records, assessments = examples()
        manifest = build_manifest(records, assessments)
        case = manifest['cases'][0]
        material = review_material(manifest, case['incidentId'], records, assessments)
        self.assertEqual(material['baselineAssessment']['assessmentIdentity'], case['baselineIdentity'])
        self.assertEqual(material['candidateAssessment']['assessmentIdentity'], case['candidateIdentity'])
        changed = copy.deepcopy(records)
        next(row for row in changed if row['id'] == case['incidentId'])['summary'] = 'Changed evidence'
        with self.assertRaisesRegex(ValueError, 'source record changed'):
            review_material(manifest, case['incidentId'], changed, assessments)
        changed_assessments = copy.deepcopy(assessments)
        next(row for row in changed_assessments if row['assessmentIdentity'] == case['baselineIdentity'])['altered'] = True
        with self.assertRaisesRegex(ValueError, 'assessment changed'):
            review_material(manifest, case['incidentId'], records, changed_assessments)

    def test_reviews_require_evidence_manifest_and_complete_ratings(self):
        manifest = build_manifest(*examples())
        review = {'incidentId': manifest['cases'][0]['incidentId'], 'reviewer': 'Reviewer',
                  'manifestHash': manifest['manifestHash'], 'criteria': {CRITERIA[0]: {'baseline': 0, 'candidate': 2, 'evidence': 'Source review note'}}}
        result = score_reviews(manifest, [review])
        self.assertEqual(result['status'], 'INCOMPLETE')
        self.assertEqual(result['submittedRatings'], 1)
        invalid = copy.deepcopy(review)
        invalid['criteria'][CRITERIA[0]]['evidence'] = ''
        with self.assertRaises(ValueError):
            score_reviews(manifest, [invalid])
        changed = copy.deepcopy(manifest)
        changed['cases'][0]['split'] = 'modified'
        with self.assertRaises(ValueError):
            score_reviews(changed, [review])

    def test_complete_submission_is_not_called_independent_certification(self):
        manifest = build_manifest(*examples())
        reviews = [{'incidentId': case['incidentId'], 'reviewer': 'Reviewer', 'manifestHash': manifest['manifestHash'],
                    'criteria': {criterion: {'baseline': 1, 'candidate': 2, 'evidence': 'Review note'} for criterion in CRITERIA}}
                   for case in manifest['cases']]
        result = score_reviews(manifest, reviews)
        self.assertEqual(result['status'], 'RATINGS_SUBMITTED')
        self.assertEqual(result['submittedRatings'], result['requiredRatings'])
        self.assertIn('not independent certification', result['limitation'])


if __name__ == '__main__':
    unittest.main()
