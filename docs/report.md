# Laporan teknis implementasi capstone

> Laporan baseline Fase 1. Untuk implementasi lanjutan, baca [PRD Fase 2](PRD_FASE_2_MULTI_COIN_REDESIGN.md), [verifikasi Fase 2](testing-phase2.md), serta [implementasi berita dan transaksi](NEWS_DAN_TRANSAKSI.md) dengan [hasil pengujiannya](testing-extensions.md).

**Judul:** Crypto Cross-Source Real-time Price Comparison Dashboard  
**Nama aplikasi:** CrossTick  
**Tanggal implementasi:** 28 November 2026  
**Acuan utama:** PRD versi 1.0, 23 November 2026

## Ringkasan

CrossTick mengimplementasikan pemantauan selisih harga Bitcoin dari Binance dan Coinbase. Data sumber dinormalisasi, diperiksa kesegarannya, dibandingkan, disimpan, dan dikirim ke browser melalui WebSocket. Arsitektur infrastruktur memisahkan producer dan consumer menggunakan Kafka, menggunakan Redis untuk state terbaru serta pub/sub, dan menggunakan TimescaleDB untuk histori.

Tersedia mode demo lokal dengan generator sintetis, penyimpanan memori, dan SQLite. Mode ini memungkinkan pengembangan dan demonstrasi tanpa infrastruktur serta tanpa koneksi bursa. Dashboard selalu membedakan data sintetis dan data aktual.

## Masalah yang diselesaikan

Harga aset yang sama dapat berbeda antar bursa. Menampilkan harga terbaru tanpa timestamp tidak cukup: dua harga yang diterima pada waktu berbeda dapat menghasilkan selisih yang menyesatkan. Sistem ini mengharuskan kedua timestamp berada dalam jendela kesegaran sebelum menghitung selisih dan menerbitkan alert.

Pipeline terpisah diperlukan agar gangguan histori tidak langsung menghentikan pembandingan harga dan distribusi event. Penyimpanan state terbaru dan histori mempunyai pola akses yang berbeda sehingga menggunakan adapter dan database yang berbeda.

## Perubahan cakupan dokumen

Proposal Oktober membahas PostgreSQL, MongoDB, Redis, berita, tiga aset dan transaksi simulasi. PRD November mempersempitnya menjadi perbandingan BTC Binance/Coinbase dengan Redis dan TimescaleDB. Implementasi mengikuti PRD November. Fitur berita, sentimen, multi-aset, dan transaksi tidak dimasukkan.

Layout Streamlit diwujudkan sebagai shell opsional yang menyematkan dashboard FastAPI. Pendekatan ini mempertahankan dukungan Streamlit sambil membuat push WebSocket diterima langsung oleh browser, tanpa membutuhkan rerun halaman untuk setiap tick.

## Rancangan data

Tick memiliki identitas sumber, simbol BTC, harga, kuantitas, timestamp sumber, timestamp ingestion, harga ternormalisasi USD, dan trade ID. Normalizer memetakan `BTCUSDT` dan `BTC-USD` menjadi `BTC`. Harga/kuantitas nol, negatif atau tidak finite ditolak. Timestamp lebih dari 60 detik dari waktu pemrosesan ditolak.

USDT diperlakukan setara USD sesuai asumsi PRD; kurs stablecoin tidak diambil dari sumber terpisah. Dengan demikian, selisih yang ditampilkan adalah perbandingan harga berdasarkan asumsi tersebut, bukan keuntungan transaksi bersih.

Tabel historis terdiri dari:

- `price_ticks`: tick ternormalisasi, unik pada waktu, sumber dan simbol.
- `price_comparisons`: kedua harga, selisih, persentase dan status, unik pada waktu dan ID event.
- `discrepancy_alerts`: waktu, persentase, threshold, pesan dan payload audit.

Tabel produksi berupa hypertable dengan chunk enam jam, compression setelah satu hari dan retensi default tujuh hari. Adapter SQLite memakai indeks dan constraint serupa untuk kebutuhan demo.

## Perhitungan dan kebenaran data

Rumus yang digunakan:

```text
diff     = binance − coinbase
diff_pct = diff / coinbase × 100
```

Perhitungan menggunakan Decimal sebelum dikonversi ke angka JSON. Contoh $100.000,50 dibanding $100.000,00 menghasilkan $0,50 dan 0,0005%. Nilai persentase pada salah satu contoh layout PRD tidak sesuai rumus; implementasi mengacu pada rumus F-05.

Sebuah pasangan hanya berstatus segar apabila:

1. Kedua sumber telah tersedia.
2. Jarak timestamp keduanya kurang dari 1.000 ms.
3. Umur kedua data terhadap clock server kurang dari 1.000 ms.
4. Timestamp tidak terlalu jauh di masa depan untuk jendela perbandingan.

Pasangan basi mempunyai selisih `null`, tidak masuk agregasi grafik selisih segar, dan tidak menghasilkan alert. Harga terakhir tetap dapat diperlihatkan dengan badge basi. Watchdog dan heartbeat memastikan data tetap berubah menjadi basi ketika kedua feed sama-sama berhenti.

Alert diterbitkan jika `abs(diff_pct) > threshold`; pendekatan ini mendeteksi premium pada kedua arah. Default threshold 0,5% dan cooldown 30 detik per simbol. Redis menggunakan claim atomik yang mengizinkan pengulangan ID event yang sama untuk memulihkan side effect yang belum selesai.

## Keandalan pipeline

Kafka producer menggunakan acknowledgement `all` dan idempotence. Consumer memakai group terpisah dan commit manual setelah side effect wajib selesai. Kegagalan sementara mengulang event yang sedang diproses. Jika assignment partition berubah, worker memulai kembali consumer untuk melakukan replay dari offset tersimpan.

Normalizer mengisi marker dedup setelah output Kafka diakui. Historian melakukan insert idempotent sehingga replay tidak menggandakan row. Comparator menerbitkan histori melalui topic tambahan `comparisons.btc`, sehingga tidak memerlukan koneksi TimescaleDB untuk terus membandingkan harga.

Cache menolak event yang lebih lama daripada timestamp terbaru. Reconnect bursa memakai exponential backoff hingga empat detik dengan jitter. Pub/sub dan antrean browser dibatasi untuk menjaga penggunaan memori saat klien lambat.

Jaminan ini tidak setara transaksi exactly-once lintas semua layanan. Event yang belum diterima Kafka masih bergantung pada umur proses dan koneksi sumber. Coinbase `matches` dapat kehilangan pesan; backfill trade dari REST belum diimplementasikan. Karena itu, target tanpa gap dan uptime memerlukan observasi stack aktual.

## Implementasi antarmuka

Dashboard menampilkan kartu dua harga dan selisih, dua grafik historis, alert, aliran data dan tabel tick. Tersedia pengaturan threshold, pergantian rentang waktu dan ekspor CSV. Kartu diperbarui melalui WebSocket; grafik mengambil agregasi setiap lima detik. Tampilan responsif tersedia untuk desktop dan ponsel.

Mode demo memiliki dua skenario interaktif: lonjakan harga Binance 0,8% selama delapan detik dan jeda/resume Coinbase. Skenario menggunakan normalizer dan fungsi perbandingan yang sama, bukan mengganti teks dashboard secara langsung.

## Evaluasi

Pengujian otomatis meliputi domain, adapter penyimpanan, orkestrasi API/WebSocket, commit dan retry Kafka dengan test double, serta interaksi browser. Hasil numerik, screenshot dan keterbatasan lingkungan dicatat di [testing.md](testing.md).

Benchmark lokal mengukur generator → normalisasi → state memori + SQLite. Angka tersebut tidak mencakup jaringan bursa, Kafka, Redis, TimescaleDB atau render browser dan tidak dapat dianggap sebagai hasil benchmark produksi.

Mesin implementasi belum memiliki Docker. Pemeriksaan feed eksternal mendapat timeout saat handshake Binance dan connection reset Coinbase. Oleh sebab itu, integrasi penuh dan pencapaian metrik produksi tetap perlu dibuktikan menggunakan `scripts.verify_pipeline`, pengujian kegagalan container dan pengukuran selama durasi demo.

## Pemetaan kebutuhan

| PRD | Implementasi | Bukti / batas |
| --- | --- | --- |
| F-01/F-02 Ingestion | Producer WebSocket dan generator full pipeline | Bentuk event dinormalisasi dalam unit test; akses feed aktual belum berhasil dari lingkungan ini |
| F-03 Kafka | Init topic, idempotent producer, consumer group, manual commit dan retry | Urutan side effect/commit diuji dengan test double; broker aktual belum dijalankan |
| F-04 Normalisasi | Mapping, validasi, timestamp dan dedup | Unit test dua sumber dan input tidak valid |
| F-05 Pembandingan | Selisih Decimal, pemeriksaan umur dan gap, watchdog | Tes batas 999/1000 ms, data lama, data hilang dan kedua arah selisih |
| F-06 Redis | TTL, Lua guard, cooldown, list alert, pub/sub | Adapter tersedia; runtime Redis belum diverifikasi |
| F-07 TimescaleDB | Schema, sink, agregasi, compression, retention | Adapter tersedia; migrasi SQL belum dieksekusi pada TimescaleDB |
| F-08 Dashboard | Push WebSocket, grafik, alert, status dan CSV | Pengujian browser desktop/mobile dan API |
| F-09 Alert | Threshold dapat diubah, cooldown dan audit | Tes stream alert, cooldown dan audit SQLite |
| F-10 Monitoring | Log JSON, health, Prometheus dan rolling throughput | Endpoint lokal dan perilaku throughput diuji |

## Kesimpulan implementasi

Kode aplikasi, dashboard, pipeline, konfigurasi infrastruktur, pengujian dan dokumentasi telah tersedia. Mode lokal dapat dipakai sebagai demonstrasi yang ditandai secara eksplisit. Validasi infrastruktur dan sumber aktual merupakan langkah penerimaan berikutnya pada komputer dengan Docker dan akses feed yang sesuai.
