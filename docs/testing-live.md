# Verifikasi live — 28 November 2026

CrossTick dijalankan dengan **APP_MODE=live**, **DATA_SOURCE=exchange**, Kafka, Redis dan TimescaleDB yang nyata pada komputer Windows pengguna. Seluruh koneksi feed memvalidasi TLS. Hasil terstruktur tersedia di [verification-live.json](verification-live.json); panduan startup dan pemulihan ada di [live-operations.md](live-operations.md).

## Pengujian yang lulus

| Pemeriksaan | Hasil |
| --- | --- |
| Python: domain, API, storage, Kafka, multi-koin, readiness, disconnect cepat | 91 lulus; satu tes infrastruktur dilewati pada run default karena membutuhkan opt-in |
| Integrasi TimescaleDB Fase 1 terkompresi → Fase 2 | Satu lulus pada database terpisah; semua baris tiga tabel utuh, koin baru diterima, setup ulang berhasil |
| Browser regresi pada server uji terpisah | Lima lulus, termasuk desktop tanpa F11, mobile, multi-koin, navigasi dan rentang grafik |
| Browser terhadap stack live | Tiga lulus; keenam pasangan sumber/koin mempunyai harga dan histori, ekspor menandai `simulated=False` |
| Jalur event nyata | Kafka → timestamp/harga yang sama pada TimescaleDB, cache Redis yang bergerak, TTL dan histori API: seluruh BTC/ETH/SOL lulus |
| Struktur TimescaleDB | Ekstensi aktif, tiga hypertable, migrasi versi 2, serta enam job retention/compression terverifikasi |
| Alert live | Alert diterima melalui WebSocket lalu ditemukan pada audit historis; threshold awal dipulihkan |
| Gangguan satu sumber | Producer Coinbase dihentikan; perbandingan menjadi basi, `diff=null`, alert baru tidak diterbitkan dari pasangan basi; feed pulih setelah start |
| Penghentian seluruh stack dengan WebSocket aktif | 8,75 detik; koneksi ditutup dengan kode 1012; volume dipertahankan |
| Startup ulang dengan build, setup dan verifikasi | 56,53 detik pada pengukuran ini; tick sebelum restart masih utuh |
| Restore backup ke database terpisah | 47.845 tick, 47.842 perbandingan dan satu alert berhasil dipulihkan; checkpoint harga dan migrasi versi 2 cocok |
| Pemeriksaan statis | Tidak ada error undefined/unused name pada modul yang diperiksa; seluruh skrip PowerShell lolos parsing |

Seluruh **100 pengujian otomatis** pada empat kelompok pertama lulus saat masing-masing dijalankan. Pemeriksaan alur, gangguan, restart dan restore pada baris berikutnya merupakan pemeriksaan tambahan pada layanan nyata. Pengukuran waktu adalah hasil satu komputer dan kondisi jaringan saat pengujian, bukan jaminan waktu setiap startup atau SLA jangka panjang.

## Temuan dan perbaikan

- Endpoint Binance port 9443 gagal tersambung pada jaringan awal. Endpoint market data resmi `data-stream.binance.vision` berhasil mengirim trade seluruh aset.
- Resolver jaringan XL mengarahkan domain Coinbase ke halaman blokir. Resolver HTTPS khusus proses aplikasi berhasil memperoleh alamat bursa yang valid; URL/SNI dan validasi sertifikat tetap dipertahankan. DNS Windows tidak diubah.
- Jam Windows tertinggal sekitar 43 detik dengan Windows Time `Disabled`/`NoSync`. Sinkronisasi NTP diaktifkan dan offset yang diperiksa sesudahnya sekitar 6 ms. Batas kesegaran bisnis tetap satu detik.
- Migrasi awal mencoba DDL tanpa perubahan pada hypertable yang sudah terkompresi, sehingga ditolak TimescaleDB. DDL sekarang memeriksa kebutuhan perubahan, policy diterapkan setelah migrasi, dan upgrade data legacy terkompresi memerlukan persiapan offline eksplisit. Jalur tersebut diuji pada database sementara.
- PowerShell 5 dapat menganggap progress Docker pada stderr sebagai error yang menghentikan skrip. Launcher sekarang menentukan hasil dari exit code perintah.
- Uji penutupan WebSocket cepat menemukan race cancellation saat teardown. Handler membersihkan task dan subscription serta menerima cancellation koneksi sebagai penutupan normal; tes churn 15 koneksi ditambahkan.

## Data dan efek pengujian

Data SQLite demo lama tetap terpisah dan tidak diimpor ke histori live. Tidak ada named volume pengguna yang dihapus. Database sementara untuk migrasi dan restore dibersihkan setelah pengujian.

Pengujian alert memakai harga nyata dengan threshold BTC sementara `0.000001%`, kemudian mengembalikan threshold ke nilai awal `0.5%`. Satu alert pengujian yang sah tetap ada pada audit. Tampilan threshold kecil memakai notasi ilmiah agar tidak dibulatkan menjadi nol.

Docker, virtual disk, image, database, swap dan backup proyek ditempatkan di D. Komponen sistem WSL/Windows dan metadata profil tetap dapat memakai C; pemeriksaan sesudah instalasi menunjukkan sekitar 5,9 GB ruang C tersedia. Backup memuat `.env` privat dan tetap berada di `.data`, yang dikecualikan dari Git.

Pengujian browser menggunakan Edge otomatis karena koneksi browser bawaan tidak berhasil di lingkungan agen. Tes reguler menampilkan satu pesan Windows Proactor `ConnectionResetError` saat perpindahan koneksi; assertions browser tetap lulus. Runtime live berada dalam container Linux. Run Python juga menampilkan peringatan deprecation Starlette/httpx; seluruh assertions lulus.

## Tampilan live

![Dashboard CrossTick dengan data bursa nyata dan jendela biasa tanpa F11](../artifacts/live-dashboard.png)

Gambar merupakan snapshot saat verifikasi, bukan feed harga langsung. Dashboard berjalan pada `http://127.0.0.1:8000` dan pemeriksaan kesiapan pada `/health/ready`.
