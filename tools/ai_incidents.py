#!/usr/bin/env python3
"""OOF Global AI Incident Intelligence data-domain utilities.

The current adapter is intentionally local and review-oriented. External source
adapters can implement SourceAdapter without changing the canonical record or UI.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import tempfile
import time
import unicodedata
import urllib.error
import urllib.request
from urllib.parse import quote, urljoin, urlparse
from abc import ABC, abstractmethod
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser
from functools import lru_cache
from pathlib import Path
from typing import Iterable

from openpyxl import load_workbook

try:
    from tools.incident_analysis_storage import read_assessments
    from tools.incident_categories import operational_category_candidates
    from tools.incident_private_paths import private_state_root, require_private_state
    from tools.incident_intelligence_v2 import scenario_reconstruction, system_failure_classification
except ModuleNotFoundError:
    from incident_analysis_storage import read_assessments
    from incident_categories import operational_category_candidates
    from incident_private_paths import private_state_root, require_private_state
    from incident_intelligence_v2 import scenario_reconstruction, system_failure_classification


ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "ai-incidents"
PRIVATE_ROOT = private_state_root(ROOT)
PUBLIC_ROOT = DATA_ROOT / "public"
STORE_PATH = DATA_ROOT / "incident-store.json"
INBOX_PATH = PRIVATE_ROOT / "manual-inbox.json"
SYNC_STATE_PATH = PRIVATE_ROOT / "sync-state.json"
CANDIDATE_QUEUE_PATH = PRIVATE_ROOT / "candidate-queue.json"
ARCHITECTURE_REGISTRY = ROOT / "data" / "oof-architecture-registry.json"
ANALYSIS_STORE_PATH = DATA_ROOT / "analysis-store.json"
SOURCE_CLARIFICATIONS_PATH = DATA_ROOT / "source-clarifications.json"
COUNTRY_GEOJSON = ROOT / "assets" / "data" / "ne_50m_admin_0_countries.geojson"
AIID_SNAPSHOTS_URL = "https://incidentdatabase.ai/research/snapshots"
AIID_INCIDENT_URL = "https://incidentdatabase.ai/cite/{incident_id}"
ALLOWED_EVENT_TYPES = {"Incident", "Hazard", "Near Miss", "Emerging Risk"}
ALLOWED_EVIDENCE = {"Verified", "High Confidence", "Moderate Confidence", "Unverified"}
ALLOWED_SEVERITY = {"Low", "Moderate", "High", "Critical", "Unclassified"}
DAILY_PROCESSING_LIMIT = 10
DAILY_SOURCE_UPDATE_LIMIT = 10
SOURCE_FRESHNESS_SLO_HOURS = 192


def source_publication_date(source: dict):
    # Earlier AIID imports copied the occurrence date into this field. The
    # weekly incident export does not establish publication of a source report.
    if str(source.get("sourceId") or "").startswith("aiid:") and source.get("sourceType") == "Official weekly data export":
        return None
    return source.get("publicationDate")


def public_source(source: dict) -> dict:
    cleaned = {**source, "publicationDate": source_publication_date(source)}
    if str(source.get("sourceId") or "").startswith("aiid:") and source.get("sourceType") == "Official weekly data export":
        match = re.search(r"AIID_Excel_Export-(\d{4})(\d{2})(\d{2})", str(source.get("datasetUrl") or ""))
        snapshot = "-".join(match.groups()) + "T00:00:00Z" if match else None
        cleaned["snapshotDate"] = source.get("snapshotDate") or snapshot
        if snapshot and source.get("retrievedAt") == snapshot and not source.get("snapshotDate"):
            cleaned["retrievedAt"] = None
    return cleaned

COUNTRY_ALIASES = {
    "u s": "US", "u s a": "US", "united states": "US", "united states of america": "US",
    "american": "US", "britain": "GB", "great britain": "GB", "united kingdom": "GB",
    "british": "GB", "russian": "RU", "chinese": "CN", "canadian": "CA", "australian": "AU",
    "indian": "IN", "japanese": "JP", "south korean": "KR", "north korean": "KP",
    "german": "DE", "french": "FR", "italian": "IT", "spanish": "ES", "brazilian": "BR",
    "mexican": "MX", "ukrainian": "UA", "israeli": "IL", "iranian": "IR", "turkish": "TR",
    "south african": "ZA", "new zealand": "NZ", "dutch": "NL", "swiss": "CH",
}
AMBIGUOUS_COUNTRY_NAMES = {"georgia"}
US_STATE_NAMES = {
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut",
    "delaware", "florida", "hawaii", "idaho", "illinois", "indiana", "iowa", "kansas",
    "kentucky", "louisiana", "maine", "maryland", "massachusetts", "michigan", "minnesota",
    "mississippi", "missouri", "montana", "nebraska", "nevada", "new hampshire", "new jersey",
    "new mexico", "new york", "north carolina", "north dakota", "ohio", "oklahoma", "oregon",
    "pennsylvania", "rhode island", "south carolina", "south dakota", "tennessee", "texas",
    "utah", "vermont", "virginia", "washington state", "west virginia", "wisconsin", "wyoming",
    "district of columbia",
}
ARCHITECTURE_RULES = {
    "validos": ("validation", "verify", "verification", "hallucination", "hallucinated", "misidentified", "misidentification", "misread", "incorrect", "inaccurate", "false citation", "fabricated citation", "error"),
    "cla": ("classification", "classify", "classified", "screening", "recognition", "detection", "labeling", "ranking", "eligibility", "admission", "license plate reader"),
    "obidenity": ("identity", "biometric", "facial", "impersonation", "impersonated", "deepfake", "cloned voice", "voice cloning", "identity theft"),
    "asga": ("autonomous", "self driving", "self-driving", "autopilot", "robot", "drone", "agentic", "ai agent", "automated driving"),
    "integros": ("cyber", "security", "hack", "malware", "phishing", "vulnerability", "data breach", "compromised", "ransomware"),
    "aga": ("accountability", "responsibility", "oversight", "audit", "regulator", "governance failure"),
    "mgia": ("memory", "memorized", "retention", "training data", "data provenance"),
    "clia": ("intelligence", "cognitive", "decision support", "predictive", "reasoning", "chatbot", "large language model", "llm"),
    "simulos": ("simulation", "simulated", "digital twin", "synthetic environment"),
    "vfm": ("pricing", "credit", "loan", "insurance", "financial value", "valuation"),
    "trega": ("tax", "taxation", "taxable", "revenue service"),
    "ora": ("operational reality", "sensor", "perception", "physical environment", "location data"),
}


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def read_json(path: Path, fallback):
    if not path.exists():
        return fallback
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def write_compact_json(path: Path, value) -> None:
    """Write client-side search data without formatting overhead."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")


def write_atomic_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=path.parent,
                                         prefix=".incident-write-", suffix=".tmp", delete=False) as output:
            temporary = Path(output.name)
            output.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def source_record_fingerprint(record: dict) -> str:
    """Fingerprint stable source facts, not per-run retrieval metadata.

    AIID exports provide a new dataset URL and retrieval timestamp for every
    snapshot. Those fields document provenance, but do not mean that an
    incident itself changed. Including them here caused every record in a new
    weekly export to look like a fresh queue candidate.
    """
    sources = []
    for source in record.get("sources") or []:
        stable_source = {
            "sourceId": source.get("sourceId"),
            "url": source.get("url"),
            "publisher": source.get("publisher"),
            "publicationDate": source_publication_date(source),
            "sourceType": source.get("sourceType"),
        }
        if "originalEvidenceUrls" in source:
            stable_source["originalEvidenceUrls"] = sorted(source["originalEvidenceUrls"])
        if "sourceReportedFigures" in source:
            stable_source["sourceReportedFigures"] = source["sourceReportedFigures"]
        if "sourceReportedFields" in source:
            stable_source["sourceReportedFields"] = source["sourceReportedFields"]
        sources.append(stable_source)
    projection = {
        key: record.get(key) for key in (
            "id", "title", "summary", "eventType", "occurredAt", "reportedAt", "country",
            "countryCode", "region", "organization", "system", "technology", "industry",
            "aiSystemType", "impactTypes", "affectedParties",
        )
    }
    projection["sources"] = sorted(sources, key=lambda source: (str(source.get("sourceId") or ""), str(source.get("url") or "")))
    return hashlib.sha256(json.dumps(projection, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def evidence_match_key(url: str) -> str:
    """Comparison only: preserve the original citation and meaningful query parameters."""
    raw = str(url)
    try:
        parsed = urlparse(raw)
    except ValueError:
        return raw
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        return raw.rstrip('/')
    query = '&'.join(part for part in parsed.query.split('&')
                     if part.partition('=')[0].lower() not in
                     {'utm_source', 'utm_medium', 'utm_campaign', 'utm_content', 'utm_term', 'gclid', 'fbclid'})
    return parsed._replace(netloc=parsed.netloc.lower(), path=parsed.path.rstrip('/'), query=query).geturl()


def potential_existing_duplicates(candidate: dict, existing: Iterable[dict]) -> set[str]:
    candidate_sources = candidate.get('sources') or []
    candidate_ids = {source.get('sourceId') for source in candidate_sources if source.get('sourceId')}
    candidate_urls = {evidence_match_key(url) for source in candidate_sources
                      for url in [source.get('url'), *(source.get('originalEvidenceUrls') or [])] if url}
    title = normalized_text(candidate.get('title') or '')
    matches = set()
    for item in existing:
        sources = item.get('sources') or []
        if candidate_ids.intersection(source.get('sourceId') for source in sources):
            continue
        urls = {evidence_match_key(url) for source in sources
                for url in [source.get('url'), *(source.get('originalEvidenceUrls') or [])] if url}
        if (item.get('id') == candidate.get('id') or (title and title == normalized_text(item.get('title') or ''))
                or candidate_urls.intersection(urls)):
            matches.add(item['id'])
    return matches


def queue_candidates(candidates: Iterable[dict], existing: Iterable[dict], path: Path = CANDIDATE_QUEUE_PATH) -> dict:
    payload = read_json(path, {"schemaVersion": "1.0", "updatedAt": None, "candidates": []})
    def queue_key(record):
        if record.get("sourceReviewRequired"):
            sources = record.get("sources") or []
            return "review:" + str((sources[0] if sources else {}).get("sourceId") or record["id"])
        return record["id"]
    queued = {queue_key(item["record"]): item for item in payload.get("candidates", []) if item.get("record", {}).get("id")}
    existing = list(existing)
    existing_by_id = {item["id"]: item for item in existing}
    existing_fingerprints = {item["id"]: source_record_fingerprint(item) for item in existing}
    by_title, by_url = defaultdict(set), defaultdict(set)
    for item in existing:
        if item.get("title"):
            by_title[normalized_text(item["title"])].add(item["id"])
        for source in item.get("sources") or []:
            for url in [source.get("url"), *(source.get("originalEvidenceUrls") or [])]:
                if url:
                    by_url[evidence_match_key(url)].add(item["id"])
    decisions = {event.get("sourceId"): event for event in payload.get("sourceReviewHistory", [])}
    added = refreshed = new_candidates = changed_candidates = 0
    for record in candidates:
        fingerprint = source_record_fingerprint(record)
        identity_leads = []
        if record.get("sourceReviewRequired"):
            sources = record.get("sources") or []
            source_id = (sources[0] if sources else {}).get("sourceId")
            prior_entry = queued.get('review:' + str(source_id)) or queued.get(record['id']) or {}
            identity_leads = [lead for lead in prior_entry.get('identityLeads', [])
                              if lead.get('candidateFingerprint') == fingerprint]
            decision = decisions.get(source_id) or {}
            if decision.get("candidateFingerprint") == fingerprint:
                if decision.get("decision") == "reject":
                    continue
                if decision.get("decision") == "accept":
                    confirmed = set((decision.get('identityReview') or {}).get('possibleDuplicateIncidentIds') or [])
                    current_matches = potential_existing_duplicates(record, existing)
                    current_matches.update(lead['relatedIncidentId'] for lead in identity_leads)
                    if current_matches <= confirmed:
                        record = {**record, "sourceReviewRequired": False, "publicationStatus": "Monitored",
                                  "verificationState": "Source Catalogued / OOF Not Assessed"}
                    else:
                        stale = [key for key, item in queued.items() if item.get('candidateKind') != 'source-review'
                                 and any(source.get('sourceId') == source_id for source in item.get('record', {}).get('sources', []))]
                        for key in stale:
                            queued.pop(key)
            elif decision.get("decision") == "accept":
                stale = [key for key, item in queued.items() if item.get("candidateKind") != "source-review"
                         and any(source.get("sourceId") == source_id for source in item.get("record", {}).get("sources", []))]
                for key in stale:
                    queued.pop(key)
        key = queue_key(record)
        if existing_fingerprints.get(record["id"]) == fingerprint:
            queued.pop(key, None)
            continue
        candidate_kind = ("source-review" if record.get("sourceReviewRequired") else
                          "new" if record["id"] not in existing_by_id else "source-change")
        entry = {
            "incidentId": record["id"], "fingerprint": fingerprint,
            "discoveredAt": queued.get(key, {}).get("discoveredAt") or now_iso(),
            "candidateKind": candidate_kind,
            "record": record,
        }
        if record.get("sourceReviewRequired"):
            possible = set(by_title.get(normalized_text(record.get("title")), set()))
            possible.update(lead['relatedIncidentId'] for lead in identity_leads)
            if record["id"] in existing_by_id:
                possible.add(record["id"])
            for source in record.get("sources") or []:
                for url in [source.get("url"), *(source.get("originalEvidenceUrls") or [])]:
                    if url:
                        possible.update(by_url.get(evidence_match_key(url), set()))
            if possible:
                entry["possibleDuplicateIncidentIds"] = sorted(possible)
                entry["identityReviewNote"] = "Possible match or identifier collision; independent review is required."
        if identity_leads:
            entry['identityLeads'] = identity_leads
        previous = queued.get(key) or {}
        if previous.get("fingerprint") == fingerprint:
            for field in ("sourceEvidence", "sourceEvidenceAttempts", "sourceEvidenceLastError", "sourceResearch"):
                if field in previous:
                    entry[field] = previous[field]
        if key in queued:
            if queued[key].get("fingerprint") != fingerprint:
                refreshed += 1
        else:
            added += 1
            if candidate_kind == "new":
                new_candidates += 1
            elif candidate_kind == "source-change":
                changed_candidates += 1
        queued[key] = entry
    ordered = sorted(queued.values(), key=lambda item: (item.get("discoveredAt") or "", item["incidentId"]))
    write_atomic_json(path, {**payload, "schemaVersion": "1.0", "updatedAt": now_iso(), "candidates": ordered})
    return {
        "added": added, "refreshed": refreshed, "queued": len(ordered),
        "newCandidates": new_candidates, "changedCandidates": changed_candidates,
    }


def candidate_source(item: dict) -> str:
    sources = item.get("record", {}).get("sources") or []
    source_id = str((sources[0] if sources else {}).get("sourceId") or "unknown")
    return source_id.split(":", 1)[0].casefold()


def record_identity_lead(source_id: str, incident_id: str, evidence_url: str, note: str,
                         existing: Iterable[dict], path: Path = CANDIDATE_QUEUE_PATH) -> dict:
    parsed = urlparse(evidence_url)
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password
            or parsed.query or parsed.fragment or not note.strip() or len(note) > 500):
        raise ValueError('Identity lead requires a public HTTPS evidence URL and a concise note')
    records = list(existing)
    if sum(record.get('id') == incident_id for record in records) != 1:
        raise ValueError('Identity lead must refer to one existing incident')
    payload = read_json(path, {'schemaVersion': '1.0', 'candidates': []})
    matches = [item for item in payload.get('candidates', []) if item.get('candidateKind') == 'source-review'
               and any(source.get('sourceId') == source_id for source in item.get('record', {}).get('sources', []))]
    if len(matches) != 1:
        raise ValueError('Source review candidate not found or ambiguous')
    entry = matches[0]
    lead = {'relatedIncidentId': incident_id, 'candidateFingerprint': entry['fingerprint'],
            'evidenceUrl': evidence_url, 'note': note.strip(), 'recordedAt': now_iso(),
            'status': 'POSSIBLE_MATCH_REQUIRES_REVIEW'}
    leads = [item for item in entry.get('identityLeads', []) if item.get('relatedIncidentId') != incident_id]
    entry['identityLeads'] = leads + [lead]
    entry['possibleDuplicateIncidentIds'] = sorted(set(entry.get('possibleDuplicateIncidentIds') or []) | {incident_id})
    entry['identityReviewNote'] = 'Possible match or identifier collision; independent review is required.'
    payload['updatedAt'] = now_iso()
    write_atomic_json(path, payload)
    return lead


def configured_daily_limit(name: str, default: int | None) -> int | None:
    """A missing limit means all eligible queued records can be processed."""
    value = os.environ.get(name)
    if value is None or value.strip().lower() in {'', 'unlimited', 'none'}:
        return default
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def review_source_candidate(source_id: str, decision: str, reviewer: str, reason: str,
                            existing: Iterable[dict], path: Path = CANDIDATE_QUEUE_PATH,
                            confirm_distinct: bool = False) -> dict:
    if decision not in {"accept", "reject"} or not reviewer.strip() or not reason.strip():
        raise ValueError("source review requires accept/reject, reviewer and reason")
    payload = read_json(path, {"schemaVersion": "1.0", "candidates": []})
    matches = [item for item in payload.get("candidates", []) if item.get("candidateKind") == "source-review"
               and any(source.get("sourceId") == source_id for source in item.get("record", {}).get("sources", []))]
    if len(matches) != 1:
        raise ValueError("source review candidate not found or ambiguous")
    entry = matches[0]
    records = list(existing)
    possible_matches = set(entry.get('possibleDuplicateIncidentIds') or [])
    possible_matches.update(potential_existing_duplicates(entry['record'], records))
    if decision == "accept":
        for record in records:
            if record.get("id") == entry["incidentId"] and not any(s.get("sourceId") == source_id for s in record.get("sources", [])):
                raise ValueError("source candidate identifier collides with an unrelated incident")
        if any(item is not entry and item.get("incidentId") == entry["incidentId"] for item in payload.get("candidates", [])):
            raise ValueError("source candidate identifier collides with another queued item")
        if possible_matches and not confirm_distinct:
            raise ValueError("potential duplicate requires explicit reviewer confirmation that it is distinct")
    event = {"sourceId": source_id, "incidentId": entry["incidentId"], "decision": decision,
             "reviewer": reviewer, "reason": reason, "reviewedAt": now_iso(),
             "candidateFingerprint": entry.get("fingerprint"),
             "sourceSnapshot": json.loads(json.dumps(entry["record"], ensure_ascii=False)),
             "oofApproval": False}
    if decision == "accept" and possible_matches:
        event["identityReview"] = {"decision": "confirmed-distinct", "possibleDuplicateIncidentIds": sorted(possible_matches)}
    if entry.get('identityLeads'):
        event['identityLeadsSnapshot'] = json.loads(json.dumps(entry['identityLeads'], ensure_ascii=False))
    if entry.get("sourceEvidence"):
        event["sourceEvidenceSnapshot"] = json.loads(json.dumps(entry["sourceEvidence"], ensure_ascii=False))
    if entry.get("sourceResearch"):
        event["sourceResearchSnapshot"] = json.loads(json.dumps(entry["sourceResearch"], ensure_ascii=False))
    payload.setdefault("sourceReviewHistory", []).append(event)
    if decision == "reject":
        payload["candidates"].remove(entry)
    else:
        entry["record"]["sourceReviewRequired"] = False
        entry["record"]["publicationStatus"] = "Monitored"
        entry["record"]["verificationState"] = "Source Catalogued / OOF Not Assessed"
        entry["candidateKind"] = "source-change" if entry["incidentId"] in {r["id"] for r in records} else "new"
        entry["sourceReview"] = event
    payload["updatedAt"] = now_iso()
    write_atomic_json(path, payload)
    return event


def process_candidate_queue(repository, limit: int | None = DAILY_PROCESSING_LIMIT, path: Path = CANDIDATE_QUEUE_PATH,
                            update_limit: int | None = DAILY_SOURCE_UPDATE_LIMIT, daily_limit: int | None = DAILY_PROCESSING_LIMIT) -> dict:
    payload = read_json(path, {"schemaVersion": "1.0", "candidates": []})
    candidates = payload.get("candidates", [])
    for item in candidates:
        if item.get('candidateKind') not in {'new', 'source-change'}:
            continue
        try:
            validate_incident(item.get('record') or {})
        except (ValueError, TypeError, KeyError) as error:
            item['candidateKind'] = 'source-review'
            item.setdefault('record', {})['sourceReviewRequired'] = True
            item['reviewReason'] = f'Pre-publication validation failed: {error}'
    today = now_iso()[:10]
    budget = dict(payload.get("newIncidentBudget") or {})
    if budget.get("date") != today:
        budget = {"date": today, "reservedIncidentIds": []}
    reserved = list(dict.fromkeys(budget.get("reservedIncidentIds") or []))
    if limit is None:
        limit = len(candidates)
    if update_limit is None:
        update_limit = len(candidates)
    if daily_limit is None:
        daily_limit = len(candidates) + len(reserved)
    # New incidents and source updates have independent bounded workloads.
    # Preserve FIFO order within each group and retain unknown kinds for review.
    new_candidates = sorted(
        (item for item in candidates if item.get("candidateKind") == "new"),
        key=lambda item: str(item.get("record", {}).get("occurredAt") or ""), reverse=True,
    )
    sources = sorted({candidate_source(item) for item in new_candidates})
    last_priority = payload.get("sourceRotation", {}).get("lastPrioritySource")
    first_index = (sources.index(last_priority) + 1) % len(sources) if last_priority in sources else 0
    ordered_sources = sources[first_index:] + sources[:first_index]
    selected_new = []
    selected_reserved = [item for item in new_candidates if item.get("incidentId") in reserved]
    selected_new.extend(selected_reserved[:max(0, limit)])
    for source in ordered_sources:
        capacity = min(max(0, limit - len(selected_new)), max(0, daily_limit - len(reserved)))
        fresh = [item for item in new_candidates if candidate_source(item) == source and item.get("incidentId") not in reserved]
        chosen = fresh[:capacity]
        selected_new.extend(chosen)
        reserved.extend(item["incidentId"] for item in chosen)
    selected_updates = [item for item in candidates if item.get("candidateKind") == "source-change"][:max(0, update_limit)]
    selected = selected_new + selected_updates
    if selected_new:
        budget["reservedIncidentIds"] = reserved
        payload["newIncidentBudget"] = budget
        # Persist the reservation before mutating the incident store so a
        # retry cannot exceed the daily publication budget after a crash.
        write_atomic_json(path, {**payload, "updatedAt": now_iso(), "candidates": candidates})
    created, updated = repository.upsert_sources(item["record"] for item in selected) if selected else (0, 0)
    selected_ids = {id(item) for item in selected}
    remaining = [item for item in candidates if id(item) not in selected_ids]
    rotation = dict(payload.get("sourceRotation") or {})
    if selected_new:
        rotation["lastPrioritySource"] = ordered_sources[0]
    write_atomic_json(path, {**payload, "schemaVersion": "1.0", "updatedAt": now_iso(), "sourceRotation": rotation, "candidates": remaining})
    return {
        "processed": len(selected), "created": created, "updated": updated, "remaining": len(remaining),
        "processedNew": sum(item.get("candidateKind") == "new" for item in selected),
        "processedSourceChanges": sum(item.get("candidateKind") == "source-change" for item in selected),
        "remainingNew": sum(item.get("candidateKind") == "new" for item in remaining),
        "remainingSourceChanges": sum(item.get("candidateKind") == "source-change" for item in remaining),
        "remainingSourceReview": sum(item.get("candidateKind") == "source-review" for item in remaining),
        "prioritySource": ordered_sources[0] if selected_new else None,
    }


def slugify(value: str) -> str:
    value = re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")
    return value or "incident"


def normalized_text(value) -> str:
    text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()


def country_aliases() -> dict[str, str]:
    aliases = dict(COUNTRY_ALIASES)
    for code, name in _country_names().items():
        normalized_name = normalized_text(name)
        if normalized_name not in AMBIGUOUS_COUNTRY_NAMES:
            aliases[normalized_name] = code
    for state in US_STATE_NAMES:
        aliases[state] = "US"
    return aliases


def infer_country(record: dict) -> tuple[str, str | None]:
    existing_code = _normalize_country_code(record.get("countryCode"))
    names = _country_names()
    if existing_code:
        return names.get(existing_code, record.get("country") or existing_code), existing_code

    aliases = sorted(country_aliases().items(), key=lambda item: len(item[0]), reverse=True)
    weighted_fields = (
        (record.get("title"), 4),
        (record.get("organization"), 3),
        (record.get("region"), 3),
        (record.get("summary"), 1),
        (" ".join(record.get("affectedParties") or []), 1),
    )
    scores: Counter[str] = Counter()
    for value, weight in weighted_fields:
        text = normalized_text(value)
        if not text:
            continue
        occupied: list[tuple[int, int]] = []
        for alias, code in aliases:
            if not alias:
                continue
            pattern = re.compile(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])")
            for match in pattern.finditer(text):
                span = match.span()
                if any(span[0] < end and span[1] > start for start, end in occupied):
                    continue
                scores[code] += weight
                occupied.append(span)
    if not scores:
        return "Location not specified", None
    ranked = scores.most_common()
    if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
        return "Multiple countries", None
    code = ranked[0][0]
    return names.get(code, code), code


def classify_architecture(record: dict) -> dict:
    registry = read_json(ARCHITECTURE_REGISTRY, {"architectures": []})
    approved = {item["id"]: item for item in registry["architectures"]}
    text = normalized_text(" ".join(str(record.get(key) or "") for key in (
        "title", "summary", "organization", "system", "technology", "industry", "aiSystemType"
    )))
    scores: Counter[str] = Counter()
    matches: dict[str, list[str]] = defaultdict(list)
    padded_text = f" {text} "
    for architecture_id, keywords in ARCHITECTURE_RULES.items():
        if architecture_id not in approved:
            continue
        for keyword in keywords:
            normalized_keyword = normalized_text(keyword)
            if normalized_keyword and f" {normalized_keyword} " in padded_text:
                scores[architecture_id] += 1
                matches[architecture_id].append(keyword)

    if scores:
        ranked = sorted(scores, key=lambda architecture_id: (-scores[architecture_id], architecture_id))
        primary = ranked[0]
        secondary = ranked[1:3]
        if primary != "aig" and "aig" in approved and "aig" not in secondary:
            secondary = (secondary + ["aig"])[:3]
        signals = ", ".join(matches[primary][:4])
        rationale = f"Automated mapping matched incident descriptors to {approved[primary]['displayName']} using signals: {signals}. Human review remains available."
    else:
        primary = "aig" if "aig" in approved else next(iter(approved), None)
        secondary = []
        rationale = "Automated mapping assigned the general AI governance architecture because no more specific approved architecture signal was sufficiently explicit. Human review remains available."

    if not primary:
        return {
            "status": "NO_ARCHITECTURE_IDENTIFIED", "classification": "Automated",
            "primaryArchitectureId": None, "secondaryArchitectureIds": [],
            "architectureIndexState": None, "classifiedAt": record.get("updatedAt") or now_iso(),
            "confidence": None, "rationale": "No approved architecture was available in the Architecture Index.",
        }
    return {
        "status": "ARCHITECTURE_IDENTIFIED",
        "classification": "Automated",
        "primaryArchitectureId": primary,
        "secondaryArchitectureIds": secondary,
        "architectureIndexState": approved[primary].get("acronymLabel") or approved[primary].get("acronym"),
        "classifiedAt": record.get("updatedAt") or now_iso(),
        "confidence": None,
        "confidenceLimitation": "Automated descriptor matching has no calibrated confidence estimate.",
        "rationale": rationale,
    }


def enrich_incident(record: dict) -> dict:
    enriched = dict(record)
    country, country_code = infer_country(enriched)
    enriched["country"] = country
    enriched["countryCode"] = country_code
    architecture = enriched.get("architectureRelevance") or {}
    if architecture.get("classification") != "Human Approved":
        enriched["architectureRelevance"] = classify_architecture(enriched)
    return enriched


# Reserved only for reviewed ID collisions, never for deciding event identity.
ID_RESERVATIONS = json.loads(Path(__file__).with_name("incident_id_reservations.json").read_text(encoding="utf-8"))


def stable_incident_id(source_id: str) -> str:
    if source_id in ID_RESERVATIONS:
        return ID_RESERVATIONS[source_id]
    number = int(hashlib.sha256(source_id.encode("utf-8")).hexdigest()[:12], 16) % 1_000_000
    return f"OOF-AII-{number:06d}"


def dedup_key(record: dict) -> str:
    values = [
        str(record.get("occurredAt") or record.get("reportedAt") or "")[:10],
        str(record.get("countryCode") or "").upper(),
        str(record.get("organization") or "").casefold(),
        str(record.get("system") or "").casefold(),
        re.sub(r"\W+", " ", str(record.get("title") or "").casefold()).strip(),
    ]
    return hashlib.sha256("|".join(values).encode("utf-8")).hexdigest()


def validate_incident(record: dict) -> None:
    required = ("id", "slug", "title", "eventType", "evidenceConfidence", "publicationStatus", "sources", "createdAt", "updatedAt")
    missing = [key for key in required if not record.get(key)]
    if missing:
        raise ValueError(f"Incident is missing required fields: {', '.join(missing)}")
    if not re.fullmatch(r"OOF-AII-\d{6}", record["id"]):
        raise ValueError("Incident ID does not match the stable OOF-AII identifier format")
    if record["eventType"] not in ALLOWED_EVENT_TYPES:
        raise ValueError(f"Unsupported event type: {record['eventType']}")
    if record["evidenceConfidence"] not in ALLOWED_EVIDENCE:
        raise ValueError(f"Unsupported evidence confidence: {record['evidenceConfidence']}")
    if record.get("severity", "Unclassified") not in ALLOWED_SEVERITY:
        raise ValueError(f"Unsupported severity: {record['severity']}")
    if not record["sources"]:
        raise ValueError("At least one source with provenance is required")
    if not any(source.get('sourceId') and urlparse(str(source.get('url') or '')).scheme in {'http', 'https'}
               and urlparse(str(source.get('url') or '')).netloc for source in record['sources']):
        raise ValueError("At least one source must have an identifier and an HTTP(S) URL")


class SourceAdapter(ABC):
    name: str

    @abstractmethod
    def fetch_new_records(self, since: str | None) -> list[dict]:
        raise NotImplementedError

    @abstractmethod
    def normalize(self, record: dict) -> dict:
        raise NotImplementedError

    def metadata(self) -> dict:
        return {"name": self.name, "mode": "incremental"}


class ManualOOFIncidentAdapter(SourceAdapter):
    name = "ManualOOFIncidentAdapter"

    def fetch_new_records(self, since: str | None) -> list[dict]:
        del since
        return read_json(INBOX_PATH, [])

    def normalize(self, record: dict) -> dict:
        source = record.get("source") or {}
        source_id = str(source.get("sourceId") or source.get("url") or record.get("title") or "")
        created = record.get("createdAt") or now_iso()
        incident_id = record.get("id") or stable_incident_id(source_id)
        normalized = {
            "id": incident_id,
            "slug": record.get("slug") or f"{incident_id.casefold()}-{slugify(record.get('title', 'incident'))}",
            "title": record.get("title"),
            "summary": record.get("summary", ""),
            "eventType": record.get("eventType", "Incident"),
            "occurredAt": record.get("occurredAt"),
            "reportedAt": record.get("reportedAt"),
            "country": record.get("country"),
            "countryCode": record.get("countryCode"),
            "region": record.get("region"),
            "coordinates": record.get("coordinates"),
            "organization": record.get("organization"),
            "system": record.get("system"),
            "technology": record.get("technology"),
            "industry": record.get("industry"),
            "aiSystemType": record.get("aiSystemType"),
            "severity": record.get("severity", "Unclassified"),
            "impactTypes": record.get("impactTypes", []),
            "affectedParties": record.get("affectedParties", []),
            "evidenceConfidence": record.get("evidenceConfidence", "Unverified"),
            "verificationState": record.get("verificationState", "Pending Review"),
            "publicationStatus": record.get("publicationStatus", "Pending Review"),
            "sources": record.get("sources") or [{
                "sourceId": source_id,
                "publisher": source.get("publisher", "Unknown"),
                "publicationDate": source.get("publicationDate"),
                "sourceType": source.get("sourceType"),
                "url": source.get("url"),
                "retrievedAt": source.get("retrievedAt") or now_iso(),
                "verificationStatus": source.get("verificationStatus", "Pending Review"),
            }],
            "architectureRelevance": record.get("architectureRelevance") or {
                "status": "NOT_ASSESSED",
                "classification": "Not Assessed",
                "primaryArchitectureId": None,
                "secondaryArchitectureIds": [],
                "architectureIndexState": None,
                "classifiedAt": None,
                "confidence": None,
                "rationale": None,
            },
            "assessment": record.get("assessment"),
            "createdAt": created,
            "updatedAt": record.get("updatedAt") or created,
        }
        validate_incident(normalized)
        return normalized


class DiddledByAIAdapter(SourceAdapter):
    """Acquire the open ledger as review-only candidates, not verified incidents."""

    name = "DiddledByAIAdapter"
    url = "https://diddledby.ai/data/incidents.json"
    max_bytes = 20 * 1024 * 1024

    def __init__(self, dataset=None):
        self.dataset = dataset
        self.generated_at = None

    def fetch_new_records(self, since: str | None) -> list[dict]:
        del since  # Review the complete snapshot so corrections are not missed.
        if self.dataset is None:
            request = urllib.request.Request(self.url, headers={"User-Agent": "OOF-Incident-Sync/1.0", "Accept": "application/json"})
            with urllib.request.urlopen(request, timeout=60) as response:
                final = urlparse(response.geturl())
                if final.scheme != "https" or final.netloc != "diddledby.ai":
                    raise ValueError("Diddled By AI dataset redirected outside the approved host")
                raw = response.read(self.max_bytes + 1)
            if len(raw) > self.max_bytes:
                raise ValueError("Diddled By AI dataset exceeds the size limit")
            self.dataset = json.loads(raw.decode("utf-8"))
        data = self.dataset
        if not isinstance(data, dict) or not isinstance(data.get("incidents"), list):
            raise ValueError("Diddled By AI dataset has an invalid incident list")
        if not isinstance(data.get("count"), int) or data["count"] != len(data["incidents"]):
            raise ValueError("Diddled By AI dataset count does not match the incident list")
        if not isinstance(data.get("licence"), dict) or data["licence"].get("name") != "CC BY 4.0":
            raise ValueError("Diddled By AI dataset license requires review")
        self.generated_at = data.get("generated_at")
        return data["incidents"]

    def normalize(self, record: dict) -> dict:
        if not isinstance(record, dict):
            raise ValueError("Diddled By AI incident is not an object")
        url = str(record.get("url") or "").strip()
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.netloc != "diddledby.ai" or not re.fullmatch(r"/events/[a-z0-9-]+/?", parsed.path) or parsed.query or parsed.fragment:
            raise ValueError("Diddled By AI incident URL is invalid")
        if not isinstance(record.get("title"), str) or not isinstance(record.get("summary"), str):
            raise ValueError("Diddled By AI incident title or summary has an invalid type")
        title, summary = record["title"].strip(), record["summary"].strip()
        if not title or len(title) > 500 or not summary or len(summary) > 20000:
            raise ValueError("Diddled By AI incident title or summary is missing or oversized")
        source_text = record.get("sources") or ""
        if not isinstance(source_text, str) or len(source_text) > 30000:
            raise ValueError("Diddled By AI original sources are invalid")
        evidence_urls = sorted(set(re.findall(r"https?://[^\s<>\"']+", source_text)))
        if not evidence_urls or any(len(item) > 2048 or not urlparse(item).hostname or urlparse(item).username or urlparse(item).password for item in evidence_urls):
            raise ValueError("Diddled By AI incident lacks an original evidence URL")
        published = str(record.get("date_published") or "").strip()
        if published:
            try:
                datetime.strptime(published, "%Y-%m-%d")
            except ValueError as error:
                raise ValueError("Diddled By AI publication date is invalid") from error
        source_id = "diddledbyai:" + parsed.path.rstrip("/").rsplit("/", 1)[-1]
        incident_id = stable_incident_id(source_id)
        timestamp = now_iso()
        figures = {key: record.get(key) for key in ("documented_loss_usd", "loss_kind", "estimate_band", "damage_counted_usd", "claimed_usd")}
        reported_fields = {key: record.get(key) for key in ("date_reported", "sectors", "companies", "ai_products", "countries", "what_went_wrong", "who_got_hurt", "outcome", "deaths", "injured", "severity", "ai_blame")}
        normalized = ManualOOFIncidentAdapter().normalize({
            "id": incident_id, "title": title, "summary": summary, "eventType": "Incident",
            "occurredAt": None, "reportedAt": published or None, "severity": "Unclassified",
            "evidenceConfidence": "Unverified", "verificationState": "Pending Review", "publicationStatus": "Pending Review",
            "sources": [{"sourceId": source_id, "publisher": "Diddled By AI", "publicationDate": published or None,
                         "sourceType": "Open source incident catalogue", "url": url, "datasetUrl": self.url,
                         "retrievedAt": timestamp, "verificationStatus": "Pending Review", "originalEvidenceUrls": evidence_urls,
                         "license": "CC BY 4.0", "attributionUrl": "https://diddledby.ai/", "sourceReportedFigures": figures,
                         "sourceReportedFields": reported_fields}],
        })
        normalized["sourceReviewRequired"] = True
        return normalized

    def metadata(self) -> dict:
        return {"name": self.name, "mode": "full-snapshot-review-only", "datasetUrl": self.url,
                "datasetGeneratedAt": self.generated_at, "license": "CC BY 4.0",
                "limitation": "Candidates require source review and cross-source identity resolution before publication."}


class AIIDWeeklyExcelAdapter(SourceAdapter):
    """Read a bounded public projection from the official weekly AIID export."""

    name = "AIIDWeeklyExcelAdapter"

    def __init__(self, workbook_bytes: bytes | None = None, snapshot_url: str | None = None, history_cursor=None, latest_seen_id=None):
        self.workbook_bytes = workbook_bytes
        self.snapshot_url = snapshot_url
        self.history_cursor = history_cursor
        self.latest_seen_id = latest_seen_id

    @staticmethod
    def _request(url: str) -> bytes:
        request = urllib.request.Request(url, headers={"User-Agent": "OOF-Incident-Sync/1.0"})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    return response.read()
            except urllib.error.HTTPError as error:
                if error.code != 429 and error.code < 500:
                    raise
                if attempt == 2:
                    raise
            except (urllib.error.URLError, TimeoutError, OSError):
                if attempt == 2:
                    raise
            time.sleep(2 ** attempt)
        raise RuntimeError('Source request failed')

    def _latest_snapshot_url(self) -> str:
        if self.snapshot_url:
            return self.snapshot_url
        html = self._request(AIID_SNAPSHOTS_URL).decode("utf-8", errors="replace")
        matches = re.findall(r'https://[^"\']+/AIID_Excel_Export-(\d{8})\.xlsx', html)
        if not matches:
            raise ValueError("No AIID weekly Excel snapshot was found")
        snapshot_date = max(matches)
        match = re.search(rf'https://[^"\']+/AIID_Excel_Export-{snapshot_date}\.xlsx', html)
        if not match:
            raise ValueError("The latest AIID weekly Excel snapshot URL is invalid")
        self.snapshot_url = match.group(0)
        return self.snapshot_url

    def fetch_new_records(self, since: str | None) -> list[dict]:
        snapshot_url = self._latest_snapshot_url()
        workbook_bytes = self.workbook_bytes or self._request(snapshot_url)
        workbook = load_workbook(io.BytesIO(workbook_bytes), read_only=True, data_only=True)
        sheet = workbook["Incidents"]
        headers = [str(value or "").strip() for value in next(sheet.iter_rows(min_row=3, max_row=3, values_only=True))]
        rows = [dict(zip(headers, values)) for values in sheet.iter_rows(min_row=4, values_only=True)]
        rows = [row for row in rows if row.get("Incident ID") and row.get("title")]

        # Preserve a bounded historical batch, but do not cap newly seen IDs.
        newest = sorted(rows, key=lambda row: int(row["Incident ID"]), reverse=True)[:100]
        newly_seen = [row for row in rows if self.latest_seen_id is not None and int(row["Incident ID"]) > int(self.latest_seen_id)]
        def as_utc(value):
            try:
                parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
                return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
            except (TypeError, ValueError):
                return None
        checkpoint = as_utc(since) if since else None
        modified = [row for row in rows if checkpoint and (stamp := as_utc(row.get("Date Modified"))) and stamp > checkpoint]
        located = [row for row in rows if str(row.get("Country Code") or "").strip()]
        historical = []
        if self.history_cursor != 'complete' and newest:
            cursor = int(self.history_cursor) if self.history_cursor is not None else min(int(row['Incident ID']) for row in newest)
            eligible = [row for row in rows if int(row['Incident ID']) < cursor and not str(row.get('Country Code') or '').strip()]
            # Bound backfill to the current source batch while allowing an operator
            # to reduce or increase it without changing the publication limit.
            budget = configured_daily_limit('OOF_INCIDENT_HISTORICAL_BATCH_LIMIT', max(1, len(newest)))
            historical = sorted(eligible, key=lambda row: int(row['Incident ID']), reverse=True)[:budget]
            if historical:
                self.history_cursor = min(int(row['Incident ID']) for row in historical)
            elif not eligible:
                self.history_cursor = 'complete'
        selected = {int(row["Incident ID"]): row for row in newest + newly_seen + modified + located + historical}
        if rows:
            self.latest_seen_id = max(int(self.latest_seen_id or 0), max(int(row["Incident ID"]) for row in rows))
        return [{**row, "_snapshotUrl": snapshot_url} for row in selected.values()]

    def normalize(self, record: dict) -> dict:
        incident_number = int(record["Incident ID"])
        source_id = f"aiid:{incident_number}"
        incident_id = stable_incident_id(source_id)
        occurred = record.get("date")
        modified = record.get("Date Modified")
        occurred_at = occurred.date().isoformat() if hasattr(occurred, "date") else str(occurred or "")[:10] or None
        updated_at = modified.isoformat() + "Z" if hasattr(modified, "isoformat") else None
        country_code = _normalize_country_code(record.get("Country Code"))
        country_names = _country_names()
        source_url = AIID_INCIDENT_URL.format(incident_id=incident_number)
        snapshot_match = re.search(r"AIID_Excel_Export-(\d{4})(\d{2})(\d{2})", str(record.get("_snapshotUrl") or ""))
        snapshot_at = "-".join(snapshot_match.groups()) + "T00:00:00Z" if snapshot_match else None
        retrieved_at = now_iso()
        description = str(record.get("description") or "").strip()
        risk_domain = str(record.get("Risk Domain") or "").strip()
        harm_domain = str(record.get("Harm Domain") or "").strip()
        impact_types = [value for value in (risk_domain, harm_domain) if value and value.casefold() != "none"]
        normalized = {
            "id": incident_id,
            "slug": f"{incident_id.casefold()}-{slugify(str(record['title']))}",
            "title": str(record["title"]).strip(),
            "summary": description,
            "eventType": "Incident",
            "occurredAt": occurred_at,
            "reportedAt": updated_at,
            "country": country_names.get(country_code, country_code),
            "countryCode": country_code,
            "region": str(record.get("Location Region") or "").strip() or None,
            "coordinates": None,
            "organization": str(record.get("deployer") or "").strip() or None,
            "system": str(record.get("Implicated Systems") or record.get("AI System") or "").strip() or None,
            "technology": str(record.get("AI Technology") or "").strip() or None,
            "industry": str(record.get("Sector of Deployment") or "").strip() or None,
            "aiSystemType": str(record.get("AI Task") or "").strip() or None,
            "severity": "Unclassified",
            "impactTypes": impact_types,
            "affectedParties": [part.strip() for part in str(record.get("harmed") or "").split(",") if part.strip()],
            "evidenceConfidence": "Moderate Confidence",
            "verificationState": "Source Catalogued / OOF Not Assessed",
            "publicationStatus": "Monitored",
            "sources": [{
                "sourceId": source_id,
                "publisher": "AI Incident Database (Responsible AI Collaborative)",
                "publicationDate": None,
                "sourceType": "Official weekly data export",
                "url": source_url,
                "datasetUrl": record.get("_snapshotUrl"),
                "snapshotDate": snapshot_at,
                "retrievedAt": retrieved_at,
                "verificationStatus": "Source Catalogued / OOF Not Assessed",
            }],
            "architectureRelevance": {
                "status": "NOT_ASSESSED",
                "classification": "Not Assessed",
                "primaryArchitectureId": None,
                "secondaryArchitectureIds": [],
                "architectureIndexState": None,
                "classifiedAt": None,
                "confidence": None,
                "rationale": None,
            },
            "assessment": None,
            "createdAt": updated_at or retrieved_at,
            "updatedAt": updated_at or retrieved_at,
        }
        validate_incident(normalized)
        return normalized

    def metadata(self) -> dict:
        return {"name": self.name, "mode": "weekly-snapshot", "snapshotUrl": self.snapshot_url,
                "historyCursor": self.history_cursor, "latestSeenId": self.latest_seen_id}


class _OECDIncidentListParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items = []
        self.current = None
        self.heading = False
        self.title = False
        self.summary_depth = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get('class') or '').split()
        if tag == 'h3' and 'title' in classes:
            self.heading = True
        elif tag == 'a' and self.heading:
            href = attrs.get('href') or ''
            if re.fullmatch(r'/en/incidents/\d{4}-\d{2}-\d{2}-[a-zA-Z0-9-]+', href):
                if self.current and self.current['title'] and self.current['summary']:
                    self.items.append(self.current)
                self.current = {'path': href, 'title': '', 'summary': ''}
                self.title = True
        elif tag == 'div':
            if self.summary_depth:
                self.summary_depth += 1
            elif self.current and not self.current['summary'] and 'incident-summary' in classes:
                self.summary_depth = 1

    def handle_endtag(self, tag):
        if tag == 'h3':
            self.heading = False
        elif tag == 'a':
            self.title = False
        elif tag == 'div' and self.summary_depth:
            self.summary_depth -= 1

    def handle_data(self, data):
        if self.current and self.title:
            self.current['title'] += data
        elif self.current and self.summary_depth and '[AI generated]' not in data:
            self.current['summary'] += data

    def finish(self):
        if self.current and self.current['title'] and self.current['summary']:
            self.items.append(self.current)
            self.current = None
        return [{'path': item['path'], 'title': ' '.join(item['title'].split()),
                 'summary': ' '.join(item['summary'].split())} for item in self.items]


class OECDIncidentAdapter(SourceAdapter):
    """Discover OECD monitor entries for review without asserting unique incidents."""
    name = 'OECDIncidentAdapter'
    url = 'https://oecd.ai/en/incidents'

    def __init__(self, page=None):
        self.page = page
        self.latest = None

    def fetch_new_records(self, since):
        del since
        page = self.page if self.page is not None else AIIDWeeklyExcelAdapter._request(self.url).decode('utf-8')
        parser = _OECDIncidentListParser()
        parser.feed(page)
        items = parser.finish()
        if not items:
            raise ValueError('OECD monitor returned no recognizable incident entries')
        self.latest = items[0]['path']
        return items

    def normalize(self, record):
        source_id = 'oecd:' + record['path'].rsplit('/', 1)[-1]
        result = ManualOOFIncidentAdapter().normalize({
            'title': record['title'], 'summary': record['summary'],
            'occurredAt': None, 'publicationStatus': 'Pending Review',
            'verificationState': 'Pending Review', 'evidenceConfidence': 'Unverified',
            'source': {'sourceId': source_id, 'publisher': 'OECD AI Incidents Monitor',
                       'sourceType': 'OECD AI-generated summary',
                       'url': urljoin('https://oecd.ai', record['path']),
                       'verificationStatus': 'Pending Review'},
        })
        result['sourceReviewRequired'] = True
        return result

    def metadata(self):
        return {'name': self.name, 'mode': 'review-only-latest-page', 'latestItem': self.latest}


def _country_names() -> dict[str, str]:
    if not COUNTRY_GEOJSON.exists():
        return {}
    features = read_json(COUNTRY_GEOJSON, {"features": []}).get("features", [])
    result = {}
    for feature in features:
        properties = feature.get("properties") or {}
        primary_code = properties.get("ISO_A2") or properties.get("iso_a2")
        code = primary_code
        if code == "-99":
            code = properties.get("ISO_A2_EH") or properties.get("iso_a2_eh")
        name = properties.get("NAME_EN") or properties.get("NAME")
        if code and name and code != "-99":
            normalized_code = str(code).upper()
            if primary_code == "-99":
                result.setdefault(normalized_code, str(name))
            else:
                result[normalized_code] = str(name)
    return result


def _normalize_country_code(value) -> str | None:
    code = str(value or "").strip().upper()
    if not code:
        return None
    aliases = {
        "UNITED STATES": "US",
        "UNITED STATES OF AMERICA": "US",
        "UNITED KINGDOM": "GB",
    }
    return aliases.get(code, code if len(code) == 2 else None)


class IncidentRepository(ABC):
    @abstractmethod
    def list(self) -> list[dict]:
        raise NotImplementedError

    @abstractmethod
    def upsert_sources(self, records: Iterable[dict]) -> tuple[int, int]:
        raise NotImplementedError


class FileIncidentRepository(IncidentRepository):
    """Transitional adapter. Replace this class when a database is introduced."""

    def __init__(self, path: Path = STORE_PATH):
        self.path = path

    def list(self) -> list[dict]:
        return read_json(self.path, {"incidents": []})["incidents"]

    def upsert_sources(self, records: Iterable[dict]) -> tuple[int, int]:
        existing = self.list()
        by_id = {item["id"]: item for item in existing}
        by_dedup = {dedup_key(item): item["id"] for item in existing}
        created = updated = 0
        for record in records:
            validate_incident(record)
            duplicate_id = by_dedup.get(dedup_key(record))
            record_id = duplicate_id or record["id"]
            if record_id in by_id:
                current = by_id[record_id]
                known_sources = {item["sourceId"] for item in current["sources"]}
                incoming_sources = {item.get("sourceId") for item in record["sources"]}
                if duplicate_id is None and not (known_sources & incoming_sources):
                    raise ValueError(f"Incident identifier collision requires review: {record_id}")
                new_sources = [item for item in record["sources"] if item["sourceId"] not in known_sources]
                if new_sources:
                    current["sources"].extend(new_sources)
                    current["updatedAt"] = now_iso()
                    updated += 1
                elif record_id == record["id"]:
                    candidate = {**record, "createdAt": current.get("createdAt") or record["createdAt"]}
                    # A provider's refreshed record is not an instruction to
                    # remove evidence previously added from other sources.
                    candidate["sources"] = [*record["sources"], *(
                        source for source in current["sources"] if source.get("sourceId") not in incoming_sources
                    )]
                    candidate.pop("canonicalSlug", None)
                    if current.get("canonicalSlug") or current.get("title") != record.get("title"):
                        candidate["canonicalSlug"] = public_incident_slug(current)
                    if (current.get("architectureRelevance") or {}).get("status") != "NOT_ASSESSED":
                        candidate["architectureRelevance"] = current["architectureRelevance"]
                        candidate["assessment"] = current.get("assessment")
                        candidate["publicationStatus"] = current.get("publicationStatus", candidate["publicationStatus"])
                    if candidate != current:
                        by_id[record_id] = candidate
                        updated += 1
            else:
                by_id[record_id] = record
                by_dedup[dedup_key(record)] = record_id
                created += 1
        incidents = sorted(by_id.values(), key=lambda item: item.get("reportedAt") or item["createdAt"], reverse=True)
        write_atomic_json(self.path, {"schemaVersion": "1.0", "incidents": incidents})
        return created, updated


def architecture_ids() -> set[str]:
    registry = read_json(ARCHITECTURE_REGISTRY, {"architectures": []})
    return {item["id"] for item in registry["architectures"]}


@lru_cache(maxsize=1)
def canonical_architecture_registry() -> dict[str, dict]:
    """Return the public label and canonical page for approved architectures."""
    registry = read_json(ARCHITECTURE_REGISTRY, {"architectures": []})
    resolved = {}
    for item in registry.get("architectures", []):
        architecture_id = str(item.get("id") or "").casefold()
        if not architecture_id:
            continue
        page_url = ((item.get("primaryPage") or {}).get("url") or "").lstrip("/")
        resolved[architecture_id] = {
            "architectureId": architecture_id,
            "label": item.get("displayName") or item.get("acronymLabel") or item.get("name"),
            "canonicalUrl": urljoin("https://originopenfoundation.org/", quote(page_url, safe="/%()")) if page_url else None,
        }
    return resolved


def canonical_architecture_assignment(architecture: dict | None) -> dict | None:
    """Hydrate legacy architecture IDs with the current approved public identity."""
    if not architecture:
        return None
    assignment = dict(architecture)
    architecture_id = str(assignment.get("architectureId") or "").casefold()
    canonical = canonical_architecture_registry().get(architecture_id)
    if canonical:
        assignment["architectureId"] = architecture_id
        assignment["label"] = assignment.get("label") or canonical["label"]
        assignment["canonicalUrl"] = assignment.get("canonicalUrl") or canonical["canonicalUrl"]
    return assignment


def latest_automated_analyses() -> dict[str, dict]:
    payload = read_assessments(ANALYSIS_STORE_PATH, {"assessments": []})
    relevance = payload.get("relevanceByIncident") or {}
    latest = {}
    for assessment in payload.get("assessments", []):
        incident_id = assessment.get("incidentId")
        if relevance.get(incident_id, {}).get("status") in {"INACTIVE", "EXCLUDED"}:
            continue
        current = latest.get(incident_id)
        if incident_id and (current is None or assessment.get("analysisVersion", 0) > current.get("analysisVersion", 0)):
            latest[incident_id] = assessment
    return latest


def public_automated_analysis(analysis: dict | None, record: dict | None = None) -> dict | None:
    """Publish generated interpretation only when its production quality gate passes."""
    if not analysis:
        return None
    public = dict(analysis)
    if record is not None:
        public["scenarioReconstruction"] = scenario_reconstruction(record)
    snapshot = public.get("evidenceSnapshot") or {}
    sources = snapshot.get("sources") or []
    if any("independenceState" not in source for source in sources):
        # Older publisher groups were not evidence of source independence.
        def clarify_legacy_text(value):
            if isinstance(value, dict):
                return {key: clarify_legacy_text(item) for key, item in value.items()}
            if isinstance(value, list):
                return [clarify_legacy_text(item) for item in value]
            if isinstance(value, str):
                return value.replace("Only one independent source group is represented; corroboration is not established.",
                                     "Source independence and corroboration require review.")
            return value
        public = clarify_legacy_text(public)
        snapshot = public.get("evidenceSnapshot") or {}
        sources = snapshot.get("sources") or []
        snapshot = dict(snapshot)
        corrected_sources = []
        for source in sources:
            source = dict(source)
            if "independenceState" not in source:
                source.pop("independenceKey", None)
                source["independenceState"] = "Not established"
            corrected_sources.append(source)
        snapshot["sources"] = corrected_sources
        corroboration = dict(snapshot.get("corroboration") or {})
        corroboration["independentSourceCount"] = None
        corroboration["status"] = "Single-source" if len(sources) == 1 else "Independence unverified"
        corroboration["legacyLimitation"] = "Historical publisher grouping is not proof of source independence or corroboration."
        snapshot["corroboration"] = corroboration
        if snapshot.get("publicEvidenceStatus") in {"Independently Corroborated", "Officially Documented"}:
            snapshot["publicEvidenceStatus"] = "Source-Reported"
        public["evidenceSnapshot"] = snapshot
        dimensions = dict(public.get("confidenceDimensions") or {})
        source_confidence = dict(dimensions.get("sourceCorroboration") or {})
        source_confidence.update({"level": corroboration["status"], "score": None,
                                  "independentSourceCount": None,
                                  "disclosure": corroboration["legacyLimitation"]})
        dimensions["sourceCorroboration"] = source_confidence
        public["confidenceDimensions"] = dimensions
        evidence = dict(public.get("incidentEvidence") or {})
        if evidence:
            evidence["evidenceState"] = corroboration["status"]
            public["incidentEvidence"] = evidence
        public["evidenceGaps"] = [
            "Source independence and corroboration require review."
            if isinstance(gap, str) and "independent source group" in gap.casefold() else gap
            for gap in (public.get("evidenceGaps") or [])
        ]
    # Historical automated scores were heuristics, not calibrated confidence.
    # Correct the public view without altering the immutable stored assessment.
    if public.get("analysisType") == "Automated":
        if public.get("assessmentConfidence") in {"High", "Moderate"}:
            public["assessmentConfidence"] = "Limited"
        findings = []
        for finding in public.get("governanceFindings") or []:
            if isinstance(finding, dict):
                finding = dict(finding)
                if finding.get("confidenceState") in {"High", "Moderate"}:
                    finding["confidenceState"] = "Not independently verified"
                    finding["confidenceLimitation"] = "Automated matching does not provide calibrated confidence or establish the finding."
            findings.append(finding)
        if "governanceFindings" in public:
            public["governanceFindings"] = findings
        severity = dict(public.get("severityAssessment") or {})
        if severity:
            severity["confidence"] = None
            severity["confidenceLimitation"] = "No calibrated confidence estimate is available for this heuristic."
            if severity.get("rubricVersion") == "OOF-AII-SEV-1.0":
                severity["rationale"] = (
                    "Historical automated severity uses unverified keyword signals and has not been reassessed "
                    "under the current rubric. The classification and its underlying signals require review."
                )
            public["severityAssessment"] = severity
        dimensions = dict(public.get("confidenceDimensions") or {})
        methodology = dict(dimensions.get("methodologicalAssignment") or {})
        if methodology:
            methodology.update({"level": "Evidence Insufficient" if methodology.get("level") == "Evidence Insufficient" else "Not independently verified", "score": None,
                "disclosure": "Automated keyword and reference matches do not establish analytical correctness or calibrated confidence; authorized review is required."})
            dimensions["methodologicalAssignment"] = methodology
        source_confidence = dict(dimensions.get("sourceCorroboration") or {})
        if source_confidence:
            source_confidence["score"] = None
            dimensions["sourceCorroboration"] = source_confidence
        public["confidenceDimensions"] = dimensions
    outcomes = dict(public.get("qualityOutcomes") or {})
    if (record or {}).get("sourceClarification"):
        outcomes.update({"publicationEligibility": "PENDING", "preventionGuidanceEligibility": "WITHHELD"})
        public["qualityOutcomes"] = outcomes
        public["preventionGuidanceReviewReason"] = "The public source summary was clarified against a cited study; this historical analysis requires reassessment."
        public["severityAssessment"] = {"level": "Unclassified", "rationale": "The historical severity has not been reassessed against the clarified source summary."}
        public["primaryGovernanceProblem"] = "The historical analysis requires reassessment against the clarified source summary."
        public["systemFailureClassification"] = {}
        public["methodologicalReasoningChain"] = {}
        public["layerAnalysis"] = {}
        public["governanceFailurePattern"] = {}
        public["governanceRelationship"] = "The historical analysis requires reassessment against the clarified source summary."
        public["confidenceDimensions"] = {}
        public["assessmentConfidence"] = "Not reassessed"
        incident_evidence = dict(public.get("incidentEvidence") or {})
        incident_evidence["reportedClaims"] = [record["summary"]]
        incident_evidence["materialUnknowns"] = [*(incident_evidence.get("materialUnknowns") or []), "Historical analysis has not been reassessed against the clarified source summary."]
        public["incidentEvidence"] = incident_evidence
    eligible = outcomes.get("publicationEligibility") == "PUBLISHABLE"
    public["analysisStatus"] = "AUTOMATED_ANALYSIS_AVAILABLE" if eligible else "GOVERNANCE_ANALYSIS_PENDING"
    public["reviewStatus"] = (public.get("humanReview") or {}).get("status") or "Not performed"
    public["evidenceStatus"] = (public.get("evidenceSnapshot") or {}).get("publicEvidenceStatus") or "Evidence Insufficient"
    architecture_analysis = dict(public.get("architectureAnalysis") or {})
    architecture_analysis["primaryArchitecture"] = canonical_architecture_assignment(
        architecture_analysis.get("primaryArchitecture")
    )
    contributing = [
        canonical_architecture_assignment(item)
        for item in architecture_analysis.get("contributingArchitectures") or []
    ]
    architecture_analysis["contributingArchitectures"] = [item for item in contributing if item]
    if public.get("analysisType") == "Automated":
        for assignment in [architecture_analysis.get("primaryArchitecture"), *architecture_analysis["contributingArchitectures"]]:
            if assignment:
                assignment["confidence"] = None
                assignment["confidenceLimitation"] = "Automated descriptor matching has no calibrated confidence estimate."
                assignment["reasonForRelevance"] = (
                    "Automated text matching identified this architecture as a candidate. "
                    "Applicability requires independent methodological review."
                )
                assignment["whyItMattersHere"] = (
                    "This candidate may be relevant to the reported circumstances; "
                    "text matches do not establish applicability or a governance failure."
                )
    public["architectureAnalysis"] = architecture_analysis
    if not eligible:
        public["incidentGovernanceInsight"] = "Governance Analysis Pending"
        public["governanceQuestions"] = []
        public["governanceFindings"] = []
        public["architectureAnalysis"] = {"status": "INSUFFICIENT_EVIDENCE", "primaryArchitecture": None, "contributingArchitectures": []}
    # Publish only an explicit evidence-limited guidance boundary when the
    # assessment passes the structural gate. Case-specific engineering remains
    # unavailable until authorized evidence supports it.
    if outcomes.get("preventionGuidanceEligibility") == "WITHHELD":
        public["preventionGuidance"] = {}
    elif public.get("preventionGuidance"):
        guidance = dict(public["preventionGuidance"])
        verification = dict(guidance.get("howCanProtectionBeVerified") or {})
        control = (guidance.get("whatShouldBeImplemented") or {}).get("controlObjective")
        source_text = " ".join(str((record or {}).get(key) or "") for key in (
            "title", "summary", "system", "technology", "aiSystemType", "impactTypes",
        ))
        if (record and str(control or "").startswith("Conditionally enforce scoped, current authorization")
                and re.search(r"\b(?:copyright|copyrighted|licensing|licence|license)\b", source_text, re.I)):
            candidates = system_failure_classification(record).get("candidateFailureMechanisms") or []
            technically_supported = any(item.get("label") == "Unauthorized action"
                                        and item.get("technicalContextIndicated") is True for item in candidates)
            if not technically_supported:
                public["preventionGuidance"] = {}
                public["preventionGuidanceReviewReason"] = (
                    "Guidance is withheld for review: copyright or licensing claims alone do not establish an unauthorized technical action."
                )
                public["qualityOutcomes"] = {**outcomes, "preventionGuidanceEligibility": "WITHHELD"}
                public["practicalChecklist"] = []
                return public
        if control and verification.get("testObjective") == control:
            action = verification.get("testAction")
            verification["testObjective"] = action if action and action != control else "Verification procedure not established."
        guidance["howCanProtectionBeVerified"] = verification
        public["preventionGuidance"] = guidance
    public["practicalChecklist"] = []
    return public


def public_records(records: list[dict]) -> list[dict]:
    allowed = architecture_ids()
    analyses = latest_automated_analyses()
    clarifications = {entry.get("incidentId"): entry for entry in read_json(SOURCE_CLARIFICATIONS_PATH, {}).get("clarifications", [])}
    result = []
    for record in records:
        if record["publicationStatus"] not in {"Monitored", "Published"}:
            continue
        architecture = record.get("architectureRelevance") or {}
        primary = architecture.get("primaryArchitectureId")
        if primary and primary not in allowed:
            architecture = dict(architecture)
            architecture.update({
                "status": "ARCHITECTURE_REVIEW_REQUIRED",
                "primaryArchitectureId": None,
                "classification": "Automated",
                "rationale": "The referenced architecture is not present in the current approved Architecture Index.",
            })
            record = dict(record)
            record["architectureRelevance"] = architecture
        record = dict(record)
        clarification = clarifications.get(record["id"])
        source_ids = {source.get("sourceId") for source in record.get("sources") or []}
        summary_hash = hashlib.sha256(str(record.get("summary") or "").encode("utf-8")).hexdigest()
        if clarification and clarification.get("catalogueSourceId") in source_ids and clarification.get("originalSummarySha256") == summary_hash:
            record["sourceClarification"] = {"originalSummary": record.get("summary"), "explanation": clarification["explanation"],
                                             "referenceUrl": clarification["reference"]["url"], "status": "ANALYSIS_REASSESSMENT_REQUIRED"}
            record["summary"] = clarification["replacementSummary"]
            record["sources"] = [*(record.get("sources") or []), clarification["reference"]]
            if record.get("architectureRelevance"):
                record["architectureRelevance"] = {**record["architectureRelevance"], "status": "ARCHITECTURE_REVIEW_REQUIRED",
                    "primaryArchitectureId": None, "secondaryArchitectureIds": [],
                    "rationale": "The historical assignment requires reassessment against the clarified source summary."}
        if (record.get("architectureRelevance") or {}).get("classification") == "Automated":
            record["architectureRelevance"] = {**record["architectureRelevance"], "confidence": None,
                "confidenceLimitation": "Automated descriptor matching has no calibrated confidence estimate."}
        record["sources"] = [public_source(source) for source in record.get("sources") or []]
        if record["id"] in analyses:
            record["automatedAnalysis"] = public_automated_analysis(analyses[record["id"]], record)
        result.append(record)
    return result


def _public_severity(record: dict) -> str:
    return (record.get("automatedAnalysis") or {}).get("severityAssessment", {}).get("level") or record.get("severity") or "Unclassified"


def _public_architectures(record: dict) -> list[dict]:
    analysis = (record.get("automatedAnalysis") or {}).get("architectureAnalysis") or {}
    primary = analysis.get("primaryArchitecture")
    if primary:
        return [canonical_architecture_assignment(primary)] + [
            canonical_architecture_assignment(item)
            for item in analysis.get("contributingArchitectures", [])
        ]
    return []


def _incident_date(record: dict) -> str:
    return str(record.get("occurredAt") or record.get("reportedAt") or record.get("createdAt") or "")


def public_incident_slug(record: dict) -> str:
    """Return a readable canonical slug that remains safe on Windows checkouts."""
    stored = record.get("canonicalSlug")
    if stored:
        prefix = slugify(str(record.get("id") or "")) + "-"
        if not isinstance(stored, str) or len(stored) > 88 or not stored.startswith(prefix) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", stored):
            raise ValueError("Invalid stored canonical incident slug")
        return stored
    return slugify(f"{record.get('id', '')}-{record.get('title', '')}")[:88].rstrip("-")


def _architecture_projection(architecture: dict | None) -> dict | None:
    architecture = canonical_architecture_assignment(architecture)
    if not architecture:
        return None
    return {
        "architectureId": architecture.get("architectureId"),
        "label": architecture.get("label") or architecture.get("architectureIndexState"),
        "canonicalUrl": architecture.get("canonicalUrl"),
        "role": architecture.get("role"),
        "methodologyDepth": architecture.get("methodologyDepth"),
    }


def _normalized_public_field(record: dict, field: str, fallback=None):
    analysis = record.get("automatedAnalysis") or {}
    normalized = (analysis.get("sourceNormalization") or {}).get("normalizedFields") or {}
    return normalized.get(field) if field in normalized else record.get(field, fallback)


def _preview_text(value: str | None, limit: int = 210) -> str | None:
    value = " ".join(str(value or "").split())
    if not value:
        return None
    return value if len(value) <= limit else f"{value[:limit - 3].rstrip()}..."


def _list_projection(record: dict) -> dict:
    analysis = record.get("automatedAnalysis") or {}
    architecture_analysis = analysis.get("architectureAnalysis") or {}
    architectures = _public_architectures(record)
    primary = architecture_analysis.get("primaryArchitecture")
    if not primary and architectures:
        primary = architectures[0]
    source = (record.get("sources") or [{}])[0]
    corroboration = (analysis.get("evidenceSnapshot") or {}).get("corroboration") or {}
    evidence_status = (analysis.get("evidenceSnapshot") or {}).get("publicEvidenceStatus") or "Evidence Insufficient"
    prevention = analysis.get("preventionGuidance") or {}
    failure = analysis.get("systemFailureClassification") or {}
    report = analysis.get("oofIncidentReport") or {}
    public_slug = public_incident_slug(record)
    categories = operational_category_candidates(record)
    return {
        "id": record["id"],
        "slug": public_slug,
        "title": record["title"],
        "summary": record.get("summary"),
        "oofReport": report.get("report"),
        "eventType": record.get("eventType"),
        "occurredAt": record.get("occurredAt"),
        "reportedAt": record.get("reportedAt"),
        "country": record.get("country") or "Location not specified",
        "countryCode": record.get("countryCode"),
        "industry": _normalized_public_field(record, "industry") or "Industry not specified",
        "operationalCategories": categories,
        "system": _normalized_public_field(record, "system"),
        "severity": _public_severity(record),
        "source": {
            "publisher": source.get("publisher"),
            "url": source.get("url"),
            "publicationDate": source_publication_date(source),
        },
        "sourcePublishers": sorted({str(item.get("publisher")).strip() for item in (record.get("sources") or [])
                                    if item.get("publisher") and str(item.get("publisher")).strip()}),
        "primaryArchitecture": _architecture_projection(primary),
        "contributingArchitectures": [
            value for value in (_architecture_projection(item) for item in architecture_analysis.get("contributingArchitectures", [])) if value
        ],
        "architectureCount": len(architectures),
        "assessment": {
            "available": analysis.get("analysisStatus") == "AUTOMATED_ANALYSIS_AVAILABLE",
            "label": analysis.get("assessmentLabel"),
            "confidence": analysis.get("assessmentConfidence"),
            "analysisVersion": analysis.get("analysisVersion"),
            "analysisStatus": analysis.get("analysisStatus") or "GOVERNANCE_ANALYSIS_PENDING",
            "reviewStatus": analysis.get("reviewStatus") or "Not performed",
            "coverage": (analysis.get("coverageAssessment") or {}).get("status") or architecture_analysis.get("status"),
            "corroboration": corroboration.get("status") or "Insufficient evidence",
            "evidenceStatus": evidence_status,
            "publicationEligibility": (analysis.get("qualityOutcomes") or {}).get("publicationEligibility") or "PENDING",
            "oofApproved": analysis.get("oofApproved") is True,
        },
        "governanceFocus": (primary or {}).get("governanceFocus"),
        "governanceInsight": analysis.get("incidentGovernanceInsight"),
        "systemFailure": {
            "component": (failure.get("components") or [{}])[0].get("label"),
            "components": [item.get("label") for item in failure.get("components", []) if item.get("label")],
            "domains": failure.get("systemDomains") or [],
            "candidateMechanisms": [item.get("label") for item in failure.get("candidateFailureMechanisms", []) if item.get("label")],
            "mechanismStatus": failure.get("technicalMechanismStatus") or "NOT_ESTABLISHED",
        },
        "preventionPreview": {
            "conditionalIdeaAvailable": bool(prevention.get("supportingEvidence")),
            "applicability": _preview_text((prevention.get("couldThisHappenToYourSystem") or {}).get("applicability")),
            "control": _preview_text((prevention.get("whatShouldBeImplemented") or {}).get("controlObjective")),
            "verification": _preview_text((prevention.get("howCanProtectionBeVerified") or {}).get("testObjective")),
            "limitation": _preview_text(prevention.get("evidenceLimitation") or analysis.get("preventionGuidanceReviewReason")),
        },
        "preventionFocus": prevention.get("recommendedPreventiveControl"),
        "searchText": " ".join(str(value or "") for value in (
            record.get("id"), record.get("title"), record.get("summary"), record.get("country"),
            _normalized_public_field(record, "system"), (primary or {}).get("label"),
            *(item.get("label") for item in architecture_analysis.get("contributingArchitectures", [])),
            *(category['label'] for category in categories),
            *(subcategory['label'] for category in categories for subcategory in category['subcategories']),
        )).casefold(),
        "detailUrl": f"/ai-incidents/incidents/{public_slug}/",
        "verifyUrl": f"/ai-incidents/verify/?incident={public_slug}",
    }


def _search_projection(projection: dict) -> dict:
    """Keep only the card and filtering fields needed for in-browser search."""
    result = {
        key: projection.get(key)
        for key in (
            "id", "slug", "title", "eventType", "occurredAt", "reportedAt", "country",
            "countryCode", "industry", "operationalCategories", "system", "severity", "source", "sourcePublishers", "primaryArchitecture",
            "contributingArchitectures", "architectureCount", "assessment", "governanceFocus",
            "governanceInsight", "systemFailure", "preventionPreview", "preventionFocus", "searchText", "detailUrl", "verifyUrl",
        )
    }
    result['summary'] = _preview_text(projection.get('summary'), limit=240)
    return result


def _source_snapshot_freshness(snapshot_url: str | None, generated: str) -> dict:
    """Expose a bounded freshness state even when an adapter provides only a dated snapshot URL."""
    snapshot_date = None
    match = re.search(r"(20\d{2})(\d{2})(\d{2})", snapshot_url or "")
    if match:
        try:
            snapshot_date = datetime.strptime("".join(match.groups()), "%Y%m%d").replace(tzinfo=timezone.utc)
        except ValueError:
            snapshot_date = None
    generated_at = datetime.fromisoformat(generated.replace("Z", "+00:00"))
    age_hours = int((generated_at - snapshot_date).total_seconds() // 3600) if snapshot_date else None
    return {
        "sloHours": SOURCE_FRESHNESS_SLO_HOURS,
        "expectedCadence": "weekly",
        "snapshotDate": snapshot_date.isoformat().replace("+00:00", "Z") if snapshot_date else None,
        "snapshotAgeHours": age_hours,
        "status": "STALE" if age_hours is not None and age_hours > SOURCE_FRESHNESS_SLO_HOURS else "CURRENT" if age_hours is not None else "UNKNOWN",
    }


def build_candidate_patterns(projections: list[dict], generated: str, previous: dict | None = None) -> dict:
    """Group supported signals as review leads, never as established root causes."""
    grouped = defaultdict(dict)
    for item in projections:
        assessment = item.get('assessment') or {}
        if assessment.get('evidenceStatus') == 'Contradicted / Disputed':
            continue
        failure = item.get('systemFailure') or {}
        for domain in failure.get('domains') or []:
            for component in failure.get('components') or []:
                for mechanism in failure.get('candidateMechanisms') or []:
                    grouped[(domain, component, mechanism)][item['id']] = item
    old = {item['patternId']: item for item in (previous or {}).get('patterns', [])}
    patterns = []
    for criteria, members in sorted(grouped.items()):
        if len(members) < 2:
            continue
        canonical = json.dumps(criteria, ensure_ascii=False, separators=(',', ':'))
        pattern_id = 'OOF-AII-PAT-' + hashlib.sha256(canonical.encode('utf-8')).hexdigest()[:16]
        ids = sorted(members)
        existing = old.get(pattern_id) or {}
        history = list(existing.get('history') or [])
        if existing and existing.get('supportingIncidentIds') != ids:
            history.append({'version': existing.get('version', 1), 'supportingIncidentIds': existing.get('supportingIncidentIds', []), 'recordedAt': existing.get('updatedAt')})
        changed = not existing or existing.get('supportingIncidentIds') != ids
        architectures = sorted({a.get('architectureId') for record in members.values() for a in [record.get('primaryArchitecture'), *(record.get('contributingArchitectures') or [])] if a and a.get('architectureId')})
        patterns.append({
            'patternId': pattern_id, 'version': (existing.get('version', 0) + 1) if changed else existing['version'],
            'updatedAt': generated if changed else existing.get('updatedAt'), 'status': 'CANDIDATE',
            'criteria': {'systemDomain': criteria[0], 'component': criteria[1], 'candidateMechanism': criteria[2]},
            'supportingIncidentIds': ids, 'contradictoryIncidentIds': None,
            'confidenceRationale': 'Shared source-language signals only; technical causes, contradictions, and recurrence are not established.',
            'relevantArchitectureIds': architectures, 'history': history,
        })
    active_ids = {item['patternId'] for item in patterns}
    for pattern_id, item in old.items():
        if pattern_id in active_ids:
            continue
        if item.get('status') == 'INSUFFICIENT_EVIDENCE':
            patterns.append(item)
            continue
        history = list(item.get('history') or [])
        history.append({'version': item.get('version', 1), 'supportingIncidentIds': item.get('supportingIncidentIds', []), 'recordedAt': item.get('updatedAt')})
        patterns.append({**item, 'version': item.get('version', 1) + 1, 'updatedAt': generated,
                         'status': 'INSUFFICIENT_EVIDENCE', 'supportingIncidentIds': [], 'history': history})
    patterns.sort(key=lambda item: item['patternId'])
    return {'generatedAt': generated, 'classificationVersion': 'OOF-AII-PAT-1.0', 'patterns': patterns,
            'limitation': 'Candidate contexts for review only; counts are not failure rates or proof of a shared cause.'}


def _aggregate_public_records(records: list[dict], generated: str) -> dict:
    architecture_counts = defaultdict(lambda: {"primary": 0, "contributing": 0, "methodologyReferences": 0, "label": None, "canonicalUrl": None})
    industry_counts = Counter()
    country_counts = defaultdict(lambda: {"country": None, "count": 0, "critical": 0})
    trend_counts = defaultdict(lambda: {"total": 0, "critical": 0, "high": 0, "moderate": 0, "low": 0})
    evidence_counts = Counter()
    assigned = 0
    for record in records:
        analysis = record.get("automatedAnalysis") or {}
        architecture_analysis = analysis.get("architectureAnalysis") or {}
        primary = architecture_analysis.get("primaryArchitecture")
        contributing = architecture_analysis.get("contributingArchitectures") or []
        for role, values in (("primary", [primary] if primary else []), ("contributing", contributing)):
            for architecture in values:
                architecture_id = architecture.get("architectureId")
                if not architecture_id:
                    continue
                entry = architecture_counts[architecture_id]
                entry[role] += 1
                entry["label"] = architecture.get("label") or architecture_id.upper()
                entry["canonicalUrl"] = architecture.get("canonicalUrl")
                entry["methodologyReferences"] += len(architecture.get("relevantStandardsModules") or [])
        industry_counts[_normalized_public_field(record, "industry") or "Industry not specified"] += 1
        country_code = record.get("countryCode")
        if country_code:
            assigned += 1
            country_counts[country_code]["country"] = record.get("country") or country_code
            country_counts[country_code]["count"] += 1
            if _public_severity(record) == "Critical":
                country_counts[country_code]["critical"] += 1
        date = str(record.get("occurredAt") or "")
        period = date[:7] if len(date) >= 7 else "Date not specified"
        severity = _public_severity(record).casefold()
        trend_counts[period]["total"] += 1
        if severity in trend_counts[period]:
            trend_counts[period][severity] += 1
        evidence = analysis.get("evidenceSnapshot") or {}
        evidence_counts[evidence.get("publicEvidenceStatus") or "Evidence Insufficient"] += 1
    return {
        "generatedAt": generated,
        "scopeNotice": "Counts describe the current public dataset, not global AI incident prevalence or architecture quality.",
        "geography": {
            "total": len(records),
            "geographicallyAssigned": assigned,
            "locationNotSpecified": len(records) - assigned,
            "countries": [
                {"countryCode": code, **values}
                for code, values in sorted(country_counts.items(), key=lambda item: (-item[1]["count"], item[1]["country"] or item[0]))
            ],
        },
        "architectures": [
            {"architectureId": architecture_id, **values}
            for architecture_id, values in sorted(architecture_counts.items(), key=lambda item: (-(item[1]["primary"] + item[1]["contributing"]), item[0]))
        ],
        "industries": [{"industry": name, "count": count} for name, count in industry_counts.most_common()],
        "trends": [{"period": period, **values} for period, values in sorted(trend_counts.items())],
        "evidence": [{"status": status, "count": count} for status, count in evidence_counts.most_common()],
    }


def validate_public_export() -> dict:
    summary = read_json(PUBLIC_ROOT / "summary.json", {})
    index = read_json(PUBLIC_ROOT / "incident-index.json", {"items": []})
    search = read_json(PUBLIC_ROOT / "incident-search.json", {"items": []})
    items = index.get("items") or []
    errors = []
    ids = [item.get("id") for item in items]
    slugs = [item.get("slug") for item in items]
    if summary.get("totalIncidents") != len(items):
        errors.append("summary total does not match the public incident index")
    if summary.get("totalIncidents") != len(search.get("items") or []):
        errors.append("summary total does not match the public incident search projection")
    if len(ids) != len(set(ids)):
        errors.append("duplicate incident IDs found in the public incident index")
    if len(slugs) != len(set(slugs)):
        errors.append("duplicate incident slugs found in the public incident index")
    for item in items:
        missing = [key for key in ("id", "slug", "title", "detailUrl") if not item.get(key)]
        if missing:
            errors.append(f"{item.get('id') or 'unknown incident'} missing {', '.join(missing)}")
        source_url = (item.get("source") or {}).get("url")
        if not source_url:
            errors.append(f"{item.get('id')} is missing a public source reference")
        elif not re.match(r"^https?://", source_url):
            errors.append(f"{item.get('id')} has a malformed source URL")
        primary = item.get("primaryArchitecture") or {}
        if primary.get("architectureId"):
            missing_primary_identity = [key for key in ("label", "canonicalUrl") if not primary.get(key)]
            if missing_primary_identity:
                errors.append(
                    f"{item.get('id')} primary architecture {primary.get('architectureId')} is missing "
                    + ", ".join(missing_primary_identity)
                )
        detail_path = PUBLIC_ROOT / "incident-details" / f"{item.get('slug')}.json"
        if not detail_path.exists():
            errors.append(f"{item.get('id')} is missing its public detail projection")
        else:
            detail = read_json(detail_path, {})
            if detail.get("id") != item.get("id"):
                errors.append(f"{item.get('id')} does not match its public detail projection")
    if errors:
        raise ValueError("Public incident export validation failed:\n- " + "\n- ".join(errors[:50]))
    return {"incidents": len(items), "errors": 0}


def export_public(records: list[dict]) -> None:
    records = sorted(public_records(records), key=lambda item: (_incident_date(item), item.get("id") or ""), reverse=True)
    generated = now_iso()
    sync_state = read_json(SYNC_STATE_PATH, {"sources": {}, "lastDailySummary": {}})
    latest_run = sync_state.get("lastDailySummary") or {}
    successful_checks = [
        source.get("lastSuccessfulSync")
        for source in (sync_state.get("sources") or {}).values()
        if source.get("lastSuccessfulSync")
    ]
    source_publishers = {
        source.get("publisher")
        for record in records for source in (record.get("sources") or []) if source.get("publisher")
    }
    countries = defaultdict(lambda: {"incidentCount": 0, "criticalIncidents": 0, "coverage": Counter()})
    architectures = set()
    for record in records:
        country_code = record.get("countryCode")
        if country_code:
            countries[country_code]["incidentCount"] += 1
            if _public_severity(record) == "Critical":
                countries[country_code]["criticalIncidents"] += 1
            analysis_status = (record.get("automatedAnalysis") or {}).get("architectureAnalysis", {}).get("status")
            countries[country_code]["coverage"][analysis_status or record.get("architectureRelevance", {}).get("status", "NOT_ASSESSED")] += 1
        for architecture in _public_architectures(record):
            if architecture.get("architectureId"):
                architectures.add(architecture["architectureId"])
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    coverage = Counter(item.get("architectureRelevance", {}).get("status", "NOT_ASSESSED") for item in records)
    analysis_available = sum(
        1 for item in records
        if (item.get("automatedAnalysis") or {}).get("analysisStatus") == "AUTOMATED_ANALYSIS_AVAILABLE"
    )
    summary = {
        "generatedAt": generated,
        "datasetScope": "Public source facts with separate, versioned Automated OOF® Analysis. Automated analysis is not an OOF® Approved Assessment.",
        "totalIncidents": len(records),
        "incidentsThisMonth": sum(1 for item in records if str(item.get("reportedAt") or "").startswith(month)),
        "criticalIncidents": sum(1 for item in records if _public_severity(item) == "Critical"),
        "countriesAffected": len(countries),
        "architecturesExposed": len(architectures),
        "potentialGovernanceGaps": sum(1 for item in records if (item.get("automatedAnalysis") or {}).get("coverageAssessment", {}).get("status") == "POTENTIAL_GOVERNANCE_GAP"),
        "crossArchitectureIncidents": sum(1 for item in records if len(_public_architectures(item)) > 1),
        "stressTestsCompleted": sum(1 for item in records if (item.get("automatedAnalysis") or {}).get("oofApproved") is True),
        "automatedAnalyses": analysis_available,
        "automatedAssessmentsAvailable": analysis_available,
        "sourceTransparency": {
            "publisherCount": len(source_publishers),
            "publishers": sorted(source_publishers),
            "disclosure": "Current records are attributed to their listed source publisher. Independent corroboration and authorized human review remain separate record-level statuses.",
        },
        "operationalStatus": {
            "lastSuccessfulSourceCheck": max(successful_checks) if successful_checks else None,
            "lastSuccessfulIncidentUpdate": latest_run.get("createdAt"),
            "latestPublicExport": generated,
        },
        "coverage": {
            "identified": coverage["ARCHITECTURE_IDENTIFIED"],
            "reviewRequired": coverage["ARCHITECTURE_REVIEW_REQUIRED"],
            "notIdentified": coverage["NO_ARCHITECTURE_IDENTIFIED"],
            "notAssessed": coverage["NOT_ASSESSED"],
        },
    }
    map_data = {
        "generatedAt": generated,
        "countries": [
            {
                "countryCode": code,
                "country": _country_names().get(code, code),
                "incidentCount": data["incidentCount"],
                "criticalIncidents": data["criticalIncidents"],
                "coverage": dict(data["coverage"]),
            }
            for code, data in sorted(countries.items())
        ],
        "incidents": [
            {
                "id": item["id"], "slug": item["slug"], "title": item["title"],
                "countryCode": item.get("countryCode"), "coordinates": item.get("coordinates"),
                "severity": _public_severity(item), "eventType": item.get("eventType"),
                "architectureRelevance": item.get("architectureRelevance"),
                "automatedAnalysis": item.get("automatedAnalysis"),
            }
            for item in records if item.get("coordinates")
        ],
    }
    write_json(PUBLIC_ROOT / "summary.json", summary)
    write_json(PUBLIC_ROOT / "map.json", map_data)
    projections = [_list_projection(record) for record in records]
    pattern_path = PUBLIC_ROOT / 'patterns.json'
    write_json(pattern_path, build_candidate_patterns(projections, generated, read_json(pattern_path, {})))
    write_json(PUBLIC_ROOT / "incident-index.json", {"generatedAt": generated, "total": len(records), "items": projections})
    write_compact_json(PUBLIC_ROOT / "incident-search.json", {"generatedAt": generated, "total": len(records), "items": [_search_projection(item) for item in projections]})
    write_json(PUBLIC_ROOT / "aggregations.json", _aggregate_public_records(records, generated))
    detail_root = PUBLIC_ROOT / "incident-details"
    detail_root.mkdir(parents=True, exist_ok=True)
    expected_details = set()
    for record in records:
        detail_name = f"{public_incident_slug(record)}.json"
        expected_details.add(detail_name)
        write_json(detail_root / detail_name, record)
    for stale in detail_root.glob("*.json"):
        if stale.name not in expected_details:
            stale.unlink()
    page_size = 25
    pages = max(1, (len(records) + page_size - 1) // page_size)
    for page in range(1, pages + 1):
        start = (page - 1) * page_size
        write_json(PUBLIC_ROOT / f"incidents-page-{page}.json", {
            "page": page, "pageSize": page_size, "total": len(records), "items": projections[start:start + page_size]
        })
    for stale in PUBLIC_ROOT.glob("incidents-page-*.json"):
        match = re.search(r"incidents-page-(\d+)\.json$", stale.name)
        if match and int(match.group(1)) > pages:
            stale.unlink()
    validate_public_export()


def require_source_review(record, existing_by_id):
    """Keep new, unverified reports out of the public incident store."""
    prior = existing_by_id.get(record["id"])
    if prior and {s.get("sourceId") for s in prior["sources"]} & {
            s.get("sourceId") for s in record["sources"] if s.get("sourceId")}:
        return record
    if (record.get("evidenceConfidence") == "Verified"
            and record.get("publicationStatus") in {"Published", "Monitored"}
            and not record.get("sourceReviewRequired")
            and not potential_existing_duplicates(record, existing_by_id.values())):
        return record
    return {**record, "sourceReviewRequired": True, "publicationStatus": "Pending Review"}


def prepare_source_record(record, existing_by_id):
    item = require_source_review(record, existing_by_id)
    prior = existing_by_id.get(item['id'])
    if prior and source_record_fingerprint(prior) == source_record_fingerprint(item):
        # Derived enrichment must not turn an unchanged source into an update.
        return item
    if prior and record.get('publicationStatus') == 'Pending Review':
        # Do not replace a published account with materially changed, unreviewed data.
        return {**item, 'sourceReviewRequired': True, 'publicationStatus': 'Pending Review'}
    return item if item.get('sourceReviewRequired') else enrich_incident(item)


def check_publication_queue(existing, path=CANDIDATE_QUEUE_PATH):
    payload = read_json(path, {"candidates": []})
    decisions = {event["sourceId"]: event for event in payload.get("sourceReviewHistory", [])}
    seen = list(existing)
    held = 0
    for item in payload["candidates"]:
        if item.get("candidateKind") != "new":
            continue
        record = item["record"]
        source_id = record["sources"][0]["sourceId"]
        decision = decisions.get(source_id, {})
        reviewed = (decision.get("decision") == "accept"
                    and decision.get("incidentId") == record["id"]
                    and decision.get("candidateFingerprint") == source_record_fingerprint(record)
                    and decision.get("reviewer") and decision.get("reason"))
        confirmed = set((decision.get("identityReview") or {}).get("possibleDuplicateIncidentIds", [])) if reviewed else set()
        duplicates = potential_existing_duplicates(record, seen) - confirmed
        if (record.get("sourceReviewRequired") or duplicates
                or any(r["id"] == record["id"] for r in seen)
                or not (reviewed or (not decision and record.get("evidenceConfidence") == "Verified"))):
            item["candidateKind"] = "source-review"
            record.update(sourceReviewRequired=True, publicationStatus="Pending Review")
            item["possibleDuplicateIncidentIds"] = sorted(duplicates)
            held += 1
        else:
            seen.append(record)
    if held:
        write_atomic_json(path, payload)


def source_queue_metrics(retrieved: int, rejected: int, queue_result: dict) -> dict:
    normalized = retrieved - rejected
    added = queue_result['added']
    refreshed = queue_result['refreshed']
    unchanged_or_held = normalized - added - refreshed
    if min(retrieved, rejected, normalized, added, refreshed, unchanged_or_held) < 0:
        raise ValueError('Inconsistent source queue counts')
    return {
        'recordsRetrieved': retrieved,
        'recordsNormalized': normalized,
        'recordsRejected': rejected,
        'recordsQueued': added,
        'recordsRefreshed': refreshed,
        'recordsNotNewOrRefreshed': unchanged_or_held,
        # Unchanged records, prior rejections, and possible matches are not
        # independently verified duplicate incidents.
        'duplicatesDetected': None,
        'duplicatesStatus': 'NOT_MEASURED',
    }


def sync() -> dict:
    repository = FileIncidentRepository()
    state = read_json(SYNC_STATE_PATH, {"sources": {}, "lastDailySummary": None})
    baseline_count = len(repository.list())
    existing_by_id = {r["id"]: r for r in repository.list()}
    adapters = [ManualOOFIncidentAdapter(), AIIDWeeklyExcelAdapter(), OECDIncidentAdapter(), DiddledByAIAdapter()]
    totals = {
        "recordsRetrieved": 0, "recordsQueued": 0, "newCandidates": 0, "changedCandidates": 0,
        "recordsProcessed": 0, "processedNew": 0, "processedSourceChanges": 0,
        "recordsCreated": 0, "recordsUpdated": 0, "duplicatesDetected": None,
        "duplicatesStatus": "NOT_MEASURED", "recordsNormalized": 0, "recordsRejected": 0,
        "recordsRefreshed": 0, "recordsNotNewOrRefreshed": 0,
        "queueRemaining": 0, "queueRemainingNew": 0, "queueRemainingSourceChanges": 0,
        "queueRemainingSourceReview": 0, "sourceErrors": [], "sourceWarnings": [], "baselineIncidentCount": baseline_count,
    }
    for adapter in adapters:
        attempted = now_iso()
        source_state = state["sources"].get(adapter.name, {})
        try:
            if isinstance(adapter, AIIDWeeklyExcelAdapter):
                adapter.history_cursor = source_state.get("historyCursor")
                known_ids = [int(source_id[5:]) for record in repository.list()
                             for source in record.get("sources") or []
                             if (source_id := str(source.get("sourceId") or "")).startswith("aiid:") and source_id[5:].isdigit()]
                adapter.latest_seen_id = source_state.get("latestSeenId", max(known_ids) if known_ids else None)
                prior_latest_seen_id = adapter.latest_seen_id
            raw = adapter.fetch_new_records(source_state.get("lastSuccessfulSync"))
            normalized = []
            rejected = 0
            for source_record in raw:
                try:
                    normalized.append(prepare_source_record(adapter.normalize(source_record), existing_by_id))
                except (ValueError, TypeError, KeyError) as error:
                    rejected += 1
                    totals['sourceWarnings'].append({'source': adapter.name, 'error': f'Record rejected: {error}'})
            if rejected and isinstance(adapter, AIIDWeeklyExcelAdapter):
                # Retry both ranges on the next run when any record was rejected.
                adapter.history_cursor = source_state.get("historyCursor")
                adapter.latest_seen_id = prior_latest_seen_id
            existing = repository.list()
            queue_result = queue_candidates(normalized, existing)
            metrics = source_queue_metrics(len(raw), rejected, queue_result)
            totals["recordsRetrieved"] += len(raw)
            totals["recordsQueued"] += queue_result["added"]
            for key in ('recordsNormalized', 'recordsRejected', 'recordsRefreshed', 'recordsNotNewOrRefreshed'):
                totals[key] += metrics[key]
            totals["newCandidates"] += queue_result["newCandidates"]
            totals["changedCandidates"] += queue_result["changedCandidates"]
            state["sources"][adapter.name] = {
                "lastAttemptedSync": attempted, "lastSuccessfulSync": source_state.get("lastSuccessfulSync") if rejected else now_iso(),
                **metrics, "syncStatus": "partial" if rejected else "success", "sourceErrors": [],
                **adapter.metadata(),
            }
        except Exception as error:  # keep source failures isolated
            failures = totals["sourceWarnings"] if isinstance(adapter, (OECDIncidentAdapter, DiddledByAIAdapter)) else totals["sourceErrors"]
            failures.append({"source": adapter.name, "error": str(error)})
            state["sources"][adapter.name] = {
                **source_state, "lastAttemptedSync": attempted, "syncStatus": "failed", "sourceErrors": [str(error)]
            }
    try:
        try:
            from tools.oecd_source_evidence import enrich_candidates
        except ModuleNotFoundError:
            from oecd_source_evidence import enrich_candidates
        review_queue = read_json(CANDIDATE_QUEUE_PATH, {"schemaVersion": "1.0", "candidates": []})
        evidence_result = enrich_candidates(review_queue.get("candidates", []), repository.list())
        if evidence_result["attempted"]:
            write_atomic_json(CANDIDATE_QUEUE_PATH, {**review_queue, "updatedAt": now_iso()})
        totals["oecdSourceEvidence"] = evidence_result
        totals["sourceWarnings"].extend({"source": "OECDSourceEvidence", **failure} for failure in evidence_result["failures"])
    except Exception as error:
        totals["sourceWarnings"].append({"source": "OECDSourceEvidence", "error": type(error).__name__})
    attempted = now_iso()
    avid_state = state['sources'].get('AVIDReferenceSource', {})
    try:
        try:
            from tools.avid_reference_source import discover
        except ModuleNotFoundError:
            from avid_reference_source import discover
        avid = discover()
        state['sources']['AVIDReferenceSource'] = {
            'name': 'AVIDReferenceSource', 'mode': 'bounded-reference-probe',
            'lastAttemptedSync': attempted, 'lastSuccessfulSync': now_iso(), 'syncStatus': 'success',
            'recordsRetrieved': avid['recordsRetrieved'], 'latestCommit': avid['latestCommit'],
            'limitation': avid['limitation'] + ' No private reference store is configured; records are not retained.',
            'internalReferencesRetained': 0, 'publicIncidentsPublished': 0, 'sourceErrors': [],
        }
    except Exception as error:
        totals['sourceWarnings'].append({'source': 'AVIDReferenceSource', 'error': str(error)})
        state['sources']['AVIDReferenceSource'] = {**avid_state, 'lastAttemptedSync': attempted,
                                                   'syncStatus': 'failed', 'sourceErrors': [str(error)]}
    check_publication_queue(repository.list())
    new_limit = configured_daily_limit("OOF_INCIDENT_DAILY_NEW_LIMIT", None)
    update_limit = configured_daily_limit("OOF_INCIDENT_DAILY_UPDATE_LIMIT", None)
    queue_result = process_candidate_queue(repository, limit=new_limit, update_limit=update_limit, daily_limit=new_limit)
    totals["configuredNewLimit"] = new_limit
    totals["configuredUpdateLimit"] = update_limit
    totals["recordsProcessed"] = queue_result["processed"]
    totals["recordsCreated"] = queue_result["created"]
    totals["recordsUpdated"] = queue_result["updated"]
    totals["queueRemaining"] = queue_result["remaining"]
    totals["queueRemainingNew"] = queue_result["remainingNew"]
    totals["queueRemainingSourceChanges"] = queue_result["remainingSourceChanges"]
    totals["queueRemainingSourceReview"] = queue_result["remainingSourceReview"]
    totals["processedNew"] = queue_result["processedNew"]
    totals["processedSourceChanges"] = queue_result["processedSourceChanges"]
    totals["afterIncidentCount"] = len(repository.list())
    has_issues = bool(totals["sourceErrors"] or totals["sourceWarnings"])
    totals["status"] = "success" if not has_issues else "partial-success" if totals["recordsRetrieved"] else "failed"
    summary = {"createdAt": now_iso(), **totals}
    history = list(state.get("syncHistory") or [])
    if not history and state.get("lastDailySummary"):
        history.append({"legacy": True, **state["lastDailySummary"]})
    history.append(summary)
    state["lastDailySummary"] = summary
    state["syncHistory"] = history[-60:]
    write_atomic_json(SYNC_STATE_PATH, state)
    export_public(repository.list())
    state["lastPublicExport"] = now_iso()
    write_atomic_json(SYNC_STATE_PATH, state)
    return totals


def stage_diddled_review() -> dict:
    """Fetch one open snapshot into the review queue without publishing incidents."""
    adapter = DiddledByAIAdapter()
    attempted = now_iso()
    raw = adapter.fetch_new_records(None)
    normalized, rejected = [], []
    for row in raw:
        try:
            normalized.append(adapter.normalize(row))
        except (ValueError, TypeError, KeyError) as error:
            rejected.append(str(error))
    queued = queue_candidates(normalized, FileIncidentRepository().list())
    payload = read_json(CANDIDATE_QUEUE_PATH, {"candidates": []})
    pending = [item for item in payload.get("candidates", []) if candidate_source(item) == "diddledbyai"]
    state = read_json(SYNC_STATE_PATH, {"sources": {}})
    previous = state.setdefault("sources", {}).get(adapter.name, {})
    result = {
        **adapter.metadata(), "lastAttemptedSync": attempted,
        "lastSuccessfulSync": previous.get("lastSuccessfulSync") if rejected else now_iso(),
        "syncStatus": "partial" if rejected else "success", "recordsRetrieved": len(raw),
        "recordsQueued": queued["added"], "recordsRefreshed": queued["refreshed"],
        "recordsRejected": len(rejected), "pendingSourceReview": len(pending),
        "possibleIdentityMatches": sum(bool(item.get("possibleDuplicateIncidentIds")) for item in pending),
        "publicIncidentsPublished": 0, "sourceErrors": rejected[:20],
    }
    state["sources"][adapter.name] = result
    write_atomic_json(SYNC_STATE_PATH, state)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("sync", "sync-diddled-review", "validate", "export", "review-source", "record-identity-lead"))
    parser.add_argument("--source-id")
    parser.add_argument("--decision", choices=("accept", "reject"))
    parser.add_argument("--reviewer")
    parser.add_argument("--reason")
    parser.add_argument("--related-incident")
    parser.add_argument("--evidence-url")
    parser.add_argument("--confirm-distinct", action="store_true", help="Reviewer confirms a flagged possible match is a different incident")
    args = parser.parse_args()
    if args.command in {'record-identity-lead', 'review-source', 'sync-diddled-review', 'sync', 'export'}:
        require_private_state(ROOT)
    repository = FileIncidentRepository()
    if args.command == "record-identity-lead":
        if not all((args.source_id, args.related_incident, args.evidence_url, args.reason)):
            parser.error('record-identity-lead requires --source-id, --related-incident, --evidence-url and --reason')
        print(json.dumps(record_identity_lead(args.source_id, args.related_incident, args.evidence_url, args.reason, repository.list()), indent=2))
    elif args.command == "review-source":
        if not all((args.source_id, args.decision, args.reviewer, args.reason)):
            parser.error("review-source requires --source-id, --decision, --reviewer and --reason")
        print(json.dumps(review_source_candidate(args.source_id, args.decision, args.reviewer, args.reason, repository.list(), confirm_distinct=args.confirm_distinct), indent=2))
    elif args.command == "sync-diddled-review":
        result = stage_diddled_review()
        print(json.dumps(result, indent=2))
        return 1 if result.get("recordsRejected") else 0
    elif args.command == "sync":
        result = sync()
        print(json.dumps(result, indent=2))
        if result.get('sourceErrors'):
            return 1
    elif args.command == "export":
        export_public(repository.list())
        print(f"Exported {len(public_records(repository.list()))} public incidents.")
    else:
        for incident in repository.list():
            validate_incident(incident)
        result = validate_public_export()
        print(f"Validated {len(repository.list())} canonical incident records and {result['incidents']} public projections.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
