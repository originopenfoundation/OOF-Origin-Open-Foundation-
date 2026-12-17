const status = document.querySelector('#report-status');
const content = document.querySelector('#report-content');
const printButton = document.querySelector('#print-report');
const slug = new URLSearchParams(location.search).get('incident') || '';

const node = (tag, text) => {
  const result = document.createElement(tag);
  if (text !== undefined) result.textContent = String(text);
  return result;
};
const label = key => key.replace(/([a-z0-9])([A-Z])/g, '$1 $2').replace(/([A-Z]+)([A-Z][a-z])/g, '$1 $2');
const isEmpty = value => value == null || value === '' || (Array.isArray(value) && !value.length) ||
  (typeof value === 'object' && !Array.isArray(value) && !Object.keys(value).length);

function renderValue(value) {
  if (isEmpty(value)) return node('span', 'Not available in the public assessment.');
  if (Array.isArray(value)) {
    const list = node('ul');
    value.forEach(item => { const li = node('li'); li.append(renderValue(item)); list.append(li); });
    return list;
  }
  if (typeof value === 'object') {
    const list = node('dl');
    list.className = 'report-fields';
    Object.entries(value).forEach(([key, item]) => {
      const dt = node('dt', label(key));
      const dd = node('dd');
      dd.append(renderValue(item));
      list.append(dt, dd);
    });
    return list;
  }
  if (typeof value === 'string' && /^https?:\/\//i.test(value)) {
    try {
      const url = new URL(value);
      if (['http:', 'https:'].includes(url.protocol)) {
        const link = node('a', value);
        link.href = url.href;
        link.rel = 'noopener noreferrer';
        return link;
      }
    } catch { /* Display malformed values as text. */ }
  }
  return node('span', typeof value === 'boolean' ? (value ? 'Yes' : 'No') : value);
}

function section(title, fields) {
  const wrapper = node('section');
  wrapper.className = 'report-section';
  wrapper.append(node('h2', title));
  for (const [heading, value] of fields) {
    const entry = node('div');
    entry.className = 'report-entry';
    entry.append(node('h3', heading), renderValue(value));
    wrapper.append(entry);
  }
  content.append(wrapper);
}

function renderReport(record) {
  const assessment = record.automatedAnalysis || {};
  const prevention = assessment.preventionGuidance || {};
  const originalEvidence = assessment.evidenceSnapshot;
  const legacyIndependence = originalEvidence?.sources?.some(source => !Object.hasOwn(source, 'independenceState'));
  let reportEvidence = originalEvidence;
  let reportGaps = assessment.evidenceGaps;
  if (legacyIndependence) {
    reportEvidence = structuredClone(originalEvidence);
    for (const source of reportEvidence.sources) {
      if (!Object.hasOwn(source, 'independenceState')) {
        delete source.independenceKey;
        source.independenceState = 'Not established in this legacy assessment';
      }
    }
    if (reportEvidence.corroboration) {
      reportEvidence.corroboration.independentSourceCount = null;
      reportEvidence.corroboration.status = 'Independence and corroboration not established in this legacy assessment';
    }
    reportEvidence.displayLimitation = 'Legacy publisher grouping is not proof of independence. The JSON export contains the public case data, not necessarily the original stored assessment.';
    reportGaps = (assessment.evidenceGaps || []).map(gap =>
      typeof gap === 'string' && /independent source group/i.test(gap)
        ? 'Source independence and corroboration require review.' : gap);
  }
  document.title = `${record.id} incident assessment | OOF`;
  content.append(node('h2', record.title || 'Untitled incident'), node('p', record.id));
  const hasContext = assessment.analysisStatus === 'AUTOMATED_ANALYSIS_AVAILABLE' && ['High', 'Moderate', 'Limited'].includes(assessment.assessmentConfidence) && (assessment.systemFailureClassification?.components || []).length > 0;
  content.append(node('p', hasContext
    ? 'Based on the currently available information and evidence, the following problem has been provisionally identified. This assessment may be revised as additional evidence becomes available.'
    : 'The available evidence is insufficient for reliable problem identification. This assessment may be revised as additional evidence becomes available.'));
  content.append(node('p', 'This automated methodological assessment is based on currently available information. It does not constitute an independent investigation, a definitive determination of causality or a confirmation of legal responsibility.'));
  section('Incident and sources', [
    ['Source-reported summary', record.summary], ['Event date', record.occurredAt],
    ['Record timestamp', record.reportedAt], ['Country', record.country], ['Sources', record.sources],
  ]);
  section('Assessment identity and evidence', [
    ['Assessment identity', assessment.assessmentIdentity], ['Assessment label', assessment.assessmentLabel],
    ['Analysis status', assessment.analysisStatus], ['Review status', assessment.reviewStatus],
    ['Engine version', assessment.engineVersion], ['Analysis version', assessment.analysisVersion],
    ['Knowledge registry version', assessment.architectureRegistryVersion],
    ['Assessment timestamp', assessment.createdAt], ['Evidence snapshot', reportEvidence],
    ['Evidence and uncertainty', assessment.incidentEvidence], ['Assessment disclosure', assessment.assessmentDisclosure],
    ['Assessment confidence', assessment.assessmentConfidence], ['Confidence dimensions', assessment.confidenceDimensions],
    ['Uncertainties', assessment.uncertainties], ['Human review', assessment.humanReview],
    ['Evidence status', assessment.evidenceStatus],
    ['Quality check limitation', 'Automated quality checks are not independent review, approval, or evidence that protection is effective.'],
    ['Quality outcomes', assessment.qualityOutcomes],
  ]);
  section('Analysis and applicability', [
    ['Incident scenario', assessment.scenarioReconstruction], ['Severity assessment', assessment.severityAssessment],
    ['Primary governance problem', assessment.primaryGovernanceProblem], ['System failure classification', assessment.systemFailureClassification],
    ['Governance findings', assessment.governanceFindings], ['Evidence gaps', reportGaps],
    ['Architecture and methodology', assessment.architectureAnalysis], ['Could this happen to your system?', prevention.couldThisHappenToYourSystem],
    ['Governance questions', assessment.governanceQuestions], ['Methodological reasoning', assessment.methodologicalReasoningChain],
    ['Coverage assessment', assessment.coverageAssessment],
  ]);
  section('Prevention and verification', [
    ['What should be implemented?', prevention.whatShouldBeImplemented],
    ['How can protection be verified?', prevention.howCanProtectionBeVerified],
    ['Methodological references', prevention.relevantMethodology], ['Evidence limitation', prevention.evidenceLimitation],
    ['Guidance review reason', assessment.preventionGuidanceReviewReason],
    ['External technical mappings', assessment.externalTechnicalMappings],
    ['Practical checklist', assessment.practicalChecklist],
  ]);
  const json = node('a', 'Download the public case data (JSON)');
  json.href = `/data/ai-incidents/public/incident-details/${encodeURIComponent(slug)}.json`;
  json.download = `${slug}.json`;
  content.append(json);
}

async function load() {
  if (!/^[a-z0-9-]+$/.test(slug)) throw new Error('Choose a valid incident from the incident list.');
  const response = await fetch(`/data/ai-incidents/public/incident-details/${encodeURIComponent(slug)}.json`, { credentials: 'same-origin' });
  if (!response.ok) throw new Error('The public assessment could not be loaded. Please try again later.');
  const record = await response.json();
  if (!record || typeof record !== 'object' || !/^OOF-AII-\d{6}$/.test(record.id || '')) throw new Error('The public assessment data is invalid.');
  renderReport(record);
  status.hidden = true;
  content.hidden = false;
  printButton.disabled = false;
}
printButton.addEventListener('click', () => window.print());
load().catch(error => { status.textContent = error.message; });
