# CrossTick · Crypto Cross-Source Dashboard

Dashboard perbandingan harga **BTC, ETH, dan SOL** di **Binance (USDT)** dan **Coinbase (USD)** untuk proyek capstone Manajemen Sistem Basis Data. Harga, selisih, kesegaran data, dan alert diperbarui melalui WebSocket.

Fase 1 mengikuti PRD 23 November 2026 untuk BTC. **Fase 2** menambahkan ETH/SOL dan memperbaiki desain serta navigasi sesuai [PRD Pengembangan dan Redesign Fase 2](docs/PRD_FASE_2_MULTI_COIN_REDESIGN.md). Kedua dokumen sumber awal tetap tersedia.

Ikhtisar kini muat pada jendela browser normal tanpa F11. Menu membuka halaman **Ikhtisar**, **Historis**, **Alert**, dan **Pipeline** dalam tab browser yang sama. Harga, selisih, dan tick dikelompokkan menjadi tab pada halaman Historis. Pemilihan koin mempertahankan halaman aktif.

Migrasi SQLite lama membuat backup otomatis sebelum menambah simbol. Untuk TimescaleDB yang sudah berisi data, baca prosedur backup dan rollout pada PRD sebelum menjalankan setup/migrasi. Data BTC dan endpoint tanpa parameter `symbol` tetap dipertahankan.

## Jalankan sekarang di Windows

Jika dependensi sudah disiapkan dalam `.venv`, jalankan perintah berikut. Untuk clone baru, ikuti bagian **Instalasi pada komputer lain** terlebih dahulu.

```powershell
.\start-demo.ps1
```

Buka **http://127.0.0.1:8000**. Hentikan dengan `Ctrl+C` di terminal. Alternatif tanpa menjalankan skrip PowerShell:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

Jika port 8000 digunakan aplikasi lain:

```powershell
.\start-demo.ps1 -Port 8001
```

Mode bawaan adalah **demo lokal**: harga sintetis, state di memori, dan histori SQLite di `.data/demo.sqlite3`. Pada database kosong, satu jam histori simulasi dibuat agar grafik dapat langsung diperiksa. Label **MODE DEMO** selalu terlihat; data tersebut bukan harga bursa aktual. Riwayat SQLite tetap tersedia setelah restart.

## Instalasi pada komputer lain

Prasyarat: Python 3.12 dan [uv](https://docs.astral.sh/uv/). Node hanya diperlukan untuk pengujian browser.

```powershell
uv sync --frozen --python 3.12
uv run --frozen python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

Alternatif dengan pip:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

`requirements.txt` memuat versi terkunci termasuk Streamlit; `uv.lock` mengunci seluruh dependency graph. `uv sync` memasang dependensi aplikasi inti dan dependensi pengembangan; gunakan `--all-extras` bila memerlukan shell Streamlit.

## Yang dapat digunakan

- Pilihan Bitcoin, Ethereum dan Solana; cache, histori, threshold dan cooldown terpisah per koin.
- Kartu harga Binance dan Coinbase, usia tick, dan indikator segar/basi.
- Selisih nominal dan persentase dengan pemeriksaan timestamp kedua sumber.
- Pilihan rentang grafik 5, 15, 30 menit serta 1, 3, 6, 12, dan 24 jam pada Ikhtisar dan Historis; histori diperbarui setiap 5 detik. Agregasi otomatis mengikuti rentang, termasuk saat ekspor CSV.
- Ambang alert yang dapat diubah dari dashboard; default 0,5%, cooldown 30 detik.
- Panel alert, tabel tick terbaru, latensi P95 pemrosesan, dan throughput.
- Ekspor CSV yang menandai apakah data merupakan simulasi.
- Kontrol demo: naikkan harga Binance 0,8% selama 8 detik, jeda dan lanjutkan Coinbase.
- WebSocket dengan reconnect, REST API, health check, metrik Prometheus, dan log JSON.
- Worker terpisah untuk producer, normalizer, comparator, dan historian.
- Docker Compose untuk pipeline Kafka KRaft + Redis + TimescaleDB.

## Pipeline lengkap dengan Docker

Prasyarat: Docker Engine/Desktop dengan Compose v2, sekitar 8 GB RAM yang tersedia, serta koneksi ke bursa untuk data aktual.

```powershell
Copy-Item .env.example .env
docker compose up --build -d
docker compose logs -f binance coinbase normalizer comparator historian
```

Dashboard: **http://localhost:8000**. Konfigurasi Compose menetapkan `APP_MODE=live`; `DATA_SOURCE=exchange` mengambil event dari bursa. Startup otomatis menunggu infrastruktur sehat, membuat topic Kafka, menginisialisasi hypertable, dan mengatur retensi.

Untuk menguji **infrastruktur lengkap dengan data sintetis**, ubah `DATA_SOURCE=simulated` di `.env`, lalu:

```powershell
docker compose up --build -d
```

Mode ini tetap melewati Kafka, Redis, dan TimescaleDB, dengan label **SIMULASI PIPELINE** pada dashboard. Berbeda dari demo lokal, grafik di mode pipeline mulai kosong dan terisi oleh data yang benar-benar diproses.

Pemeriksaan setelah stack berjalan dan tick sudah diterima:

```powershell
.\.venv\Scripts\python.exe -m scripts.verify_pipeline
docker compose exec redis redis-cli GET price:binance:BTC
docker compose exec redis redis-cli HGETALL comparison:BTC:latest
docker compose exec timescaledb psql -U crypto -d crypto -c "SELECT source,count(*) FROM price_ticks GROUP BY source;"
```

`verify_pipeline` membaca API, Redis, TimescaleDB dan satu event `prices.normalized`; script keluar dengan status gagal jika API masih demo atau alur belum lengkap. Jalankan dari host menggunakan alamat `localhost` pada `.env`.

Hentikan stack dengan `docker compose down`. Named volume mempertahankan data. Semua port Compose dibatasi ke loopback komputer lokal. Kata sandi contoh adalah untuk development lokal; konfigurasi diambil dari `.env`.

## Dashboard Streamlit

Dashboard utama dilayani FastAPI agar browser dapat menerima push WebSocket secara langsung. Shell Streamlit menyematkan dashboard yang sama sehingga kontrol dan grafik tetap konsisten tanpa polling rerun Streamlit.

```powershell
uv sync --frozen --all-extras
uv run --frozen --extra dashboard python -m streamlit run dashboard/app.py
```

API harus berjalan di terminal lain. Shell tersedia di **http://localhost:8501**. `DASHBOARD_URL` adalah URL yang dapat dijangkau **browser**, bukan nama container internal.

Atau jalankan profil Docker:

```powershell
docker compose --profile streamlit up --build -d
```

## Aturan perbandingan

```text
diff     = harga_binance − harga_coinbase
diff_pct = diff / harga_coinbase × 100
alert    = abs(diff_pct) > threshold
```

Contoh: Binance $100.000,50 dan Coinbase $100.000,00 menghasilkan **$0,50 atau 0,0005%**. Salah satu contoh layout PRD menulis persentase berbeda; implementasi menggunakan rumus F-05.

Kedua harga hanya dibandingkan jika masing-masing berumur kurang dari 1.000 ms dan jarak timestamp keduanya kurang dari 1.000 ms. Saat basi atau menunggu sumber, `diff` dan `diff_pct` menjadi `null`, selisih disembunyikan, dan alert tidak diterbitkan. Pemeriksaan berkala tetap bekerja bila kedua feed berhenti.

USDT diasumsikan setara USD sesuai PRD. Selisih harga belum mengurangi biaya, spread order book, slippage, atau risiko kurs stablecoin; aplikasi tidak mengeksekusi transaksi.

## API

Dokumentasi interaktif: **http://localhost:8000/docs**.

| Endpoint | Kegunaan |
| --- | --- |
| `GET /api/prices/latest` | Snapshot harga, perbandingan, alert, mode dan metrik |
| `GET /api/prices/history?minutes=60&bucket_seconds=5` | Harga rata-rata per bucket dan bursa |
| `GET /api/comparison/history?minutes=60&bucket_seconds=5` | Histori perbandingan yang segar |
| `GET /api/alerts?limit=10` | Audit alert, dengan fallback cache saat histori bermasalah |
| `GET /api/settings` | Konfigurasi alert dan kesegaran |
| `PUT /api/settings` | JSON `{"threshold":0.5}` |
| `GET /api/export?minutes=60` | Unduh histori perbandingan sebagai CSV |
| `POST /api/demo/scenario` | Demo lokal: `{"action":"spike"}` / `pause` / `resume` |
| `GET /health` | Status state, histori dan usia feed |
| `GET /metrics` | Metrik Prometheus proses API |
| `WS /ws/prices` | Snapshot awal, push harga, dan pembaruan kesegaran |
| `WS /ws/alerts` | Alert awal, event alert baru, dan heartbeat |

`minutes` dibatasi 1–1440, bucket 1–300 detik, dan limit alert 1–100. Perubahan HTTP dan koneksi WebSocket dari origin lain ditolak. Aplikasi ditujukan untuk demo lokal tanpa autentikasi multi-user sesuai ruang lingkup PRD.

## Pengujian

```powershell
uv run --frozen python -m pytest -q
npm ci
npm run test:e2e
uv run --frozen python -m scripts.benchmark_local
uv run --frozen python -m scripts.check_feeds
```

Pengujian browser menggunakan Microsoft Edge headless yang terpasang. Jika tidak ada Edge, pasang Chromium dengan `npx playwright install chromium`, lalu set `$env:PLAYWRIGHT_CHANNEL='chromium'` sebelum menjalankan pengujian. Server tes terpisah memakai port 8010 dan database baru untuk setiap run.

Hasil Fase 2 tersedia di [docs/testing-phase2.md](docs/testing-phase2.md); bukti baseline Fase 1 tetap di [docs/testing.md](docs/testing.md). Target latency/uptime produksi belum boleh dianggap tercapai hanya dari tes demo lokal.

## Struktur proyek

```text
backend/app.py              FastAPI, HTTP dan WebSocket
crypto/domain.py           Normalisasi, validasi, perhitungan murni
crypto/state.py            Adapter Redis dan memori lokal
crypto/history.py          Adapter TimescaleDB dan SQLite
crypto/service.py          Orkestrasi snapshot dan pemrosesan demo
crypto/demo.py             Generator sintetis dan skenario demonstrasi
crypto/kafka.py            Topic, commit manual dan retry consumer
crypto/worker.py           Implementasi worker pipeline
producers/                 Entrypoint Binance dan Coinbase
consumers/                 Entrypoint normalizer, comparator, historian
dashboard/static/          Antarmuka tanpa dependensi CDN/build Node
dashboard/app.py           Shell Streamlit opsional
db/                        Skema, compression dan retention policy
scripts/                   Pemeriksaan feed, pipeline dan benchmark
tests/                     Tes domain, penyimpanan, Kafka dan API
tests/browser/             Tes browser desktop dan mobile
docs/                      Arsitektur, laporan, panduan demo dan verifikasi
```

Lanjutkan ke [arsitektur](docs/architecture.md), [laporan teknis](docs/report.md), atau [panduan demo](docs/demo-guide.md).
