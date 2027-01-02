"""Fail closed if public assessment files contain private reviewer details."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_ASSESSMENTS = (
    ROOT / 'data/ai-incidents/active-intelligence.json',
    ROOT / 'data/ai-incidents/historical-archive.json',
)
ALLOWED_REVIEW_FIELDS = frozenset({'status', 'reviewedAt', 'reviewer'})


def validate(path: Path) -> None:
    payload = json.loads(path.read_text(encoding='utf-8'))
    assessments = payload.get('assessments')
    if not isinstance(assessments, list):
        raise ValueError(f'{path.name}: assessments must be a list')
    for assessment in assessments:
        if not isinstance(assessment, dict):
            raise ValueError(f'{path.name}: invalid assessment')
        review = assessment.get('humanReview')
        if not isinstance(review, dict):
            raise ValueError(f'{path.name}: missing or invalid human review')
        if set(review) - ALLOWED_REVIEW_FIELDS:
            raise ValueError(f'{path.name}: unknown review fields may contain private data')
        if review.get('reviewer') not in (None, ''):
            raise ValueError(f'{path.name}: reviewer identity must not be public')


def main() -> None:
    for path in PUBLIC_ASSESSMENTS:
        validate(path)
    print('Public assessment reviewer fields passed the limited privacy check.')


if __name__ == '__main__':
    main()
