#!/usr/bin/env python3
"""Prepare reproducible, source-matched incident assessment comparisons.

This tool does not judge analytical correctness. Human ratings and evidence
are needed for that, and output files are deliberately kept outside the repo.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from tools.incident_intelligence_v2 import ANALYSIS_PATH, STORE_PATH, content_hash, immutable_source_view, read_assessments

ROOT = Path(__file__).resolve().parents[1]
CRITERIA = (
    'problem_identification', 'evidence_support', 'unsupported_assertions',
    'causal_reasoning', 'alternative_explanations', 'architecture_relevance',
    'methodological_coverage', 'control_specificity', 'early_warning',
    'verification_usability', 'evidence_requirements', 'residual_risk',
    'regulatory_reference_accuracy', 'false_positive_review',
)
BUILD014_WEIGHTS = {
    'problem_identification': 25,
    'evidence_reliability': 20,
    'practical_prevention': 20,
    'protection_verification': 15,
    'methodological_correctness': 10,
    'scenario_reasoning': 10,
}
CRITICAL_ERROR_TYPES = frozenset({'factual', 'causal', 'methodological'})
HINTS = {
    'autonomous_systems': ('autonomous', 'driverless', 'self-driving'),
    'ai_agents': ('agent', 'agentic'),
    'financial_systems': ('bank', 'financial', 'credit', 'loan'),
    'healthcare': ('health', 'hospital', 'patient', 'medical'),
    'industrial_systems': ('industrial', 'factory', 'manufacturing'),
    'generative_ai': ('generative', 'chatgpt', 'language model', 'deepfake'),
    'cybersecurity': ('cyber', 'malware', 'phishing', 'hacker'),
    'organizational_failures': ('organization', 'company', 'corporate'),
    'near_miss': ('near miss', 'near-miss', 'nearly'),
    'insufficient_evidence': ('unverified', 'alleged', 'reportedly'),
    'contradictory_evidence': ('contradict', 'disputed', 'denied'),
}


def rank(value: str) -> str:
    return hashlib.sha256(('oof-benchmark-2026-12:' + value).encode()).hexdigest()


def build_manifest(records: list[dict], assessments: list[dict], count: int = 30) -> dict:
    if count < 30:
        raise ValueError('At least 30 actual incidents are required')
    by_id = defaultdict(list)
    for assessment in assessments:
        if assessment.get('incidentId') and assessment.get('assessmentIdentity'):
            by_id[assessment['incidentId']].append(assessment)
    eligible = []
    seen_records = set()
    for record in records:
        if record.get('publicationStatus') not in {'Published', 'Monitored'}:
            continue
        incident_id = str(record.get('id') or '')
        if not incident_id or incident_id in seen_records:
            raise ValueError('Public incident identifiers must be present and unique')
        seen_records.add(incident_id)
        source_hash = content_hash(immutable_source_view(record))
        versions = sorted((a for a in by_id[incident_id]
                           if (a.get('evidenceSnapshot') or {}).get('incidentSourceHash') == source_hash),
                          key=lambda a: a.get('analysisVersion', 0))
        if len(versions) < 2 or versions[0]['assessmentIdentity'] == versions[-1]['assessmentIdentity'] or versions[0].get('analysisVersion', 0) >= versions[-1].get('analysisVersion', 0):
            continue
        source_text = ' '.join(str(record.get(field) or '') for field in ('title', 'summary', 'system', 'industry', 'technology')).casefold()
        hints = [name for name, terms in HINTS.items() if any(term in source_text for term in terms)]
        eligible.append({'incidentId': incident_id, 'sourceHash': source_hash, 'coverageHints': hints,
                         'baselineIdentity': versions[0]['assessmentIdentity'],
                         'baselineHash': content_hash(versions[0]),
                         'candidateIdentity': versions[-1]['assessmentIdentity'],
                         'candidateHash': content_hash(versions[-1])})
    if len(eligible) < count:
        raise ValueError(f'Only {len(eligible)} source-matched cases have two assessment versions')
    eligible.sort(key=lambda item: rank(item['incidentId']))
    selected, selected_ids, uncovered = [], set(), set(HINTS)
    while uncovered and len(selected) < count:
        remaining = [row for row in eligible if row['incidentId'] not in selected_ids]
        best = max(remaining, key=lambda row: (len(uncovered.intersection(row['coverageHints'])), -int(rank(row['incidentId']), 16)))
        matched = uncovered.intersection(best['coverageHints'])
        if not matched:
            break
        selected.append(best)
        selected_ids.add(best['incidentId'])
        uncovered.difference_update(matched)
    for row in eligible:
        if len(selected) >= count:
            break
        if row['incidentId'] not in selected_ids:
            selected.append(row)
            selected_ids.add(row['incidentId'])
    heldout = {row['incidentId'] for row in sorted(selected, key=lambda row: rank('heldout:' + row['incidentId']))[:max(1, count // 5)]}
    cases = [{**row, 'split': 'held_out' if row['incidentId'] in heldout else 'development'} for row in selected]
    manifest = {
        'version': 'OOF-INCIDENT-BENCHMARK-1', 'criteria': list(CRITERIA), 'cases': cases,
        'ratingScale': 'For every criterion, 0 means inadequate, 1 means partial, and 2 means well supported; unsupported assertions and false positives receive lower scores.',
        'coverageHintsMissing': sorted(uncovered),
        'limitations': ['Coverage hints are keyword-based and require human confirmation.',
                        'Held-out here means a reserved evaluation subset, not proof that prior model development never saw these cases.',
                        'Same source hash does not establish independent evidence, correct analysis, or equivalent operating conditions.',
                        'Cross-architecture coverage is not established by keyword matching.',
                        'Synthetic, contradictory-evidence and near-miss cases require separate controlled review when not represented.'],
    }
    manifest['manifestHash'] = content_hash(manifest)
    return manifest


def score_reviews(manifest: dict, reviews: list[dict]) -> dict:
    expected_hash = manifest.get('manifestHash')
    if expected_hash != content_hash({key: value for key, value in manifest.items() if key != 'manifestHash'}):
        raise ValueError('Benchmark manifest changed after preparation')
    raw_cases = manifest.get('cases')
    if not isinstance(raw_cases, list) or len(raw_cases) < 30 or manifest.get('criteria') != list(CRITERIA):
        raise ValueError('Benchmark manifest must contain at least 30 cases and the declared criteria')
    cases = {}
    for case in raw_cases:
        if not isinstance(case, dict):
            raise ValueError('Invalid benchmark case')
        incident_id = str(case.get('incidentId') or '')
        if (not incident_id or incident_id in cases or case.get('split') not in {'development', 'held_out'}
                or not case.get('baselineIdentity') or not case.get('candidateIdentity')
                or case['baselineIdentity'] == case['candidateIdentity']
                or any(not re.fullmatch(r'[0-9a-f]{64}', str(case.get(key) or ''))
                       for key in ('sourceHash', 'baselineHash', 'candidateHash'))):
            raise ValueError('Invalid or duplicate frozen benchmark case')
        cases[incident_id] = case
    if {case['split'] for case in cases.values()} != {'development', 'held_out'}:
        raise ValueError('Both development and held-out cases are required')
    if not isinstance(reviews, list):
        raise ValueError('Reviews must be a JSON array')
    seen = set()
    scores = defaultdict(list)
    rating_count = 0
    for review in reviews:
        incident_id = review.get('incidentId')
        if incident_id not in cases or incident_id in seen or not str(review.get('reviewer') or '').strip():
            raise ValueError('Review must identify one known case and a named reviewer')
        if review.get('manifestHash') != expected_hash:
            raise ValueError('Review refers to a different benchmark manifest')
        seen.add(incident_id)
        for criterion, rating in (review.get('criteria') or {}).items():
            if criterion not in CRITERIA or not isinstance(rating, dict):
                raise ValueError('Unknown or invalid review criterion')
            before, after = rating.get('baseline'), rating.get('candidate')
            if type(before) is not int or type(after) is not int or before not in range(3) or after not in range(3):
                raise ValueError('Ratings must be integers from 0 to 2')
            if not str(rating.get('evidence') or '').strip():
                raise ValueError('Each rating requires a rationale or evidence reference')
            scores[(cases[incident_id]['split'], criterion)].append(after - before)
            rating_count += 1
    result = []
    for (split, criterion), values in sorted(scores.items()):
        result.append({'split': split, 'criterion': criterion, 'reviewedPairs': len(values),
                       'meanChange': sum(values) / len(values)})
    return {'manifestHash': expected_hash, 'reviewedCases': len(seen), 'totalCases': len(cases),
            'submittedRatings': rating_count, 'requiredRatings': len(cases) * len(CRITERIA),
            'results': result, 'status': 'INCOMPLETE' if rating_count < len(cases) * len(CRITERIA) else 'RATINGS_SUBMITTED',
            'limitation': 'Scores reflect submitted reviewer judgments; they are not independent certification.'}


def review_material(manifest: dict, incident_id: str, records: list[dict], assessments: list[dict]) -> dict:
    score_reviews(manifest, [])  # Validate the frozen manifest before using it.
    cases = [case for case in manifest['cases'] if case['incidentId'] == incident_id]
    matches = [record for record in records if record.get('id') == incident_id]
    if len(cases) != 1 or len(matches) != 1:
        raise ValueError('Benchmark case is missing or ambiguous')
    case, record = cases[0], matches[0]
    if content_hash(immutable_source_view(record)) != case['sourceHash']:
        raise ValueError('The source record changed; do not compare it as the frozen case')
    by_identity = {assessment['assessmentIdentity']: assessment for assessment in assessments
                   if assessment.get('incidentId') == incident_id and assessment.get('assessmentIdentity')}
    baseline, candidate = by_identity.get(case['baselineIdentity']), by_identity.get(case['candidateIdentity'])
    if not baseline or not candidate or any((item.get('evidenceSnapshot') or {}).get('incidentSourceHash') != case['sourceHash'] for item in (baseline, candidate)):
        raise ValueError('One of the frozen assessments is unavailable or has different evidence')
    if content_hash(baseline) != case.get('baselineHash') or content_hash(candidate) != case.get('candidateHash'):
        raise ValueError('A frozen assessment changed after benchmark preparation')
    return {'manifestHash': manifest['manifestHash'], 'case': case, 'sourceRecord': record,
            'baselineAssessment': baseline, 'candidateAssessment': candidate,
            'limitation': 'Version labels are visible. Reviewers must check cited sources and state uncertainty; no rating is generated automatically.'}


def score_build014_reviews(manifest: dict, reviews: list[dict]) -> dict:
    """Summarize submitted judgments; missing judgments never become scores."""
    score_reviews(manifest, [])
    if not isinstance(reviews, list):
        raise ValueError('Reviews must be a JSON array')
    cases = {case['incidentId']: case for case in manifest['cases']}
    seen = set()
    totals = defaultdict(lambda: {'baseline': 0.0, 'candidate': 0.0, 'rated': 0})
    errors = defaultdict(lambda: {'baseline': 0, 'candidate': 0})
    for review in reviews:
        if not isinstance(review, dict):
            raise ValueError('Review must be an object')
        incident_id = review.get('incidentId')
        if (incident_id not in cases or incident_id in seen
                or review.get('manifestHash') != manifest['manifestHash']
                or not str(review.get('reviewer') or '').strip()):
            raise ValueError('Review must identify one frozen case, manifest and named reviewer')
        seen.add(incident_id)
        ratings = review.get('build014Ratings')
        critical = review.get('criticalErrors')
        if not isinstance(ratings, dict) or set(ratings) != set(BUILD014_WEIGHTS):
            raise ValueError('Each case requires all six Build 014 ratings')
        if not isinstance(critical, dict) or set(critical) != {'baseline', 'candidate'}:
            raise ValueError('Critical errors must be explicitly assessed for both versions')
        split = cases[incident_id]['split']
        for category, weight in BUILD014_WEIGHTS.items():
            rating = ratings[category]
            if not isinstance(rating, dict) or not str(rating.get('evidence') or '').strip():
                raise ValueError('Every rating requires supporting evidence or rationale')
            for version in ('baseline', 'candidate'):
                value = rating.get(version)
                if type(value) is not int or value not in range(3):
                    raise ValueError('Ratings must be integers from 0 to 2')
                totals[split][version] += weight * value / 2
        for version in ('baseline', 'candidate'):
            findings = critical[version]
            if not isinstance(findings, list):
                raise ValueError('Critical errors must be lists, including an empty list when none were found')
            for finding in findings:
                if (not isinstance(finding, dict) or finding.get('type') not in CRITICAL_ERROR_TYPES
                        or not str(finding.get('evidence') or '').strip()):
                    raise ValueError('Critical errors require a valid type and supporting evidence')
            errors[split][version] += len(findings)
        totals[split]['rated'] += 1
    result = {}
    for split in ('development', 'held_out'):
        expected = sum(case['split'] == split for case in cases.values())
        rated = totals[split]['rated']
        complete = rated == expected and expected > 0
        result[split] = {
            'reviewedCases': rated, 'totalCases': expected,
            'baselineScore': round(totals[split]['baseline'] / rated, 2) if complete else None,
            'candidateScore': round(totals[split]['candidate'] / rated, 2) if complete else None,
            'baselineCriticalErrors': errors[split]['baseline'],
            'candidateCriticalErrors': errors[split]['candidate'],
            'criticalErrorGate': ('FAIL' if errors[split]['candidate'] else 'NO_ERRORS_REPORTED') if complete else 'INCOMPLETE',
        }
    return {'manifestHash': manifest['manifestHash'], 'weights': BUILD014_WEIGHTS,
            'reviewedCases': len(seen), 'totalCases': len(cases), 'splits': result,
            'status': 'RATINGS_SUBMITTED' if len(seen) == len(cases) else 'INCOMPLETE',
            'limitation': 'Submitted reviewer judgments are not independently validated; no aggregate score or absence of critical errors proves correctness, independence, acceptance, or certification.'}


def build_review_pack(manifest: dict, records: list[dict], assessments: list[dict]) -> dict:
    materials = [review_material(manifest, case['incidentId'], records, assessments)
                 for case in manifest['cases']]
    return {'manifestHash': manifest['manifestHash'], 'weights': BUILD014_WEIGHTS,
            'cases': materials,
            'limitation': 'Unblinded review material, not benchmark results. Protect the file and independently verify each claim and source. The held-out split is disclosed and is not guaranteed unseen.'}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('prepare', 'show-case', 'review-pack', 'score', 'score-build014'))
    parser.add_argument('--manifest', required=True, type=Path)
    parser.add_argument('--reviews', type=Path)
    parser.add_argument('--incident')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.command == 'prepare':
        target = args.manifest.resolve()
        if target.is_relative_to(ROOT.resolve()) or target.exists():
            raise ValueError('Use a new private manifest path outside the website repository')
        records = json.loads(STORE_PATH.read_text(encoding='utf-8')).get('incidents', [])
        manifest = build_manifest(records, read_assessments(ANALYSIS_PATH, {}).get('assessments', []))
        with target.open('x', encoding='utf-8', newline='\n') as output:
            output.write(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
        print(json.dumps({'cases': len(manifest['cases']), 'splits': dict(Counter(case['split'] for case in manifest['cases'])),
                          'coverageHintsMissing': manifest['coverageHintsMissing'], 'manifestHash': manifest['manifestHash']}))
    elif args.command == 'show-case':
        if not args.incident:
            parser.error('show-case requires --incident')
        manifest = json.loads(args.manifest.read_text(encoding='utf-8'))
        records = json.loads(STORE_PATH.read_text(encoding='utf-8')).get('incidents', [])
        assessments = read_assessments(ANALYSIS_PATH, {}).get('assessments', [])
        print(json.dumps(review_material(manifest, args.incident, records, assessments), ensure_ascii=False, indent=2))
    elif args.command == 'review-pack':
        if not args.output:
            parser.error('review-pack requires --output')
        target = args.output.resolve()
        if target.is_relative_to(ROOT.resolve()) or target.exists():
            raise ValueError('Use a new private output path outside the website repository')
        manifest = json.loads(args.manifest.read_text(encoding='utf-8'))
        records = json.loads(STORE_PATH.read_text(encoding='utf-8')).get('incidents', [])
        assessments = read_assessments(ANALYSIS_PATH, {}).get('assessments', [])
        pack = build_review_pack(manifest, records, assessments)
        with target.open('x', encoding='utf-8', newline='\n') as output:
            output.write(json.dumps(pack, ensure_ascii=False, indent=2) + '\n')
        print(json.dumps({'cases': len(pack['cases']), 'manifestHash': pack['manifestHash'], 'status': 'UNREVIEWED'}))
    else:
        if not args.reviews:
            parser.error('score requires --reviews')
        manifest = json.loads(args.manifest.read_text(encoding='utf-8'))
        reviews = json.loads(args.reviews.read_text(encoding='utf-8'))
        scorer = score_build014_reviews if args.command == 'score-build014' else score_reviews
        print(json.dumps(scorer(manifest, reviews), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
