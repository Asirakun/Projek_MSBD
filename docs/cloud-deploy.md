# CrossTick di Oracle Cloud Always Free

Jalankan Docker Compose di VM Linux agar worker dan database tetap berjalan saat komputer pribadi mati. Gunakan **VM.Standard.A1.Flex**, **2 OCPU**, dan **12 GB RAM** dalam kuota Always Free di *home region* akun. Kapasitas ARM mengikuti ketersediaan wilayah. Oracle dapat mengambil kembali VM gratis yang memenuhi kriteria idle. [Kuota dan kebijakan Oracle](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)

## Buat VM

1. Daftar di [Oracle Cloud Free Tier](https://www.oracle.com/cloud/free/). Selesaikan verifikasi akun sendiri. Oracle dapat meminta kartu untuk verifikasi identitas. Pertahankan akun Free Tier dan periksa bahwa sumber daya yang dipilih termasuk Always Free. [FAQ Oracle](https://www.oracle.com/cloud/free/faq/)
2. Di Console, buka **Compute → Instances → Create instance**. Beri nama `crosstick`.
3. Di **Image and shape**, pilih **Ubuntu 24.04 ARM64/aarch64** dan **VM.Standard.A1.Flex**. Isi **2 OCPU** dan **12 GB RAM**. Gunakan ukuran boot volume bawaan selama total penyimpanan akun masih dalam kuota gratis. Periksa ringkasan sebelum menekan **Create**.
4. Pilih **public subnet** dengan Internet Gateway dan aktifkan **Assign public IPv4 address**. Izinkan SSH TCP 22 dari alamat IP pengelola. Port web 80 dan 443 akan dibuka setelah stack lokal di VM lolos verifikasi.
5. Di **Add SSH keys**, unggah file `.pub` Anda atau buat pasangan kunci di Console dan simpan private key di komputer Anda. Saat status **Running**, salin alamat **Public IP address**. Nama pengguna bawaan untuk Ubuntu adalah `ubuntu`. [Membuat VM Linux](https://docs.oracle.com/en-us/iaas/Content/Compute/Tasks/launchinginstance.htm) · [Menghubungkan SSH](https://docs.oracle.com/en-us/iaas/Content/Compute/Tasks/connect-to-linux-instance.htm)

Jika Console menampilkan `Out of host capacity`, coba availability domain lain yang tersedia dalam home region atau ulangi saat kapasitas tersedia. VM AMD Micro gratis hanya memiliki 1 GB RAM dan terlalu kecil untuk stack ini.

## Jalankan stack di VM

Hubungkan SSH dari komputer Anda. Simpan private key di perangkat Anda.

```powershell
ssh -i "D:\path\ke\private-key" ubuntu@IP_PUBLIK_VM
```

Di Ubuntu, pasang Docker Engine dan plugin Docker Compose dari [petunjuk resmi Docker untuk Ubuntu](https://docs.docker.com/engine/install/ubuntu/). Contoh berikut memakai `sudo` untuk Docker. Aktifkan Docker saat sistem dinyalakan.

```bash
sudo systemctl enable --now docker
git clone https://github.com/Asirakun/Projek_MSBD.git crosstick
cd crosstick
```

Buat kata sandi database acak pada pemasangan pertama. Simpan `.env` bersama backup agar kata sandi tetap sesuai dengan volume saat pemulihan.

```bash
if [ ! -e .env ]; then
  (
    set -eo noclobber
    umask 077
    pg_password="$(openssl rand -hex 32)"
    mongo_password="$(openssl rand -hex 32)"
    sed -e "s/crypto_local_dev/${pg_password}/g" \
        -e "s/change_me_mongo/${mongo_password}/g" .env.example > .env
  )
fi
```

Bangun satu image dan gunakan ulang untuk API dan worker. Stack mulai mengumpulkan histori baru ke volume di VM. Harga dan berita yang sudah tersimpan pada komputer pribadi dapat dipindahkan melalui backup dan restore jika dibutuhkan.

```bash
sudo docker compose build api
sudo docker compose up --no-build -d --wait --wait-timeout 180
sudo docker compose exec -T api python -m scripts.verify_pipeline
sudo docker compose exec -T api python -m scripts.verify_extensions --require-news
```

Jika feed belum siap, periksa koneksi Binance dan Coinbase dari VM dengan `sudo docker compose exec -T api python -m scripts.check_feeds`. Lokasi atau jaringan VM dapat menghasilkan akses feed yang berbeda dari komputer pribadi. Verifikasi ini perlu dilakukan pada VM tujuan sebelum membagikan tautan.

## Buka akses HTTPS untuk penilai

1. Buat nama DNS yang menunjuk ke IPv4 publik VM. Subdomain dari [Duck DNS](https://www.duckdns.org/) dapat dipakai tanpa membeli domain.
2. Buat hash kata sandi login dengan Caddy. Ketik kata sandi saat diminta dan simpan hasil hash di `.env`.

   ```bash
   sudo docker run --rm -it caddy:2.11.2-alpine caddy hash-password
   ```

3. Tambahkan konfigurasi berikut ke `.env`. Kutip nilai hash dengan petik tunggal agar tanda dolar terbaca sebagai bagian hash. Isi nama host tanpa awalan `https://`.

   ```dotenv
   CROSSTICK_HOST=crosstick-contoh.duckdns.org
   CROSSTICK_REVIEWER=reviewer
   CROSSTICK_PASSWORD_HASH='SALIN_HASH_BCRYPT_DARI_CADDY'
   ```

4. Izinkan TCP 80 dan 443 pada aturan ingress Oracle dan firewall Ubuntu yang berlaku. Pertahankan port API, Kafka, Redis, TimescaleDB, dan MongoDB pada loopback. Caddy meneruskan halaman, API, dan WebSocket dari alamat HTTPS yang sama.

   ```bash
   sudo docker compose -f docker-compose.yml -f deploy/compose.cloud.yml up -d --no-build gateway
   ```

5. Buka nama host dari browser dan login. Periksa harga, histori, berita, dan pembaruan WebSocket. Bagikan tautan dan kredensial penilai secara privat. Login ini melindungi seluruh dashboard dengan satu akun bersama. [HTTPS Caddy](https://caddyserver.com/docs/quick-starts/https) · [Autentikasi Caddy](https://caddyserver.com/docs/caddyfile/directives/basic_auth)

Layanan memakai kebijakan restart `unless-stopped` dan data disimpan pada volume Docker VM. Setelah mematikan komputer pribadi, verifikasi ulang akses dari ponsel untuk memastikan tautan bergantung pada VM.

## Aktifkan halaman login CrossTick

Gateway dengan halaman login memakai satu akun untuk dashboard, API, dan WebSocket. Siapkan hostname publik dan pastikan record A menunjuk ke VM. Untuk domain utama, gunakan host `@` di panel DNS.

1. Bangun image API terbaru. Untuk membuat hash kata sandi, jalankan perintah berikut di VM dan masukkan kata sandi saat diminta.

   ```bash
   sudo docker compose build api
   sudo docker compose run --rm --no-deps api python -c 'import getpass, secrets; from backend.auth import password_digest; salt = secrets.token_bytes(16); print(salt.hex() + ":" + password_digest(getpass.getpass("Kata sandi: "), salt))'
   openssl rand -hex 32
   ```

2. Tambahkan konfigurasi ke file privat `.env`. Gunakan hasil perintah pertama sebagai hash, dan hasil `openssl` sebagai kunci sesi. Letakkan nama host lama pada `CROSSTICK_LOGIN_REDIRECT_FROM` hanya jika ingin mengalihkannya ke host baru.

   ```dotenv
   CROSSTICK_LOGIN_HOST=example.org
   CROSSTICK_LOGIN_REDIRECT_FROM=crosstick.example.org
   CROSSTICK_LOGIN_USERNAME='nama-pengguna'
   CROSSTICK_LOGIN_PASSWORD_HASH=SALIN_HASH
   CROSSTICK_LOGIN_SESSION_SECRET=SALIN_KUNCI_SESI
   ```

3. Terapkan konfigurasi. Pertahankan bind API ke loopback dan akses publik melalui Caddy. Mengganti username, hash, atau kunci sesi mengakhiri sesi yang diterbitkan sebelumnya.

   ```bash
   chmod 600 .env
   sudo docker compose -f docker-compose.yml -f deploy/compose.cloud.yml -f deploy/compose.login.yml config --quiet
   sudo docker compose -f docker-compose.yml -f deploy/compose.cloud.yml -f deploy/compose.login.yml up -d --no-build --wait api gateway
   ```

4. Verifikasi halaman login melalui HTTPS, masuk, periksa bahwa harga terkini tersambung, lalu keluar lewat sidebar. Jika perlu kembali ke autentikasi sebelumnya, jalankan gateway hanya dengan `docker-compose.yml` dan `deploy/compose.cloud.yml`.
