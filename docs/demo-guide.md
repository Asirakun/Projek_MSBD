# Panduan demonstrasi

## Demo lokal sekitar lima menit

1. Jalankan `start-demo.ps1`, lalu buka `http://localhost:8000`.
2. Tunjukkan label **MODE DEMO**. Jelaskan bahwa ini data sintetis dan jalur cadangan tanpa Docker.
3. Amati kedua kartu harga, usia tick, dan angka selisih yang berubah tanpa reload.
4. Ganti rentang grafik dari satu jam ke lima menit. Arahkan pointer ke grafik untuk membaca titik histori.
5. Buka **Pengaturan alert**. Gunakan ambang 0,5% untuk pengujian lonjakan atau 0,01% untuk menunjukkan kepekaan threshold.
6. Buka **Kontrol demo**, lalu klik **Uji selisih +0,8%**. Lonjakan berlangsung delapan detik. Jika alert sebelumnya masih dalam cooldown 30 detik, tunggu hingga cooldown selesai sebelum mengulangi.
7. Klik **Jeda Coinbase**. Setelah sekitar satu detik, badge Coinbase menjadi basi, selisih disembunyikan, dan alert baru tidak dibuat dari pasangan basi.
8. Klik **Lanjutkan Coinbase**. Perbandingan pulih otomatis setelah pasangan harga segar tersedia.
9. Unduh **Ekspor data**. CSV menyertakan flag `simulated` dan agregasi lima detik.
10. Buka `/docs`, `/health`, dan `/metrics` untuk memperlihatkan kontrak API dan monitoring.

Audit alert di SQLite tetap ada setelah restart. Tampilan empty state tanpa alert adalah kondisi normal; tidak ada alert buatan yang disisipkan ke panel.

## Demo arsitektur lengkap

1. Pastikan Docker Desktop berjalan.
2. Salin `.env.example` menjadi `.env`, lalu gunakan `DATA_SOURCE=simulated` jika internet ke bursa tidak tersedia.
3. Jalankan `docker compose up --build -d` dan tunggu setup selesai.
4. Buka dashboard. Label **SIMULASI PIPELINE** berarti generator tetap melewati Kafka, Redis dan TimescaleDB.
5. Jalankan `python -m scripts.verify_pipeline` dari environment proyek.
6. Perlihatkan topic dengan:

```powershell
docker compose exec kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:29092 --list
docker compose exec redis redis-cli HGETALL comparison:BTC:latest
docker compose exec timescaledb psql -U crypto -d crypto -c "SELECT time,source,price FROM price_ticks ORDER BY time DESC LIMIT 5;"
```

7. Uji kegagalan satu sumber:

```powershell
docker compose stop coinbase
docker compose start coinbase
```

8. Uji pemulihan consumer dengan `docker compose restart historian`; bandingkan jumlah row dan log commit/retry. Jangan mengklaim tidak ada gap sebelum memeriksa query historis.
9. Untuk feed nyata, ubah `DATA_SOURCE=exchange`, jalankan kembali `docker compose up -d`, dan pastikan label menjadi **DATA BURSA**.

## Troubleshooting

| Gejala | Pemeriksaan |
| --- | --- |
| Port 8000 dipakai | Tutup server demo sebelum menjalankan Docker atau pakai port demo lain |
| Harga menunggu di mode live | Periksa log producer, akses WebSocket, jam komputer, dan hostname Kafka |
| Harga sering basi | Periksa latensi feed, perbedaan waktu sumber, dan `STALE_THRESHOLD_MS` |
| Grafik kosong saat pipeline baru hidup | Tunggu tick tersimpan; histori tidak direkayasa pada mode live |
| Alert tidak muncul | Pastikan `abs(diff_pct) > threshold`, data segar dan cooldown selesai |
| Data stop setelah database error | Periksa log historian/comparator; offset tidak di-commit sebelum side effect diakui |
| Shell Streamlit kosong | API harus berjalan; `DASHBOARD_URL` harus dapat diakses browser |
| `python` membuka Microsoft Store | Gunakan `uv` atau `.venv\Scripts\python.exe` |
| Browser tes tidak ditemukan | Gunakan Edge yang terpasang atau instal Chromium Playwright sesuai README |

Docker belum tersedia pada mesin pengembangan saat implementasi awal. Pemeriksaan WebSocket publik dari lingkungan tersebut mendapat timeout/reset. Gunakan script verifikasi pada komputer yang memiliki akses jaringan dan Docker; hasil demo lokal tidak menggantikan pemeriksaan tersebut.
