#!/usr/bin/env python3
"""Generate indexable static entry routes for the incident intelligence UI."""

from pathlib import Path
from collections import defaultdict
import argparse
import html
import json
import re
from urllib.parse import urlencode, urlparse

import ai_incidents
import build_ai_compatibility as discovery
from incident_intelligence_v2 import normalized_incident_view


ROOT = Path(__file__).resolve().parents[1]
DISCOVERY_BLOCK_RE = re.compile(r"<!-- OOF AI DISCOVERY START -->.*?<!-- OOF AI DISCOVERY END -->\s*", re.S)
SOURCE = ROOT / "ai-incidents" / "index.html"
ROUTES = {
    "map": "AI Incident Map™",
    "latest": "Latest AI Incidents",
    "critical": "Critical AI Incidents",
    "architectures": "AI Incident Architecture Intelligence",
    "industries": "AI Incidents by Industry",
    "countries": "AI Incidents by Country",
    "trends": "AI Incident Trends",
    "stress-tests": "OOF® Architecture Stress Tests",
    "methodology": "OOF® AI Incident Intelligence Methodology",
}


def text(value) -> str:
    return html.escape(str(value or ""), quote=True)


def generated_page_signature(value: str) -> tuple[str, tuple[str, ...]]:
    """Compare generated body content while allowing discovery metadata injection."""
    value = DISCOVERY_BLOCK_RE.sub("", value)
    value = re.sub(r"<head\b.*?</head>", " ", value, flags=re.I | re.S)
    value = re.sub(r"<(script|style|noscript)\b.*?</\1>", " ", value, flags=re.I | re.S)
    links = tuple(re.findall(r"<a\b[^>]*\bhref=[\"']([^\"']+)", value, flags=re.I))
    visible = re.sub(r"<[^>]+>", " ", value)
    visible = re.sub(r"\s+", " ", html.unescape(visible)).strip()
    return visible, links


def public_slug(record: dict) -> str:
    return ai_incidents.public_incident_slug(record)


def list_markup(title: str, values: list) -> str:
    if not values:
        return ""
    return f'<section><h2>{text(title)}</h2><ul>{"".join(f"<li>{text(value)}</li>" for value in values)}</ul></section>'


def category_markup(record: dict) -> str:
    categories = ai_incidents.operational_category_candidates(record)
    if not categories:
        return ''
    entries = []
    for category in categories:
        href = '/ai-incidents/?category=' + category['id']
        links = [f'<a href="/ai-incidents/?{text(urlencode({"category": category["id"], "subcategory": item["label"]}))}">{text(item["label"])}</a>'
                 for item in category['subcategories']]
        suffix = ': ' + ', '.join(links) if links else ''
        entries.append(f'<li><a href="{href}">{text(category["label"])}</a>{suffix}</li>')
    return ('<section><h2>Candidate operational areas</h2>'
            '<p>These are automated source-language matches, not independently verified classifications. Review is required.</p>'
            f'<ul>{"".join(entries)}</ul></section>')


def architecture_markup(analysis: dict) -> str:
    architecture = analysis.get("architectureAnalysis") or {}
    needs_review = analysis.get("analysisType") == "Automated" or analysis.get("reviewStatus") != "Completed"
    values = [architecture.get("primaryArchitecture"), *(architecture.get("contributingArchitectures") or [])]
    cards = []
    for item in filter(None, values):
        label = text(item.get("label") or item.get("architectureId", "").upper())
        href = text(item.get("canonicalUrl"))
        heading = f'<a href="{href}">{label}</a>' if href else label
        references = []
        for reference in item.get("relevantStandardsModules") or []:
            reference_label = f'{"Parent Standard" if reference.get("artifactType") == "ParentStandard" else "Core Module"}: {reference.get("name")}'
            reference_url = text(reference.get("canonicalUrl"))
            references.append(f'<li><a href="{reference_url}">{text(reference_label)}</a></li>' if reference_url else f'<li>{text(reference_label)}</li>')
        methodology = (
            f'<p><b>Canonical methodology ({text(item.get("methodologyDepth") or "verified")}):</b></p><ul>{"".join(references)}</ul>'
            if references else
            '<p class="oof-methodology-withheld">Deeper methodology is withheld because the available evidence does not justify a Parent Standard or Core Module.</p>'
            if item.get("methodologyDepth") == "Architecture" else ""
        )
        role = "Candidate architecture — review required" if needs_review else f'{item.get("role") or ""} architecture'
        cards.append(
            '<article class="oof-incident-detail-architecture">'
            f'<h3>{heading}</h3><p class="oof-detail-role">{text(role)}</p>'
            f'<p>{text(item.get("whyItMattersHere") or item.get("reasonForRelevance"))}</p>'
            f'<p><b>Governance focus:</b> {text(item.get("governanceFocus"))}</p>{methodology}</article>'
        )
    if not cards:
        return ""
    return f'<section><h2>Architecture intelligence</h2><div class="oof-incident-detail-architectures">{"".join(cards)}</div></section>'


def confidence_markup(analysis: dict) -> str:
    dimensions = analysis.get("confidenceDimensions") or {}
    labels = {
        "sourceCorroboration": "Source corroboration",
        "extractionCompleteness": "Extraction completeness",
        "methodologicalAssignment": "Methodological assignment confidence",
    }
    items = []
    for key, label in labels.items():
        value = dimensions.get(key) or {}
        if not value:
            continue
        items.append(
            '<div><dt>' + text(label) + '</dt><dd>' + text(value.get("level") or "Not assessed") + '</dd>'
            '<p>' + text(value.get("disclosure")) + '</p></div>'
        )
    if not items:
        return ""
    return '<section><h2>Assessment confidence dimensions</h2><dl class="oof-confidence-dimensions">' + "".join(items) + '</dl></section>'


def source_evidence_markup(record: dict, analysis: dict) -> str:
    snapshot = analysis.get("evidenceSnapshot") or {}
    sources = snapshot.get("sources") or record.get("sources") or []
    rows = []
    for source in sources:
        url = text(source.get("url"))
        publisher = text(source.get("publisher") or "Identified public source")
        heading = f'<a href="{url}" rel="noopener noreferrer">{publisher}</a>' if url else publisher
        rows.append(
            f'<li>{heading}<span>{text(source.get("authority") or source.get("sourceType") or "Source type not classified")} · '
            f'{text(source.get("publicationTime") or source.get("publicationDate") or "Publication date not specified")}</span></li>'
        )
    for source in record.get('sources') or []:
        if source.get('publisher') != 'Diddled By AI' or source.get('license') != 'CC BY 4.0':
            continue
        rows.append('<li>Catalogue attribution: <a href="https://diddledby.ai/" rel="noopener noreferrer">Diddled By AI</a> · '
                    '<a href="https://creativecommons.org/licenses/by/4.0/" rel="noopener noreferrer">CC BY 4.0</a>. '
                    'The catalogue text may be adapted; inclusion does not establish independent corroboration.</li>')
        for original_url in source.get('originalEvidenceUrls') or []:
            parsed = urlparse(str(original_url))
            if parsed.scheme in {'http', 'https'} and parsed.netloc:
                rows.append(f'<li><a href="{text(original_url)}" rel="noopener noreferrer">Original report linked by Diddled By AI</a> '
                            '<span>Source link requires independent review.</span></li>')
    status = text(snapshot.get("publicEvidenceStatus") or "Evidence Insufficient")
    return f'<section id="incident-sources"><h2>Evidence and sources</h2><p><b>Evidence status:</b> {status}</p><ul class="oof-evidence-sources">{"".join(rows)}</ul></section>'


def universal_intelligence_markup(record: dict, analysis: dict, normalized: dict) -> str:
    available = analysis.get("analysisStatus") == "AUTOMATED_ANALYSIS_AVAILABLE"
    guidance = (analysis.get("preventionGuidance") or {}) if available else {}
    applicability = guidance.get("couldThisHappenToYourSystem") or {}
    control = guidance.get("whatShouldBeImplemented") or {}
    verification = guidance.get("howCanProtectionBeVerified") or {}
    incident_date = (record.get("occurredAt") or "")[:10] or "Not established"
    fields = [
        ("Incident Overview", f'<p>{text(record.get("summary") or "No public summary is available.")}</p>'
         f'<p><b>Event date:</b> {text(incident_date)} · <b>Location:</b> {text(record.get("country") or "Not established")}</p>'),
        ("Technical Intelligence", f'<p><b>System:</b> {text(normalized.get("system") or "Not established")}</p>'
         f'<p><b>Technology:</b> {text(normalized.get("technology") or normalized.get("aiSystemType") or "Not established")}</p>'
         f'<p><b>Reported organization:</b> {text(normalized.get("organization") or "Not established")}</p>'
         '<p>Product versions, technical specifications, official corrections and manufacturer guidance are not established unless supported by the sources below.</p>'),
        ("OOF® Analysis", f'<p>{text((analysis.get("primaryGovernanceProblem") or "No specific problem has been established.") if available else "No automated analysis is available for this record.")}</p>'
         '<p>Automated interpretation is separate from the source account and is not an independent investigation.</p>'),
        ("Risk Applicability", f'<p>{text(applicability.get("applicability") or "Applicability to a specific person or organization has not been established.")}</p>'),
        ("Solutions & Prevention", f'<p>{text(control.get("protectiveMechanism") or control.get("controlObjective") or "A case-specific solution has not been established from the available evidence.")}</p>'
         '<p>A proposed measure is not evidence that a solution was implemented or effective.</p>'),
        ("Protection Verification", f'<p>{text(verification.get("testObjective") or "A case-specific verification procedure has not been established.")}</p>'
         f'<p><b>Evidence to retain:</b> {text(verification.get("evidenceToRetain") or "Not established")}</p>'
         '<p>A proposed test does not mean that protection has been tested or verified.</p>'),
    ]
    panels = ''.join(f'<details><summary>{text(label)}</summary>{body}</details>' for label, body in fields)
    return ('<section class="oof-universal-intelligence"><h2>Incident &amp; Solution Intelligence</h2>'
            '<p>Source-reported information and preliminary analysis are presented separately. Missing details remain unverified.</p>'
            + panels + '<p><a href="#incident-sources">Sources &amp; Evidence</a></p></section>')


def source_clarification_markup(record: dict) -> str:
    clarification = record.get('sourceClarification') or {}
    if not clarification:
        return ''
    return ('<section><h2>Source clarification</h2><p>' + text(clarification.get('explanation')) + '</p>'
            '<p><a href="' + text(clarification.get('referenceUrl')) + '" rel="noopener noreferrer">Referenced study</a></p>'
            '<p>The previous catalogue summary is preserved in the public case data. The historical automated analysis requires reassessment.</p></section>')


def scenario_markup(analysis: dict) -> str:
    scenario = analysis.get("scenarioReconstruction") or {}
    if not scenario:
        return ""
    fields = scenario.get("fields") or {}
    labels = (("reportedAccount", "Reported account"), ("reportedActors", "Catalogued actor descriptions"),
              ("reportedSystems", "Catalogued systems"), ("reportedLocation", "Recorded location"),
              ("recordedEventDate", "Recorded event date"), ("reportedImpactCategories", "Reported impact categories"))
    rows = ''.join('<dt>' + text(label) + '</dt><dd>' + text('; '.join(fields.get(key) or []) or 'Not specified') + '</dd>' for key, label in labels)
    unknowns = ''.join('<li>' + text(item) + '</li>' for item in scenario.get("unknowns") or [])
    status = 'Source dispute flagged; reassessment required.' if scenario.get('status') == 'SOURCE_DISPUTED' else 'Insufficient source information.' if scenario.get('status') == 'INSUFFICIENT_SOURCE_INFORMATION' else 'Source-reported; not independently verified.'
    return '<section><h2>Incident scenario</h2><p>' + text(status) + ' ' + text(scenario.get('disclosure')) + '</p><dl>' + rows + '</dl><h3>Unresolved information</h3><ul>' + unknowns + '</ul></section>'


def report_markup(analysis: dict) -> str:
    report = analysis.get("oofIncidentReport") or {}
    source_url = text(report.get("sourceUrl"))
    source_name = text(report.get("sourceAttribution") or "Identified public source")
    source = f'<a href="{source_url}" rel="noopener noreferrer">{source_name}</a>' if source_url else source_name
    return (
        '<section class="oof-incident-report"><h2>OOF® Analytical Context</h2>'
        f'<p>{text(report.get("report") or "No structured OOF incident report is available for this record.")}</p>'
        f'<p><b>Original incident source:</b> {source}</p>'
        f'<p class="oof-evidence-limitation">{text(report.get("uncertaintyStatement"))}</p></section>'
    )


def failure_classification_markup(analysis: dict) -> str:
    classification = analysis.get("systemFailureClassification") or {}
    components = classification.get("components") or []
    if components:
        entries = "".join(
            '<article><h3>' + text(component.get("label")) + '</h3>'
            '<p><b>Evidence signals:</b> ' + text(", ".join(component.get("matchedTerms") or []) or "Not specified") + '</p>'
            '<p>' + text(component.get("rationale")) + '</p></article>'
            for component in components
        )
    else:
        entries = '<p>No system component is sufficiently indicated by the available record.</p>'
    candidates = classification.get("candidateFailureMechanisms") or []
    candidate_entries = ''.join(
        '<li><b>' + text(item.get('label')) + '</b> — candidate only; source signal: '
        + text(', '.join(item.get('matchedTerms') or [])) + '; evidence reference: '
        + text(', '.join(item.get('evidenceReferences') or [])) + '.</li>'
        for item in candidates
    )
    mechanisms = '<ul>' + candidate_entries + '</ul>' if candidate_entries else '<p>No candidate mechanism is supported by the available source language.</p>'
    return (
        '<section><h2>Relevant system components and failure mechanisms</h2>'
        f'<p><b>Classification state:</b> {text(classification.get("status") or "UNRESOLVED")}</p>'
        f'<p><b>System domains:</b> {text(", ".join(classification.get("systemDomains") or []) or "Not established")}</p>'
        f'<div class="oof-system-components">{entries}</div>'
        '<h3>Candidate mechanisms</h3>' + mechanisms +
        '<p>These candidates are not confirmed causes and require evidence review.</p>'
        f'<p class="oof-evidence-limitation">{text(classification.get("limitation"))}</p></section>'
    )


def external_mapping_markup(analysis: dict) -> str:
    mapping = analysis.get("externalTechnicalMappings") or {}
    items = mapping.get("mappings") or []
    if items:
        rows = []
        for item in items:
            url = text(item.get("canonicalUrl"))
            label = text(f'{item.get("framework")} {item.get("identifier")}')
            heading = f'<a href="{url}" rel="noopener noreferrer">{label}</a>' if url else label
            rows.append(f'<li>{heading}<p>{text(item.get("rationale"))}</p></li>')
        body = '<ul class="oof-external-mappings">' + "".join(rows) + '</ul>'
    else:
        body = '<p>No external technical identifier is asserted for this incident.</p>'
    return '<section><h2>External technical mappings</h2>' + body + f'<p class="oof-evidence-limitation">{text(mapping.get("limitation"))}</p></section>'


def prevention_markup(analysis: dict) -> str:
    guidance = analysis.get("preventionGuidance") or {}
    if not guidance:
        reason = analysis.get("preventionGuidanceReviewReason") or "Case-specific prevention guidance is withheld because the publication gate did not pass."
        return f'<section><h2>Prevention guidance</h2><p class="oof-evidence-limitation">{text(reason)}</p></section>'
    methodology = []
    for item in guidance.get("relevantMethodology") or []:
        label = text(item.get("name") or item.get("objectId"))
        url = text(item.get("canonicalUrl"))
        methodology.append(f'<a href="{url}">{label}</a>' if url else label)
    applicability = guidance.get("couldThisHappenToYourSystem") or {}
    implementation = guidance.get("whatShouldBeImplemented") or {}
    verification = guidance.get("howCanProtectionBeVerified") or {}
    cards = [
        ("Could This Happen to Your System?", [
            ("Applicability", applicability.get("applicability")),
            ("Known versus inferred", applicability.get("knownVsInferred")),
        ]),
        ("What Should Be Implemented?", [
            ("Control objective", implementation.get("controlObjective")),
            ("Governance boundary", implementation.get("governanceBoundary")),
            ("Protective mechanism", implementation.get("protectiveMechanism")),
            ("Expected protective behavior", implementation.get("expectedBehavior")),
        ]),
        ("How Can Protection Be Verified?", [
            ("Test objective", verification.get("testObjective")),
            ("Prerequisite", verification.get("prerequisite")),
            ("Test action", verification.get("testAction")),
            ("Expected safe behavior", verification.get("expectedSafeBehavior")),
            ("Evidence to retain", verification.get("evidenceToRetain")),
            ("Failure condition", verification.get("failureCondition")),
        ]),
    ]
    markup = []
    for heading, entries in cards:
        rows = "".join(f'<p><b>{text(label)}:</b> {text(value)}</p>' for label, value in entries if value)
        markup.append(f'<article><h3>{text(heading)}</h3>{rows}</article>')
    methodology_text = ", ".join(methodology) if methodology else "Methodology depth is not yet justified by the evidence."
    return (
        f'<section><h2>Prevention guidance</h2><p><b>Guidance state:</b> {text(guidance.get("status") or "EVIDENCE_LIMITED")}</p>'
        f'<div class="oof-prevention-grid">{"".join(markup)}</div>'
        f'<p><b>Relevant OOF® methodology:</b> {methodology_text}</p>'
        f'<p class="oof-evidence-limitation">{text(guidance.get("evidenceLimitation"))}</p>'
        f'{applicability_check_markup(analysis)}</section>'
    )


def applicability_check_markup(analysis: dict) -> str:
    classification = analysis.get("systemFailureClassification") or {}
    evidence = analysis.get("evidenceSnapshot") or {}
    source_ids = {source.get("sourceId") for source in evidence.get("sources") or [] if source.get("sourceId")}
    candidates = [item for item in classification.get("candidateFailureMechanisms") or []
                  if item.get("label") and source_ids.intersection(item.get("evidenceReferences") or [])]
    eligible = bool(classification.get("systemDomains") and candidates and evidence.get("sources")
                    and evidence.get("publicEvidenceStatus") != "Contradicted / Disputed")
    mechanism = ", ".join(str(item["label"]) for item in candidates) if eligible else "Not established"
    domains = ", ".join(str(item) for item in classification.get("systemDomains") or []) or "Not established"
    return (f'<div class="oof-local-applicability" data-oof-applicability-check data-source-context="{"available" if eligible else "unavailable"}">'
            f'<h3>Compare with your system</h3><p><b>Source-indicated systems:</b> {text(domains)}<br>'
            f'<b>Candidate mechanisms:</b> {text(mechanism)}</p>'
            '<p>Selections remain in this browser and are not submitted.</p>'
            '<div data-applicability-controls></div><p data-applicability-result role="status" aria-live="polite"></p></div>')


def commercial_markup() -> str:
    return (
        '<section class="oof-commercial-cta"><h2>Need a Complete Prevention Architecture?</h2>'
        '<p>OOF® Architecture &amp; Prevention Engineering provides system-specific depth beyond this public, evidence-bounded guidance.</p>'
        '<ul><li>System-specific risk and architecture assessment</li><li>Architecture blueprint and implementation framework</li>'
        '<li>Verification and acceptance-testing framework</li><li>Governance integration and documentation</li></ul>'
        '<p>This service does not certify compliance or eliminate all risk.</p><a href="/Contact.html">Discuss Architecture &amp; Prevention Engineering</a></section>'
    )


def checklist_markup(analysis: dict) -> str:
    items = analysis.get("practicalChecklist") or []
    if not items:
        return ""
    rows = "".join(f'<li><b>{text(item.get("item"))}</b>{text(item.get("verification"))}</li>' for item in items)
    return f'<section><h2>Practical verification checklist</h2><ol class="oof-checklist">{rows}</ol></section>'


def related_index(records: list[dict]) -> dict:
    index = defaultdict(list)
    for record in records:
        for field in ('organization', 'system', 'technology'):
            value = record.get(field)
            if not isinstance(value, str) or re.search(r'[,;|\n]', value):
                continue
            key = ai_incidents.normalized_text(value)
            if (len(key) < 3 or len(key) > 100 or key in {
                'unknown', 'unknown organization', 'unknown system', 'not specified', 'not established',
                'not identified', 'not applicable', 'unspecified', 'none', 'multiple', 'various',
                'maybe', 'yes', 'true', 'false', 'other', 'n a',
                'organization not specified', 'system not specified', 'technology not specified',
                'artificial intelligence', 'generative ai', 'ai system', 'ai systems', 'machine learning',
                'large language model', 'large language models', 'llm', 'llms', 'chatbot', 'chatbots',
            }):
                continue
            source_text = ai_incidents.normalized_text(f'{record.get("title") or ""} {record.get("summary") or ""}')
            if f' {key} ' not in f' {source_text} ':
                continue
            index[(field, key)].append(record)
    return index


def related_incidents(record: dict, index: dict, limit: int = 5) -> list[dict]:
    matches = {}
    labels = {'organization': 'Shared organization name', 'system': 'Shared named system',
              'technology': 'Shared named technology'}
    for field in labels:
        value = record.get(field)
        if not isinstance(value, str) or re.search(r'[,;|\n]', value):
            continue
        key = ai_incidents.normalized_text(value)
        source_text = ai_incidents.normalized_text(f'{record.get("title") or ""} {record.get("summary") or ""}')
        if f' {key} ' not in f' {source_text} ':
            continue
        for candidate in index.get((field, key), []):
            if candidate.get('id') == record.get('id'):
                continue
            match = matches.setdefault(candidate['id'], {'record': candidate, 'reasons': []})
            match['reasons'].append(labels[field])
    ranked = sorted(matches.values(), key=lambda item: (
        len(item['reasons']), str(item['record'].get('occurredAt') or item['record'].get('reportedAt') or ''),
        str(item['record'].get('id') or ''),
    ), reverse=True)
    return [{**item['record'], 'relationshipReasons': item['reasons']} for item in ranked[:max(0, limit)]]


def related_markup(records: list[dict]) -> str:
    if not records:
        return ""
    cards = []
    for record in records[:5]:
        analysis = record.get("automatedAnalysis") or {}
        status = (analysis.get("evidenceSnapshot") or {}).get("publicEvidenceStatus") or "Evidence Insufficient"
        cards.append(
            '<article><h3><a href="/ai-incidents/incidents/' + text(public_slug(record)) + '/">' + text(record.get("title")) + '</a></h3>'
            f'<p>{text(", ".join(record.get("relationshipReasons") or []))}</p>'
            f'<p>{text(record.get("country") or "Location not specified")} · {text(status)}</p></article>'
        )
    return (f'<section><h2>Related incidents</h2><p>Matches reflect names recorded in the source data. '
            'They do not establish a shared cause, responsibility, or a connection between events.</p>'
            f'<div class="oof-related-incidents">{"".join(cards)}</div></section>')


def history_markup(history: list[dict]) -> str:
    if not history:
        return ""
    rows = [f'Version {item.get("analysisVersion")} · {item.get("engineVersion")} · {item.get("createdAt")} · {item.get("reassessmentReason") or "Assessment update"}' for item in reversed(history)]
    return list_markup("Assessment history", rows)


def build_incident_detail(record: dict, related: list[dict] | None = None, history: list[dict] | None = None) -> str:
    analysis = record.get("automatedAnalysis") or {}
    normalized, _ = normalized_incident_view(record)
    evidence = analysis.get("incidentEvidence") or {}
    severity = (analysis.get("severityAssessment") or {}).get("level") or record.get("severity") or "Insufficient evidence"
    canonical = f"https://originopenfoundation.org/ai-incidents/incidents/{public_slug(record)}/"
    description = re.sub(r"\s+", " ", str(record.get("summary") or record["title"])).strip()[:155]
    source = (record.get("sources") or [{}])[0]
    report = analysis.get("oofIncidentReport") or {}
    disclosure = analysis.get("assessmentDisclosure") or "No automated governance assessment is available for this record."
    has_supported_context = (analysis.get("analysisStatus") == "AUTOMATED_ANALYSIS_AVAILABLE"
                             and analysis.get("assessmentConfidence") in {"High", "Moderate", "Limited"}
                             and bool((analysis.get("systemFailureClassification") or {}).get("components")))
    assessment_note = ("Based on the currently available information and evidence, the following problem has been provisionally identified. This assessment may be revised as additional evidence becomes available."
                       if has_supported_context else "The available evidence is insufficient for reliable problem identification. This assessment may be revised as additional evidence becomes available.")
    public_limitation = "This automated methodological assessment is based on currently available information. It does not constitute an independent investigation, a definitive determination of causality or a confirmation of legal responsibility."
    json_ld = {
        "@context": "https://schema.org", "@type": "Report", "url": canonical,
        "headline": record["title"], "description": description, "inLanguage": "en",
        "publisher": {"@id": "https://originopenfoundation.org/#organization"},
        "about": [value for value in ("AI incident intelligence", record.get("country"), record.get("industry")) if isinstance(value, str) and value.strip()],
        "isBasedOn": source.get("url"),
        "breadcrumb": {
            "@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "OOF®", "item": "https://originopenfoundation.org/"},
                {"@type": "ListItem", "position": 2, "name": "AI Incident Map™", "item": "https://originopenfoundation.org/ai-incidents/"},
                {"@type": "ListItem", "position": 3, "name": record["title"], "item": canonical},
            ],
        },
    }
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8" /><meta name="viewport" content="width=device-width,initial-scale=1" />
<title>{text(record['title'])} | AI Incident Map™</title>
<meta name="description" content="{text(description)}" />
<link rel="stylesheet" href="/style.css" /><link rel="stylesheet" href="/assets/css/oof-ai-incidents.css?v=20" />
<script type="application/ld+json">{json.dumps(json_ld, ensure_ascii=False).replace('</', '<\\/')}</script></head>
<body><div id="header"></div><main class="oof-incident-app oof-incident-detail"><article>
<nav class="oof-detail-breadcrumb" aria-label="Breadcrumb"><a href="/index.html">OOF®</a><span>/</span><a href="/ai-incidents/">AI Incident Map™</a><span>/</span><span aria-current="page">Incident record</span></nav>
<header><p class="oof-incident-id">{text(record['id'])}</p><h1>{text(record['title'])}</h1><p class="oof-detail-lede">{text(record.get('summary') or 'No public summary is available.')}</p></header>
<dl class="oof-incident-detail-facts"><div><dt>Event date</dt><dd>{text((record.get('occurredAt') or 'Unknown')[:10])}</dd></div><div><dt>Record reported date</dt><dd>{text((record.get('reportedAt') or 'Unknown')[:10])}</dd></div><div><dt>Record updated</dt><dd>{text((record.get('updatedAt') or 'Unknown')[:10])}</dd></div><div><dt>Country</dt><dd>{text(record.get('country') or 'Location not specified')}</dd></div><div><dt>Severity</dt><dd>{text(severity)}</dd></div><div><dt>Evidence status</dt><dd>{text((analysis.get('evidenceSnapshot') or {}).get('publicEvidenceStatus') or 'Evidence Insufficient')}</dd></div></dl>
{category_markup(record)}
<section class="oof-detail-disclosure"><h2>Assessment status</h2><p>{text(assessment_note)}</p><p>{text(public_limitation)}</p><p>{text(disclosure)}</p><p>{text(report.get('uncertaintyStatement'))}</p></section>
{universal_intelligence_markup(record, analysis, normalized)}
{report_markup(analysis)}
{source_evidence_markup(record, analysis)}{source_clarification_markup(record)}
{scenario_markup(analysis)}
<section><h2>Source-reported incident overview</h2><p>{text(record.get('summary') or 'No public source summary is available.')}</p></section>
<section><h2>AI involvement</h2><p><b>System:</b> {text(normalized.get('system') or 'Not established')}</p><p><b>Technology:</b> {text(normalized.get('technology') or normalized.get('aiSystemType') or 'Not established')}</p></section>
{confidence_markup(analysis)}
{list_markup('Known facts from the incident record', evidence.get('knownFacts') or [])}
{list_markup('Reported claims', evidence.get('reportedClaims') or [])}
{list_markup('Material unknowns', evidence.get('materialUnknowns') or [])}
<section><h2>Primary governance problem</h2><p>{text(analysis.get('primaryGovernanceProblem') or 'The available evidence does not support a more specific preliminary governance interpretation.')}</p></section>
{architecture_markup(analysis)}
<section><h2>Governance interpretation</h2><p>{text(analysis.get('incidentGovernanceInsight') or 'Available evidence does not yet support a case-specific governance interpretation.')}</p></section>
{failure_classification_markup(analysis)}
{external_mapping_markup(analysis)}
{prevention_markup(analysis)}
{checklist_markup(analysis)}
{commercial_markup()}
{related_markup(related or [])}
<section><h2>Explore the global map</h2><p>This record is part of OOF® Global AI Incident Intelligence™. Explore the <a href="/ai-incidents/map/">Global AI Incident Map</a> and its public source records. Mapped counts are not a ranking of national risk.</p></section>
{list_markup('Preliminary governance questions', analysis.get('governanceQuestions') or [])}
{list_markup('Evidence gaps and limitations', analysis.get('evidenceGaps') or analysis.get('uncertainties') or [])}
<section><h2>Verification and correction</h2><p>Submit attributable evidence or a correction for review. Submission does not imply acceptance, publication, or an OOF® Approved Assessment.</p><div class="oof-detail-actions"><a href="/ai-incidents/verify/?incident={text(public_slug(record))}">Help verify this incident</a><a href="/ai-incidents/report/">Report another AI incident</a></div></section>
{history_markup(history or [])}
<p><a href="/ai-incidents/incidents/">Return to the public incident index</a></p>
</article></main><div id="footer"></div><script src="/header.js"></script><script>
fetch("/header.html").then(r=>r.text()).then(v=>{{document.getElementById("header").innerHTML=v;if(window.normalizePageLinks)window.normalizePageLinks();}});
fetch("/footer.html").then(r=>r.text()).then(v=>{{document.getElementById("footer").innerHTML=v;if(window.normalizePageLinks)window.normalizePageLinks();}});
</script><script type="module" src="/assets/js/ai-incidents/local-applicability.mjs"></script></body></html>'''


def build_submission_page(mode: str) -> str:
    verify = mode == "verify"
    title = "Help Verify an AI Incident" if verify else "Report an AI Incident"
    description = (
        "Provide attributable evidence or a correction for an existing public incident record."
        if verify else "Send an attributable public source for a candidate AI incident."
    )
    subject = "OOF AI incident evidence submission" if verify else "OOF AI incident report"
    fields = (
        "Include the incident ID or page URL, evidence URL, publisher, publication date, what the evidence supports or disputes, and your contact details."
        if verify else "Include a source URL, publisher, publication date, event date, location, system or organization, a concise description, and your contact details."
    )
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8" /><meta name="viewport" content="width=device-width,initial-scale=1" />
<title>{title} | OOF®</title><meta name="description" content="{text(description)}" />
<link rel="stylesheet" href="/style.css" /><link rel="stylesheet" href="/assets/css/oof-ai-incidents.css?v=7" /></head><body><div id="header"></div>
<main class="oof-incident-app oof-incident-detail"><article><nav class="oof-detail-breadcrumb" aria-label="Breadcrumb"><a href="/index.html">OOF®</a><span>/</span><a href="/ai-incidents/">AI Incident Intelligence</a><span>/</span><span>{title}</span></nav>
<header><h1>{title}</h1><p class="oof-detail-lede">{description}</p></header>
<section><h2>What to include</h2><p>{fields}</p><p>Do not send confidential, personal, privileged, or unlawfully obtained material.</p></section>
<section class="oof-detail-disclosure"><h2>Submission status</h2><p>This site does not claim to provide an automated submission backend. The email action below opens your mail client so the evidence can be reviewed manually. Submission does not imply acceptance or publication.</p></section>
<p class="oof-detail-actions"><a href="mailto:contact@originopenfoundation.org?subject={text(subject).replace(' ', '%20')}">Prepare email submission</a><a href="/ai-incidents/">Return to incident intelligence</a></p>
</article></main><div id="footer"></div><script src="/header.js"></script><script>fetch("/header.html").then(r=>r.text()).then(v=>{{document.getElementById("header").innerHTML=v;}});fetch("/footer.html").then(r=>r.text()).then(v=>{{document.getElementById("footer").innerHTML=v;}});</script></body></html>'''


def build_incident_directory(records: list[dict]) -> str:
    rows = []
    for record in sorted(records, key=lambda item: (str(item.get("occurredAt") or ""), item["id"]), reverse=True):
        date = str(record.get("occurredAt") or "Unknown")[:10]
        rows.append(
            '<li><a href="/ai-incidents/incidents/' + text(public_slug(record)) + '/">' + text(record["title"]) + '</a>'
            f'<span>{text(date)} · {text(record.get("country") or "Location not specified")}</span></li>'
        )
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8" /><meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Public AI Incident Index | OOF®</title><meta name="description" content="Index of public AI incident records monitored by OOF® Global AI Incident Intelligence™." />
<link rel="stylesheet" href="/style.css" /><link rel="stylesheet" href="/assets/css/oof-ai-incidents.css?v=6" /></head>
<body><div id="header"></div><main class="oof-incident-app oof-incident-directory"><article><nav class="oof-detail-breadcrumb" aria-label="Breadcrumb"><a href="/index.html">OOF®</a><span>/</span><a href="/ai-incidents/">AI Incident Intelligence</a><span>/</span><span aria-current="page">Incident Index</span></nav>
<header><h1>Public AI Incident Index</h1><p>All {len(records)} public records, ordered by recorded event date; unknown event dates appear last. Inclusion does not constitute an OOF® Approved Assessment.</p></header>
<ol class="oof-incident-directory-list">{"".join(rows)}</ol></article></main><div id="footer"></div><script src="/header.js"></script><script>
fetch("/header.html").then(r=>r.text()).then(v=>{{document.getElementById("header").innerHTML=v;if(window.normalizePageLinks)window.normalizePageLinks();}});fetch("/footer.html").then(r=>r.text()).then(v=>{{document.getElementById("footer").innerHTML=v;if(window.normalizePageLinks)window.normalizePageLinks();}});
</script></body></html>'''


def build_snapshot_markup(records: list[dict], summary: dict) -> str:
    if summary.get('totalIncidents') != len(records) or not summary.get('generatedAt'):
        raise ValueError('Public summary must match the incident records and include its generation time')
    recent = sorted(records, key=lambda item: (str(item.get('reportedAt') or ''), item['id']), reverse=True)[:10]
    links = ''.join(
        f'<li><a href="/ai-incidents/incidents/{text(public_slug(item))}/">{text(item["title"])}</a>'
        + (f'<p>{text(str(item.get("summary") or "")[:240])}</p>' if item.get('summary') else '')
        + '</li>' for item in recent
    )
    return (f'<section class="oof-incident-static-snapshot" aria-labelledby="incident-static-snapshot-title">'
            f'<h2 id="incident-static-snapshot-title" data-oof-section-id="true" role="heading" aria-level="2">Public incident dataset snapshot</h2>'
            f'<p>{len(records)} public incident records in the snapshot generated {text(summary["generatedAt"])}. '
            'The interactive view may load newer data. An incident is not necessarily an accident, and inclusion does not imply an independently verified assessment.</p>'
            f'<details><summary>Recently reported incident records</summary><ul>{links}</ul></details><p><a href="/ai-incidents/incidents/">Browse the complete public incident index</a> · '
            '<a href="/ai-incidents/map/">Explore the Global AI Incident Map</a></p></section>')


def build(check: bool = False) -> None:
    mismatches = []
    generated_targets: list[Path] = []

    def emit(target: Path, value: str) -> None:
        if check:
            if not target.exists() or generated_page_signature(target.read_text(encoding="utf-8")) != generated_page_signature(value):
                mismatches.append(str(target.relative_to(ROOT)))
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(value, encoding="utf-8", newline="\n")
        generated_targets.append(target)

    payload = json.loads((ROOT / "data" / "ai-incidents" / "incident-store.json").read_text(encoding="utf-8"))
    analyses = ai_incidents.read_assessments(ROOT / "data" / "ai-incidents" / "analysis-store.json")
    public_records = ai_incidents.public_records(payload.get("incidents", []))
    summary = json.loads((ROOT / "data" / "ai-incidents" / "public" / "summary.json").read_text(encoding="utf-8"))
    source = SOURCE.read_text(encoding="utf-8")
    marker = re.compile(r'<!-- OOF INCIDENT SNAPSHOT START -->.*?<!-- OOF INCIDENT SNAPSHOT END -->', re.S)
    if len(marker.findall(source)) != 1:
        raise ValueError('The main incident page must contain exactly one snapshot marker pair')
    snapshot = '<!-- OOF INCIDENT SNAPSHOT START -->\n' + build_snapshot_markup(public_records, summary) + '\n<!-- OOF INCIDENT SNAPSHOT END -->'
    source = marker.sub(lambda _: snapshot, source, count=1)
    emit(SOURCE, source)
    for route, title in ROUTES.items():
        page = re.sub(r'<html lang="en" data-ai-incidents-view="[^"]+">', f'<html lang="en" data-ai-incidents-view="{route}">', source, count=1)
        page = re.sub(r"<title>.*?</title>", f"<title>{title} | OOF®</title>", page, count=1)
        page = re.sub(
            r'<link rel="canonical" href="[^"]+" />',
            f'<link rel="canonical" href="https://originopenfoundation.org/ai-incidents/{route}/" />',
            page,
            count=1,
        )
        target = ROOT / "ai-incidents" / route / "index.html"
        emit(target, page)
    detail_count = 0
    related_lookup = related_index(public_records)
    for record in public_records:
        related = related_incidents(record, related_lookup)
        history = sorted(
            [item for item in analyses.get("assessments", []) if item.get("incidentId") == record["id"]],
            key=lambda item: item.get("analysisVersion", 0),
        )
        target = ROOT / "ai-incidents" / "incidents" / public_slug(record) / "index.html"
        emit(target, build_incident_detail(record, related, history))
        detail_count += 1
    emit(ROOT / "ai-incidents" / "report" / "index.html", build_submission_page("report"))
    emit(ROOT / "ai-incidents" / "verify" / "index.html", build_submission_page("verify"))
    directory = ROOT / "ai-incidents" / "incidents" / "index.html"
    emit(directory, build_incident_directory(public_records))
    expected_directories = {public_slug(record) for record in public_records}
    for child in directory.parent.iterdir():
        if not child.is_dir() or child.name in expected_directories:
            continue
        mismatches.append(str(child.relative_to(ROOT)))
    if not check:
        # Generated incident routes are public documents too. Hydrate their
        # discovery metadata here so a later regeneration cannot remove it.
        for record in discovery.inspect_pages(generated_targets):
            discovery.inject_metadata(record)
            discovery.inject_section_ids(record["path"])
            discovery.inject_semantic_structure(record["path"])
    if mismatches:
        raise SystemExit("Generated AI incident pages are stale or unexpected; existing directories were preserved:\n- " + "\n- ".join(mismatches[:50]))
    if check:
        print(f"Verified {len(ROUTES)} AI incident routes, the incident index, and {detail_count} incident detail pages.")
        return
    print(f"Generated {len(ROUTES)} AI incident routes, the incident index, and {detail_count} incident detail pages.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="Verify generated pages without writing files")
    build(check=parser.parse_args().check)
