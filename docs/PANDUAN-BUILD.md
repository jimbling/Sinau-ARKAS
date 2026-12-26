# Panduan Build & Rilis ARKAS Bridge (Windows)

Panduan ini untuk pengembang yang ingin menghasilkan:

- `ARKAS-Bridge-Setup-<versi>.exe` — installer per-user (tanpa admin), Next–Next–Finish.
- `ARKAS-Bridge-Portable-<versi>.zip` — versi portable (ekstrak lalu jalankan `ARKASBridge.exe`).
- `SHA256SUMS.txt` — checksum rilis.

Pengguna akhir **tidak perlu** Python, PostgreSQL, pgAdmin, atau aplikasi ARKAS.

## 1. Prasyarat build (mesin pengembang)

- Windows 10/11 64-bit
- Python 3.13+ 64-bit + virtualenv proyek (`siapkan.bat`)
- Inno Setup 6 (`winget install JRSoftware.InnoSetup` atau dari jrsoftware.org)
- Internet saat build pertama (mengunduh PostgreSQL 17 portable ±331 MB; disimpan di `build_cache/`)

## 2. Menjalankan build

```powershell
powershell -ExecutionPolicy Bypass -File skrip\build_windows.ps1
```

Yang dilakukan skrip:

1. Memasang dependensi build (`requirements-build.txt`: PyInstaller, pystray, Pillow).
2. Mengunduh + mengekstrak PostgreSQL 17 Windows x64 portable, lalu membuang pgAdmin, StackBuilder, dokumentasi, dan file include (runtime hanya ±130 MB).
3. Membuat ikon aplikasi.
4. Menjalankan `collectstatic`.
5. Membekukan aplikasi Django + launcher + Playwright + PostgreSQL portable dengan PyInstaller (`--windowed`, satu folder `dist\ARKASBridge`).
6. Membuat ZIP portable (berisi penanda `portable.mode`, data disimpan di folder `data\`).
7. Mengompilasi installer Inno Setup ke `dist\release`, lalu menulis `SHA256SUMS.txt`.

Perkiraan hasil build:

- Installer ±135–180 MB
- Portable ZIP ±170–220 MB
- Folder aplikasi terpasang ±410 MB (termasuk PostgreSQL portable ±130 MB dan driver Playwright)

### Opsi skrip

| Parameter | Keterangan |
|---|---|
| `-PgZip <path>` | Pakai file zip PostgreSQL yang sudah diunduh |
| `-InnoCompiler <path>` | Tentukan path `ISCC.exe` manual |
| `-SkipPip` | Jangan jalankan `pip install` (dependensi sudah terpasang) |

## 3. Isi runtime terpaket

- **Python & Django**: dibekukan PyInstaller (tidak ada Python di komputer pengguna).
- **PostgreSQL 17 portable**: dijalankan sebagai proses biasa (bukan service), hanya mendengarkan `127.0.0.1`, port internal otomatis (`17860+`).
- **Port web**: default `2667` di `127.0.0.1`; bila terpakai otomatis pindah ke port bebas berikutnya (`2668–2699` atau ephemeral) dan disimpan di konfigurasi.
- **Data aplikasi**: `%LOCALAPPDATA%\ARKAS Bridge` (installed) atau `data\` di folder aplikasi (portable), berisi `config.json`, `pgdata\`, `backups\`, `logs\`, `snapshots\`.
- **Onboarding**: wizard `/mulai/` membuat Admin pertama + mengatur `arkas.db` + `ARKAS_DB_KEY`; tidak perlu terminal.
- **PDF**: memakai Edge bawaan Windows melalui Playwright (driver Playwright ikut dibundel).
- **Lisensi**: `LICENSE` (MIT untuk kode ARKAS Bridge) dan `THIRD-PARTY-NOTICES.txt` ikut dibundel di `_internal\`.

## 4. Rilis lewat GitHub

1. Ubah nomor versi di `VERSION`, `launcher.py` (`APP_VERSION`), `bridge/runtime_config.py` (`VERSI_APP`), dan `installer/arkas_bridge.iss` (`MyAppVersion`).
2. Siapkan catatan rilis dengan menyalin `docs/rilis/TEMPLATE.md` menjadi `docs/rilis/vX.Y.Z.md` (mis. `docs/rilis/v1.0.1.md`) lalu isi ringkasan perubahan + checksum rilis. Bila file tag tidak ada, workflow memakai `TEMPLATE.md`.
3. Commit, lalu buat dan dorong tag:
   ```powershell
   git tag -a v1.0.1 -m "ARKAS Bridge 1.0.1"
   git push origin v1.0.1
   ```
4. Workflow `.github/workflows/build-release.yml` berjalan di `windows-latest`:
   - memasang dependensi + Inno Setup,
   - menjalankan `skrip/build_windows.ps1 -SkipPip`,
   - mengunggah artefak,
   - membuat GitHub Release berjudul **ARKAS Bridge vX.Y.Z** dengan isi dari `docs/rilis/vX.Y.Z.md` serta lampiran installer, portable ZIP, dan `SHA256SUMS.txt` bila tag `v*`.
5. Tanpa tag, workflow dapat dijalankan manual lewat tab **Actions** dan hasilnya tersedia sebagai artifact (tidak membuat Release).
6. Catatan rilis yang sudah terbit dapat disunting langsung lewat tombol **Edit release** di halaman GitHub Releases.

## 5. Uji di lingkungan bersih

Jangan menghapus Python/PostgreSQL di PC pengembangan. Gunakan **VM Windows bersih** atau PC kedua tanpa Python, PostgreSQL, dan ARKAS:

1. Verifikasi `python`, `py`, `psql` tidak ditemukan dan tidak ada service PostgreSQL.
2. Pasang installer (Next–Next–Finish tanpa UAC).
3. Wizard: buat Admin, pilih `arkas.db` + kunci, tes koneksi, sinkronkan.
4. Uji cetak BEND26 + Rekonsiliasi PDF (Edge), backup dari tray, port 2667 sengaja diduduki aplikasi lain → fallback.
5. Uji upgrade installer (data tetap) dan uninstall (data pengguna di `%LOCALAPPDATA%\ARKAS Bridge` tetap).
6. Pastikan folder ARKAS asli dan file `arkas.db` sumber tidak berubah.

## 6. Diagnostik

- `ARKASBridge.exe --version`
- `ARKASBridge.exe --selftest` — cek start PostgreSQL, migrasi, server, halaman awal, lalu berhenti.
- `ARKASBridge.exe --backup` — cadangkan database ke folder `backups\`.
- Log: `%LOCALAPPDATA%\ARKAS Bridge\logs\launcher.log`, `app.log`, `postgres.log`.
