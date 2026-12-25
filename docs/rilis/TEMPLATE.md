# ARKAS Bridge <versi>

Tulis ringkasan perubahan versi ini di sini. Salin file ini menjadi
`docs/rilis/vX.Y.Z.md` sebelum membuat tag rilis agar catatan rilis tampil
di GitHub Releases.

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
