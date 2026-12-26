# ARKAS Bridge

[![GitHub Release](https://img.shields.io/github/v/release/jimbling/Sinau-ARKAS?display_name=tag&sort=semver)](https://github.com/jimbling/Sinau-ARKAS/releases/latest)
[![Build Windows Release](https://github.com/jimbling/Sinau-ARKAS/actions/workflows/build-release.yml/badge.svg)](https://github.com/jimbling/Sinau-ARKAS/actions/workflows/build-release.yml)

Aplikasi web lokal untuk satu sekolah yang menjembatani data **ARKAS** (dibaca **read-only**) ke database **PostgreSQL** milik sendiri (`arkas_bridge`):

- **Sync ARKAS** lewat tombol: menyalin snapshot `arkas.db` (+ `-wal`/`-shm`) ke folder sementara, membaca salinannya, lalu membandingkan dengan data lokal. Bila sama → tidak ada perubahan; bila berubah → tampilkan ringkasan dan minta konfirmasi sebelum mengaktifkan versi anggaran baru.
- **7 kelompok belanja**: PAKAI HABIS, JASA, PERALATAN & MESIN, ASET TETAP LAINNYA, HONORARIUM, PEMELIHARAAN, PERJALANAN DINAS (pemetaan otomatis mengikuti aturan resmi ARKAS + bisa override manual per kode rekening).
- **Hard-block pagu**: realisasi kelompok yang melebihi pagu **memblokir simpan** transaksi lokal/edit dan perubahan mapping (transaksi DB + row lock `SELECT ... FOR UPDATE`).
- **Versi anggaran** AWAL / PERGESERAN / PERUBAHAN dibaca dari ARKAS. Untuk tahun 2027+: versi terbaru yang **sudah disahkan** diutamakan; bila belum ada yang disahkan (masa review/uji coba), versi terbaru tetap dipakai dan ditandai belum disahkan. Versi lama otomatis nonaktif menjadi riwayat. Pergeseran lintas kelompok di sumber ditandai sebagai **anomali** (data tetap diimpor apa adanya).
- **Rekap pagu vs realisasi** per tahun, sumber dana, dan kelompok.
- **Cetak BEND26** (F4/Folio portrait 216×330 mm, 2 slip transaksi per halaman — atas & bawah) lewat pratinjau cetak browser atau PDF otomatis (Edge/Chrome via Playwright).
- **Rekonsiliasi** (menu **Anggaran**): Form Rekapitulasi BOS, BA Rekonsiliasi, dan BAP Pemeriksaan Kas + Register untuk bulanan maupun **Rekonsiliasi Akhir Tahun**, semuanya F4 216×330 mm dengan pratinjau PDF di halaman, data otomatis dari BKU/transaksi, serta penyesuaian manual per periode (lihat §7a).
- **Akun & hak akses**: akun pertama dibuat lewat wizard persiapan awal (`/mulai/`) pada aplikasi terpaket, atau `manage.py buat_pengguna` pada instalasi source; selanjutnya Administrator dapat menambah, mengubah, menonaktifkan akun, dan mereset kata sandi lewat menu **Kelola Akun** (`/akun/kelola/`), sedangkan setiap pengguna dapat mengganti nama, email, dan kata sandi sendiri di **Akun Saya** (`/akun/`).
- **Perencanaan (PBD)**: unggah Rapor Pendidikan, analisa otomatis indikator/prioritas, lalu generate **RKT/RKAS & RKJM** dalam format Word dan PDF pratinjau, dengan penyesuaian manual program, anggaran, dan sumber pembiayaan.

> **Aturan mutlak:** folder `C:\Program Files\ARKAS` dan database `%APPDATA%\Arkas\arkas.db` **tidak pernah ditulis**. Aplikasi hanya menyalin file DB ke `snapshots\` sementara, membukanya read-only di salinan, lalu menghapus salinan tersebut.

> **Disclaimer:** ARKAS Bridge adalah **alat bantu independen** — seperti lembar kerja/Excel manual yang diotomatiskan menjadi web app lokal — untuk membantu penatausahaan keuangan sekolah. Aplikasi ini **bukan aplikasi resmi** Kemendikdasmen/Kemendikbudristek, bukan bagian dari ARKAS, dan **tidak berafiliasi dengan atau didukung oleh** pengembang/pemilik ARKAS. ARKAS tetap menjadi aplikasi dan sumber resmi untuk penganggaran serta pelaporan BOSP. ARKAS Bridge hanya membaca salinan `arkas.db` secara read-only dan tidak mengubah aplikasi maupun database ARKAS.

---

## Perencanaan (PBD): RKT/RKAS & RKJM dari Rapor Pendidikan

Modul **Perencanaan (PBD)** memungkinkan sekolah mengunggah **Rapor Pendidikan** (`.xlsx`) per satuan pendidikan. Identitas sekolah, visi, misi, dan data profil cukup disimpan sekali, lalu dipakai ulang untuk penyusunan dokumen pada tahun berikutnya.

Sistem menganalisis indikator, prioritas, akar masalah, dan tren antar tahun secara otomatis, kemudian menyusun **RKT/RKAS** serta **RKJM** lengkap dengan penanda sumber pembiayaan (BOS, Non-BOS, atau belum ditentukan). Proses analisis berjalan deterministik secara offline; AI hanya opsional untuk memperkaya narasi.

Hasilnya dapat ditinjau melalui **pratinjau PDF** sebelum mengunduh Word, lalu diunduh dalam format **Word, PDF, dan Excel**. Program, anggaran, sumber dana, serta visi/misi dapat disesuaikan manual di sistem; setiap perubahan disimpan berversi dan dapat dievaluasi. Panduan lengkap ada di [`docs/PERENCANAAN_PBD.md`](docs/PERENCANAAN_PBD.md).

---

## Tangkapan layar

| Dashboard | Sinkronisasi ARKAS |
|:---:|:---:|
| [![Dashboard ARKAS Bridge](docs/screenshoot/dashboard.jpg)](docs/screenshoot/dashboard.jpg) | [![Sinkronisasi ARKAS](docs/screenshoot/sync.jpg)](docs/screenshoot/sync.jpg) |
| **BKU bulanan** | **Rekonsiliasi & pratinjau PDF** |
| [![BKU bulanan](docs/screenshoot/bku.jpg)](docs/screenshoot/bku.jpg) | [![Rekonsiliasi & pratinjau PDF](docs/screenshoot/rekonsiliasi.jpg)](docs/screenshoot/rekonsiliasi.jpg) |

<details>
<summary><strong>Rekapitulasi pagu &amp; realisasi</strong> (klik untuk membuka)</summary>

<img src="docs/screenshoot/rekapitulasi.jpg" width="620" alt="Rekapitulasi pagu dan realisasi">

</details>

<details>
<summary><strong>Pagu &amp; versi anggaran</strong> (klik untuk membuka)</summary>

<img src="docs/screenshoot/versi.jpg" width="420" alt="Pagu dan versi anggaran">

</details>

---

## 0. Unduhan & pemasangan cepat (pengguna Windows)

Unduh rilis terbaru di halaman **[GitHub Releases](https://github.com/jimbling/Sinau-ARKAS/releases)**:

| Berkas | Kegunaan |
|---|---|
| `ARKAS-Bridge-Setup-<versi>.exe` | Installer per-user (tanpa admin): Next → Next → Finish |
| `ARKAS-Bridge-Portable-<versi>.zip` | Versi portable: ekstrak lalu jalankan `ARKASBridge.exe` |
| `SHA256SUMS.txt` | Checksum SHA-256 berkas rilis |

**Tidak perlu memasang Python, PostgreSQL, pgAdmin, atau aplikasi ARKAS.** Yang perlu disiapkan hanya:

1. Windows 10/11 64-bit + Microsoft Edge (bawaan Windows) untuk cetak PDF.
2. File **`arkas.db`** hasil salinan/instalasi ARKAS.
3. Kunci dekripsi ARKAS (**`ARKAS_DB_KEY`**), diminta kepada admin/pengelola ARKAS sekolah atau disalin dari `.env` instalasi ARKAS Bridge lama.

Langkah setelah double-click installer:

1. Klik **Next → Next → Finish**. Aplikasi berjalan di tray dan membuka browser.
   > Installer belum ditandatangani sertifikat komersial; bila SmartScreen muncul, pilih **More info → Run anyway**.
2. Wizard **Persiapan Awal**: buat akun Admin, pilih file `arkas.db` (ada tombol **Cari file...**), isi kunci ARKAS, lalu **Simpan & Lanjutkan**.
3. Periksa ringkasan **Sinkronisasi ARKAS** → **Konfirmasi & Terapkan**. Selesai.

Catatan pemakaian:

- **Port web** default `http://127.0.0.1:2667`. Bila port itu sedang dipakai aplikasi lain, ARKAS Bridge otomatis memilih port bebas berikutnya dan membuka alamat yang benar.
- **Data aplikasi** (database PostgreSQL, cadangan, log) disimpan di `%LOCALAPPDATA%\ARKAS Bridge` (installed) atau folder `data\` (portable) dan **tidak dihapus saat uninstall**. Klik kanan ikon tray → **Keluar** sebelum uninstall/upgrade.
- **Komputer tanpa ARKAS**: saat ada Pergeseran/Perubahan atau transaksi baru di ARKAS, salin ulang `arkas.db` (+ `-wal`/`-shm` bila ada) dari komputer sumber, timpa file di PC ARKAS Bridge, lalu klik **Sinkronisasi ARKAS**.
- **Koneksi ARKAS** (lokasi file + kunci) juga dapat diubah di menu **Pengaturan**.
- Ikon tray menyediakan **Buka ARKAS Bridge**, **Cadangkan Database**, **Buka Folder Data/Log**, dan **Keluar**.
- Panduan build & rilis pengembang: [`docs/PANDUAN-BUILD.md`](docs/PANDUAN-BUILD.md).

---

## 1. Prasyarat (Windows native — dari source/pengembang)

> Bagian 1–12 di bawah untuk menjalankan/mengembangkan dari kode sumber. Pengguna akhir cukup memakai installer/portable di bagian 0.

- Python 3.13 atau lebih baru (64-bit, mis. 3.13/3.14) + `py` launcher
- PostgreSQL 17 (service berjalan di `127.0.0.1:5432`), database `arkas_bridge` dan role `arkas_bridge` sudah dibuat
- **File database ARKAS (`arkas.db`) + `ARKAS_DB_KEY`** dari ARKAS: pakai `%APPDATA%\Arkas\arkas.db` bila ARKAS terpasang di komputer ini, atau salin `arkas.db` dari komputer lain lalu atur `ARKAS_DB_DIR`/`ARKAS_DB_FILE`. Aplikasi ARKAS desktop tidak wajib terinstal di sini; tanpa ARKAS, data diperbarui dengan menyalin ulang `arkas.db`
- Git for Windows (untuk clone/update)
- Microsoft Edge (untuk pembuatan PDF BEND26; atau Chrome dengan mengubah `BEND26_BROWSER_CHANNEL`)

> **Instalasi di komputer baru (clone dari GitHub):** ikuti panduan langkah demi langkah di **[`PANDUAN-INSTALASI.md`](PANDUAN-INSTALASI.md)**. Ringkasnya: `git clone` → `siapkan.bat` → isi `.env` → `siapkan.bat` lagi → `jalankan.bat`.

## 2. Instalasi

Dari folder proyek `C:\arkas-bridge`:

```powershell
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Atau jalankan **`siapkan.bat`** (membuat `.venv`, memasang dependensi, menyiapkan `.env`, lalu menjalankan pemeriksaan lingkungan):

```powershell
.venv\Scripts\python.exe manage.py periksa_lingkungan
```

`periksa_lingkungan` memeriksa Python, isi `.env`, paket, `sqlite3.dll` SQLite3 Multiple Ciphers (format SQLCipher), PostgreSQL + migrasi, file & dekripsi database ARKAS, folder snapshot, dan browser PDF (read-only, tanpa mengubah data). Bila Playwright belum punya driver browser: aplikasi memakai Edge yang sudah terpasang (`BEND26_BROWSER_CHANNEL=msedge`), jadi tidak perlu mengunduh Chromium.

## 3. Konfigurasi `.env`

File `.env` sudah berisi kredensial. Jangan pernah menampilkan, menyalin, atau meng-commit file ini.

| Kunci | Keterangan |
|---|---|
| `DJANGO_SECRET_KEY` | string acak panjang, wajib diganti dari contoh |
| `DJANGO_DEBUG` | `0` untuk pemakaian normal |
| `DJANGO_ALLOWED_HOSTS` | host yang diizinkan, pisahkan koma (mis. `127.0.0.1,localhost,arkas-bridge.local`) |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | koneksi PostgreSQL lokal `arkas_bridge` |
| `ARKAS_DB_DIR` | opsional; kosong = `%APPDATA%\Arkas` |
| `ARKAS_DB_KEY` | kunci dekripsi DB ARKAS (statis) |
| `BEND26_BROWSER_CHANNEL` | `msedge` / `chrome` / kosong (otomatis) |

Contoh lengkap ada di `.env.example`.

## 4. Menjalankan aplikasi

- Cara tercepat untuk pengguna akhir: pakai **installer** atau **portable ZIP** dari GitHub Releases (lihat bagian 0 di atas) — tanpa Python/PostgreSQL.
- Cara termudah dari source: klik dua kali **`jalankan.bat`** (migrasi + collectstatic + Waitress di `http://127.0.0.1:8000`).

Atau manual:

```powershell
.venv\Scripts\python.exe manage.py migrate
.venv\Scripts\python.exe manage.py collectstatic --noinput
.venv\Scripts\waitress-serve.exe --listen=127.0.0.1:8000 config.wsgi:application
```

Agar bisa diakses komputer lain di LAN, ganti `--listen=127.0.0.1:8000` menjadi `--listen=0.0.0.0:8000`, tambahkan IP/hostname server ke `DJANGO_ALLOWED_HOSTS`, dan pastikan firewall Windows mengizinkan port 8000 (hanya untuk jaringan sekolah). Aplikasi tidak memakai HTTPS bawaan; untuk akses jarak jauh gunakan reverse proxy HTTPS (mis. Caddy/IIS) dan isi `DJANGO_CSRF_TRUSTED_ORIGINS`.

## 5. Akun & hak akses (RBAC)

Semua halaman wajib login (`/masuk/`, keluar via tombol di pojok kiri bawah sidebar).

| Peran | Hak |
|---|---|
| **Admin** (`admin`, superuser) | Semua hak + Django admin (`/admin/`) + kelola akun pengguna |
| **Bendahara** (`bendahara`) | Sync ARKAS, ubah/hapus mapping, simpan/ubah/hapus transaksi lokal, tandai anomali, pengaturan, cetak, buat/ubah/hapus periode rekonsiliasi beserta penyesuaian manualnya |
| **Pimpinan** (`pimpinan`) | Hanya melihat dashboard, pagu, transaksi, mapping, anomali, cetak, audit, serta melihat/mengunduh dokumen rekonsiliasi |

### 5.1 Bootstrap lewat command line (akun pertama)

Buat pengguna:

```powershell
.venv\Scripts\python.exe manage.py buat_pengguna --username bendahara --nama "Rekha Dwi Kusuma W" --peran bendahara
.venv\Scripts\python.exe manage.py buat_pengguna --username pimpinan --nama "Kepala Sekolah" --peran pimpinan
.venv\Scripts\python.exe manage.py buat_pengguna --username admin --nama "Administrator" --peran admin
```

Kata sandi diminta secara interaktif (minimal 8 karakter). Tambahkan `--ubah` untuk memperbarui pengguna yang sudah ada. Pada aplikasi terpaket (installer/portable), akun Admin pertama dibuat lewat wizard `/mulai/`; pada instalasi source, CLI ini tetap tersedia.

### 5.2 Kelola akun lewat web

- **Akun Saya** (`/akun/`, semua peran) — kartu profil di sidebar juga mengarah ke halaman ini:
  - ganti **nama lengkap** dan **email** sendiri (email tidak dipakai untuk login; tidak boleh sama dengan email akun lain);
  - ganti **kata sandi** sendiri dengan memasukkan kata sandi saat ini, lalu sandi baru + ulangi. Sesi login saat ini tetap aktif, sesi di perangkat lain otomatis berakhir.
- **Kelola Akun** (`/akun/kelola/`, menu hanya tampil untuk **Admin**):
  - daftar akun: nama, username, email, peran, status Aktif/Nonaktif, terakhir masuk;
  - **Tambah Akun** (username, nama, email, peran, kata sandi awal);
  - **Ubah** nama, email, peran (Admin/Bendahara/Pimpinan), dan status aktif;
  - **Reset Sandi** pengguna lain tanpa perlu mengetahui sandi lamanya (pengguna akan keluar dari sesi lama).
- Pengamanan: username tidak diubah; akun tidak dihapus melainkan dinonaktifkan agar jejak audit tetap utuh; Admin tidak dapat menurunkan peran atau menonaktifkan akunnya sendiri dari form Ubah (mencegah terkunci dari sistem).
- Validasi sandi memakai aturan Django (`AUTH_PASSWORD_VALIDATORS`): minimal 8 karakter, tidak seluruhnya angka, tidak terlalu umum, dan tidak terlalu mirip nama/username/email.
- Semua perubahan akun tercatat di Audit Log: `AKUN_UBAH`, `AKUN_SANDI`, `PENGGUNA_TAMBAH`, `PENGGUNA_UBAH`, `PENGGUNA_SANDI` (tanpa pernah menyimpan kata sandi).

## 5a. Tampilan, mode gelap, dan navigasi
- Seluruh halaman mendukung **light mode dan dark mode** secara penuh; pilihan tersimpan di `localStorage` browser. Tema awal mengikuti preferensi sistem, dan dapat diubah lewat sakelar **Mode Gelap** di bagian bawah sidebar atau di halaman masuk.
- Sidebar mengikuti acuan desain `acuan/dashboard.png` (file referensi lokal yang tidak ikut di-commit): kartu profil pengguna, ikon navigasi, item aktif dengan aksen warna utama, sakelar mode gelap, tombol keluar, serta tombol **perkecil/perbesar sidebar** menjadi rail ikon.
- Di layar mobile sidebar menjadi **drawer** dengan tombol menu, backdrop, tutup lewat overlay/tombol X/Escape.
- Scroll dibuat modern: progress baca di bagian atas halaman, topbar sticky dengan efek blur, scrollbar tipis mengikuti tema, dan tombol kembali ke atas setelah menggulir. Preferensi `prefers-reduced-motion` dihormati (tanpa scroll halus/animasi).
- Ikon navigasi dan aksi memakai SVG inline lokal (tanpa CDN) sehingga aplikasi tetap siap offline. Komposisi warna tetap memakai palet arkas-bridge: hijau utama, aksen sukses/peringatan/bahaya/informasi, serta versi ungu untuk perubahan anggaran.
- Cetak BEND26 dan Cetak BKU tetap memakai lembar putih formal; tema gelap tidak mengubah isi cetak.

## 6. Sinkronisasi ARKAS

**Lewat web** (peran Admin/Bendahara): buka menu **Sinkronisasi ARKAS** → klik **Mulai Sync**. Bila ada perubahan, aplikasi menampilkan daftar versi anggaran baru/berubah, transaksi baru/berubah/dihapus, dan anomali; klik **Konfirmasi & Terapkan** untuk mengaktifkan. Bila ARKAS belum ditutup/sedang menulis, penyalinan snapshot tetap aman (memakai WAL/SHM); sebaiknya tutup ARKAS atau tunggu proses simpan selesai agar snapshot konsisten.

**Lewat CLI**:

```powershell
.venv\Scripts\python.exe manage.py sync_arkas             # deteksi perubahan saja
.venv\Scripts\python.exe manage.py sync_arkas --terapkan  # deteksi lalu terapkan
.venv\Scripts\python.exe manage.py sync_arkas --json      # ringkasan JSON
```

Catatan penting:

- Hanya baris `soft_delete=0` yang diimpor. Transaksi ARKAS yang diambil adalah BKU `BNU`/`BPU` root dengan saldo > 0.
- Impor sync bersifat **mirror apa adanya** (tidak terkena hard-block) karena ARKAS adalah sumber kebenaran; pergeseran lintas kelompok diimpor dan ditandai **anomali** (menu **Anomali Impor**).
- Transaksi lokal (menu **Penatausahaan** `/bku/`) dan override mapping **terkena hard-block pagu**: bila realisasi kelompok akan melebihi pagu, penyimpanan ditolak.
- Pagu pembanding hard-block = pagu versi aktif per tahun + sumber dana + kelompok; realisasi dihitung lintas semua versi anggaran.
- Rincian RAPBS bulanan ARKAS (`rapbs_periode`, `id_periode` 81..92 = Januari..Desember) ikut diimpor dan disinkronkan tanpa menghapus ID yang masih sama, termasuk nama rekening ARKAS (`ref_rekening.rekening`) sebagai label induk. Baris `rapbs_periode` yang masih direferensikan transaksi tidak dihapus saat sync.
- Pada ringkasan sebelum konfirmasi, versi baru 2027+ ditampilkan perbandingannya dengan versi induk: selisih pagu 7 kelompok, perubahan nominal per bulan + kode rekening, detail item berubah/baru/dihapus, dampak ke realisasi berjalan, serta peringatan bila pagu baru lebih kecil dari realisasi atau transaksi belum menemukan padanan RAPBS.

## 6a. Alur BKU bulanan (mulai tahun anggaran 2027)

- Setiap tahun anggaran ≥ 2027 memiliki periode BKU per bulan: **BELUM → BUKA → TUTUP**. Hanya satu bulan yang berstatus **BUKA** dalam setahun; Januari dimulai **BUKA**.
- **Tambah BKU** hanya bisa pada bulan aktif, dengan tanggal di bulan tersebut. Bulan berikutnya baru terbuka setelah klik **Tutup Buku** di bulan aktif.
- **Edit/hapus BKU pada bulan yang sudah TUTUP** otomatis membuka kembali bulan tersebut dan menonaktifkan bulan lain yang sedang aktif (status menjadi **TUTUP**); melihat/mengubah bulan itu lewat tombol **Buka** juga tersedia dengan aturan yang sama.
- BKU belanja (**BPU**) wajib memilih **anggaran induk** dari **bulan transaksi atau bulan sebelumnya**. Pilihan di form dikelompokkan per **(bulan, kode rekening)** memakai nama rekening ARKAS; detail barang (mis. Kertas HVS, Pembersih) tidak ditampilkan terpisah dan jumlahnya digabung sehingga total tiap bulan tetap sama. Kode rekening harus sudah terpetakan ke salah satu 7 kelompok pagu (override mapping didahulukan dari aturan otomatis); badge kelompok pagu ditampilkan di form dan daftar BKU. Kode rekening yang belum terpetakan ditolak.
- **Pengendalian anggaran induk**: realisasi BPU dihitung per **(bulan, kode rekening)** anggaran induk. Pilihan yang anggarannya sudah habis (sisa ≤ 0) **tidak ditampilkan lagi** di form Tambah BKU; sisa anggaran induk ditampilkan pada label pilihan, nilai otomatis diisi sebesar sisa, dan simpan ditolak bila melebihi sisa (termasuk saat edit, transaksi yang sedang diedit dikecualikan dari hitungan terpakai).
- Setiap input/ubah BKU memiliki **kriteria pembayaran wajib: Tunai, SIPLah, atau Ekstrakurikuler** (hanya tiga pilihan tersebut). Kriteria disimpan di transaksi lokal, dapat diubah pada transaksi ARKAS tanpa tertimpa sync, dan ditampilkan di daftar BKU serta pemilih Cetak BEND26.
- Rekap bulanan menampilkan **Pagu Anggaran** (jumlah RAPBS terpetakan), **Pagu Realisasi**, dan sisa; total setahun sama dengan rekap tahunan di Dashboard. Tahun 2024–2026 tetap menjadi arsip ARKAS (tidak dipakai untuk alur BKU baru).
- **Menu `/bku` (Penatausahaan)**: pilihan tahun memuat 2027+ sebagai alur BKU lokal dan 2024–2026 sebagai **arsip ARKAS read-only**. Tahun aktif 2027+ menampilkan badge versi anggaran aktif (AWAL/PERGESERAN/PERUBAHAN, disahkan/belum disahkan/uji coba). Bila besok ARKAS membawa versi baru, badge dan pilihan RAPBS/pagu mengikuti versi aktif setelah sync; versi lama menjadi riwayat.
- Memilih tahun arsip 2024–2026 di `/bku` hanya menampilkan gambaran read-only: ringkasan pagu/realisasi arsip dan kartu bulanan, tanpa tombol tambah BKU/penerimaan dana, tanpa periode BKU baru, dan tanpa perubahan data ARKAS. Link **Rekapitulasi** dan **Pagu & Versi** tersedia untuk detail arsip.

## 6b. Penatausahaan BKU bulanan lengkap (Bank/Tunai, transfer, setoran, tutup buku)

Menu **Penatausahaan** (`/bku/`) menampilkan rekap 12 bulan per sumber dana (status Aktif/Ditutup/Belum) tanpa rincian transaksi; rincian baru terbuka setelah memilih bulan yang dituju. Tombol **Tambah Penerimaan Dana** berada di bagian atas halaman awal dalam bentuk modal untuk bulan aktif, sedangkan **Tarik Tunai**, **Belanja**, **Setoran**, dan **Tutup Buku** berada di rincian bulan terpilih:

- **Saldo awal**: Januari/awal tahun diisi manual (**Saldo Bank/Non Tunai** dan **Saldo Kas Tunai**). Bulan berikutnya otomatis memakai saldo akhir snapshot tutup buku bulan sebelumnya.
- **Pos kas otomatis dari kriteria pembayaran**: **SIPLah → Bank/Non Tunai**; **Tunai** dan **Ekstrakurikuler → Kas Tunai**. Tidak perlu memilih pos manual.
- **Tombol entri per jenis**: `+ Belanja (BPU)` (RAPBS induk & hard-block pagu tetap berlaku), `+ Terima Dana Pusat` (hanya modal di halaman awal Penatausahaan untuk bulan aktif), `Tarik Tunai` (modal di rincian bulan), dan `+ Setor Pajak/SIPLah`.
- **Terima Dana dari Pusat** memakai form khusus (bukan form BKU biasa): hanya tanggal dana diterima, tanggal transfer dari pusat, tahap penerimaan (**Tahap 1 / Tahap 2** dalam satu tahun), nominal, serta no. bukti/keterangan opsional. Seluruhnya **non tunai (Bank / Non Tunai)**, tanpa RAPBS/kelompok sehingga **tidak dihitung sebagai realisasi/pagu** dan tidak masuk BEND26. Tahap yang sama tidak dapat dicatat dua kali untuk tahun/sumber dana yang sama.
- **Tarik Tunai** bukan transaksi belanja biasa: dicatat sekali (tanggal ambil, no. bukti opsional, jumlah) dan otomatis membuat dua baris BKU: **Tarik Tunai** (pengeluaran pos Bank) dan **Pergeseran Uang di Bank** (penerimaan pos Kas Tunai). Saldo total tidak berubah; kedua baris selalu diubah/dihapus bersama; **tidak dihitung sebagai realisasi/pagu** dan tidak masuk BEND26.
- **Validasi Tarik Tunai**: tanggal tidak boleh sebelum **Terima Dana dari Pusat** (penerimaan pertama pada atau sebelum tanggal Tarik Tunai), dan jumlah tidak boleh melebihi saldo Bank yang tersedia pada tanggal tersebut. Mengubah tanggal Terima Dana menjadi melewati Tarik Tunai, atau menghapus Terima Dana yang membuat Tarik Tunai menjadi sebelum dana diterima, akan ditolak.
- **Setor Pajak/SIPLah** (mis. Terima/Setor PPh 21/23, Terima/Setor SIPLah) dicatat sebagai entri tersendiri; **tidak dihitung sebagai realisasi belanja/pagu** dan tidak masuk BEND26.
- **Pajak dipungut (BEND26)**: saat entri Belanja (BPU), pajak dihitung otomatis dari kode rekening anggaran induk dan nilai bruto: makanan/minuman (`5.1.02.01.01.0052`, `5.1.02.01.01.0055`) → **PPh 23 2% + PHR/pajak daerah 8%**; honorarium (`5.1.02.02.01.0001`–`0013`) → **PPh 21 2,5%**; pemeliharaan (`5.1.02.03*`) → **PPh 23 2%**; kode lain (termasuk Jasa Tenaga Ahli) → 0. Tersedia opsi **hitung otomatis/manual** di form; nominal disimpan di transaksi (tidak mengurangi saldo BKU/realisasi/pagu) dan mengisi kotak **“Telah dipungut”** pada BEND26. Transaksi lama/arsip tidak dihitung ulang.
- **Pengendalian saldo**: simpan/edit/hapus ditolak bila menyebabkan saldo Bank atau Kas Tunai minus (mis. belanja tunai melebihi uang tunai, atau Tarik Tunai melebihi saldo Bank).
- **Tabel buku kas** menampilkan saldo berjalan per baris (total, Bank, Tunai) seperti format BKU ARKAS.
- **Tutup Buku** menyimpan snapshot **Saldo Bank**, **Saldo Kas Tunai**, **Jumlah**, tanggal tutup, serta nama/NIP Kepala Sekolah & Bendahara; saldo awal bulan berikutnya dibuat otomatis. Tutup buku ditolak bila saldo awal belum ada atau saldo pos masih minus.
- **Buka kembali/edit/hapus** pada bulan yang sudah ditutup akan membuka bulan tersebut, menghapus snapshot penutupan bulan itu dan bulan sesudahnya, serta menghapus saldo awal otomatis yang sudah tidak valid; bulan-bulan setelahnya perlu ditutup ulang agar saldo awalnya terkoreksi.
- **Cetak BKU** (`/bku/<tahun>/<bulan>/cetak/`) menampilkan format buku kas bulanan lengkap (identitas sekolah, saldo awal Bank/Tunai, rincian penerimaan/pengeluaran/saldo berjalan, blok tutup buku, dan kolom tanda tangan) siap dicetak/disimpan PDF dengan Ctrl+P.
- Menu **Rekapitulasi** (`/transaksi/`) bersifat baca saja dan menampilkan **7 Pagu Anggaran** (PAKAI HABIS, JASA, PERALATAN & MESIN, ASET TETAP LAINNYA, HONORARIUM, PEMELIHARAAN, PERJALANAN DINAS) beserta realisasi, sisa pagu, dan serapan. Filter **Bulan** menampilkan realisasi bulan tersebut (pagu tahunan tetap terlihat, sisa dihitung s.d. bulan terpilih); pilihan **Setahun penuh** menampilkan rekap tahunan. Rincian belanja terealisasi di bawahnya dikelompokkan per kategori lengkap dengan tanggal, kode rekening, nama rekening RAPBS, uraian, dan nilai sehingga mudah diperiksa; daftar transaksi umum dan blok jumlah transaksi sudah dihapus. Kategori selalu mengikuti kode rekening anggaran induk (bukan uraian bebas), dan semua entri/perubahan BKU dilakukan di menu **Penatausahaan**. Data ARKAS lama tidak perlu dipetakan pos kasnya (pos ditentukan saat entri lewat kriteria pembayaran).

## 6c. Penanganan versi baru RKAS (AWAL / PERGESERAN / PERUBAHAN) — 2027+

arkas-bridge **tidak membuat atau memproses** pergeseran/perubahan. Bridge hanya menyelaraskan data hasil baca ARKAS dengan realisasi yang sudah tercatat.

1. **Versi aktif (khusus 2027+)**
   - Utamakan versi terbaru yang **sudah disahkan** (`is_approve=1`).
   - Jika belum ada versi yang disahkan (mis. 2027 masih masa review dinas), versi terbaru yang tersedia dipakai sebagai **mode uji coba** dan ditandai "belum disahkan".
   - Bila sudah ada versi disahkan lalu muncul draft yang belum disahkan, versi disahkan tetap aktif; draft hanya tampil sebagai calon perubahan (nonaktif).
   - Versi baru yang aktif otomatis menonaktifkan versi lama (`is_terkini=False`, menjadi riwayat). Audit log mencatat `VERSI_AKTIF` berisi versi lama → versi baru.
   - Tahun arsip 2024–2026 tidak dihitung ulang / tidak dibuat perbandingan baru.
2. **Realisasi tetap utuh dan tetap terhitung**
   - `Transaksi.rapbs_bulan` menyimpan bulan anggaran RAPBS yang dipakai transaksi.
   - Pemakaian anggaran induk dihitung lintas versi dengan kunci **`(tahun, sumber dana, bulan RAPBS, kode rekening)`**, bukan ID baris RAPBS ARKAS, karena setiap versi ARKAS membuat ID `rapbs` / `rapbs_periode` baru.
   - Transaksi lama tidak diubah sync (saldo, kelompok, tanggal, uraian, pajak, teks BEND26, relasi RAPBS asal untuk riwayat tetap utuh). Realisasi lama tetap mengurangi item yang sama di versi baru.
   - Transaksi BPU baru hanya memakai RAPBS dari versi aktif; service menolak RAPBS dari versi nonaktif.
   - Saat transaksi lama diedit, RAPBS diarahkan ke padanan di versi aktif (kunci bulan + kode rekening). Bila tidak ada padanan, halaman edit menampilkan peringatan **Perlu dicek** dan pengguna harus memilih anggaran induk versi aktif.
3. **PERGESERAN vs PERUBAHAN**
   - Cara ARKAS mencatat versi (difikasi kode ARKAS + data `anggaran`): `is_revisi` memakai **pita kelipatan 100**.
     - `is_revisi = 0` → **AWAL**.
     - `is_revisi = 1..99` → **PERGESERAN ke-N** dari AWAL; boleh berulang kali, hanya setelah AWAL disahkan Dinas (`is_approve=1`); kuota `count_allow_pergeseran`.
     - `is_revisi = 100, 200, ...` → **PERUBAHAN ke-M**; biasanya baru sekitar September (setelan `month_perubahan`), butuh periode BKU selesai (`PerubahanPeriodeBkuNotDoneYet`) dan kuota `count_allow_perubahan`.
     - `is_revisi = 101..199, 201..299, ...` → **PERGESERAN ke-N dari Perubahan ke-M** (pergeseran di atas RKAS hasil Perubahan).
   - Contoh: `is_revisi = 102` berarti **PERGESERAN ke-2 dari Perubahan ke-1**, bukan pergeseran ke-2 dari AWAL.
   - `PERGESERAN` seharusnya tidak mengubah pagu kelompok. Bila sumber ARKAS menunjukkan perubahan pagu, bridge memberi peringatan "Perlu dicek di ARKAS" tetapi tetap mengimpor apa adanya.
   - `PERUBAHAN` boleh mengubah pagu lintas kelompok; perubahannya ditampilkan sebagai catatan informasi.
   - Bila pagu baru lebih kecil dari realisasi berjalan (atau anggaran item baru lebih kecil dari realisasi item), bridge memberi peringatan; realisasi lama tetap tercatat dan hard-block tetap mencegah realisasi baru melebihi pagu.
4. **Tampilan**
   - **Sinkronisasi**: ringkasan versi aktif setelah sync + kartu perbandingan tiap versi baru/berubah (pagu, item, dampak realisasi, peringatan, transaksi tanpa padanan) sebelum konfirmasi.
   - **Pagu & Versi → Detail Versi**: label **Aktif** vs **Riwayat (nonaktif)** vs **Calon perubahan (belum disahkan, nonaktif)** + kartu perbandingan dengan versi induk.
   - **Form belanja/ubah BKU**: badge versi aktif yang dipakai (termasuk penanda "Belum disahkan · uji coba 2027").
   - **Rekapitulasi**: tetap memakai versi aktif + seluruh realisasi tersimpan.

## 7. Cetak BEND26

Menu **Cetak BEND26** → pilih tahun/bulan/sumber/kelompok/kriteria pembayaran → centang transaksi (hanya BKU `BPU`) → **Pratinjau & Cetak** (satu halaman F4/Folio portrait 216×330 mm berisi 2 slip, atas dan bawah) → tombol **Cetak** (Ctrl+P, pilih Simpan sebagai PDF) atau **Unduh PDF**. Daftar menandai transaksi **Belum dicetak**, **Cetak diminta · N×**, atau **Cetak ulang · N×**, disertai waktu terakhir. Hitungan bertambah setiap kali dialog cetak browser diminta atau PDF otomatis berhasil dibuat; mencatat permintaan cetak, bukan memastikan printer fisik menyelesaikan pencetakan. Data BEND26 **hanya diambil dari BKU yang sudah di entri** (tidak ada entri manual BEND26 terpisah). Teks otomatis BEND26 mengikuti pola ARKAS; teks khusus, BKP, dan kriteria pembayaran dapat disunting per transaksi di form ubah transaksi (tidak tertimpa sync). Keterangan lampiran pada BEND26 mengikuti kriteria pembayaran: **Tunai → `(Nota Terlampir)`**, **SIPLah → `(Surat Pesanan Terlampir)`**, **Ekstrakurikuler → `(Daftar Penerimaan Terlampir)`** (berlaku juga bila teks BEND26 disunting). Nama penjabat penandatangan mengikuti tabel penjabat per tahun dari ARKAS.

Setiap BKU memiliki dua tanggal: **tanggal pencatatan BKU** (wajib, saat dana tunai/non tunai tersedia; menentukan bulan aktif, rekap, dan tanggal bawah BEND26) dan **tanggal kegiatan/transaksi nyata** (opsional, boleh lebih awal bila kegiatan sudah berjalan sebelum dana tersedia; dipakai pada kalimat uraian BEND26 “... pada tanggal ...”). Bila tanggal kegiatan kosong, tanggal pencatatan dipakai untuk keduanya.

## 7a. Rekonsiliasi bulanan & akhir tahun

Menu **Anggaran → Rekonsiliasi** (`/rekon/`) membuat dan mencetak dokumen rekonsiliasi dana BOS dari data transaksi yang sudah ada (tidak di-hardcode), dengan penyesuaian manual bila kondisi lapangan berbeda.

- **Jenis dokumen** (semua kertas **F4 / Folio 216×330 mm**, putih formal, tidak terpengaruh mode gelap):
  - **Form Rekapitulasi BOS** (`rekap`, 1 halaman) — saldo awal, penerimaan BOS Reguler & Kinerja, total pendapatan, realisasi per kelompok belanja, saldo akhir, dan tanda tangan Kepala Sekolah + Bendahara BOS.
  - **BA Rekonsiliasi** (`ba`, 1 halaman) — saldo awal bank/tunai, mutasi penambahan (salur dana, bunga bank), mutasi pengurangan (operasional, modal peralatan mesin, modal aset tetap lainnya), saldo akhir, kolom catatan, dan blok tanda tangan Petugas Rekon/Menyetujui.
  - **BAP Pemeriksaan Kas** (`bap`, 2 halaman) — Berita Acara Pemeriksaan Kas (rincian kas tunai, SP2D, bank, materai, uang muka kerja, surat berharga, saldo BKU, selisih) dan halaman **Lampiran Register Pemeriksaan Kas** (rincian pecahan uang kertas/logam, total kas riil, saldo bank, selisih).
  - Tab **Semua** menggabungkan ketiganya menjadi satu PDF 4 halaman.
- **Periode**: pilih tahun, jenis **Bulanan** (wajib pilih bulan) atau **Tahunan (Akhir Tahun)** (bulan dikosongkan, data Januari–Desember, judul dokumen memakai “Rekonsiliasi Akhir Tahun”), dan **sumber dana** (mis. BOS Reguler). Satu kombinasi tahun + jenis + bulan + sumber dana hanya boleh ada satu periode. Form Rekapitulasi selalu menampilkan kolom Reguler dan Kinerja (BOS Kinerja dicari dari nama sumber dana).
- **Perhitungan otomatis**: saldo awal, mutasi, realisasi belanja, saldo bank/tunai, dan rincian pecahan kas dihitung dari `Transaksi`/BKU dengan aturan yang sama seperti Rekapitulasi (`rekap_tahun`): transaksi BNU/BPU berkelompok yang berjenis belanja/penerimaan dihitung sebagai realisasi, transfer tidak mengubah total tetapi memindahkan bank↔tunai, dan dana pusat/bunga non-kelompok masuk sebagai penambahan. Saldo awal bulan mengikuti saldo akhir periode sebelumnya bila data tersedia.
- **Pejabat & petugas**: Petugas Rekon 1 terisi dari nama akun yang login (dapat diubah), Petugas Rekon 2 opsional. Nama/NIP **Kepala Sekolah** dan **Bendahara** diambil dari data `PenjabTahun` ARKAS; akun pengguna dengan nama sama ditautkan otomatis bila tersedia. Tempat tanda tangan mengikuti profil sekolah.
- **Pratinjau dulu**: setelah disimpan, halaman detail menampilkan ringkasan angka, tab dokumen, dan **pratinjau PDF di dalam halaman** (iframe). Tombol **Unduh PDF** mengunduh dokumen; tombol **Buka PDF di Tab Baru** membantu bila browser tidak menampilkan PDF di iframe. Bila Playwright/Edge gagal, endpoint PDF mengembalikan pesan 503 dan dokumen tetap bisa dibuka dengan menambahkan `?format=html` lalu dicetak dari browser.
- **Penyesuaian manual (override)**: menu **Ubah / Penyesuaian** menyediakan kolom opsional untuk menimpa angka/tulisan tanpa mengubah `Transaksi` asli. Penyesuaian disimpan sebagai JSON di `RekonPeriode.penyesuaian` dan mencakup: tempat, nama/NIP KS & Bendahara, saldo/penerimaan/saldo akhir Form Rekap, realisasi per kategori Reguler/Kinerja, saldo & mutasi BA + catatan, saldo kas/bank BAP, tanggal periksa/tutup, penjelasan selisih, serta jabatan penandatangan lampiran. Kolom kosong berarti memakai hasil otomatis. Override saldo awal bank/tunai pada BA juga dipakai untuk kolom saldo awal Form Rekapitulasi sumber dana terpilih; saldo akhir mengikuti saldo awal + mutasi/penerimaan − realisasi kecuali dioverride. Rincian pecahan uang kertas/logam dihitung greedy dari saldo tunai (100.000–1.000 kertas; 1.000–100 logam) dan tetap dapat dioverride lewat kunci `bap.pecahan` pada JSON.
- **Status, hak akses, & audit**: status **Draft**/**Selesai** menandai progress rekonsiliasi (tanggal selesai tersimpan otomatis). Semua pengguna yang login dapat melihat pratinjau dan mengunduh PDF; membuat, mengubah, menghapus, dan mengisi penyesuaian hanya untuk **Admin/Bendahara**. Aksi tercatat di Audit Log: `REKON_BUAT`, `REKON_UBAH`, `REKON_HAPUS`, dan `REKON_CETAK` (hanya saat unduh `unduh=1`/`catat=1`, bukan setiap pratinjau).
- **Acuan & rencana desain**: tata letak mengikuti dokumen acuan lokal di `acuan/` (`form-rekapitulasi-bulanan.pdf`, `ba-rekon-bulanan.pdf`, `bap-bulanan.pdf`), dan rencana model/endpoint ada di `docs/rekon_plan.md`.

## 8. Cadangan & pemulihan database

```powershell
.venv\Scripts\python.exe skrip\cadangkan_db.py            # -> backup\arkas_bridge_YYYYMMDD_HHMMSS.dump
.venv\Scripts\python.exe skrip\cadangkan_db.py --folder D:\backup-arkas --simpan 30
```

Pemulihan (hati-hati, menimpa isi database aplikasi):

```powershell
$env:PGPASSWORD = "<DB_PASSWORD dari .env>"
& "C:\Program Files\PostgreSQL\17\bin\pg_restore.exe" -h 127.0.0.1 -U arkas_bridge -d arkas_bridge --clean --if-exists --no-owner "backup\arkas_bridge_YYYYMMDD_HHMMSS.dump"
Remove-Item Env:PGPASSWORD
```

Cadangkan juga `.env` di tempat aman terpisah (berisi kunci dekripsi ARKAS).

Pada aplikasi terpaket (installer/portable), menu tray **Cadangkan Database** sekaligus menjalankan `--backup` dan menyimpan hasil ke `%LOCALAPPDATA%\ARKAS Bridge\backups` (installed) atau `data\backups` (portable); 15 cadangan terbaru disimpan otomatis.

## 9. Catatan keamanan

- `.env` berisi `DB_PASSWORD` dan `ARKAS_DB_KEY`; file ini sudah masuk `.gitignore`. Batasi izin baca folder proyek (NTFS) hanya untuk akun Windows yang menjalankan aplikasi.
- Pada aplikasi terpaket, `config.json` di folder data menyimpan `secret_key`, kata sandi PostgreSQL internal, serta lokasi + kunci ARKAS. Batasi akses folder data (`%LOCALAPPDATA%\ARKAS Bridge` atau folder `data\` portable) hanya untuk akun Windows sekolah; jangan membagikan folder portable beserta folder `data\`-nya.
- Jalankan dengan `DJANGO_DEBUG=0` dan `DJANGO_ALLOWED_HOSTS` yang spesifik.
- Database ARKAS hanya dibaca melalui salinan snapshot dengan `sqlite3_open_v2` read-only; `vendor\sqlite3.dll` adalah library **SQLite3 Multiple Ciphers** (lisensi MIT, lihat `THIRD-PARTY-NOTICES.txt`) yang kompatibel dengan format enkripsi SQLCipher. Library ini boleh juga diambil dari instalasi ARKAS bila tersedia, tanpa pernah menulis ke folder ARKAS.
- **Batasan wajib:** folder instalasi ARKAS asli, database ARKAS asli, dan kode sumber ARKAS **tidak pernah disentuh, diubah, atau ditulis** oleh aplikasi maupun pengujian. Aplikasi hanya menyalin snapshot untuk dibaca. Pengujian skenario pergeseran/perubahan memakai database dummy terpisah di `uji_data/arkas_dummy/` (salinan dari ARKAS yang dimodifikasi hanya pada dummy); database dummy diabaikan git dan tidak dipakai saat runtime normal.
- Pengujian integrasi sinkronisasi memakai transaksi database yang di-rollback (atau database uji terpisah), sehingga PostgreSQL `arkas_bridge` milik pengguna tidak berubah. Hash file ARKAS asli diverifikasi identik sebelum dan sesudah pengujian.
- Saat menyiapkan/menguji dummy, pastikan `ARKAS_DB_FILE` diarahkan ke file dummy hanya pada proses pengujian; jangan pernah mengarahkan operasi tulis ke database ARKAS asli.
- Jangan memakai kredensial DB ARKAS, database `siakad`, atau akun Windows ARKAS untuk aplikasi ini.
- Audit log aplikasi mencatat sync, perubahan mapping, transaksi lokal, cetak (riwayat BEND26 per transaksi dan jumlah cetak ulang), rekonsiliasi (`REKON_BUAT`, `REKON_UBAH`, `REKON_HAPUS`, `REKON_CETAK`), pengaturan, dan pengelolaan akun (perubahan peran/email/status, tambah akun, ganti/reset sandi — tanpa pernah menyimpan kata sandi).

## 10. Struktur folder

```
C:\arkas-bridge\
├─ config\                 # setting Django, URL, WSGI
├─ bridge\
│  ├─ models.py            # model data (versi anggaran, pagu, transaksi, mapping, anomali, audit, profil)
│  ├─ mapping.py           # aturan 7 kelompok, format rupiah, terbilang
│  ├─ arkas_reader.py      # baca snapshot SQLCipher via sqlite3.dll (SQLite3 Multiple Ciphers, ctypes)
│  ├─ arkas_sync.py        # deteksi diff 2 tahap & penerapan
│  ├─ services.py, akun.py # rekap pagu/realisasi, hard-block, BEND26, data & mesin hitung rekonsiliasi; peran & helper akun
│  ├─ views.py, forms.py, urls.py
│  ├─ templates\bridge\    # seluruh halaman + template cetak BEND26 + dokumen rekonsiliasi (rekon_*.html)
│  ├─ static\bridge\       # app.css, app-ui.js, bku-ui.js (CSS/JS lokal, tanpa CDN)
│  ├─ management\commands\ # sync_arkas, seed_kelompok, buat_pengguna, periksa_lingkungan
│  └─ migrations\
├─ docs\rekon_plan.md       # rencana desain & aturan rekonsiliasi (ikut di-commit)
├─ docs\PANDUAN-BUILD.md    # panduan build installer/portable & rilis GitHub
├─ launcher.py              # launcher desktop (PostgreSQL portable, Waitress, tray, backup)
├─ installer\arkas_bridge.iss # skrip installer Inno Setup (per-user)
├─ skrip\cadangkan_db.py    # backup pg_dump (mode source)
├─ skrip\build_windows.ps1  # build PyInstaller + portable ZIP + installer + checksum
├─ requirements-build.txt   # dependensi build (PyInstaller)
├─ LICENSE                  # lisensi MIT untuk kode ARKAS Bridge
├─ THIRD-PARTY-NOTICES.txt  # lisensi & atribusi komponen pihak ketiga
├─ VERSION                  # nomor versi rilis
├─ .github\workflows\build-release.yml # CI build + GitHub Release (tag v*)
├─ vendor\sqlite3.dll       # SQLite3 Multiple Ciphers (MIT), pembaca snapshot SQLCipher
├─ acuan\                  # file acuan lokal (tidak di-commit; diabaikan Git)
├─ snapshots\              # salinan sementara snapshot ARKAS (otomatis dihapus)
├─ staticfiles\            # hasil collectstatic (Whitenoise)
├─ PANDUAN-INSTALASI.md    # panduan clone & setup di komputer lain
├─ siapkan.bat             # setup sekali jalan (.venv, dependensi, .env, periksa_lingkungan)
├─ jalankan.bat
├─ manage.py
├─ requirements.txt
├─ .env                    # RAHASIA — jangan dibagikan
└─ .env.example
```

## 11. Pemecahan masalah

- **PDF BEND26 gagal (503)**: pastikan Microsoft Edge terpasang; atau gunakan tombol **Cetak** di pratinjau lalu pilih *Simpan sebagai PDF*.
- **PDF Rekonsiliasi gagal (503)**: sama seperti BEND26 — pastikan Edge/Chrome + `BEND26_BROWSER_CHANNEL` benar, atau buka endpoint PDF dengan `?format=html` lalu cetak dari browser (ukuran F4 216×330 mm).
- **Sync gagal membaca ARKAS**: pastikan ARKAS pernah dijalankan di akun Windows ini (`%APPDATA%\Arkas\arkas.db` ada) dan `ARKAS_DB_KEY` benar. Cek menu Sinkronisasi atau jalankan `manage.py sync_arkas`.
- **Tidak bisa login**: minta Admin mereset sandi lewat menu **Kelola Akun → Reset Sandi** (atau dari halaman **Akun Saya** untuk ganti sandi sendiri), atau buat ulang lewat `manage.py buat_pengguna --username ... --ubah --peran ...`.
- **Lupa migrasi setelah memperbarui kode**: `manage.py migrate && manage.py collectstatic --noinput`.

## 12. Lisensi

Kode ARKAS Bridge dirilis dengan lisensi **MIT** — lihat [`LICENSE`](LICENSE). Anda bebas memakai, menyalin, mengubah, dan mendistribusikan kode ini dengan tetap mencantumkan pemberitahuan hak cipta dan lisensi.

Komponen pihak ketiga (PostgreSQL, Python/Django, SQLite3 Multiple Ciphers, Playwright, pystray, Pillow, PyInstaller, dan lainnya) tunduk pada lisensinya masing-masing; atribusi lengkap ada di [`THIRD-PARTY-NOTICES.txt`](THIRD-PARTY-NOTICES.txt) dan ikut dibundel di dalam aplikasi terpaket. ARKAS tidak dibundel dan tidak dimodifikasi oleh proyek ini.
