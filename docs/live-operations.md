# Operasi CrossTick dengan data bursa

Ruang lingkup rilis mengikuti PRD 23 November dan PRD Fase 2: perbandingan BTC/ETH/SOL dari Binance USDT dan Coinbase USD, alert, histori, ekspor, serta dashboard. Aplikasi berjalan pada komputer lokal dengan port loopback. Data berasal dari public market feed; tidak ada order atau API key perdagangan.

## Menjalankan dan menghentikan

1. Buka Docker Desktop dan tunggu engine aktif.
2. Dari folder proyek, jalankan `start.ps1`; gunakan `-Port 8001` jika port 8000 terpakai.
3. Tunggu pesan **Pipeline live terverifikasi**, lalu buka alamat yang ditampilkan.
4. Hentikan dengan `stop.ps1`. Jangan memakai `docker compose down -v` karena opsi tersebut menghapus volume.

Launcher membuat `.env` dengan kata sandi acak hanya jika belum ada. Konfigurasi lama tidak ditimpa. Kata sandi pada `.env` harus tetap sesuai dengan volume PostgreSQL yang sudah diinisialisasi. Mengubah variabel password saja tidak mengubah password role dalam database lama.

`APP_MODE=live` dan `DATA_SOURCE=exchange` merupakan mode normal. Launcher menolak `DATA_SOURCE=simulated`. Tidak ada fallback otomatis ke generator atau SQLite. `start-demo.ps1` tersedia khusus pengembangan dan tidak dapat memenuhi `/health/ready`.

## Penyimpanan pada drive D

| Isi | Lokasi komputer ini |
| --- | --- |
| Aplikasi Docker | `D:\CrossTickRuntime\Docker` |
| Virtual disk data, image, build cache, named volume | `D:\CrossTickRuntime\DockerData\disk\docker_data.vhdx` |
| Distribusi internal Docker | `D:\CrossTickRuntime\DockerData\main\ext4.vhdx` |
| Swap WSL, maksimum 2 GB | `D:\CrossTickRuntime\wsl-swap.vhdx` |
| Installer dan file sementara instalasi | `D:\CrossTickRuntime\installers`, `D:\CrossTickRuntime\temp` |
| Sumber aplikasi, konfigurasi, pengujian, backup lokal | `D:\Project_Ai\projek_msbd` |

`scripts/install-runtime.ps1` memakai flag resmi `--installation-dir` dan `--wsl-default-data-root`. File kecil `%USERPROFILE%\.wslconfig` menentukan swap di D dan batas RAM 4 GB pada instalasi baru. Pengaturan WSL yang sudah ada dicadangkan dan dipertahankan selain lokasi swap. Komponen Windows/WSL, registrasi installer, metadata Docker Desktop dan sebagian log profil tetap dikelola Windows pada C. Memasang runtime tidak menjamin penggunaan C menjadi nol.

Jangan memindahkan `.vhdx` ketika Docker/WSL berjalan. Untuk mengganti lokasi sesudah instalasi, gunakan **Docker Desktop → Settings → Resources → Advanced → Disk image location**. `start.ps1` memeriksa lokasi disk sebelum menjalankan build/pull. Named volume `crosstick_timescale_data`, `crosstick_redis_data`, dan `crosstick_kafka_data` berada di virtual disk Docker tersebut. Lokasi `/var/lib/docker` yang terlihat di container adalah path Linux di dalam disk D.

## Jaringan dan waktu

Binance memakai endpoint market data resmi `wss://data-stream.binance.vision/ws`. Coinbase memakai `wss://ws-feed.exchange.coinbase.com`. Producer mengirim subscription seluruh aset aktif, mengabaikan heartbeat/snapshot sebagai tick, menunggu acknowledgement Kafka, dan menyambung ulang dengan backoff.

Pada jaringan komputer ini, DNS sistem mengarahkan domain Coinbase ke halaman blokir XL. Konfigurasi lokal `.env` memakai:

```dotenv
EXCHANGE_DNS_OVER_HTTPS=https://cloudflare-dns.com/dns-query
```

Resolver ini hanya berlaku di proses producer dan alat pemeriksaan. Alamat IP diambil ulang saat reconnect. URL, HTTP Host, SNI dan pemeriksaan sertifikat tetap memakai hostname bursa. Pengaturan DNS Windows tidak diubah. Tanpa nilai ini aplikasi memakai resolver sistem. Resolusi khusus ini membuka koneksi langsung; jaringan yang mewajibkan proxy perlu konfigurasi jaringan yang sesuai.

Untuk CA jaringan perusahaan yang sah, `EXCHANGE_CA_FILE` dapat menunjuk PEM yang dipasang ke container melalui volume tambahan. Jangan menambahkan sertifikat halaman blokir sebagai CA bursa. Verifikasi TLS tidak memiliki opsi untuk dimatikan.

Jam mesin harus sinkron. Saat penyiapan ditemukan selisih sekitar 43 detik dan Windows Time berstatus `Disabled`/`NoSync`; layanan diubah ke sinkronisasi NTP otomatis memakai server Cloudflare dan Google. Status awal disimpan di `D:\CrossTickRuntime\time-settings-before.json`. Periksa dengan:

```powershell
w32tm /query /status
w32tm /stripchart /computer:time.cloudflare.com /samples:3 /dataonly
docker compose exec api python -m scripts.check_feeds --timeout 30
```

`latency_ms_by_asset` mempertahankan nilai bertanda agar jam yang tertinggal terlihat. `clock_healthy=false` menggagalkan pemeriksaan feed. Jangan menaikkan batas kesegaran untuk menyembunyikan jam yang salah.

## Arti health check

| Endpoint | Makna |
| --- | --- |
| `/health/live` | API hidup; tidak menjamin pipeline siap. |
| `/health` | Status cache, database, sumber terpilih, Kafka dan rincian seluruh pipeline. |
| `/health/ready` | HTTP 200 hanya untuk mode live dengan sumber nyata, semua topic Kafka, cache dan database aktif, serta tick kedua sumber dan histori setiap aset dalam 30 detik terakhir. HTTP 503 pada kegagalan atau simulasi. |

Readiness memakai cache dua detik dan batas waktu pemeriksaan jaringan. Batas 30 detik memeriksa kelangsungan ingestion saat pasar sepi. Perhitungan selisih tetap memakai batas kesegaran **1 detik**, jarak timestamp di bawah 1 detik, dan pemeriksaan timestamp masa depan. Harga yang basi tidak menghasilkan selisih maupun alert.

Grafik live mulai pada waktu trade pertama diterima. Bagian rentang sebelum startup atau selama feed terputus tetap kosong. Aplikasi tidak mengisi bagian tersebut dengan harga simulasi atau garis interpolasi. Gunakan rentang 5/15/30 menit untuk memeriksa data awal; retensi default tujuh hari.

## Backup dan restore

Saat stack aktif:

```powershell
.\backup.ps1
```

Backup disimpan dalam `.data/backups/<timestamp>` di D. Isinya arsip custom `timescale.dump`, SHA-256, `.env` privat dan konfigurasi threshold tiap koin. Skrip menggunakan `docker compose cp` untuk byte arsip; pengalihan stdout binary PowerShell 5 dapat merusak file sehingga tidak digunakan. Daftar arsip diperiksa dengan `pg_restore --list`; uji restore terpisah tetap diperlukan. Offset Kafka dan cache harga sesaat tidak termasuk arsip ini.

Untuk menguji restore, buat database baru melalui `psql`, aktifkan `CREATE EXTENSION IF NOT EXISTS timescaledb`, jalankan `timescaledb_pre_restore()`, kemudian gunakan `pg_restore -Fc -d <database-terpisah> <arsip>`. Setelah pemuatan jalankan `timescaledb_post_restore()` dan periksa jumlah baris, FK, hypertable serta job retensi. Gunakan versi PostgreSQL/Timescale yang sama. Jangan memakai opsi parallel `-j` atau menimpa database aktif sebagai percobaan. Urutan ini mengikuti [panduan restore TimescaleDB](https://www.tigerdata.com/docs/deploy/self-hosted/backup-and-restore/logical-backup).

Threshold dapat dipulihkan dari `thresholds.json` melalui `PUT /api/settings?symbol=BTC|ETH|SOL` setelah layanan berjalan. Cache harga akan terisi dari trade baru. Untuk backup di luar komputer, salin arsip dan konfigurasi ke penyimpanan privat pilihan operator.

## Upgrade database Fase 1

SQLite demo lama tetap berada pada `.data/demo.sqlite3`. Harganya sintetis sehingga tidak dimasukkan ke histori live. Migrasi SQLite untuk pengujian tetap memiliki mekanisme backup Fase 1 sendiri.

Untuk database TimescaleDB Fase 1 yang benar-benar pernah live:

1. Ambil `backup.ps1` dan uji restore pada database terpisah.
2. Hentikan API dan worker penulis: `docker compose stop api binance coinbase normalizer comparator historian`.
3. Pastikan ruang D cukup untuk dekompresi seluruh chunk yang terdampak. Ukur ukuran tidak terkompresi dari statistik compression pada database; jangan memperkirakan hanya dari ukuran arsip.
4. Jalankan `docker compose run --rm --no-deps setup python -m db.setup --prepare-legacy`.
5. Proses mengambil advisory lock, menonaktifkan job compression pada tabel lama yang perlu DDL, mendekompresi chunk, mematikan compression, menjalankan migrasi transaksi dengan lock timeout, memvalidasi FK, lalu mengaktifkan compression dan retensi kembali.
6. Jalankan `start.ps1` dan verifikasi seluruh aset. Pengulangan setup pada skema Fase 2 tidak mendekompresi tabel atau menghapus baris.

Setup biasa menolak upgrade legacy terkompresi sebelum mengubah baris, dengan instruksi persiapan eksplisit. Jika dekompresi terhenti, data tetap tersimpan; perbaiki kapasitas/layanan dan ulangi persiapan. Jika migrasi gagal, transaksi DDL dibatalkan. Compression yang sudah dinonaktifkan pada tahap persiapan dapat tetap nonaktif sampai setup berhasil dijalankan kembali. Pemulihan ke aplikasi Fase 1 dilakukan bersama restore backup pada volume terpisah, bukan menghapus data koin baru di volume aktif.

### Ringkasan histori untuk grafik dan ekspor

Migrasi 004 menambahkan dua continuous aggregate TimescaleDB untuk menyimpan ringkasan setiap 5 detik. Instalasi baru menjalankannya melalui `db.setup`. Untuk upgrade VM yang sudah berjalan, bangun image baru dan jalankan migrasi sebelum mengganti container API. Gunakan file Compose yang sama dengan instalasi Anda pada kedua perintah.

```bash
docker compose build api
docker compose run --rm --no-deps api python -m db.history_rollups
```

Migrasi mengisi 26 jam histori dalam langkah maksimal 6 jam per ringkasan. Penanda versi dicatat setelah pengisian dan pemasangan jadwal selesai, sehingga perintah dapat diulang bila terhenti. Ringkasan diperbarui tiap menit dan memiliki retensi dua hari. API menggabungkan ringkasan dengan tick terbaru serta data mentah pada awal jendela yang jatuh di tengah bucket. Agregasi yang bukan kelipatan 5 detik tetap membaca data mentah. API versi sebelumnya bisa dijalankan kembali dengan tabel mentah yang sama.

## Verifikasi dan diagnosis

```powershell
docker compose ps
docker compose logs --tail 60 binance coinbase normalizer comparator historian api
docker compose exec api python -m scripts.verify_pipeline
docker compose exec api python -m scripts.check_feeds
```

Verifier menolak data simulasi dan mencocokkan tick Kafka untuk enam pasangan sumber/koin dengan harga serta timestamp di TimescaleDB, kemajuan Redis dan TTL, histori API, ekstensi Timescale, tiga hypertable, versi migrasi, serta keenam job compression/retensi. Output tidak memuat DSN atau password.

| Gejala | Tindakan |
| --- | --- |
| Engine tidak dapat dihubungi | Buka Docker Desktop; selesaikan ketentuan awal; restart Windows hanya jika WSL memintanya. |
| `tls_certificate` pada feed | Periksa DNS, jam dan CA jaringan. Uji resolver terenkripsi khusus aplikasi bila domain diarahkan ulang. |
| Readiness 503, sumber tidak masuk | Periksa log producer dan koneksi kedua bursa; status HTTP API saja tidak membuktikan ingestion. |
| Cache bergerak tetapi grafik tidak bertambah | Periksa historian, koneksi PostgreSQL dan lag group `crypto-historian-v1`. |
| Riwayat awal kosong | Data live belum tersedia pada rentang tersebut; pilih rentang lebih pendek. |
| Password database tidak cocok | Pulihkan `.env` yang sesuai atau ubah password role melalui administrator database; pertahankan volume. |
| Startup menolak legacy compression | Ikuti upgrade offline dan backup di atas. |
| Shutdown menunggu | Gunakan `stop.ps1`; SIGTERM diteruskan, Uvicorn membatasi graceful shutdown delapan detik dan container mendapat grace period 15 detik. Volume tidak dihapus. |

Pengujian otomatis:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
npm run test:e2e
npm run test:live
$env:RUN_TIMESCALE_TESTS='1'
.\.venv\Scripts\python.exe -m pytest tests/integration -q
Remove-Item Env:\RUN_TIMESCALE_TESTS
```

Tes integrasi membutuhkan hak `CREATEDB`, membuat database bernama `crosstick_test_<uuid>`, mengisi fixture Fase 1, mengompresi tiga tabel, memeriksa penolakan upgrade otomatis, menjalankan persiapan/migrasi, membandingkan semua baris dan menguji setup ulang. Hanya database yang dibuat tes tersebut dibersihkan. Tes browser live membutuhkan stack nyata yang sudah berjalan; tes browser reguler tetap memakai server simulasi terpisah.

Database sementara pytest ditempatkan pada `.data/pytest/<uuid>` dan profil browser uji pada `.data/browser-temp`, sehingga pengujian dari folder proyek D tidak mengandalkan direktori TEMP di C. Masing-masing run memiliki database/profil sendiri.

Referensi: [instalasi Docker Windows](https://docs.docker.com/desktop/setup/install/windows-install/), [konfigurasi WSL](https://learn.microsoft.com/en-us/windows/wsl/wsl-config), [endpoint Binance](https://github.com/binance/binance-spot-api-docs/blob/master/web-socket-streams.md), [DNS-over-HTTPS JSON](https://developers.cloudflare.com/1.1.1.1/encryption/dns-over-https/make-api-requests/dns-json/).
