# PRD Pengembangan dan Redesign Fase 2 — CrossTick

**Versi:** 2.0  
**Tanggal:** 28 November 2026  
**Baseline:** MVP Fase 1, commit `39fcf59853f450af4b7b8924a3c682f477f35916`  
**Pemilik kebutuhan:** tim capstone Manajemen Sistem Basis Data  
**Status:** spesifikasi eksekusi, dengan implementasi lokal fitur inti dan daftar gate penerimaan produksi  
**Produk:** dashboard analitik perbandingan harga kripto; bukan aplikasi transaksi keuangan

## 1. Ringkasan keputusan produk

Fase 2 menambahkan **Ethereum (ETH)** dan **Solana (SOL)** di samping **Bitcoin (BTC)**. Dua koin tersebut dipilih karena nama koin tambahan belum ditentukan secara eksplisit dan proposal awal sudah menyebut BTC, ETH, dan SOL. Menambah koin di luar daftar ini memerlukan validasi pasangan pada kedua bursa, pembaruan registry, seed katalog, pengujian, dan deployment; input simbol bebas tidak dibuka kepada pengguna.

Redesign memperbaiki masalah konkret: halaman Fase 1 menumpuk kartu harga, dua grafik, alert, pipeline, dan tabel tick dalam satu dokumen panjang. Sidebar hanya menggulir ke anchor. Akibatnya konteks bercampur, menu tampak seperti halaman berbeda, dan pengguna merasa harus memakai F11 untuk melihat informasi utama.

Keputusan Fase 2:

1. **Ikhtisar** menjadi ringkasan yang muat dalam viewport browser desktop normal.
2. **Historis** menjadi halaman berbeda; harga, selisih, dan tick menjadi tab di dalamnya.
3. **Alert** memiliki halaman sendiri karena tugas utamanya meninjau notifikasi.
4. **Pipeline** memiliki halaman sendiri karena merupakan tugas operasional.
5. Pemilihan koin mempertahankan halaman aktif; mengganti ETH tidak membuka tab browser atau halaman produk baru.
6. Pengaturan threshold dan kontrol demo merupakan dialog, bukan item halaman baru.
7. Navigasi internal berlangsung di tab browser yang sama, mempunyai URL, mendukung refresh, Back, Forward, dan pembukaan tautan dengan modifier keyboard.
8. Endpoint Fase 1 tanpa parameter simbol tetap berperilaku sebagai BTC.
9. Data sintetis selalu diberi label; tidak ada fallback diam-diam dari harga aktual ke simulasi.
10. Kode dan migrasi disiapkan; keberhasilan runtime Kafka, Redis dan TimescaleDB harus dibuktikan pada lingkungan berinfrastruktur sebelum rilis live.

## 2. Kondisi Fase 1 yang diaudit

### 2.1 Stack dan kemampuan aktual

| Lapisan | Kondisi baseline |
| --- | --- |
| Backend | Python 3.12, FastAPI, Pydantic, Uvicorn |
| Frontend | HTML, CSS, JavaScript dan Canvas, disajikan oleh FastAPI |
| Shell tambahan | Streamlit menyematkan dashboard dalam iframe |
| Event transport | Apache Kafka KRaft, aiokafka, commit offset manual |
| Latest state | Redis, TTL, Lua, pub/sub; memori pada demo lokal |
| Histori | TimescaleDB/PostgreSQL; SQLite pada demo lokal |
| Feed | Binance `BTCUSDT@trade`, Coinbase `BTC-USD` matches |
| Alert | Selisih absolut >0,5%, cooldown 30 detik, audit |
| UI | Kartu harga, grafik harga dan selisih, alert, pipeline, tick, CSV |
| Distribusi | Docker Compose; seluruh port host dibatasi loopback |
| Identitas | Tidak ada login, user account, mitra, subscription atau payment |
| Pengujian | Unit/integration lokal dan Playwright Edge headless |

Nama Flutter, Supabase, Midtrans, pembayaran, loyalty, mitra dan katalog belanja dalam template permintaan tidak merupakan bagian aplikasi ini. PRD tidak menciptakan integrasi tersebut atau migrasi data pelanggan yang sebenarnya tidak ada.

### 2.2 Masalah teknis yang ditemukan

- Model `Tick`, `Comparison`, dan `Alert` hanya menerima literal BTC.
- Normalizer mengunci satu pasangan per bursa.
- Redis key, cooldown, threshold, dan dedup belum mempunyai isolasi multi-aset yang lengkap.
- SQLite tidak memiliki kolom simbol; primary key tick hanya `(timestamp, source)` sehingga ETH dan BTC pada waktu yang sama akan berbenturan.
- TimescaleDB sudah memiliki kolom simbol tetapi mempunyai CHECK constraint `symbol='BTC'` pada dua tabel.
- Query histori tidak memfilter simbol.
- Topic bernama `comparisons.btc` menjadi kontrak lama yang perlu dijaga atau dimigrasikan secara terencana.
- WS hanya mempunyai stream BTC dan UI hanya mempunyai state global satu aset.
- Sidebar memakai anchor, seluruh panel tampil bersamaan, dan shell Streamlit memakai tinggi tetap 1.600 px.

## 3. Tujuan, pengguna, metrik, dan batasan

### 3.1 Tujuan produk

| ID | Tujuan | Kriteria penerimaan |
| --- | --- | --- |
| G-01 | Membandingkan tiga aset pada dua bursa | BTC, ETH dan SOL tersedia; tidak ada pasangan lintas aset |
| G-02 | Menghilangkan kebutuhan F11 | Ringkasan dan navigasi lengkap muat pada viewport 1366×650, 1280×650 dan 1440×900, zoom 100% |
| G-03 | Memperjelas arsitektur informasi | Empat menu menuju empat URL; tiga visual historis menjadi tab |
| G-04 | Mempertahankan kompatibilitas BTC | Request Fase 1 tanpa `symbol` tetap berhasil dan mengembalikan BTC |
| G-05 | Mempertahankan data lama | Jumlah dan nilai record BTC cocok sebelum/sesudah migrasi; backup dan rollback tersedia |
| G-06 | Mencegah kontaminasi UI | Respons/WS BTC terlambat tidak pernah mengisi halaman ETH |
| G-07 | Menyediakan artefak yang dapat dieksekusi | PRD, migrasi, pengujian, runbook dan bukti screenshot tersedia |

### 3.2 Pengguna dan tugas

**Analis/trader observasional:** memilih aset, membandingkan dua sumber, membaca tren dan alert. Aplikasi tidak menawarkan rekomendasi beli/jual atau eksekusi order.

**Dosen/penguji:** memeriksa aliran data, rumus, kesegaran, recovery, justifikasi database dan hasil pengujian.

**Operator/developer lokal:** mengubah konfigurasi deployment, menjalankan migrasi, menguji simulasi dan memantau infrastruktur.

### 3.3 Target nonfungsional

Target berikut merupakan gate pengukuran, bukan klaim hasil produksi yang sudah tercapai:

| ID | Target | Metode ukur |
| --- | --- | --- |
| NFR-01 | Tick sumber → latest state P95 <500 ms pada beban 100 event/detik agregat | Histogram comparator pada stack aktual; clock host sinkron |
| NFR-02 | Event latest state → kartu browser P95 <1 detik | Timestamp publish dan pengamatan browser pada koneksi lokal stabil |
| NFR-03 | Query histori satu jam <1 detik | 30 query warm dan cold, tiga simbol, dataset minimum satu hari |
| NFR-04 | Perpindahan rute cached shell <200 ms | Performance mark; tidak termasuk pembentukan data baru |
| NFR-05 | Tidak ada scroll dokumen horizontal | Ukur `documentElement.scrollWidth <= innerWidth` pada viewport target |
| NFR-06 | Tidak ada scroll dokumen vertikal pada ringkasan desktop target | Ukur `scrollHeight <= innerHeight + 1`; panel alert boleh scroll internal |
| NFR-07 | Satu price WS aktif per tab browser | Amati koneksi saat berganti aset berulang |
| NFR-08 | Retensi tujuh hari dan compression setelah satu hari | Query job TimescaleDB dan buktikan eksekusi pada staging |
| NFR-09 | Tidak ada duplikasi row akibat replay event yang sama | Restart historian, bandingkan primary key dan jumlah record |
| NFR-10 | Keterbacaan | Teks utama 14–16 px, data 26–32 px, metadata minimum 12 px; fokus dan kontras dapat diuji |

### 3.4 Ruang lingkup

**Termasuk:** registry tiga aset, normalisasi dan comparison per simbol, konfigurasi alert per simbol, histori/CSV per simbol, migrasi, navigasi berbasis rute, viewport shell, tab historis, preferensi lokal, states loading/error, regresi BTC dan demonstrasi multi-aset.

**Di luar rilis ini:** trading, wallet, deposit, pembayaran, loyalty, monetisasi, berita/sentimen, bursa ketiga, simbol bebas, akun pelanggan, RBAC multi-tenant, push email/Telegram, konversi kurs USDT aktual dan order-book arbitrage.

**Tidak ada gagal bayar atau kuota pembelian:** aplikasi tidak memiliki transaksi komersial. Edge case yang relevan adalah batas query, kapasitas antrean, koneksi sumber, cooldown, storage dan akses konfigurasi.

## 4. Impact analysis dan kompatibilitas

| Area / berkas | Dampak Fase 2 | Potensi konflik / breaking change | Mitigasi |
| --- | --- | --- | --- |
| `crypto/assets.py` | Registry symbol, nama dan pasangan | Asumsi semua bursa mendukung semua aset | Whitelist eksplisit; pair dicek sebelum aktivasi feed nyata |
| `crypto/config.py` | `ENABLED_SYMBOLS` | Konfigurasi kosong atau duplikat | Validasi tuple nonkosong, unik, maksimal tiga; invalid membuat startup gagal dengan pesan jelas |
| `crypto/domain.py` | Enum menjadi BTC/ETH/SOL | Consumer lama menolak ETH/SOL | Upgrade semua consumer sebelum aktivasi simbol baru |
| Normalizer | Resolve pair ke aset | Deduplikasi menghapus transaksi aset lain pada ms yang sama | Key dedup per source dan simbol; BTC memakai bentuk key lama |
| Producer Binance | Subscribe beberapa stream | Endpoint lama juga membawa BTC | SUBSCRIBE tambahan idempotent; raw/combined payload di-unwrap |
| Producer Coinbase | Beberapa product ID | `last_match` disalahartikan sebagai tick baru | Hanya event `match`; heartbeat tidak menjadi harga |
| Kafka | Key menjadi simbol aktual | Nama `comparisons.btc` tidak lagi deskriptif | Pertahankan sebagai nama transport legacy pada rilis ini; semua payload memiliki simbol |
| Comparator | State dan cooldown terpisah | Perbandingan BTC dengan ETH | Pemeriksaan identitas model dan pembacaan cache per simbol |
| Redis | Key ETH/SOL baru | Threshold BTC lama ter-reset | `settings:threshold` dipertahankan sebagai key BTC; default tidak menimpa value yang ada |
| SQLite | Tambah simbol dan ubah PK tick | Tabrakan key lintas aset; binary lama tidak memahami kolom tambahan | Backup sebelum migrasi, transaksi, FK check, rollback operasional |
| TimescaleDB | Katalog aset dan FK | CHECK lama menolak ETH/SOL | Drop CHECK BTC saja; tambah FK, validasi terpisah, staging mandatory |
| API HTTP | Query opsional `symbol` | Klien lama kehilangan kontrak | Default BTC; endpoint/path/field lama dipertahankan; tambahan field bersifat additive |
| API WS | Query `symbol` dan filter server | Pesan aset lain masuk saat pindah aset | Filter per socket; socket lama ditutup; client memeriksa identitas socket dan simbol |
| Histori | WHERE simbol | Grafik campuran tiga harga | Parameterized query dan uji rentang harga per aset |
| CSV | Tambah kolom simbol | Parser yang mengharuskan tepat delapan kolom | Kolom baru ditambahkan di akhir, didokumentasikan; konsumen wajib memilih nama kolom |
| Frontend | Empat rute dan filter URL | Bookmark anchor lama, tombol Back, data async terlambat | URL router, query state, abort controller, request version, compatibility redirect anchor |
| Streamlit | Tinggi mengikuti viewport | Dua scrollbar/iframe terpotong | Parent dan iframe mengikuti `100dvh`; smoke browser terpisah |
| Dokumentasi / tes | Fase 2 ditandai terpisah | Hasil Fase 1 dianggap bukti live Fase 2 | Simpan baseline dan laporan verifikasi Fase 2 tersendiri |

### 4.1 Kontrak yang dipertahankan

- `/api/prices/latest`, `/api/prices/history`, `/api/comparison/history`, `/api/alerts`, `/api/settings`, `/api/export`, `/health`, `/ws/prices`, dan `/ws/alerts` tetap tersedia.
- Parameter `symbol` tidak wajib. Tanpa parameter, default tetap BTC.
- Field harga, diff, diff_pct, status, threshold dan server timestamp tetap mempunyai arti yang sama.
- Key Redis BTC terbaru, hash perbandingan, list alert dan threshold global lama tetap dapat dibaca.
- ID event BTC tetap `source:timestamp`; ID aset baru `symbol:source:timestamp`. Identitas BTC tidak diganti sehingga replay event lama tidak membuat identitas histori baru.
- Timestamp disimpan UTC; waktu tampilan Asia/Jakarta.
- Rumus, batas kesegaran strict, validasi angka dan cooldown default tidak diubah.

### 4.2 Perubahan yang harus dikelola

1. Binary Fase 1 tidak boleh menulis ke SQLite v2 dengan perintah `INSERT ... VALUES` tanpa daftar kolom: jumlah kolom berubah. Rollback binary memerlukan restore backup atau adapter kompatibilitas.
2. Semua consumer Kafka harus memahami tiga simbol sebelum producer multi-aset diaktifkan. Feature gate BTC-only menjadi tahap awal deployment.
3. Nama topic legacy tetap ada. Rename topic tidak dilakukan bersamaan dengan redesign agar tidak menggandakan risiko replay dan cutover.
4. CSV mendapat kolom `symbol`; parser positional eksternal harus diuji.
5. Label UI berubah, tetapi komponen inti mempunyai ID stabil untuk otomatisasi dan fokus.

## 5. Database migration

### 5.1 Sumber acuan eksekusi

- Fresh TimescaleDB: `db/timescale_schema.sql`.
- Upgrade TimescaleDB: `db/migrations/002_multi_asset.sql` melalui `python -m db.setup`.
- Upgrade demo SQLite: `SqliteHistory._migrate_multi_asset()` pada startup sebelum generator dan HTTP melayani trafik.
- Kedua database adalah adapter alternatif; SQLite bukan replika atau pengganti bukti integrasi TimescaleDB.

### 5.2 Tabel baru `assets`

| Kolom | PostgreSQL | SQLite | Aturan |
| --- | --- | --- | --- |
| `symbol` | TEXT PRIMARY KEY | TEXT PRIMARY KEY | BTC, ETH, SOL dari registry; uppercase |
| `name` | TEXT NOT NULL | TEXT NOT NULL | Nama tampilan yang dapat dibaca |
| `binance_symbol` | TEXT UNIQUE NOT NULL | TEXT UNIQUE NOT NULL | BTCUSDT, ETHUSDT, SOLUSDT |
| `coinbase_product` | TEXT UNIQUE NOT NULL | TEXT UNIQUE NOT NULL | BTC-USD, ETH-USD, SOL-USD |
| `enabled` | BOOLEAN NOT NULL DEFAULT TRUE | INTEGER NOT NULL DEFAULT 1, CHECK 0/1 | Metadata katalog; aktivasi runtime rilis ini melalui ENV |
| `created_at` | TIMESTAMPTZ NOT NULL DEFAULT NOW() | Tidak diperlukan pada adapter demo | Audit pembuatan metadata produksi |

Registry kode menentukan mapping yang didukung. `ENABLED_SYMBOLS` adalah whitelist runtime. Mengubah `assets.enabled` secara manual tidak dianggap mekanisme aktivasi feed pada rilis ini; CRUD katalog dinamis merupakan pekerjaan lanjutan dengan kontrol operator.

Seed memakai `ON CONFLICT DO NOTHING` / `INSERT OR IGNORE`, sehingga tidak menghapus metadata yang sudah ada. Tidak ada cascade delete terhadap histori.

### 5.3 Tabel baru `schema_migrations`

| Kolom | PostgreSQL | SQLite | Aturan |
| --- | --- | --- | --- |
| `version` | INTEGER PRIMARY KEY | INTEGER PRIMARY KEY | Versi 2 untuk migrasi multi-aset |
| `applied_at` | TIMESTAMPTZ NOT NULL DEFAULT NOW() | INTEGER NOT NULL | Waktu penerapan; SQLite epoch ms |

Marker versi bukan alasan melewati validasi integritas atau menjamin seluruh gate produksi lolos. Foreign key production divalidasi setelah transaksi ekspansi.

### 5.4 Perubahan `price_ticks`

**PostgreSQL:** kolom `symbol TEXT NOT NULL` sudah ada. Hapus hanya `price_ticks_symbol_check`; tambahkan FK bernama `price_ticks_asset_fk` ke `assets(symbol)`. Primary key `(time, source, symbol)` dipertahankan. Kolom `time TIMESTAMPTZ`, `price DOUBLE PRECISION`, `quantity DOUBLE PRECISION`, `ingested_at TIMESTAMPTZ`, dan `trade_id TEXT` dipertahankan.

**SQLite:** tambahkan `symbol TEXT NOT NULL DEFAULT 'BTC' REFERENCES assets(symbol)` melalui tabel pengganti. Primary key baru `(symbol, timestamp, source)`. Kolom lama tetap utuh: timestamp INTEGER, source TEXT, price REAL, quantity REAL, payload TEXT. Salin seluruh row lama sebagai BTC. Tidak menebak simbol dari harga atau nama file.

Index utama: `(symbol, source, time DESC)` pada TimescaleDB dan `(symbol, timestamp DESC)` pada SQLite. Quantity mengacu ke base asset; 0,01 ETH bukan 0,01 BTC.

### 5.5 Perubahan `price_comparisons`

**PostgreSQL:** hapus CHECK BTC; tambahkan FK `price_comparisons_asset_fk`. Primary key `(time,event_id)` tetap. Kolom `price_a`, `price_b`, `diff`, `diff_pct` nullable untuk status waiting/stale, sedangkan pasangan fresh wajib mempunyai angka lengkap.

**SQLite:** tambahkan simbol default BTC dan FK. Primary key `(timestamp,event_id)` tetap. ID non-BTC mencakup simbol sehingga tidak bertabrakan dengan ID BTC lama. Index `(symbol,timestamp DESC)` ditambahkan.

Tidak ada rewrite nominal harga, timestamp atau persentase historis. Asumsi USDT≈USD tetap berlaku dan harus terlihat dalam UI.

### 5.6 Perubahan `discrepancy_alerts`

PostgreSQL mendapat FK `discrepancy_alerts_asset_fk` dan index `(symbol,time DESC)`. SQLite mendapat simbol default BTC dengan FK dan index `(symbol,timestamp DESC)`. Payload alert lama dipertahankan. Alert baru wajib mempunyai simbol yang sama dengan kedua input perbandingan.

### 5.7 Prosedur SQLite aman

1. Selesaikan koneksi penulis lama. Jangan menjalankan dua versi aplikasi sebagai writer terhadap file yang sama.
2. Buka koneksi dengan WAL dan busy timeout.
3. Deteksi struktur menggunakan `PRAGMA table_info`; tidak sekadar memeriksa nama file.
4. Jika schema tick lama dan mempunyai data, buat backup memakai SQLite backup API: `<db>.phase1-backup-<epoch_ms>`.
5. Set FK enforcement sementara OFF pada koneksi migrasi, lalu `BEGIN IMMEDIATE`. Ini diperlukan untuk menambah kolom REFERENCES dengan default BTC pada tabel lama.
6. Buat/seed katalog; rename tabel tick lama di dalam transaksi; buat struktur baru; copy seluruh row; hapus tabel perantara setelah copy berhasil.
7. Tambahkan simbol pada tabel comparison dan alert hanya bila kolom belum ada.
8. Buat index, jalankan `PRAGMA foreign_key_check`, tulis marker versi, lalu commit.
9. Pada exception atau cancellation sebelum commit, rollback seluruh transaksi.
10. Aktifkan kembali `PRAGMA foreign_keys=ON` pada blok finally.
11. Verifikasi jumlah BTC, nilai contoh dan histori. Baru setelah itu jalankan generator/layanan.

Migrasi harus idempotent. Restart v2 tidak membuat backup dan copy berulang terhadap tabel yang sudah bermigrasi. Backup tidak ikut dipruning sebagai histori; operator menentukan masa simpan setelah penerimaan.

### 5.8 Prosedur TimescaleDB aman

1. Catat versi image, extension, jumlah row per tabel/simbol, ukuran dan job compression.
2. Ambil `pg_dump` dan uji restore pada database staging terpisah. Snapshot volume tanpa uji restore belum cukup.
3. Jalankan migrasi di staging yang memiliki struktur dan compressed chunk representatif dari produksi.
4. Gunakan lock timeout 5 detik dan statement timeout 120 detik pada transaksi ekspansi. Kegagalan mendapatkan lock harus membatalkan migrasi, bukan menunggu tanpa batas.
5. Gunakan advisory transaction lock agar hanya satu migrator berjalan.
6. Buat katalog dan seed; hapus CHECK BTC spesifik; tambahkan FK `NOT VALID`; jangan drop hypertable atau mengubah primary key time-series lama.
7. Commit ekspansi. Jalankan `VALIDATE CONSTRAINT` terpisah; periksa hasilnya dan catat marker penerimaan operasional.
8. Verifikasi foreign key dan jumlah row sebelum mengaktifkan ETH/SOL.
9. Jalankan kembali migrasi untuk membuktikan idempotency.
10. Uji compression/retention pada image yang dipin. Jika ALTER tidak didukung pada compressed chunk, hentikan cutover dan gunakan prosedur resmi versi tersebut; jangan melakukan drop data untuk memaksa migrasi.

File migrasi adalah ekspansi tanpa delete histori. Restore database tetap merupakan tindakan operasional terencana, bukan sesuatu yang dijalankan otomatis oleh UI.

### 5.9 Kriteria penerimaan migrasi

- `count(BTC)` di tiap tabel setelah migrasi sama dengan sebelum migrasi, sebelum trafik writer dibuka kembali.
- Sampel minimal 100 record BTC mempunyai timestamp, source, harga, quantity dan payload yang sama.
- BTC dan ETH pada timestamp/source yang sama dapat disimpan sebagai dua tick.
- Foreign key menolak simbol yang tidak ada di katalog.
- Index query per simbol tersedia dan query plan tidak mencampur simbol.
- Kegagalan di tengah migrasi tidak meninggalkan tabel tick kosong atau hanya sebagian tersalin.
- Rerun tidak menggandakan seed, row histori, backup atau constraint.
- Backup dapat dibuka dan dibaca dengan adapter Fase 1 yang sesuai.

## 6. Spesifikasi fungsional

### FR-01 — Katalog dan pemilihan koin

**User story:** sebagai analis, saya ingin berpindah antara BTC, ETH dan SOL tanpa kehilangan halaman analisis yang sedang saya buka.

**Flow:**

1. Browser mengambil `GET /api/assets`.
2. Server mengembalikan metadata registry yang termasuk `ENABLED_SYMBOLS`.
3. Browser memilih simbol dari URL. Jika tidak ada, gunakan preferensi browser yang valid; jika tidak ada preferensi valid, gunakan BTC.
4. Dropdown dan daftar sidebar menampilkan daftar yang sama dan menandai pilihan aktif.
5. Ketika simbol berubah, tutup socket lama, batalkan query histori lama, naikkan request version, hapus angka/kurva/tick dari aset sebelumnya, lalu tampilkan loading.
6. Buka socket simbol baru, ambil histori dan health simbol baru, lalu isi tampilan.
7. Tulis simbol ke URL dan localStorage. Halaman aktif dan rentang waktu dipertahankan.

**Aturan:** simbol uppercase dari whitelist, bukan string yang diteruskan langsung ke SQL atau endpoint bursa. BTC tetap wajib aktif pada rilis kompatibilitas ini. `ENABLED_SYMBOLS` menerima JSON seperti `["BTC"]` atau `["BTC","ETH","SOL"]`, tidak menerima tuple kosong, simbol duplikat atau DOGE yang belum didukung.

**Error:** katalog gagal dimuat menampilkan pesan koneksi dan retry lima detik; jangan mengisi dropdown dengan koin yang belum dikonfirmasi server. localStorage yang tidak dapat dibaca tidak menghentikan aplikasi. Simbol API tidak valid menghasilkan 422; simbol valid tetapi tidak diaktifkan menghasilkan 404. URL browser dengan preferensi lama tidak valid dinormalisasi ke aset aktif dengan pilihan yang jelas.

**Acceptance criteria:** tiga pilihan tersedia pada konfigurasi default; ETH di URL menghasilkan ETH pada HTTP/WS/chart/CSV; pindah aset tidak menambah tab browser; snapshot socket lama diabaikan; tidak ada harga BTC ditampilkan dengan judul Ethereum meskipun respons BTC datang terlambat.

### FR-02 — Ingestion dan normalisasi multi-aset

**User story:** sebagai penguji, saya ingin tiga aset melewati pipeline yang sama dengan identitas yang dapat ditelusuri.

**Flow:** producer memulai koneksi → subscribe pasangan aktif → menerima trade/match → capture ingestion time → publish raw topic → normalizer resolve pasangan → validasi → dedup → publish normalized → commit raw offset.

Mapping wajib:

| Simbol | Binance | Coinbase | Base unit |
| --- | --- | --- | --- |
| BTC | BTCUSDT | BTC-USD | BTC |
| ETH | ETHUSDT | ETH-USD | ETH |
| SOL | SOLUSDT | SOL-USD | SOL |

**Validasi:**

- `price` dan `quantity` harus finite dan >0; boolean bukan angka harga.
- Binance timestamp harus integer epoch ms.
- Coinbase timestamp harus mempunyai timezone dan dapat dikonversi ke epoch ms.
- Jarak timestamp sumber dari waktu normalisasi maksimal 60.000 ms.
- Event subscribe acknowledgement, heartbeat dan `last_match` tidak masuk perbandingan sebagai trade baru.
- Pair tidak dikenal ditolak; pasangan BTC/EUR tidak boleh dianggap BTC/USD.
- Dedup mengikuti source+symbol+timestamp, dengan bentuk key BTC lama tetap digunakan untuk kompatibilitas.

**Delivery:** producer menunggu acknowledgement `all`; consumer menulis marker dedup setelah output diakui; offset hanya committed setelah side effect wajib berhasil. Record tidak valid masuk `prices.invalid`; kegagalan infrastruktur mengulang record yang sama. Assignment yang dicabut menyebabkan consumer restart untuk replay.

**Edge cases:** satu pair gagal tidak boleh diisi dengan harga aset lain. Tidak ada jaminan replay untuk event yang belum masuk Kafka. Dua trade pada milidetik yang sama masih didedup sesuai aturan baseline, sehingga agregasi quantity tidak diklaim sebagai volume resmi bursa. Batas satu menit berarti replay raw yang terlalu tua akan dikarantina, bukan dipakai sebagai harga segar.

**Acceptance criteria:** enam kombinasi source/asset menghasilkan model dengan simbol yang tepat; trade BTC dan ETH pada timestamp sama sama-sama diteruskan; invalid event tidak menggeser cache; restart historian tidak menggandakan row dengan identitas sama.

### FR-03 — Comparison, freshness dan alert per aset

**User story:** sebagai analis, saya ingin selisih yang dihitung berasal dari aset yang sama dan waktu yang berdekatan.

```text
A = normalized_price_usd Binance untuk simbol S
B = normalized_price_usd Coinbase untuk simbol S
diff(S) = A - B
diff_pct(S) = (A - B) / B × 100
exceeded(S) = abs(diff_pct(S)) > threshold(S)
```

Perhitungan memakai Decimal dari representasi string angka. Input B=0 sudah ditolak sebelum pembagian. Threshold tepat sama dengan nilai absolut diff_pct tidak memicu alert.

Contoh sintetis ETH: Binance $3.457,50, Coinbase $3.450,00 → diff $7,50 → diff_pct 0,2173913043%. Threshold 0,5% tidak terlampaui. Binance $3.420,00 dan Coinbase $3.450,00 → diff -$30,00 → -0,8695652174%; arah negatif juga memicu alert jika di luar ambang.

**Freshness:** kedua sumber tersedia; gap timestamp <`STALE_THRESHOLD_MS`; umur sumber terlama <batas tersebut; timestamp masa depan di luar toleransi tidak dipakai. Default 1.000 ms. Dua data sama-sama lama tetap basi walaupun jarak timestamp keduanya nol.

**State:** `waiting` bila belum ada pasangan lengkap; `fresh` bila semua kondisi terpenuhi; `stale` bila data tersedia tetapi tidak layak dibandingkan. Pada waiting/stale, diff dan diff_pct harus null, indikator ambang tidak diisi, dan alert tidak diterbitkan. Kartu sumber masih boleh menampilkan last known price dengan usia dan badge basi.

**Cooldown:** 30 detik per simbol; alert ETH tidak menahan alert BTC. Claim atomik menyimpan identitas event; retry event yang sama diizinkan menyelesaikan side effect. Redis list mempertahankan sepuluh alert terbaru **per simbol** selama satu jam. Histori SQL menjadi audit tahan lama selama retensi.

**Kesegaran tanpa tick:** watchdog membarui state stale; heartbeat WS terjadwal berdasarkan deadline nyata, bukan timeout yang terus direset oleh pesan aset lain. Ketika SOL berhenti dan BTC terus bergerak, socket SOL tetap menerima pembaruan waiting/stale.

**Acceptance criteria:** unit test gap 999/1000 ms; snapshot tiap aset tidak mengandung tick aset lain; threshold 0,5% strict; kedua arah diuji; stop kedua feed satu simbol tetap terdeteksi; pending heartbeat tidak kelaparan karena traffic simbol lain.

### FR-04 — Pengaturan ambang per koin

**User story:** sebagai operator lokal, saya ingin threshold ETH berbeda dari BTC tanpa mengubah seluruh pasar.

**Flow:** pilih aset → buka dialog → lihat label aset → ubah nilai → validasi browser → PUT dengan simbol yang ditangkap saat submit → server validasi → simpan → publish snapshot aset itu → tutup dialog dan tampilkan konfirmasi bernama aset.

**Input:** angka JSON finite, >0 sampai 100. UI memakai minimum 0,001 dan step 0,001 untuk pengeditan. Server menolak boolean, string nonnumerik, null, nol, negatif, NaN dan infinity. Server masih menerima angka positif lebih kecil dari step UI untuk kompatibilitas klien API; konsumen tidak boleh menyimpulkan min API sama dengan min HTML.

**Persistence:** Redis BTC tetap memakai `settings:threshold`; ETH memakai `settings:threshold:ETH`; SOL memakai `settings:threshold:SOL`. Konfigurasi bertahan sesuai persistence Redis AOF. Demo lokal menyimpan perubahan dalam memori dan kembali ke default saat restart; UI tidak mengklaim threshold demo sudah tersimpan lintas restart.

**Error:** ketika save gagal, dialog tetap terbuka, input tidak hilang, pesan inline terlihat dan tombol dapat dicoba kembali. Menutup dialog ketika request masih berjalan tidak membatalkan perubahan yang sudah diterima server. Respons save ETH yang terlambat tidak boleh menimpa model threshold SOL yang kini aktif.

**Acceptance criteria:** PUT ETH=0,2 tidak mengubah BTC; permintaan invalid menghasilkan 422; cross-origin write ditolak 403; satu klik submit tidak menghasilkan request ganda; pesan konfirmasi menyebut aset dan nilai yang benar.

### FR-05 — Histori, tab dan ekspor

**User story:** sebagai analis, saya ingin membandingkan tren pada koin yang sama, lalu mengekspor hasil yang bisa dikenali.

**Flow:** pilih dropdown Rentang waktu pada Ikhtisar atau Historis → pilih 5/15/30 menit atau 1/3/6/12/24 jam → browser meminta agregasi dengan simbol dan rentang → server query berdasarkan simbol → tampilkan hasil → opsional ekspor CSV dengan simbol/rentang/agregasi yang sama. Pada Historis, tab Harga/Selisih/Tick terbaru tetap tersedia.

**Agregasi:** default lima detik untuk 5–60 menit; 15 detik untuk 3 jam; 30 detik untuk 6 jam; 60 detik untuk 12 jam; 120 detik untuk 24 jam. Ini membatasi jumlah titik menjadi sekitar 720 per source. Grafik harga memakai rata-rata harga tiap source dan bucket. Grafik selisih memakai rata-rata diff_pct dari comparison fresh dalam bucket dan menyimpan maksimum nilai absolut teramati untuk ringkasan. Maksimum tidak dihitung dari nilai rata-rata. Bucket tanpa pasangan segar tidak diisi nol. Gap lebih dari tiga bucket tidak disambung; untuk rentang default lima detik, batas gap tetap 15 detik.

**Batas:** minutes 1–1440 pada API; bucket_seconds 1–300, termasuk pada ekspor CSV. UI menawarkan 5, 15, 30, 60, 180, 360, 720, 1440 menit melalui dropdown. Histori dimuat setiap lima detik ketika tab browser terlihat. Tick terbaru adalah sampel event yang diterima browser, bukan audit seluruh trade; maksimum tiga puluh baris disimpan pada state browser.

**CSV:** nama `crosstick-<SYMBOL>-history.csv`; kolom timestamp, price_binance, price_coinbase, diff, diff_pct, max_abs_diff_pct, samples, simulated, symbol. Timestamp epoch ms UTC; UI WIB. Header tetap ada jika hasil kosong. Flag simulated tidak boleh dihilangkan pada demo.

**Error:** cancel query lama saat berpindah aset/rentang; abaikan respons dengan version lama. Ketika query histori gagal dan data lama masih tersedia, tandai koneksi histori terputus; jangan menganggap kurva lama sebagai hasil refresh sukses. Render gap; jangan menyambung gap lebih dari tiga bucket agregasi. Tidak ada data palsu pada mode live baru dinyalakan.

**Acceptance criteria:** query ETH tidak mengembalikan bucket BTC; tab hanya mengubah panel historis dalam rute yang sama; CSV simbol/rentang sesuai URL; cold refresh tab Selisih mempertahankan pilihan; kondisi kosong tidak tampil sebagai garis nol.

### FR-06 — Halaman alert

**User story:** sebagai analis, saya ingin meninjau alert aset aktif tanpa memenuhi layar ringkasan.

Halaman `/alerts?symbol=ETH` menampilkan sepuluh alert terbaru satu jam untuk ETH, cap symbol, threshold saat kejadian, arah perbedaan, dan waktu. Angka badge berarti jumlah alert recent yang tersedia, bukan jumlah pesan belum dibaca. Tidak ada read/unread state karena belum ada identitas akun.

Ikhtisar menggunakan sumber recent yang sama sebagai ringkasan dengan scroll internal. Endpoint audit `GET /api/alerts?limit=100` tersedia untuk pengembangan daftar historis lanjutan. Filter waktu, pagination audit, dan acknowledgement per pengguna masuk Should-Have; tidak boleh ditampilkan sebagai kontrol aktif sebelum backend dan identitasnya tersedia.

**Empty:** “Belum ada alert” dan penjelasan threshold/cooldown. **Error:** socket reconnect ditandai, last known alert tetap terlihat dengan waktu; tidak membuat alert dummy. **Edge:** alert BTC tidak muncul di halaman ETH; perubahan threshold tidak mengubah threshold yang tercatat pada alert historis.

**Acceptance criteria:** hanya aset terpilih, urutan terbaru dahulu, pesan negatif/positif benar, tidak ada klaim unread, empty state dapat dibedakan dari proses memuat.

### FR-07 — Pipeline dan diagnostik

**User story:** sebagai penguji, saya ingin melihat layanan dan sumber yang sedang mendukung koin pilihan.

Halaman Pipeline berisi aliran empat tahap, status latest state dan histori, koneksi browser, usia sumber, throughput dan latency P95. Metrik throughput/P95 saat ini merupakan **metrik pipeline agregat semua aset**; bukan angka khusus koin aktif. UI atau penjelasan metrik wajib menyatakan konteks itu.

Demo menampilkan generator → normalisasi/pembanding → memori+SQLite → WebSocket. Live menampilkan bursa → broker/consumer → Redis/SQL → WebSocket. Menampilkan Kafka pada demo lokal akan menjadi klaim salah dan tidak diizinkan.

Health feed memakai batas lima detik untuk indikator koneksi sumber, sedangkan comparison memakai batas default satu detik. “Feed hidup” tidak otomatis berarti pasangan masih layak dibandingkan. `/health` menguji state, histori dan usia feed; tidak memeriksa metadata Kafka secara langsung. Icon tahap broker adalah indikasi aliran yang teramati, bukan bukti semua partition Kafka sehat.

**Acceptance criteria:** demo tidak menandai Kafka benar-benar terhubung; histori down tampil terbatas; event rate kembali nol setelah traffic berhenti; sumber stale tidak diberi centang segar; penjelasan metrik agregat tersedia.

### FR-08 — Simulasi terisolasi per aset

**Flow:** pilih SOL → buka Kontrol demo → klik Uji selisih → server menaikkan Binance SOL 0,8% selama delapan detik → jalur normalisasi/perbandingan normal menghasilkan alert bila threshold/cooldown memungkinkan. Jeda Coinbase SOL tidak menjeda Coinbase BTC.

Default fase demo menghasilkan ketiga aset setiap 0,25 detik per putaran. Harga sintetis memakai basis berbeda; semua tampilan dan CSV tetap ditandai simulated. Histori seed per aset hanya dibuat jika aset tersebut belum mempunyai tick pada database demo. Menambah ETH pada database BTC lama tidak menghapus atau menyemai ulang seluruh histori BTC.

**Acceptance criteria:** skenario hanya pada demo lokal; live mengembalikan 409; isolation per simbol teruji; resume otomatis memulihkan pair; dialog tidak menambah tinggi dokumen Ikhtisar.

## 7. Kontrak API, URL dan cache

### 7.1 HTTP

| Method dan path | Parameter/body | Hasil / error |
| --- | --- | --- |
| GET `/api/assets` | Tidak memerlukan simbol | assets metadata dan default_symbol |
| GET `/api/prices/latest` | symbol opsional, default BTC | Snapshot dengan symbol, mode, prices, comparison, alerts, metrics |
| GET `/api/prices/history` | symbol, minutes, bucket_seconds | Bucket harga per source |
| GET `/api/comparison/history` | symbol, minutes, bucket_seconds | Bucket comparison fresh |
| GET `/api/alerts` | symbol, limit 1–100 | Audit SQL; fallback recent cache saat histori gagal |
| GET `/api/settings` | symbol | Threshold aset dan parameter freshness/cooldown |
| PUT `/api/settings` | symbol; `{"threshold":0.5}` | Nilai tersimpan; 422 invalid; 403 cross-origin |
| POST `/api/demo/scenario` | symbol; action spike/pause/resume, source | State skenario; 409 pada mode live |
| GET `/api/export` | symbol, minutes, bucket_seconds (default 5) | CSV dan Content-Disposition bernama simbol |
| GET `/health` | symbol | dependency health dan feed aset itu; bukan broker metadata |
| GET `/metrics` | Tidak ada filter | Registry Prometheus proses API |

Fallback audit cache dapat berisi paling banyak sepuluh alert walaupun limit lebih besar; versi API lanjutan Should-Have menambahkan indikator source/degraded dan pagination agar klien audit tidak mengira fallback merupakan audit lengkap.

### 7.2 WebSocket

- `/ws/prices?symbol=ETH`: snapshot awal dan push ETH; BTC default bila query tidak ada.
- `/ws/alerts?symbol=SOL`: alert awal SOL, alert baru SOL dan heartbeat.
- Subscribe state sebelum membaca snapshot awal untuk memperkecil gap snapshot/subscription.
- Antrean klien dibatasi 32 event; harga lama boleh dikoalesensi. Audit alert harus diambil ulang dari storage ketika klien membutuhkan kelengkapan.
- Heartbeat maksimal sekitar satu detik tanpa tick terpilih; traffic aset lain tidak memperpanjang deadline.
- Server menutup origin yang tidak sesuai dengan code 1008; kegagalan internal stream menutup 1011; browser melakukan bounded reconnect.
- Tidak ada claim delivery exactly-once ke browser.

Contoh bagian comparison, **data sintetis**:

```json
{
  "symbol": "ETH",
  "price_binance": 3457.5,
  "price_coinbase": 3450.0,
  "diff": 7.5,
  "diff_pct": 0.21739130434782608,
  "status": "fresh",
  "threshold_exceeded": false,
  "timestamp_gap_ms": 200
}
```

### 7.3 Redis dan identitas

| Kategori | BTC kompatibel | ETH/SOL |
| --- | --- | --- |
| Latest price | `price:binance:BTC`, `price:coinbase:BTC` | Ganti suffix simbol |
| Timestamp/event | Suffix `:ts` / `:event` | Pola sama, TTL 60 detik |
| Comparison | `comparison:BTC:latest` | `comparison:ETH:latest`, `comparison:SOL:latest` |
| Threshold | `settings:threshold` | `settings:threshold:ETH`, `settings:threshold:SOL` |
| Cooldown | `alerts:BTC:cooldown` | Namespace simbol masing-masing |
| Recent alerts | `alerts:BTC:recent` | Namespace simbol masing-masing |
| ID BTC | `binance:<ms>` atau `coinbase:<ms>` | `ETH:binance:<ms>`, `SOL:coinbase:<ms>` |

Schema payload tetap mengandung simbol. Jangan mengandalkan nama topic atau bentuk ID saja untuk menentukan aset. Redis bukan pemilik histori lengkap; TTL cache tidak menghapus audit SQL.

## 8. UI/UX revamp dan design system

### 8.1 Arsitektur informasi dan keputusan navbar

| Menu / kontrol | Destination | Perilaku | Alasan |
| --- | --- | --- | --- |
| Ikhtisar pasar | `/?symbol=BTC` | Halaman, tab browser sama | Monitoring ringkas berbeda dari investigasi histori |
| Grafik historis | `/history?symbol=ETH` | Halaman dengan tab internal | Harga, selisih dan tick merupakan satu konteks analisis |
| Tab Harga | `/history?symbol=ETH&chart=prices` | Ganti panel historis | Bukan tugas baru yang memerlukan item sidebar |
| Tab Selisih | `/history?symbol=ETH&chart=spread` | Ganti panel historis | Range dan simbol tetap sama |
| Tab Tick terbaru | `/history?symbol=ETH&chart=ticks` | Ganti panel menjadi tabel | Sampel tick masih berkaitan dengan histori |
| Alert harga | `/alerts?symbol=SOL` | Halaman | Tugas meninjau notifikasi mempunyai prioritas dan state berbeda |
| Status pipeline | `/pipeline?symbol=BTC` | Halaman | Diagnostik operasional dipisahkan dari monitor pasar |
| Bitcoin/Ethereum/Solana di sidebar | URL saat ini + symbol | Filter; tidak ganti menu aktif | Aset adalah konteks, bukan tiga halaman berbeda |
| Dropdown koin | URL saat ini + symbol | Sama dengan daftar aset sidebar | Pilihan cepat di area kerja, terutama mobile |
| Pengaturan alert | Dialog | Tetap di halaman aktif | Form pendek satu nilai; tidak perlu halaman pengaturan besar |
| Kontrol demo | Dialog | Tetap di halaman aktif | Tidak menambah tinggi halaman dan tidak merupakan fungsi live |
| Dokumentasi API | `/docs` | Navigasi browser biasa di tab sama | Halaman teknis tersendiri; tombol Back kembali ke dashboard |
| Ekspor data | `/api/export?...` | Download CSV | Tidak membuka halaman kosong atau tab baru |

Seluruh link mempunyai href nyata. Klik standar memakai router tanpa full reload. Ctrl/Cmd-click tetap boleh membuka tab atas pilihan eksplisit pengguna. Rute server `/history`, `/alerts`, dan `/pipeline` menyajikan shell yang sama agar refresh/deep link tidak 404.

`symbol`, `minutes`, dan `chart` berada pada query URL. Mengubah tab internal tidak menghapus simbol. localStorage hanya menyimpan preferensi simbol, bukan harga, token atau histori. URL eksplisit selalu lebih tinggi prioritasnya daripada localStorage. Anchor lama `#history`, `#alerts`, `#pipeline` dinormalisasi ke rute pengganti.

### 8.2 Hierarki tiap halaman

**Ikhtisar:** nama halaman → label sumber data → pemilihan aset → tiga kartu harga → grafik harga + ringkasan alert. Pipeline, grafik selisih penuh, dan tabel tick dipindahkan dari ringkasan. Nilai harga dan status stale lebih penting daripada dekorasi.

**Historis:** judul → konteks aset → tab visual → range waktu → panel besar. Hanya satu visual utama aktif agar skala grafik terbaca tanpa mengecilkan keseluruhan aplikasi.

**Alert:** judul dan simbol → indikator mode → list recent dan cooldown. Pada desktop list dapat memakai dua kolom; pada ponsel satu kolom. Scroll terjadi di list pada desktop.

**Pipeline:** judul → konteks aset → status keseluruhan → tahapan aliran → status dependency → metrik agregat. Gangguan tidak disamarkan sebagai indikator hijau.

### 8.3 Kontrak viewport: tidak memerlukan F11

- Ukuran acuan memakai **CSS viewport browser**, bukan resolusi monitor fisik. Monitor 1366×768 umumnya mempunyai area konten lebih pendek karena tab/address bar; oleh sebab itu acceptance memakai tinggi 650 CSS px.
- Desktop >960 px memakai app shell `height:100dvh`. Topbar 52 px; main memakai flex column dengan `min-height:0`.
- Sidebar mempunyai tinggi viewport dan scroll internal bila aksesibilitas/tinggi layar memerlukannya. Item pengaturan tidak boleh hilang di bawah viewport.
- Header, mode label, asset selector dan kartu tidak dipaksa mengecil dengan CSS scale.
- Konten chart menggunakan sisa ruang (`flex:1; min-height:0`); canvas mengikuti parent melalui ResizeObserver.
- Alert, tabel dan dialog mempunyai overflow internal; jangan mengunci isi penting tanpa area scroll.
- Tidak ada `requestFullscreen()`, kewajiban zoom out, `transform:scale()` global, atau instruksi menggunakan F11 sebagai solusi.
- Pada lebar ≤960 px, layout mengikuti alur vertikal yang dapat discroll secara normal. Mobile tidak diwajibkan memuat seluruh data dalam satu layar fisik.
- Pada tinggi desktop ≤600 px, izinkan scroll main untuk menjaga keterbacaan grafik. Ini adalah fallback untuk jendela sangat pendek, bukan kebutuhan fullscreen.
- Dialog demo menggantikan ekspansi panel inline sehingga uji skenario tidak menggeser dashboard ke bawah.
- Shell Streamlit dan iframe mengikuti viewport, tidak menggunakan tinggi tetap 1.600 px.

### 8.4 Token design system

Satuan dasar spacing adalah 4 px. Dark merupakan tema rilis ini. Light merupakan spesifikasi token Should-Have; jangan menampilkan toggle sebelum seluruh komponen dan grafik mendukungnya.

| Token | Dark | Light target | Pemakaian |
| --- | --- | --- | --- |
| canvas | `#0C0E12` | `#F5F7FB` | Latar aplikasi |
| sidebar | `#101319` | `#FFFFFF` | Navigasi |
| surface | `#13171E` | `#FFFFFF` | Kartu dan panel |
| surface elevated | `#1A222D` | `#EDF1F7` | Dropdown/dialog field |
| border | `#303A49` | `#CBD4E1` | Pemisah, input, kartu |
| text primary | `#EEF2F8` | `#172234` | Judul dan nilai utama |
| text secondary | `#99A5B8` | `#4F6076` | Metadata terbaca |
| accent / Binance line | `#B5EF65` | `#3D6C00` | CTA, active navigation, grafik Binance |
| Coinbase line | `#82A1FF` | `#315AC5` | Grafik Coinbase |
| warning | `#F0C47A` | `#835200` | Basi, threshold exceeded |
| error | `#FF9B99` | `#A62431` | Error form, koneksi gagal |
| success surface | `#263421` | `#E9F2DC` | Status sehat |
| focus ring | `#B5EF65` | `#315AC5` | Fokus keyboard 2 px, offset 3 px |

BTC memakai identitas amber, ETH periwinkle dan SOL mint pada glyph aset. Warna aset tidak mengganti arti status. Warna garis Binance/Coinbase konsisten ketika aset berubah.

**Tipografi:** system stack Inter/Segoe UI/Arial; body 16 px; label tugas 14 px; metadata 12 px; page title 25–30 px, weight 600; panel title 15–16 px, weight 550–600; harga 26–32 px dengan tabular numerals; percentage 12–14 px. Huruf kapital dan tracking hanya untuk eyebrow/badge pendek.

**Spacing:** 4, 8, 12, 16, 20, 24, 32 px. Padding shell desktop 12–24 px sesuai tinggi; gap kartu 12 px; gap panel 14–16 px; kontrol inline 8 px. Ruang kosong besar tidak boleh mengorbankan keterlihatan kontrol utama.

**Radius:** input/button 6 px; card/panel 8 px; dialog 10–12 px; badge 4 px; avatar/aset berbentuk lingkaran. Border 1 px. Shadow hanya pada dialog/toast atau drawer mobile, bukan setiap card.

**Interaksi:** hover 120–180 ms; fokus selalu terlihat; dropdown dan tombol tetap dapat digunakan keyboard. Motion tidak boleh menjadi satu-satunya tanda sukses. Hormati `prefers-reduced-motion`. Loading tidak boleh mengubah width angka secara ekstrem atau menggeser header.

**Kontras:** teks normal ditargetkan ≥4,5:1; teks besar dan batas komponen penting ≥3:1. Verifikasi token aktual pada tiap surface, bukan mengasumsikan status berwarna otomatis cukup kontras. Error/warning selalu disertai label, bukan dot saja.

### 8.5 Spesifikasi komponen dan state

| Komponen | Default / populated | Loading | Empty | Error / degraded / disabled |
| --- | --- | --- | --- | --- |
| Asset selector | Nama dan ticker aktif | “Memuat koin…”; pilihan tidak direkayasa | “Belum ada koin aktif” | Pesan katalog gagal, retry; validasi simbol di server |
| Sidebar asset row | Glyph, nama, pasangan; aria-pressed aktif | Metadata placeholder | Tidak membuat row dummy | Tidak memperlihatkan centang source sehat dari metadata saja |
| Price card | Harga, unit, sumber, usia dan badge | Skeleton netral, nilai lama aset lain dihapus | Dash dan “Menunggu data” | Last known price boleh bertahan untuk simbol sama, badge Basi dan usia tetap bertambah |
| Spread card | Signed nominal, percent, progress terhadap ambang | Dash, indikator “Memuat” | “Menunggu kedua sumber harga” | Diff null; “Tidak dibandingkan”; tidak menampilkan nol seolah fresh |
| Chart | Dua garis berlabel atau satu garis spread | “Memuat riwayat…” | “Belum ada riwayat”; sumbu tidak menciptakan data | Pertahankan kurva terakhir dengan keterangan histori terputus; retry otomatis |
| Tab historis | Satu aria-selected=true | Panel isi dapat loading tanpa mengganti tab | Tab tetap tersedia | Tab tidak reset saat fetch gagal |
| Range control | Dropdown 5/15/30 menit dan 1/3/6/12/24 jam | Pertahankan pilihan; batalkan query sebelumnya | Header rentang tetap konsisten | Pesan kegagalan tidak mengubah rentang ke nilai lain |
| Alert list | Simbol, arah, persentase, waktu dan threshold saat kejadian | “Memuat alert…” | “Belum ada alert”, penjelasan cooldown | Koneksi reconnect terlihat; audit tidak digantikan alert dummy |
| Tick table | 30 sampel terbaru, volume base unit | “Menunggu tick pertama…” | Row penjelasan, colspan tepat | Usia saat diterima disimpan; tidak diklaim sebagai freshness saat ini |
| Pipeline stage | Indikasi aliran yang teramati | “Memuat” | Source belum menerima tick | Warna amber + “Terbatas”; broker metadata tidak diklaim telah diperiksa |
| Threshold dialog | Nama aset, nilai, hint dan dua tombol | Submit disabled selama request | Nilai kosong tidak boleh disubmit | Error inline, fokus error; input tetap utuh |
| Demo dialog | Aksi dan status skenario aset aktif | Tombol request disabled | Tersedia hanya mode demo lokal | Error server ditampilkan; tidak tersedia pada mode live |
| Export button | Download bernama simbol/rentang | Browser menangani download | CSV header valid | Server error tidak membuka tab kosong dengan data palsu |
| Connection pill | “Terhubung” | “Menghubungkan/Menyambungkan” | Tidak ada koneksi awal | Terputus setelah heartbeat tidak diterima; harga tetap diukur usianya |

### 8.6 Aksesibilitas dan fokus

1. Sidebar adalah landmark navigation; item aktif memiliki `aria-current=page`.
2. Dropdown memiliki label unik “Pilih koin”; grup daftar sidebar diberi label berbeda agar pembaca layar dan otomatisasi tidak ambigu.
3. Tab memakai tablist/tab, aria-selected, roving tabindex; ArrowLeft/Right, Home dan End berpindah tab.
4. Navigasi halaman memindahkan fokus ke main tanpa menggulir seluruh shell secara tidak perlu.
5. Dialog memakai native dialog, label judul, close eksplisit, Escape dan fokus kembali ke pemicu.
6. Harga yang berubah setiap tick tidak diumumkan seluruhnya melalui aria-live agar pembaca layar tidak dibanjiri. Gunakan status koneksi/form seperlunya.
7. Grafik memiliki nama aksesibel; angka inti tersedia sebagai teks/kartu dan ekspor. Tooltip tidak menjadi satu-satunya tempat melihat harga.
8. Tabel mempunyai header dan region scroll horizontal yang dapat dioperasikan; scroll horizontal tabel tidak membuat seluruh halaman melebar.
9. Target pointer minimal 32 px pada desktop, diusahakan 44 px pada mobile. Pemeriksaan zoom 200% memakai mode reflow, tidak memaksa satu layar tanpa scroll.

## 9. Wireframe berbasis teks

Ukuran berikut menjelaskan hierarki dan ownership scroll; bukan perintah mempertahankan ukuran karakter atau mengurangi ukuran font.

### 9.1 Ikhtisar desktop — `/`

```text
+--------------------+----------------------------------------------------------------+
| crosstick.         | Workspace / Ikhtisar                     WIB     Terhubung     |
|--------------------+----------------------------------------------------------------|
| Ikhtisar pasar  *  | Ikhtisar pasar                    [Perbarui] [Ekspor data]      |
| Grafik historis    | Harga terbaru dan selisih antar bursa                           |
| Alert harga   [2]  | [MODE DEMO] Data sintetis; bukan harga pasar     [Kontrol demo] |
| Status pipeline    |                                                                |
|                    | [ETH] Ethereum                       Koin [Ethereum (ETH) v]   |
| ASET DIPANTAU   3  |                                                                |
| Bitcoin            | +------------------+ +------------------+ +------------------+ |
| Ethereum       *   | | Binance    Segar | | Coinbase   Segar | | Selisih harga    | |
| Solana             | | $3,457.50        | | $3,450.00        | | +$7.50  +0.217%  | |
|                    | | change + spark   | | change + spark   | | ambang / status  | |
|                    | | usia tick        | | usia tick        | | pengaturan       | |
|                    | +------------------+ +------------------+ +------------------+ |
|                    | +---------------------------------------+ +------------------+ |
|                    | | Perbandingan harga                    | | Alert terbaru [2]| |
|                    | | Binance ----- Coinbase -----           | | ETH +0.65%       | |
|                    | |                                       | | waktu / threshold| |
|                    | |       canvas mengisi sisa tinggi      | | ETH -0.72%       | |
|                    | |                                       | | scroll internal  | |
| Pengaturan alert   | +---------------------------------------+ +------------------+ |
| Dokumentasi API    |                                                                |
| MSBD          v2.0 | crosstick.                               ETH / 2 bursa         |
+--------------------+----------------------------------------------------------------+
Seluruh shell muat dalam viewport 1366x650. Panel lain berada pada halaman sesuai tugas.
```

### 9.2 Historis — `/history?symbol=ETH&chart=prices`

```text
+--------------------+----------------------------------------------------------------+
| Navigasi tetap     | Workspace / Grafik historis                     Terhubung      |
|                    | Grafik historis                         [Perbarui] [Ekspor]    |
| Grafik historis *  | [MODE DEMO / DATA BURSA]                                        |
|                    | Ethereum                               [Ethereum (ETH) v]    |
|                    | [Harga *] [Selisih] [Tick terbaru]          [Rentang waktu v] |
|                    | +------------------------------------------------------------+ |
|                    | | Perbandingan harga / ETH                                  | |
|                    | | Binance -- $3,457.50      Coinbase -- $3,450.00              | |
|                    | |                                                            | |
|                    | |                CANVAS BESAR                                | |
|                    | |                tooltip waktu + kedua harga                 | |
|                    | |                                                            | |
|                    | | WIB axis                           USD axis                 | |
|                    | +------------------------------------------------------------+ |
|                    | Footer waktu dan refresh                                      |
+--------------------+----------------------------------------------------------------+
Tab Selisih mengganti isi panel dengan garis persen, area ambang +/- dan maksimum.
Tab tidak membuka menu/sidebar atau tab browser baru.
```

### 9.3 Historis, tab tick — `/history?symbol=ETH&chart=ticks`

```text
| Ethereum                              [Ethereum (ETH) v]                            |
| [Harga] [Selisih] [Tick terbaru *]                       [Rentang waktu: 1 jam v]    |
| +--------------------------------------------------------------------------------+ |
| | Tick terbaru — sampel yang diterima dashboard                         STREAM    | |
| | Waktu WIB | Bursa    | Harga USD | Volume ETH | Usia saat diterima | Status       | |
| | 15:00:01  | Binance  | 3,457.50  | 0.100000   | 12 ms              | Segar        | |
| | 15:00:01  | Coinbase | 3,450.00  | 0.200000   | 19 ms              | Segar        | |
| | ... maks. 30 baris; body tabel scroll, header tetap ...                         | |
| +--------------------------------------------------------------------------------+ |
```

Range memengaruhi histori/ekspor; tabel tetap menjelaskan dirinya sebagai tick terbaru, bukan hasil query seluruh rentang. Jika produk nantinya membutuhkan query tick penuh, gunakan endpoint terpisah dengan pagination dan label baru.

### 9.4 Alert — `/alerts?symbol=SOL`

```text
+--------------------+----------------------------------------------------------------+
| Navigasi tetap     | Workspace / Alert harga                                         |
| Alert harga     *  | Alert harga                               [Pengaturan alert]   |
|                    | [MODE DEMO / DATA BURSA]                                        |
|                    | Solana                                  [Solana (SOL) v]       |
|                    | +------------------------------------------------------------+ |
|                    | | Alert harga SOL                            [jumlah recent] | |
|                    | | SOL +0.65%                     | SOL -0.73%                 | |
|                    | | Binance lebih tinggi           | Coinbase lebih tinggi      | |
|                    | | waktu + ambang saat kejadian    | waktu + ambang kejadian    | |
|                    | |------------------------------------------------------------| |
|                    | | list recent: maksimum 10 / satu jam, scroll internal       | |
|                    | |                                                            | |
|                    | | Empty: Belum ada alert; penjelasan threshold dan cooldown  | |
|                    | |------------------------------------------------------------| |
|                    | | Cooldown 30 detik per simbol                                | |
|                    | +------------------------------------------------------------+ |
+--------------------+----------------------------------------------------------------+
```

### 9.5 Pipeline — `/pipeline?symbol=BTC`

```text
+--------------------+----------------------------------------------------------------+
| Navigasi tetap     | Workspace / Status pipeline                                     |
| Status pipeline *  | Status pipeline                                                 |
|                    | [MODE DEMO / DATA BURSA]                                         |
|                    | Bitcoin                                 [Bitcoin (BTC) v]       |
|                    | +------------------------------------------------------------+ |
|                    | | Status aliran data                             [Berjalan]  | |
|                    | | Metrik agregat semua koin                                  | |
|                    | |                                                            | |
|                    | | [Sumber] -> [Pemroses] -> [State/Histori] -> [WebSocket]   | |
|                    | |                                                            | |
|                    | | Koin: BTC                  | State terbaru: tersedia       | |
|                    | | Histori: tersedia          | Browser: WebSocket aktif      | |
|                    | |                                                            | |
|                    | | [Latensi P95: ... ms]      [Throughput 5 detik: ... /s]   | |
|                    | | total event                           [Health check]       | |
|                    | +------------------------------------------------------------+ |
+--------------------+----------------------------------------------------------------+
Mode demo: sumber adalah generator lokal, storage adalah memori dan SQLite.
Mode live: label Kafka tidak berarti health metadata broker sudah diperiksa.
```

### 9.6 Dialog pengaturan threshold

```text
+----------------------------------------------------+
| Bell                                     [Tutup X] |
| Atur ambang alert                                  |
| Koin: ETH — pengaturan hanya berlaku untuk koin ini |
|                                                    |
| Ambang selisih (%)                                  |
| [ 0.500                                        % ] |
| Hanya pasangan fresh yang memicu alert.              |
| Cooldown mencegah pengulangan.                       |
|                                                    |
| Error inline bila input/request gagal              |
|                       [Batal] [Simpan pengaturan]  |
+----------------------------------------------------+
```

### 9.7 Dialog kontrol demo

```text
+----------------------------------------------------+
| Kontrol demo                             [Tutup X] |
| Koin aktif: SOL                                    |
| Data ini sintetis dan hanya untuk demonstrasi.       |
|                                                    |
| [Uji selisih +0,8%]  [Jeda / Lanjutkan Coinbase]    |
|                                                    |
| Status skenario / error request / masa aktif 8 dtk   |
+----------------------------------------------------+
```

### 9.8 Mobile, alur vertikal normal

```text
+--------------------------------------+
| Menu  Ikhtisar pasar       Terhubung  |
| Ikhtisar pasar                        |
| [Perbarui] [Ekspor data]              |
| [MODE DEMO] Penjelasan simulasi       |
| Ethereum             [ETH v]         |
| +---------------+ +----------------+ |
| | Binance       | | Coinbase       | |
| | harga + usia  | | harga + usia   | |
| +---------------+ +----------------+ |
| +----------------------------------+ |
| | Selisih harga + ambang           | |
| +----------------------------------+ |
| +----------------------------------+ |
| | Grafik harga                     | |
| +----------------------------------+ |
| +----------------------------------+ |
| | Ringkasan alert                  | |
| +----------------------------------+ |
+--------------------------------------+
Scroll vertikal diperbolehkan. Menu menjadi drawer; hanya tabel yang boleh scroll horizontal.

## 10. Role matrix dan batas otorisasi

### 10.1 Fakta implementasi saat ini

MVP tidak memiliki tabel pengguna, sesi login, JWT atau enforcement RBAC. “Operator lokal” adalah konteks penggunaan dan izin sistem operasi, bukan role yang sudah diverifikasi backend. Semua pemakai browser pada instance lokal yang sama saat ini dapat mengubah threshold. Origin guard mencegah cross-origin write, tetapi **bukan** pengganti autentikasi atau otorisasi.

Fase 2 lokal mempertahankan model tersebut agar perubahan multi-aset tidak menciptakan sistem akun baru yang tidak diminta. Port deployment tetap loopback. Apabila instance hendak dipublikasikan ke jaringan bersama/internet, gate otorisasi di bawah menjadi Must-Have sebelum publikasi.

### 10.2 Matriks kebijakan target untuk instance bersama

| Capability | Viewer | Operator | Maintainer/DevOps | Enforcement yang diperlukan |
| --- | --- | --- | --- | --- |
| Membaca daftar koin aktif | Ya | Ya | Ya | Endpoint read |
| Membaca harga, comparison, histori | Ya | Ya | Ya | Endpoint read; limit query |
| Membaca alert recent | Ya | Ya | Ya | Read; tidak ada data personal |
| Memilih koin/rentang/tema lokal | Ya | Ya | Ya | State browser; tidak mengubah konfigurasi server |
| Ekspor CSV harga | Ya | Ya | Ya | Endpoint read; batas rentang |
| Melihat health teredaksi | Ya | Ya | Ya | Jangan mengembalikan DSN, token atau credential |
| Mengubah threshold | Tidak | Ya | Ya | Authorization backend, bukan hanya menyembunyikan tombol |
| Menjalankan skenario demo | Tidak | Hanya app_mode demo | Hanya app_mode demo | Role + mode gate; live tetap 409 |
| Mengaktifkan simbol dari registry | Tidak | Tidak | Ya | ENV/deployment terkontrol; bukan free-form input |
| Menambah pasangan baru | Tidak | Tidak | Ya | Code review, seed katalog, smoke feed, deploy |
| Menjalankan migrasi/restore | Tidak | Tidak | Ya | Credential database dan akses deployment di luar browser |
| Membaca log worker / broker | Tidak | Tergantung lingkungan | Ya | Infra credentials; endpoint telemetry terpisah |
| Mengeksekusi order | Tidak | Tidak | Tidak | Tidak ada kemampuan trading pada produk |

Tidak ada role Mitra karena tidak ada model kemitraan. Admin produk bila kelak ditambahkan dipetakan ke Operator; Admin sistem dipetakan ke Maintainer. Keduanya tidak boleh disatukan dengan hak database superuser di browser.

### 10.3 Rancangan enforcement lanjutan

- Untuk instance demo lokal: tetap tanpa akun dan hanya loopback; dokumentasikan bahwa pengguna lokal memiliki kemampuan konfigurasi bersama.
- Untuk instance bersama: tambah mode read-only atau operator credential pada dependency backend untuk semua write route. Kontrak error 401 jika credential tidak ada/invalid dan 403 jika capability tidak cukup.
- Token operator tidak boleh berada di query URL, source frontend, localStorage atau log. Gunakan header Authorization melalui mekanisme sesi yang dirancang dan HTTPS untuk akses remote.
- Role/read-only flag diperiksa server; DOM toggle tidak dianggap kontrol keamanan.
- Threshold write dari klien Fase 1 tanpa credential pada instance bersama akan menjadi perubahan kontrak keamanan yang harus dikomunikasikan dan diuji; jangan mengaktifkan enforcement secara diam-diam pada deployment lama.
- Audit konfigurasi dan identitas operator merupakan pekerjaan terpisah; jangan menambahkan `user_id` palsu ke histori harga yang sebelumnya tidak mempunyai akun.

Status enforcement target ini **belum diimplementasikan** oleh perubahan lokal multi-koin/redesign. Tidak boleh mendemonstrasikan login Admin palsu atau menyatakan role sudah aman hanya karena item menu berbeda.

## 11. Prioritas MoSCoW dan urutan pengerjaan

### 11.1 Must-Have

| ID | Pekerjaan | Dependensi | Artefak selesai |
| --- | --- | --- | --- |
| M-01 | Registry BTC/ETH/SOL dan feature gate BTC-only | Baseline tercatat | Asset catalog dan validasi config |
| M-02 | Backup + migrasi SQLite dan TimescaleDB | M-01 | SQL, migrator transaksional, tes preservasi |
| M-03 | Normalizer, producer, cache dan comparison per simbol | M-01/M-02 | Worker serta unit test enam pair |
| M-04 | Threshold/cooldown/alert terisolasi | M-03 | Uji dua alert simbol berbeda tidak saling menahan |
| M-05 | HTTP/WS/history/CSV per simbol, default BTC | M-03/M-04 | Contract test dan invalid query handling |
| M-06 | Routing empat halaman dan tab historis | Kontrak URL disepakati | Deep-link, refresh, Back/Forward dan active state |
| M-07 | Layout viewport tanpa F11 dan iframe mengikuti viewport | M-06 | Bukti ukuran normal dan tes tidak ada clipping |
| M-08 | Race protection saat pindah aset dan fallback koneksi | M-05/M-06 | Abort/version/socket identity/heartbeat deadline |
| M-09 | Empty/loading/error/accessibility dasar | M-07/M-08 | States dapat dibedakan; fokus dan keyboard berfungsi |
| M-10 | Dokumentasi, regresi BTC dan runbook rollback | Semua inti | PRD, evidence, gate produksi yang terbuka dicatat |
| M-11 | Validasi stack aktual sebelum deployment live | M-02–M-10 | Compose berjalan, feed, Redis Lua dan SQL tervalidasi |
| M-12 | Enforcement write/read-only jika deployment bersama | Keputusan deployment bersama | Role backend dan audit; bukan syarat demo loopback |

### 11.2 Should-Have

1. Daftar audit alert dengan pagination, filter waktu, source/degraded marker dan maksimum 100 per halaman.
2. Metrik per simbol selain metrik agregat, tanpa cardinality dari trade_id atau timestamp.
3. Validasi product availability otomatis sebelum startup producer, termasuk status pair yang dihentikan sementara.
4. Health broker Kafka dan consumer lag langsung, terpisah dari indikasi feed yang segar.
5. Tema light dengan token lengkap, `prefers-color-scheme` pada kunjungan awal dan preferensi tersimpan.
6. Retry/restore threshold demo secara durable jika pengguna menghendaki konfigurasi lintas restart SQLite.
7. Pemeriksaan axe/kontras otomatis, matriks Safari/Firefox/Edge dan pengujian zoom 200%.
8. Topic replacement yang lebih deskriptif bagi `comparisons.btc` melalui dual-write/consumer migration terpisah.

### 11.3 Could-Have

1. Watchlist lokal untuk mengurutkan tiga aset.
2. Perbandingan beberapa aset dalam tabel ringkas tanpa mencampur sumbu harga absolut.
3. Preset threshold per volatilitas dengan konfigurasi eksplisit, bukan rekomendasi trading.
4. Saved chart range dan preferensi tab per aset.
5. Benchmark playback dari fixture historis untuk presentasi tanpa jaringan.
6. Download laporan PNG grafik setelah privacy dan label simulated diverifikasi.

### 11.4 Won't-Have pada rilis ini

Autotrading, pembayaran, wallet, berita, loyalty, subscription, rekomendasi investasi personal, mitra, registrasi akun publik, simbol bebas dan integrasi bursa ketiga tidak termasuk. Setiap penambahan tersebut memerlukan PRD dan impact analysis tersendiri.

### 11.5 Urutan teknis dan desain

```text
Baseline + backup + acceptance target
              |
              v
Registry + schema migration + integrity tests
              |
              v
Domain/worker/state + HTTP/WS compatibility
              |
              v
Design tokens + shell + input/modal/tab components
              |
              v
Routes + asset selection + chart/alert/pipeline integration
              |
              v
Migration rehearsal + browser/viewport/failure regression
              |
              v
BTC-only canary -> cutover -> ETH -> SOL -> observation
```

Desain alur dan kontrak dapat ditinjau sebelum migrasi berjalan, tetapi aktivasi UI ETH/SOL pada instance live menunggu backend dan storage siap. Jangan mengubah teks dropdown menjadi tiga aset sementara data backend masih BTC.

### 11.6 Paket kerja dan estimasi perencanaan

| Paket | Estimasi manusia | Deliverable | Exit condition |
| --- | --- | --- | --- |
| P1 Analisis/kontrak/desain | 1–2 hari | PRD, wireframe, URL/data contract | Reviewer produk/teknik memahami batasan |
| P2 Database dan domain | 2–3 hari | Migrasi, restore test, multi-symbol rules | Data BTC dipertahankan; FK dan isolasi lolos |
| P3 Worker dan API | 2–3 hari | Producer/consumer/state/WS/history | Legacy BTC + ketiga aset lolos kontrak |
| P4 Shell dan komponen | 2–3 hari | Layout, pages, tabs, dialog | Tidak perlu F11; tidak ada false navigation |
| P5 Integrasi dan QA | 2–3 hari | E2E, race/failure/performance evidence | Gate lokal hijau, issue ditriase |
| P6 Staging/cutover/observasi | 1–2 hari + durasi soak | Runbook dan penerimaan infra | Tidak ada loss data yang diakui Kafka; kondisi jaringan diketahui |

Estimasi merupakan kapasitas perencanaan untuk satu tim kecil, bukan jadwal kalender yang telah dijanjikan. Implementasi lokal yang sudah dikerjakan tidak menghapus kebutuhan rehearsal dan observasi infrastruktur.

## 12. Rencana rilis, migrasi UI dan rollback

### 12.1 Flag dan konfigurasi

| Config | Baseline / tahap awal | Tahap akhir | Aturan |
| --- | --- | --- | --- |
| `APP_MODE` | demo untuk development | live untuk infra | Tidak berubah otomatis ketika koneksi gagal |
| `DATA_SOURCE` | simulated pada rehearsal | exchange setelah feed lolos | Label UI mengikuti mode |
| `ENABLED_SYMBOLS` | `["BTC"]` | `["BTC","ETH","SOL"]` | BTC selalu termasuk; aktifkan bertahap |
| `KAFKA_GROUP_VERSION` | v1 untuk melanjutkan group lama | v2 untuk canary terpisah | Jangan mengganti versi group tanpa memperhitungkan replay |
| `REDIS_DB` | 0 | 1 pada canary, atau 0 pada cutover terkoordinasi | Host Redis tetap sesuai lingkungan; key BTC lama tidak dihapus |
| `TIMESCALE_DSN` | Database staging restore | Database tujuan yang sudah diterima | Jangan memasukkan credential ke repo/log |

Config group/Redis memudahkan isolasi tetapi **belum** menjadikan seluruh pipeline blue-green: topic output dan historian juga harus dipisahkan jika memakai broker bersama. Jangan menjalankan dua pipeline yang belum disepakati terhadap topic output dan database produksi yang sama lalu menganggapnya shadow tanpa side effect.

`REDIS_DB` dipakai Compose. Script yang dijalankan dari host membaca `REDIS_URL`; sesuaikan URL host tersebut ke database Redis canary yang benar, jangan mengira perubahan REDIS_DB otomatis mengubah semua client di luar Compose.

### 12.2 Tahap A — persiapan dan backup

1. Catat SHA binary/schema dan hasil regresi BTC.
2. Catat jumlah record, contoh nilai BTC, threshold BTC, cooldown yang masih berlaku dan offset consumer.
3. Pastikan retensi Kafka menutup durasi backup + restore + replay + verifikasi dengan margin; satu jam default mungkin tidak cukup. Tingkatkan retensi sementara sebelum rehearsal jika diperlukan dan hitung kebutuhan disk.
4. Ambil backup yang dapat direstore. Uji restore, bukan hanya keberadaan file.
5. Untuk demo SQLite, tutup writer lama; jangan mencoba hot-upgrade dua versi pada satu file.

### 12.3 Tahap B — staging/green terisolasi

1. Gunakan database staging hasil restore dan Kafka/Redis terisolasi, atau topic namespace dan grup yang telah diimplementasikan serta diuji secara lengkap.
2. Jalankan migrasi; validasi jumlah/nilai, FK, compressed chunk, retention dan idempotency.
3. Jalankan Fase 2 dengan BTC-only dan source simulated dahulu, lalu exchange pada lingkungan yang mempunyai akses feed.
4. Uji ulang semua kontrak BTC, navigasi, WS dan ekspor.
5. Aktifkan ETH, lalu SOL. Verifikasi identitas price/history/alert dan kapasitas CPU/RAM/disk.
6. Jalankan failure test dan observasi minimal 30 menit per tahap serta soak lebih lama sebelum mengklaim uptime.

Blue-green lengkap membutuhkan kapasitas tambahan. Bila mesin tidak cukup untuk dua stack, lakukan rehearsal pada mesin terpisah; jangan mengorbankan instance live demi menyalakan canary pada host yang kehabisan memori.

### 12.4 Tahap C — sinkronisasi dan cutover

1. Definisikan watermark backup yang menghubungkan histori ke offset event Kafka.
2. Sinkronkan tail setelah backup memakai replay event normalized/comparison/alert yang tervalidasi ke sink idempotent. Raw yang sudah lebih dari satu menit tidak diumpankan lagi ke normalizer live karena akan dikarantina; backfill historis memakai kontrak historian.
3. Pastikan tidak ada rentang offset yang melewati retensi sebelum disalin.
4. Salin threshold BTC aktual ke latest state green; jangan menggantinya dengan default 0,5% jika operator sudah mengubahnya. Pertahankan sisa cooldown bila masih berlaku.
5. Hentikan atau fence writer lama pada titik yang disepakati; catat offset akhir; sinkronkan sampai watermark akhir.
6. Pastikan sumber green segar, histori konsisten dan endpoint siap. Alihkan reverse proxy secara atomik ke API/UI green; jangan mengubah port pengguna secara mendadak tanpa rute pengganti.
7. Pantau error, reconnect, age, consumer lag dan query latency. Perpindahan socket boleh memicu reconnect terkontrol; UI tidak boleh menunjukkan fresh ketika belum ada pasangan baru.
8. Aktifkan ETH dahulu pada target; setelah observasi diterima, aktifkan SOL.

Job mirror/replay dan reverse proxy tersebut adalah **tugas gate produksi**. Tidak dijalankan oleh build lokal ini. Klaim zero downtime/RPO nol baru boleh diberikan setelah watermark, restore dan replay dibuktikan; keberadaan Docker Compose saja tidak membuktikannya.

### 12.5 Rollback

**Rollback fitur:** set `ENABLED_SYMBOLS=["BTC"]`, redeploy v2, dan verifikasi kontrak BTC. Histori ETH/SOL tetap disimpan; jangan menghapus row untuk menyederhanakan rollback.

**Rollback desain:** gunakan artefak frontend Fase 1 dengan backend v2 yang kompatibel BTC jika masalah hanya pada UI. Pertahankan route fallback dan asset/URL compatibility. Jangan menurunkan model database ketika hanya stylesheet yang rusak.

**Rollback binary penuh:** kembalikan trafik ke instance blue yang sehat dan telah diketahui watermark-nya. Untuk SQLite, hentikan writer dan gunakan backup Fase 1 pada file target terpisah; arsipkan database v2 agar data setelah migrasi tidak hilang. Menimpa file v2 dengan backup lama tanpa arsip tidak diperbolehkan.

**Rollback database produksi:** bukan langkah otomatis. Prefer forward fix atau pertahankan schema ekspansi kompatibel. Restore hanya setelah menghitung tail data baru dan menerima rencana replay; tidak melakukan `DROP assets` ketika tabel histori sudah memiliki FK ke katalog.

**Pemicu rollback:** kontaminasi simbol, berkurangnya count BTC tanpa sebab retensi, mayoritas snapshot fresh tidak tersedia, error validasi migrasi, clipping kontrol utama pada viewport target, atau p95 melampaui target selama jendela observasi yang disepakati. Besaran window dan SLO diputuskan berdasarkan baseline staging, bukan satu sampel acak.

### 12.6 Checklist pelepasan

- [ ] Semua consumer yang membaca event baru memahami tiga simbol.
- [ ] Backup/restore dan watermark diuji.
- [ ] FK valid; jumlah/nilai BTC sesuai.
- [ ] Endpoint lama dan key BTC tetap benar.
- [ ] Feed aktual semua pasangan yang akan aktif terverifikasi.
- [ ] Mode/source label tidak salah.
- [ ] Seluruh page target muat tanpa F11, termasuk footer/aksi pipeline yang tidak terpotong.
- [ ] Reload/back/forward dan race pergantian aset lolos.
- [ ] Role/read-only gate diterapkan jika instance bukan loopback demo.
- [ ] Prosedur rollback dan artefak versi lama tersedia.
- [ ] Bukti performance, reliability dan known limitations ditandatangani reviewer teknis.

## 13. Rencana QA yang dapat dieksekusi

| ID | Skenario | Hasil yang diwajibkan |
| --- | --- | --- |
| QA-01 | Enam pair sumber/aset | Normalize ke simbol benar, harga/quantity positif |
| QA-02 | BTC dan ETH timestamp/source sama | Dua tick tersimpan; bukan conflict ignore |
| QA-03 | Binance BTC + Coinbase ETH | Comparison ditolak; tidak ada diff/alert |
| QA-04 | Harga NaN, infinity, nol, bool | Invalid; tidak diteruskan |
| QA-05 | Gap 999 ms dan 1000 ms | Fresh pada 999, stale pada 1000 untuk batas default |
| QA-06 | Dua timestamp sama-sama lama | Stale walau gap nol |
| QA-07 | ETH threshold berubah | BTC dan SOL tidak berubah |
| QA-08 | BTC dan SOL melewati ambang bersamaan | Cooldown tidak saling menahan |
| QA-09 | Feed SOL berhenti, BTC/ETH tetap hidup | Heartbeat SOL tetap berjalan dan status menjadi stale/waiting |
| QA-10 | Respons histori BTC terlambat setelah pilih ETH | Tidak mengubah kurva ETH |
| QA-11 | Socket lama mengirim sesudah aset berubah | Event diabaikan |
| QA-12 | `/history?symbol=SOL&chart=spread&minutes=15` cold load | SOL, tab Selisih dan 15m aktif |
| QA-13 | Back/Forward antar aset/rute/range | Kontrol, URL dan data konsisten |
| QA-14 | Migrasi database BTC berisi data | Count/nilai terjaga; backup terbaca; rerun idempotent |
| QA-15 | Migrasi gagal/cancel di tengah transaksi | Rollback, tidak ada kehilangan tabel/row |
| QA-16 | Foreign key simbol tidak dikenal | Insert ditolak |
| QA-17 | Restart consumer setelah side effect sebelum commit | Tidak menggandakan row histori |
| QA-18 | Viewport 1366×650 dan 1280×650 | Dokumen dan main tidak overflow; canvas terbaca; semua aksi utama terlihat |
| QA-19 | Viewport 1024×700 dan 1440×900 | Semua page muat; pipeline tidak terpotong di dalam panel |
| QA-20 | Ponsel 390×844 | Drawer, dropdown, scroll normal; tidak ada overflow horizontal dokumen |
| QA-21 | Keyboard tab/arrow/Home/End/Escape | Fokus dapat dipahami, dialog dan tab berfungsi |
| QA-22 | Source aktual down | Tidak diganti data sintetis; label mode tetap benar |
| QA-23 | Redis down, DB down, Kafka restart | Degraded/retry terlihat, offset tidak dilompati tanpa alasan |
| QA-24 | CSV ETH 15m kosong/terisi | Filename dan symbol benar; header valid; flag simulated ada |
| QA-25 | Query invalid/disabled aset | 422/404; tidak membuat arbitrary subscription |
| QA-26 | Cross-origin write/socket | Ditolak; same-origin tetap bekerja |
| QA-27 | Native browser mode | `fullscreenElement` null; tidak ada CSS scale global sebagai solusi |
| QA-28 | Threshold request gagal | Dialog dan input bertahan, inline error, tombol aktif kembali |
| QA-29 | Akhir masa recent alert satu jam | Empty state tampil kembali; tidak menyisakan list lama |
| QA-30 | Streamlit shell | Iframe tidak lagi fixed 1600 px, route dan chart usable pada browser normal |

Perintah verifikasi lokal:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
npm run test:e2e
.\.venv\Scripts\python.exe -m compileall -q crypto backend consumers producers db dashboard scripts
```

Perintah infrastruktur setelah rehearsal dan review konfigurasi:

```powershell
docker compose config
docker compose up --build -d
.\.venv\Scripts\python.exe -m scripts.verify_pipeline
```

`scripts.verify_pipeline` diperluas untuk semua simbol aktif: snapshot, kedua sumber pada normalized Kafka event, key Redis dan row TimescaleDB per simbol. Script tetap perlu dijalankan pada stack aktual; keberadaan script bukan bukti infrastrukturnya sudah lolos. Audit, recovery, retensi dan SLO memerlukan pengujian tambahan yang tercantum di atas.

## 14. Status implementasi dan pekerjaan tersisa

### 14.1 Implementasi lokal dalam perubahan ini

- Registry BTC/ETH/SOL dan gate simbol aktif.
- Generalisasi model, normalizer, producer, comparator, key/cache/cooldown/threshold.
- Isolasi histori dan ekspor, migrasi SQLite beserta backup dan seed metadata PostgreSQL.
- Endpoint katalog dan query simbol; kontrak BTC default.
- Empat rute, tab Historis, selector aset, URL dan preferensi browser.
- Shell viewport, fallback mobile, dialog demo dan iframe Streamlit mengikuti viewport.
- Loading, indikator histori terputus, keyboard tab dan proteksi respons aset terlambat.
- Tes backend, browser desktop/mobile, screenshot dan bukti ukuran jendela biasa.

Hasil run final dicatat di `docs/testing-phase2.md`. Daftar spesifikasi QA bukan daftar yang otomatis sudah lolos; sebagian membutuhkan broker/database/network aktual.

### 14.2 Gate yang belum boleh dianggap selesai

- Eksekusi SQL pada TimescaleDB dengan compressed chunk dan data aktual.
- Pengujian Lua/TTL/reconnect Redis dan replay broker aktual untuk semua aset.
- Koneksi publik Binance/Coinbase untuk setiap pasangan aktif dari jaringan deployment.
- Pengukuran SLO, uptime dan retensi selama durasi representatif.
- Mirror/watermark dan rehearsal cutover blue-green.
- RBAC/authentication untuk deployment bersama.
- Light mode, audit pagination dan direct broker/consumer-lag telemetry.

## 15. Referensi teknis dan keputusan lanjutan

Kontrak multiple stream/combined payload Binance dirujuk pada [dokumentasi resmi Binance](https://github.com/binance/binance-spot-api-docs/blob/master/web-socket-streams.md). Subscription product dan perlakuan match/heartbeat Coinbase dirujuk pada [Coinbase Exchange WebSocket Channels](https://docs.cdp.coinbase.com/exchange/websocket-feed/channels).

Constraint, index dan migrasi hypertable harus mengikuti versi TimescaleDB yang dipakai; lihat [hypertable documentation](https://www.tigerdata.com/docs/reference/timescaledb/hypertables). Dokumentasi terbaru dapat berbeda dari image yang dipin; gunakan staging pada image tersebut sebelum menerapkan DDL.

Semantik consumer/commit mengacu pada [aiokafka consumer](https://aiokafka.readthedocs.io/en/stable/consumer.html). Pub/sub tidak durable; gunakan histori untuk audit, sesuai [Redis Pub/Sub](https://redis.io/docs/latest/develop/pubsub/).

Keputusan tambahan yang dapat mengubah cakupan harus dibuat sebagai perubahan PRD: koin di luar ETH/SOL, sumber kurs stablecoin, deployment publik, login operator, kebutuhan histori lintas retensi tujuh hari, dan distribusi alert keluar aplikasi. Kebutuhan tersebut tidak menghalangi perbaikan multi-koin dan viewport lokal yang sudah ditetapkan di sini.
```
