import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import vm from 'node:vm';

const script = await readFile(new URL('../assets/js/site-search-worker.js', import.meta.url), 'utf8');

function worker(fetch) {
  let handler;
  const messages = [];
  const self = {addEventListener: (_name, callback) => { handler = callback; }, postMessage: value => messages.push(value)};
  vm.runInNewContext(script, {self, fetch, Response, URL, setTimeout});
  return {send: data => handler({data}), messages};
}

const indexUrl = 'https://example.test/search-index.json';
const records = [{title: 'Example', url: 'example.html', text: 'Complete text with a unique tail phrase.'}];

test('complete index is revalidated and preserves deep text search', async () => {
  const calls = [];
  const fetch = async (url, options) => {
    calls.push([url, options.cache]);
    return new Response(JSON.stringify(records));
  };
  const w = worker(fetch);
  await w.send({type: 'init', indexUrl});
  await w.send({type: 'search', query: 'tail phrase', requestId: 1, resultsId: 'results'});
  assert.equal(w.messages.at(-1).matches[0].url, 'example.html');
  assert.equal(calls[0][0], indexUrl);
  assert.equal(calls[0][1], 'no-cache');
});

test('an unavailable index reports an error', async () => {
  const w = worker(async () => new Response('unavailable', {status: 404}));
  await w.send({type: 'init', indexUrl});
  assert.equal(w.messages.at(-1).type, 'error');
});

test('title ranking and normalized excerpts are preserved', async () => {
  const data = [{title: 'Other', url: 'a', text: 'early text\n  TARGET phrase'},
                {title: 'Target guide', url: 'b', text: 'unrelated'}];
  const w = worker(async () => new Response(JSON.stringify(data)));
  await w.send({type: 'init', indexUrl});
  await w.send({type: 'search', query: 'target', requestId: 1, resultsId: 'r'});
  assert.equal(w.messages.at(-1).matches[0].url, 'b');
  assert.ok(w.messages.at(-1).matches[1].excerpt.includes('early text TARGET phrase'));
});

test('newer or cancelled requests suppress stale results', async () => {
  const many = Array.from({length: 200}, (_, i) => ({title: `Item ${i}`, url: `${i}.html`, text: 'matching'}));
  const w = worker(async () => new Response(JSON.stringify(many)));
  await w.send({type: 'init', indexUrl});
  const old = w.send({type: 'search', query: 'matching', requestId: 1, resultsId: 'r'});
  await w.send({type: 'cancel', requestId: 2, resultsId: 'r'});
  await old;
  assert.equal(w.messages.filter(message => message.type === 'results').length, 0);
  await w.send({type: 'search', query: 'matching', requestId: 3, resultsId: 'r'});
  assert.equal(w.messages.at(-1).requestId, 3);
});
