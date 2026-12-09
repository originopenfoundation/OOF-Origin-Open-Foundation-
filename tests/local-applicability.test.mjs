import test from 'node:test';
import assert from 'node:assert/strict';
import { assessApplicability, FACTORS } from '../assets/js/ai-incidents/local-applicability.mjs';

test('unknowns and missing source context do not establish applicability', () => {
  assert.equal(assessApplicability(false, {system: 'comparable', mechanism: 'comparable'}).state, 'NOT_ESTABLISHED');
  assert.equal(assessApplicability(true, {}).state, 'NOT_ESTABLISHED');
  assert.equal(assessApplicability(true, {}).missing.length, FACTORS.length);
});

test('similarity is conditional, not a finding of cause or effective control', () => {
  const result = assessApplicability(true, {system: 'comparable', mechanism: 'comparable'});
  assert.equal(result.state, 'CONDITIONAL');
  assert.ok(result.missing.includes('Existing controls'));
});

test('differences require further assessment rather than ruling out relevance', () => {
  const result = assessApplicability(true, {system: 'comparable', mechanism: 'comparable', oversight: 'different'});
  assert.equal(result.state, 'NOT_ESTABLISHED');
  assert.deepEqual(result.different, ['Human oversight']);
});

test('unrecognized responses remain unknown', () => {
  const result = assessApplicability(true, {system: 'true', mechanism: 'comparable'});
  assert.equal(result.state, 'NOT_ESTABLISHED');
  assert.ok(result.missing.includes('System type'));
});
