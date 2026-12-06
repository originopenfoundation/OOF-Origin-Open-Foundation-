const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root = path.join(__dirname, '..');
const read = file => fs.readFileSync(path.join(root, file), 'utf8');

test('EOIR version 2 publishes the revision and preserves the earlier reference', () => {
  const oldPage = 'content/e/eoir-end-to-end-operational-integrity-reference-model.html';
  const newPage = 'content/e/eoir-end-to-end-operational-integrity-reference-model-v2.html';
  const current = read(newPage);
  const old = read(oldPage);
  for (const phrase of ['VERSION 2.0', 'Mandatory Content Preservation', '4.1 Shared, Independent',
    '25.1 Material Change', '30.10 SAGA', '30.11 URAM', '31. Automated Integrity Assessment',
    '32.1 Minimum Necessary Responsibility Administration', '39.1 Version 2.0 Structural Continuity',
    '40.1 Consolidated Final Declaration', 'CANONICAL CLOSING STATEMENT']) {
    assert.ok(current.includes(phrase), phrase);
  }
  assert.ok(current.includes('/' + oldPage));
  assert.ok(old.includes('/' + newPage));
  assert.ok(old.includes('Version:</strong> 1.0'));
  assert.ok(current.includes('OOF-EOIR-End-to-End-Operational-Integrity-Reference-Model.png'));
  assert.ok(read('header.html').includes(newPage));
});
