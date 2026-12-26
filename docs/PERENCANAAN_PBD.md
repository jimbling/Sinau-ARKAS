# Modul Perencanaan (PBD) — RKT/RKAS & RKJM Otomatis

Modul Django `perencanaan` menyusun RKT/RKAS dan RKJM dari Rapor Pendidikan,
menyimpan dokumen beserta berkas berversi, dan mengevaluasi kelayakannya.
Modul ini berdiri sendiri (app, parser, engine, exporter, template, static)
dan **tidak menulis** ke database/folder ARKAS.

## Alur pakai

1. **Satuan Pendidikan** (`/perencanaan/satuan/`)
   Isi identitas sekolah sekali (atau impor dari `ProfilSekolah`/`PenjabTahun`).
   Data dipakai ulang untuk semua dokumen dan tahun.
2. **Rapor Pendidikan** (`/perencanaan/rapor/unggah/`)
   Unggah berkas `.xlsx` hasil unduhan Rapor Pendidikan. Parser membaca
   indikator, rekomendasi prioritas (akar masalah + inspirasi kegiatan), dan
   rekomendasi keseluruhan. Ringkasan ditampilkan di halaman detail.
3. **Generate Dokumen** (`/perencanaan/dokumen/generate/`)
   Pilih satuan, rapor, jenis (`RKT_RKAS` atau `RKJM`), dan periode.
   Engine deterministik (offline) menyusun:
   - RKT/RKAS `.docx` + `.xlsx` (termasuk sheet `Penyesuaian Sumber Dana`)
   - RKJM `.docx` + `.xlsx` (periode 4 tahun, tahun target per kegiatan)
   - Analisis Rapor `.xlsx`
4. **Tinjau & Sesuaikan** di halaman dokumen:
   - Edit/kegiatan program dan baris anggaran (volume, harga, uraian).
   - Penanda sumber pembiayaan tiap baris: `BOS`, `NON_BOS`, atau
     `BELUM_DITENTUKAN`, dengan label bebas (mis. Komite Sekolah) dan status
     `OTOMATIS`/`MANUAL`. Kegiatan prioritas **tidak harus** memakai dana BOS.
   - Klik **Buat Ulang Berkas (Versi Baru)**; versi lama tetap tersimpan.
5. **Evaluasi**
   - Otomatis saat generate/regenerasi (cakupan prioritas, konsistensi
     program–anggaran, penanda sumber dana, pagu BOS).
   - Manual oleh Admin/Bendahara (skor, status, catatan) dan tersimpan sebagai
     riwayat evaluasi baru.
6. **Relevansi Dokumen Acuan** (`/perencanaan/acuan/`)
   Unggah RKT/RKAS/RKJM lama (`.docx`) untuk dinilai terhadap Rapor terbaru:
   status tahun, cakupan indikator prioritas, akar masalah baru, dan tindakan.

## AI opsional

- Tanpa API key: seluruh dokumen tetap dihasilkan lengkap secara deterministik.
- API key **tidak ditanam di source code**. Isi lewat halaman
  `/perencanaan/ai/` (tersimpan di tabel lokal `KonfigurasiAI`, ditampilkan
  tersamar) atau variabel lingkungan `PBD_AI_API_KEY`, `PBD_AI_BASE_URL`,
  `PBD_AI_MODEL`.
- AI hanya memperkaya narasi bila opsi "Perkaya narasi dengan AI" dicentang
  saat generate dan konfigurasi aktif. Kegagalan/timeout otomatis kembali ke
  narasi deterministik.
- Provider kompatibel OpenAI (`/chat/completions`) dipanggil via `urllib`.

## Penyimpanan berkas

- Semua berkas (rapor, dokumen berversi, acuan) disimpan di bawah
  `settings.DATA_DIR / "perencanaan_data"` lewat `perencanaan/penyimpanan.py`.
- Model hanya menyimpan path relatif; unduhan memakai `FileResponse` dengan
  validasi path agar tidak bisa keluar dari folder data.

## RBAC & audit

- Mengikuti pola aplikasi utama: `bridge.services.boleh_ubah(user)` untuk aksi
  tulis dan `catat_audit(...)` untuk jejak audit.
- Pengguna yang tidak berhak tetap dapat melihat halaman (read-only).

## Perintah manajemen

```powershell
# Analisis relevansi dokumen acuan terhadap Rapor 2026 (tanpa menyimpan rapor)
.venv\Scripts\python.exe manage.py analisis_acuan `
  "acuan/RKT_RKAS 2026.docx" "acuan/RKT_RKAS 2027.docx" "acuan/RKJM 2026-2029.docx" `
  --rapor-xlsx "acuan/rapor_pendidikan_2026.xlsx"

# Opsi lain: --rapor-id <id>, --satuan-id <id>, --simpan, --json
```

## Ringkasan hasil analisis acuan (Rapor 2026 → PBD 2027)

| Dokumen | Periode | Skor | Putusan |
| --- | --- | --- | --- |
| RKT/RKAS 2026 | 2026 | 40/100 | Kadaluwarsa — perlu disusun ulang untuk 2027 |
| RKT/RKAS 2027 | 2027 | 70/100 | Relevan sebagian — tahun sesuai, tetapi 10 akar masalah prioritas baru belum tercakup |
| RKJM 2026–2029 | 2026–2029 | 68/100 | Relevan sebagian — periode masih mencakup 2027, tetapi baseline masih Rapor 2025 dan 7 akar masalah baru belum tercakup |

Catatan: berkas `RKT_RKAS 2027.docx` pada folder `acuan/` masih memuat isi
2026 dengan tahun yang diganti; engine menandainya tetap perlu revisi akar
masalah dan penanda sumber dana.

## Dependensi

`openpyxl>=3.1` dan `python-docx>=1.1` sudah ditambahkan ke
`requirements.txt` (dan otomatis terbawa `requirements-build.txt`).
