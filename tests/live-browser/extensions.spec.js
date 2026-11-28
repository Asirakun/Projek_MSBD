const { test, expect } = require('@playwright/test');

test('live news status is honest and virtual trades settle through Kafka', async ({ page, request }) => {
  const control = await (await request.get('/api/simulation/control')).json();
  await request.put('/api/simulation/control', { data: { enabled: false } });
  try {
    await page.goto('/news?symbol=BTC');
    await expect(page.locator('#newsPage')).toBeVisible();
    const status = await (await request.get('/api/news/status')).json();
    if (!status.configured) await expect(page.locator('#newsNotice')).toContainText('Token CryptoPanic');
    await page.screenshot({ path: 'artifacts/extension-news.png', animations: 'disabled' });
    await page.getByRole('link', { name: 'Transaksi simulasi', exact: true }).click();
    await expect(page.locator('#simulationUser option')).toHaveCount(3);
    await page.getByLabel('Pengguna simulasi', { exact: true }).selectOption('00000000-0000-0000-0000-000000000002');
    await page.getByLabel('Jumlah BTC', { exact: true }).fill('0.0001');
    let response;
    // Live quotes may expire between the push shown in the UI and the POST.
    // Retry only a freshness rejection: the API has not created an order then.
    for (let attempt = 0; attempt < 10; attempt++) {
      await expect(page.locator('#binanceStatus')).toHaveText('Segar');
      const orderResponse = page.waitForResponse(result => result.url().endsWith('/api/simulation/orders') && result.request().method() === 'POST');
      await page.getByRole('button', { name: 'Kirim transaksi', exact: true }).click();
      response = await orderResponse;
      if (response.status() !== 409) break;
      expect((await response.json()).detail).toContain('Harga Binance belum segar');
      await expect(page.getByRole('button', { name: 'Kirim transaksi', exact: true })).toBeEnabled();
      await expect.poll(async () => {
        const snapshot = await (await request.get('/api/prices/latest?symbol=BTC')).json();
        return snapshot.prices.binance.age_ms ?? Infinity;
      }, { timeout: 10000, intervals: [200] }).toBeLessThan(500);
    }
    expect(response.ok()).toBeTruthy();
    const originalBody = response.request().postDataJSON();
    await expect(page.locator('#simulationOrderStatus')).toContainText('Transaksi simulasi berhasil', { timeout: 30000 });
    const before = await (await request.get(`/api/simulation/portfolio/${originalBody.user_id}`)).json();
    const repeated = await request.post('/api/simulation/orders', { data: originalBody });
    expect(repeated.ok()).toBeTruthy();
    expect((await repeated.json()).status).toBe('filled');
    const after = await (await request.get(`/api/simulation/portfolio/${originalBody.user_id}`)).json();
    expect(after.balance).toBe(before.balance);
    await page.getByRole('tab', { name: 'Riwayat transaksi', exact: true }).click();
    await expect(page.locator('#simulationTable')).toContainText('Bima');
    expect(await page.evaluate(() => ({
      mainFits: document.getElementById('mainContent').scrollHeight <= document.getElementById('mainContent').clientHeight + 1,
      full: !!document.fullscreenElement,
    }))).toEqual({ mainFits: true, full: false });
    await page.screenshot({ path: 'artifacts/extension-simulation.png', animations: 'disabled' });
  } finally {
    await request.put('/api/simulation/control', { data: { enabled: control.enabled } });
  }
});
