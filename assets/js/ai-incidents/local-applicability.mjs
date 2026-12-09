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

if (typeof document !== 'undefined') {
  document.querySelectorAll('[data-oof-applicability-check]').forEach(initialize);
}
