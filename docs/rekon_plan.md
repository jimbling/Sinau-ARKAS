# Rencana Implementasi Fitur Rekonsiliasi Bulanan & Tahunan

## 1. Tujuan
Menyediakan modul manajemen rekonsiliasi yang memungkinkan pengguna mencetak dokumen resmi (Form Rekapitulasi, BA Rekon, dan BAP Rekon) berdasarkan data transaksi BKU yang ada, dengan kemampuan melakukan penyesuaian manual (override) pada teks dokumen tanpa mengubah data sumber transaksi asli.

## 2. Arsitektur Data (Skalabilitas & Integritas)
Untuk menjaga integritas data transaksi ARKAS yang bersifat *read-only*, penyesuaian dokumen tidak akan disimpan di tabel `Transaksi`. Kita akan menggunakan model baru: `RekonPeriode`.

### Model: `RekonPeriode`
* **Identitas:**
    * `tahun` (Integer)
    * `bulan` (Integer, `null` untuk Rekonsiliasi Akhir Tahun)
    * `tipe` (Choices: `BULANAN`, `TAHUNAN`)
* **Personel:**
    * `petugas_rekon` (ForeignKey ke `User`)
    * `kepala_sekolah` (ForeignKey ke `User`)
    * `bendahara` (ForeignKey ke `User`)
* **Data Penyesuaian (Overrides):**
    * `rekap_teks_override` (TextField): Untuk modifikasi isi Form Rekapitulasi.
    * `ba_rekon_teks_override` (TextField): Untuk modifikasi isi Berita Acara Rekon.
    * `bap_rekon_teks_override` (TextField): Untuk modifikasi isi Berita Acara Pemeriksaan.
* **Metadata:**
    * `tanggal_selesai` (DateTimeField)
    * `status` (Choices: `DRAFT`, `SELESAI`)
    * `catatan` (TextField)

## 3. Alur Kerja & UI/UX

### A. Dashboard Rekonsiliasi (`/rekon/`)
* Menampilkan daftar semua periode rekonsiliasi yang pernah dibuat.
* Indikator status (Draft/Selesai).
* Tombol "Buat Rekonsiliasi Baru" (Pilih Tahun & Bulan/Tahunan).

### B. Form Manajemen Rekonsiliasi
* **Input Otomatis:** Menarik saldo awal, total realisasi, dan saldo akhir dari tabel `Transaksi` berdasarkan periode yang dipilih.
* **Input Manual:** Nama Petugas Rekon (default dari user yang login).
* **Override Field:** Area teks untuk menyesuaikan narasi di dokumen jika ada kondisi khusus di lapangan.

### C. Sistem Cetak & Preview
* **Preview:** Menggunakan `<iframe>` untuk menampilkan pratinjau PDF (menggunakan Playwright/Chromium) sebelum diunduh/dicetak.
* **Engine Cetak:** 
    * Ukuran kertas: **F4/Folio (216 x 330 mm)**.
    * Template: 3 Dokumen berbeda (`rekap_bulanan.html`, `ba_rekon.html`, `bap_bulanan.html`).
    * Mode: Dukungan mode Terang/Gelap (hanya untuk UI, konten cetak tetap hitam putih formal).

## 4. Tahapan Implementasi
1. **Fase 1 (Backend):** Model `RekonPeriode`, logika agregasi (`get_rekon_data`), form + endpoint simpan/ubah/hapus.
2. **Fase 2 (UI/UX):** Menu Sidebar (Anggaran > Rekonsiliasi), halaman daftar, form, dan detail + pratinjau.
3. **Fase 3 (Cetak):** Engine PDF (Playwright/Edge) dengan template dokumen F4 216×330 mm.
4. **Fase 4 (Verifikasi):** Pengujian akurasi data terhadap acuan, validasi PDF pratinjau, hak akses, dan tampilan terang/gelap/mobile.

## 5. Catatan Implementasi Akhir

Implementasi yang berjalan di kode menyesuaikan rencana awal agar lebih fleksibel dan sesuai data ARKAS:

- **Model `RekonPeriode`** (`bridge/models.py`, migrasi `0012_rekonperiode.py`):
  - `tahun`, `tipe` (`BULANAN`/`TAHUNAN`), `bulan` (null untuk tahunan), `sumber_dana` (FK `SumberDana`, null bila sumber dihapus).
  - `petugas_rekon` & `petugas_rekon_2` berupa teks (bukan FK) agar nama petugas dari luar akun aplikasi tetap bisa dicatat; `kepala_sekolah` & `bendahara` berupa FK `User` yang ditautkan otomatis dari nama `PenjabTahun` bila akun dengan nama sama ada.
  - `tanggal_rekon` (opsional; kosong = akhir bulan/31 Desember), `penyesuaian` (JSONField, pengganti tiga field teks override), `status` (`DRAFT`/`SELESAI`), `catatan`, `tanggal_selesai`, `dibuat_pada`, `dibuat_oleh`.
  - Keunikan `(tahun, tipe, bulan, sumber_dana)` dengan `nulls_distinct=False` (PostgreSQL 15+) sehingga periode tahunan (bulan NULL) juga unik di level database.
- **Struktur JSON `penyesuaian`** didokumentasikan di docstring `services.get_rekon_data`: top-level `tanggal`, `tempat`, `petugas_1`, `petugas_2`, `pejabat`, `rekap` (saldo/penerimaan/saldo akhir + `realisasi` per kolom `REGULER`/`KINERJA`), `ba` (saldo awal/akhir bank & tunai, mutasi, bunga, catatan), dan `bap` (kas tunai/bank riil, SP2D, materai, uang muka, surat berharga, saldo BKU, tanggal periksa/tutup, penjelasan selisih, jabatan bendahara, `pecahan` kertas/logam).
- **Endpoint** (`bridge/urls.py`, `bridge/views.py`):
  - `/rekon/` daftar + filter tahun; `/rekon/baru/` buat; `/rekon/<pk>/` detail + pratinjau; `/rekon/<pk>/ubah/` ubah + penyesuaian; `/rekon/<pk>/hapus/` (POST); `/rekon/<pk>/pdf/?dok=rekap|ba|bap|semua` (tambahkan `unduh=1` untuk unduhan + audit `REKON_CETAK`, atau `format=html` sebagai fallback cetak browser).
- **Template dokumen**: `rekon_dokumen.html` (CSS cetak F4 216×330 mm) + partial `_rekon_rekap.html`, `_rekon_ba.html`, `_rekon_bap.html` (2 halaman: BAP + Lampiran Register Pemeriksaan Kas).
- **Hak akses**: semua pengguna login boleh melihat/mengunduh; Admin/Bendahara boleh membuat, mengubah, menghapus, dan mengisi penyesuaian.
- **Fase 4** telah diuji dengan data 2027-01 (bulanan), arsip 2026-10 (dengan override saldo awal agar cocok dengan acuan), dan 2027 tahunan; PDF F4 1/1/2/4 halaman sesuai jenis dokumen.