const { test, expect } = require('@playwright/test');

test('desktop: stream, history range, settings, alert and source recovery', async ({ page, request }) => {
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('/');
  await expect(page.getByText('MODE DEMO', { exact: true })).toBeVisible();
  await expect(page.locator('#connectionStatus')).toHaveText('Terhubung');
  await expect(page.locator('#binanceStatus')).toHaveText('Segar');
  await expect(page.locator('#priceEmpty')).toBeHidden();
  expect(await page.evaluate(() => document.documentElement.scrollHeight <= innerHeight + 1)).toBeTruthy();
  await page.getByRole('link', { name: 'Grafik historis', exact: true }).click();
  await expect(page).toHaveURL(/\/history\?/);
  await page.getByLabel('Rentang waktu', { exact: true }).selectOption('5');
  await expect(page.getByLabel('Rentang waktu', { exact: true })).toHaveValue('5');
  await expect(page.locator('#historyCaption')).toHaveText('5 menit terakhir · WIB');
  await page.getByRole('tab', { name: 'Selisih', exact: true }).click();
  await expect(page.locator('#spreadPanel')).toBeVisible();
  await expect(page.locator('#pricePanel')).toBeHidden();
  await page.getByRole('tab', { name: 'Tick terbaru', exact: true }).click();
  await expect(page.locator('#activityPanel')).toBeVisible();
  await page.getByRole('tab', { name: 'Harga', exact: true }).click();
  await page.getByLabel('Rentang waktu', { exact: true }).selectOption('60');
  await expect(page.locator('#priceChart')).toHaveAttribute('data-minutes', '60');
  await page.screenshot({ path: 'artifacts/dashboard-history.png', animations: 'disabled' });
  await page.getByRole('link', { name: 'Ikhtisar pasar', exact: true }).click();
  await page.getByRole('button', { name: 'Atur ambang alert', exact: true }).click();
  await page.getByLabel('Ambang selisih (%)', { exact: true }).fill('0.5');
  await page.getByRole('button', { name: 'Simpan pengaturan', exact: true }).click();
  await expect(page.locator('#settingsDialog')).not.toBeVisible();
  await expect(page.locator('#thresholdLabel')).toHaveText('0,50%');
  await page.getByRole('button', { name: 'Kontrol demo', exact: true }).click();
  await page.getByRole('button', { name: 'Uji selisih +0,8%', exact: true }).click();
  await expect(page.locator('.alert-item')).not.toHaveCount(0);
  await page.getByRole('button', { name: 'Jeda Coinbase', exact: true }).click();
  await expect(page.locator('#coinbaseStatus')).toHaveText('Basi');
  await expect(page.locator('#spreadValue')).toHaveText('—');
  await page.getByRole('button', { name: 'Lanjutkan Coinbase', exact: true }).click();
  await expect(page.locator('#coinbaseStatus')).toHaveText('Segar');
  await page.getByRole('button', { name: 'Tutup kontrol demo', exact: true }).click();
  const exportResponse = await request.get('/api/export?minutes=5');
  expect(exportResponse.headers()['content-type']).toContain('text/csv');
  expect(await exportResponse.text()).toContain('simulated');
  await page.locator('#toast').waitFor({ state: 'hidden' });
  await page.screenshot({ path: 'artifacts/dashboard-desktop.png', fullPage: true, animations: 'disabled' });
  expect(errors).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
});

test('mobile: responsive dashboard and accessible navigation', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  await expect(page.locator('#binanceStatus')).toHaveText('Segar');
  await expect(page.locator('#priceEmpty')).toBeHidden();
  await page.getByRole('button', { name: 'Buka navigasi', exact: true }).click();
  await expect(page.locator('#sidebar')).toHaveClass(/open/);
  await page.getByRole('link', { name: 'Grafik historis', exact: true }).click();
  await expect(page.locator('#sidebar')).not.toHaveClass(/open/);
  await expect(page.locator('#breadcrumbTitle')).toHaveText('Grafik historis');
  await expect(page.locator('#sidebar')).toHaveCSS('transform', 'matrix(1, 0, 0, 1, -230, 0)');
  await page.screenshot({ path: 'artifacts/dashboard-mobile.png', fullPage: true, animations: 'disabled' });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
});

test('multi-coin pages preserve filters, deep links, and browser history', async ({ page, request }) => {
  await page.goto('/');
  await page.getByLabel('Pilih koin', { exact: true }).selectOption('ETH');
  await expect(page.locator('#assetName')).toHaveText('Ethereum');
  await expect(page.locator('#coinbaseStatus')).toHaveText('Segar');
  await expect(page.locator('#binancePrice')).not.toContainText('97,');
  const eth = await request.get('/api/prices/latest?symbol=ETH');
  expect((await eth.json()).symbol).toBe('ETH');
  await page.getByRole('link', { name: 'Alert harga', exact: false }).click();
  await expect(page).toHaveURL(/\/alerts\?symbol=ETH/);
  await expect(page.locator('#alertsTitle')).toHaveText('Alert harga ETH');
  await page.getByRole('button', { name: 'Pilih Solana', exact: true }).click();
  await expect(page).toHaveURL(/symbol=SOL/);
  await expect(page.locator('#assetName')).toHaveText('Solana');
  await page.goBack();
  await expect(page.locator('#assetSelect')).toHaveValue('ETH');
  await page.getByRole('link', { name: 'Status pipeline', exact: true }).click();
  await expect(page.locator('#pipeline')).toBeVisible();
  await expect(page.locator('#alerts')).toBeHidden();
  expect(await page.evaluate(() => document.documentElement.scrollHeight <= innerHeight + 1)).toBeTruthy();
  await page.goto('/history?symbol=SOL&chart=spread&minutes=15');
  await expect(page.getByRole('tab', { name: 'Selisih', exact: true })).toHaveAttribute('aria-selected', 'true');
  await expect(page.locator('#assetSelect')).toHaveValue('SOL');
  await expect(page.locator('#spreadEmpty')).toBeHidden();
  await page.reload();
  await expect(page.locator('#assetSelect')).toHaveValue('SOL');
  await expect(page.locator('#spreadPanel')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
});

test('ordinary browser windows fit every desktop page without fullscreen', async ({ page }) => {
  await page.goto('/');
  await expect(page.locator('#binanceStatus')).toHaveText('Segar');
  for (const viewport of [{ width: 1280, height: 650 }, { width: 1440, height: 900 }, { width: 1024, height: 700 }]) {
    await page.setViewportSize(viewport);
    for (const name of ['Ikhtisar pasar', 'Grafik historis', 'Alert harga', 'Status pipeline']) {
      await page.getByRole('link', { name, exact: name !== 'Alert harga' }).click();
      expect(await page.evaluate(() => ({
        fits: document.documentElement.scrollHeight <= innerHeight + 1 && document.documentElement.scrollWidth <= innerWidth,
        mainFits: document.getElementById('mainContent').scrollHeight <= document.getElementById('mainContent').clientHeight + 1,
        fullscreen: document.fullscreenElement !== null,
      }))).toEqual({ fits: true, mainFits: name !== 'Ikhtisar pasar', fullscreen: false });
      if (name === 'Status pipeline') {
        expect(await page.locator('#pipeline').evaluate(node => node.scrollHeight <= node.clientHeight + 1)).toBeTruthy();
        await expect(page.locator('#healthLink')).toBeInViewport({ ratio: 1 });
      }
    }
  }
});

test('time windows work on overview and history with matching export and deep links', async ({ page, request }) => {
  await page.goto('/?symbol=ETH');
  const range = page.getByLabel('Rentang waktu', { exact: true });
  await expect(range).toBeVisible();
  expect(await range.locator('option').allTextContents()).toEqual([
    '5 menit terakhir', '15 menit terakhir', '30 menit terakhir', '1 jam terakhir',
    '3 jam terakhir', '6 jam terakhir', '12 jam terakhir', '24 jam terakhir',
  ]);
  for (const [minutes, bucket, label] of [[5, 5, '5 menit'], [15, 5, '15 menit'], [30, 5, '30 menit'], [60, 5, '1 jam'], [180, 15, '3 jam'], [360, 30, '6 jam'], [720, 60, '12 jam'], [1440, 120, '24 jam']]) {
    await range.selectOption(String(minutes));
    await expect(page.locator('#priceChart')).toHaveAttribute('data-minutes', String(minutes));
    await expect(page.locator('#priceChart')).toHaveAttribute('data-bucket-seconds', String(bucket));
    await expect(page.locator('#historyCaption')).toHaveText(`${label} terakhir · WIB`);
    const exportURL = new URL(await page.locator('#exportLink').getAttribute('href'), page.url());
    expect(exportURL.searchParams.get('minutes')).toBe(String(minutes));
    expect(exportURL.searchParams.get('bucket_seconds')).toBe(String(bucket));
    expect(exportURL.searchParams.get('symbol')).toBe('ETH');
  }
  const response = await request.get(await page.locator('#exportLink').getAttribute('href'));
  expect(response.ok()).toBeTruthy();
  expect(response.headers()['content-disposition']).toContain('ETH');
  await page.getByRole('link', { name: 'Grafik historis', exact: true }).click();
  await expect(range).toHaveValue('1440');
  await page.getByRole('tab', { name: 'Selisih', exact: true }).click();
  await page.reload();
  await expect(range).toHaveValue('1440');
  await expect(page.locator('#spreadChart')).toHaveAttribute('data-minutes', '1440');
  await range.selectOption('30');
  await page.goBack();
  await expect(range).toHaveValue('1440');
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(range).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
});
