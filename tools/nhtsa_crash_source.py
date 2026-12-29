"""Read redacted NHTSA SGO crash reports as review leads, not verified causes.

No raw report, vehicle identifier, narrative, precise location, or personal
information is persisted. Publication and cross-source identity are separate
review decisions.
"""
from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from urllib.parse import urlparse
from urllib.request import Request, urlopen

ROOT = 'https://static.nhtsa.gov/odi/ffdd/sgo-2021-01/'
FILES = {
    'ADS': 'SGO-2021-01_Incident_Reports_ADS.csv',
    'ADAS': 'SGO-2021-01_Incident_Reports_ADAS.csv',
    'OTHER': 'SGO-2021-01_Incident_Reports_OTHER.csv',
}
MAX_BYTES = 32 * 1024 * 1024
ID = re.compile(r'^[A-Za-z0-9-]{1,80}$')
REQUIRED = {'Report ID', 'Report Version', 'Same Incident ID', 'Engagement Status'}


def fetch_csv(kind: str) -> bytes:
    filename = FILES[kind]
    url = ROOT + filename
    request = Request(url, headers={'User-Agent': 'OOF-Incident-Review/1.0', 'Accept': 'text/csv'})
    with urlopen(request, timeout=30) as response:
        final = urlparse(response.geturl())
        if response.status != 200 or final.scheme != 'https' or final.netloc != 'static.nhtsa.gov' or final.path != urlparse(url).path:
            raise ValueError('Unexpected NHTSA source or redirect')
        payload = response.read(MAX_BYTES + 1)
    if len(payload) > MAX_BYTES:
        raise ValueError('NHTSA data exceeds size limit')
    return payload


def collect_leads(datasets: dict[str, bytes]) -> dict:
    grouped = defaultdict(list)
    versions = defaultdict(list)
    unavailable_identity = 0
    report_count = 0
    for kind, raw in datasets.items():
        if kind not in FILES or len(raw) > MAX_BYTES:
            raise ValueError('Unapproved NHTSA dataset')
        reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
        if not reader.fieldnames or not REQUIRED.issubset(reader.fieldnames):
            raise ValueError('NHTSA dataset schema changed')
        for row in reader:
            report_count += 1
            same_id = (row.get('Same Incident ID') or '').strip()
            report_id = (row.get('Report ID') or '').strip()
            if not ID.fullmatch(same_id) or not ID.fullmatch(report_id):
                unavailable_identity += 1
            if not ID.fullmatch(report_id):
                continue
            status = (row.get('Engagement Status') or '').strip()
            version = (row.get('Report Version') or '').strip()
            versions[(kind, report_id)].append({
                'incidentId': same_id if ID.fullmatch(same_id) else None,
                'version': int(version) if version.isascii() and version.isdigit() and len(version) <= 9 else None,
                'reportId': report_id, 'kind': kind,
                'engagement': status if status in ('Verified Engaged', 'Alleged Engaged', 'Verified Not Engaged') else 'Unknown',
            })
    superseded = 0
    for entries in versions.values():
        # If any version is unknown, retaining every candidate is safer than
        # assuming which report supersedes another.
        latest = max((entry['version'] for entry in entries), default=None) if all(entry['version'] is not None for entry in entries) else None
        for entry in entries:
            if latest is not None and entry['version'] < latest:
                superseded += 1
                continue
            if entry['incidentId'] is not None:
                grouped[entry['incidentId']].append(entry)
    leads = []
    for incident_id, reports in sorted(grouped.items()):
        eligible = any(report['engagement'] in ('Verified Engaged', 'Alleged Engaged') for report in reports)
        leads.append({
            'sourceId': 'nhtsa-sgo:' + incident_id,
            'source': 'NHTSA Standing General Order on Crash Reporting',
            'sourceUrl': 'https://www.nhtsa.gov/laws-regulations/standing-general-order-crash-reporting',
            'datasetUrls': [ROOT + FILES[kind] for kind in sorted({r['kind'] for r in reports})],
            'reportIds': sorted({r['reportId'] for r in reports}),
            'automationTypes': sorted({r['kind'] for r in reports}),
            'reportedEngagement': sorted({r['engagement'] for r in reports}),
            'eligibility': 'REVIEW_REQUIRED' if eligible else 'INSUFFICIENT_ENGAGEMENT_EVIDENCE',
            'limitations': 'Reports may be incomplete or unverified. Reported engagement does not establish cause, fault, or independent corroboration. Same Incident ID may itself be incomplete or inaccurate.',
        })
    return {'reports': report_count, 'incidents': len(leads), 'missingIdentityReports': unavailable_identity,
            'supersededReports': superseded, 'leads': leads}


if __name__ == '__main__':
    result = collect_leads({kind: fetch_csv(kind) for kind in FILES})
    print(f"NHTSA source check: {result['reports']} reports, {result['incidents']} incident identifiers, {result['missingIdentityReports']} reports lacking a usable identity. Review leads are not published.")
