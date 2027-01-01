"""Lightweight checks between full incident synchronizations."""
from datetime import date, datetime, timezone
from html.parser import HTMLParser
import os
import re
import urllib.request
import xml.etree.ElementTree as ET

try:
    from tools import ai_incidents as ai
except ModuleNotFoundError:
    import ai_incidents as ai


def fetch(path):
    url = 'https://incidentdatabase.ai' + path
    with urllib.request.urlopen(url, timeout=15) as response:
        if response.geturl().rstrip('/') != url.rstrip('/'):
            raise ValueError('Unexpected AIID redirect')
        data = response.read(4_000_001)
        if len(data) > 4_000_000:
            raise ValueError('Oversized AIID response')
        return data


class Citation(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = self.summary = self.day = self.field = ''
        self.reports = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'title':
            self.field = 'title'
        if attrs.get('data-testid') == 'Incident Date':
            self.field = 'day'
        if tag == 'meta' and attrs.get('name') == 'description':
            self.summary = attrs.get('content') or ''
        if attrs.get('data-testid') == 'incident-report-card':
            self.reports.add(attrs.get('id'))

    def handle_endtag(self, tag):
        self.field = ''

    def handle_data(self, data):
        if self.field:
            setattr(self, self.field, getattr(self, self.field) + data)


def rss_candidates(known):
    feed = ET.fromstring(fetch('/rss.xml'))
    refs = {}
    for item in feed.findall('./channel/item'):
        match = re.search(r'https://incidentdatabase\.ai/cite/(\d{1,9})/?#r?(\d+)', item.findtext('description') or '')
        if match:
            refs.setdefault(match[1], set()).add('r' + match[2])
    if not refs:
        raise ValueError('No recognizable AIID references')
    for number, reports in refs.items():
        if 'aiid:' + number in known:
            continue
        page = Citation()
        try:
            page.feed(fetch('/cite/' + number).decode())
            prefix = f'Incident {number}: '
            if not (page.title.startswith(prefix) and page.summary and reports & page.reports):
                raise ValueError('Unmatched report')
            date_text = page.day.strip()
            day = date.fromisoformat(date_text) if date_text else None
            if day and day > datetime.now(timezone.utc).date():
                raise ValueError('Future incident')
            record = ai.AIIDWeeklyExcelAdapter().normalize({
                'Incident ID': number, 'title': page.title[len(prefix):],
                'description': page.summary, 'date': day.isoformat() if day else None})
            record['sources'][0]['sourceType'] = 'AIID RSS and incident citation'
            # The feed and citation are one publisher, not two independent accounts.
            record.update(sourceReviewRequired=True, publicationStatus='Pending Review',
                          verificationState='Pending Review', evidenceConfidence='Unverified')
            yield record
        except (OSError, ValueError, KeyError) as error:
            print(f'::warning::AIID {number} held: {type(error).__name__}')


def has_unseen_record(adapter, known):
    rejected = 0
    found = False
    for row in adapter.fetch_new_records(None):
        try:
            source_id = adapter.normalize(row)['sources'][0]['sourceId']
            if not isinstance(source_id, str) or not source_id:
                raise ValueError('Missing source identity')
            if source_id not in known:
                found = True
                break
        except (ValueError, TypeError, KeyError, IndexError):
            rejected += 1
    if rejected:
        print(f'::warning::{adapter.name}: {rejected} malformed records skipped during source check')
    return found


def check():
    payload = ai.read_json(ai.CANDIDATE_QUEUE_PATH, {})
    queue = payload['candidates']
    existing = ai.FileIncidentRepository().list()
    known = {s['sourceId'] for r in existing + [i['record'] for i in queue]
             for s in r['sources'] if s.get('sourceId')}
    known.update(event['sourceId'] for event in payload.get('sourceReviewHistory', [])
                 if event.get('decision') == 'reject')
    sync = ai.read_json(ai.SYNC_STATE_PATH, {})
    state = sync['sources']
    reasons = []
    now = datetime.now(timezone.utc)
    if now.hour >= 2 and (sync.get('lastDailySummary') or {}).get('createdAt', '')[:10] != now.date().isoformat():
        reasons.append('daily maintenance')
    if any(i['candidateKind'] in ('new', 'source-change') for i in queue):
        reasons.append('ready queue')
    for adapter in (ai.AIIDWeeklyExcelAdapter(), ai.OECDIncidentAdapter(), ai.DiddledByAIAdapter()):
        try:
            if isinstance(adapter, ai.AIIDWeeklyExcelAdapter):
                changed = adapter._latest_snapshot_url() != state.get(adapter.name, {}).get('snapshotUrl')
            else:
                changed = has_unseen_record(adapter, known)
            if changed:
                reasons.append(adapter.name)
        except Exception as error:
            print(f'::warning::{adapter.name} unavailable: {type(error).__name__}')
    try:
        leads = list(rss_candidates(known))
        if leads:
            ai.queue_candidates(leads, existing)
            reasons.append(f'{len(leads)} AIID leads for review')
    except (OSError, ValueError, ET.ParseError) as error:
        print(f'::warning::RSS unavailable: {type(error).__name__}')
    return reasons


if __name__ == '__main__':
    ai.require_private_state(ai.ROOT)
    reasons = check()
    print(', '.join(reasons) or 'No new source IDs or ready candidates')
    if os.getenv('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as output:
            print('sync=' + str(bool(reasons)).lower(), file=output)
