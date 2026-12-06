'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');

test('independent collector only accepts bounded categorical data from allowed origins', async () => {
  const { createCollector } = await import('../../supabase/functions/oof-analytics/core.mjs');
  const recorded = [];
  const collector = createCollector({ storage: { record: async value => recorded.push(value) },
    catalog: async () => new Map([['GOA', 'architecture']]) });
  const event = { event: 'page_view', content: 'architecture', contentId: 'GOA', source: 'google', language: 'en' };
  const send = (body, origin = 'https://originopenfoundation.org') => collector(new Request('https://example.org/event', {
    method: 'POST', headers: { origin, 'content-type': 'application/json' }, body: typeof body === 'string' ? body : JSON.stringify(body),
  }));
  const ok = await send(event);
  assert.equal(ok.status, 202);
  assert.equal(ok.headers.get('set-cookie'), null);
  assert.deepEqual(recorded, [event]);
  assert.equal((await send({ ...event, query: 'private text' })).status, 400);
  assert.equal((await send({ ...event, contentId: 'invented' })).status, 400);
  assert.equal((await send(event, 'https://evil.example')).status, 403);
  assert.equal((await send('{'.repeat(1100))).status, 400);
  assert.equal((await send('{')).status, 400);
  const protectedCollector = createCollector({ storage: { record: async value => recorded.push(value) },
    catalog: async () => new Map([['GOA', 'architecture']]), authorize: async () => false });
  assert.equal((await protectedCollector(new Request('https://example.org/event', { method: 'POST',
    headers: { origin: 'https://originopenfoundation.org', 'content-type': 'application/json' }, body: JSON.stringify(event) }))).status, 403);
  const unavailable = createCollector({ storage: { record: async () => { throw Error('offline'); } }, catalog: async () => new Map() });
  assert.equal((await unavailable(new Request('https://example.org/event', { method: 'POST',
    headers: { origin: 'https://originopenfoundation.org', 'content-type': 'application/json' },
    body: JSON.stringify({ ...event, contentId: undefined }) }))).status, 503);
});

test('collector accepts only bounded country codes after authorization', async () => {
  const { createCollector } = await import('../../supabase/functions/oof-analytics/core.mjs');
  const countries = [];
  const collector = createCollector({ storage: { record: async (_, country) => countries.push(country) },
    catalog: async () => new Map(), authorize: async request => request.headers.get('x-oof-proxy-token') === 'trusted' });
  const send = (country, token = 'trusted') => collector(new Request('https://example.org/event', { method: 'POST',
    headers: { origin: 'https://originopenfoundation.org', 'content-type': 'application/json', 'x-oof-country': country, 'x-oof-proxy-token': token },
    body: JSON.stringify({ event: 'page_view', content: 'home', source: 'direct_or_unknown', language: 'en' }) }));
  assert.equal((await send('SK')).status, 202);
  assert.equal((await send('sk')).status, 202);
  assert.equal((await send('XX')).status, 202);
  assert.equal((await send('US', 'untrusted')).status, 403);
  assert.deepEqual(countries, ['SK', null, null]);
});

test('health check requires proxy authentication and never records an event', async () => {
  const { createCollector } = await import('../../supabase/functions/oof-analytics/core.mjs');
  let records = 0;
  const options = { storage: { health: async () => true, record: async () => { records++; } }, catalog: async () => new Map() };
  const make = () => new Request('https://example.org/event', { method: 'HEAD', headers: { origin: 'https://originopenfoundation.org' } });
  assert.equal((await createCollector({ ...options, authorize: async () => false })(make())).status, 403);
  assert.equal((await createCollector({ ...options, authorize: async () => true })(make())).status, 204);
  assert.equal(records, 0);
});
