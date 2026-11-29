const { test, expect } = require('@playwright/test');
const view = chart => chart.evaluate(el => ({ start: +el.dataset.viewStart, end: +el.dataset.viewEnd }));

test('chart is the primary content and SMA / volume use aggregated real OHLC', async ({page}) => {
  const start=Math.floor(Date.now()/60000)*60000-30*60000;
  const points=[];
  for(let i=0;i<30;i++) for(const source of ['binance','coinbase']) {
    points.push({timestamp:start+i*60000+5000,source,price:100+i,open:100+i,high:101+i,low:99+i,close:101+i,quantity:2,samples:3});
    points.push({timestamp:start+i*60000+10000,source,price:101+i,open:101+i,high:103+i,low:100+i,close:102+i,quantity:3,samples:4});
  }
  await page.route('**/api/prices/history?minutes=**',route=>route.fulfill({json:{points}}));
  await page.goto('/?symbol=BTC');
  const chart=page.locator('#priceChart'),readout=page.locator('#priceReadout');
  await expect(chart).toHaveAttribute('data-candle-interval','60');
  await expect(readout.locator('.ohlc-values')).toHaveText('O $129.00   H $132.00   L $128.00   C $131.00');
  await expect(readout).toHaveAttribute('data-sma','121.5');
  await expect(readout).toHaveAttribute('data-volume','5');
  const graph=await page.locator('#pricePanel').boundingBox(),heatmap=await page.locator('.market-heatmap').boundingBox(),cards=await page.locator('#priceCards').boundingBox();
  expect(cards.y+cards.height).toBeLessThan(graph.y);
  expect(graph.height).toBeGreaterThan(400);
  expect(heatmap.x).toBeGreaterThan(graph.x+graph.width);
  expect(Math.abs(heatmap.y-graph.y)).toBeLessThan(2);
  await expect(page.locator('#priceReadout')).toBeInViewport();
  await page.getByRole('button',{name:'Tampilkan SMA 20',exact:true}).click();
  await expect(readout.locator('.sma-value')).toHaveText('SMA 20 nonaktif');
  await page.getByLabel('Interval candle',{exact:true}).selectOption('300');
  await expect(chart).toHaveAttribute('data-candle-interval','300');
  await expect(readout.locator('.candle-heading strong')).toContainText('5m');
  await page.getByLabel('Rentang waktu',{exact:true}).selectOption('1440');
  await expect(chart).toHaveAttribute('data-bucket-seconds','120');
  await expect(page.locator('#candleInterval option[value="5"]')).toBeDisabled();
  await expect(page.locator('#candleInterval')).toHaveValue('auto');
});

test('heatmap stays on overview; candles support zoom, drag, inspect and reset', async ({ page }) => {
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('/?symbol=BTC');
  await expect(page.locator('.heatmap-tile')).toHaveCount(3);
  await expect(page.locator('#heatmapCaption')).toContainText('pembaruan 15 dtk');
  await page.getByRole('button', { name: 'Lihat grafik Ethereum', exact: true }).click();
  await expect(page).toHaveURL(/\/\?symbol=ETH/);
  await expect(page.locator('#assetName')).toHaveText('Ethereum');
  await expect(page.locator('[data-heat-asset=ETH]')).toHaveAttribute('aria-pressed','true');
  const chart = page.locator('#priceChart');
  await expect(chart).toHaveAttribute('data-symbol','ETH');
  await expect(page.locator('#priceReadout .ohlc-values')).toContainText('O $');
  await chart.scrollIntoViewIfNeeded();
  const original = await view(chart);
  await page.getByRole('button', { name: 'Zoom in grafik harga', exact: true }).click();
  const zoomed = await view(chart);
  expect(zoomed.end-zoomed.start).toBeLessThan((original.end-original.start)*.8);
  const box = await chart.boundingBox();
  await page.mouse.move(box.x+box.width*.45, box.y+box.height*.5);
  await page.mouse.down();
  await page.mouse.move(box.x+box.width*.65, box.y+box.height*.5, {steps:8});
  await page.mouse.up();
  expect((await view(chart)).start).toBeLessThan(zoomed.start);
  await page.mouse.move(box.x+box.width*.5, box.y+box.height*.5);
  await expect(page.locator('#priceTooltip')).toContainText('Open');
  await expect(page.locator('#priceTooltip')).toContainText('High');
  await expect(page.locator('#priceTooltip')).toContainText('Volume');
  await page.mouse.click(box.x+box.width*.5, box.y+box.height*.5);
  await page.mouse.move(10,10);
  await expect(page.locator('#priceTooltip')).toContainText('terkunci');
  const pinned = await page.locator('#priceTooltip').textContent();
  const frozen = await view(chart);
  // A periodic history update must not move the user's inspected candle or viewport.
  await page.waitForResponse(r => r.url().includes('/api/prices/history?minutes=') && r.status() === 200);
  await expect(page.locator('#priceTooltip')).toHaveText(pinned);
  expect(await view(chart)).toEqual(frozen);
  await page.getByLabel('Bursa candle', {exact:true}).selectOption('coinbase');
  await expect(chart).toHaveAttribute('data-source','coinbase');
  await chart.focus(); await page.keyboard.press('ArrowLeft');
  await expect(page.locator('#priceTooltip')).toContainText('Coinbase');
  await page.keyboard.press('Escape');
  await expect(page.locator('#priceTooltip')).toBeHidden();
  await chart.hover(); await page.mouse.wheel(0,-200);
  await expect.poll(async()=>{const v=await view(chart);return v.end-v.start;}).toBeLessThan(frozen.end-frozen.start);
  await page.getByRole('button', { name: 'Reset grafik harga ke live', exact:true }).click();
  const reset=await view(chart); expect(reset.end-reset.start).toBe(3600000);
  await page.getByRole('button', { name:'Garis',exact:true }).click();
  await expect(chart).toHaveAttribute('data-mode','line');
  await page.getByRole('button', { name:'Candle',exact:true }).click();
  await page.getByLabel('Rentang waktu',{exact:true}).selectOption('5');
  await expect(chart).toHaveAttribute('data-minutes','5');
  await expect.poll(async()=>{const v=await view(chart);return v.end-v.start;}).toBe(300000);
  await expect(page.locator('#heatmapCaption')).toContainText('5 menit');
  await page.getByLabel('Rentang waktu',{exact:true}).selectOption('60');
  await expect(chart).toHaveAttribute('data-minutes','60');
  await page.setViewportSize({width:1440,height:1000});
  await page.locator('#mainContent').evaluate(el=>el.scrollTop=0);
  await page.screenshot({path:'artifacts/market-overview.png',fullPage:true});
  expect(errors).toEqual([]);
});

test('mobile controls and empty or failed heatmap data stay usable', async ({page}) => {
  await page.setViewportSize({width:390,height:844});
  let heatmapCalls = 0;
  await page.route('**/api/market/overview?minutes=*', route => {
    heatmapCalls++;
    if (new URL(route.request().url()).searchParams.get('minutes') === '30') {
      return route.fulfill({status:503,json:{detail:'offline'}});
    }
    return route.fulfill({json:{simulated:true,assets:[
      {symbol:'BTC',price:100,change_pct:2,status:'fresh'},
      {symbol:'ETH',price:300,change_pct:null,status:'waiting_history'},
      {symbol:'SOL',price:110,change_pct:null,status:'stale'},
    ]}});
  });
  await page.goto('/?symbol=BTC');
  await expect(page.locator('[data-heat-asset=ETH] .heatmap-state')).toHaveText('Menunggu histori');
  await expect(page.locator('[data-heat-asset=SOL] .heatmap-state')).toHaveText('Harga terakhir · data basi');
  expect(heatmapCalls).toBe(1);
  await expect(page.locator('#priceReadout .ohlc-values')).toContainText('O $');
  await page.getByRole('button',{name:'Zoom in grafik harga',exact:true}).click();
  const chart=page.locator('#priceChart'), zoomed=await view(chart);
  expect(zoomed.end-zoomed.start).toBeLessThan(3600000);
  await page.getByRole('button',{name:'Geser grafik harga ke kiri',exact:true}).click();
  expect((await view(chart)).start).toBeLessThan(zoomed.start);
  await page.getByLabel('Rentang waktu',{exact:true}).selectOption('30');
  await expect(page.locator('[data-heat-asset=SOL] .heatmap-price')).toHaveText('Tidak tersedia');
  await expect(chart).toHaveAttribute('data-minutes','30');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBeTruthy();
  await page.evaluate(()=>window.scrollTo(0,0));
  await page.screenshot({path:'artifacts/market-mobile.png',fullPage:true});
});
