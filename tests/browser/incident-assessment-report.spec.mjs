import { expect, test } from '@playwright/test';

const slug = 'oof-aii-645253';

test('report renders the stored assessment and prints without claiming verification', async ({ page }) => {
  const record = {
    id: 'OOF-AII-645253', title: 'Source-reported test case', summary: 'Stored event summary',
    sources: [{ publisher: 'Example publisher', url: 'https://example.org/report' }],
    automatedAnalysis: { engineVersion: 'test-engine', analysisVersion: 'test-analysis', architectureRegistryVersion: 'test-registry', createdAt: '2026-12-06T12:00:00Z',
      analysisStatus: 'AUTOMATED_ANALYSIS_AVAILABLE', reviewStatus: 'Not performed',
      scenarioReconstruction: { disclosure: 'Stored scenario disclosure' },
      confidenceDimensions: { sourceCorroboration: { disclosure: 'Corroboration not established.' } },
      uncertainties: ['Unresolved uncertainty for this case.'], humanReview: { status: 'Not performed' },
      governanceQuestions: ['What evidence is missing?'], practicalChecklist: ['Review the control.'],
      preventionGuidanceReviewReason: 'Stored guidance review reason',
      preventionGuidance: { howCanProtectionBeVerified: { positiveTest: 'Stored positive test', protectionStatus: 'NOT_TESTED', residualRisk: 'Stored residual risk' } } }
  };
  await page.route(`**/incident-details/${slug}.json`, route => route.fulfill({ contentType: 'application/json', body: JSON.stringify(record) }));
  await page.addInitScript(() => { window.print = () => { window.__printed = true; }; });
  await page.setViewportSize({ width: 360, height: 800 });
  await page.goto(`/ai-incidents/assessment-report/?incident=${slug}`);
  await expect(page.getByText('Stored event summary')).toBeVisible();
  await expect(page.getByText('Stored positive test')).toBeVisible();
  await expect(page.getByText('Stored residual risk')).toBeVisible();
  await expect(page.getByText('test-analysis')).toBeVisible();
  await expect(page.getByText('test-registry')).toBeVisible();
  await expect(page.getByText('Stored scenario disclosure')).toBeVisible();
  await expect(page.getByText('Stored guidance review reason')).toBeVisible();
  await expect(page.getByText('Corroboration not established.')).toBeVisible();
  await expect(page.getByText('Unresolved uncertainty for this case.')).toBeVisible();
  await expect(page.getByText('What evidence is missing?')).toBeVisible();
  await expect(page.getByText('Review the control.')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Analysis version' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Knowledge registry version' })).toBeVisible();
  await expect(page.getByText('NOT_TESTED')).toBeVisible();
  await expect(page.getByText(/not a certificate/i)).toBeVisible();
  await expect(page.getByText('https://example.org/report')).toHaveAttribute('href', 'https://example.org/report');
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: test.info().outputPath('mobile-report.png') });
  await page.getByRole('button', { name: 'Print / Save as PDF' }).click();
  expect(await page.evaluate(() => window.__printed)).toBe(true);
});

test('invalid or unavailable incident never enables printing', async ({ page }) => {
  await page.goto('/ai-incidents/assessment-report/?incident=..%2Fsecret');
  await expect(page.getByRole('status')).toContainText('valid incident');
  await expect(page.getByRole('button', { name: 'Print / Save as PDF' })).toBeDisabled();
  await page.goto('/ai-incidents/assessment-report/?incident=does-not-exist');
  await expect(page.getByRole('status')).toContainText('could not be loaded');
  await expect(page.getByRole('button', { name: 'Print / Save as PDF' })).toBeDisabled();
});

test('real public record produces a printable PDF with its stored test details', async ({ page }) => {
  const actual = 'oof-aii-645253-ongoing-purported-ai-assisted-identity-fraud-enables-unauthorized-access';
  const response = await page.request.get(`/data/ai-incidents/public/incident-details/${actual}.json`);
  expect(response.ok()).toBe(true);
  const record = await response.json();
  await page.goto(`/ai-incidents/assessment-report/?incident=${actual}`);
  await expect(page.getByRole('heading', { name: record.title })).toBeVisible();
  if (record.automatedAnalysis.evidenceSnapshot?.sources?.some(source => !Object.hasOwn(source, 'independenceState'))) {
    await expect(page.getByText('Legacy publisher grouping is not proof of independence. The JSON export contains the public case data, not necessarily the original stored assessment.')).toBeVisible();
    await expect(page.getByText('Only one independent source group is represented; corroboration is not established.')).toHaveCount(0);
  }
  await expect(page.getByText(record.automatedAnalysis.preventionGuidance.howCanProtectionBeVerified.positiveTest)).toBeVisible();
  await page.emulateMedia({ media: 'print' });
  const pdf = await page.pdf({ format: 'A4', printBackground: true });
  expect(pdf.subarray(0, 5).toString()).toBe('%PDF-');
  expect(pdf.length).toBeGreaterThan(10000);
});
