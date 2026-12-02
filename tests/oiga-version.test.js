const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.join(__dirname, '..');
const read = file => fs.readFileSync(path.join(root, file), 'utf8');

test('superseded OIGA address redirects to the final version', () => {
  const old = read('content/oiga/architecture-original.html');
  assert.match(old, /http-equiv="refresh"[^>]*\/content\/oiga\/architecture-v2\.html/i);
  assert.match(old, /name="robots" content="noindex, follow"/);
  assert.match(read('tools/build_ai_compatibility.py'), /"content\/oiga\/architecture-original\.html": "content\/oiga\/architecture-v2\.html"/);
  assert.doesNotMatch(old, /Earlier Version/);
  const current = read('content/oiga/architecture-v2.html');
  assert.match(current, /<h1[^>]*>[^<]*Final 2\.0<\/h1>/);
  assert.match(current, /OIGA™ provides the common methodological structure/);
});

test('navigation and discovery no longer promote the superseded version', () => {
  for (const file of ['content/oiga/index.html', 'oof-site-index.html', 'search-index.json', 'sitemap.xml']) {
    assert.doesNotMatch(read(file), /content\/oiga\/architecture-original\.html/);
  }
  const search = JSON.parse(read('search-index.json'));
  assert.ok(search.some(item => item.url === 'content/oiga/architecture-v2.html'));
});
