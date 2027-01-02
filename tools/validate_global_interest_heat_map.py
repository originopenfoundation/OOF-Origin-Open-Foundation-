#!/usr/bin/env python3
"""Validate the public OOF Global Interest Heat Map payload."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATASET = ROOT / "data" / "oof-global-interest-heat-map.json"
REQUIRED_TOP_LEVEL = {
    "schemaVersion", "algorithmVersion", "windowStart", "windowEnd", "generatedAt", "lastCheckedAt",
    "lastSuccessfulCloudflareRetrievalAt", "lastSuccessfulDatasetGenerationAt", "lastSuccessfulDatasetPublicationAt",
    "dataRevision", "source", "observationUnit", "technicalTraffic", "trafficViews", "canonicalArchitectureSource",
    "continuitySignalReview", "countries", "governanceSpaces",
}
STATUSES = {"very-high", "high", "moderate", "emerging"}
MOMENTUM = {"rapidly-rising", "rising", "stable", "declining"}
FORBIDDEN_KEYS = {
    "visitors", "visitorCount", "sessions", "sessionCount", "population",
    "rawEngagement", "normalizedScore", "score", "reliabilityScore",
    "analyticsId", "deviceId", "userId", "ip", "ipAddress", "uniquePeople", "uniqueUsers"
}


def parse_timestamp(value: object, field: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be an ISO-8601 string")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone")
    return parsed


def freshness_state(payload: dict, now: datetime | None = None) -> str:
    checked = parse_timestamp(payload.get("lastSuccessfulCloudflareRetrievalAt", payload["lastCheckedAt"]), "lastSuccessfulCloudflareRetrievalAt")
    reference = now or datetime.now(timezone.utc)
    return "stale" if reference - checked > timedelta(hours=36) else "current"


def validate(path: Path) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if set(payload) != REQUIRED_TOP_LEVEL:
        raise ValueError(f"Public payload fields differ from the governed schema: {sorted(set(payload) ^ REQUIRED_TOP_LEVEL)}")
    for field in (
        "windowStart", "windowEnd", "generatedAt", "lastCheckedAt",
        "lastSuccessfulCloudflareRetrievalAt", "lastSuccessfulDatasetGenerationAt", "lastSuccessfulDatasetPublicationAt",
    ):
        if field == "lastSuccessfulDatasetPublicationAt" and payload[field] is None and payload.get("algorithmVersion") in {"4.0", "5.0"}:
            continue
        parse_timestamp(payload[field], field)
    if payload["schemaVersion"] != "1.3" or payload["algorithmVersion"] not in {"3.2", "4.0", "5.0"}:
        raise ValueError("Unsupported Global Interest Heat Map schema or algorithm version")
    if payload["algorithmVersion"] == "4.0":
        start = parse_timestamp(payload["windowStart"], "windowStart").astimezone(timezone.utc)
        end = parse_timestamp(payload["windowEnd"], "windowEnd").astimezone(timezone.utc)
        if end - start != timedelta(days=7) or any((start.hour, start.minute, start.second, end.hour, end.minute, end.second)):
            raise ValueError("The observation window must contain seven complete UTC days")
    if payload["algorithmVersion"] == "5.0":
        start = parse_timestamp(payload["windowStart"], "windowStart").astimezone(timezone.utc)
        end = parse_timestamp(payload["windowEnd"], "windowEnd").astimezone(timezone.utc)
        if end - start != timedelta(days=14) or any((start.hour, start.minute, start.second, end.hour, end.minute, end.second)):
            raise ValueError("Recent observation must contain fourteen complete UTC days")
    if not re.fullmatch(r"[a-f0-9]{64}", str(payload["dataRevision"])):
        raise ValueError("dataRevision must be a SHA-256 value")
    if payload["source"] != "Cloudflare Web Analytics":
        raise ValueError("Unexpected analytics source")
    if "not unique people" not in payload["observationUnit"].casefold():
        raise ValueError("Public metadata must distinguish visits from unique people")
    technical = payload["technicalTraffic"]
    if not isinstance(technical, dict) or not isinstance(technical.get("cloudflareBotFilter"), bool):
        raise ValueError("Technical traffic policy must declare whether the Cloudflare bot filter is enabled")
    traffic_views = payload["trafficViews"]
    if not isinstance(traffic_views, dict) or set(traffic_views) != {"raw", "qualityAdjusted"}:
        raise ValueError("trafficViews must declare raw and quality-adjusted public views")
    raw_view = traffic_views["raw"]
    adjusted_view = traffic_views["qualityAdjusted"]
    if raw_view.get("status") != "available" or raw_view.get("countryData") != "countries":
        raise ValueError("Raw traffic view must use the unchanged public country dataset")
    if payload['algorithmVersion'] == '5.0':
        periods = raw_view.get('periods')
        if not isinstance(periods, dict) or set(periods) != {'recent', 'allTime'}:
            raise ValueError('Both observation periods must be supplied')
        for name, days in (('recent', 14), ('allTime', 30)):
            period = periods[name]
            if not isinstance(period, dict) or set(period) != {'windowStart', 'windowEnd', 'countries'}:
                raise ValueError('Invalid period metadata')
            period_start = parse_timestamp(period['windowStart'], 'period windowStart').astimezone(timezone.utc)
            period_end = parse_timestamp(period['windowEnd'], 'period windowEnd').astimezone(timezone.utc)
            if period_end != end or period_end - period_start != timedelta(days=days) or any((period_start.hour, period_start.minute, period_start.second)):
                raise ValueError('Period does not cover the expected complete UTC days')
            if not isinstance(period['countries'], list):
                raise ValueError('Period countries must be a list')
            found = set()
            for entry in period['countries']:
                if not isinstance(entry, dict) or set(entry) != {'iso', 'status'}:
                    raise ValueError('Period exposes unsupported country fields')
                iso = entry['iso']
                if not isinstance(iso, str) or not re.fullmatch(r'[A-Z]{2}', iso) or iso == 'AQ' or iso in found or entry['status'] not in STATUSES:
                    raise ValueError('Invalid period country classification')
                found.add(iso)
        if periods['recent']['countries'] != payload['countries'] or periods['recent']['windowStart'] != payload['windowStart']:
            raise ValueError('Recent period must match the primary dataset')
    if adjusted_view.get("status") != "unavailable" or not isinstance(adjusted_view.get("reason"), str) or not adjusted_view["reason"].strip():
        raise ValueError("Quality-adjusted traffic view must remain explicitly unavailable without sufficient evidence")
    continuity = payload["continuitySignalReview"]
    if not isinstance(continuity, dict) or continuity.get("windowDays") != 30 or continuity.get("enabled") is not False:
        raise ValueError("The 30-day continuity signal must remain explicitly evaluated but disabled")
    if payload["canonicalArchitectureSource"] != "data/oof-architecture-registry.json":
        raise ValueError("Unexpected Canonical Architecture Index source")
    countries = payload["countries"]
    if not isinstance(countries, list):
        raise ValueError("countries must be an array")
    seen: set[str] = set()
    for index, country in enumerate(countries):
        if not isinstance(country, dict):
            raise ValueError(f"countries[{index}] must be an object")
        extras = set(country) - {"iso", "status", "momentum"}
        forbidden = set(country) & FORBIDDEN_KEYS
        if extras or forbidden:
            raise ValueError(f"countries[{index}] exposes unsupported fields: {sorted(extras | forbidden)}")
        iso = country.get("iso")
        if not isinstance(iso, str) or not re.fullmatch(r"[A-Z]{2}", iso):
            raise ValueError(f"countries[{index}].iso must be an ISO alpha-2 code")
        if iso in seen:
            raise ValueError(f"Duplicate country code: {iso}")
        if iso == "AQ":
            raise ValueError("Antarctica must not be published in the interest heat map")
        seen.add(iso)
        if country.get("status") not in STATUSES:
            raise ValueError(f"Invalid public status for {iso}")
        if "momentum" in country and country["momentum"] not in MOMENTUM:
            raise ValueError(f"Invalid momentum for {iso}")
    spaces = payload["governanceSpaces"]
    if not isinstance(spaces, list) or not spaces:
        raise ValueError("governanceSpaces must contain synchronized canonical entries")
    space_ids: set[str] = set()
    for index, space in enumerate(spaces):
        if set(space) != {"id", "acronym", "name", "url"}:
            raise ValueError(f"governanceSpaces[{index}] has unsupported fields")
        if not all(isinstance(space[field], str) and space[field] for field in space):
            raise ValueError(f"governanceSpaces[{index}] contains an empty field")
        if space["id"] in space_ids:
            raise ValueError(f"Duplicate governance space: {space['id']}")
        if space["url"].startswith(("http://", "https://")) or space["url"].startswith("/"):
            raise ValueError(f"Governance space URL must be a repository-relative public URL: {space['id']}")
        space_ids.add(space["id"])
    serialized = json.dumps(payload, ensure_ascii=False)
    leaked = [key for key in FORBIDDEN_KEYS if f'"{key}"' in serialized]
    if leaked:
        raise ValueError(f"Public payload exposes forbidden fields: {sorted(leaked)}")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", nargs="?", type=Path, default=DEFAULT_DATASET)
    args = parser.parse_args()
    payload = validate(args.path)
    print(f"Global Interest Heat Map dataset valid: {len(payload['countries'])} classified countries and {len(payload['governanceSpaces'])} canonical governance spaces")


if __name__ == "__main__":
    main()
