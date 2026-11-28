# MongoDB, berita kripto dan transaksi simulasi

CoinDesk RSS menggantikan CryptoPanic sebagai sumber bawaan karena akun CryptoPanic meminta paket berbayar. Pilihan ini mengubah sumber berita dari proposal awal. Pengambilan tetap melalui Kafka dan MongoDB. [Feed resmi CoinDesk](https://www.coindesk.com/coindesk-news/2021/09/17/coindesk-rss)

Implementasi ini menambahkan tiga komponen proposal Oktober ke aplikasi perbandingan harga Fase 2. PostgreSQL yang digunakan tetap instance TimescaleDB yang sudah ada; tabel ledger merupakan tabel relasional biasa. Histori harga, threshold, alert selisih dan rute lama dipertahankan. MongoDB dijalankan lokal melalui Docker, dengan named volume dalam virtual disk pada D.

## Penggunaan

Jalankan `start.ps1`, kemudian buka:

- `/news` menampilkan berita CoinDesk RSS, filter koin, pencarian lokal MongoDB dan sentimen. Setiap item CoinDesk menyimpan judul, nama penerbit, waktu terbit, tautan, dan metadata turunan seperti koin dan sentimen dari judul.
- `/simulation`: tiga pengguna virtual, saldo USDT, portofolio, beli/jual manual, riwayat, volume serta top trader.
- `/pipeline`: status Redis, TimescaleDB, MongoDB dan worker transaksi.

Menu bekerja dalam tab browser yang sama. Halaman desktop memakai ruang viewport; daftar berita dan tabel memiliki area scroll sendiri. Pada ponsel, halaman dapat digulir vertikal. Label **Dana virtual** membedakan transaksi latihan dari harga bursa yang digunakan sebagai referensi.

Tiga profil awal adalah Alya, Bima dan Citra, masing-masing memiliki saldo awal 10.000 USDT virtual. Seed memakai `ON CONFLICT DO NOTHING`: restart tidak mengembalikan saldo atau menghapus riwayat. Seluruh profil dapat dipilih pada aplikasi lokal; profil ini bukan akun pelanggan dengan autentikasi.

Generator menghasilkan satu permintaan setiap lima detik menggunakan harga Binance yang masih segar. Tombol **Jeda generator** menghentikan pembuatan permintaan otomatis. Permintaan manual dan antrean yang sudah ada tetap diproses. Transaksi yang sudah tercatat tidak dihapus ketika generator dijeda.

## CoinDesk RSS dan opsi CryptoPanic

Dengan `NEWS_PROVIDER=coindesk` atau tanpa pengaturan tersebut, `start.ps1` langsung menjalankan pengambilan RSS. Gunakan `check-modules.ps1 -RequireNews` untuk memastikan worker berhasil mengambil berita dan MongoDB menyimpan dokumen dari sumber yang dipilih. Jika mengganti sumber pada stack yang sudah berjalan, jalankan `configure-news.ps1` untuk membaca ulang konfigurasi API dan worker berita.

Pada uji 28 November 2026, 25 artikel CoinDesk masuk dari satu pengambilan RSS ke Kafka dan tersimpan di MongoDB. `check-modules.ps1 -RequireNews` mengembalikan `news_live_verified=true`. Halaman Berita menampilkan label CoinDesk RSS dan tautan artikel ke CoinDesk.

Untuk menggunakan CryptoPanic, ikuti langkah berikut.

1. Buka [CryptoPanic Developer API](https://cryptopanic.com/developers/api/), masuk atau buat akun, lalu selesaikan verifikasi akun yang diminta penyedia.
2. Buka kembali bagian Developer/API pada akun. Periksa paket API, token dan kuota yang benar-benar diberikan. Ketersediaan akses gratis tidak diasumsikan dari proposal lama.
3. Buka `D:\Project_Ai\projek_msbd\.env` di VS Code. Pertahankan semua baris database dan kata sandi yang sudah ada.
4. Isi pengaturan berikut. Ganti placeholder token secara lokal, tanpa mengirimkannya melalui chat:

   ```dotenv
   NEWS_PROVIDER=cryptopanic
   CRYPTOPANIC_AUTH_TOKEN=ISI_TOKEN_AKUN_ANDA
   CRYPTOPANIC_PLAN=developer
   NEWS_POLL_SECONDS=300
   CRYPTOPANIC_MONTHLY_LIMIT=900
   ```

   Paket dapat berupa `developer`, `growth` atau `enterprise`; gunakan nilai sesuai akun. Nilai 900 merupakan batas internal contoh, bukan kuota yang dijanjikan CryptoPanic. Sesuaikan batas ini agar tidak melebihi kuota akun Anda.

5. Simpan `.env`. Dari terminal PowerShell folder proyek, jalankan:

   ```powershell
   .\configure-news.ps1
   ```

   Skrip memuat ulang API dan worker pengambil berita. Simpan token di `.env`.

6. Tunggu sekitar 20 detik, lalu periksa:

   ```powershell
   .\check-modules.ps1 -RequireNews
   ```

   `news_live_verified=true` berarti pengambilan API berhasil dan dokumen berita ditemukan di MongoDB. `all_modules_verified=true` juga memerlukan pipeline transaksi dan MongoDB yang sehat. Apabila akun mengembalikan hasil kosong, pengambilan dapat berstatus sukses tetapi verifikasi dokumen perlu menunggu berita relevan diterima.

7. Buka `http://127.0.0.1:8000/news`. Jika menggunakan port lain, gunakan alamat yang ditampilkan `start.ps1`.

API menggunakan endpoint resmi `https://cryptopanic.com/api/<plan>/v2/posts/`, dengan `public=true`, `currencies=BTC,ETH,SOL` sesuai aset aktif, dan `kind=news`. API versi 2 menggunakan `instruments[].code`; parser juga menerima bentuk `currencies[]` dari payload lama. Token disimpan sebagai `SecretStr`, tidak dikirim ke frontend, dan hanya diteruskan ke worker pengambil berita. Log menyamarkan parameter `auth_token` serta kredensial koneksi.

Pemanggilan setiap lima menit setara 288 permintaan per hari atau sekitar 8.640 per 30 hari bila berjalan terus-menerus. Dengan batas internal 900, maksimal sekitar 75 jam polling tersedia sebelum modul menunggu bulan berikutnya. Untuk penggunaan berkelanjutan, sesuaikan interval dan batas dengan paket akun. Counter bulanan UTC disimpan di Redis secara atomik dan menghitung setiap percobaan HTTP, termasuk yang ditolak.

Sumber resmi: [autentikasi, parameter, respons dan rate limit CryptoPanic](https://cryptopanic.com/developers/api/). RSS publik lama yang diperiksa mengembalikan HTTP 410, sehingga aplikasi menggunakan API JSON v2 dan tidak mengandalkan tutorial RSS lama.

## Status dan penanganan masalah berita

| Status | Arti dan tindakan |
| --- | --- |
| `needs_configuration` | Token belum tersedia. Isi `.env`, lalu jalankan `configure-news.ps1`. |
| `starting` | Worker belum menerbitkan status pertama; periksa kembali setelah startup. |
| `ok` | Poll API terakhir berhasil; `last_success_at` menunjukkan waktunya. |
| `auth_or_plan_error` | HTTP 401/403. Periksa token, paket, kuota dan kemungkinan pembatasan jaringan. Worker mencoba lagi paling cepat 15 menit; setelah perbaikan konfigurasi buat ulang worker. |
| `rate_limited` | HTTP 429. Worker menunggu setidaknya interval polling dan memperhitungkan `Retry-After` hingga satu hari. |
| `quota_exhausted` | Batas bulanan internal tercapai. Berita yang tersimpan tetap dapat dibaca. Counter bulan baru memakai key berbeda. |
| `provider_error` | Timeout, respons gagal, JSON atau skema tidak sesuai. Worker mencoba lagi sesuai interval. |
| MongoDB `down` | Endpoint berita mengembalikan 503; harga dan transaksi tetap dilayani selama Redis/PostgreSQL tersedia. |

Token kosong tidak memicu permintaan ke provider. Berita yang belum diterima tidak diganti dengan judul buatan. Pencarian dan filter UI membaca MongoDB, sehingga tidak menambah pemanggilan CryptoPanic. Sentimen merupakan heuristik kata kunci `keyword_v1`, bukan analisis prediksi harga. Ringkasan dibatasi 1.000 karakter; pembaca membuka tautan penerbit untuk artikel lengkap.

## Alur dan penyimpanan

```mermaid
flowchart LR
  CP[CoinDesk RSS atau CryptoPanic API v2] --> NP[News producer setiap 5 menit]
  NP --> NK[Kafka news.crypto]
  NK --> NC[News consumer]
  NC --> M[(MongoDB news, coins, event_logs)]
  M --> API[FastAPI]
  R[(Redis harga Binance)] --> GEN[Generator / permintaan manual]
  GEN --> O[(PostgreSQL trade_requests / outbox)]
  O --> PUB[Outbox publisher]
  PUB --> TK[Kafka trades.user, key user_id]
  TK --> TC[Trade consumer]
  TC --> SQL[(PostgreSQL users, portfolios, trades)]
  SQL --> API
  API --> UI[Dashboard berita dan simulasi]
```

Topic `news.crypto` mempunyai satu partisi dan retensi tujuh hari. Topic `trades.user` mempunyai tiga partisi, menggunakan `user_id` sebagai key dan retensi tanpa batas sesuai proposal. Topic `events.invalid` menyimpan event baru yang gagal validasi selama tujuh hari. Topic harga dan alert lama tetap dipakai agar consumer Fase 2 kompatibel.

MongoDB menggunakan PyMongo Async. Koleksi:

| Koleksi | Data dan indeks |
| --- | --- |
| `news` | ID unik dengan awalan penyedia. CoinDesk memakai hash tautan artikel dan CryptoPanic memakai ID artikel dari API. Indeks waktu, currencies+waktu, source.domain+waktu, serta teks judul/ringkasan. TTL `expires_at` bawaan 30 hari dari publikasi. |
| `coins` | Tiga dokumen metadata BTC/ETH/SOL, termasuk produk bursa dan label tampilan; upsert berdasarkan simbol. |
| `event_logs` | Audit pemuatan berita dengan ID topic:partition:offset; TTL tujuh hari. Tidak menyimpan token atau seluruh respons provider. |

Producer hanya menandai fingerprint deduplikasi di Redis setelah Kafka mengakui publikasi. Consumer meng-upsert berita berdasarkan ID provider dan audit berdasarkan offset. Replay event yang sama tidak menggandakan dokumen. API `next` dari provider tidak disimpan karena dapat mengandung token. Seluruh URL artikel divalidasi menjadi HTTP(S) publik tanpa kredensial atau parameter token. Frontend merender teks melalui `textContent`.

## Ledger transaksi dan migrasi

Migrasi `003_news_and_simulation.sql` menambahkan tabel biasa berikut ke database PostgreSQL/TimescaleDB yang sudah ada:

| Tabel | Kolom utama dan aturan |
| --- | --- |
| `users` | `id UUID PK`, display_name, `balance NUMERIC(30,8) CHECK >=0`, created_at epoch milidetik, simulated wajib true. |
| `portfolios` | PK `(user_id,symbol)`, FK ke users/assets, quantity NUMERIC(28,8) >=0, total_cost NUMERIC(30,8) >=0, realized_pnl. |
| `trade_requests` | ID UUID unik untuk idempotency, FK user/aset, side buy/sell, quantity/price positif, quoted_at/requested_at epoch ms, origin manual/generator, status queued/filled/rejected, reason, published_at, completed_at. Indeks outbox yang belum terpublikasi dan user+waktu. |
| `trades` | ID UUID sekaligus FK request, FK user/aset, side, quantity, price, total_usdt positif, realized_pnl, executed_at epoch ms, simulated wajib true. Indeks user+waktu dan simbol+waktu. |

Waktu epoch milidetik mengikuti kontrak event aplikasi dan ditampilkan sebagai WIB pada UI. Perhitungan ledger memakai `Decimal` dengan delapan angka desimal dan pembulatan HALF_EVEN. Jumlah order dibatasi lebih dari nol hingga 1.000.000, maksimal delapan angka desimal. Nilai transaksi setelah pembulatan harus positif.

```text
total = round8(quantity × quoted_price)
BUY:
  saldo_baru = saldo_lama − total
  qty_baru   = qty_lama + quantity
  cost_baru  = cost_lama + total
SELL:
  allocated_cost = round8(cost_lama × quantity / qty_lama)
  allocated_cost = cost_lama jika seluruh posisi dijual
  saldo_baru = saldo_lama + total
  qty_baru   = qty_lama − quantity
  cost_baru  = cost_lama − allocated_cost
  realized_pnl_delta = total − allocated_cost
average_cost = cost / qty jika qty > 0
```

Harga order diambil server dari tick Binance di Redis, dengan batas kesegaran yang sama seperti pengaturan pasar. Klien tidak dapat menentukan harga sendiri. Harga dibekukan saat permintaan diterima; antrean Kafka tidak mengubah quote tersebut. Biaya simulasi saat ini nol.

Transaksi ledger mengunci request, kemudian user dan posisi menggunakan `FOR UPDATE`. Pemeriksaan saldo/aset, pembaruan saldo dan posisi, insert audit trade dan perubahan status berada dalam satu transaksi PostgreSQL. Kegagalan database membatalkan semuanya. Penolakan bisnis dicatat sebagai request rejected tanpa mengubah saldo atau mencatat trade berhasil.

Permintaan API lebih dahulu disimpan sebagai outbox. Publisher menunggu acknowledgement Kafka sebelum mengisi published_at. Crash sesudah publikasi dapat mengirim event ulang, tetapi request yang sudah filled/rejected tidak diterapkan lagi. ID yang sama dengan user/aset/side/jumlah berbeda ditolak HTTP 409. UI menyimpan ID pending di sessionStorage, mengunci input, dan memakai ID yang sama saat koneksi pulih atau halaman dimuat ulang.

Request yang masih queued dan belum selesai lebih dari 30 detik setelah publikasi akan dipublikasikan ulang dengan ID sama. Ini memulihkan antrean setelah crash atau restore PostgreSQL yang waktunya tidak sama dengan offset Kafka. Duplikasi pengiriman tetap menghasilkan satu perubahan ledger.

Valuasi portofolio dapat menggunakan harga terakhir maksimal 30 detik, dengan usia quote di API dan label indikatif `≈` bila melewati batas kesegaran pasar. Quote lebih lama tidak digunakan dan valuasi menjadi kosong sampai pembaruan tersedia. Order baru tetap memerlukan harga segar, default kurang dari satu detik. Ini tidak mengubah kuantitas atau saldo tersimpan. Pengembangan tanpa infrastruktur memakai ledger SQLite terpisah dengan dana virtual; transaksi live tetap melewati PostgreSQL dan Kafka.

## API tambahan

| Endpoint | Fungsi |
| --- | --- |
| `GET /api/news?symbol=BTC&q=bitcoin&sentiment=positive` | Berita tersimpan; limit 1–50, offset 0–1000, q maksimal 200 karakter. |
| `GET /api/news/status` | Status provider, worker, kuota dan MongoDB; tanpa token. |
| `GET /api/simulation/users` | Daftar profil dan saldo virtual. |
| `GET /api/simulation/portfolio/{user_id}` | Posisi dan valuasi dari harga yang masih segar. |
| `POST /api/simulation/orders` | Body request_id, user_id, symbol, side, quantity. 202 bila queued, 200 bila sudah selesai. |
| `GET /api/simulation/orders/{request_id}` | Status dan alasan penolakan bila ada. |
| `GET /api/simulation/stats?symbol=BTC` | Jumlah, volume, riwayat 50 trade terbaru dan lima top trader. |
| `GET/PUT /api/simulation/control` | Baca/ubah generator otomatis dengan JSON enabled boolean. |
| `GET /health/modules` | Kesehatan modul baru; berbeda dari readiness pipeline harga. |

`/health/ready` tetap merupakan pemeriksaan pipeline harga Fase 2. Pemeriksaan seluruh modul memerlukan `check-modules.ps1 -RequireNews`. Status `needs_configuration` menyatakan sumber eksternal belum diaktifkan; status `degraded` menunjukkan infrastruktur/worker bermasalah.

## Operasi dan backup

- `start.ps1` mempersiapkan konfigurasi baru tanpa mengganti kredensial lama, membangun satu image, menjalankan migrasi aditif dan MongoDB setup, lalu memakai image yang sama untuk semua worker.
- `stop.ps1` menghentikan stack dengan grace period tanpa menghapus volume.
- `backup.ps1` menyalin dump PostgreSQL dan arsip MongoDB gzip, konfigurasi threshold, checksum kedua arsip serta `.env` privat ke `.data/backups` di D.
- Restore PostgreSQL mengikuti [prosedur TimescaleDB](https://www.tigerdata.com/docs/deploy/self-hosted/backup-and-restore/logical-backup); restore MongoDB memakai `mongorestore --gzip --archive=<arsip>` pada database terpisah untuk pengujian. Jangan mencoba restore ke data aktif sebagai tes.
- Untuk snapshot koleksi berita yang konsisten selama pengambilan backup, jeda worker pengambil/pemuatan berita terlebih dahulu. Kedua database mempunyai pola konsistensi berbeda; backup tidak membuat transaksi terdistribusi lintas database.
- Arsip MongoDB mencakup metadata dan berita yang benar-benar sudah masuk. Tanpa token, koleksi news dapat kosong; ini dilaporkan sebagai berita yang belum diaktifkan.

Volume `mongo_data` dan `mongo_config` berada di virtual disk Docker pada D bersama volume PostgreSQL/Redis/Kafka. Profil browser tes, database tes, cache uv, source, dan arsip backup berada di folder proyek pada D. Komponen sistem Windows/WSL dan metadata profil tetap dapat memakai C.

## Verifikasi

```powershell
.\.venv\Scripts\python.exe -m pytest -q
$env:RUN_TIMESCALE_TESTS='1'
.\.venv\Scripts\python.exe -m pytest tests/integration -q
Remove-Item Env:\RUN_TIMESCALE_TESTS
npm run test:e2e
npm run test:live
.\check-modules.ps1
.\check-modules.ps1 -RequireNews
```

Tes dengan fixture berita berjalan pada database atau browser terpisah dan tidak memasukkan berita buatan ke koleksi utama. Verifikasi API CryptoPanic aktual baru dinyatakan berhasil ketika token pengguna telah tersedia, provider menerima permintaan, dan dokumen nyata telah diproses.
