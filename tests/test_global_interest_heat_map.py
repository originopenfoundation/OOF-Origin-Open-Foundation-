from __future__ import annotations

import json
import sys
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from update_global_interest_heat_map import (  # noqa: E402
    TECHNICAL_TRAFFIC_POLICY,
    atomic_write,
    canonical_governance_spaces,
    cloudflare_rows,
    classify,
    classify_legacy,
    classify_month_relative,
    country_names,
    observation_window,
    public_payload,
    request_json,
    resolve_iso,
    write_refresh_diagnostic,
)
from validate_global_interest_heat_map import FORBIDDEN_KEYS, freshness_state, validate  # noqa: E402


NOW = datetime(2026, 9, 30, 12, tzinfo=timezone.utc)


def row(country: str, day: str, visits: float) -> dict:
    return {"dimensions": {"countryName": country, "date": day}, "sum": {"visits": visits}}


def distributed(country: str, visits: list[float], spacing: int = 1) -> list[dict]:
    start = datetime(2026, 9, 17, tzinfo=timezone.utc)
    return [row(country, (start + timedelta(days=index * spacing)).date().isoformat(), value) for index, value in enumerate(visits)]


class GlobalInterestHeatMapTests(unittest.TestCase):
    def test_month_relative_share_is_dynamic_and_private(self) -> None:
        low = {'AA': {'activityTotal': 60}, 'BB': {'activityTotal': 140}}
        higher_other = {'AA': {'activityTotal': 80}, 'BB': {'activityTotal': 720}}
        self.assertEqual(classify_month_relative(low)[0], {'iso': 'AA', 'status': 'very-high'})
        self.assertEqual(classify_month_relative(higher_other)[0], {'iso': 'AA', 'status': 'high'})
        self.assertEqual(classify_month_relative({'AA': {'activityTotal': 10}}), [])
        self.assertEqual(classify_month_relative({}), [])

    def test_unknown_country_activity_is_in_relative_denominator(self) -> None:
        _, internal = classify([row('AA', '2026-09-10', 100), row('Unknown', '2026-09-10', 900)], {}, {}, NOW, days=30)
        self.assertEqual(classify_month_relative(internal), [{'iso': 'AA', 'status': 'high'}])

    def test_dual_period_main_uses_one_month_of_cloudflare_and_no_public_counts(self) -> None:
        import update_global_interest_heat_map as module
        from verify_global_interest_internal import verify_consistency
        rows = [row('AA', '2026-09-01', 100), row('AA', '2026-09-20', 42),
                row('BB', '2026-09-25', 84)]
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'public.json'
            internal = Path(directory) / 'private.json'
            with patch.object(module, 'PUBLIC_DATASET', target), \
                 patch.object(module, 'cloudflare_rows', return_value=rows) as fetch, \
                 patch.object(module, 'country_names', return_value={}), \
                 patch.object(module, 'datetime', wraps=datetime) as clock, \
                 patch.dict('os.environ', {'CLOUDFLARE_ACCOUNT_ID': 'a' * 32,
                                           'CLOUDFLARE_WEB_ANALYTICS_SITE_TAG': 'b' * 32,
                                           'CLOUDFLARE_ANALYTICS_API_TOKEN': 'not-a-real-token'}), \
                 patch.object(sys, 'argv', ['test', '--internal-output', str(internal)]):
                clock.now.return_value = NOW
                module.main()
            self.assertEqual(fetch.call_args.args[3], datetime(2026, 8, 31, tzinfo=timezone.utc))
            data = validate(target)
            periods = data['trafficViews']['raw']['periods']
            self.assertEqual(data['algorithmVersion'], '5.0')
            self.assertEqual(periods['recent']['windowStart'], '2026-09-16T00:00:00Z')
            self.assertEqual(periods['allTime']['windowStart'], '2026-08-31T00:00:00Z')
            self.assertEqual(periods['recent']['countries'], data['countries'])
            self.assertFalse(verify_consistency(json.loads(internal.read_text(encoding='utf-8')), data))
            self.assertNotIn('activityTotal', target.read_text(encoding='utf-8'))
            self.assertNotIn('dailyAverage', target.read_text(encoding='utf-8'))
            data['trafficViews']['raw']['periods']['allTime']['countries'][0]['visits'] = 1
            target.write_text(json.dumps(data), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'unsupported country fields'):
                validate(target)

    @patch("update_global_interest_heat_map.time.sleep")
    @patch("update_global_interest_heat_map.urllib.request.urlopen")
    def test_transient_source_timeout_is_retried(self, urlopen, sleep) -> None:
        from io import BytesIO
        urlopen.side_effect = [TimeoutError("timed out"), BytesIO(b'{"ok": true}')]
        self.assertEqual(request_json("https://example.org/data"), {"ok": True})
        self.assertEqual(urlopen.call_count, 2)
        sleep.assert_called_once_with(1)

    @patch("update_global_interest_heat_map.time.sleep")
    @patch("update_global_interest_heat_map.urllib.request.urlopen", side_effect=TimeoutError("timed out"))
    def test_source_timeout_fails_after_bounded_retries(self, urlopen, sleep) -> None:
        with self.assertRaises(TimeoutError):
            request_json("https://example.org/data")
        self.assertEqual(urlopen.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    def classify_one(self, rows: list[dict], population: int = 1_000_000):
        public, internal = classify_legacy(rows, {"AA": population}, {}, NOW)
        return public, internal["AA"]

    def test_seven_complete_utc_days_and_classification_boundaries(self) -> None:
        start, end = observation_window(NOW)
        self.assertEqual(start.isoformat(), "2026-09-23T00:00:00+00:00")
        self.assertEqual(end.isoformat(), "2026-09-30T00:00:00+00:00")
        for visits, expected in [(20, None), (21, "emerging"), (139, "emerging"),
                                 (140, "moderate"), (279, "moderate"), (280, "high"),
                                 (559, "high"), (560, "very-high")]:
            with self.subTest(visits=visits):
                public, internal = classify([row("AA", "2026-09-23", visits)], {}, {}, NOW)
                self.assertEqual(public[0]["status"] if public else None, expected)
                self.assertEqual(internal["AA"]["activityTotal"], visits)

    def test_incomplete_current_day_fails_closed(self) -> None:
        with self.assertRaises(ValueError):
            classify([row("AA", "2026-09-30", 50)], {}, {}, NOW)

    def test_fractional_boundaries_are_not_rounded_up(self) -> None:
        for visits, expected in [(20.999999, None), (21, "emerging"), (139.999999, "emerging"),
                                 (140, "moderate"), (279.999999, "moderate"), (280, "high"),
                                 (559.999999, "high"), (560, "very-high")]:
            with self.subTest(visits=visits):
                public, _ = classify([row("AA", "2026-09-23", visits)], {}, {}, NOW)
                self.assertEqual(public[0]["status"] if public else None, expected)

    def test_rolling_window_can_increase_and_decrease_classification(self) -> None:
        first, _ = classify([row("AA", "2026-09-23", 140)], {}, {}, NOW)
        next_day = NOW + timedelta(days=1)
        increased, _ = classify([row("AA", "2026-09-30", 280)], {}, {}, next_day)
        decreased, _ = classify([row("AA", "2026-09-30", 20)], {}, {}, next_day)
        self.assertEqual(first[0]["status"], "moderate")
        self.assertEqual(increased[0]["status"], "high")
        self.assertEqual(decreased, [])

    def test_resolve_iso_accepts_codes_and_country_names_but_excludes_antarctica(self) -> None:
        names = {"slovakia": "SK", "antarctica": "AQ"}
        self.assertEqual(resolve_iso("sk", names), "SK")
        self.assertEqual(resolve_iso("Slovakia", names), "SK")
        self.assertIsNone(resolve_iso("AQ", names))
        self.assertIsNone(resolve_iso("Antarctica", names))

    def test_bundled_country_names_cover_cloudflare_labels(self) -> None:
        names = country_names()
        for label, iso in [('Singapore', 'SG'), ('China', 'CN'), ('Slovakia', 'SK'),
                           ('United States', 'US'), ('Korea, South', 'KR')]:
            self.assertEqual(resolve_iso(label, names), iso)

    def test_fewer_than_three_visits_is_insufficient(self) -> None:
        public, internal = self.classify_one(distributed("AA", [1, 1], spacing=3))
        self.assertEqual(public, [])
        self.assertEqual(internal["classification"], "insufficient")
        self.assertIn("below-minimum-visits", internal["exclusionReasons"])

    def test_three_visits_on_one_day_is_insufficient(self) -> None:
        public, internal = self.classify_one(distributed("AA", [3]))
        self.assertEqual(public, [])
        self.assertEqual(internal["classification"], "insufficient")

    def test_three_visits_across_two_days_is_emerging(self) -> None:
        public, _ = self.classify_one(distributed("AA", [2, 1], spacing=3))
        self.assertEqual(public, [{"iso": "AA", "status": "emerging"}])

    def test_concentrated_repetition_cannot_create_very_high(self) -> None:
        public, internal = self.classify_one(distributed("AA", [55, 5], spacing=10))
        self.assertNotEqual(public[0]["status"], "very-high")
        self.assertGreater(internal["maximumDailyShare"], 0.45)

    def test_distributed_recurrence_receives_more_effective_signal(self) -> None:
        _, concentrated = self.classify_one(distributed("AA", [32, 32], spacing=10))
        _, distributed_state = self.classify_one(distributed("AA", [8] * 8, spacing=2))
        self.assertGreater(distributed_state["effectiveVisits"], concentrated["effectiveVisits"])

    def test_very_high_is_not_awarded_without_independent_conditions(self) -> None:
        public, _ = self.classify_one(distributed("AA", [7] * 6, spacing=2))
        self.assertNotEqual(public[0]["status"], "very-high")

    def test_very_high_is_awarded_when_all_conditions_are_satisfied(self) -> None:
        public, _ = self.classify_one(distributed("AA", [8] * 8, spacing=2))
        self.assertEqual(public[0]["status"], "very-high")

    def test_technical_traffic_policy_includes_cloudflare_bots(self) -> None:
        self.assertFalse(TECHNICAL_TRAFFIC_POLICY["cloudflareBotFilter"])
        self.assertEqual(TECHNICAL_TRAFFIC_POLICY["additionalExclusions"], [])
        self.assertIn("Automated and human traffic are included", TECHNICAL_TRAFFIC_POLICY["limitation"])
        response = {"data": {"viewer": {"accounts": [{"rows": []}]}}}
        with patch("update_global_interest_heat_map.request_json", return_value=response) as request:
            cloudflare_rows("a" * 32, "b" * 32, "token", NOW - timedelta(days=14), NOW)
        query = request.call_args.kwargs["payload"]["query"]
        self.assertIn("OR: [{ bot: 0 }, { bot: 1 }]", query)

    def test_public_payload_keeps_raw_and_quality_adjusted_traffic_views_distinct(self) -> None:
        spaces = canonical_governance_spaces()
        payload = public_payload([{"iso": "AA", "status": "emerging"}], spaces, observation_window(NOW)[0], NOW)
        self.assertEqual(payload["trafficViews"]["raw"]["countryData"], "countries")
        self.assertEqual(payload["trafficViews"]["qualityAdjusted"]["status"], "unavailable")
        self.assertIn("documented evidence", payload["trafficViews"]["qualityAdjusted"]["reason"])

    def test_stale_dataset_detection_uses_36_hour_boundary(self) -> None:
        payload = {"lastCheckedAt": "2026-09-29T12:00:00Z", "lastSuccessfulCloudflareRetrievalAt": "2026-09-29T12:00:00Z"}
        self.assertEqual(freshness_state(payload, NOW), "current")
        self.assertEqual(freshness_state(payload, NOW + timedelta(hours=13)), "stale")

    def test_failed_refresh_preserves_last_valid_dataset(self) -> None:
        source = ROOT / "data" / "oof-global-interest-heat-map.json"
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "dataset.json"
            target.write_bytes(source.read_bytes())
            before = target.read_bytes()
            with self.assertRaises(ValueError):
                atomic_write(target, {"countries": []})
            self.assertEqual(target.read_bytes(), before)

    def test_cloudflare_api_error_cannot_create_a_public_refresh(self) -> None:
        with patch("update_global_interest_heat_map.request_json", return_value={"errors": [{"message": "unavailable"}]}):
            with self.assertRaises(RuntimeError):
                cloudflare_rows("a" * 32, "b" * 32, "token", NOW - timedelta(days=14), NOW)

    def test_skipped_refresh_diagnostic_preserves_public_freshness(self) -> None:
        source = ROOT / "data" / "oof-global-interest-heat-map.json"
        dataset = json.loads(source.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as directory:
            diagnostic = Path(directory) / "refresh.json"
            write_refresh_diagnostic(diagnostic, status="preserved", reason="missing-cloudflare-credentials", now=NOW, dataset=dataset)
            payload = json.loads(diagnostic.read_text(encoding="utf-8"))
            self.assertEqual(payload["refreshStatus"], "preserved")
            self.assertEqual(payload["lastSuccessfulCloudflareRetrievalAt"], dataset["lastSuccessfulCloudflareRetrievalAt"])
            self.assertNotIn("CLOUDFLARE", json.dumps(payload))

    def test_public_payload_contains_no_private_fields(self) -> None:
        payload = json.loads((ROOT / "data" / "oof-global-interest-heat-map.json").read_text(encoding="utf-8"))
        validate(ROOT / "data" / "oof-global-interest-heat-map.json")
        serialized = json.dumps(payload)
        for key in FORBIDDEN_KEYS:
            self.assertNotIn(f'"{key}"', serialized)

    def test_canonical_architecture_index_synchronization(self) -> None:
        spaces = canonical_governance_spaces()
        registry = json.loads((ROOT / "data" / "oof-architecture-registry.json").read_text(encoding="utf-8"))
        self.assertEqual({item["id"] for item in spaces}, {item["id"] for item in registry["architectures"] if item["status"] == "completed"})

    def test_unavailable_canonical_source_fails_safely(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.json"
            with self.assertRaises(FileNotFoundError):
                canonical_governance_spaces(missing)

    def test_unchanged_revision_still_refreshes_public_metadata(self) -> None:
        spaces = canonical_governance_spaces()
        payload = public_payload([{"iso": "AA", "status": "emerging"}], spaces, observation_window(NOW)[0], NOW)
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "dataset.json"
            self.assertTrue(atomic_write(target, payload))
            later = public_payload(payload["countries"], spaces, observation_window(NOW + timedelta(days=1))[0], NOW + timedelta(days=1))
            self.assertEqual(payload["dataRevision"], later["dataRevision"])
            self.assertTrue(atomic_write(target, later))
            refreshed = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(refreshed["lastCheckedAt"], later["lastCheckedAt"])
            self.assertEqual(refreshed["windowStart"], later["windowStart"])
            self.assertFalse(atomic_write(target, later))

    def test_momentum_uses_saturated_daily_activity(self) -> None:
        public, internal = self.classify_one(distributed("AA", [16, 16, 16, 16], spacing=2))
        self.assertTrue(public)
        self.assertEqual(internal["momentumBasis"], "saturated-daily-activity")


if __name__ == "__main__":
    unittest.main()
