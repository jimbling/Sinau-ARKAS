# Panduan Instalasi ARKAS Bridge di Komputer Lain

Panduan ini untuk menyiapkan ARKAS Bridge dari nol di komputer Windows lain (clone dari GitHub), termasuk aplikasi pendamping yang wajib ada. Repositori: <https://github.com/jimbling/Sinau-ARKAS>.

> Ringkasnya: ARKAS Bridge butuh **Python 3.13**, **PostgreSQL 17**, **aplikasi ARKAS + database lokalnya**, **kunci dekripsi ARKAS**, dan **Edge/Chrome**. Aplikasi berjalan **offline** setelah instalasi; internet hanya dipakai saat clone dan `pip install`.

---

## 1. Kebutuhan lingkungan pendamping

| Komponen | Wajib? | Keterangan |
|---|---|---|
| Windows 10/11 64-bit | Wajib | Diuji di Windows dengan Python 3.13 64-bit |
| Git for Windows | Wajib untuk clone/update | <https://git-scm.com/download/win> |
| Python 3.13 (64-bit) + `py` launcher | Wajib | Centang **Add python.exe to PATH** dan **py launcher** saat memasang |
| PostgreSQL 17 + pgAdmin/psql | Wajib | Service berjalan di `127.0.0.1:5432`; database `arkas_bridge` + role `arkas_bridge` dibuat (langkah 3) |
| Aplikasi ARKAS desktop | Wajib | Terpasang dan pernah dijalankan/di-login di komputer ini supaya `%APPDATA%\Arkas\arkas.db` ada. Versi sama dengan komputer lama |
| `ARKAS_DB_KEY` | Wajib | Kunci dekripsi statis database ARKAS; salin dari `.env` komputer lama lewat media aman. Jangan ditulis di repo/chat |
| `vendor\sqlite3.dll` | Sudah ada di repo | DLL SQLCipher; bila hilang bisa memakai DLL bawaan ARKAS (`ARKAS_SQLITE_DLL` di `.env`) |
| Microsoft Edge (atau Chrome) | Disarankan | Untuk PDF BEND26 otomatis; tanpa ini cetak manual via pratinjau tetap jalan |
| Internet | Hanya saat instalasi | Untuk `git clone` dan `pip install -r requirements.txt`; runtime tidak butuh internet |
| Ruang disk | ± 1–2 GB | Python + `.venv` + PostgreSQL + ARKAS + data lokal |

Opsional:
- **pgAdmin** untuk mengelola database, atau cukup `psql.exe` dari `C:\Program Files\PostgreSQL\17\bin`.
- **`.env` komputer lama** dan file backup `.dump` bila ingin memindahkan data aplikasi (lihat langkah 9).
- Port **8000** bebas dipakai (bisa diubah saat menjalankan Waitress).

---

## 2. Alur singkat

```
Pasang Git, Python 3.13, PostgreSQL 17, ARKAS
        │
        ▼
Buat role + database arkas_bridge di PostgreSQL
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

### 3.2 Python 3.13
1. Unduh Python 3.13 64-bit dari <https://www.python.org/downloads/windows/>.
2. Saat memasang, centang **Add python.exe to PATH** dan **py launcher**.
3. Cek:

```powershell
py -3.13 --version
```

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

### 3.4 ARKAS desktop
1. Pasang ARKAS di komputer ini, lalu jalankan dan login minimal sekali (dengan akun sekolah yang sama).
2. Pastikan database lokalnya ada:

```powershell
Test-Path "$env:APPDATA\Arkas\arkas.db"
```

3. ARKAS Bridge **tidak pernah menulis** ke folder `C:\Program Files\ARKAS` maupun `%APPDATA%\Arkas\arkas.db`. Aplikasi hanya menyalin `arkas.db` (+ `-wal`/`-shm`) ke folder `snapshots\` sementara, membukanya read-only, lalu menghapus salinannya.
4. Bila database ARKAS tersimpan di lokasi lain, atur `ARKAS_DB_DIR` (folder) atau `ARKAS_DB_FILE` (file) di `.env`/environment. Default: `%APPDATA%\Arkas`.

> **Kunci ARKAS:** `ARKAS_DB_KEY` adalah kunci dekripsi statis dari aplikasi ARKAS. Ambil dari `.env` komputer lama melalui media aman (flashdisk/password manager), atau minta ke pengelola sebelumnya. Tanpa kunci ini snapshot ARKAS tidak bisa dibaca. Jangan pernah commit atau membagikannya secara publik.

### 3.5 Browser untuk PDF BEND26
Pasang Microsoft Edge (sudah bawaan Windows 10/11) atau Chrome. Set `BEND26_BROWSER_CHANNEL=msedge` (atau `chrome`) di `.env`. Tanpa browser pun aplikasi tetap jalan; tombol **Cetak** di pratinjau BEND26 lalu pilih *Simpan sebagai PDF* masih tersedia.

---

## 4. Ambil kode & jalankan `siapkan.bat`

```powershell
cd C:\
git clone https://github.com/jimbling/Sinau-ARKAS.git arkas-bridge
cd C:\arkas-bridge
siapkan.bat
```

`siapkan.bat` akan:
1. Membuat virtualenv `.venv` dengan Python 3.13.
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

Variabel opsional lain: `ARKAS_DB_FILE` (path file `arkas.db` spesifik), `ARKAS_SQLITE_DLL` (path DLL SQLCipher bila tidak memakai `vendor\sqlite3.dll`), `DJANGO_CSRF_TRUSTED_ORIGINS` (bila diakses via HTTPS/reverse proxy).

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
- `sqlite3.dll` (SQLCipher) bisa dimuat;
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

## 8. Buat akun pengguna

Database baru belum punya akun. Buat minimal satu admin, lalu bendahara/pimpinan sesuai kebutuhan:

```powershell
.venv\Scripts\python.exe manage.py buat_pengguna --username admin --nama "Administrator" --peran admin
.venv\Scripts\python.exe manage.py buat_pengguna --username bendahara --nama "Rekha Dwi Kusuma W" --peran bendahara
.venv\Scripts\python.exe manage.py buat_pengguna --username pimpinan --nama "Kepala Sekolah" --peran pimpinan
```

Kata sandi diminta interaktif (minimal 8 karakter). Tambahkan `--ubah` untuk memperbarui pengguna yang sudah ada.

| Peran | Hak |
|---|---|
| `admin` | Semua hak + Django admin |
| `bendahara` | Sync ARKAS, mapping, simpan/ubah/hapus transaksi lokal, pengaturan, cetak |
| `pimpinan` | Hanya melihat (read-only) |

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

- [ ] `py -3.13 --version` jalan
- [ ] Service PostgreSQL berjalan; database `arkas_bridge` bisa diakses role `arkas_bridge`
- [ ] ARKAS terpasang dan `%APPDATA%\Arkas\arkas.db` ada
- [ ] `.env` berisi `DJANGO_SECRET_KEY`, `DB_PASSWORD`, `ARKAS_DB_KEY` (bukan contoh)
- [ ] `.venv\Scripts\python.exe manage.py periksa_lingkungan` → semua `[ OK ]`
- [ ] `jalankan.bat` membuka <http://127.0.0.1:8000>
- [ ] Bisa login; akun admin/bendahara/pimpinan sudah dibuat
- [ ] Sinkronisasi ARKAS berhasil dan Dashboard menampilkan data
- [ ] Menu **Penatausahaan** (`/bku/`) menampilkan 2027+ dan arsip 2024–2026
- [ ] Pratinjau/Cetak BEND26 berfungsi (PDF otomatis atau simpan sebagai PDF)

---

## 11. Pemecahan masalah

| Gejala | Penyebab & solusi |
|---|---|
| `py : The term 'py' is not recognized` | Python belum terpasang / py launcher tidak dicentang. Pasang ulang Python 3.13 dengan centang *py launcher*, buka PowerShell baru. |
| `periksa_lingkungan`: PostgreSQL gagal tersambung | Service `postgresql-x64-17` mati, password salah, atau database/role belum dibuat. Cek `services.msc`, ulangi SQL langkah 3.3, cocokkan `DB_*` di `.env`. |
| `FATAL: password authentication failed` | `DB_PASSWORD` tidak cocok dengan password role `arkas_bridge`. |
| `database "arkas_bridge" does not exist` | Buat database di langkah 3.3. |
| Database ARKAS tidak ditemukan | Jalankan ARKAS sekali di akun Windows ini, atau isi `ARKAS_DB_DIR`/`ARKAS_DB_FILE` di `.env` ke lokasi `arkas.db`. |
| Snapshot ARKAS gagal didekripsi | `ARKAS_DB_KEY` salah/kosong. Salin ulang dari `.env` komputer lama. Pastikan ARKAS tidak sedang menulis saat sync. |
| `sqlite3.dll (SQLCipher) tidak ditemukan` | Pastikan `vendor\sqlite3.dll` ada (ada di repo); atau isi `ARKAS_SQLITE_DLL` dengan path DLL SQLCipher dari instalasi ARKAS. |
| `Gagal membuat PDF otomatis (Edge/Chrome ...)` | Pasang Edge/Chrome, set `BEND26_BROWSER_CHANNEL=msedge`, atau pakai tombol **Cetak** → *Simpan sebagai PDF*. |
| `Address already in use` saat `jalankan.bat` | Port 8000 dipakai proses lain. Tutup instance lama atau jalankan `waitress-serve.exe --listen=127.0.0.1:8001 config.wsgi:application`. |
| Halaman error setelah `git pull` | Jalankan `jalankan.bat` (otomatis `migrate` + `collectstatic`) atau `.venv\Scripts\python.exe manage.py migrate`. |
| Tidak bisa login / lupa sandi | `.venv\Scripts\python.exe manage.py buat_pengguna --username admin --ubah --peran admin` (isi sandi baru). |
| Lupa `DJANGO_SECRET_KEY`/`DB_PASSWORD`/`ARKAS_DB_KEY` | Ambil dari cadangan `.env` komputer lama. Kunci ARKAS bersifat statis untuk instalasi ARKAS tersebut. |

Aturan keamanan singkat: jangan commit `.env`; batasi izin baca folder proyek; jangan pernah mengarahkan operasi tulis ke `C:\Program Files\ARKAS` atau `%APPDATA%\Arkas\arkas.db`; database dummy pengujian hanya di `uji_data\` (diabaikan git).
