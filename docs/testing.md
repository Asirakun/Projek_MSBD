# Hasil verifikasi — 28 November 2026

> Bukti baseline Fase 1. Untuk aplikasi terkini, lihat [verifikasi Fase 2](testing-phase2.md). Screenshot baseline ditautkan ke commit immutable; screenshot pada folder artifacts mengikuti versi aplikasi terbaru.

## Lingkungan

- Windows, Python 3.12.15, Node.js 22.21.0.
- Dependensi dikunci dalam `uv.lock`, `requirements.txt`, dan `package-lock.json`.
- Mode yang diuji end-to-end: **demo lokal dengan data sintetis**.
- Browser: Microsoft Edge headless, viewport desktop 1440 × 1000 dan ponsel 390 × 844.

## Hasil otomatis

| Pemeriksaan | Hasil |
| --- | --- |
| `python -m pytest -q` | **59 passed**; satu warning deprecation dari Starlette TestClient/httpx |
| `npm run test:e2e` | **2 passed** |
| Kompilasi modul Python | Lulus |
| Pemeriksaan sintaks JavaScript | Lulus |
| Parsing YAML Compose | Lulus; 11 service, 3 named volume |
| Smoke test shell Streamlit | HTTP 200; iframe dashboard tampil dengan label MODE DEMO dan sumber berstatus Segar |
| Dependency lock dan tautan dokumentasi lokal | Lulus |

Tes backend memeriksa normalisasi dua format sumber, harga dan kuantitas invalid, NaN/infinity, timestamp tidak wajar, batas kesegaran 999/1000 ms, data hilang, data masa depan, rumus dan kedua arah threshold. Adapter SQLite diuji untuk idempotency, agregasi, retensi dan pembukaan kembali database. Tes state mencakup urutan timestamp, cooldown, antrean pub/sub terbatas dan throughput yang kembali nol saat aliran berhenti.

Tes consumer Kafka menggunakan **test double**, bukan broker aktual. Tes memastikan record yang gagal diproses dicoba kembali sebelum offset di-commit, event JSON rusak diterbitkan ke dead-letter topic, dan assignment yang dicabut menyebabkan restart untuk replay.

Tes API/WebSocket memeriksa stream snapshot, pause kedua sumber, perubahan status menjadi basi walaupun tidak ada tick baru, resume, stream alert, audit, konfigurasi, ekspor, health, metrik dan penolakan perubahan dari origin asing.

Tes browser memeriksa label mode simulasi, harga segar, histori terisi, kontrol rentang waktu, dialog pengaturan, penyimpanan threshold, skenario alert, jeda/resume sumber, CSV, navigasi ponsel dan tidak adanya overflow horizontal halaman atau error JavaScript.

Screenshot hasil pengujian:

- [Desktop Fase 1](https://github.com/Asirakun/Projek_MSBD/blob/39fcf59853f450af4b7b8924a3c682f477f35916/artifacts/dashboard-desktop.png)
- [Ponsel Fase 1](https://github.com/Asirakun/Projek_MSBD/blob/39fcf59853f450af4b7b8924a3c682f477f35916/artifacts/dashboard-mobile.png)

## Benchmark lokal

Perintah: `python -m scripts.benchmark_local`. Satu run pada lingkungan implementasi menghasilkan:

| Metrik | Hasil |
| --- | --- |
| Event diproses | 300 |
| Throughput | 488,1 event/detik |
| Latensi pemrosesan P95 | 6 ms |
| Bucket histori satu jam | 719 |
| Median query histori, 10 iterasi | 3,36 ms |
| Query histori terlama | 4,03 ms |

Hasil mentah: [benchmark-local.json](../artifacts/benchmark-local.json).

Pengukuran mencakup normalisasi, state memori, SQLite dan pembuatan snapshot dalam satu proses, menggunakan data sintetis. Pengukuran **tidak mencakup** koneksi bursa, Kafka, Redis, TimescaleDB atau tampilan browser. Nilai dapat berubah antar run. Batas jendela bergeser selama pengujian sehingga jumlah bucket dapat sedikit kurang dari 720.

## Yang belum diverifikasi pada infrastruktur aktual

Docker Engine/CLI tidak tersedia saat implementasi. Karena itu `docker compose up`, migrasi TimescaleDB, Lua Redis, commit/replay dengan broker aktual, compression dan retention job belum dieksekusi di lingkungan ini. YAML yang dapat diparse bukan bukti bahwa container berhasil hidup.

Pemeriksaan `scripts.check_feeds` dari lingkungan ini menghasilkan:

| Sumber | Hasil |
| --- | --- |
| Binance | Timeout saat opening handshake |
| Coinbase | Connection reset |

Kegagalan tersebut membatasi verifikasi jaringan aktual; pengujian parser menggunakan contoh skema dan event sintetis. Aplikasi tidak beralih diam-diam dari data aktual ke data sintetis.

Target latency tick → Redis di bawah 500 ms, tick → browser di bawah satu detik, throughput produksi lebih dari 100 event/detik, uptime >95%, serta gap historis belum dibuktikan. Jalankan pemeriksaan di bawah sebelum menyatakan target penerimaan tersebut tercapai.

## Penerimaan stack aktual

1. Jalankan Compose dengan `DATA_SOURCE=simulated` untuk memisahkan masalah infrastruktur dari masalah jaringan sumber.
2. Tunggu kedua producer menghasilkan event, lalu jalankan `python -m scripts.verify_pipeline`.
3. Pastikan key Redis tersedia, topic normalisasi menerima event, dan kedua hypertable menerima row.
4. Ulangi dengan `DATA_SOURCE=exchange`; verifikasi label **DATA BURSA** dan clock sumber.
5. Hentikan Coinbase, amati status basi dan hilangnya angka selisih, lalu hidupkan kembali.
6. Restart historian dan broker; periksa replay, ID event dan jumlah row, serta tidak ada duplikasi.
7. Untuk load sintetis, atur `DEMO_INTERVAL_SECONDS=0.01` (sekitar 200 input event/detik dari dua producer), jalankan selama durasi terukur dan amati histogram comparator serta antrean consumer.
8. Jalankan query gap dan agregasi berikut pada TimescaleDB.

```sql
-- Gap >5 detik per sumber; gap tidak boleh ditafsirkan tanpa konteks aktivitas pasar.
WITH ordered AS (
  SELECT source, time,
         time - LAG(time) OVER (PARTITION BY source ORDER BY time) AS gap
  FROM price_ticks
  WHERE time > NOW() - INTERVAL '1 hour'
)
SELECT source, time, gap FROM ordered
WHERE gap > INTERVAL '5 seconds'
ORDER BY time;

-- Profil query agregasi satu jam.
EXPLAIN (ANALYZE, BUFFERS)
SELECT time_bucket(INTERVAL '1 minute', time) AS minute,
       AVG(diff_pct), MAX(ABS(diff_pct))
FROM price_comparisons
WHERE time > NOW() - INTERVAL '1 hour' AND status = 'fresh'
GROUP BY minute ORDER BY minute;

-- Verifikasi job kebijakan.
SELECT application_name, schedule_interval, config
FROM timescaledb_information.jobs;
```

Catat durasi observasi, jumlah event, persentil latency, gap, uptime, kondisi jaringan dan spesifikasi mesin dalam laporan penerimaan. Jangan mengganti hasil infrastruktur dengan angka benchmark demo.
