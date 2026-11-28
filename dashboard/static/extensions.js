"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const node = (tag, value, className) => { const result = document.createElement(tag); if (value != null) result.textContent = value; if (className) result.className = className; return result; };
  const decimal = value => value == null ? "—" : Number(value).toLocaleString("id-ID", { maximumFractionDigits: 8 });
  const money = value => value == null ? "—" : Number(value).toLocaleString("id-ID", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const date = value => new Intl.DateTimeFormat("id-ID", { timeZone: "Asia/Jakarta", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(value));
  let route = { page: document.body.dataset.page, symbol: "BTC" }, newsOffset = 0, newsVersion = 0, simulationVersion = 0;
  let newsFilters = { query: "", sentiment: "" };
  let simulationData = null, simulationTab = "portfolio", pending = null, submitting = false;
  let enabled = false;
  try { pending = JSON.parse(sessionStorage.getItem("crosstick.pendingOrder") || "null"); } catch { pending = null; }
  function keepPending() {
    try { if (pending) sessionStorage.setItem("crosstick.pendingOrder", JSON.stringify(pending)); else sessionStorage.removeItem("crosstick.pendingOrder"); } catch { /* The server still enforces idempotency. */ }
    for (const id of ["simulationUser", "simulationSide", "simulationQuantity"]) $(id).disabled = !!pending;
    if (pending) {
      $("simulationUser").value = pending.user_id;
      $("simulationSide").value = pending.side;
      $("simulationQuantity").value = pending.quantity;
    }
    $("simulationQuantityLabel").textContent = `Jumlah ${pending ? pending.symbol : route.symbol}`;
    $("simulationSubmit").textContent = pending ? "Periksa transaksi" : "Kirim transaksi";
  }
  async function api(path, options = {}) {
    const response = await fetch(path, { ...options, cache: "no-store", headers: options.body ? { "Content-Type": "application/json" } : {} });
    let data;
    try { data = await response.json(); } catch { throw new Error("Layanan sementara tidak tersedia"); }
    if (!response.ok) { const error = new Error(typeof data.detail === "string" ? data.detail : `Permintaan ditolak (${response.status})`); error.status = response.status; throw error; }
    return data;
  }
  const statusMessage = status => ({
    needs_configuration: "Token CryptoPanic belum diatur. Ikuti panduan aktivasi pada dokumentasi proyek.",
    starting: "Worker berita sedang memulai koneksi.",
    auth_or_plan_error: "Akses CryptoPanic ditolak. Periksa token, paket akun, kuota, dan akses jaringan.",
    quota_exhausted: "Batas permintaan bulanan yang dikonfigurasi telah tercapai. Berita tersimpan tetap tersedia.",
    rate_limited: "Sumber berita membatasi permintaan. Pengambilan akan dicoba kembali sesuai jadwal.",
    provider_error: "Sumber berita sementara bermasalah. Berita tersimpan tetap dapat dibaca.",
    local_test: "Berita aktual tersedia saat stack live berjalan.",
  })[status.state] || "Status pengambilan berita belum tersedia.";

  function updateNewsReset() {
    $("newsReset").disabled = !($("newsQuery").value || $("newsSentiment").value || newsFilters.query || newsFilters.sentiment);
  }

  function applyNewsFilters() {
    newsFilters = { query: $("newsQuery").value.trim(), sentiment: $("newsSentiment").value };
    newsOffset = 0;
    $("newsList").scrollTop = 0;
    updateNewsReset();
    loadNews();
  }

  async function loadNews() {
    if (route.page !== "news") return;
    const version = ++newsVersion;
    $("newsList").setAttribute("aria-busy", "true");
    try {
      const params = new URLSearchParams({ symbol: route.symbol, q: newsFilters.query, offset: String(newsOffset), limit: "30" });
      if (newsFilters.sentiment) params.set("sentiment", newsFilters.sentiment);
      const [data, status] = await Promise.all([api(`/api/news?${params}`), api("/api/news/status")]);
      if (version !== newsVersion || route.page !== "news") return;
      $("newsPageTitle").textContent = `Berita terkait ${route.symbol}`;
      $("newsProvider").textContent = ({ coindesk: "CoinDesk RSS", cryptopanic: "CryptoPanic" })[status.provider || data.provider] || "Sumber berita";
      $("newsConnection").textContent = status.last_success_at ? `Pengambilan terakhir ${date(status.last_success_at)} WIB · setiap ${status.poll_seconds / 60} menit` : "Menunggu pengambilan berita pertama";
      let notice = "";
      if (status.state !== "ok") {
        notice = statusMessage(status);
      } else if (data.items.length === 0) {
        notice = newsFilters.query || newsFilters.sentiment
          ? "Tidak ada berita yang cocok. Ubah pencarian atau klik Hapus filter."
          : `Belum ada berita di halaman ini untuk ${route.symbol}.`;
      }
      $("newsNotice").hidden = !notice;
      $("newsNotice").textContent = notice;
      $("newsList").replaceChildren(...data.items.map(item => {
        const card = node("article", null, "news-card"), heading = node("a", item.title);
        const url = new URL(item.url); if (["https:", "http:"].includes(url.protocol)) heading.href = url.href;
        heading.target = "_blank"; heading.rel = "noopener noreferrer";
        const meta = node("div", null, "news-meta"); meta.append(node("span", item.source.title), node("time", `${date(item.published_at)} WIB`));
        const tags = node("div", null, "news-tags");
        const label = { positive: "Positif", negative: "Negatif", neutral: "Netral" }[item.sentiment.label] || "Netral";
        const sentiment = node("span", label, `sentiment ${item.sentiment.label}`); sentiment.title = "Analisis kata kunci sederhana";
        tags.append(node("span", item.currencies.join(" · ") || "Pasar kripto"), sentiment);
        card.append(meta, heading);
        if (item.content) card.append(node("p", item.content));
        card.append(tags);
        return card;
      }));
      $("newsPrevious").disabled = newsOffset === 0;
      $("newsNext").disabled = data.items.length < 30 || newsOffset >= 990;
    } catch (error) {
      if (version !== newsVersion) return;
      $("newsNotice").hidden = false; $("newsNotice").textContent = error.message + ". Mencoba kembali otomatis.";
      $("newsConnection").textContent = "Koneksi berita bermasalah";
    } finally { if (version === newsVersion) $("newsList").setAttribute("aria-busy", "false"); }
  }
  function table(headers, rows) {
    const result = node("table"), head = node("thead"), row = node("tr"), body = node("tbody");
    row.append(...headers.map(title => node("th", title))); head.append(row);
    for (const values of rows) { const tr = node("tr"); tr.append(...values.map(value => node("td", value))); body.append(tr); }
    if (!rows.length) { const tr = node("tr"), td = node("td", "Belum ada data pada pilihan ini.", "table-empty"); td.colSpan = headers.length; tr.append(td); body.append(tr); }
    result.append(head, body); return result;
  }
  function renderSimulation() {
    if (!simulationData) return;
    const { portfolio, stats } = simulationData;
    $("simulationPageTitle").textContent = portfolio.market_data_simulated ? "Dana virtual · harga uji" : "Dana virtual · harga pasar";
    $("simulationBalance").textContent = money(portfolio.balance); $("simulationEquity").textContent = money(portfolio.equity);
    $("simulationTradeCount").textContent = decimal(stats.trade_count); $("simulationVolume").textContent = money(stats.volume_usdt);
    const active = document.querySelector(`[data-simulation-tab="${simulationTab}"]`);
    document.querySelectorAll("[data-simulation-tab]").forEach(tab => tab.setAttribute("aria-selected", String(tab === active)));
    let content;
    if (simulationTab === "portfolio") content = table(["Koin", "Jumlah", "Modal USDT", "Nilai USDT", "P/L terealisasi"], portfolio.positions.map(p => [p.symbol, decimal(p.quantity), money(p.total_cost), `${p.market_value != null && !p.price_fresh && Number(p.quantity) ? "≈ " : ""}${money(p.market_value)}`, money(p.realized_pnl)]));
    else if (simulationTab === "trades") content = table(["Waktu WIB", "Pengguna", "Koin", "Sisi", "Jumlah", "Total USDT"], stats.trades.map(t => [date(t.executed_at), t.display_name, t.symbol, t.side === "buy" ? "Beli" : "Jual", decimal(t.quantity), money(t.total_usdt)]));
    else content = table(["Pengguna", "Jumlah trade", "Volume USDT"], stats.top_traders.map(t => [t.display_name, decimal(t.trade_count), money(t.volume_usdt)]));
    $("simulationTable").replaceChildren(content);
    $("simulationDataStatus").textContent = portfolio.equity == null ? "Harga sebagian posisi lebih dari 30 detik; valuasi menunggu pembaruan." : !portfolio.valuation_fresh ? "≈ Valuasi indikatif memakai harga terakhir maksimal 30 detik. Order tetap memerlukan harga segar." : `Portofolio ${portfolio.display_name} · statistik transaksi ${route.symbol} · diperbarui otomatis`;
  }
  async function loadSimulation() {
    if (route.page !== "simulation") return;
    const version = ++simulationVersion;
    $("simulationQuantityLabel").textContent = `Jumlah ${pending ? pending.symbol : route.symbol}`;
    try {
      const [catalog, control] = await Promise.all([api("/api/simulation/users"), api("/api/simulation/control")]);
      if (version !== simulationVersion || route.page !== "simulation") return;
      const selected = pending ? pending.user_id : $("simulationUser").value;
      $("simulationUser").replaceChildren(...catalog.users.map(user => { const option = node("option", user.display_name); option.value = user.id; return option; }));
      if (catalog.users.some(user => user.id === selected)) $("simulationUser").value = selected;
      enabled = control.enabled;
      $("simulationToggle").disabled = !!control.local_test;
      $("simulationToggle").textContent = control.local_test ? "Generator Kafka pada stack live" : enabled ? "Jeda generator" : "Lanjutkan generator";
      const user = $("simulationUser").value;
      if (!user) throw new Error("Belum ada pengguna simulasi");
      const [portfolio, stats] = await Promise.all([api(`/api/simulation/portfolio/${user}`), api(`/api/simulation/stats?symbol=${route.symbol}`)]);
      if (version !== simulationVersion || route.page !== "simulation") return;
      simulationData = { portfolio, stats }; renderSimulation();
    } catch (error) { if (version === simulationVersion) $("simulationDataStatus").textContent = error.message + ". Mencoba kembali otomatis."; }
  }
  async function sendOrder(event) {
    event.preventDefault(); if (submitting) return;
    submitting = true; $("simulationSubmit").disabled = true;
    if (!pending) pending = { request_id: crypto.randomUUID(), user_id: $("simulationUser").value, symbol: route.symbol, side: $("simulationSide").value, quantity: $("simulationQuantity").value };
    keepPending();
    try {
      $("simulationOrderStatus").textContent = "Mengirim permintaan transaksi simulasi…";
      let result = await api("/api/simulation/orders", { method: "POST", body: JSON.stringify(pending) });
      const deadline = Date.now() + 30000;
      while (result.status === "queued" && Date.now() < deadline) {
        await new Promise(resolve => setTimeout(resolve, 500));
        result = await api(`/api/simulation/orders/${pending.request_id}`);
      }
      if (result.status === "queued") { $("simulationOrderStatus").textContent = "Masih antre. Gunakan Periksa transaksi untuk ID permintaan yang sama."; $("simulationSubmit").textContent = "Periksa transaksi"; }
      else { $("simulationOrderStatus").textContent = result.status === "filled" ? `Transaksi simulasi berhasil: ${result.side === "buy" ? "beli" : "jual"} ${decimal(result.quantity)} ${result.symbol}.` : `Transaksi ditolak: ${result.reason}`; pending = null; $("simulationSubmit").textContent = "Kirim transaksi"; }
      await loadSimulation();
    } catch (error) { $("simulationOrderStatus").textContent = error.message; if ([409, 422].includes(error.status)) pending = null; else $("simulationSubmit").textContent = "Periksa transaksi"; }
    finally { submitting = false; keepPending(); $("simulationSubmit").disabled = false; }
  }
  function navigate(detail) {
    if (route.symbol !== detail.symbol) newsOffset = 0;
    route = detail; loadNews(); loadSimulation();
    updateNewsReset();
    keepPending();
  }
  $("newsFilter").addEventListener("submit", event => {
    event.preventDefault();
    applyNewsFilters();
  });
  $("newsQuery").addEventListener("input", updateNewsReset);
  $("newsSentiment").addEventListener("change", updateNewsReset);
  $("newsReset").addEventListener("click", () => {
    $("newsFilter").reset();
    applyNewsFilters();
    $("newsQuery").focus();
  });
  $("newsPrevious").addEventListener("click", () => { newsOffset = Math.max(0, newsOffset - 30); loadNews(); });
  $("newsNext").addEventListener("click", () => { newsOffset += 30; loadNews(); });
  $("simulationUser").addEventListener("change", loadSimulation);
  $("simulationForm").addEventListener("submit", sendOrder);
  document.querySelectorAll("[data-simulation-tab]").forEach(button => button.addEventListener("click", () => { simulationTab = button.dataset.simulationTab; renderSimulation(); }));
  $("simulationToggle").addEventListener("click", async () => {
    $("simulationToggle").disabled = true;
    try { await api("/api/simulation/control", { method: "PUT", body: JSON.stringify({ enabled: !enabled }) }); await loadSimulation(); }
    catch (error) { $("simulationOrderStatus").textContent = error.message; $("simulationToggle").disabled = false; }
  });
  $("refreshButton").addEventListener("click", () => { loadNews(); loadSimulation(); });
  document.addEventListener("crosstick:navigation", event => navigate(event.detail));
  document.addEventListener("DOMContentLoaded", () => navigate({ page: document.body.dataset.page, symbol: document.body.dataset.symbol || "BTC" }));
  setInterval(() => { if (!document.hidden) { loadNews(); loadSimulation(); } }, 5000);
})();
