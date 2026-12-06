import copy
import tempfile
import unittest
from pathlib import Path

from tools.ai_incidents import queue_candidates, read_json, review_source_candidate
from tools.oecd_source_evidence import enrich_candidates, normalize_detail, record_context_leads


def candidate():
    return {"incidentId": "OOF-AII-1", "candidateKind": "source-review", "fingerprint": "one", "discoveredAt": "2026-01-01",
            "record": {"id": "OOF-AII-1", "sourceReviewRequired": True,
                       "sources": [{"sourceId": "oecd:2026-12-05-0549"}]}}


def detail():
    return {"id": "2026-12-05-0549", "properties": {"harm_levels": ["AI incident"]},
            "aiid_ids": [123], "articles": [{"url": "https://example.org/report", "publisher": "Example", "date": "2026-12-05"},
                                              {"url": "javascript:alert(1)", "publisher": "Invalid"},
                                              {"url": "https://example.org/report?token=private", "publisher": "Query"},
                                              {"url": "https://127.0.0.1/report", "publisher": "Private"}]}


class OECDSourceEvidenceTests(unittest.TestCase):
    def test_context_is_explicitly_unverified_and_does_not_approve(self):
        rows = [candidate()]
        self.assertEqual(record_context_leads(rows, [{"sourceId": "oecd:2026-12-05-0549", "urls": ["https://example.org/report"], "note": "Possible context only."}]), 1)
        self.assertEqual(rows[0]["sourceResearch"]["status"], "CONTEXT_ONLY_NOT_VERIFIED")
        self.assertTrue(rows[0]["record"]["sourceReviewRequired"])
        self.assertEqual(rows[0]["candidateKind"], "source-review")

    def test_invalid_context_batch_does_not_modify_candidates(self):
        valid = {"sourceId": "oecd:2026-12-05-0549", "urls": ["https://example.org/report"], "note": "Context only."}
        for invalid in [dict(valid, urls=["https://example.org/report?secret=value"]), dict(valid, sourceId="oecd:unknown"), valid]:
            rows = [candidate()]
            original = copy.deepcopy(rows)
            with self.assertRaises(ValueError):
                record_context_leads(rows, [valid, invalid])
            self.assertEqual(rows, original)

    def test_metadata_is_review_only_and_matching_is_not_corroboration(self):
        rows = [candidate()]
        existing = [{"id": "OOF-AII-EXISTING", "sources": [{"sourceId": "aiid:123"}]}]
        result = enrich_candidates(rows, existing, fetch=lambda _: detail())
        self.assertEqual(result["enriched"], 1)
        evidence = rows[0]["sourceEvidence"]
        self.assertEqual(evidence["possibleExistingIncidentIds"], ["OOF-AII-EXISTING"])
        self.assertEqual(evidence["reviewStatus"], "PENDING_REVIEW")
        self.assertEqual(len(evidence["sourceArticles"]), 1)
        self.assertEqual(rows[0]["candidateKind"], "source-review")
        self.assertTrue(rows[0]["record"]["sourceReviewRequired"])

    def test_identifier_mismatch_and_network_failure_do_not_approve(self):
        with self.assertRaises(ValueError):
            normalize_detail("2026-12-05-0549", {**detail(), "id": "other"}, {})
        rows = [candidate()]
        def fail(_):
            raise OSError("temporary")
        result = enrich_candidates(rows, [], fetch=fail)
        self.assertEqual(len(result["failures"]), 1)
        self.assertNotIn("sourceEvidence", rows[0])
        self.assertEqual(rows[0]["candidateKind"], "source-review")
        self.assertEqual(rows[0]["sourceEvidenceAttempts"], 1)
        self.assertEqual(rows[0]["sourceEvidenceLastError"]["error"], "OSError")

    def test_unattempted_candidates_are_prioritized(self):
        first = candidate()
        first["sourceEvidenceAttempts"] = 2
        second = candidate()
        second["incidentId"] = "OOF-AII-2"
        rows = [first, second]
        enrich_candidates(rows, [], fetch=lambda _: detail(), limit=1)
        self.assertNotIn("sourceEvidence", first)
        self.assertIn("sourceEvidence", second)

    def test_refresh_preserves_evidence_only_for_same_fingerprint(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "queue.json"
            record = candidate()["record"]
            queue_candidates([record], [], path)
            payload = read_json(path, {})
            payload["candidates"][0]["sourceEvidence"] = {"reviewStatus": "PENDING_REVIEW"}
            payload["candidates"][0]["sourceResearch"] = {"status": "CONTEXT_ONLY_NOT_VERIFIED"}
            from tools.ai_incidents import write_atomic_json
            write_atomic_json(path, payload)
            queue_candidates([record], [], path)
            self.assertIn("sourceEvidence", read_json(path, {})["candidates"][0])
            self.assertIn("sourceResearch", read_json(path, {})["candidates"][0])
            changed = {**record, "title": "Changed source text"}
            queue_candidates([changed], [], path)
            self.assertNotIn("sourceEvidence", read_json(path, {})["candidates"][0])
            self.assertNotIn("sourceResearch", read_json(path, {})["candidates"][0])

    def test_review_history_keeps_evidence_after_a_decision(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "queue.json"
            queue_candidates([candidate()["record"]], [], path)
            payload = read_json(path, {})
            payload["candidates"][0]["sourceEvidence"] = {"reviewStatus": "PENDING_REVIEW"}
            payload["candidates"][0]["sourceResearch"] = {"status": "CONTEXT_ONLY_NOT_VERIFIED"}
            from tools.ai_incidents import write_atomic_json
            write_atomic_json(path, payload)
            event = review_source_candidate("oecd:2026-12-05-0549", "reject", "reviewer", "Insufficient evidence", [], path)
            self.assertEqual(event["sourceEvidenceSnapshot"]["reviewStatus"], "PENDING_REVIEW")
            self.assertEqual(event["sourceResearchSnapshot"]["status"], "CONTEXT_ONLY_NOT_VERIFIED")
            self.assertEqual(len(read_json(path, {})["sourceReviewHistory"]), 1)


if __name__ == "__main__":
    unittest.main()
