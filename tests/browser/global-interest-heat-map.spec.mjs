import { expect, test } from "@playwright/test";

const dataset = {
  schemaVersion: "1.3",
  algorithmVersion: "3.2",
  windowStart: "2026-09-16T09:40:24Z",
  windowEnd: "2026-09-30T09:40:24Z",
  generatedAt: "2026-09-30T09:40:24Z",
  lastCheckedAt: "2026-09-30T09:40:24Z",
  lastSuccessfulCloudflareRetrievalAt: "2026-09-30T09:40:24Z",
  lastSuccessfulDatasetGenerationAt: "2026-09-30T09:40:24Z",
  lastSuccessfulDatasetPublicationAt: "2026-09-30T09:40:24Z",
  source: "Cloudflare Web Analytics",
  trafficViews: {
    raw: {
      status: "available",
      label: "Raw Traffic Map",
      countryData: "countries",
      classificationVersion: "raw-1.0",
      description: "All recorded aggregate visits in the governed observation window, including automated and unknown traffic."
    },
    qualityAdjusted: {
      status: "unavailable",
      label: "Quality-Adjusted Traffic Map",
      classificationVersion: "quality-adjusted-1.0",
      reason: "Unavailable pending sufficient documented evidence to identify automated traffic without country, browser, operating-system, referrer, or single-page assumptions."
    }
  },
  countries: [
    { iso: "SG", status: "very-high" },
    { iso: "SK", status: "high" },
    { iso: "US", status: "moderate" },
    { iso: "BR", status: "emerging" }
  ]
};

async function mockDataset(page, overrides = {}) {
  // Map smoke tests run on localhost, which must not send production analytics.
  await page.route("**/assets/data/oof-analytics-config.json", route => route.fulfill({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify({ enabled: false })
  }));
  await page.route("**/_lara/status", route => route.fulfill({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify({ model_availability: "unavailable" })
  }));
  await page.route("**/data/oof-global-interest-heat-map.json", route => route.fulfill({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify({ ...dataset, ...overrides })
  }));
  await page.route("https://api.github.com/**", route => route.fulfill({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify({ workflow_runs: [] })
  }));
}

for (const viewport of [{ width: 1280, height: 800 }, { width: 390, height: 844 }]) {
  test(`14-day and explicitly limited 30-day views switch at ${viewport.width}px`, async ({ page }) => {
    await page.setViewportSize(viewport);
    const recent = [{ iso: 'CN', status: 'emerging' }];
    const monthly = [{ iso: 'US', status: 'high' }];
    const raw = { ...dataset.trafficViews.raw, periods: {
      recent: { windowStart: '2026-09-16T00:00:00Z', windowEnd: '2026-09-30T00:00:00Z', countries: recent },
      allTime: { windowStart: '2026-08-31T00:00:00Z', windowEnd: '2026-09-30T00:00:00Z', countries: monthly }
    }};
    await mockDataset(page, { algorithmVersion: '5.0', windowStart: '2026-09-16T00:00:00Z',
      windowEnd: '2026-09-30T00:00:00Z', countries: recent,
      trafficViews: { ...dataset.trafficViews, raw } });
    await page.goto('/global-interest-heat-map.html');
    await expect(page.getByRole('button', { name: 'Last 14 Days' })).toHaveAttribute('aria-pressed', 'true');
    await expect(page.locator('#global-interest-window')).toContainText('Rolling 14 days');
    await page.getByRole('button', { name: 'All Time', exact: true }).click();
    await expect(page.locator('#global-interest-period-limitation')).toBeVisible();
    await expect(page.locator('#global-interest-period-limitation')).toContainText('not the full lifetime history');
    await expect(page.locator('#global-interest-window')).toContainText('Rolling 30 days');
    await expect(page.locator('#global-interest-country-list')).toContainText('USA');
    await page.getByRole('button', { name: 'Last 14 Days' }).click();
    await expect(page.locator('#global-interest-period-limitation')).toBeHidden();
    await expect(page.locator('#global-interest-country-list')).toContainText('China');
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
  });
}

test("country card only appears after selection and hides on reset", async ({ page }) => {
  await mockDataset(page);
  await page.goto("/global-interest-heat-map.html");
  const card = page.locator("#global-interest-country-card");
  await expect(page.locator("#global-interest-globe.leaflet-container")).toBeVisible();
  await expect(card).toBeHidden();
  await page.locator("#global-interest-globe .leaflet-interactive").first().dispatchEvent("mouseover");
  await expect(card).toBeHidden();
  await page.locator("#global-interest-country-select").selectOption("SG");
  await expect(card).toBeVisible();
  await expect(page.locator("#global-interest-country-name")).toContainText("Singapore");
  await page.getByRole("button", { name: "Reset map view" }).click();
  await expect(card).toBeHidden();
});

for (const viewport of [{ width: 1280, height: 800 }, { width: 390, height: 844 }]) {
  test(`map information does not overlap the legend at ${viewport.width}px`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await mockDataset(page);
    await page.goto("/global-interest-heat-map.html");
    await expect(page.locator("#global-interest-globe.leaflet-container")).toBeVisible();
    await page.locator("#global-interest-country-select").selectOption("SG");
    const card = await page.locator("#global-interest-country-card").boundingBox();
    const signature = await page.locator(".oof-global-interest-signature").boundingBox();
    const legend = await page.locator(".oof-global-interest-legend").boundingBox();
    expect(card.y + card.height).toBeLessThanOrEqual(legend.y + 1);
    expect(signature.y + signature.height).toBeLessThanOrEqual(legend.y + 1);
    expect(card.y + card.height <= signature.y + 1 || signature.y + signature.height <= card.y + 1).toBeTruthy();
  });
}

test("desktop map supports all states, selection, zoom, reset and small countries", async ({ page }) => {
  const consoleErrors = [];
  const applicationErrors = [];
  const mapFailures = [];
  const analyticsRequests = [];
  page.on("console", message => { if (message.type() === "error") consoleErrors.push(message.text()); });
  page.on("pageerror", error => applicationErrors.push(error.message));
  page.on("response", response => {
    if (response.status() >= 400 && /(?:oof-global-interest-heat-map|ne_50m_admin_0_countries)/.test(response.url())) mapFailures.push(response.status());
  });
  page.on("request", request => { if (request.url().includes("/_oof/analytics/event")) analyticsRequests.push(request.url()); });
  await mockDataset(page);
  await page.goto("/global-interest-heat-map.html");
  await expect(page.locator("#global-interest-globe.leaflet-container")).toBeVisible();
  await expect(page.getByLabel("Interest classification legend").getByText("High Interest", { exact: true })).toBeVisible();

  for (const [iso, status] of [["SG", "High Interest"], ["SK", "High Interest"], ["US", "Moderate Interest"], ["BR", "Emerging Interest"], ["CA", "Insufficient Signal"]]) {
    await page.locator("#global-interest-country-select").selectOption(iso);
    await expect(page.locator("#global-interest-country-status")).toContainText(status);
  }

  const zoomIn = page.getByRole("button", { name: "Zoom in" });
  await zoomIn.focus();
  await zoomIn.press("Enter");
  await page.getByRole("button", { name: "Reset map view" }).click();
  await expect(page.locator("#global-interest-country-name")).toHaveText("Select a country");
  expect(consoleErrors).toEqual([]);
  expect(applicationErrors).toEqual([]);
  expect(mapFailures).toEqual([]);
  expect(analyticsRequests).toEqual([]);
});

test("a genuine map script exception remains detectable", async ({ page }) => {
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  await mockDataset(page);
  await page.route("**/assets/js/oof-global-interest-heat-map.js?*", route => route.fulfill({
    status: 200, contentType: "application/javascript", body: 'throw new Error("simulated map failure");'
  }));
  await page.goto("/global-interest-heat-map.html");
  await expect.poll(() => errors).toContain("simulated map failure");
  await expect(page.locator("#global-interest-globe.leaflet-container")).toHaveCount(0);
});

test("a first-party map script failure remains detectable", async ({ page }) => {
  const failures = [];
  page.on("response", response => {
    if (response.url().includes("oof-global-interest-heat-map.js") && response.status() >= 400) failures.push(response.status());
  });
  await mockDataset(page);
  await page.route("**/assets/js/oof-global-interest-heat-map.js?*", route => route.fulfill({status: 503, body: "unavailable"}));
  await page.goto("/global-interest-heat-map.html");
  await expect.poll(() => failures).toContain(503);
  await expect(page.locator("#global-interest-globe.leaflet-container")).toHaveCount(0);
});

test("missing retrieval metadata does not imply fresh data", async ({ page }) => {
  await mockDataset(page, {lastSuccessfulCloudflareRetrievalAt: null, lastCheckedAt: null});
  await page.goto("/global-interest-heat-map.html");
  await expect(page.locator("#global-interest-updated")).toHaveText("Not yet verified");
  await expect(page.locator("#global-interest-stale-warning")).toContainText("freshness cannot be verified");
  await expect(page.locator("#global-interest-stale-warning")).toBeVisible();
});

test("only a matching verified dataset revision supplies the update time", async ({ page }) => {
  const revision = "a".repeat(64);
  await mockDataset(page, { dataRevision: revision });
  await page.route("**/data/oof-global-interest-publication.json", route => route.fulfill({
    status: 200, contentType: "application/json",
    body: JSON.stringify({ ...dataset, dataRevision: revision, verifiedAt: "2026-09-30T10:00:00Z" })
  }));
  await page.goto("/global-interest-heat-map.html");
  await expect(page.locator("#global-interest-updated")).toHaveAttribute("datetime", "2026-09-30T10:00:00.000Z");
});

test("a different dataset revision cannot supply a verification time", async ({ page }) => {
  await mockDataset(page, { dataRevision: "a".repeat(64) });
  await page.route("**/data/oof-global-interest-publication.json", route => route.fulfill({
    status: 200, contentType: "application/json",
    body: JSON.stringify({ ...dataset, dataRevision: "b".repeat(64), verifiedAt: "2026-09-30T10:00:00Z" })
  }));
  await page.goto("/global-interest-heat-map.html");
  await expect(page.locator("#global-interest-globe.leaflet-container")).toBeVisible();
  await expect(page.locator("#global-interest-updated")).toHaveText("Not yet verified");
});

test("the same classifications from another observation window cannot reuse verification", async ({ page }) => {
  const revision = "a".repeat(64);
  await mockDataset(page, { dataRevision: revision });
  await page.route("**/data/oof-global-interest-publication.json", route => route.fulfill({
    status: 200, contentType: "application/json",
    body: JSON.stringify({ ...dataset, dataRevision: revision, windowEnd: "2026-09-29T09:40:24Z", verifiedAt: "2026-09-30T10:00:00Z" })
  }));
  await page.goto("/global-interest-heat-map.html");
  await expect(page.locator("#global-interest-globe.leaflet-container")).toBeVisible();
  await expect(page.locator("#global-interest-updated")).toHaveText("Not yet verified");
});

test("seven-day dataset presents four distinct categories", async ({ page }) => {
  await mockDataset(page, { algorithmVersion: "4.0", windowStart: "2026-09-23T00:00:00Z", windowEnd: "2026-09-30T00:00:00Z" });
  await page.goto("/global-interest-heat-map.html");
  await expect(page.locator("#global-interest-very-high")).toBeVisible();
  const legend = page.locator(".oof-global-interest-map-panel .oof-global-interest-legend");
  for (const name of ["Emerging Interest", "Moderate Interest", "High Interest", "Very High Interest"]) {
    await expect(legend.getByText(name, {exact: true})).toBeVisible();
  }
  await expect(legend.locator(":scope > span")).toHaveCount(4);
  await expect(page.locator(".oof-global-interest-signature a")).toHaveAttribute("href", "https://originopenfoundation.org/");
  await expect(page.locator("#global-interest-window")).toContainText("Rolling 7 days");
  for (const [iso, status] of [["SG", "Very High Interest"], ["SK", "High Interest"], ["US", "Moderate Interest"], ["BR", "Emerging Interest"]]) {
    await page.locator("#global-interest-country-select").selectOption(iso);
    await expect(page.locator("#global-interest-country-status")).toContainText(status);
  }
  const colors = await page.locator("#global-interest-country-list .oof-global-interest-country-swatch").evaluateAll(nodes => nodes.map(node => getComputedStyle(node).backgroundColor));
  expect(new Set(colors).size).toBe(4);
});

test("visible country labels do not collide at mobile overview", async ({ page }) => {
  await page.setViewportSize({width: 390, height: 844});
  await mockDataset(page, {algorithmVersion: "4.0"});
  await page.goto("/global-interest-heat-map.html");
  await expect(page.locator("#global-interest-globe.leaflet-container")).toBeVisible();
  const overlaps = await page.locator(".oof-country-label-marker span").evaluateAll(nodes => {
    const rects = nodes.filter(node => getComputedStyle(node.parentElement).visibility === "visible").map(node => node.getBoundingClientRect());
    return rects.some((a, i) => rects.slice(i + 1).some(b => a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top));
  });
  expect(overlaps).toBe(false);
});

test("unavailable quality-adjusted view is not exposed as an operational mode", async ({ page }) => {
  await mockDataset(page);
  await page.goto("/global-interest-heat-map.html");
  await expect(page.locator('[data-interest-view="qualityAdjusted"]')).toBeHidden();
  await expect(page.getByRole("button", { name: "Observed Activity Map" })).toBeVisible();
});

test("country flags and names remain aligned on small screens", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 });
  await mockDataset(page, { algorithmVersion: "4.0" });
  await page.goto("/global-interest-heat-map.html");
  await expect(page.locator("#global-interest-globe.leaflet-container")).toBeVisible();
  const row = page.locator(".oof-global-interest-country-option").first();
  await expect(row).toBeVisible();
  await expect(row.locator("img")).toBeVisible();
  const flag = await row.locator("img").boundingBox();
  const name = await row.locator(".oof-global-interest-country-option-name").boundingBox();
  expect(flag.x + flag.width).toBeLessThanOrEqual(name.x);
  expect(Math.abs((flag.y + flag.height / 2) - (name.y + name.height / 2))).toBeLessThan(5);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
});

test("public country overview groups countries by interest classification and uses concise country names", async ({ page }) => {
  await mockDataset(page, {
    countries: [
      { iso: "CN", status: "emerging" },
      { iso: "SG", status: "very-high" },
      { iso: "SK", status: "high" },
      { iso: "US", status: "emerging" }
    ]
  });
  await page.goto("/global-interest-heat-map.html");
  await expect(page.locator("#global-interest-country-list")).toHaveText(/Singapore[\s\S]*Slovakia[\s\S]*China[\s\S]*USA/);
  await expect(page.locator("#global-interest-country-list")).not.toContainText("People's Republic of China");
});

test("mobile map has no horizontal overflow", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await mockDataset(page);
  await page.goto("/global-interest-heat-map.html");
  await expect(page.locator("#global-interest-globe.leaflet-container")).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
  expect(overflow).toBe(false);
  await page.locator("#global-interest-country-select").selectOption("SG");
  await expect(page.locator("#global-interest-country-status")).toContainText("High Interest");
});

for (const width of [320, 375, 390, 430, 768, 1024, 1280, 1440, 1920]) {
  test(`world overview and assistant stay usable at ${width}px`, async ({ page }) => {
    await page.setViewportSize({width, height: 850});
    await mockDataset(page, {algorithmVersion: "4.0", windowStart: "2026-09-23T00:00:00Z", windowEnd: "2026-09-30T00:00:00Z"});
    await page.goto("/global-interest-heat-map.html");
    const map = page.locator("#global-interest-globe.leaflet-container");
    await expect(map).toBeVisible();
    await expect(page.locator(".oof-global-interest-assistant-dock #lara-root")).toBeAttached();
    const overflow = await page.evaluate(viewportWidth => ({
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth,
      offenders: [...document.querySelectorAll("body *")].map(node => {
        const box = node.getBoundingClientRect();
        return {tag: node.tagName, id: node.id, className: typeof node.className === "string" ? node.className : "",
                left: Math.round(box.left), right: Math.round(box.right), width: Math.round(box.width)};
      }).filter(node => node.right > viewportWidth + 1 && node.left < viewportWidth && node.width > 0).slice(0, 15)
    }), width);
    if (overflow.scrollWidth > width) console.log("Horizontal overflow diagnostics:", JSON.stringify(overflow));
    expect(overflow.scrollWidth).toBeLessThanOrEqual(width);
    const title = await page.locator(".top-fixed-header .page-title").evaluate(node => ({
      clientWidth: node.clientWidth, scrollWidth: node.scrollWidth,
      right: node.getBoundingClientRect().right
    }));
    expect(title.scrollWidth).toBeLessThanOrEqual(title.clientWidth);
    expect(title.right).toBeLessThanOrEqual(width);
    const positions = await page.evaluate(() => {
      const bounds = document.querySelector("#global-interest-globe").getBoundingClientRect();
      return [...document.querySelectorAll(".oof-country-label-marker")].filter(node => ["USA", "Brazil"].includes(node.textContent.trim())).map(node => {
        const label = node.getBoundingClientRect();
        return {text: node.textContent.trim(), visible: label.right > bounds.left && label.left < bounds.right};
      });
    });
    expect(positions.find(item => item.text === "USA")?.visible).toBe(true);
    expect(positions.find(item => item.text === "Brazil")?.visible).toBe(true);
    const lara = page.locator(".oof-global-interest-assistant-dock #lara-root");
    await expect(lara).toHaveCSS("position", "static");
    await lara.locator(".lara-launch").click();
    await expect(lara.locator(".lara-panel.is-open")).toBeVisible();
    await lara.locator(".lara-close").click();
    await expect(lara.locator(".lara-panel.is-open")).toHaveCount(0);
  });
}

test("stale warning and geometry fallback remain non-destructive", async ({ page }) => {
  await mockDataset(page, { lastCheckedAt: "2020-01-01T00:00:00Z", generatedAt: "2020-01-01T00:00:00Z" });
  await page.goto("/global-interest-heat-map.html");
  await expect(page.locator("#global-interest-stale-warning")).toBeVisible();

  const fallbackPage = await page.context().newPage();
  await mockDataset(fallbackPage);
  await fallbackPage.route("**/assets/data/ne_50m_admin_0_countries.geojson", route => route.abort());
  await fallbackPage.goto("/global-interest-heat-map.html");
  await expect(fallbackPage.locator("#global-interest-fallback")).toBeVisible();
  await expect(fallbackPage.locator("#global-interest-country-select")).toBeVisible();
  await fallbackPage.locator("#global-interest-country-select").selectOption("SG");
  await expect(fallbackPage.locator("#global-interest-country-status")).toContainText("High Interest");
});
