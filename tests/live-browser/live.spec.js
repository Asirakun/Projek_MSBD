const { test, expect } = require('@playwright/test');

test('real exchange dashboard shows every coin, live stream and durable history', async ({ page, request }) => {
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('/');
  await expect(page.locator('#connectionStatus')).toHaveText('Terhubung');
  await expect(page.getByText('DATA BURSA', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Kontrol demo', exact: true })).toBeHidden();
  for (const symbol of ['BTC', 'ETH', 'SOL']) {
    await page.getByLabel('Pilih koin', { exact: true }).selectOption(symbol);
    await expect(page.locator('#connectionStatus')).toHaveText('Terhubung');
    await expect(page.locator('#priceChart')).toHaveAttribute('data-symbol', symbol);
    await expect(page.locator('#priceEmpty')).toBeHidden();
    const response = await request.get(`/api/prices/latest?symbol=${symbol}`);
    const snapshot = await response.json();
    expect(snapshot.mode).toBe('live');
    expect(snapshot.simulated).toBe(false);
    for (const source of ['binance', 'coinbase']) expect(snapshot.prices[source].price).toBeGreaterThan(0);
    const csv = await request.get(`/api/export?symbol=${symbol}&minutes=5`);
    expect(csv.ok()).toBeTruthy();
    expect(await csv.text()).toContain(`False,${symbol}`);
  }
  await page.getByLabel('Pilih koin', { exact: true }).selectOption('BTC');
  await page.screenshot({ path: 'artifacts/live-dashboard.png', animations: 'disabled' });
  expect(errors).toEqual([]);
});

test('live navigation fits ordinary desktop windows and preserves chart filters', async ({ page }) => {
  await page.goto('/?symbol=ETH&minutes=30');
  await expect(page.locator('#connectionStatus')).toHaveText('Terhubung');
  for (const name of ['Grafik historis', 'Alert harga', 'Status pipeline', 'Ikhtisar pasar']) {
    await page.getByRole('link', { name, exact: name !== 'Alert harga' }).click();
    expect(await page.evaluate(() => ({
      fits: document.documentElement.scrollHeight <= innerHeight + 1 && document.documentElement.scrollWidth <= innerWidth,
      fullscreen: !!document.fullscreenElement,
    }))).toEqual({ fits: true, fullscreen: false });
    await expect(page.locator('#assetSelect')).toHaveValue('ETH');
  }
  await expect(page.getByLabel('Rentang waktu', { exact: true })).toHaveValue('30');
  await page.getByRole('link', { name: 'Grafik historis', exact: true }).click();
  await page.getByRole('tab', { name: 'Selisih', exact: true }).click();
  await expect(page.locator('#spreadEmpty')).toBeHidden();
  await page.getByLabel('Rentang waktu', { exact: true }).selectOption('1440');
  await expect(page.locator('#spreadChart')).toHaveAttribute('data-bucket-seconds', '120');
  await page.reload();
  await expect(page.getByLabel('Rentang waktu', { exact: true })).toHaveValue('1440');
  await expect(page.locator('#spreadPanel')).toBeVisible();
});

test('live mobile navigation has no horizontal overflow', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/?symbol=SOL');
  await expect(page.locator('#connectionStatus')).toHaveText('Terhubung');
  await page.getByRole('button', { name: 'Buka navigasi', exact: true }).click();
  await page.getByRole('link', { name: 'Grafik historis', exact: true }).click();
  await expect(page.locator('#sidebar')).not.toHaveClass(/open/);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
});
