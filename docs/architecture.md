# Arsitektur dan keputusan implementasi

> Dokumen ini menjelaskan baseline Fase 1. Perubahan multi-koin, routing, migrasi dan rollout Fase 2 dijelaskan di [PRD Fase 2](PRD_FASE_2_MULTI_COIN_REDESIGN.md). Penambahan MongoDB, berita dan transaksi dijelaskan pada [arsitektur modul pelengkap](NEWS_DAN_TRANSAKSI.md) serta [hasil verifikasinya](testing-extensions.md).

## Acuan

Implementasi menggunakan PRD *Crypto Cross-Source Real-time Price Comparison Dashboard*, 23 November 2026. Proposal 16 Oktober 2026 menjelaskan cakupan sebelumnya. MongoDB, berita, simulasi transaksi pengguna, ETH dan SOL tidak diaktifkan karena berada di luar PRD yang lebih baru.

## Pipeline dengan infrastruktur

```mermaid
flowchart TD
  B[Binance BTC/USDT WebSocket] --> BP[Binance producer]
  C[Coinbase BTC/USD WebSocket] --> CP[Coinbase producer]
  BP --> KB[Kafka prices.binance]
  CP --> KC[Kafka prices.coinbase]
  KB --> N[Normalizer]
  KC --> N
  N --> KN[Kafka prices.normalized]
  KN --> COMP[Comparator]
  KN --> H[Historian]
  COMP <--> R[(Redis latest + threshold + cooldown)]
  COMP --> KCOMP[Kafka comparisons.btc]
  COMP --> KA[Kafka alerts.discrepancy]
  KCOMP --> H
  KA --> H
  H --> TS[(TimescaleDB)]
  COMP --> PUB[Redis pub/sub]
  PUB --> API[FastAPI WebSocket]
  R --> API
  TS --> API
  API --> UI[Dashboard browser]
  UI --> ST[Shell Streamlit opsional]
```

`DATA_SOURCE=simulated` mengganti feed eksternal dengan generator, dengan tetap menggunakan jalur Kafka dan database yang sama. Mode ini tidak membuat data historis sebelum pipeline berjalan.

## Demo tanpa infrastruktur

```mermaid
flowchart LR
  GEN[Generator sintetis] --> N[Normalizer yang sama]
  N --> COMP[Comparator yang sama]
  COMP --> MEM[(State memori)]
  COMP --> SQL[(Histori SQLite)]
  MEM --> API[FastAPI + WebSocket]
  SQL --> API
  API --> UI[Dashboard berlabel MODE DEMO]
```

Demo lokal adalah jalur pengembangan dan presentasi cadangan. Hasilnya tidak membuktikan integrasi Kafka/Redis/TimescaleDB. State terakhir di memori hilang saat restart; riwayat dan audit SQLite tetap ada. Riwayat simulasi satu jam hanya dibuat pada database kosong.

## Kontrak event dan topic

| Topic | Producer | Consumer group | Retensi |
| --- | --- | --- | --- |
| `prices.binance` | Binance producer | `crypto-normalizer-v1` | 1 jam |
| `prices.coinbase` | Coinbase producer | `crypto-normalizer-v1` | 1 jam |
| `prices.normalized` | Normalizer | `crypto-comparator-v1`, `crypto-historian-v1` | 1 jam |
| `comparisons.btc` | Comparator | `crypto-historian-v1` | 1 jam |
| `alerts.discrepancy` | Comparator | `crypto-historian-v1` | 1 jam |
| `prices.invalid` | Consumers | Audit manual | 1 jam |

Satu partition per topic mempertahankan urutan untuk satu aset BTC. Key event adalah `BTC`. `comparisons.btc` ditambahkan agar comparator tidak menunggu database historis dan historian dapat mengulang penulisan. `prices.invalid` menampung event tidak valid agar tidak memblokir seluruh partition.

Tick normalisasi berisi `symbol=BTC`, `source`, `price`, `quantity`, `source_timestamp` (epoch ms), `ingested_at` (ISO UTC), `normalized_price_usd`, dan `trade_id`. Harga dan kuantitas wajib finite serta positif. Timestamp sumber tidak boleh lebih dari 60 detik dari waktu pemrosesan.

Dedup normalizer menggunakan `(source, source_timestamp)` sesuai PRD, disimpan dalam Redis selama 120 detik. Dua transaksi asli dalam milidetik yang sama dapat disatukan; kuantitas teragregasi bukan volume resmi seluruh transaksi bursa. Trade ID tetap disimpan untuk penelusuran.

## Penempatan data

| Data | Penyimpanan | Alasan |
| --- | --- | --- |
| Harga terbaru, timestamp dan snapshot tick | Redis `price:{source}:BTC`, `:ts`, `:event`, TTL 60 detik | Baca cepat dan guard atomik urutan waktu |
| Perbandingan terbaru | Redis hash `comparison:BTC:latest`, TTL 60 detik | Akses state terakhir |
| Pengaturan ambang | Redis `settings:threshold` | Konsisten antara API dan comparator |
| Cooldown alert | Redis `alerts:BTC:cooldown` | Claim atomik, aman terhadap retry event yang sama |
| Sepuluh alert terbaru | Redis `alerts:BTC:recent`, TTL 1 jam | Render panel tanpa query audit |
| Push harga / alert | `channel:prices`, `channel:alerts` | Fan-out WebSocket |
| Tick, perbandingan, audit alert | Hypertable TimescaleDB | SQL, agregasi waktu, compression dan retention |

Hypertable menggunakan chunk 6 jam. Data lebih dari satu hari dikompresi; retensi default tujuh hari, dapat diubah melalui `RETENTION_DAYS` dan menjalankan setup. Primary key mencakup waktu dan identitas event untuk menolak insert ulang hasil replay.

## Reliability

1. Producer menunggu broker acknowledgement dengan idempotent Kafka producer. Jika Kafka tidak tersedia, event saat ini tetap ditahan di memori dan dicoba ulang; buffer socket dibatasi untuk backpressure.
2. Normalizer menulis marker dedup **setelah** output Kafka diakui.
3. Consumer menonaktifkan auto commit. Offset partition tertentu baru di-commit setelah seluruh side effect wajib diakui.
4. Kegagalan sementara mencoba ulang record yang sama, bukan melanjutkan record berikutnya.
5. Historian memakai insert idempotent. Comparator memakai identitas dan waktu event stabil untuk penyimpanan hasil.
6. Event yang datang terlambat tidak memundurkan cache harga terbaru.
7. Watchdog comparator dan heartbeat API menandai data basi walaupun tidak ada tick baru.
8. Producer menggunakan reconnect dengan backoff 0,5–4 detik ditambah jitter hingga 0,2 detik. Durasi handshake dan kondisi jaringan dapat membuat pemulihan total lebih lama.

Semantik pipeline adalah **at-least-once dengan sink idempotent**, bukan transaksi exactly-once lintas Kafka dan Redis. Pub/sub tidak merupakan log tahan lama; klien yang tersambung kembali mendapatkan snapshot dan dapat membaca audit alert melalui API. Event pada socket bursa yang belum masuk Kafka dapat hilang saat koneksi atau proses terputus; feed Coinbase `matches` sendiri juga tidak menjamin setiap pesan diterima.

## Kesegaran dan alert

Jendela 1.000 ms memeriksa jarak antar timestamp sekaligus umur kedua harga terhadap waktu sekarang. Kedua data lama dengan timestamp yang berdekatan tetap ditolak. Pemeriksaan memakai clock server; sinkronisasi waktu host diperlukan.

Alert memakai nilai absolut selisih sehingga premium positif maupun negatif terdeteksi. Perhitungan nominal dan persentase memakai `Decimal` sebelum diserialisasi sebagai angka JSON. Threshold bersifat strict `>`; nilai tepat 0,5% tidak memicu alert default.

## Antarmuka

HTML/CSS/JavaScript disajikan dari FastAPI tanpa CDN. Grafik Canvas menggunakan hasil agregasi SQL dan memiliki tooltip. Grafik tidak menyambung gap lebih dari 15 detik. Kartu harga didorong WebSocket; histori dibaca setiap 5 detik, health setiap 10 detik. Semua waktu tampilan memakai Asia/Jakarta; data tersimpan dalam UTC.

Streamlit menyematkan halaman tersebut dalam iframe agar push WebSocket tetap langsung ke browser. Ini merupakan penyesuaian dari layout Streamlit murni untuk memenuhi kebutuhan update tanpa refresh halaman.

## Observabilitas

`/health` menguji state, histori dan usia event kedua sumber. Ini bukan pemeriksaan metadata broker Kafka secara langsung; feed segar merupakan bukti aktivitas aliran, bukan health seluruh partition.

`/metrics` pada API mengekspos proses API. Worker Docker masing-masing mengekspose endpoint internal port 9100 dengan counter tick/error/rejection, gauge koneksi sumber, dan histogram latency. Scraper dapat menggunakan `normalizer:9100`, `comparator:9100`, dan seterusnya pada jaringan Compose. Kartu dashboard membaca metrik pipeline dari Redis, bukan menggabungkan registry Prometheus lintas proses.

## Referensi implementasi

- [Binance Spot WebSocket Streams](https://github.com/binance/binance-spot-api-docs/blob/master/web-socket-streams.md)
- [Coinbase Exchange WebSocket Channels](https://docs.cdp.coinbase.com/exchange/websocket-feed/channels)
- [aiokafka consumer dan manual commit](https://aiokafka.readthedocs.io/en/stable/consumer.html)
- [Redis Pub/Sub](https://redis.io/docs/latest/develop/pubsub/)
- [TimescaleDB](https://docs.timescale.com/)
- [FastAPI WebSocket](https://fastapi.tiangolo.com/advanced/websockets/)
