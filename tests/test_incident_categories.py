import unittest

from tools.ai_incidents import _list_projection, _search_projection
from tools.incident_categories import CATEGORY_RULES, operational_category_candidates


class IncidentCategoryTests(unittest.TestCase):
    def test_all_thirteen_categories_and_subcategories_have_working_rules(self):
        self.assertEqual([rule[0] for rule in CATEGORY_RULES], [f'IC{i:02}' for i in range(1, 14)])
        for category_id, _, subcategories in CATEGORY_RULES:
            for label, terms in subcategories:
                with self.subTest(category=category_id, subcategory=label):
                    record = {'title': f'Reported issue involving {terms[0]}', 'sources': [{'sourceId': 'one'}]}
                    match = next(item for item in operational_category_candidates(record) if item['id'] == category_id)
                    self.assertIn(label, [item['label'] for item in match['subcategories']])
                    self.assertEqual(match['status'], 'CANDIDATE')

    def test_unknown_or_negated_evidence_does_not_create_candidate(self):
        self.assertEqual(operational_category_candidates({'title': 'A ransomware incident'}), [])
        record = {'title': 'No ransomware was reported.', 'sources': [{'sourceId': 'one'}]}
        self.assertFalse(any(item['id'] == 'IC03' for item in operational_category_candidates(record)))
        self.assertEqual(operational_category_candidates({'title': 'Generic unrelated event', 'sources': [{}]}), [])

    def test_search_projection_keeps_candidates_and_searchable_labels(self):
        record = {'id': 'OOF-AII-123456', 'title': 'Hospital patient data breach',
                  'summary': 'A hospital reported a data breach involving patient data.',
                  'sources': [{'sourceId': 'one', 'publisher': 'Example'}]}
        projection = _list_projection(record)
        search = _search_projection(projection)
        self.assertEqual(search['operationalCategories'], projection['operationalCategories'])
        self.assertIn('IC03', [item['id'] for item in search['operationalCategories']])
        self.assertIn('IC07', [item['id'] for item in search['operationalCategories']])
        self.assertIn('healthcare', search['searchText'])
        self.assertIn('data breaches', search['searchText'])

    def test_agricultural_context_does_not_invent_a_subcategory(self):
        record = {'title': 'Herbicide treatment harmed sesame crops', 'sources': [{'sourceId': 'one'}]}
        match = next(item for item in operational_category_candidates(record) if item['id'] == 'IC13')
        self.assertEqual(match['subcategories'], [])

    def test_ministry_name_does_not_imply_telecom_infrastructure_incident(self):
        record = {'title': 'A fabricated video circulated online',
                  'summary': 'The Ministry of Post and Telecommunications condemned the video.',
                  'sources': [{'sourceId': 'one'}]}
        self.assertFalse(any(item['id'] == 'IC09' for item in operational_category_candidates(record)))

    def test_plural_agent_and_chatbot_descriptors_are_matched(self):
        record = {'title': 'AI agents and chatbots were involved', 'sources': [{'sourceId': 'one'}]}
        category = next(item for item in operational_category_candidates(record) if item['id'] == 'IC05')
        self.assertEqual({item['label'] for item in category['subcategories']}, {'Autonomous Agents', 'Generative AI'})

    def test_telco_possessive_is_recognized_as_telecom_context(self):
        record = {'title': 'Australian Telco’s incident management bot sent technicians in error',
                  'sources': [{'sourceId': 'one'}]}
        category = next(item for item in operational_category_candidates(record) if item['id'] == 'IC09')
        self.assertIn('Telecommunications', [item['label'] for item in category['subcategories']])


if __name__ == '__main__':
    unittest.main()
