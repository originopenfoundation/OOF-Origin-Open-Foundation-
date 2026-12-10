import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import vm from 'node:vm';

const script = await readFile(new URL('../assets/js/ai-incidents/assessment-report.js', import.meta.url), 'utf8');

function makeElement(tag) {
  return {
    tag, children: [], textContent: '', hidden: false, disabled: false,
    append(...items) { this.children.push(...items); },
    addEventListener() {},
  };
}

function textContents(element) {
  return [element.textContent, ...element.children.flatMap(textContents)];
}

test('public report uses correct version labels and includes available evidence limits', async () => {
  const status = makeElement('p');
  const content = makeElement('main');
  const print = makeElement('button');
  const elements = {'#report-status': status, '#report-content': content, '#print-report': print};
  const document = {querySelector: key => elements[key], createElement: makeElement, title: ''};
  const record = {id: 'OOF-AII-123456', title: 'Reported incident', sources: [], automatedAnalysis: {
    analysisVersion: 4, architectureRegistryVersion: 'registry-2',
    scenarioReconstruction: {disclosure: 'Reported, not independently verified.'},
    preventionGuidanceReviewReason: 'Guidance requires review.',
    confidenceDimensions: {sourceCorroboration: {disclosure: 'Corroboration not established.'}},
    uncertainties: ['An unresolved uncertainty.'], humanReview: {status: 'Not performed'},
    governanceQuestions: ['What evidence is missing?'], practicalChecklist: ['Review the control.'],
  }};
  const fetch = async () => ({ok: true, json: async () => record});
  vm.runInNewContext(script, {document, location: {search: '?incident=oof-aii-123456'}, URLSearchParams, URL,
    fetch, window: {print() {}}, structuredClone, Object, encodeURIComponent});
  await new Promise(resolve => setImmediate(resolve));
  const text = textContents(content);
  assert.ok(text.includes('Analysis version'));
  assert.ok(text.includes('4'));
  assert.ok(text.includes('Knowledge registry version'));
  assert.ok(text.includes('registry-2'));
  assert.ok(text.includes('Reported, not independently verified.'));
  assert.ok(text.includes('Guidance requires review.'));
  for (const value of ['Corroboration not established.', 'An unresolved uncertainty.', 'Not performed',
    'What evidence is missing?', 'Review the control.']) assert.ok(text.includes(value));
  assert.ok(text.includes('Download the public case data (JSON)'));
  assert.equal(status.hidden, true);
  assert.equal(print.disabled, false);
});
