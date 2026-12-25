# Panduan Instalasi ARKAS Bridge

## A. Cara mudah untuk pengguna Windows (installer / portable)

Pengguna akhir **tidak perlu memasang Python, PostgreSQL, pgAdmin, psql, atau aplikasi ARKAS**. Semua dependensi sudah dibundel di installer.

1. Buka **GitHub Releases**: <https://github.com/jimbling/Sinau-ARKAS/releases>.
2. Unduh salah satu:
   - **`ARKAS-Bridge-Setup-<versi>.exe`** — installer per-user (tanpa admin/UAC): Next → Next → Finish.
   - **`ARKAS-Bridge-Portable-<versi>.zip`** — ekstrak ke satu folder, lalu jalankan `ARKASBridge.exe`.
3. Siapkan:
   - file **`arkas.db`** (salinan dari komputer yang memasang ARKAS, atau dari `%APPDATA%\Arkas\arkas.db` bila ARKAS ada di komputer yang sama), dan
   - kunci dekripsi ARKAS **`ARKAS_DB_KEY`** — minta kepada admin/pengelola ARKAS sekolah atau salin dari `.env` instalasi ARKAS Bridge lama (simpan di media aman, jangan dikirim lewat chat publik).
4. Jalankan aplikasi. Browser terbuka otomatis ke wizard **Persiapan Awal**:
   - isi akun Admin (nama, nama pengguna, sandi),
   - pilih lokasi `arkas.db` (tombol **Cari file...**) dan isi kunci ARKAS,
   - klik **Simpan & Lanjutkan** → periksa ringkasan → **Konfirmasi & Terapkan**.
   Bila file/kunci belum siap, centang **Atur koneksi ARKAS nanti**; koneksi dapat diatur kemudian di menu **Pengaturan**.
5. Aplikasi berjalan di tray. Klik kanan ikon **A** di kanan bawah untuk **Buka ARKAS Bridge**, **Cadangkan Database**, **Buka Folder Data/Log**, atau **Keluar**.

> **Catatan SmartScreen:** installer belum ditandatangani sertifikat komersial. Bila Windows menampilkan peringatan, klik **Informasi selengkapnya → Jalankan saja**. Anda juga dapat memverifikasi unduhan dengan `Get-FileHash .\ARKAS-Bridge-Setup-<versi>.exe -Algorithm SHA256` dan mencocokkannya dengan `SHA256SUMS.txt`.

Catatan:

- **Port web** default `http://127.0.0.1:2667`. Bila 2667 sedang dipakai aplikasi lain (mis. layanan sekolah lain), aplikasi otomatis memilih port bebas berikutnya dan membuka alamat yang benar.
- **Data** tersimpan di `%LOCALAPPDATA%\ARKAS Bridge` (installed) atau folder `data\` (portable), tidak dihapus saat uninstall. Sebelum uninstall, klik kanan ikon tray → **Keluar** terlebih dahulu.
- **Komputer tanpa ARKAS**: setiap ada Pergeseran/Perubahan/transaksi baru di ARKAS, salin ulang `arkas.db` (+ `-wal`/`-shm` bila ada) dari komputer sumber, timpa file lama, lalu klik **Sinkronisasi ARKAS**.
- **Auto-start Windows** aktif secara bawaan (opsional saat instalasi) dan berjalan di tray tanpa membuka browser.
- **Cetak PDF** memakai Microsoft Edge yang sudah ada di Windows 10/11.
- Panduan build & rilis pengembang: [`docs/PANDUAN-BUILD.md`](docs/PANDUAN-BUILD.md).

---

## B. Panduan teknis — instalasi dari source (pengembang/teknisi)

Bagian di bawah ini untuk menjalankan ARKAS Bridge langsung dari kode sumber (butuh Python + PostgreSQL).

Panduan ini untuk menyiapkan ARKAS Bridge dari nol di komputer Windows lain (clone dari GitHub), termasuk aplikasi pendamping dan data ARKAS yang perlu disiapkan. Repositori: <https://github.com/jimbling/Sinau-ARKAS>.

> Ringkasnya: ARKAS Bridge butuh **Python 3.13 atau lebih baru (64-bit, termasuk 3.14)**, **PostgreSQL 17**, **file database ARKAS (`arkas.db`)**, **kunci dekripsi `ARKAS_DB_KEY`**, dan **Edge/Chrome**. Aplikasi ARKAS desktop **tidak wajib terinstal** di komputer ini: cukup sediakan `arkas.db` hasil salinan (aplikasi ARKAS hanya diperlukan bila ingin data selalu diperbarui langsung dari ARKAS). Aplikasi berjalan **offline** setelah instalasi; internet hanya dipakai saat clone dan `pip install`.

---

## 1. Kebutuhan lingkungan pendamping

| Komponen | Wajib? | Keterangan |
|---|---|---|
| Windows 10/11 64-bit | Wajib | Diuji di Windows dengan Python 3.13 64-bit; mendukung 3.13 ke atas termasuk 3.14 |
| Git for Windows | Wajib untuk clone/update | <https://git-scm.com/download/win> |
| Python 3.13+ (64-bit) + `py` launcher | Wajib | Centang **Add python.exe to PATH** dan **py launcher** saat memasang. Versi 3.14 juga didukung; `siapkan.bat` memilih Python 3.13+ terbaru otomatis |
| PostgreSQL 17 + pgAdmin/psql | Wajib | Service berjalan di `127.0.0.1:5432`; database `arkas_bridge` + role `arkas_bridge` dibuat (langkah 3) |
| Aplikasi ARKAS desktop | Opsional (disarankan untuk data live) | Tidak wajib bagi ARKAS Bridge. Bila terpasang dan pernah di-login, `%APPDATA%\Arkas\arkas.db` tersedia dan selalu terbarui. Bila tidak, sediakan salinan `arkas.db` dari komputer lain (bagian 3.4) |
| File `arkas.db` | Wajib | Database SQLCipher ARKAS. Berasal dari instalasi ARKAS di komputer ini atau disalin dari komputer lain; harus disertai `ARKAS_DB_KEY` yang cocok. Jangan di-commit ke Git |
| `ARKAS_DB_KEY` | Wajib | Kunci dekripsi statis database ARKAS; salin dari `.env` komputer lama lewat media aman. Jangan ditulis di repo/chat |
| `vendor\sqlite3.dll` | Sudah ada di repo | Library SQLite3 Multiple Ciphers (MIT, kompatibel format SQLCipher); bila hilang bisa memakai DLL bawaan ARKAS (`ARKAS_SQLITE_DLL` di `.env`) |
| Microsoft Edge (atau Chrome) | Disarankan | Untuk PDF BEND26 otomatis; tanpa ini cetak manual via pratinjau tetap jalan |
| Internet | Hanya saat instalasi | Untuk `git clone` dan `pip install -r requirements.txt`; runtime tidak butuh internet |
| Ruang disk | ± 1–2 GB | Python + `.venv` + PostgreSQL + ARKAS (opsional) + data lokal |

Opsional:
- **pgAdmin** untuk mengelola database, atau cukup `psql.exe` dari `C:\Program Files\PostgreSQL\17\bin`.
- **`.env` komputer lama** dan file backup `.dump` bila ingin memindahkan data aplikasi (lihat langkah 9).
- Port **8000** bebas dipakai (bisa diubah saat menjalankan Waitress).

---

## 2. Alur singkat

```
Pasang Git, Python 3.13+, PostgreSQL 17  (opsional: ARKAS desktop)
        │
        ▼
Buat role + database arkas_bridge di PostgreSQL
        │
        ▼
Sediakan arkas.db + ARKAS_DB_KEY  (dari ARKAS lokal atau salinan komputer lain)
        │
        ▼
git clone https://github.com/jimbling/Sinau-ARKAS.git C:\arkas-bridge
        │
        ▼
Jalankan siapkan.bat  → membuat .venv, pip install, membuat .env, memeriksa lingkungan
        │
        ▼
Isi .env (DB_PASSWORD, ARKAS_DB_KEY, DJANGO_SECRET_KEY)  → jalankan siapkan.bat lagi
        │
        ▼
jalankan.bat  → migrasi, collectstatic, server di http://127.0.0.1:8000
        │
        ▼
Buat akun (manage.py buat_pengguna) → login → Sinkronisasi ARKAS
```

---

## 3. Pasang aplikasi pendamping

### 3.1 Git
Pasang Git for Windows dengan opsi bawaan (termasuk Git Credential Manager). Cek di PowerShell:

```powershell
git --version
```

### 3.2 Python 3.13+ (64-bit)
1. Unduh Python 3.13 atau versi lebih baru (64-bit) dari <https://www.python.org/downloads/windows/>. Python 3.14 juga didukung.
2. Saat memasang, centang **Add python.exe to PATH** dan **py launcher**.
3. Cek (minimal 3.13; `py -3` memilih Python 3 terbaru yang terpasang):

```powershell
py -3 --version
```

Catatan: jika hanya ada Python 3.14, `siapkan.bat` otomatis memakainya — tidak perlu memasang 3.13 secara khusus.

### 3.3 PostgreSQL 17
1. Unduh dan pasang PostgreSQL 17 (Windows x86-64) dari <https://www.enterprisedb.com/downloads/postgres-postgresql-downloads>.
2. Ingat kata sandi pengguna `postgres` yang Anda isi.
3. Biarkan port `5432`, pastikan service **postgresql-x64-17** berjalan (`services.msc`).
4. Jalankan `psql` atau pgAdmin, lalu buat role + database:

```sql
CREATE ROLE arkas_bridge LOGIN PASSWORD 'ganti-dengan-password-kuat';
CREATE DATABASE arkas_bridge OWNER arkas_bridge ENCODING 'UTF8';
```

Alternatif lewat command line (PowerShell):

```powershell
& "C:\Program Files\PostgreSQL\17\bin\psql.exe" -h 127.0.0.1 -U postgres -c "CREATE ROLE arkas_bridge LOGIN PASSWORD 'ganti-dengan-password-kuat';"
& "C:\Program Files\PostgreSQL\17\bin\psql.exe" -h 127.0.0.1 -U postgres -c "CREATE DATABASE arkas_bridge OWNER arkas_bridge ENCODING 'UTF8';"
```

Catat password `arkas_bridge` untuk diisi ke `DB_PASSWORD` di `.env`.

### 3.4 Database ARKAS (`arkas.db`) dan aplikasi ARKAS

ARKAS Bridge hanya membutuhkan **file `arkas.db`** (terenkripsi SQLCipher) beserta kuncinya — bukan aplikasi ARKAS yang sedang berjalan. Pilih salah satu:

**Opsi A — ARKAS terinstal di komputer ini (data live, disarankan bila memungkinkan)**
1. Pasang ARKAS di komputer ini, lalu jalankan dan login minimal sekali (dengan akun sekolah yang sama).
2. Pastikan database lokalnya ada:

```powershell
Test-Path "$env:APPDATA\Arkas\arkas.db"
```

3. Setiap ada transaksi baru di ARKAS, klik **Sinkronisasi ARKAS** di ARKAS Bridge untuk menarik perubahan.

**Opsi B — tanpa aplikasi ARKAS (cukup `arkas.db`)**
1. Di komputer sumber yang memiliki ARKAS, **tutup ARKAS** terlebih dahulu agar isi database tersimpan rapi.
2. Salin dari `%APPDATA%\Arkas\` ke media aman: `arkas.db`; bila ada, ikut sertakan `arkas.db-wal` dan `arkas.db-shm` (disarankan menyalin ketiganya sekaligus).
3. Di komputer ini, letakkan file tersebut di folder mana pun, misalnya `D:\data-arkas\arkas.db`, lalu atur di `.env`:

```dotenv
ARKAS_DB_DIR=D:\data-arkas
# atau ARKAS_DB_FILE=D:\data-arkas\arkas.db
```

   Bisa juga diletakkan di lokasi default `%APPDATA%\Arkas\arkas.db` (buat foldernya secara manual).
4. Isi `ARKAS_DB_KEY` dengan kunci dari `.env` komputer lama. Tanpa kunci yang cocok, file tidak dapat dibaca.
5. Data bersifat statis: ARKAS Bridge tetap bisa membaca, menampilkan, dan sync dari file itu, tetapi data baru hanya masuk setelah `arkas.db` disalin ulang dari komputer sumber lalu lakukan **Sinkronisasi ARKAS** lagi.

Catatan umum:
- ARKAS Bridge **tidak pernah menulis** ke folder `C:\Program Files\ARKAS` maupun ke file `arkas.db` sumber. Setiap sync, aplikasi menyalin `arkas.db` (+ `-wal`/`-shm`) ke folder `snapshots\` sementara, membukanya read-only, lalu menghapus salinannya.
- `arkas.db` dan `ARKAS_DB_KEY` adalah data sensitif. Jangan commit keduanya ke Git (`.gitignore` sudah mengecualikan `*.db`, `*.db-wal`, `*.db-shm`, dan `.env`), dan gunakan media aman saat memindahkannya.
- Bila database ARKAS tersimpan di lokasi lain, atur `ARKAS_DB_DIR` (folder) atau `ARKAS_DB_FILE` (file) di `.env`/environment. Default: `%APPDATA%\Arkas`.

> **Kenapa bukan PDF hasil ARKAS?** PDF (BKU, BEND26, laporan) hanyalah dokumen cetak/rekap. ARKAS Bridge tidak membaca PDF sebagai sumber data; aplikasi membutuhkan data mentah di database — versi anggaran AWAL/PERGESERAN/PERUBAHAN, pagu per kelompok, transaksi BNU/BPU, dan lainnya. Karena itu, agar pemakaian lengkap, sediakan `arkas.db`, bukan PDF.

> **Kunci ARKAS:** `ARKAS_DB_KEY` adalah kunci dekripsi statis dari aplikasi ARKAS. Ambil dari `.env` komputer lama melalui media aman (flashdisk/password manager), atau minta ke pengelola sebelumnya. Tanpa kunci ini snapshot ARKAS tidak bisa dibaca. Jangan pernah commit atau membagikannya secara publik.

### 3.5 Browser untuk PDF BEND26 & Rekonsiliasi
Pasang Microsoft Edge (sudah bawaan Windows 10/11) atau Chrome. Set `BEND26_BROWSER_CHANNEL=msedge` (atau `chrome`) di `.env`. Browser ini dipakai untuk membuat PDF otomatis BEND26 dan dokumen rekonsiliasi (Form Rekapitulasi, BA Rekonsiliasi, BAP Pemeriksaan Kas; ukuran F4 216×330 mm). Tanpa browser pun aplikasi tetap jalan; pratinjau BEND26 menyediakan tombol **Cetak** (*Simpan sebagai PDF*), dan dokumen rekonsiliasi dapat dibuka dengan akhiran `?format=html` pada URL PDF-nya lalu dicetak dari browser.

---

## 4. Ambil kode & jalankan `siapkan.bat`

```powershell
cd C:\
git clone https://github.com/jimbling/Sinau-ARKAS.git arkas-bridge
cd C:\arkas-bridge
siapkan.bat
```

`siapkan.bat` akan:
1. Membuat virtualenv `.venv` dengan Python 3.13+ 64-bit yang terdeteksi otomatis (`py -3` atau `python`).
2. Memasang dependensi dari `requirements.txt` (Django 5.2, psycopg, python-dotenv, whitenoise, waitress, playwright).
3. Membuat `.env` dari `.env.example` bila belum ada dan membukanya di Notepad.
4. Menjalankan `manage.py periksa_lingkungan`.

Bila `.env` baru dibuat: isi minimal `DB_PASSWORD`, `ARKAS_DB_KEY`, dan `DJANGO_SECRET_KEY`, simpan, tutup Notepad, lalu jalankan `siapkan.bat` lagi.

Membuat `DJANGO_SECRET_KEY`:

```powershell
.venv\Scripts\python.exe -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

---

## 5. Isi `.env`

Contoh lengkap ada di `.env.example`.

| Kunci | Wajib | Contoh / Keterangan |
|---|---|---|
| `DJANGO_SECRET_KEY` | Ya | string acak panjang dari perintah di atas; jangan pakai contoh |
| `DJANGO_DEBUG` | Ya | `0` untuk pemakaian normal |
| `DJANGO_ALLOWED_HOSTS` | Ya | `127.0.0.1,localhost` (tambahkan IP/hostname bila diakses dari LAN) |
| `DB_NAME` | Ya | `arkas_bridge` |
| `DB_USER` | Ya | `arkas_bridge` |
| `DB_PASSWORD` | Ya | password role `arkas_bridge` yang dibuat di langkah 3.3 |
| `DB_HOST` / `DB_PORT` | Ya | `127.0.0.1` / `5432` |
| `ARKAS_DB_DIR` | Tidak | kosong = `%APPDATA%\Arkas` |
| `ARKAS_DB_KEY` | Ya | kunci dekripsi ARKAS (salin dari komputer lama) |
| `BEND26_BROWSER_CHANNEL` | Tidak | `msedge` / `chrome` / kosong |

Variabel opsional lain: `ARKAS_DB_FILE` (path file `arkas.db` spesifik), `ARKAS_SQLITE_DLL` (path DLL SQLite3 Multiple Ciphers bila tidak memakai `vendor\sqlite3.dll`), `DJANGO_CSRF_TRUSTED_ORIGINS` (bila diakses via HTTPS/reverse proxy).

`.env` sudah masuk `.gitignore`; jangan pernah di-commit atau ditampilkan isinya.

---

## 6. Periksa lingkungan

```powershell
.venv\Scripts\python.exe manage.py periksa_lingkungan
```

Perintah ini hanya membaca (read-only) dan memeriksa:

- versi Python;
- `.env` lengkap (secret, password DB, kunci ARKAS tidak kosong/contoh);
- paket Python terpasang;
- `sqlite3.dll` (SQLite3 Multiple Ciphers) bisa dimuat;
- koneksi PostgreSQL, migrasi yang tertunda, dan jumlah akun;
- file database ARKAS ada, bisa didekripsi lewat snapshot, dan jumlah versi/transaksi/tahun terbaru;
- folder `snapshots\` dapat ditulis;
- browser PDF BEND26 ditemukan.

Semua baris harus `[ OK ]` (atau `[PERINGATAN]` yang bisa diterima) sebelum lanjut. Perbaiki item `[GAGAL]`, lalu jalankan ulang.

---

## 7. Jalankan aplikasi

```powershell
jalankan.bat
```

Skrip menjalankan `migrate`, `collectstatic`, lalu Waitress di <http://127.0.0.1:8000>. Buka di browser, login lewat `/masuk/`.

Manual setara:

```powershell
.venv\Scripts\python.exe manage.py migrate
.venv\Scripts\python.exe manage.py collectstatic --noinput
.venv\Scripts\waitress-serve.exe --listen=127.0.0.1:8000 config.wsgi:application
```

### Akses dari komputer lain di LAN (opsional)
1. Jalankan dengan `--listen=0.0.0.0:8000`.
2. Tambahkan IP/hostname server ke `DJANGO_ALLOWED_HOSTS` di `.env`.
3. Izinkan port 8000 di Windows Firewall (hanya untuk jaringan sekolah).
4. Jangan pakai HTTP ke internet publik; untuk akses jarak jauh gunakan reverse proxy HTTPS dan isi `DJANGO_CSRF_TRUSTED_ORIGINS`.

---

## 8. Buat akun pengguna & kelola akun

### 8.1 Akun pertama (wajib lewat command line)

Database baru belum punya akun, jadi buat minimal satu **Admin** lewat command line. Setelah itu akun bendahara/pimpinan dapat ditambahkan lewat web (atau tetap lewat CLI bila mau):

```powershell
.venv\Scripts\python.exe manage.py buat_pengguna --username admin --nama "Administrator" --peran admin
.venv\Scripts\python.exe manage.py buat_pengguna --username bendahara --nama "Rekha Dwi Kusuma W" --peran bendahara
.venv\Scripts\python.exe manage.py buat_pengguna --username pimpinan --nama "Kepala Sekolah" --peran pimpinan
```

Kata sandi diminta interaktif (minimal 8 karakter). Tambahkan `--ubah` untuk memperbarui pengguna yang sudah ada (tanpa `--peran`, peran akan mengikuti nilai default `bendahara` — sebutkan `--peran admin` bila ingin tetap Admin).

| Peran | Hak |
|---|---|
| `admin` | Semua hak + Django admin + kelola akun |
| `bendahara` | Sync ARKAS, mapping, simpan/ubah/hapus transaksi lokal, pengaturan, cetak |
| `pimpinan` | Hanya melihat (read-only) |

### 8.2 Kelola akun lewat web (setelah login)

- **Akun Saya** (`/akun/`, semua peran; klik kartu profil di sidebar):
  ganti nama lengkap, email sendiri, dan ganti kata sandi sendiri (perlu kata sandi saat ini; sesi di perangkat lain akan berakhir).
- **Kelola Akun** (`/akun/kelola/`, hanya Admin):
  daftar akun; **Tambah Akun** (username, nama, email, peran, sandi awal); **Ubah** (nama, email, peran, aktif/nonaktif); **Reset Sandi** pengguna lain tanpa mengetahui sandi lamanya.
- Username tidak diubah; akun tidak dihapus melainkan dinonaktifkan agar jejak audit tetap utuh. Admin tidak dapat menurunkan peran/menonaktifkan akunnya sendiri dari halaman Ubah.
- Semua perubahan akun tercatat di Audit Log (`AKUN_UBAH`, `AKUN_SANDI`, `PENGGUNA_TAMBAH`, `PENGGUNA_UBAH`, `PENGGUNA_SANDI`) tanpa menyimpan kata sandi.

Bila akun terkunci atau sandi hilang: minta Admin lain melakukan **Reset Sandi** lewat **Kelola Akun**, atau jalankan dari CLI:

```powershell
.venv\Scripts\python.exe manage.py buat_pengguna --username admin --ubah --peran admin
```

---

## 9. Mengisi data

### 9.1 Sync dari ARKAS (wajib, awal)
Lewat web: login sebagai admin/bendahara → menu **Sinkronisasi ARKAS** → **Mulai Sync** → periksa ringkasan → **Konfirmasi & Terapkan**.

Atau lewat CLI:

```powershell
.venv\Scripts\python.exe manage.py sync_arkas             # hanya deteksi
.venv\Scripts\python.exe manage.py sync_arkas --terapkan  # deteksi lalu terapkan
```

Sync membaca data anggaran (AWAL/PERGESERAN/PERUBAHAN) dan transaksi BNU/BPU ARKAS. Setelah sync pertama, buat akun bila belum dan periksa Dashboard serta menu **Penatausahaan** (`/bku/`).

> Bila memakai **Opsi B (tanpa ARKAS terinstal)**, pastikan `arkas.db` di komputer ini sudah diperbarui dengan salinan terbaru dari komputer sumber sebelum sync.

### 9.2 Pindah data dari komputer lama (opsional)
Bila ingin memakai data PostgreSQL lama (termasuk transaksi lokal & pengaturan):

```powershell
# Di komputer lama:
.venv\Scripts\python.exe skrip\cadangkan_db.py --folder D:\backup-arkas

# Salin file .dump ke komputer baru, lalu (hati-hati: menimpa isi database):
$env:PGPASSWORD = "<DB_PASSWORD dari .env>"
& "C:\Program Files\PostgreSQL\17\bin\pg_restore.exe" -h 127.0.0.1 -U arkas_bridge -d arkas_bridge --clean --if-exists --no-owner "backup\arkas_bridge_YYYYMMDD_HHMMSS.dump"
Remove-Item Env:PGPASSWORD

.venv\Scripts\python.exe manage.py migrate
```

`.env` tidak ikut di-commit; salin terpisah lewat media aman.

---

## 10. Daftar periksa akhir

- [ ] `py -3 --version` jalan (minimal 3.13, 64-bit)
- [ ] Service PostgreSQL berjalan; database `arkas_bridge` bisa diakses role `arkas_bridge`
- [ ] `arkas.db` tersedia (dari ARKAS terpasang atau salinan komputer lain) dan `ARKAS_DB_KEY` cocok
- [ ] `.env` berisi `DJANGO_SECRET_KEY`, `DB_PASSWORD`, `ARKAS_DB_KEY` (bukan contoh)
- [ ] `.venv\Scripts\python.exe manage.py periksa_lingkungan` → semua `[ OK ]`
- [ ] `jalankan.bat` membuka <http://127.0.0.1:8000>
- [ ] Bisa login; akun Admin pertama dibuat lewat CLI, akun lain dapat ditambah lewat **Kelola Akun**
- [ ] Sinkronisasi ARKAS berhasil dan Dashboard menampilkan data
- [ ] Menu **Penatausahaan** (`/bku/`) menampilkan 2027+ dan arsip 2024–2026
- [ ] Pratinjau/Cetak BEND26 berfungsi (PDF otomatis atau simpan sebagai PDF)
- [ ] Menu **Anggaran → Rekonsiliasi** (`/rekon/`) dapat membuat periode, menampilkan pratinjau PDF F4, dan mengunduh dokumen (bulanan & akhir tahun)

---

## 11. Pemecahan masalah

| Gejala | Penyebab & solusi |
|---|---|
| `py : The term 'py' is not recognized` | Python belum terpasang / py launcher tidak dicentang. Pasang ulang Python 3.13+ 64-bit dengan centang *py launcher*, buka PowerShell baru. |
| `periksa_lingkungan`: PostgreSQL gagal tersambung | Service `postgresql-x64-17` mati, password salah, atau database/role belum dibuat. Cek `services.msc`, ulangi SQL langkah 3.3, cocokkan `DB_*` di `.env`. |
| `FATAL: password authentication failed` | `DB_PASSWORD` tidak cocok dengan password role `arkas_bridge`. |
| `database "arkas_bridge" does not exist` | Buat database di langkah 3.3. |
| Database ARKAS tidak ditemukan | Bila ARKAS terpasang, jalankan ARKAS sekali di akun Windows ini. Bila tidak, salin `arkas.db` ke komputer ini lalu arahkan `ARKAS_DB_DIR`/`ARKAS_DB_FILE` di `.env` ke lokasinya. |
| Snapshot ARKAS gagal didekripsi | `ARKAS_DB_KEY` salah/kosong atau tidak cocok dengan file database yang disalin. Pastikan kunci sama dengan komputer sumber; bila menyalin dari komputer lain, tutup ARKAS dulu sebelum menyalin. |
| Data tidak bertambah setelah sync | Tanpa ARKAS terinstal (data statis), `arkas.db` tidak berubah sendiri. Salin ulang `arkas.db` terbaru dari komputer sumber, timpa file lama, lalu lakukan **Sinkronisasi ARKAS** lagi. |
| `sqlite3.dll (SQLCipher) tidak ditemukan` | Pastikan `vendor\sqlite3.dll` ada (ada di repo); atau isi `ARKAS_SQLITE_DLL` dengan path DLL SQLite3 Multiple Ciphers dari instalasi ARKAS. |
| `Gagal membuat PDF otomatis (Edge/Chrome ...)` | Pasang Edge/Chrome, set `BEND26_BROWSER_CHANNEL=msedge`, atau pakai tombol **Cetak** → *Simpan sebagai PDF* (BEND26) / buka URL PDF rekonsiliasi dengan `?format=html` lalu cetak dari browser. |
| `Address already in use` saat `jalankan.bat` | Port 8000 dipakai proses lain. Tutup instance lama atau jalankan `waitress-serve.exe --listen=127.0.0.1:8001 config.wsgi:application`. |
| Halaman error setelah `git pull` | Jalankan `jalankan.bat` (otomatis `migrate` + `collectstatic`) atau `.venv\Scripts\python.exe manage.py migrate`. |
| Tidak bisa login / lupa sandi | Minta Admin lain membuka **Kelola Akun → Reset Sandi**, atau jalankan `.venv\Scripts\python.exe manage.py buat_pengguna --username admin --ubah --peran admin` (isi sandi baru). |
| Lupa `DJANGO_SECRET_KEY`/`DB_PASSWORD`/`ARKAS_DB_KEY` | Ambil dari cadangan `.env` komputer lama. Kunci ARKAS bersifat statis untuk instalasi ARKAS tersebut. |

Aturan keamanan singkat: jangan commit `.env`; batasi izin baca folder proyek; jangan pernah mengarahkan operasi tulis ke `C:\Program Files\ARKAS` atau `%APPDATA%\Arkas\arkas.db`; database dummy pengujian hanya di `uji_data\` (diabaikan git).
