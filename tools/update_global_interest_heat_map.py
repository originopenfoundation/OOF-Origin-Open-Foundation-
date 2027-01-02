#!/usr/bin/env python3
"""Build the public Global Interest Heat Map payload from aggregated analytics."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import socket
import tempfile
import time
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from validate_global_interest_heat_map import validate


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_DATASET = ROOT / "data" / "oof-global-interest-heat-map.json"
ARCHITECTURE_INDEX = ROOT / "data" / "oof-architecture-registry.json"
SCHEMA_VERSION = "1.3"
INTEREST_ALGORITHM_VERSION = "4.0"
GRAPHQL_URL = "https://api.cloudflare.com/client/v4/graphql"
COUNTRY_GEOMETRY = ROOT / "assets" / "data" / "ne_50m_admin_0_countries.geojson"
HOST = "originopenfoundation.org"
WINDOW_DAYS = 7
CLASSIFICATION_CONFIG = {
    "minimumVisits": 3.0,
    "minimumActiveDays": 2,
    "dailyLinearCap": 4.0,
    "dailyLogWeight": 2.0,
    "moderate": {"visits": 12.0, "activeDays": 4, "spanDays": 4, "reliability": 0.25, "score": 0.20},
    "high": {"visits": 30.0, "activeDays": 6, "spanDays": 7, "reliability": 0.55, "score": 0.70},
    "veryHigh": {"visits": 60.0, "activeDays": 8, "spanDays": 10, "reliability": 0.75, "score": 1.20, "maximumDailyShare": 0.45},
}
TECHNICAL_TRAFFIC_POLICY = {
    "cloudflareBotFilter": False,
    "additionalExclusions": [],
    "limitation": "Automated and human traffic are included. The available aggregate Web Analytics rows do not reliably identify individual people, devices, collaborators, programmers, or synthetic traffic.",
}
CONTINUITY_SIGNAL_REVIEW = {
    "windowDays": 30,
    "enabled": False,
    "status": "evaluated-not-enabled",
    "limitation": "The public classification uses the latest seven complete UTC days.",
}


def request_json(url: str, *, token: str | None = None, payload: dict | None = None) -> object:
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json", "User-Agent": "OOF-Global-Interest-Heat-Map/1.0"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, data=body, headers=headers, method="POST" if body else "GET")
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or attempt == 2:
                raise
        except (urllib.error.URLError, TimeoutError, socket.timeout):
            if attempt == 2:
                raise
        time.sleep(2 ** attempt)


def cloudflare_rows(account_id: str, site_tag: str, token: str, start: datetime, end: datetime) -> list[dict]:
    if not re.fullmatch(r"[a-fA-F0-9]{32}", account_id):
        raise ValueError("CLOUDFLARE_ACCOUNT_ID must be a 32-character hexadecimal ID")
    if not re.fullmatch(r"[a-fA-F0-9]{32}", site_tag):
        raise ValueError("CLOUDFLARE_WEB_ANALYTICS_SITE_TAG must be a 32-character hexadecimal ID")
    start_value = start.strftime("%Y-%m-%dT%H:%M:%SZ")
    end_value = end.strftime("%Y-%m-%dT%H:%M:%SZ")
    query = f'''query {{
      viewer {{
        accounts(filter: {{ accountTag: "{account_id}" }}) {{
          rows: rumPageloadEventsAdaptiveGroups(
            limit: 10000
            orderBy: [sum_visits_DESC]
            filter: {{ AND: [
              {{ datetime_geq: "{start_value}", datetime_lt: "{end_value}" }}
              {{ siteTag: "{site_tag}" }}
              {{ requestHost: "{HOST}" }}
              {{ OR: [{{ bot: 0 }}, {{ bot: 1 }}] }}
            ] }}
          ) {{
            sum {{ visits }}
            dimensions {{ countryName date }}
          }}
        }}
      }}
    }}'''
    result = request_json(GRAPHQL_URL, token=token, payload={"query": query, "variables": {}})
    if not isinstance(result, dict) or result.get("errors"):
        raise RuntimeError(f"Cloudflare Analytics query failed: {result.get('errors') if isinstance(result, dict) else result}")
    accounts = result.get("data", {}).get("viewer", {}).get("accounts", [])
    if not accounts:
        raise RuntimeError("Cloudflare Analytics returned no account data")
    rows = accounts[0].get("rows")
    if not isinstance(rows, list):
        raise RuntimeError("Cloudflare Analytics returned no usable rows array")
    if len(rows) >= 10000:
        raise RuntimeError("Cloudflare Analytics reached the row limit; refusing a potentially incomplete dataset")
    return rows


def country_names(path: Path = COUNTRY_GEOMETRY) -> dict[str, str]:
    geometry = json.loads(path.read_text(encoding='utf-8'))
    names = {}
    for feature in geometry.get('features', []):
        props = feature.get('properties') or {}
        iso = next((str(props.get(key) or '').upper() for key in ('ISO_A2_EH', 'ISO_A2')
                    if re.fullmatch(r'[A-Z]{2}', str(props.get(key) or '').upper())), None)
        if not iso or iso == 'AQ':
            continue
        for key in ('NAME_EN', 'NAME', 'ADMIN', 'NAME_LONG'):
            if props.get(key):
                names[str(props[key]).strip().casefold()] = iso
    if not names:
        raise ValueError('Bundled country metadata is unavailable')
    names.update({'korea, south': 'KR', 'united states': 'US', 'united states of america': 'US'})
    return names


def resolve_iso(value: str, names_to_iso2: dict[str, str]) -> str | None:
    candidate = (value or "").strip()
    if re.fullmatch(r"[A-Za-z]{2}", candidate):
        iso = candidate.upper()
        return None if iso == "AQ" else iso
    iso = names_to_iso2.get(candidate.casefold())
    return None if iso == "AQ" else iso


def saturated_daily_visits(visits: float) -> float:
    cap = CLASSIFICATION_CONFIG["dailyLinearCap"]
    excess = max(0.0, visits - cap)
    return min(visits, cap) + CLASSIFICATION_CONFIG["dailyLogWeight"] * math.log1p(excess)


def meets(metrics: dict, threshold: dict) -> bool:
    return (
        metrics["visits"] >= threshold["visits"]
        and metrics["activeDays"] >= threshold["activeDays"]
        and metrics["spanDays"] >= threshold["spanDays"]
        and metrics["reliability"] >= threshold["reliability"]
        and metrics["normalizedScore"] >= threshold["score"]
    )


def canonical_governance_spaces(path: Path = ARCHITECTURE_INDEX) -> list[dict]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("sourceOfTruth") != "oof-structured-architecture-index.html":
        raise ValueError("Canonical Architecture Index has an unrecognized source of truth")
    spaces = []
    for item in payload.get("architectures", []):
        if item.get("status") != "completed":
            continue
        primary = item.get("primaryPage") or {}
        url = primary.get("url")
        if not all((item.get("id"), item.get("acronym"), item.get("displayName"), url)):
            raise ValueError("Canonical Architecture Index contains an incomplete published entry")
        spaces.append({
            "id": item["id"],
            "acronym": item["acronym"],
            "name": item["displayName"],
            "url": url,
        })
    if not spaces:
        raise ValueError("Canonical Architecture Index contains no published architectures")
    return sorted(spaces, key=lambda item: item["id"])


def classify_legacy(
    rows: list[dict], populations: dict[str, int], names_to_iso2: dict[str, str], now: datetime
) -> tuple[list[dict], dict]:
    countries: dict[str, dict] = defaultdict(lambda: {"visits": 0.0, "days": set(), "daily": defaultdict(float), "exclusionReasons": []})
    unresolved_sources: set[str] = set()
    missing_population: set[str] = set()
    for row in rows:
        dimensions = row.get("dimensions") or {}
        iso = resolve_iso(str(dimensions.get("countryName") or ""), names_to_iso2)
        if not iso:
            unresolved_sources.add(str(dimensions.get("countryName") or "Unknown"))
            continue
        if iso not in populations:
            missing_population.add(iso)
            continue
        visits = float((row.get("sum") or {}).get("visits") or 0)
        if visits <= 0:
            continue
        day = str(dimensions.get("date") or "")[:10]
        countries[iso]["visits"] += visits
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            countries[iso]["days"].add(day)
            countries[iso]["daily"][day] += visits

    eligible: dict[str, dict] = {}
    for iso, metrics in countries.items():
        visits = metrics["visits"]
        active_days = len(metrics["days"])
        if visits < CLASSIFICATION_CONFIG["minimumVisits"]:
            metrics["exclusionReasons"].append("below-minimum-visits")
        if active_days < CLASSIFICATION_CONFIG["minimumActiveDays"]:
            metrics["exclusionReasons"].append("below-minimum-active-days")
        if metrics["exclusionReasons"]:
            continue
        dated_days = sorted(datetime.fromisoformat(day).date() for day in metrics["days"])
        span_days = (dated_days[-1] - dated_days[0]).days + 1
        effective_visits = sum(saturated_daily_visits(value) for value in metrics["daily"].values())
        visits_per_million = effective_visits / max(populations[iso], 1) * 1_000_000
        continuity = min(1.0, active_days / 8.0) * min(1.0, span_days / 10.0)
        reliability = min(1.0, visits / 40.0) * min(1.0, active_days / 8.0) * (0.5 + 0.5 * min(1.0, span_days / 10.0))
        daily_share = max(metrics["daily"].values()) / visits
        repetition_factor = max(0.55, 1.0 - min(0.45, daily_share * 0.35))
        metrics.update({
            "activeDays": active_days,
            "spanDays": span_days,
            "effectiveVisits": effective_visits,
            "continuity": continuity,
            "reliability": reliability,
            "maximumDailyShare": daily_share,
            "normalizedScore": math.log1p(visits_per_million) * reliability * (0.5 + 0.5 * continuity) * repetition_factor,
        })
        if reliability < CLASSIFICATION_CONFIG["moderate"]["reliability"]:
            metrics["exclusionReasons"].append("below-moderate-reliability")
        eligible[iso] = metrics

    public: list[dict] = []
    internal: dict[str, dict] = {}
    recent_start = (now - timedelta(days=7)).date().isoformat()
    prior_start = (now - timedelta(days=14)).date().isoformat()
    for iso, metrics in sorted(countries.items()):
        record = {
            "classification": "insufficient",
            "exclusionReasons": sorted(set(metrics["exclusionReasons"])),
        }
        if iso in eligible:
            evidence = eligible[iso]
            very_high = CLASSIFICATION_CONFIG["veryHigh"]
            if meets(evidence, very_high) and evidence["maximumDailyShare"] <= very_high["maximumDailyShare"]:
                status = "very-high"
            elif meets(evidence, CLASSIFICATION_CONFIG["high"]):
                status = "high"
            elif meets(evidence, CLASSIFICATION_CONFIG["moderate"]):
                status = "moderate"
            else:
                status = "emerging"
            item = {"iso": iso, "status": status}
            # Momentum uses the same saturated daily activity as classification.
            recent = sum(saturated_daily_visits(value) for day, value in metrics["daily"].items() if day >= recent_start)
            prior = sum(saturated_daily_visits(value) for day, value in metrics["daily"].items() if prior_start <= day < recent_start)
            recent_days = sum(1 for day in metrics["daily"] if day >= recent_start)
            prior_days = sum(1 for day in metrics["daily"] if prior_start <= day < recent_start)
            if recent >= 8 and prior >= 8 and recent_days >= 3 and prior_days >= 3:
                ratio = recent / prior
                item["momentum"] = "rapidly-rising" if ratio >= 1.8 else "rising" if ratio >= 1.2 else "declining" if ratio <= 0.75 else "stable"
            public.append(item)
            record["classification"] = status
            record["exclusionReasons"] = sorted(set(evidence["exclusionReasons"]))
            record["momentumBasis"] = "saturated-daily-activity"
            record["effectiveVisits"] = round(evidence["effectiveVisits"], 4)
            record["spanDays"] = evidence["spanDays"]
            record["reliability"] = round(evidence["reliability"], 8)
            record["maximumDailyShare"] = round(evidence["maximumDailyShare"], 8)
        internal[iso] = record
    internal["_coverage"] = {
        "sourceRows": len(rows),
        "sourceCountries": len({str((row.get("dimensions") or {}).get("countryName") or "Unknown") for row in rows}),
        "countriesWithPositiveActivity": len(countries),
        "countriesWithTwoActiveDays": sum(1 for metrics in countries.values() if len(metrics["days"]) >= 2),
        "countriesMeetingMinimumEvidence": len(eligible),
        "classifiedCountries": len(public),
        "unresolvableCountrySources": len(unresolved_sources),
        "countriesMissingPopulationMetadata": len(missing_population),
        "countriesExcludedForReliability": sum(1 for metrics in eligible.values() if "below-moderate-reliability" in metrics["exclusionReasons"]),
        "countriesConstrainedByConcentration": sum(1 for metrics in eligible.values() if metrics.get("maximumDailyShare", 0) > CLASSIFICATION_CONFIG["veryHigh"]["maximumDailyShare"]),
    }
    return public, internal


def observation_window(now: datetime, days: int = WINDOW_DAYS) -> tuple[datetime, datetime]:
    """Return complete UTC calendar days, with an exclusive end."""
    if now.tzinfo is None:
        raise ValueError("Observation time must be timezone-aware")
    if days <= 0:
        raise ValueError("Observation days must be positive")
    end = now.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return end - timedelta(days=days), end


def classify(rows: list[dict], populations: dict[str, int], names_to_iso2: dict[str, str], now: datetime, days: int = WINDOW_DAYS) -> tuple[list[dict], dict]:
    start, end = observation_window(now, days)
    totals: dict[str, float] = defaultdict(float)
    unresolved: set[str] = set()
    unresolved_total = 0.0
    for row in rows:
        dimensions = row.get("dimensions") or {}
        source = str(dimensions.get("countryName") or "Unknown")
        iso = resolve_iso(source, names_to_iso2)
        try:
            day = datetime.fromisoformat(str(dimensions.get("date") or "")).date()
            visits = float((row.get("sum") or {}).get("visits"))
        except (TypeError, ValueError):
            raise ValueError("Cloudflare returned an invalid date or activity value")
        if not start.date() <= day < end.date() or not math.isfinite(visits) or visits < 0:
            raise ValueError("Cloudflare returned an out-of-window or invalid activity value")
        if not iso:
            unresolved.add(source)
            unresolved_total += visits
            continue
        totals[iso] += visits
    public, internal = [], {}
    for iso, total in sorted(totals.items()):
        average = total / days
        status = ("very-high" if average >= 80 else "high" if average >= 40 else
                  "moderate" if average >= 20 else "emerging" if average >= 3 else "insufficient")
        internal[iso] = {"classification": status, "activityTotal": total, "dailyAverage": average,
                         "exclusionReasons": ["below-minimum-signal"] if status == "insufficient" else []}
        if status != "insufficient":
            public.append({"iso": iso, "status": status})
    internal["_coverage"] = {"sourceRows": len(rows), "sourceCountries": len(totals),
                             "classifiedCountries": len(public), "unresolvedCountries": sorted(unresolved),
                             "unresolvedActivityTotal": unresolved_total}
    return public, internal


def classify_month_relative(internal: dict) -> list[dict]:
    """Classify relative shares for the available rolling month, not lifetime."""
    countries = {key: value for key, value in internal.items() if key != '_coverage'}
    total = sum(item['activityTotal'] for item in countries.values()) + internal.get('_coverage', {}).get('unresolvedActivityTotal', 0)
    if total < 30:
        return []
    result = []
    for iso, item in sorted(countries.items()):
        value = item['activityTotal']
        if value < 3:
            continue
        share = value / total
        status = ('very-high' if share >= .25 else 'high' if share >= .10 else
                  'moderate' if share >= .03 else 'emerging')
        result.append({'iso': iso, 'status': status})
    return result


def revision_for(countries: list[dict], governance_spaces: list[dict]) -> str:
    material = json.dumps({
        "algorithmVersion": INTEREST_ALGORITHM_VERSION,
        "technicalTraffic": TECHNICAL_TRAFFIC_POLICY,
        "countries": countries,
        "governanceSpaces": governance_spaces,
    }, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def public_payload(countries: list[dict], governance_spaces: list[dict], start: datetime, now: datetime) -> dict:
    timestamp = now.isoformat().replace("+00:00", "Z")
    _, end = observation_window(now)
    return {
        "schemaVersion": SCHEMA_VERSION,
        "algorithmVersion": INTEREST_ALGORITHM_VERSION,
        "windowStart": start.isoformat().replace("+00:00", "Z"),
        "windowEnd": end.isoformat().replace("+00:00", "Z"),
        "generatedAt": timestamp,
        "lastCheckedAt": timestamp,
        "lastSuccessfulCloudflareRetrievalAt": timestamp,
        "lastSuccessfulDatasetGenerationAt": timestamp,
        "lastSuccessfulDatasetPublicationAt": None,
        "dataRevision": revision_for(countries, governance_spaces),
        "source": "Cloudflare Web Analytics",
        "observationUnit": "Aggregated visits; visits are not unique people or unique users.",
        "technicalTraffic": TECHNICAL_TRAFFIC_POLICY,
        "trafficViews": {
            "raw": {
                "status": "available",
                "label": "Raw Traffic Map",
                "countryData": "countries",
                "classificationVersion": "raw-1.0",
                "description": "All recorded aggregate visits in the governed observation window, including automated and unknown traffic.",
            },
            "qualityAdjusted": {
                "status": "unavailable",
                "label": "Quality-Adjusted Traffic Map",
                "classificationVersion": "quality-adjusted-1.0",
                "reason": "Unavailable pending sufficient documented evidence to identify automated traffic without country, browser, operating-system, referrer, or single-page assumptions.",
            },
        },
        "continuitySignalReview": CONTINUITY_SIGNAL_REVIEW,
        "canonicalArchitectureSource": "data/oof-architecture-registry.json",
        "countries": countries,
        "governanceSpaces": governance_spaces,
    }


def atomic_write(path: Path, payload: dict) -> bool:
    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") == serialized:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=path.parent, delete=False, suffix=".tmp") as stream:
        stream.write(serialized)
        temporary = Path(stream.name)
    validate(temporary)
    os.replace(temporary, path)
    return True


def write_refresh_diagnostic(path: Path, *, status: str, reason: str, now: datetime, dataset: dict | None = None, coverage: dict | None = None) -> None:
    """Write a restricted, aggregate-only workflow diagnostic; never write credentials or identifiers."""
    previous = dataset or json.loads(PUBLIC_DATASET.read_text(encoding="utf-8"))
    payload = {
        "workflowExecutedAt": now.isoformat().replace("+00:00", "Z"),
        "refreshStatus": status,
        "reason": reason,
        "lastSuccessfulCloudflareRetrievalAt": previous.get("lastSuccessfulCloudflareRetrievalAt", previous.get("lastCheckedAt")),
        "lastSuccessfulDatasetGenerationAt": previous.get("lastSuccessfulDatasetGenerationAt", previous.get("generatedAt")),
        "lastSuccessfulDatasetPublicationAt": previous.get("lastSuccessfulDatasetPublicationAt", previous.get("generatedAt")),
        "countryCoverage": coverage or {},
        "artifactPolicy": {"visibility": "repository-actions-artifact", "retentionDays": 14, "contains": "aggregate diagnostics and country exclusion reasons only"},
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--internal-output", type=Path)
    parser.add_argument("--diagnostic-output", type=Path)
    parser.add_argument("--write-skipped-diagnostic", action="store_true")
    parser.add_argument("--skip-reason", default="not-specified")
    args = parser.parse_args()
    now = datetime.now(timezone.utc).replace(microsecond=0)
    if args.write_skipped_diagnostic:
        if not args.diagnostic_output:
            raise ValueError("--diagnostic-output is required with --write-skipped-diagnostic")
        write_refresh_diagnostic(args.diagnostic_output, status="preserved", reason=args.skip_reason, now=now)
        print("Preserved the last valid public dataset and wrote a restricted refresh diagnostic")
        return
    account_id = os.environ["CLOUDFLARE_ACCOUNT_ID"]
    site_tag = os.environ["CLOUDFLARE_WEB_ANALYTICS_SITE_TAG"]
    token = os.environ["CLOUDFLARE_ANALYTICS_API_TOKEN"]
    start, end = observation_window(now, 14)
    month_start, _ = observation_window(now, 30)
    rows = cloudflare_rows(account_id, site_tag, token, month_start, end)
    names_to_iso2 = country_names()
    _, month_internal = classify(rows, {}, names_to_iso2, now, days=30)
    recent_rows = [row for row in rows if str((row.get('dimensions') or {}).get('date') or '') >= start.date().isoformat()]
    public_countries, internal_countries = classify(recent_rows, {}, names_to_iso2, now, days=14)
    month_countries = classify_month_relative(month_internal)
    governance_spaces = canonical_governance_spaces()
    payload = public_payload(public_countries, governance_spaces, start, now)
    payload['algorithmVersion'] = '5.0'
    payload['continuitySignalReview'] = {**CONTINUITY_SIGNAL_REVIEW,
        'limitation': 'Only the most recent 30 complete UTC days are available; lifetime history is not stored.'}
    payload['trafficViews']['raw']['periods'] = {
        'recent': {'windowStart': start.isoformat().replace('+00:00', 'Z'),
                   'windowEnd': end.isoformat().replace('+00:00', 'Z'), 'countries': public_countries},
        'allTime': {'windowStart': month_start.isoformat().replace('+00:00', 'Z'),
                    'windowEnd': end.isoformat().replace('+00:00', 'Z'), 'countries': month_countries},
    }
    payload['dataRevision'] = hashlib.sha256(json.dumps({
        'algorithmVersion': '5.0', 'periods': payload['trafficViews']['raw']['periods'],
        'governanceSpaces': governance_spaces, 'technicalTraffic': TECHNICAL_TRAFFIC_POLICY,
    }, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()
    payload["windowEnd"] = end.isoformat().replace("+00:00", "Z")
    changed = atomic_write(PUBLIC_DATASET, payload)
    coverage = internal_countries.pop("_coverage")
    if args.internal_output:
        args.internal_output.parent.mkdir(parents=True, exist_ok=True)
        args.internal_output.write_text(json.dumps({
            "generatedAt": payload["generatedAt"],
            "lastCheckedAt": payload["lastCheckedAt"],
            "dataWindowStart": start.isoformat().replace("+00:00", "Z"),
            "dataWindowEnd": payload["windowEnd"],
            "algorithmVersion": payload["algorithmVersion"],
            "countryNamesSource": "Bundled Natural Earth country geometry",
            "countryCoverage": coverage,
            "countries": internal_countries,
            "monthCountries": month_internal,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    if args.diagnostic_output:
        write_refresh_diagnostic(
            args.diagnostic_output,
            status="refreshed",
            reason="cloudflare-retrieval-succeeded",
            now=now,
            dataset=payload,
            coverage=coverage,
        )
    action = "Prepared" if changed else "Checked without public classification changes"
    print(f"{action}: public classification dataset validated")


if __name__ == "__main__":
    main()
