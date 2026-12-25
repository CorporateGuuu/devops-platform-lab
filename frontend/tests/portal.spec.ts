import { expect, test } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Product catalog' })).toBeVisible();
});

test('searches descriptions in Elasticsearch and restores the live catalog', async ({ page }) => {
  const search = page.getByRole('textbox', { name: 'Search products' });
  await expect(page.getByRole('article')).toHaveCount(3);
  await search.fill('overhead');
  await expect(page.getByRole('article')).toHaveCount(1);
  await expect(page.getByRole('article')).toContainText('Imagery');
  await search.fill('unknownproductxyz');
  await expect(page.getByText('No matching products.', { exact: false }).first()).toBeVisible();
  await page.getByRole('button', { name: 'Clear search' }).first().click();
  await expect(page.getByRole('article')).toHaveCount(3);
});

test('saves a validated assignment and reads its ID back after reload', async ({ page }) => {
  const requester = 'analyst-' + Date.now();
  await page.getByRole('button', { name: 'Request imagery' }).click();
  const submit = page.getByRole('button', { name: 'Submit request' });
  await page.getByLabel('Requester', { exact: true }).fill('   ');
  await expect(submit).toBeDisabled();
  await page.getByLabel('Requester', { exact: true }).fill(requester);
  await page.getByLabel('Priority').selectOption({ label: '4' });
  const posted = page.waitForResponse(r => r.url().endsWith('/api/needs') && r.request().method() === 'POST');
  await submit.click();
  const response = await posted;
  expect(response.status()).toBe(201);
  const need = await response.json();
  expect(need).toMatchObject({ requester, priority: 4, region: 'east', supplier: 'bravo', status: 'TASKED' });
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText('Tasked · bravo');
  await page.getByRole('button', { name: 'Done' }).click();
  await page.getByRole('link', { name: 'View all' }).click();
  await expect(page).toHaveURL(/#requests$/);
  await page.reload();
  await page.getByRole('button', { name: new RegExp(requester) }).click();
  await expect(dialog).toContainText(need.id);
});

test('retains an unfulfillable request and filters it on mobile', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 800 });
  const requester = 'mobile-' + Date.now();
  await page.getByRole('button', { name: 'Request map' }).click();
  await page.getByLabel('Requester', { exact: true }).fill(requester);
  await page.getByLabel('Region').selectOption('north');
  await page.getByRole('button', { name: 'Submit request' }).click();
  await expect(page.getByRole('dialog')).toContainText('No supplier covers');
  await page.getByRole('button', { name: 'Done' }).click();
  await page.getByRole('link', { name: 'Requests', exact: true }).click();
  const filter = page.getByLabel('Filter by status');
  await filter.selectOption('UNFULFILLABLE');
  await expect(page.getByRole('button', { name: new RegExp(requester) })).toContainText('Unfulfillable');
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await filter.selectOption('TASKED');
  await expect(page.getByText(requester)).toHaveCount(0);
});

test('reports the three service readiness endpoints', async ({ page }) => {
  await page.getByRole('button', { name: 'Service status' }).click();
  await expect(page.getByRole('dialog').getByText('Ready', { exact: true })).toHaveCount(3);
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).not.toBeVisible();
});
