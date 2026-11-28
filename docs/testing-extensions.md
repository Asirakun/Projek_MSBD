# Verifikasi MongoDB, berita dan transaksi simulasi

> Catatan historis sebelum CoinDesk RSS menjadi sumber bawaan. Ikuti [panduan berita saat ini](NEWS_DAN_TRANSAKSI.md) untuk konfigurasi dan pemeriksaan sumber aktif.

Tanggal pemeriksaan: **28 November 2026, WIB**. Dokumen ini melengkapi laporan baseline [pipeline live](testing-live.md), yang tetap menjadi catatan pengujian sebelum modul baru ditambahkan.

## Hasil dan batas verifikasi

MongoDB dan ledger transaksi virtual telah berjalan pada stack lokal. Harga referensi tetap berasal dari Binance/Coinbase; permintaan transaksi manual dan generator dipublikasikan ke Kafka lalu diselesaikan secara atomik di PostgreSQL. Tidak ada eksekusi order ke bursa atau dana nyata.

**CryptoPanic belum diaktifkan karena API key pengguna belum tersedia.** Worker berjalan dengan status `needs_configuration`, tanpa memanggil provider. Koleksi utama `news` dan `event_logs` masih kosong. Integrasi format API, penyimpanan dan UI sudah diuji dengan fixture terpisah; hal tersebut tidak dihitung sebagai keberhasilan pengambilan berita aktual.

Langkah pengguna tersedia pada [panduan aktivasi](NEWS_DAN_TRANSAKSI.md#aktivasi-cryptopanic--langkah-pengguna). Setelah token disimpan pada `.env`, jalankan `configure-news.ps1`, kemudian `check-modules.ps1 -RequireNews`. Syarat akhir berita aktual adalah respons provider yang berhasil, worker hidup, MongoDB sehat dan dokumen nyata telah tersimpan.

| Pemeriksaan otomatis | Hasil |
| --- | --- |
| Python, termasuk regresi Fase 1/Fase 2 | 121 lulus; 3 tes infrastruktur dilewati pada run standar |
| Integrasi TimescaleDB/PostgreSQL dan MongoDB aktual | 3 lulus pada database tes terpisah |
| Browser regresi dan halaman baru | 9 skenario berbeda lulus: 5 regresi, 4 modul baru |
| Browser pada stack live | 4 lulus |
| Jumlah skenario berbeda | **137 lulus**; tes integrasi yang dilewati dijalankan terpisah |
| Pemeriksaan statis | Ruff F/E9, sintaks JavaScript dan parse skrip PowerShell lulus |

Run browser awal mencakup 8 skenario; sesudah perbaikan pemulihan order, keempat skenario halaman baru dijalankan kembali, termasuk satu skenario tambahan. Tes Python terakhir mencakup perubahan health check dan respons provider dengan format tak terduga. Uji transaksi live dijalankan ulang pada build akhir; percobaan pertama ditolak karena quote melewati satu detik. Tes kini menunggu quote baru dan hanya mencoba kembali penolakan kesegaran yang belum membuat order. Batas kesegaran server dipertahankan. Run akhir berhasil. Peringatan deprecation Starlette/httpx masih muncul, tanpa kegagalan tes Python.

## Perilaku yang diperiksa

- Migrasi aditif sampai versi 3 mempertahankan baris historis pada hypertable Fase 1, termasuk tabel terkompresi. Setup berulang tidak menghapus saldo atau riwayat.
- Buy/sell menggunakan Decimal delapan angka desimal, biaya rata-rata tertimbang, penutupan penuh posisi dan P/L terealisasi.
- Pembelian bersamaan tidak membuat saldo negatif. Pemrosesan ulang request tidak menggandakan debit atau trade. Kesalahan database setelah pembaruan saldo membatalkan seluruh transaksi.
- Outbox tidak menandai publikasi berhasil sebelum acknowledgement Kafka. Request yang masih queued dapat diterbitkan ulang setelah 30 detik dengan ID yang sama.
- Order baru menolak harga basi serta harga yang disediakan klien. Valuasi indikatif maksimal 30 detik tidak melonggarkan kesegaran quote untuk order.
- UI mempertahankan request ID, pengguna, koin, sisi dan jumlah ketika order tertunda dimuat ulang. Input tetap dikunci sampai permintaan selesai atau ditolak.
- Parser berita memeriksa payload API v2, timestamp, instrumen, URL dan teks. HTTP 401/403/429, token kosong, kuota habis dan bentuk JSON tidak sesuai menghasilkan state/jeda yang terukur.
- Upsert berita dan audit offset bersifat idempoten pada MongoDB aktual; indeks teks, filter koin, sentimen dan metadata tiga koin diperiksa di database terpisah.
- Headline eksternal ditampilkan sebagai teks. Tautan artikel memakai `noopener noreferrer`. Token tidak dikirim ke browser dan parameter autentikasi disamarkan pada log.
- Status seluruh modul menolak berita lama, heartbeat hilang atau pipeline harga yang belum siap.
- Navigasi dalam satu tab, browser back, filter koin serta desktop tanpa fullscreen diperiksa. Pada viewport 1366 × 650, tombol submit berada di dalam panel; pada lebar 390 px tidak ada overflow horizontal.

## Gangguan dan pemulihan

MongoDB dihentikan sementara, lalu dijalankan kembali. Selama gangguan, endpoint berita mengembalikan **503**, endpoint harga dan statistik transaksi tetap berhasil, serta `/health/modules` berstatus `degraded`. MongoDB pulih dan endpoint berita kembali tersedia tanpa restart API.

`backup.ps1` menghasilkan dump PostgreSQL, arsip MongoDB gzip, checksum SHA-256, threshold dan konfigurasi privat di `.data/backups` pada D. Pemulihan diuji ke database bernama acak dengan awalan `crosstick_restore_`, kemudian hanya database tes tersebut yang dihapus.

| Data dalam snapshot backup yang dipulihkan | Hasil |
| --- | --- |
| `price_ticks` | 88.698 baris |
| `price_comparisons` | 88.698 baris |
| `discrepancy_alerts` | 1 baris |
| `users` | 3 profil virtual |
| `trade_requests` / `trades` | 242 / 242 baris |
| `portfolios` | 9 posisi |
| Versi migrasi | 3 |
| Rekonsiliasi saldo terhadap audit trade | Cocok |
| Rekonsiliasi kuantitas posisi terhadap audit trade | Cocok |
| Relasi request terhadap trade berhasil | Cocok |
| MongoDB `coins` | 3 dokumen |
| MongoDB `news` / `event_logs` | 0 / 0, sesuai snapshot tanpa API key |
| Indeks MongoDB `news` | 6, termasuk primary, teks dan TTL |

Ini adalah jumlah baris pada saat backup, bukan jumlah yang harus tetap sama saat generator dan feed berjalan. Backup privat beserta `.env` tidak dimasukkan ke GitHub.

## Bukti dan cara mengulang

Hasil verifikasi yang telah disaring tersedia pada [verification-extensions.json](verification-extensions.json). Tampilan aktual:

- [Transaksi simulasi](../artifacts/extension-simulation.png)
- [Berita menunggu token](../artifacts/extension-news.png)

```powershell
.\.venv\Scripts\python.exe -m pytest -q
$env:RUN_TIMESCALE_TESTS='1'
.\.venv\Scripts\python.exe -m pytest tests/integration -q
Remove-Item Env:\RUN_TIMESCALE_TESTS
npm run test:e2e
npm run test:live
.\check-modules.ps1
.\check-modules.ps1 -RequireNews
.\backup.ps1
```

Tes integrasi memerlukan PostgreSQL/TimescaleDB dan MongoDB yang sudah aktif. Opsi `-RequireNews` sengaja gagal jika berita aktual belum dapat dibuktikan. Jangan menjalankan restore ke database aktif sebagai pengujian.

Pengujian ini belum membuktikan operasi 24 jam, target beban proposal 1.000 event/detik, seluruh target latensi proposal, atau ketersediaan layanan cloud. Menambahkan tiga modul tidak menjadi bukti bahwa seluruh persyaratan nonfungsional proposal telah terpenuhi.
