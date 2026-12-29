import unittest
from tools.nhtsa_crash_source import collect_leads


HEADER = 'Report ID,Report Version,Same Incident ID,Engagement Status,VIN,Narrative,Latitude\n'


class NhtsaCrashSourceTests(unittest.TestCase):
    def test_duplicates_and_versions_are_one_unverified_lead(self):
        rows = (HEADER + 'R1,1,I1,Verified Engaged,SECRET,private narrative,42.1\n'
                'R1,2,I1,Verified Engaged,SECRET,private narrative,42.1\n'
                'R2,1,I1,Alleged Engaged,SECRET,private narrative,42.1\n').encode()
        result = collect_leads({'ADS': rows})
        self.assertEqual((result['reports'], result['incidents']), (3, 1))
        lead = result['leads'][0]
        self.assertEqual(lead['reportIds'], ['R1', 'R2'])
        self.assertEqual(lead['eligibility'], 'REVIEW_REQUIRED')
        self.assertNotIn('SECRET', repr(lead))
        self.assertNotIn('private narrative', repr(lead))
        self.assertNotIn('42.1', repr(lead))
        self.assertIn('does not establish cause', lead['limitations'])

    def test_missing_identity_is_not_synthesized(self):
        result = collect_leads({'ADS': (HEADER + 'R1,1,,Unknown,x,x,x\n').encode()})
        self.assertEqual(result['missingIdentityReports'], 1)
        self.assertEqual(result['leads'], [])

    def test_latest_report_version_replaces_older_engagement(self):
        rows = (HEADER + 'R1,2,I1,Verified Not Engaged,x,x,x\n'
                'R1,1,I1,Verified Engaged,x,x,x\n').encode()
        result = collect_leads({'ADS': rows})
        self.assertEqual(result['supersededReports'], 1)
        self.assertEqual(result['leads'][0]['eligibility'], 'INSUFFICIENT_ENGAGEMENT_EVIDENCE')
        self.assertEqual(result['leads'][0]['reportedEngagement'], ['Verified Not Engaged'])

    def test_unknown_version_does_not_discard_possible_evidence(self):
        rows = (HEADER + 'R1,unknown,I1,Alleged Engaged,x,x,x\n'
                'R1,2,I1,Verified Not Engaged,x,x,x\n').encode()
        result = collect_leads({'ADS': rows})
        self.assertEqual(result['supersededReports'], 0)
        self.assertEqual(result['leads'][0]['eligibility'], 'REVIEW_REQUIRED')

    def test_latest_version_can_change_incident_identity(self):
        rows = (HEADER + 'R1,1,OLD,Alleged Engaged,x,x,x\n'
                'R1,2,NEW,Alleged Engaged,x,x,x\n').encode()
        result = collect_leads({'ADS': rows})
        self.assertEqual([lead['sourceId'] for lead in result['leads']], ['nhtsa-sgo:NEW'])

    def test_latest_version_without_identity_does_not_restore_old_identity(self):
        rows = (HEADER + 'R1,1,OLD,Alleged Engaged,x,x,x\n'
                'R1,2,,Alleged Engaged,x,x,x\n').encode()
        result = collect_leads({'ADS': rows})
        self.assertEqual(result['leads'], [])
        self.assertEqual(result['missingIdentityReports'], 1)

    def test_no_engagement_evidence_is_not_incident_eligibility(self):
        result = collect_leads({'OTHER': (HEADER + 'R1,1,I1,Unknown,x,x,x\n').encode()})
        self.assertEqual(result['leads'][0]['eligibility'], 'INSUFFICIENT_ENGAGEMENT_EVIDENCE')

    def test_schema_or_source_change_fails_closed(self):
        with self.assertRaises(ValueError):
            collect_leads({'ADS': b'unexpected,header\na,b\n'})
        with self.assertRaises(ValueError):
            collect_leads({'UNKNOWN': HEADER.encode()})
