import copy
import unittest

from tools.incident_benchmark import BUILD014_WEIGHTS, CRITERIA, build_manifest, build_review_pack, review_material, score_build014_reviews, score_reviews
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

    def test_review_pack_checks_every_frozen_case_and_remains_unreviewed(self):
        records, assessments = examples()
        manifest = build_manifest(records, assessments)
        pack = build_review_pack(manifest, records, assessments)
        self.assertEqual(len(pack['cases']), 30)
        self.assertEqual(pack['manifestHash'], manifest['manifestHash'])
        self.assertIn('not benchmark results', pack['limitation'])
        changed = copy.deepcopy(records)
        next(row for row in changed if row['id'] == manifest['cases'][-1]['incidentId'])['summary'] = 'Changed evidence'
        with self.assertRaisesRegex(ValueError, 'source record changed'):
            build_review_pack(manifest, changed, assessments)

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

    def test_build014_scores_are_weighted_and_critical_errors_are_separate(self):
        manifest = build_manifest(*examples())
        reviews = [{'incidentId': case['incidentId'], 'reviewer': 'Reviewer', 'manifestHash': manifest['manifestHash'],
                    'build014Ratings': {name: {'baseline': 1, 'candidate': 2, 'evidence': 'Source and review note'} for name in BUILD014_WEIGHTS},
                    'criticalErrors': {'baseline': [], 'candidate': []}} for case in manifest['cases']]
        heldout = next(i for i, case in enumerate(manifest['cases']) if case['split'] == 'held_out')
        reviews[heldout]['criticalErrors']['candidate'] = [{'type': 'causal', 'evidence': 'Unsupported causal claim'}]
        result = score_build014_reviews(manifest, reviews)
        self.assertEqual(result['status'], 'RATINGS_SUBMITTED')
        self.assertEqual(result['splits']['held_out']['baselineScore'], 50)
        self.assertEqual(result['splits']['held_out']['candidateScore'], 100)
        self.assertEqual(result['splits']['held_out']['criticalErrorGate'], 'FAIL')
        self.assertEqual(result['splits']['development']['criticalErrorGate'], 'NO_ERRORS_REPORTED')
        self.assertIn('not independently validated', result['limitation'])

    def test_build014_missing_cases_never_produce_a_split_score_or_pass(self):
        manifest = build_manifest(*examples())
        result = score_build014_reviews(manifest, [])
        for split in result['splits'].values():
            self.assertIsNone(split['baselineScore'])
            self.assertIsNone(split['candidateScore'])
            self.assertEqual(split['criticalErrorGate'], 'INCOMPLETE')

    def test_build014_rejects_missing_ratings_and_unsubstantiated_errors(self):
        manifest = build_manifest(*examples())
        review = {'incidentId': manifest['cases'][0]['incidentId'], 'reviewer': 'Reviewer', 'manifestHash': manifest['manifestHash'],
                  'build014Ratings': {name: {'baseline': 1, 'candidate': 2, 'evidence': 'Source note'} for name in BUILD014_WEIGHTS},
                  'criticalErrors': {'baseline': [], 'candidate': []}}
        invalid = copy.deepcopy(review)
        invalid['build014Ratings'].pop('scenario_reasoning')
        with self.assertRaisesRegex(ValueError, 'six'):
            score_build014_reviews(manifest, [invalid])
        invalid = copy.deepcopy(review)
        invalid['criticalErrors']['candidate'] = [{'type': 'factual', 'evidence': ''}]
        with self.assertRaisesRegex(ValueError, 'evidence'):
            score_build014_reviews(manifest, [invalid])
        invalid = copy.deepcopy(review)
        invalid['build014Ratings']['evidence_reliability']['candidate'] = True
        with self.assertRaisesRegex(ValueError, 'integers'):
            score_build014_reviews(manifest, [invalid])


if __name__ == '__main__':
    unittest.main()
