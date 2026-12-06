"""Enrich OECD review candidates with bounded, attributable source metadata.

OECD classifications and links are leads for review, not independent proof,
and this module never approves or publishes a candidate.
"""
from __future__ import annotations

import json
import ipaddress
import re
from datetime import datetime, timezone
from urllib.parse import urlparse
from urllib.request import Request, urlopen

SOURCE_ID = re.compile(r"^oecd:(\d{4}-\d{2}-\d{2}-[a-z0-9-]+)$")
API_ROOT = "https://incidents-server.oecdai.org/api/v1/incidents/"
MAX_BYTES = 2 * 1024 * 1024


def public_article_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            return False
        hostname = parsed.hostname.casefold()
        if hostname == "localhost" or hostname.endswith((".localhost", ".local", ".internal")):
            return False
        try:
            return ipaddress.ip_address(hostname).is_global
        except ValueError:
            return True
    except ValueError:
        return False


def fetch_detail(identifier: str) -> dict:
    if not SOURCE_ID.fullmatch("oecd:" + identifier):
        raise ValueError("Invalid OECD incident identifier")
    request = Request(API_ROOT + identifier, headers={"User-Agent": "OOF-Incident-Review/1.0", "Accept": "application/json"})
    with urlopen(request, timeout=20) as response:
        resolved = urlparse(response.geturl())
        if response.status != 200 or resolved.scheme != "https" or resolved.hostname != "incidents-server.oecdai.org":
            raise ValueError("Unexpected OECD response")
        payload = response.read(MAX_BYTES + 1)
    if len(payload) > MAX_BYTES:
        raise ValueError("OECD response exceeds size limit")
    return json.loads(payload)


def normalize_detail(identifier: str, detail: dict, existing_aiid: dict[str, set[str]]) -> dict:
    if not isinstance(detail, dict) or str(detail.get("id")) != identifier:
        raise ValueError("OECD detail identifier does not match candidate")
    properties = detail.get("properties") if isinstance(detail.get("properties"), dict) else {}
    levels = properties.get("harm_levels") if isinstance(properties.get("harm_levels"), list) else []
    labels = sorted({str(value) for value in levels if value in {"AI incident", "AI hazard"}})
    articles = []
    seen = set()
    for article in detail.get("articles") or []:
        if not isinstance(article, dict):
            continue
        url = str(article.get("url") or "")
        if not public_article_url(url) or url in seen:
            continue
        seen.add(url)
        articles.append({"url": url, "publisher": str(article.get("publisher") or "")[:200],
                         "date": str(article.get("date") or "")[:10]})
        if len(articles) >= 30:
            break
    raw_ids = detail.get("aiid_ids") if isinstance(detail.get("aiid_ids"), list) else []
    ids = sorted({str(value) for value in raw_ids if str(value).isdigit()}, key=int)
    return {
        "provider": "OECD AI Incidents Monitor", "sourceId": "oecd:" + identifier,
        "retrievedAt": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "providerLabels": labels, "sourceArticles": articles, "linkedAIIDSourceIds": ["aiid:" + value for value in ids],
        "possibleExistingIncidentIds": sorted({incident for value in ids for incident in existing_aiid.get("aiid:" + value, set())}),
        "reviewStatus": "PENDING_REVIEW",
        "limitation": "Provider labels and linked articles are review leads, not verified incident facts or independent corroboration.",
    }


def enrich_candidates(candidates: list, existing: list, fetch=fetch_detail, limit: int = 10) -> dict:
    if not 0 <= limit <= 100:
        raise ValueError("OECD evidence batch must be between 0 and 100")
    existing_aiid: dict[str, set[str]] = {}
    for record in existing:
        for source in record.get("sources") or []:
            source_id = str(source.get("sourceId") or "")
            if source_id.startswith("aiid:") and record.get("id"):
                existing_aiid.setdefault(source_id, set()).add(str(record["id"]))
    processed = 0
    failures = []
    ordered = sorted(candidates, key=lambda item: (int(item.get("sourceEvidenceAttempts") or 0), str(item.get("discoveredAt") or "")))
    for item in ordered:
        if processed >= limit:
            break
        if item.get("candidateKind") != "source-review" or item.get("sourceEvidence"):
            continue
        sources = (item.get("record") or {}).get("sources") or []
        source_id = str((sources[0] if sources else {}).get("sourceId") or "")
        match = SOURCE_ID.fullmatch(source_id)
        if not match:
            continue
        processed += 1
        item["sourceEvidenceAttempts"] = int(item.get("sourceEvidenceAttempts") or 0) + 1
        try:
            item["sourceEvidence"] = normalize_detail(match.group(1), fetch(match.group(1)), existing_aiid)
            item["sourceEvidence"]["candidateFingerprint"] = item.get("fingerprint")
            item.pop("sourceEvidenceLastError", None)
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
            failure = {"sourceId": source_id, "error": type(error).__name__}
            if isinstance(getattr(error, "code", None), int):
                failure["httpStatus"] = error.code
            item["sourceEvidenceLastError"] = {key: value for key, value in failure.items() if key != "sourceId"}
            failures.append(failure)
    return {"attempted": processed, "enriched": processed - len(failures), "failures": failures}


def record_context_leads(candidates: list, leads: list) -> int:
    """Record attributable leads without approving, merging, or rejecting cases."""
    by_source = {}
    for item in candidates:
        if item.get("candidateKind") != "source-review":
            continue
        for source in (item.get("record") or {}).get("sources") or []:
            source_id = str(source.get("sourceId") or "")
            if source_id in by_source:
                raise ValueError("Ambiguous source identifier")
            by_source[source_id] = item
    prepared = []
    seen = set()
    for lead in leads:
        source_id = str(lead.get("sourceId") or "")
        urls = lead.get("urls")
        note = str(lead.get("note") or "").strip()
        if source_id in seen or source_id not in by_source or not SOURCE_ID.fullmatch(source_id):
            raise ValueError("Unknown, invalid, or repeated source identifier")
        if not isinstance(urls, list) or not urls or any(not isinstance(url, str) or not public_article_url(url) for url in urls):
            raise ValueError("Context leads must contain safe public HTTPS links without query parameters")
        if not note or len(note) > 500:
            raise ValueError("A concise context limitation is required")
        seen.add(source_id)
        item = by_source[source_id]
        prepared.append((item, {"status": "CONTEXT_ONLY_NOT_VERIFIED", "candidateFingerprint": item.get("fingerprint"),
                                "recordedAt": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
                                "urls": list(dict.fromkeys(urls)), "note": note,
                                "limitation": "Potentially related context only; exact event identity, independence and publication eligibility require review."}))
    for item, research in prepared:
        item["sourceResearch"] = research
    return len(prepared)
