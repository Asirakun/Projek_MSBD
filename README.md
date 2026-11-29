# CrossTick · Crypto Cross-Source Dashboard

Dashboard perbandingan harga **BTC, ETH, dan SOL** di **Binance (USDT)** dan **Coinbase (USD)** untuk proyek capstone Manajemen Sistem Basis Data. Harga, selisih, kesegaran data, dan alert diperbarui melalui WebSocket.

**Pelengkap proposal awal** menambahkan MongoDB, berita aktual, dan transaksi pengguna dengan dana virtual. Halaman `/news` memakai CoinDesk RSS secara bawaan tanpa token. CryptoPanic tetap tersedia sebagai opsi dengan token akun. Panduan konfigurasi, alur Kafka, skema ledger, dan backup tersedia di [panduan berita dan transaksi](docs/NEWS_DAN_TRANSAKSI.md).

Ikhtisar menampilkan kartu perbandingan harga di atas, grafik besar di kolom utama, serta heatmap BTC, ETH, dan SOL di kolom kanan. Grafik dilengkapi ringkasan OHLC, SMA 20, histogram volume, dan garis close terakhir. Pada layar ponsel, heatmap ditempatkan di bawah grafik. Alert tetap tersedia melalui menu Alert harga. Klik kotak untuk memilih koin; warna menunjukkan perubahan harga Binance sejak awal histori yang tersedia dalam rentang pilihan. Ukuran kotak setara, bukan bobot kapitalisasi pasar. Heatmap diperbarui setiap 15 detik dan menandai data kosong, basi, atau gagal dimuat. Area utama dapat digulir pada jendela pendek agar grafik tetap terbaca tanpa F11. Menu membuka halaman **Ikhtisar**, **Historis**, **Alert**, **Berita**, **Transaksi simulasi**, dan **Pipeline** dalam tab browser yang sama. Harga, selisih, dan tick dikelompokkan menjadi tab pada halaman Historis. Pemilihan koin mempertahankan halaman aktif.

Grafik harga menyediakan **Candle** per bursa dan **Garis** untuk perbandingan kedua bursa. Candle memakai open/high/low/close dari tick yang tersimpan, bukan dari harga rata-rata; volume adalah jumlah kuantitas tick dalam bucket. Histori demo yang hanya memiliki satu tick per bucket akan menampilkan candle datar. Interval otomatis menargetkan sekitar 60-90 candle agar terbaca; pilihan manual tersedia melalui kontrol Interval. Interval yang lebih kecil atau tidak habis dibagi agregasi API dinonaktifkan. Penggabungan candle mempertahankan open pertama, high maksimum, low minimum, close terakhir, serta jumlah volume. SMA memakai 20 close berurutan dan menunggu data yang cukup setelah celah histori; indikator dapat dimatikan. Scroll atau tombol +/− untuk zoom, tarik grafik atau gunakan tombol geser untuk menjelajah histori yang sudah dimuat. Pilih rentang lebih panjang untuk melihat waktu lebih awal. Arahkan kursor atau ketuk candle untuk melihat OHLC, waktu WIB, dan volume; klik mengunci detail. Keyboard: +/− untuk zoom, kiri/kanan untuk memeriksa titik, Shift+kiri/kanan untuk menggeser, Escape untuk melepas detail, Home/End atau **Reset / Live** untuk kembali mengikuti pembaruan. Grafik selisih juga mendukung zoom dan geser. Pembaruan berkala mempertahankan bagian waktu yang sedang diperiksa; pergantian aset atau rentang mengatur ulang tampilan.

Migrasi SQLite lama membuat backup otomatis sebelum menambah simbol. Jika TimescaleDB sudah berisi data Fase 1, ikuti prosedur backup dan upgrade di [panduan operasi](docs/live-operations.md#upgrade-database-fase-1).

[Cara menjalankan](#jalankan-aplikasi-live-di-windows) · [Fitur CrossTick](#yang-dapat-digunakan)

## Tampilan aplikasi

Klik gambar untuk membuka ukuran penuh.

| Ikhtisar pasar | Grafik historis |
| --- | --- |
| [![Ikhtisar pasar dengan harga dan selisih Binance serta Coinbase](docs/screenshots/ikhtisar.png)](docs/screenshots/ikhtisar.png) | [![Grafik historis dengan pilihan rentang waktu dan tab selisih](docs/screenshots/historis.png)](docs/screenshots/historis.png) |
| **Alert harga** | **Berita kripto** |
| [![Halaman alert harga dan pengaturan ambang notifikasi](docs/screenshots/alert.png)](docs/screenshots/alert.png) | [![Berita CoinDesk RSS dengan pencarian dan filter sentimen](docs/screenshots/berita.png)](docs/screenshots/berita.png) |
| **Transaksi simulasi** | **Status pipeline** |
| [![Form beli dan jual serta portofolio dengan dana virtual](docs/screenshots/simulasi.png)](docs/screenshots/simulasi.png) | [![Status aliran data bursa, Kafka, Redis, TimescaleDB, dan MongoDB](docs/screenshots/pipeline.png)](docs/screenshots/pipeline.png) |

## Jalankan aplikasi live di Windows

Jalur utama menggunakan **trade nyata Binance/Coinbase → Kafka → Redis + TimescaleDB → dashboard**. Aplikasi tidak mengganti sumber dengan data sintetis ketika bursa gagal tersambung. Docker Desktop harus aktif sebelum startup.

```powershell
.\start.ps1
```

Buka **http://127.0.0.1:8000** setelah verifikasi berhasil. Startup memeriksa mode, membangun image, menjalankan migrasi, menunggu readiness seluruh koin, lalu mencocokkan event Kafka dengan cache dan histori yang benar-benar tersimpan. Hentikan dengan:

```powershell
.\stop.ps1
```

Jika port 8000 digunakan aplikasi lain:

```powershell
.\start.ps1 -Port 8001
```

Mode bawaan sekarang **live**. `.env` dibuat dengan kata sandi database acak jika belum ada; file yang sudah ada dipertahankan. Simpan `.env` bersama backup dan jangan menghapusnya saat database masih dipakai. Riwayat live mulai dari trade yang diterima aplikasi; rentang sebelum aplikasi berjalan memang kosong.

Pada komputer ini, Docker berada di `D:\CrossTickRuntime\Docker`, virtual disk/image/volume di `D:\CrossTickRuntime\DockerData`, swap WSL di `D:\CrossTickRuntime\wsl-swap.vhdx`, dan installer/temp di `D:\CrossTickRuntime`. Komponen Windows/WSL serta metadata profil tetap dapat memakai C. Launcher memeriksa lokasi virtual disk sebelum menarik image.

## Instalasi pada komputer lain

Untuk akses saat komputer pribadi mati, jalankan stack di VM Linux. Panduan Oracle Always Free mencakup pembuatan VM, Docker Compose, dan akses HTTPS dengan login. [Panduan hosting cloud](docs/cloud-deploy.md)

Untuk aplikasi lengkap: Docker Desktop/Engine, Compose v2+, akses kedua feed, dan waktu sistem tersinkron. Skrip Windows mengasumsikan penyimpanan besar pada D. Instalasi runtime Windows berikut dijalankan dari PowerShell Administrator; tidak me-restart komputer atau menyetujui ketentuan Docker secara otomatis:

```powershell
.\scripts\install-runtime.ps1
```

Buka Docker Desktop dan tinjau ketentuannya. Pada clone baru, siapkan Python 3.12/uv dan jalankan `uv sync --frozen --python 3.12` terlebih dahulu; launcher memakai helper Python untuk menambahkan konfigurasi baru secara aman. Setelah itu jalankan `.\start.ps1`. Rincian operasi, backup, jaringan dan pemulihan tersedia pada [panduan live](docs/live-operations.md).

Untuk pengembangan dan pengujian Python: Python 3.12 dan [uv](https://docs.astral.sh/uv/). Node hanya diperlukan untuk pengujian browser.

```powershell
uv sync --frozen --python 3.12
uv run --frozen python -m pytest -q
```

Untuk memasang dependensi aplikasi dengan pip, jalankan perintah berikut.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`requirements.txt` memuat versi terkunci termasuk Streamlit; `uv.lock` mengunci seluruh dependency graph. `uv sync` memasang dependensi aplikasi inti dan dependensi pengembangan; gunakan `--all-extras` bila memerlukan shell Streamlit.

## Yang dapat digunakan

- Pilihan Bitcoin, Ethereum dan Solana; cache, histori, threshold dan cooldown terpisah per koin.
- Kartu harga Binance dan Coinbase, usia tick, dan indikator segar/basi.
- Selisih nominal dan persentase dengan pemeriksaan timestamp kedua sumber.
- Pilihan rentang grafik 5, 15, 30 menit serta 1, 3, 6, 12, dan 24 jam pada Ikhtisar dan Historis. Histori diperbarui tiap 5 detik untuk rentang sampai 1 jam dan tiap 15 detik untuk rentang lebih panjang. Agregasi otomatis mengikuti rentang, termasuk saat ekspor CSV.
- Ambang alert yang dapat diubah dari dashboard; default 0,5%, cooldown 30 detik.
- Panel alert, tabel tick terbaru, latensi P95 pemrosesan, dan throughput.
- Ekspor CSV yang menandai apakah data merupakan simulasi.
- Kontrol gangguan harga sintetis tersedia pada mode demo; generator transaksi dengan dana virtual dapat dijeda pada stack live.
- WebSocket dengan reconnect, REST API, health check, metrik Prometheus, dan log JSON.
- Worker terpisah untuk producer, normalizer, comparator, dan historian.
- Docker Compose untuk pipeline Kafka KRaft + Redis + TimescaleDB.
- MongoDB untuk berita, metadata koin dan audit event; pencarian judul/ringkasan dan label sentimen sederhana.
- CoinDesk RSS dengan polling lima menit dan deduplikasi. CryptoPanic API v2 tersedia sebagai opsi dengan kuota dan token di sisi server.
- Saldo virtual, beli/jual simulasi, portofolio, statistik volume dan top trader; settlement atomik PostgreSQL melalui Kafka dan transactional outbox.

## Pipeline lengkap dengan Docker

Prasyarat: Docker Engine/Desktop dengan Compose v2+, koneksi kedua bursa dan jam sistem sinkron. Komputer pengembangan ini menggunakan batas RAM WSL 4 GB dan swap 2 GB pada D.

```powershell
.\start.ps1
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

`verify_pipeline` menolak demo maupun simulasi pipeline. Verifikasi mencakup seluruh pasangan sumber/koin, timestamp dan harga event Kafka yang sama di TimescaleDB, kemajuan cache Redis dan TTL, histori API, ekstensi TimescaleDB, hypertable, versi migrasi, serta job retensi/compression. Jalankan dari host dengan alamat `localhost` pada `.env`, atau `docker compose exec api python -m scripts.verify_pipeline` di dalam container. Untuk port 8001, gunakan `--base-url http://127.0.0.1:8001` dari host.

Hentikan stack dengan `.\stop.ps1` atau `docker compose down`. Named volume mempertahankan data; jangan memakai `down -v` untuk penghentian biasa. Semua port Compose dibatasi ke loopback komputer lokal. Kata sandi contoh pada template hanya untuk development; launcher membuat kata sandi acak saat konfigurasi pertama dibuat.

## Simulasi untuk pengembangan

Pengujian tampilan tanpa infrastruktur tetap tersedia secara eksplisit:

```powershell
.\start-demo.ps1 -Port 8001
```

Mode ini memakai generator, memori, dan `.data/demo.sqlite3`; label **MODE DEMO** terlihat dan `/health/ready` selalu mengembalikan 503. Data SQLite lama tidak diimpor sebagai harga bursa ke TimescaleDB. Simulasi pipeline menggunakan `DATA_SOURCE=simulated` dan juga tidak dapat lolos release check.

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
| `GET /api/market/overview?minutes=60` | Harga terbaru dan perubahan sejak tick Binance pertama dalam rentang untuk semua koin aktif |
| `GET /api/alerts?limit=10` | Audit alert, dengan fallback cache saat histori bermasalah |
| `GET /api/settings` | Konfigurasi alert dan kesegaran |
| `PUT /api/settings` | JSON `{"threshold":0.5}` |
| `GET /api/export?minutes=60` | Unduh histori perbandingan sebagai CSV |
| `POST /api/demo/scenario` | Demo lokal: `{"action":"spike"}` / `pause` / `resume` |
| `GET /health` | Status state, histori dan usia feed |
| `GET /health/live` | Proses API dapat melayani permintaan |
| `GET /health/ready` | 200 hanya untuk pipeline data nyata, seluruh sumber/koin dan penyimpanan siap; selain itu 503 |
| `GET /metrics` | Metrik Prometheus proses API |
| `WS /ws/prices` | Snapshot awal, push harga, dan pembaruan kesegaran |
| `WS /ws/alerts` | Alert awal, event alert baru, dan heartbeat |

`minutes` dibatasi 1–1440, bucket 1–300 detik, dan limit alert 1–100. Perubahan HTTP dan koneksi WebSocket dari origin lain ditolak. Aplikasi ditujukan untuk penggunaan pada komputer lokal tanpa autentikasi multi-user sesuai ruang lingkup PRD; konfigurasi Compose mengikat port ke loopback.

## Pengujian

```powershell
uv run --frozen python -m pytest -q
npm ci
npm run test:e2e
uv run --frozen python -m scripts.check_feeds
```

Pengujian browser menggunakan Microsoft Edge headless yang terpasang. Jika tidak ada Edge, pasang Chromium dengan `npx playwright install chromium`, lalu set `$env:PLAYWRIGHT_CHANNEL='chromium'` sebelum menjalankan pengujian. Server tes terpisah memakai port 8010 dan database baru untuk setiap run.

Saat stack live berjalan, gunakan `npm run test:live` untuk menguji dashboard dengan data bursa. Gunakan `.\check-modules.ps1 -RequireNews` untuk memeriksa apakah berita dari sumber aktif sudah tersimpan di MongoDB. Lihat [panduan operasi](docs/live-operations.md#verifikasi-dan-diagnosis).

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
scripts/                   Persiapan runtime dan verifikasi pipeline
tests/                     Tes domain, penyimpanan, Kafka dan API
tests/browser/             Tes browser desktop dan mobile
docs/                      Panduan operasi, berita dan transaksi
```

Screenshot hasil tes disimpan secara lokal di `artifacts/`. Konfigurasi pribadi dan backup disimpan di `.env` dan `.data/backups/`.
