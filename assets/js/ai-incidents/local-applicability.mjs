export const FACTORS = [
  ['system', 'System type'],
  ['mechanism', 'Candidate failure mechanism'],
  ['environment', 'Operating environment'],
  ['industry', 'Industry'],
  ['configuration', 'Deployment configuration'],
  ['automation', 'Automation level'],
  ['authority', 'Authority boundaries'],
  ['oversight', 'Human oversight'],
  ['dependencies', 'External dependencies'],
  ['controls', 'Existing controls'],
];

export function assessApplicability(sourceAvailable, selections) {
  const missing = FACTORS.filter(([key]) => !['comparable', 'different'].includes(selections[key])).map(([, label]) => label);
  const different = FACTORS.filter(([key]) => selections[key] === 'different').map(([, label]) => label);
  let state = 'NOT_ESTABLISHED';
  if (sourceAvailable && selections.system === 'comparable' && selections.mechanism === 'comparable' && !different.length) {
    state = 'CONDITIONAL';
  }
  return {state, missing, different};
}

function initialize(root) {
  const controls = root.querySelector('[data-applicability-controls]');
  const result = root.querySelector('[data-applicability-result]');
  const sourceAvailable = root.dataset.sourceContext === 'available';
  if (!controls || !result) return;
  const selections = {};
  const update = () => {
    const assessment = assessApplicability(sourceAvailable, selections);
    const headline = assessment.state === 'CONDITIONAL'
      ? 'Conditional relevance indicated by your selections; not independently verified.'
      : 'Applicability is not established by the available source and selections.';
    const sourceNotice = sourceAvailable ? '' : ' The source record does not establish a usable candidate context, or a dispute requires review.';
    const differences = assessment.different.length ? ` Differences to review: ${assessment.different.join(', ')}.` : '';
    const missing = assessment.missing.length ? ` Unknown: ${assessment.missing.join(', ')}.` : '';
    result.textContent = `${headline}${sourceNotice}${differences}${missing} Similarity does not establish a cause, a control gap, or effective protection.`;
  };
  for (const [key, label] of FACTORS) {
    const wrapper = document.createElement('label');
    wrapper.textContent = label;
    const select = document.createElement('select');
    select.name = key;
    for (const [value, caption] of [['', 'Unknown'], ['comparable', 'Comparable'], ['different', 'Different']]) {
      const option = document.createElement('option');
      option.value = value;
      option.textContent = caption;
      select.append(option);
    }
    select.addEventListener('change', () => { selections[key] = select.value; update(); });
    wrapper.append(select);
    controls.append(wrapper);
  }
  update();
}

// A selected perspective is not an inferred classification of the incident.
export const profiles = [
  ['Vehicles & Transportation', 'vehicle operation', 'sensor configuration and driving mode', 'time-aligned telemetry and operator reports', 'road conditions and handover limits', 'a safe fallback when sensors disagree', 'a controlled simulation of a missed handover'],
  ['Industrial Production', 'machine operation', 'controller revision and interlock state', 'maintenance records and machine logs', 'operator access and production mode', 'an independent stop mechanism', 'an isolated safety interlock test'],
  ['Cybersecurity', 'security event', 'affected product, version and patch level', 'vendor advisories, applicable CVE and CWE references and dated risk scores', 'exposure and compensating controls', 'the vendor-approved mitigation', 'a configuration and patch compliance check'],
  ['Internet & Digital Platforms', 'platform interaction', 'ranking and moderation settings', 'policy history and moderation decisions', 'audience and distribution channels', 'a human appeal path', 'a replay of a disputed moderation decision'],
  ['AI Systems & Autonomous Agents', 'agent action', 'model version, delegated authority and tool scope', 'authorization records and execution traces', 'available tools and downstream permissions', 'approval before consequential actions', 'a simulated out-of-scope request with no external effect'],
  ['Business & Enterprise', 'business process', 'workflow rules and approval roles', 'approval logs and reconciled outcomes', 'delegation limits and process dependencies', 'independent approval for exceptions', 'a synthetic exception routed to a second reviewer'],
  ['Healthcare', 'clinical decision', 'device configuration and model indication', 'de-identified validation evidence and clinical review', 'patient population and intended use', 'qualified clinical escalation', 'a supervised evaluation on validated test cases'],
  ['Finance & Banking', 'financial decision', 'transaction limits and decision rules', 'reconciled ledgers and decision history', 'account permissions and payment context', 'dual authorization', 'a sandbox transaction above the approval threshold'],
  ['Energy & Critical Infrastructure', 'service interruption', 'capacity, redundancy and control mode', 'outage timelines and load records', 'shared dependencies and reserve margins', 'an independent continuity plan', 'a simulated loss of a supply path'],
  ['Education & Research', 'assessment or research result', 'scoring model and dataset provenance', 'original submissions and independent evaluations', 'course criteria and population differences', 'manual reassessment for contested results', 'a blind comparison with independent scoring'],
  ['Government & Public Institutions', 'public service decision', 'eligibility rules and decision authority', 'decision history and appeal outcomes', 'jurisdiction and affected population', 'an accountable review channel', 'a synthetic appeal through final resolution'],
  ['Personal & Consumer Safety', 'consumer interaction', 'product settings and data permissions', 'redacted complaints and consent history', 'usage context and vulnerable users', 'a user-controlled opt-out', 'a test account with consent withdrawn'],
  ['Environment & Agriculture', 'environmental impact', 'sensor calibration and automation thresholds', 'field measurements and weather records', 'local conditions and seasonal variation', 'manual override for abnormal readings', 'a simulated sensor drift against a reference measurement'],
];

export function attachProfile(root) {
  const sections = root.querySelectorAll(':scope > details');
  if (sections.length !== 6 || root.querySelector('[data-domain-profile]')) return;
  const label = document.createElement('label');
  label.textContent = 'Review perspective ';
  const select = document.createElement('select');
  select.dataset.domainProfile = '';
  select.style.maxWidth = '100%';
  select.add(new Option('General', ''));
  profiles.forEach(([name], i) => select.add(new Option(name, String(i))));
  label.append(select);
  sections[0].before(label);
  const prompts = ['What changed during the', 'Which sources document the', 'Does the interpretation agree with the available',
    'How similar are the', 'Could the risk be reduced by', 'What evidence would demonstrate a safe outcome in'];
  select.addEventListener('change', () => {
    const profile = profiles[select.value];
    sections.forEach((section, i) => {
      section.querySelector('[data-review-question]')?.remove();
      if (!profile) return;
      const question = document.createElement('p');
      question.dataset.reviewQuestion = '';
      question.textContent = 'Review question: ' + prompts[i] + ' ' + profile[i + 1] + '?';
      section.append(question);
    });
  });
}

if (typeof document !== 'undefined') {
  document.querySelectorAll('.oof-universal-intelligence').forEach(attachProfile);
  document.querySelectorAll('[data-oof-applicability-check]').forEach(initialize);
}
