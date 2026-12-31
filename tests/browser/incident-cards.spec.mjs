import { expect, test } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  await page.route('**/assets/data/oof-analytics-config.json', route => route.fulfill({
    status: 200, contentType: 'application/json', body: JSON.stringify({enabled: false})
  }));
});

test('severity bars reconcile with all public records including undated cases', async ({page}) => {
  await page.goto('/ai-incidents/');
  const search = await page.evaluate(async () => (await fetch('/data/ai-incidents/public/incident-search.json')).json());
  const rows = page.locator('.oof-severity-bars .oof-severity-row');
  await expect(rows).toHaveCount(6);
  const counts = await rows.locator('b').allTextContents();
  expect(counts.reduce((sum, count) => sum + Number(count.replaceAll(',', '')), 0)).toBe(search.items.length);
  await expect(page.locator('.oof-chart-note')).toContainText('including those without an event date');
  expect(await page.locator('.oof-severity-donut').count()).toBe(0);
  const undated = search.items.filter(item => !item.occurredAt);
  expect(undated.length).toBeGreaterThan(0);
});

test('public dashboard excludes internal processing diagnostics', async ({page}) => {
  await page.goto('/ai-incidents/');
  await expect(page.locator('.oof-severity-bars')).toBeVisible();
  await expect(page.locator('.oof-incident-operations, .oof-source-acquisition')).toHaveCount(0);
  await expect(page.locator('[data-metric="humanReviewPriorityQueue"], [data-metric="unreviewedAssessments"], [data-metric="architectureCoverageReviewRequired"]')).toHaveCount(0);
  await expect(page.locator('.oof-dashboard-sources .oof-source-name').first()).toBeVisible();
});

test('incident overview is available on regular and filtered cards', async ({page}) => {
  await page.goto('/ai-incidents/');
  await expect(page.locator('.oof-card-source-summary').first()).toContainText('Source-reported:');
  await page.goto('/ai-incidents/?severity=Critical');
  await expect(page.locator('.oof-card-source-summary').first()).toContainText('Source-reported:');
});

test('candidate area filters use source-derived categories and preserve uncertainty', async ({page}) => {
  await page.setViewportSize({width: 390, height: 844});
  await page.goto('/ai-incidents/?category=IC13');
  await expect(page.locator('.oof-incident-row').first()).toContainText('Environment & Agriculture');
  await expect(page.locator('.oof-incident-row').first()).toContainText('review required');
  await expect(page.locator('select[name="category"]')).toHaveValue('IC13');
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.goto('/ai-incidents/?category=IC03&subcategory=Ransomware');
  await expect(page.locator('input[name="subcategory"]')).toHaveValue('Ransomware');
  await expect(page.locator('.oof-incident-row').first()).toContainText(/ransomware/i);
  await page.locator('input[name="subcategory"]').focus();
  await expect(page.locator('#incident-subcategories option[value="Ransomware"]')).toHaveCount(1);
});

test('all source publishers are accessible on mobile without expanding the map', async ({page}) => {
  await page.setViewportSize({width: 320, height: 900});
  await page.goto('/ai-incidents/');
  const open = page.getByRole('button', {name: 'View all source publishers'});
  await expect(open).toBeVisible();
  const summary = await page.evaluate(async () => (await fetch('/data/ai-incidents/public/summary.json')).json());
  await open.click();
  const dialog = page.getByRole('dialog', {name: 'Source publishers'});
  await expect(dialog).toBeVisible();
  await expect(dialog.locator('li a')).toHaveCount(summary.sourceTransparency.publishers.length);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
  await page.keyboard.press('Escape');
  await expect(dialog).toBeHidden();
  await expect(open).toBeFocused();
});

test('incident list actions fit cards beside the site sidebar', async ({page}) => {
  await page.goto('/ai-incidents/latest/');
  const actions = page.locator('.oof-incident-card-actions').first();
  await expect(actions).toBeVisible();
  for (const width of [375, 960, 1200, 1300, 1440]) {
    await page.setViewportSize({width, height: 900});
    expect(await actions.evaluate(node => [...node.children].every(item => item.scrollWidth <= item.clientWidth + 1))).toBe(true);
  }
});

for (const width of [320, 360, 375, 390, 430, 768, 960, 1024, 1200, 1280, 1440, 1920]) {
  test(`incident card stays readable and interactive at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/ai-incidents/');
    const featured = page.locator('.oof-dashboard-kpis .oof-incident-metrics');
    await expect(featured.locator('[data-metric="sourcePublishers"]')).not.toHaveText('—');
    await expect(featured.locator('[data-metric="humanReviewPriorityQueue"]')).toHaveCount(0);
    const sources = page.locator('.oof-dashboard-sources');
    await expect(sources.locator('ul')).toBeVisible();
    const map = await page.locator('.oof-incident-map-pane').boundingBox();
    const recent = await page.locator('.oof-incident-list-pane').boundingBox();
    const gap = recent.y - map.y - map.height;
    expect(gap).toBeGreaterThanOrEqual(0);
    expect(gap).toBeLessThan(width >= 1200 ? 32 : 450);
    if (width <= 620) {
      const nav = await page.locator('.oof-incident-nav').boundingBox();
      expect(nav.height).toBeLessThan(80);
    }
    for (const name of ['Total Incidents', 'Countries', 'Automated Analyses', 'Source Publishers']) {
      await expect(featured.getByRole('link', {name: `View ${name}`})).toHaveAttribute('href', /\/ai-incidents\//);
    }
    if (width <= 620) {
      await expect(page.locator('.oof-incident-nav > a.oof-nav-secondary').first()).toBeHidden();
      await page.locator('.oof-nav-more summary').click();
      await expect(page.locator('.oof-nav-more .oof-nav-mobile-extra').first()).toBeVisible();
    }
    const card = page.locator('.oof-incident-row').first();
    await expect(card).toBeVisible();
    await expect(card.getByRole('heading', { name: 'Analytical Insight' })).toBeVisible();
    await expect(card.getByRole('heading', { name: 'Relevant Architecture' })).toBeVisible();
    const geometry = await card.evaluate((node) => {
      const status = node.querySelector('.oof-incident-card-status').getBoundingClientRect();
      const architecture = node.querySelector('.oof-card-architecture-block').getBoundingClientRect();
      return { statusBottom: status.bottom, architectureTop: architecture.top,
        pageWidth: document.documentElement.scrollWidth, viewportWidth: innerWidth };
    });
    expect(geometry.statusBottom).toBeLessThanOrEqual(geometry.architectureTop);
    expect(geometry.pageWidth).toBeLessThanOrEqual(geometry.viewportWidth);
    const analysis = card.getByRole('button', { name: 'Analysis' });
    await analysis.focus();
    await page.keyboard.press('Enter');
    await expect(analysis).toHaveAttribute('aria-expanded', 'true');
    await expect(card.getByText('Observed event', { exact: true })).toBeVisible();
    const prevention = card.getByRole('button', { name: 'Prevention' });
    await prevention.click();
    await expect(analysis).toHaveAttribute('aria-expanded', 'false');
    await expect(card.getByRole('button', { name: 'Everyday' })).toHaveAttribute('aria-pressed', 'true');
    await expect(card.getByText('What happened?', { exact: true })).toBeVisible();
    await card.getByRole('button', { name: 'Organizational' }).click();
    await expect(card.getByRole('button', { name: 'Organizational' })).toHaveAttribute('aria-pressed', 'true');
    await expect(card.getByText('Could This Happen to Your System?', { exact: true })).toBeVisible();
    await expect(card.getByText('What Should Be Implemented?', { exact: true })).toBeVisible();
    await card.getByRole('button', { name: 'Professional' }).click();
    await expect(card.getByText('Verification and evidence', { exact: true })).toBeVisible();
    await expect(card.getByText('Recommendations are not evidence that a control has been implemented or that protection is effective.')).toBeVisible();
    const verification = card.getByRole('button', { name: 'Verification' });
    await verification.click();
    await expect(card.getByText('How Can Protection Be Verified?', { exact: true })).toBeVisible();
    await expect(card.getByRole('link', { name: 'Help verify / Submit evidence' })).toBeVisible();
    const evidenceActions = card.locator('.oof-card-evidence-actions a');
    await expect(evidenceActions).toHaveCount(3);
    const actionGeometry = await evidenceActions.evaluateAll(nodes => nodes.map(node => {
      const rect = node.getBoundingClientRect();
      const parent = node.parentElement.getBoundingClientRect();
      return { left: rect.left, right: rect.right, top: rect.top, bottom: rect.bottom,
        height: rect.height, parentLeft: parent.left, parentRight: parent.right };
    }));
    for (const [index, item] of actionGeometry.entries()) {
      expect(item.height).toBeGreaterThanOrEqual(44);
      expect(item.left).toBeGreaterThanOrEqual(item.parentLeft - 0.5);
      expect(item.right).toBeLessThanOrEqual(item.parentRight + 0.5);
      for (const other of actionGeometry.slice(index + 1)) {
        expect(item.right <= other.left - 7.5 || other.right <= item.left - 7.5 ||
          item.bottom <= other.top - 7.5 || other.bottom <= item.top - 7.5).toBeTruthy();
      }
    }
    await verification.click();
    await expect(verification).toHaveAttribute('aria-expanded', 'false');
    await expect(card.getByRole('link', { name: 'Full Case' })).toHaveAttribute('href', /\/ai-incidents\/incidents\//);
  });
}

test('an unavailable analysis is neutral and does not claim an architecture', async ({ page }) => {
  await page.goto('/ai-incidents/?q=OOF-AII-233233');
  const card = page.locator('.oof-incident-row').first();
  await expect(card).toContainText('OOF-AII-233233');
  await expect(card).toContainText('Analysis is not available for this record.');
  await expect(card).not.toContainText('Candidate applicability');
});

test('verification expands actual evidence requirements without claiming protection', async ({ page }) => {
  await page.goto('/ai-incidents/?q=OOF-AII-535353');
  const card = page.locator('.oof-incident-row').first();
  await expect(card).toContainText('OOF-AII-535353');
  await card.getByRole('button', { name: 'Verification' }).click();
  await expect(card.getByText('Test prerequisites', { exact: true })).toBeVisible();
  await expect(card.getByText('Evidence to retain', { exact: true })).toBeVisible();
  await expect(card.getByText('Failure condition', { exact: true })).toBeVisible();
  const exportLink = card.getByRole('link', { name: 'Download case data (JSON)' });
  await expect(card.getByRole('link', { name: 'Print assessment / Save as PDF' })).toHaveAttribute('href', /^\/ai-incidents\/assessment-report\/\?incident=/);
  await expect(exportLink).toHaveAttribute('href', /^\/data\/ai-incidents\/public\/incident-details\/.*\.json$/);
  const url = await exportLink.getAttribute('href');
  const response = await page.request.get(url);
  expect(response.ok()).toBeTruthy();
  expect((await response.json()).id).toBe('OOF-AII-535353');
  await expect(card).toContainText('not a certificate');
});

test('verification shows structured tests only when a detail supplies them', async ({ page }) => {
  await page.route('**/incident-details/oof-aii-535353-*.json', route => route.fulfill({
    status: 200, contentType: 'application/json', body: JSON.stringify({ automatedAnalysis: {
      preventionGuidance: { howCanProtectionBeVerified: {
        positiveTest: 'Synthetic permitted case', negativeTest: 'Synthetic denied case',
        boundaryTest: 'Synthetic scope boundary', residualRisk: 'Synthetic untested path'
      } }
    } })
  }));
  await page.goto('/ai-incidents/?q=OOF-AII-535353');
  const card = page.locator('.oof-incident-row').first();
  await card.getByRole('button', { name: 'Verification' }).click();
  for (const text of ['Synthetic permitted case', 'Synthetic denied case', 'Synthetic scope boundary', 'Synthetic untested path']) {
    await expect(card.getByText(text, { exact: true })).toBeVisible();
  }
});

test('trend, source, and severity links expose actual dataset filters', async ({ page }) => {
  await page.goto('/ai-incidents/');
  const trend = page.locator('.oof-dashboard-trend');
  await expect(trend.locator('.oof-trend-data summary')).toBeVisible();
  await trend.locator('.oof-trend-data summary').click();
  await expect(trend.locator('.oof-trend-data li')).toHaveCount(30);
  await expect(trend.locator('.oof-trend-line circle')).toHaveCount(30);
  await expect(trend.locator('.oof-trend-data a').first()).toHaveAttribute('href', /dateFrom=\d{4}-\d{2}-\d{2}&dateTo=/);
  const source = page.locator('.oof-dashboard-sources .oof-source-name').first();
  await expect(source).toHaveAttribute('href', /\?source=/);
  const high = page.locator('.oof-dashboard-severity .oof-severity-filter').filter({hasText: /^High$/});
  await expect(high).toHaveAttribute('href', '/ai-incidents/?severity=High');
  await high.click();
  await expect(page).toHaveURL(/severity=High/);
  await expect(page.locator('#incident-filters select[name="severity"]')).toHaveValue('High');
});

test('analyses navigation and metric show records with available automated analysis', async ({ page }) => {
  const summary = await (await page.request.get('/data/ai-incidents/public/summary.json')).json();
  await page.goto('/ai-incidents/');
  const target = '/ai-incidents/?analysisStatus=AUTOMATED_ANALYSIS_AVAILABLE';
  const metric = page.getByRole('link', {name: 'View Automated Analyses'});
  await expect(metric).toHaveAttribute('href', target);
  await expect(page.locator('.oof-incident-nav > a').filter({hasText: /^Analyses$/})).toHaveAttribute('href', target);
  await metric.click();
  await expect(page).toHaveURL(/analysisStatus=AUTOMATED_ANALYSIS_AVAILABLE/);
  await expect(page.locator('#incident-filters select[name="analysisStatus"]')).toHaveValue('AUTOMATED_ANALYSIS_AVAILABLE');
  await expect(page.locator('#incident-result-count')).toHaveText(`${summary.automatedAnalyses} public records`);
});

test('country and publisher links filter the records they describe', async ({ page }) => {
  await page.goto('/ai-incidents/');
  const publisher = page.locator('.oof-dashboard-sources .oof-source-name').first();
  const publisherName = (await publisher.textContent()).trim();
  await publisher.click();
  await expect(page).toHaveURL(/source=/);
  await expect(page.locator('.oof-incident-row').first()).toContainText(publisherName);

  await page.goto('/ai-incidents/countries/');
  const row = page.locator('#incident-analysis-view tbody tr').first();
  const country = (await row.locator('td').first().textContent()).trim();
  await row.getByRole('link', {name: 'Filter incidents'}).click();
  await expect(page).toHaveURL(/country=/);
  await expect(page.locator('.oof-incident-row').first()).toContainText(country);
});

test('selecting a populated map country filters the visible incident count', async ({ page }) => {
  await page.goto('/ai-incidents/map/');
  const country = page.locator('#incident-map path[role="button"]');
  await expect(country.first()).toHaveAttribute('aria-label', /:/);
  const labels = await country.evaluateAll(nodes => nodes.map(node => node.getAttribute('aria-label')));
  const label = labels.find(value => /: [1-9]\d* public incidents?$/.test(value || ''));
  expect(label).toBeTruthy();
  const count = Number(label.match(/: (\d+) public incident/)[1]);
  await page.getByRole('button', {name: label, exact: true}).first().dispatchEvent('click');
  await expect(page).toHaveURL(/country=/);
  await expect(page.locator('#incident-result-count')).toHaveText(`${count} public record${count === 1 ? '' : 's'}`);
  await expect(page.locator('.oof-incident-row').first()).toBeVisible();
});

test('additional source publisher filter finds the cited incident without claiming corroboration', async ({ page }) => {
  await page.goto('/ai-incidents/');
  await page.locator('.oof-dashboard-sources .oof-source-name').filter({hasText: 'PLOS ONE'}).click();
  await expect(page).toHaveURL(/source=PLOS/);
  const card = page.locator('.oof-incident-row').filter({hasText: 'OOF-AII-222064'});
  await expect(card).toBeVisible();
  await expect(card).toContainText('Additional cited source: PLOS ONE');
  await expect(card).toContainText('does not establish independent corroboration');
});

test('saved incidents persist locally and can be removed from the saved view', async ({ page }) => {
  await page.goto('/ai-incidents/');
  await page.evaluate(() => localStorage.removeItem('oof.ai-incidents.saved.v1'));
  const card = page.locator('.oof-incident-row').first();
  await expect(card).toBeVisible();
  const id = await card.locator('.oof-incident-id').textContent();
  await card.getByRole('button', {name: 'Save incident'}).click();
  await expect(card.getByRole('button', {name: 'Remove saved incident'})).toHaveAttribute('aria-pressed', 'true');
  await page.reload();
  await expect(page.locator('.oof-incident-row').first().getByRole('button', {name: 'Remove saved incident'})).toBeVisible();
  await page.locator('.oof-nav-more summary').click();
  await page.getByRole('link', {name: 'Saved incidents'}).click();
  await expect(page).toHaveURL(/saved=1/);
  await expect(page.locator('#incident-list')).toContainText(id);
  await page.getByRole('button', {name: 'Remove saved incident'}).click();
  await expect(page.locator('#incident-empty')).toContainText('No saved incidents');
});

test('map bookmark help opens the map and enterprise contact is actionable', async ({ page }) => {
  await page.addInitScript(() => Object.defineProperty(navigator, 'clipboard', {value: undefined, configurable: true}));
  await page.goto('/ai-incidents/');
  await expect(page.getByRole('link', {name: 'Contact OOF'})).toHaveAttribute('href', /^mailto:contact@originopenfoundation\.org/);
  await page.getByRole('button', {name: 'Copy website address'}).click();
  await expect(page.locator('.oof-map-action-status a')).toHaveAttribute('href', 'http://127.0.0.1:8770/ai-incidents/');
  await page.getByRole('button', {name: 'Save AI Incident Map™'}).click();
  await expect(page).toHaveURL(/\/ai-incidents\/map\/#bookmark-map/);
  await expect(page.locator('.oof-map-action-status')).toContainText('bookmark this map');
});

test('six incident intelligence layers preserve uncertainty on mobile', async ({ page }) => {
  await page.setViewportSize({width: 390, height: 900});
  await page.goto('/ai-incidents/');
  const first = page.locator('.oof-incident-row h3 a').first();
  await expect(first).toBeVisible();
  await first.click();
  const layers = page.locator('.oof-universal-intelligence');
  await expect(layers.locator('summary')).toHaveCount(6);
  const perspective = layers.getByRole('combobox', {name: 'Review perspective'});
  await expect(perspective.locator('option')).toHaveCount(14);
  const questions = layers.locator('[data-review-question]');
  const unique = new Set();
  for (let i = 0; i < 13; i++) {
    await perspective.selectOption(String(i));
    await expect(questions).toHaveCount(6);
    unique.add((await questions.allTextContents()).join('|'));
  }
  expect(unique.size).toBe(13);
  await perspective.selectOption('');
  await expect(questions).toHaveCount(0);
  await layers.getByText('Protection Verification', {exact: true}).click();
  await expect(layers.getByText('A proposed test does not mean that protection has been tested or verified.')).toBeVisible();
  await expect(layers.getByRole('link', {name: 'Sources & Evidence'})).toHaveAttribute('href', '#incident-sources');
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test('recent record links filter timestamps without presenting them as event dates', async ({ page }) => {
  const search = await (await page.request.get('/data/ai-incidents/public/incident-search.json')).json();
  await page.goto('/ai-incidents/');
  const link = page.locator('#incident-recent-record-links').getByRole('link', {name: 'Last 7 days'});
  await expect(link).toBeVisible();
  const href = await link.getAttribute('href');
  const query = new URL(href, 'http://localhost').searchParams;
  const from = Date.parse(query.get('recordFrom'));
  const to = Date.parse(query.get('recordTo'));
  const expected = search.items.filter(item => {
    const timestamp = Date.parse(item.reportedAt || '');
    return Number.isFinite(timestamp) && timestamp >= from && timestamp <= to;
  }).length;
  await link.click();
  await expect(page.locator('#incident-result-count')).toHaveText(`${expected} public record${expected === 1 ? '' : 's'}`);
  await expect(page.locator('#incident-record-time-note')).toContainText('not necessarily event or original reporting dates');
});
