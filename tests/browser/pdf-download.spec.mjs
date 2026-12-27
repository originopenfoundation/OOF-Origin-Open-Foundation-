import { expect, test } from '@playwright/test';

const ucar = '/content/u/ucar-universal-chain-accountability-responsibility-control-reference-model.html';

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => { window.print = () => { window.__oofPrintRequested = true; }; });
  await page.route('**/assets/data/oof-analytics-config.json', route => route.fulfill({
    status: 200, contentType: 'application/json', body: JSON.stringify({enabled: false})
  }));
  await page.route('**/_lara/status', route => route.fulfill({status: 200, contentType: 'application/json', body: '{}'}));
});

for (const delayed of ['header.html', 'footer.html']) {
  test(`PDF control survives delayed ${delayed}`, async ({ page }) => {
    await page.route(`**/${delayed}`, async route => {
      await new Promise(resolve => setTimeout(resolve, 700));
      await route.continue();
    });
    await page.route('**/pdf/**', route => route.fulfill({status: 404, body: ''}));
    await page.goto(ucar);
    const link = page.locator('.page-pdf-download a');
    await expect(link).toHaveText('Print / save this page as PDF');
    await link.click();
    expect(await page.evaluate(() => window.__oofPrintRequested)).toBe(true);
    await expect(page.locator('.page-pdf-download')).toHaveCount(1);
  });
}

test('heat map prints the live view even when a historical PDF exists', async ({ page }) => {
  await page.route('**/pdf/**', route => route.fulfill({status: 200, contentType: 'application/pdf', body: ''}));
  await page.goto('/global-interest-heat-map.html');
  const link = page.locator('.page-pdf-download a');
  await expect(page.locator('#global-interest-window')).not.toHaveText('Checking...');
  await expect(link).toHaveAttribute('data-pdf-mode', 'print');
  await link.click();
  expect(await page.evaluate(() => window.__oofPrintRequested)).toBe(true);
});

test('a verified canonical PDF is downloaded when present', async ({ page }) => {
  await page.route('**/pdf/**', route => route.fulfill({
    status: 200, contentType: 'application/pdf', body: ''
  }));
  await page.goto('/content/uoevr/');
  const link = page.locator('.page-pdf-download a');
  await expect(link).toHaveText('Download this page as PDF');
  await expect(link).toHaveAttribute('href', /\/pdf\/content\/u\/uoevr-universal-operational-execution-verification-reference-model\.pdf$/);
  await expect(link).toHaveAttribute('download', '');
});

test('an HTML response is not mistaken for an available PDF', async ({ page }) => {
  await page.route('**/pdf/**', route => route.fulfill({status: 200, contentType: 'text/html', body: 'Not a PDF'}));
  await page.goto(ucar);
  const link = page.locator('.page-pdf-download a');
  await expect(link).toHaveText('Print / save this page as PDF');
  await link.click();
  expect(await page.evaluate(() => window.__oofPrintRequested)).toBe(true);
});

test('dynamic incident views also offer print without claiming a published PDF', async ({ page }) => {
  await page.route('**/pdf/**', route => route.fulfill({status: 404, body: ''}));
  await page.goto('/ai-incidents/');
  const link = page.locator('.page-pdf-download a');
  await expect(link).toHaveText('Print / save this page as PDF');
  await link.click();
  expect(await page.evaluate(() => window.__oofPrintRequested)).toBe(true);
});
