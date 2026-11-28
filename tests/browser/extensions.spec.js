const { test, expect } = require('@playwright/test');

test('news and simulation fit the same desktop shell and use browser navigation', async ({ page }) => {
  await page.goto('/news?symbol=ETH');
  await expect(page.locator('#newsPage')).toBeVisible();
  await expect(page.locator('#newsNotice')).toContainText('stack live');
  await expect(page.locator('#newsPageTitle')).toHaveText('Berita terkait ETH');
  await page.getByRole('link', { name: 'Transaksi simulasi', exact: true }).click();
  await expect(page.locator('#simulationUser option')).toHaveCount(3);
  await expect(page.locator('#simulationDataStatus')).toContainText('Portofolio');
  await expect(page.locator('#newsPage')).toBeHidden();
  expect(await page.evaluate(() => ({
    fits: document.documentElement.scrollHeight <= innerHeight + 1 && document.documentElement.scrollWidth <= innerWidth,
    mainFits: document.getElementById('mainContent').scrollHeight <= document.getElementById('mainContent').clientHeight + 1,
    fullscreen: !!document.fullscreenElement,
  }))).toEqual({ fits: true, mainFits: true, fullscreen: false });
  await page.goBack();
  await expect(page).toHaveURL(/\/news\?symbol=ETH/);
  await expect(page.locator('#newsPage')).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
});

test('manual virtual order uses a server price and updates the portfolio view', async ({ page }) => {
  await page.goto('/simulation?symbol=BTC');
  await expect(page.locator('#simulationUser option')).toHaveCount(3);
  await expect(page.locator('#binanceStatus')).toHaveText('Segar');
  await page.getByLabel('Jumlah BTC', { exact: true }).fill('0.001');
  await page.getByRole('button', { name: 'Kirim transaksi', exact: true }).click();
  await expect(page.locator('#simulationOrderStatus')).toContainText('Transaksi simulasi berhasil');
  await page.getByRole('tab', { name: 'Riwayat transaksi', exact: true }).click();
  await expect(page.locator('#simulationTable')).toContainText('Beli');
  await page.reload();
  await expect(page.locator('#simulationBalance')).not.toHaveText('—');
  await expect(page.getByRole('button', { name: 'Kirim transaksi', exact: true })).toBeEnabled();
});

test('news fixture renders external titles as text and supports source links', async ({ page }) => {
  await page.route('**/api/news?*', route => route.fulfill({ json: { items: [{
    id: 'fixture-only', title: '<img src=x onerror=alert(1)> Bitcoin rally', content: 'Browser fixture only',
    source: { title: 'Test publication' }, url: 'https://example.com/test-only',
    published_at: new Date().toISOString(), currencies: ['BTC'], sentiment: { label: 'positive' },
  }] } }));
  await page.route('**/api/news/status', route => route.fulfill({ json: { state: 'ok', last_success_at: Date.now(), poll_seconds: 300 } }));
  await page.goto('/news?symbol=BTC');
  await expect(page.locator('.news-card')).toHaveCount(1);
  await expect(page.locator('.news-card a')).toContainText('<img');
  await expect(page.locator('.news-card img')).toHaveCount(0);
  await expect(page.locator('.news-card a')).toHaveAttribute('rel', 'noopener noreferrer');
  await expect(page.locator('.sentiment')).toHaveText('Positif');
});

test('pending request survives reload with its original user coin and quantity', async ({ page }) => {
  await page.goto('/simulation?symbol=SOL');
  const pending = await page.evaluate(() => {
    const order = { request_id: crypto.randomUUID(), user_id: '00000000-0000-0000-0000-000000000002', symbol: 'ETH', side: 'buy', quantity: '0.001' };
    sessionStorage.setItem('crosstick.pendingOrder', JSON.stringify(order));
    return order;
  });
  await page.reload();
  await expect(page.locator('#simulationUser')).toHaveValue(pending.user_id);
  await expect(page.locator('#simulationQuantity')).toHaveValue(pending.quantity);
  await expect(page.locator('#simulationQuantity')).toBeDisabled();
  await expect(page.locator('#simulationQuantityLabel')).toHaveText('Jumlah ETH');
  await expect(page.locator('#binanceStatus')).toHaveText('Segar');
  const sent = page.waitForRequest(request => request.url().endsWith('/api/simulation/orders') && request.method() === 'POST');
  await page.getByRole('button', { name: 'Periksa transaksi', exact: true }).click();
  expect((await sent).postDataJSON()).toEqual(pending);
  await expect(page.locator('#simulationOrderStatus')).toContainText('Transaksi simulasi berhasil');
  await expect(page.locator('#simulationQuantity')).toBeEnabled();
  expect(await page.evaluate(() => sessionStorage.getItem('crosstick.pendingOrder'))).toBeNull();
});
