# Verifikasi Fase 2 — 28 November 2026

Perubahan mengembangkan baseline commit `39fcf59` menjadi dukungan BTC/ETH/SOL serta empat halaman dashboard. Spesifikasi lengkap ada pada [PRD Fase 2](PRD_FASE_2_MULTI_COIN_REDESIGN.md).

## Hasil pengujian lokal

| Pemeriksaan | Hasil |
| --- | --- |
| Suite Python | **76 passed**, satu warning deprecation Starlette TestClient/httpx |
| Suite browser | **5 passed** pada Microsoft Edge headless |
| Lockfile | Konsisten; 62 paket terkunci, aplikasi versi 2.0.0 |
| Sintaks Python dan JavaScript | Lulus |
| Shell Streamlit, browser normal 1366×650 | Lulus: dokumen 650 px, iframe 634 px, konten main tidak overflow |
| Migrasi salinan database demo lama | **19.988 tick BTC dipertahankan, hash identik** |

Backend mencakup enam pair, penolakan comparison beda koin, same-timestamp isolation, threshold/cooldown per koin, histori dan CSV per simbol, endpoint BTC kompatibel, invalid asset, migrasi SQLite dan heartbeat aset yang berhenti saat aset lain terus mengirim.

Pada beberapa run Edge di Windows terdapat log asyncio Proactor `WinError 10054` ketika socket lama ditutup saat navigasi/pergantian aset. Assertion UI, koneksi baru dan isolasi data tetap lulus; ini dicatat sebagai noise transport yang perlu diamati pada runtime deployment, bukan bukti pengujian gagal atau alasan menyembunyikan error lain.

Browser mencakup routing aktual, tab historis, dialog threshold/demo, pergerakan harga, alert dan pause/resume, pemilihan ETH/SOL, deep link, refresh, Back/Forward dan navigasi ponsel.

Pengujian rentang waktu mencakup semua opsi 5/15/30 menit dan 1/3/6/12/24 jam, pada Ikhtisar maupun Historis. Pilihan dipertahankan pada URL, pergantian halaman, refresh dan Back/Forward. Agregasi grafik/CSV mengikuti rentang (5, 15, 30, 60 atau 120 detik) dan tidak membuat dropdown melebar keluar layar ponsel. Data tetap live; jeda tanpa data pada histori tetap ditampilkan sebagai gap.

Pengujian jendela biasa memeriksa viewport 1366×650, 1280×650, 1440×900 dan 1024×700 pada zoom 100%. Keempat halaman diperiksa: dokumen dan main tidak overflow, fullscreen tidak aktif, panel pipeline tidak terpotong, dan health link tetap berada dalam viewport. Pada 390×844, scroll vertikal normal diperbolehkan dan tidak ada overflow horizontal dokumen.

## Preservasi data Fase 1

Database demo lama disalin memakai SQLite backup API. Aplikasi Fase 2 dijalankan terhadap **salinan**, bukan file sumber. Seluruh kolom lama tick BTC sebelum titik cutover dibaca ulang dan dibandingkan melalui SHA-256 terhadap representasi row sebelum migrasi.

| Pemeriksaan | Hasil |
| --- | --- |
| Row tick BTC sebelum | 19.988 |
| Row tick BTC lama setelah | 19.988 |
| Hash seluruh field lama | Sama |
| File database sumber | Data tidak diubah |

Bukti mesin: [phase2-data-preservation.json](../artifacts/phase2-data-preservation.json). Migrator juga membuat backup otomatis sebelum mengubah salinan database berisi schema lama. Tes fixture terpisah membuktikan migrasi idempotent dan tiga aset dapat disimpan pada timestamp yang sama.

## Bukti tampilan

- [Ikhtisar pada jendela browser normal](../artifacts/dashboard-desktop.png)
- [Halaman Historis](../artifacts/dashboard-history.png)
- [Historis pada ponsel](../artifacts/dashboard-mobile.png)
- [Shell Streamlit pada jendela browser normal](../artifacts/streamlit-phase2.png)

## Batas verifikasi

Harga dalam tes adalah **simulasi**, bukan kutipan pasar aktual. Pemeriksaan schema SQL, Lua Redis, broker Kafka, retry antar-container, compression, retention, dan SLO produksi tetap memerlukan stack Docker dan jaringan sumber. Migrasi TimescaleDB belum dieksekusi pada database aktual di lingkungan ini.

Script `verify_pipeline` sudah memeriksa seluruh simbol aktif dan kedua sumber Kafka, tetapi belum dijalankan terhadap infrastruktur Fase 2 aktual. `check_feeds` sudah meminta seluruh pasangan aktif; hasil akses jaringan Fase 1 yang gagal tidak dianggap validasi feed Fase 2.

Target produksi, role enforcement untuk deployment bersama, light mode dan cutover blue-green belum boleh dinyatakan selesai hanya berdasarkan tes lokal ini. Lihat gate rilis dan matriks QA pada PRD.
