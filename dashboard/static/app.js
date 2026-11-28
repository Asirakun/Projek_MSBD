"use strict";

(() => {
  const $ = (id) => document.getElementById(id);
  const money = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2 });
  const number = new Intl.NumberFormat("id-ID", { maximumFractionDigits: 1 });
  const clock = new Intl.DateTimeFormat("id-ID", { timeZone: "Asia/Jakarta", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
  const chartClock = new Intl.DateTimeFormat("id-ID", { timeZone: "Asia/Jakarta", hour: "2-digit", minute: "2-digit", hour12: false });
  const datedChartClock = new Intl.DateTimeFormat("id-ID", { timeZone: "Asia/Jakarta", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: false });
  const chartDay = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Jakarta", year: "numeric", month: "2-digit", day: "2-digit" });
  const timeRanges = new Map([[5, 5], [15, 5], [30, 5], [60, 5], [180, 15], [360, 30], [720, 60], [1440, 120]]);
  const rangeLabel = value => value < 60 ? `${value} menit` : `${value / 60} jam`;
  const bucketSeconds = () => timeRanges.get(minutes);
  const colors = { binance: "#b5ef65", coinbase: "#82a1ff", grid: "#242b35", label: "#99a5b8", threshold: "#b99b5f" };
  let snapshot = null, lastReceivedAt = 0, minutes = 60, socket = null, retry = 500;
  let selectedSymbol = "BTC", availableAssets = [], pageName = "overview", chartTab = "prices";
  const pages = {
    overview: { path: "/", title: "Ikhtisar pasar", description: "Harga terbaru dan selisih antar bursa dalam satu pandangan." },
    history: { path: "/history", title: "Grafik historis", description: "Jelajahi tren harga, selisih, dan tick dalam satu halaman." },
    alerts: { path: "/alerts", title: "Alert harga", description: "Pantau alert dari koin yang dipilih dan atur ambangnya." },
    pipeline: { path: "/pipeline", title: "Status pipeline", description: "Periksa kesegaran sumber, layanan data, dan metrik pemrosesan." },
    news: { path: "/news", title: "Berita kripto", description: "Berita terbaru dan sentimen untuk koin pilihan." },
    simulation: { path: "/simulation", title: "Transaksi simulasi", description: "Latihan beli dan jual dengan dana virtual serta harga Binance." },
  };
  let reconnectTimer, toastTimer, historyController, historyVersion = 0, historyLoading = false;
  let pricePoints = [], spreadPoints = [], latestTicks = [], health = null, lastAlertIds = null;
  const lastTick = { binance: 0, coinbase: 0 };
  const emptyAlertTemplate = $("alertsList").firstElementChild.cloneNode(true);
  let chartPointer = null, paintQueued = false;

  const fmtMoney = (value) => Number.isFinite(value) ? money.format(value) : "—";
  const fmtPct = (value, digits = 2) => Number.isFinite(value) ? `${value > 0 ? "+" : ""}${value.toFixed(digits).replace(".", ",")}%` : "—%";
  const thresholdText = (value) => value > 0 && value < 0.001
    ? value.toExponential(2).replace(".", ",")
    : value.toLocaleString("id-ID", { minimumFractionDigits: 2, maximumFractionDigits: 3 });
  const icon = (name) => { const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"); const use = document.createElementNS("http://www.w3.org/2000/svg", "use"); use.setAttribute("href", `#i-${name}`); svg.append(use); return svg; };
  const text = (tag, content, className) => { const node = document.createElement(tag); node.textContent = content; if (className) node.className = className; return node; };

  async function api(path, options = {}) {
    const url = new URL(path, location.origin);
    if (url.pathname !== "/api/assets" && !url.searchParams.has("symbol")) url.searchParams.set("symbol", selectedSymbol);
    const response = await fetch(url, { ...options, headers: { ...(options.body ? { "Content-Type": "application/json" } : {}), ...options.headers }, cache: "no-store" });
    if (!response.ok) {
      let detail = `Layanan tidak tersedia (${response.status})`;
      try { const data = await response.json(); if (typeof data.detail === "string") detail = data.detail; } catch { /* Retain HTTP error. */ }
      throw new Error(detail);
    }
    return response.json();
  }

  function toast(message, error = false) {
    clearTimeout(toastTimer);
    $("toast").classList.toggle("error", error);
    $("toast").querySelector("span").textContent = message;
    $("toast").hidden = false;
    toastTimer = setTimeout(() => { $("toast").hidden = true; }, 4500);
  }

  function setConnection(connected) {
    const pill = $("connectionStatus");
    pill.replaceChildren(document.createElement("i"), document.createTextNode(connected ? "Terhubung" : "Menyambungkan"));
    pill.classList.toggle("disconnected", !connected);
  }

  function connect() {
    if (socket && [WebSocket.CONNECTING, WebSocket.OPEN].includes(socket.readyState)) return;
    const activeSocket = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/prices?symbol=${selectedSymbol}`);
    socket = activeSocket;
    activeSocket.addEventListener("open", () => { if (socket === activeSocket) { retry = 500; setConnection(true); } });
    activeSocket.addEventListener("message", ({ data }) => {
      try {
        const next = JSON.parse(data);
        if (socket !== activeSocket || next.type !== "snapshot" || next.symbol !== selectedSymbol) return;
        snapshot = next;
        lastReceivedAt = Date.now();
        renderSnapshot();
      } catch (error) { console.error("Price update could not be displayed", error); }
    });
    activeSocket.addEventListener("close", () => {
      if (socket !== activeSocket) return;
      setConnection(false);
      clearTimeout(reconnectTimer);
      reconnectTimer = setTimeout(connect, retry);
      retry = Math.min(retry * 2, 8000);
    });
    activeSocket.addEventListener("error", () => activeSocket.close());
  }

  function renderSnapshot() {
    if (!snapshot) return;
    document.body.dataset.loading = "false";
    const { prices, comparison, threshold, metrics } = snapshot;
    $("modeTag").textContent = snapshot.simulated ? (snapshot.mode === "demo" ? "MODE DEMO" : "SIMULASI PIPELINE") : "DATA BURSA";
    $("modeDescription").textContent = snapshot.simulated
      ? "Data sintetis untuk demonstrasi. Harga ini bukan harga pasar aktual."
      : "Harga langsung dari Binance dan Coinbase. Koneksi diperbarui secara otomatis.";
    $("modeBanner").classList.toggle("live", !snapshot.simulated);
    $("demoToggle").hidden = snapshot.mode !== "demo";
    $("thresholdLabel").textContent = `${thresholdText(threshold)}%`;
    $("chartThreshold").textContent = `${thresholdText(threshold)}%`;
    $("cooldownLabel").textContent = snapshot.cooldown_seconds;
    $("latencyValue").replaceChildren(document.createTextNode(number.format(metrics.latency_p95_ms || 0)), text("small", "ms"));
    $("throughputValue").textContent = number.format(metrics.events_per_second || 0);
    $("eventCount").textContent = `${number.format(metrics.events_processed || 0)} event diproses`;
    for (const source of ["binance", "coinbase"]) {
      const price = prices[source];
      $(source + "Price").replaceChildren(document.createTextNode(fmtMoney(price.price)), text("span", "USD"));
      $("legend" + (source === "binance" ? "Binance" : "Coinbase")).textContent = fmtMoney(price.price);
      const first = pricePoints.find(p => p[source] != null)?.[source];
      const change = first && price.price ? (price.price - first) / first * 100 : null;
      $(source + "Change").textContent = fmtPct(change);
      $(source + "Change").classList.toggle("negative", change < 0);
      if (price.source_timestamp && price.source_timestamp !== lastTick[source]) {
        lastTick[source] = price.source_timestamp;
        latestTicks.unshift({ ...price, ageOnArrival: Math.max(0, snapshot.server_timestamp - price.source_timestamp) });
      }
    }
    latestTicks.sort((a, b) => b.source_timestamp - a.source_timestamp);
    latestTicks = latestTicks.slice(0, 30);
    renderTickTable();
    renderFreshness();
    const alertIds = snapshot.alerts.map(a => a.id).join("|");
    if (alertIds !== lastAlertIds || !$("alertsList").children.length) { renderAlerts(snapshot.alerts); lastAlertIds = alertIds; }
    $("alertCount").textContent = snapshot.alerts.length;
    $("navAlertCount").textContent = snapshot.alerts.length;
    if (snapshot.demo) {
      const paused = snapshot.demo.paused_sources.includes("coinbase");
      $("pauseButton").textContent = paused ? "Lanjutkan Coinbase" : "Jeda Coinbase";
      $("pauseButton").dataset.paused = String(paused);
      if (snapshot.demo.spike_active) $("demoFeedback").textContent = "Skenario aktif: harga Binance dinaikkan 0,8% selama 8 detik. Alert mengikuti ambang dan cooldown.";
      else if (paused) $("demoFeedback").textContent = "Coinbase dijeda. Perbandingan ditandai basi setelah jendela kesegaran terlewati.";
      else $("demoFeedback").textContent = "Kedua sumber berjalan. Gunakan skenario untuk menguji alert dan kesegaran data.";
    }
    renderPipeline();
    schedulePaint();
    // Data freshness is derived again below, including when both sources stop.
    void comparison;
  }

  function renderFreshness() {
    $("topClock").textContent = clock.format(new Date()) + " WIB";
    if (!snapshot) return;
    const now = snapshot.server_timestamp + (Date.now() - lastReceivedAt);
    let fresh = true;
    for (const source of ["binance", "coinbase"]) {
      const tick = snapshot.prices[source];
      const age = tick.source_timestamp ? Math.max(0, now - tick.source_timestamp) : null;
      const sourceFresh = age !== null && age < snapshot.stale_threshold_ms;
      fresh = fresh && sourceFresh;
      $(source + "Status").textContent = sourceFresh ? "Segar" : tick.price ? "Basi" : "Menunggu";
      $(source + "Status").classList.toggle("stale", !sourceFresh);
      $(source + "Age").textContent = age === null ? "Menunggu data" : age < 1000 ? `${Math.round(age)} ms lalu` : `${(age / 1000).toFixed(1).replace(".", ",")} dtk lalu`;
    }
    const comp = snapshot.comparison;
    fresh = fresh && comp.status === "fresh";
    $("spreadCard").classList.toggle("stale", !fresh);
    $("spreadCard").classList.toggle("exceeded", fresh && comp.threshold_exceeded);
    $("spreadValue").textContent = fresh ? `${comp.diff >= 0 ? "+" : "−"}${fmtMoney(Math.abs(comp.diff))}` : "—";
    $("spreadPercent").textContent = fresh ? fmtPct(comp.diff_pct, 3) : "—%";
    $("spreadDescription").textContent = fresh
      ? (comp.diff > 0 ? "Binance lebih tinggi dari Coinbase" : comp.diff < 0 ? "Coinbase lebih tinggi dari Binance" : "Harga kedua bursa setara")
      : comp.status === "waiting" ? "Menunggu kedua sumber harga" : "Data basi · perbandingan dihentikan";
    $("comparisonStatus").textContent = fresh ? (comp.threshold_exceeded ? "Di atas ambang" : "Dalam ambang") : "Tidak dibandingkan";
    $("thresholdFill").style.width = fresh ? `${Math.min(100, Math.abs(comp.diff_pct) / snapshot.threshold * 80)}%` : "0%";
    if (Date.now() - lastReceivedAt > 5000) setConnection(false);
  }

  function renderTickTable() {
    if (!latestTicks.length) return;
    const rows = latestTicks.map(tick => {
      const row = document.createElement("tr");
      row.append(text("td", clock.format(new Date(tick.source_timestamp))));
      const exchange = document.createElement("td"), label = text("span", "", "table-exchange"), marker = document.createElement("i");
      marker.className = tick.source; label.append(marker, document.createTextNode(tick.source === "binance" ? "Binance" : "Coinbase")); exchange.append(label); row.append(exchange);
      row.append(text("td", fmtMoney(tick.price)), text("td", Number(tick.quantity).toFixed(6)), text("td", `${Math.round(tick.ageOnArrival)} ms`));
      const status = document.createElement("td"); status.append(text("span", tick.ageOnArrival < snapshot.stale_threshold_ms ? "Segar" : "Terlambat", "table-status")); row.append(status);
      return row;
    });
    $("ticksBody").replaceChildren(...rows);
  }

  function renderAlerts(alerts) {
    if (!alerts.length) { $("alertsList").replaceChildren(emptyAlertTemplate.cloneNode(true)); return; }
    const nodes = alerts.map(alert => {
      const item = document.createElement("article"); item.className = "alert-item";
      const heading = text("div", "", "alert-item-heading"); heading.append(text("span", `${alert.symbol} · Selisih harga`), text("strong", fmtPct(alert.diff_pct, 3)));
      const info = text("p", alert.diff_pct > 0 ? "Binance lebih tinggi dari Coinbase" : "Coinbase lebih tinggi dari Binance");
      const metadata = text("div", "", "alert-item-time"); metadata.append(text("span", `${clock.format(new Date(alert.timestamp))} WIB`), text("span", `Ambang ${thresholdText(alert.threshold)}%`));
      item.append(heading, info, metadata); return item;
    });
    $("alertsList").replaceChildren(...nodes);
  }

  function renderPipeline() {
    if (!snapshot) return;
    const local = snapshot.mode === "demo";
    const now = snapshot.server_timestamp + (Date.now() - lastReceivedAt);
    const sourcesUp = ["binance", "coinbase"].every(source => {
      const timestamp = snapshot.prices[source].source_timestamp;
      return timestamp && now - timestamp < snapshot.stale_threshold_ms;
    });
    const healthy = sourcesUp && (!health || health.status === "ok");
    $("pipelineStatus").textContent = healthy ? "Berjalan" : "Terbatas";
    $("pipelineStatus").classList.toggle("degraded", !healthy);
    const stages = local
      ? [["Generator lokal", "Simulasi"], ["Normalisasi + pembanding", "Python"], ["Memori + histori lokal", "SQLite"], ["Push ke dashboard", "WebSocket"]]
      : [["Binance + Coinbase", snapshot.simulated ? "Simulasi" : "WebSocket"], ["Broker + consumers", "Kafka"], ["Cache + time series", "Redis / SQL"], ["Push ke dashboard", "WebSocket"]];
    const signature = `${local}|${snapshot.simulated}`;
    if ($("pipelineSteps").dataset.signature !== signature) {
      $("pipelineSteps").dataset.signature = signature;
      $("pipelineSteps").replaceChildren(...stages.map(([name, technology]) => {
        const row = text("div", "", "pipeline-step"), badge = text("span", "", "pipeline-step-icon"); badge.append(icon("check"));
        row.append(badge, text("span", name), text("span", technology)); return row;
      }));
    }
    $("pipelineSteps").querySelectorAll(".pipeline-step").forEach((step, i) => step.classList.toggle("warn", i === 0 ? !sourcesUp : i === 1 ? (!local && health?.services?.kafka !== "up") : i === 2 ? health?.services?.history !== "up" || health?.services?.latest_state !== "up" || (!local && !snapshot.simulated && !health?.pipeline?.assets?.[selectedSymbol]?.history) : i === 3 ? socket?.readyState !== WebSocket.OPEN : !sourcesUp));
    const rows = [["Koin dipantau", `${selectedSymbol} / USD`], ["State terbaru", health?.services?.latest_state === "up" ? "Tersedia" : "Belum tersedia"], ["Penyimpanan histori", health?.services?.history === "up" ? "Tersedia" : "Belum tersedia"], ["Pembaruan dashboard", socket?.readyState === WebSocket.OPEN ? "WebSocket aktif" : "Menyambungkan"]];
    if (!local) rows.push(["Dokumen berita", health?.modules?.news?.mongodb === "up" ? (health.modules.news.state === "needs_configuration" ? "MongoDB aktif · perlu token" : "MongoDB aktif") : "Belum tersedia"], ["Transaksi simulasi", health?.modules?.simulation?.ready ? "Pipeline aktif" : "Memulihkan"]);
    $("serviceStatus").replaceChildren(...rows.map(([label, value]) => { const row = document.createElement("div"); row.append(text("span", label), text("strong", value)); return row; }));
  }

  async function loadHistory({ reportError = false } = {}) {
    if (historyLoading) historyController?.abort();
    historyController = new AbortController();
    const controller = historyController, version = ++historyVersion;
    historyLoading = true;
    $("history").setAttribute("aria-busy", "true");
    try {
      const bucket = bucketSeconds();
      const [prices, comparisons] = await Promise.all([
        api(`/api/prices/history?minutes=${minutes}&bucket_seconds=${bucket}`, { signal: controller.signal }),
        api(`/api/comparison/history?minutes=${minutes}&bucket_seconds=${bucket}`, { signal: controller.signal }),
      ]);
      if (version !== historyVersion) return;
      const buckets = new Map();
      for (const point of prices.points) {
        if (!buckets.has(point.timestamp)) buckets.set(point.timestamp, { timestamp: point.timestamp });
        buckets.get(point.timestamp)[point.source] = point.price;
      }
      pricePoints = [...buckets.values()].sort((a, b) => a.timestamp - b.timestamp);
      spreadPoints = comparisons.points;
      for (const id of ["priceChart", "spreadChart"]) { $(id).dataset.symbol = selectedSymbol; $(id).dataset.minutes = String(minutes); $(id).dataset.bucketSeconds = String(bucket); }
      $("historyCaption").textContent = `${rangeLabel(minutes)} terakhir · WIB`;
      $("chartInterval").textContent = `Agregasi ${bucket < 60 ? `${bucket} detik` : `${bucket / 60} menit`}`;
      $("priceEmpty").hidden = pricePoints.length > 0;
      $("spreadEmpty").hidden = spreadPoints.length > 0;
      $("priceEmpty").textContent = "Belum ada riwayat. Grafik akan terisi saat tick masuk.";
      $("spreadEmpty").textContent = "Menunggu pasangan harga yang segar.";
      const peak = spreadPoints.reduce((max, point) => Math.max(max, point.max_abs_diff_pct || 0), 0);
      $("spreadSummary").textContent = spreadPoints.length ? `Maks. absolut ${peak.toFixed(3).replace(".", ",")}%` : "Hanya membandingkan data segar";
      schedulePaint();
    } catch (error) {
      if (error.name === "AbortError") return;
      $("priceEmpty").hidden = pricePoints.length > 0;
      $("spreadEmpty").hidden = spreadPoints.length > 0;
      $("priceEmpty").textContent = "Riwayat belum tersedia. Mencoba kembali otomatis.";
      $("spreadEmpty").textContent = "Riwayat belum tersedia. Mencoba kembali otomatis.";
      $("historyCaption").textContent = "Histori terputus · mencoba kembali";
      if (reportError) toast("Gagal memuat riwayat: " + error.message, true);
    } finally { if (version === historyVersion) { historyLoading = false; $("history").setAttribute("aria-busy", "false"); } }
  }

  async function loadHealth() {
    const symbol = selectedSymbol;
    try { const [next, modules] = await Promise.all([api("/health"), api("/health/modules").catch(() => null)]); if (symbol !== selectedSymbol) return; health = { ...next, modules }; renderPipeline(); }
    catch { health = { status: "degraded" }; renderPipeline(); }
  }

  function prepareCanvas(canvas) {
    const box = canvas.getBoundingClientRect(), ratio = window.devicePixelRatio || 1;
    if (!box.width || !box.height) return null;
    const width = Math.round(box.width * ratio), height = Math.round(box.height * ratio);
    if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
    const ctx = canvas.getContext("2d"); ctx.setTransform(ratio, 0, 0, ratio, 0, 0); ctx.clearRect(0, 0, box.width, box.height);
    return { ctx, width: box.width, height: box.height };
  }

  function schedulePaint() {
    if (paintQueued) return;
    paintQueued = true;
    requestAnimationFrame(() => { paintQueued = false; drawChart("priceChart", pricePoints, false); drawChart("spreadChart", spreadPoints, true); drawSpark("binance"); drawSpark("coinbase"); });
  }

  function drawChart(id, points, isSpread) {
    const surface = prepareCanvas($(id)); if (!surface) return;
    const { ctx, width, height } = surface;
    const pad = { left: 12, right: isSpread ? 64 : 82, top: 15, bottom: 29 };
    const plot = { x: pad.left, y: pad.top, width: width - pad.left - pad.right, height: height - pad.top - pad.bottom };
    if (plot.width <= 0) return;
    const allValues = points.flatMap(p => isSpread ? [p.diff_pct] : [p.binance, p.coinbase]).filter(Number.isFinite);
    if (isSpread) allValues.push(snapshot?.threshold || 0.5, -(snapshot?.threshold || 0.5), 0);
    let low = allValues.length ? Math.min(...allValues) : 0, high = allValues.length ? Math.max(...allValues) : 1;
    const extra = Math.max((high - low) * 0.18, isSpread ? 0.03 : 5); low -= extra; high += extra;
    const now = snapshot ? snapshot.server_timestamp : Date.now();
    const end = Math.max(now, points.at(-1)?.timestamp || now), start = end - minutes * 60000;
    const timeFormatter = minutes >= 720 || chartDay.format(start) !== chartDay.format(end) ? datedChartClock : chartClock;
    const x = timestamp => plot.x + (timestamp - start) / (end - start) * plot.width;
    const y = value => plot.y + plot.height - (value - low) / (high - low) * plot.height;
    ctx.font = "12px 'Segoe UI',sans-serif"; ctx.textBaseline = "middle"; ctx.lineWidth = 1;
    for (let i = 0; i <= 4; i++) {
      const value = low + (high - low) * (4 - i) / 4, py = y(value);
      ctx.strokeStyle = colors.grid; ctx.setLineDash([3, 5]); ctx.beginPath(); ctx.moveTo(plot.x, py); ctx.lineTo(plot.x + plot.width, py); ctx.stroke(); ctx.setLineDash([]);
      ctx.fillStyle = colors.label; ctx.textAlign = "left"; ctx.fillText(isSpread ? `${value.toFixed(2)}%` : money.format(value), plot.x + plot.width + 11, py);
    }
    ctx.fillStyle = colors.label;
    const labelCount = width < 450 ? (timeFormatter === datedChartClock ? 2 : 3) : 5;
    for (let i = 0; i < labelCount; i++) {
      const timestamp = start + (end - start) * i / (labelCount - 1);
      ctx.textAlign = i === 0 ? "left" : i === labelCount - 1 ? "right" : "center";
      ctx.fillText(timeFormatter.format(new Date(timestamp)), x(timestamp), height - 10);
    }
    ctx.save(); ctx.beginPath(); ctx.rect(plot.x, plot.y - 3, plot.width + 1, plot.height + 6); ctx.clip();
    if (isSpread) {
      const threshold = snapshot?.threshold || 0.5;
      ctx.fillStyle = "#a8cd7810"; ctx.fillRect(plot.x, y(threshold), plot.width, y(-threshold) - y(threshold));
      ctx.strokeStyle = colors.threshold; ctx.lineWidth = 1; ctx.setLineDash([4, 5]);
      for (const value of [threshold, -threshold]) { ctx.beginPath(); ctx.moveTo(plot.x, y(value)); ctx.lineTo(plot.x + plot.width, y(value)); ctx.stroke(); }
      ctx.strokeStyle = "#536047"; ctx.setLineDash([2, 4]); ctx.beginPath(); ctx.moveTo(plot.x, y(0)); ctx.lineTo(plot.x + plot.width, y(0)); ctx.stroke(); ctx.setLineDash([]);
    }
    for (const series of isSpread ? ["diff_pct"] : ["binance", "coinbase"]) {
      ctx.beginPath(); let connected = false, previousTimestamp = 0;
      const stroke = series === "coinbase" ? colors.coinbase : colors.binance;
      for (const point of points) {
        const value = point[series];
        if (!Number.isFinite(value) || point.timestamp < start) { connected = false; continue; }
        const px = x(point.timestamp), py = y(value);
        if (!connected || point.timestamp - previousTimestamp > bucketSeconds() * 3000) ctx.moveTo(px, py); else ctx.lineTo(px, py);
        connected = true; previousTimestamp = point.timestamp;
      }
      ctx.strokeStyle = stroke; ctx.lineWidth = isSpread ? 1.6 : 1.8; ctx.lineJoin = "round"; ctx.stroke();
      const last = points.at(-1);
      if (last && Number.isFinite(last[series]) && end - last.timestamp < bucketSeconds() * 2000) { ctx.beginPath(); ctx.arc(x(last.timestamp), y(last[series]), 2.8, 0, Math.PI * 2); ctx.fillStyle = stroke; ctx.fill(); }
    }
    if (chartPointer?.id === id && points.length) {
      const targetTime = start + (chartPointer.x - plot.x) / plot.width * (end - start);
      const point = points.reduce((nearest, p) => Math.abs(p.timestamp - targetTime) < Math.abs(nearest.timestamp - targetTime) ? p : nearest);
      const px = x(point.timestamp);
      ctx.strokeStyle = "#576477"; ctx.lineWidth = 1; ctx.setLineDash([3, 3]); ctx.beginPath(); ctx.moveTo(px, plot.y); ctx.lineTo(px, plot.y + plot.height); ctx.stroke(); ctx.setLineDash([]);
      const tooltip = $(isSpread ? "spreadTooltip" : "priceTooltip");
      const rows = [text("strong", timeFormatter.format(new Date(point.timestamp)) + " WIB")];
      if (isSpread) rows.push(text("span", `Selisih ${fmtPct(point.diff_pct, 3)}`));
      else { rows.push(text("span", `Binance ${fmtMoney(point.binance)}`), text("span", `Coinbase ${fmtMoney(point.coinbase)}`)); }
      tooltip.replaceChildren(...rows); tooltip.hidden = false;
      tooltip.style.left = Math.max(2, Math.min(width - 170, px + 12)) + "px";
    }
    ctx.restore();
  }

  function drawSpark(source) {
    const surface = prepareCanvas($(source + "Spark")); if (!surface) return;
    const { ctx, width, height } = surface, values = pricePoints.slice(-42).map(p => p[source]).filter(Number.isFinite);
    if (values.length < 2) return;
    const low = Math.min(...values), range = Math.max(1, Math.max(...values) - low);
    ctx.beginPath(); values.forEach((value, i) => { const x = i / (values.length - 1) * (width - 2) + 1, y = height - 4 - (value - low) / range * (height - 8); if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y); });
    ctx.strokeStyle = colors[source]; ctx.lineWidth = 1.3; ctx.stroke();
  }

  for (const [id, tooltipId] of [["priceChart", "priceTooltip"], ["spreadChart", "spreadTooltip"]]) {
    $(id).addEventListener("pointermove", event => { chartPointer = { id, x: event.clientX - $(id).getBoundingClientRect().left }; schedulePaint(); });
    $(id).addEventListener("pointerleave", () => { chartPointer = null; $(tooltipId).hidden = true; schedulePaint(); });
  }
  $("timeRangeSelect").addEventListener("change", event => {
    minutes = Number(event.target.value);
    $("historyCaption").textContent = `${rangeLabel(minutes)} terakhir · WIB`;
    updateURL();
    chartPointer = null; $("priceTooltip").hidden = true; $("spreadTooltip").hidden = true;
    loadHistory({ reportError: true });
  });

  function openSettings() {
    $("settingsAssetLabel").textContent = `Koin: ${selectedSymbol} · Pengaturan hanya berlaku untuk koin ini`;
    $("thresholdInput").value = snapshot?.threshold || 0.5; $("settingsError").textContent = ""; $("settingsDialog").showModal();
  }
  document.querySelectorAll(".settings-trigger").forEach(button => button.addEventListener("click", openSettings));
  for (const id of ["closeSettings", "cancelSettings"]) $(id).addEventListener("click", () => $("settingsDialog").close());
  $("settingsForm").addEventListener("submit", async event => {
    event.preventDefault(); $("saveSettings").disabled = true; $("settingsError").textContent = "";
    try {
      const savingSymbol = selectedSymbol;
      const threshold = Number($("thresholdInput").value);
      await api(`/api/settings?symbol=${savingSymbol}`, { method: "PUT", body: JSON.stringify({ threshold }) });
      if (snapshot && savingSymbol === selectedSymbol) { snapshot.threshold = threshold; renderSnapshot(); }
      $("settingsDialog").close(); toast(`Ambang ${savingSymbol} disimpan: ${thresholdText(threshold)}%`);
    } catch (error) { $("settingsError").textContent = error.message; }
    finally { $("saveSettings").disabled = false; }
  });
  $("settingsDialog").addEventListener("click", event => { if (event.target === $("settingsDialog")) { const box = $("settingsDialog").getBoundingClientRect(); if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) $("settingsDialog").close(); } });
  $("demoToggle").addEventListener("click", () => { $("demoDialog").showModal(); $("demoToggle").setAttribute("aria-expanded", "true"); });
  $("closeDemo").addEventListener("click", () => $("demoDialog").close());
  $("demoDialog").addEventListener("close", () => $("demoToggle").setAttribute("aria-expanded", "false"));

  async function demoScenario(action, button) {
    button.disabled = true;
    try { const result = await api("/api/demo/scenario", { method: "POST", body: JSON.stringify({ action, source: "coinbase" }) }); if (snapshot?.demo && result.symbol === selectedSymbol) { snapshot.demo = result; renderSnapshot(); } if (action === "spike") toast(`Skenario ${result.symbol} aktif selama 8 detik`); else toast(`${result.symbol}: ${action === "pause" ? "Coinbase dijeda" : "Coinbase kembali berjalan"}`); }
    catch (error) { toast(error.message, true); }
    finally { button.disabled = false; }
  }
  $("spikeButton").addEventListener("click", () => demoScenario("spike", $("spikeButton")));
  $("pauseButton").addEventListener("click", () => demoScenario($("pauseButton").dataset.paused === "true" ? "resume" : "pause", $("pauseButton")));
  $("refreshButton").addEventListener("click", async () => {
    $("refreshButton").disabled = true;
    await Promise.allSettled([loadHistory({ reportError: true }), loadHealth()]);
    try { const next = await api("/api/prices/latest"); if (next.symbol === selectedSymbol) { snapshot = next; lastReceivedAt = Date.now(); renderSnapshot(); } toast("Data diperbarui"); } catch (error) { toast(error.message, true); }
    $("refreshButton").disabled = false;
  });
  $("mobileMenu").addEventListener("click", () => { const open = $("sidebar").classList.toggle("open"); $("mobileMenu").setAttribute("aria-expanded", String(open)); });
  function updateURL(replace = false) {
    const url = new URL(pages[pageName].path, location.origin);
    url.searchParams.set("symbol", selectedSymbol);
    if (minutes !== 60) url.searchParams.set("minutes", minutes);
    if (pageName === "history" && chartTab !== "prices") url.searchParams.set("chart", chartTab);
    if (url.href !== location.href) history[replace ? "replaceState" : "pushState"]({}, "", url);
    $("exportLink").href = `/api/export?minutes=${minutes}&bucket_seconds=${bucketSeconds()}&symbol=${selectedSymbol}`;
    $("healthLink").href = `/health?symbol=${selectedSymbol}`;
    document.querySelectorAll(".nav-item[data-route]").forEach(link => { link.href = `${pages[link.dataset.route].path}?symbol=${selectedSymbol}`; });
  }

  function renderPage(focus = false) {
    document.body.dataset.page = pageName;
    document.body.dataset.chartTab = chartTab;
    document.body.dataset.symbol = selectedSymbol;
    $("pageTitle").replaceChildren(document.createTextNode(pages[pageName].title), text("span", ".", "heading-dot"));
    $("pageDescription").textContent = pages[pageName].description;
    $("breadcrumbTitle").textContent = pages[pageName].title;
    $("alertsTitle").textContent = pageName === "alerts" ? `Alert harga ${selectedSymbol}` : "Alert terbaru";
    document.title = `${pages[pageName].title} · ${selectedSymbol} — CrossTick`;
    document.querySelectorAll(".nav-item[data-route]").forEach(link => { const active = link.dataset.route === pageName; link.classList.toggle("active", active); if (active) link.setAttribute("aria-current", "page"); else link.removeAttribute("aria-current"); });
    document.querySelectorAll("[role=tab][data-chart-tab]").forEach(tab => { const active = tab.dataset.chartTab === chartTab; tab.setAttribute("aria-selected", String(active)); tab.tabIndex = active ? 0 : -1; });
    $("sidebar").classList.remove("open"); $("mobileMenu").setAttribute("aria-expanded", "false");
    if (focus) $("mainContent").focus({ preventScroll: true });
    schedulePaint();
    document.dispatchEvent(new CustomEvent("crosstick:navigation", { detail: { page: pageName, symbol: selectedSymbol } }));
  }

  function renderAsset() {
    const asset = availableAssets.find(asset => asset.symbol === selectedSymbol);
    if (!asset) return;
    $("assetName").textContent = asset.name; $("assetTicker").textContent = asset.symbol;
    $("assetGlyph").textContent = asset.glyph; $("assetGlyph").style.backgroundColor = asset.color;
    $("assetSelect").value = selectedSymbol;
    $("binancePair").textContent = `${asset.symbol}/USDT`; $("coinbasePair").textContent = `${asset.symbol}/USD`;
    $("quantityHeader").textContent = `Volume (${asset.symbol})`; $("footerSymbol").textContent = asset.symbol;
    $("priceChartSubtitle").textContent = `${asset.name} · harga dalam USD`;
    for (const id of ["priceChart", "spreadChart"]) $(id).setAttribute("aria-label", `${id === "priceChart" ? "Grafik harga" : "Grafik selisih"} ${asset.name} Binance dan Coinbase`);
    document.querySelectorAll("[data-asset]").forEach(button => { const active = button.dataset.asset === selectedSymbol; button.classList.toggle("active", active); button.setAttribute("aria-pressed", String(active)); });
  }

  function switchAsset(symbol, writeURL = true) {
    if (!availableAssets.some(asset => asset.symbol === symbol)) return;
    selectedSymbol = symbol;
    document.body.dataset.loading = "true";
    const previousSocket = socket; socket = null; previousSocket?.close(); clearTimeout(reconnectTimer);
    historyController?.abort(); historyVersion++; snapshot = null; health = null; pricePoints = []; spreadPoints = []; latestTicks = []; lastTick.binance = 0; lastTick.coinbase = 0; lastAlertIds = null;
    renderAlerts([]); $("alertCount").textContent = "0"; $("navAlertCount").textContent = "0";
    $("alertsList").querySelector("strong").textContent = "Memuat alert…";
    $("alertsList").querySelector("p").textContent = `Menunggu snapshot ${symbol}`;
    const waitingRow = document.createElement("tr"), waitingCell = text("td", "Menunggu tick pertama…", "table-empty"); waitingCell.colSpan = 6; waitingRow.append(waitingCell); $("ticksBody").replaceChildren(waitingRow);
    for (const source of ["binance", "coinbase"]) { $(source + "Price").textContent = "—"; $(source + "Status").textContent = "Memuat"; $(source + "Age").textContent = "Menunggu data"; $(source + "Change").textContent = "—"; $("legend" + (source === "binance" ? "Binance" : "Coinbase")).textContent = "—"; }
    $("spreadValue").textContent = "—"; $("spreadPercent").textContent = "—%"; $("spreadDescription").textContent = "Menunggu kedua sumber harga"; $("comparisonStatus").textContent = "Memuat"; $("thresholdFill").style.width = "0%";
    $("priceEmpty").hidden = false; $("spreadEmpty").hidden = false; $("priceEmpty").textContent = "Memuat riwayat harga…"; $("spreadEmpty").textContent = "Memuat perbandingan…";
    $("priceTooltip").hidden = true; $("spreadTooltip").hidden = true; chartPointer = null;
    renderAsset(); renderPage(); if (writeURL) updateURL();
    try { localStorage.setItem("crosstick.selectedSymbol", symbol); } catch { /* Preferences are optional. */ }
    setConnection(false); connect(); loadHistory(); loadHealth(); schedulePaint();
  }

  function readURL() {
    const url = new URL(location.href);
    const legacyPage = url.hash.slice(1);
    pageName = Object.hasOwn(pages, legacyPage) ? legacyPage : Object.keys(pages).find(name => pages[name].path === url.pathname) || "overview";
    chartTab = ["prices", "spread", "ticks"].includes(url.searchParams.get("chart")) ? url.searchParams.get("chart") : "prices";
    minutes = timeRanges.has(Number(url.searchParams.get("minutes"))) ? Number(url.searchParams.get("minutes")) : 60;
    $("timeRangeSelect").value = String(minutes);
    $("historyCaption").textContent = `${rangeLabel(minutes)} terakhir · WIB`;
    const symbol = url.searchParams.get("symbol") || selectedSymbol;
    if (symbol !== selectedSymbol || !snapshot) switchAsset(availableAssets.some(a => a.symbol === symbol) ? symbol : availableAssets[0].symbol, false);
    else loadHistory();
    renderPage(); updateURL(true);
  }

  document.querySelectorAll(".nav-item[data-route]").forEach(link => link.addEventListener("click", event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return;
    event.preventDefault(); pageName = link.dataset.route; updateURL(); renderPage(true);
  }));
  document.querySelector(".brand").addEventListener("click", event => { if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return; event.preventDefault(); pageName = "overview"; updateURL(); renderPage(true); });
  document.querySelectorAll("[role=tab][data-chart-tab]").forEach(tab => tab.addEventListener("click", () => { chartTab = tab.dataset.chartTab; updateURL(); renderPage(); }));
  $("viewToolbar").addEventListener("keydown", event => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key) || !event.target.matches("[role=tab]")) return;
    event.preventDefault(); const tabs = [...document.querySelectorAll("[role=tab][data-chart-tab]")]; const index = tabs.indexOf(event.target);
    const next = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1 : (index + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
    tabs[next].click(); tabs[next].focus();
  });
  $("assetSelect").addEventListener("change", event => switchAsset(event.target.value));
  window.addEventListener("popstate", readURL);
  document.addEventListener("keydown", event => { if (event.key === "Escape") { $("sidebar").classList.remove("open"); $("mobileMenu").setAttribute("aria-expanded", "false"); } });
  new ResizeObserver(schedulePaint).observe($("priceChartContainer"));
  document.addEventListener("visibilitychange", () => { if (!document.hidden) { connect(); loadHistory(); loadHealth(); } });
  setInterval(renderFreshness, 250);
  setInterval(() => { if (!document.hidden && !["news", "simulation"].includes(pageName)) loadHistory(); }, 5000);
  setInterval(() => { if (!document.hidden) loadHealth(); }, 10000);
  async function bootstrap() {
    try {
      const data = await api("/api/assets"); availableAssets = data.assets;
      $("signOutForm").hidden = !data.web_login;
      if (!availableAssets.length) throw new Error("Belum ada koin aktif");
      try { selectedSymbol = localStorage.getItem("crosstick.selectedSymbol") || data.default_symbol; } catch { selectedSymbol = data.default_symbol; }
      $("assetCount").textContent = availableAssets.length;
      $("assetSelect").replaceChildren(...availableAssets.map(asset => { const option = document.createElement("option"); option.value = asset.symbol; option.textContent = `${asset.name} (${asset.symbol})`; return option; }));
      $("assetList").replaceChildren(...availableAssets.map(asset => { const button = document.createElement("button"); button.type = "button"; button.className = "asset-row"; button.dataset.asset = asset.symbol; button.setAttribute("aria-label", `Pilih ${asset.name}`); const glyph = text("span", asset.glyph, "bitcoin-icon"); glyph.style.backgroundColor = asset.color; const label = text("span", asset.name); label.append(text("small", `${asset.symbol} / USD`)); button.append(glyph, label); button.addEventListener("click", () => switchAsset(asset.symbol)); return button; }));
      readURL();
    } catch (error) { $("modeDescription").textContent = "Katalog koin belum tersedia. Mencoba kembali…"; setConnection(false); setTimeout(bootstrap, 5000); }
  }
  bootstrap();
})();
