import { expect, test } from '@playwright/test';

const path = '/content/u/ucar-universal-chain-accountability-responsibility-control-reference-model.html';

for (const width of [320, 390, 768, 1440]) {
  test(`UCAR reference and both images remain usable at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.route('**/assets/data/oof-analytics-config.json', route => route.fulfill({
      status: 200, contentType: 'application/json', body: JSON.stringify({ enabled: false })
    }));
    const response = await page.goto(path);
    expect(response.status()).toBe(200);
    await expect(page.getByRole('heading', { level: 1, name: /About UCAR/ })).toBeVisible();
    await expect(page.locator('#header a[href*="ucar-universal-chain-accountability"]').first()).toHaveAttribute('href', /ucar-universal-chain-accountability/);
    const figures = page.locator('.ucar-reference-figure');
    await expect(figures).toHaveCount(3);
    await expect(figures.first().locator('img')).toHaveAttribute('src', /oof-ucar-final\.png$/);
    await page.getByText('Earlier UCAR reference illustrations', { exact: true }).click();
    await expect(figures.nth(2).locator('img')).toHaveAttribute('src', /oof-ucar-reference-model-structure\.png$/);
    for (const figure of await figures.all()) {
      const image = figure.locator('img');
      await image.scrollIntoViewIfNeeded();
      await expect(image).toBeVisible();
      expect(await image.evaluate(node => node.complete && node.naturalWidth > 0)).toBe(true);
      await expect(figure.locator('figcaption')).not.toBeEmpty();
    }
    await expect(page.getByRole('heading', {name: '29. Final Declaration'})).toBeVisible();
    await expect(page.getByText('Accountability Must Not Disappear Within the Chain.', {exact: true})).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  });
}

test('Governance Space Map links to UCAR as a reference model', async ({ page }) => {
  await page.goto('/reference-architectures.html');
  const tile = page.getByRole('button', { name: /UCAR — Universal Chain of Accountability.*Reference Model/ });
  await expect(tile).toBeVisible();
  await tile.click();
  await expect(page.locator('#oof-selected-status')).toHaveText('Reference Model');
  await expect(page.locator('#oof-selected-page')).toHaveAttribute('src', /ucar-universal-chain-accountability-responsibility-control-reference-model\.html$/);
});
