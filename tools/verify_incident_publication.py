#!/usr/bin/env python3
"""Check that representative live incident artifacts match a validated release."""
import argparse
import hashlib
import json
from pathlib import Path
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'data/ai-incidents/public/release-manifest.json'
BASE = 'https://originopenfoundation.org/'
MAX_BYTES = 16 * 1024 * 1024
CHECKED = ('data/ai-incidents/public/summary.json', 'data/ai-incidents/public/incident-index.json')


def retrieve(path):
    url = BASE + path
    request = urllib.request.Request(url, headers={'Cache-Control': 'no-cache', 'User-Agent': 'OOF-incident-publication-check/1.0'})
    with urllib.request.urlopen(request, timeout=15) as response:
        if response.status != 200 or response.geturl() != url:
            raise ValueError('Unexpected public response or redirect')
        data = response.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError('Public artifact exceeds size limit')
        return data


def matches(expected, fetch=retrieve):
    actual = json.loads(fetch('data/ai-incidents/public/release-manifest.json'))
    if not isinstance(actual, dict) or not expected.get('datasetVersion') or actual.get('datasetVersion') != expected['datasetVersion']:
        return False
    hashes = expected.get('artifactsSha256') or {}
    for path in CHECKED:
        if path not in hashes:
            return False
        content = fetch(path).replace(b'\r\n', b'\n')
        if hashlib.sha256(content).hexdigest() != hashes[path]:
            return False
    return True


def verify(manifest=MANIFEST, max_wait=900, interval=10):
    if max_wait < 0 or interval < 1:
        raise ValueError('Invalid verification timing')
    expected = json.loads(manifest.read_text(encoding='utf-8'))
    deadline = time.monotonic() + max_wait
    while True:
        try:
            if matches(expected):
                print('Live release manifest, summary and index match the validated release.')
                return True
        except (OSError, ValueError, TypeError, urllib.error.URLError):
            pass
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            print('Live incident release did not match within the allowed time.')
            return False
        time.sleep(min(interval, remaining))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--max-wait', type=int, default=900)
    args = parser.parse_args()
    raise SystemExit(0 if verify(max_wait=args.max_wait) else 1)
