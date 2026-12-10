#!/usr/bin/env python3
"""Plan evidence-bounded historical reassessment without changing assessments."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

try:
    from tools import incident_intelligence_v2 as engine
except ModuleNotFoundError:
    import incident_intelligence_v2 as engine


def build_plan(records: list[dict], assessments: list[dict], relevance: dict | None = None) -> dict:
    latest = {}
    for assessment in assessments:
        incident_id = assessment.get('incidentId')
        if incident_id and assessment.get('analysisVersion', 0) > latest.get(incident_id, {}).get('analysisVersion', 0):
            latest[incident_id] = assessment
    items = []
    skipped = 0
    for raw in records:
        incident_id = raw.get('id')
        if not incident_id:
            continue
        if (relevance or {}).get(incident_id, {}).get('status') in {'INACTIVE', 'EXCLUDED'}:
            skipped += 1
            continue
        previous = latest.get(incident_id)
        if previous is None:
            items.append({'incidentId': incident_id, 'priority': 0, 'reason': 'MISSING_ASSESSMENT',
                          'status': 'REVIEW_REQUIRED', 'previousAssessment': None})
            continue
        normalized, _ = engine.normalized_incident_view(raw)
        evidence = engine.evidence_snapshot(raw)
        proposed_classification = engine.system_failure_classification(normalized)
        proposed_severity = engine.severity_assessment(normalized, evidence)
        old_classification = previous.get('systemFailureClassification') or {}
        old_severity = previous.get('severityAssessment') or {}
        old_labels = sorted({item.get('label') for item in old_classification.get('candidateFailureMechanisms') or [] if item.get('label')})
        new_labels = sorted({item.get('label') for item in proposed_classification.get('candidateFailureMechanisms') or [] if item.get('label')})
        source_changed = (previous.get('evidenceSnapshot') or {}).get('incidentSourceHash') != evidence['incidentSourceHash']
        rules_changed = (old_classification.get('classificationVersion') != proposed_classification['classificationVersion']
                         or old_severity.get('rubricVersion') != proposed_severity['rubricVersion'])
        def candidate_context(classification):
            contexts = [(item.get('label'), item.get('technicalContextIndicated')
                         if item.get('label') == 'Unauthorized action' else None)
                        for item in classification.get('candidateFailureMechanisms') or [] if item.get('label')]
            return sorted(contexts, key=lambda value: (value[0], str(value[1])))
        changes = []
        if candidate_context(old_classification) != candidate_context(proposed_classification):
            changes.append('CANDIDATE_MECHANISM_OR_CONTEXT')
        if old_severity.get('level') != proposed_severity.get('level'):
            changes.append('SEVERITY_LEVEL')
        if (old_severity.get('dimensions') or {}) != (proposed_severity.get('dimensions') or {}):
            changes.append('SEVERITY_SIGNAL_DIMENSIONS')
        changed = bool(changes)
        if not (source_changed or rules_changed):
            skipped += 1
            continue
        old_level = old_severity.get('level')
        primary = (previous.get('architectureAnalysis') or {}).get('primaryArchitecture') or {}
        incomplete_methodology = not primary or not primary.get('relevantStandardsModules')
        priority = 1 if old_level == 'Critical' else 2 if changed or source_changed else 3 if incomplete_methodology else 4 if old_level == 'High' else 5
        items.append({
            'incidentId': incident_id, 'priority': priority, 'status': 'REVIEW_REQUIRED',
            'reason': 'SOURCE_CHANGED' if source_changed else 'ANALYTICAL_RULES_CHANGED',
            'previousAssessment': previous.get('assessmentIdentity'),
            'previousAnalysisVersion': previous.get('analysisVersion'),
            'previousClassificationVersion': old_classification.get('classificationVersion'),
            'candidateClassificationVersion': proposed_classification['classificationVersion'],
            'previousSeverityRubric': old_severity.get('rubricVersion'),
            'candidateSeverityRubric': proposed_severity['rubricVersion'],
            'candidateDifferenceDetected': changed,
            'changeIndicators': changes,
            'methodologicalReferencesIncomplete': incomplete_methodology,
            'previousCandidateMechanisms': old_labels, 'candidateMechanisms': new_labels,
            'previousMechanismContexts': candidate_context(old_classification),
            'candidateMechanismContexts': candidate_context(proposed_classification),
            'previousSeverity': old_level, 'candidateSeverity': proposed_severity.get('level'),
            'previousSeverityDimensions': old_severity.get('dimensions') or {},
            'candidateSeverityDimensions': proposed_severity.get('dimensions') or {},
        })
    items.sort(key=lambda item: (item['priority'], item['incidentId']))
    return {'schemaVersion': '1.0', 'status': 'DRAFT_REVIEW_PLAN', 'sourceRecordsModified': False,
            'assessmentsModified': False, 'automatedApprovalPermitted': False,
            'disclosure': 'Candidates are unverified comparisons, not corrected findings or approved assessments.',
            'recordsConsidered': len(records), 'reviewRequired': len(items), 'skipped': skipped, 'items': items}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='New private JSON file outside the repository')
    args = parser.parse_args()
    output = args.output.resolve()
    if output.is_relative_to(engine.ROOT.resolve()):
        parser.error('Output must be outside the public repository.')
    payload = engine.read_assessments(engine.ANALYSIS_PATH, {'assessments': []})
    records = engine.read_json(engine.STORE_PATH, {'incidents': []}).get('incidents', [])
    result = build_plan(records, payload.get('assessments', []), payload.get('relevanceByIncident'))
    with output.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    print(f"Private review plan created: {result['reviewRequired']} cases require review; no assessments changed.")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
