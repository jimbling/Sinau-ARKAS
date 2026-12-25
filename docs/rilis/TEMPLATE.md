# ARKAS Bridge <versi>

Tulis ringkasan perubahan versi ini di sini. Salin file ini menjadi
`docs/rilis/vX.Y.Z.md` sebelum membuat tag rilis agar catatan rilis tampil
di GitHub Releases.

> **Disclaimer:** ARKAS Bridge adalah **alat bantu independen** — seperti lembar kerja/Excel manual yang diotomatiskan menjadi web app lokal — untuk membantu penatausahaan keuangan sekolah. Aplikasi ini **bukan aplikasi resmi** Kemendikdasmen/Kemendikbudristek, bukan bagian dari ARKAS, dan **tidak berafiliasi dengan atau didukung oleh** pengembang/pemilik ARKAS. ARKAS tetap menjadi aplikasi dan sumber resmi untuk penganggaran serta pelaporan BOSP. ARKAS Bridge hanya membaca salinan `arkas.db` secara read-only dan tidak mengubah aplikasi maupun database ARKAS.

## Tangkapan layar

| Dashboard | Sinkronisasi ARKAS |
|:---:|:---:|
| [![Dashboard](https://raw.githubusercontent.com/jimbling/Sinau-ARKAS/main/docs/screenshoot/dashboard.jpg)](https://raw.githubusercontent.com/jimbling/Sinau-ARKAS/main/docs/screenshoot/dashboard.jpg) | [![Sinkronisasi ARKAS](https://raw.githubusercontent.com/jimbling/Sinau-ARKAS/main/docs/screenshoot/sync.jpg)](https://raw.githubusercontent.com/jimbling/Sinau-ARKAS/main/docs/screenshoot/sync.jpg) |
| **BKU bulanan** | **Rekonsiliasi & pratinjau PDF** |
| [![BKU bulanan](https://raw.githubusercontent.com/jimbling/Sinau-ARKAS/main/docs/screenshoot/bku.jpg)](https://raw.githubusercontent.com/jimbling/Sinau-ARKAS/main/docs/screenshoot/bku.jpg) | [![Rekonsiliasi](https://raw.githubusercontent.com/jimbling/Sinau-ARKAS/main/docs/screenshoot/rekonsiliasi.jpg)](https://raw.githubusercontent.com/jimbling/Sinau-ARKAS/main/docs/screenshoot/rekonsiliasi.jpg) |

Tangkapan layar lengkap tersedia di [`docs/screenshoot/`](https://github.com/jimbling/Sinau-ARKAS/tree/main/docs/screenshoot).

## Fitur / perubahan utama

- ...

## Aset unduhan

| Berkas | Kegunaan |
|---|---|
| `ARKAS-Bridge-Setup-<versi>.exe` | Installer Windows 10/11 64-bit (per-user, tanpa admin) |
| `ARKAS-Bridge-Portable-<versi>.zip` | Versi portable; ekstrak ke satu folder lalu jalankan `ARKASBridge.exe` |
| `SHA256SUMS.txt` | Checksum SHA-256 berkas rilis |

## Yang perlu disiapkan

1. Windows 10/11 64-bit dan Microsoft Edge (untuk cetak PDF).
2. File **`arkas.db`** dari komputer yang memasang ARKAS.
3. Kunci dekripsi ARKAS (**`ARKAS_DB_KEY`**) dari admin/pengelola ARKAS sekolah.

## Cara memasang

1. Unduh installer lalu jalankan **Next → Next → Finish**.
2. Isi wizard **Persiapan Awal** (akun Admin, `arkas.db`, kunci ARKAS).
3. Periksa ringkasan **Sinkronisasi ARKAS** → **Konfirmasi & Terapkan**.

Bila Windows SmartScreen menampilkan peringatan, pilih **More info → Run anyway**.

## Lisensi

Kode ARKAS Bridge dirilis dengan lisensi **MIT** (lihat `LICENSE` di repositori). Komponen pihak ketiga menggunakan lisensinya masing-masing; atribusi lengkap ada di `THIRD-PARTY-NOTICES.txt` yang ikut dibundel. ARKAS tidak dibundel dan tidak dimodifikasi oleh proyek ini.
