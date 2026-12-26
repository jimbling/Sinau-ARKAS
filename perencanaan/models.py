from __future__ import annotations

from django.conf import settings
from django.db import models


class SatuanPendidikan(models.Model):
    """Basis data identitas satuan pendidikan (satu sekolah/madrasah).

    Semua identitas yang dipakai dokumen RKT/RKAS/RKJM tersimpan di sini dan
    dapat digunakan ulang untuk tahun perencanaan berikutnya.
    """

    npsn = models.CharField("NPSN", max_length=32, unique=True)
    nama = models.CharField("Nama satuan pendidikan", max_length=200)
    jenjang = models.CharField("Jenjang", max_length=16, default="SD")
    nss = models.CharField("NSS", max_length=32, blank=True)
    nis = models.CharField("NIS", max_length=32, blank=True)

    alamat = models.CharField("Alamat", max_length=255, blank=True)
    desa = models.CharField("Desa/Kelurahan", max_length=120, blank=True)
    kecamatan = models.CharField("Kecamatan/Kapanewon", max_length=120, blank=True)
    kabupaten = models.CharField("Kabupaten/Kota", max_length=120, blank=True)
    provinsi = models.CharField("Provinsi", max_length=120, blank=True)
    kode_pos = models.CharField("Kode pos", max_length=16, blank=True)
    telepon = models.CharField("Telepon", max_length=64, blank=True)
    email = models.EmailField("Email", blank=True)
    website = models.CharField("Website", max_length=200, blank=True)

    tahun_berdiri = models.PositiveIntegerField("Tahun berdiri", null=True, blank=True)
    tahun_beroperasi = models.PositiveIntegerField("Tahun beroperasi", null=True, blank=True)
    status_sekolah = models.CharField("Status sekolah", max_length=32, default="Negeri", blank=True)
    akreditasi = models.CharField("Akreditasi", max_length=16, blank=True)
    tahun_akreditasi = models.PositiveIntegerField("Tahun akreditasi", null=True, blank=True)
    berlaku_sampai = models.DateField("Akreditasi berlaku sampai", null=True, blank=True)
    status_tanah = models.CharField("Status tanah", max_length=64, blank=True)
    luas_tanah = models.DecimalField("Luas tanah (m2)", max_digits=12, decimal_places=2, null=True, blank=True)
    luas_bangunan = models.DecimalField("Luas bangunan (m2)", max_digits=12, decimal_places=2, null=True, blank=True)
    waktu_belajar = models.CharField("Waktu belajar", max_length=64, blank=True)
    daya_listrik = models.CharField("Daya listrik", max_length=120, blank=True)
    kapasitas_bandwidth = models.CharField("Kapasitas bandwidth", max_length=120, blank=True)

    nama_kepala = models.CharField("Nama kepala sekolah", max_length=150, blank=True)
    nip_kepala = models.CharField("NIP kepala sekolah", max_length=64, blank=True)
    pangkat_kepala = models.CharField("Pangkat kepala sekolah", max_length=100, blank=True)
    golongan_kepala = models.CharField("Golongan kepala sekolah", max_length=32, blank=True)
    tempat_lahir_kepala = models.CharField("Tempat lahir kepala sekolah", max_length=100, blank=True)
    tanggal_lahir_kepala = models.DateField("Tanggal lahir kepala sekolah", null=True, blank=True)
    agama_kepala = models.CharField("Agama kepala sekolah", max_length=32, blank=True)
    jenis_kelamin_kepala = models.CharField("Jenis kelamin kepala sekolah", max_length=16, blank=True)
    alamat_kepala = models.CharField("Alamat rumah kepala sekolah", max_length=255, blank=True)
    hp_kepala = models.CharField("No. HP kepala sekolah", max_length=32, blank=True)
    pendidikan_kepala = models.CharField("Pendidikan kepala sekolah", max_length=120, blank=True)
    tmt_cpns_kepala = models.CharField("TMT CPNS kepala sekolah", max_length=64, blank=True)
    tmt_kepsek = models.CharField("TMT Kepala Sekolah", max_length=64, blank=True)

    nama_bendahara = models.CharField("Nama bendahara", max_length=150, blank=True)
    nip_bendahara = models.CharField("NIP bendahara", max_length=64, blank=True)
    nama_komite = models.CharField("Nama ketua komite", max_length=150, blank=True)
    nip_komite = models.CharField("NIP/NIK komite", max_length=64, blank=True)
    nama_pengawas = models.CharField("Nama pengawas sekolah", max_length=150, blank=True)
    nip_pengawas = models.CharField("NIP pengawas sekolah", max_length=64, blank=True)
    nama_kepala_dinas = models.CharField("Nama kepala dinas", max_length=150, blank=True)
    nip_kepala_dinas = models.CharField("NIP kepala dinas", max_length=64, blank=True)
    pangkat_kepala_dinas = models.CharField("Pangkat kepala dinas", max_length=100, blank=True)
    dinas_induk = models.CharField("Dinas induk", max_length=200, blank=True, default="Dinas Pendidikan Pemuda dan Olahraga")
    nama_kabupaten_dinas = models.CharField("Nama kabupaten/kota pada dinas", max_length=120, blank=True)
    alamat_dinas = models.CharField("Alamat dinas", max_length=255, blank=True)
    tempat_ttd = models.CharField("Tempat penandatanganan", max_length=100, blank=True)
    tanggal_ttd = models.DateField("Tanggal penandatanganan", null=True, blank=True)

    jumlah_guru_asn = models.PositiveIntegerField("Guru ASN", default=0)
    jumlah_guru_nonasn = models.PositiveIntegerField("Guru non-ASN", default=0)
    jumlah_tendik_asn = models.PositiveIntegerField("Tenaga kependidikan ASN", default=0)
    jumlah_tendik_nonasn = models.PositiveIntegerField("Tenaga kependidikan non-ASN", default=0)
    jumlah_siswa = models.PositiveIntegerField("Jumlah siswa", default=0)
    jumlah_rombel = models.PositiveIntegerField("Jumlah rombongan belajar", default=0)
    dana_bos = models.DecimalField("Pagu dana BOS/BOSP", max_digits=16, decimal_places=2, default=0)
    dana_pbpsd = models.DecimalField("Dana PBPSD/APBD", max_digits=16, decimal_places=2, default=0)
    dana_komite = models.DecimalField("Dana komite/sumbangan", max_digits=16, decimal_places=2, default=0)

    visi = models.TextField("Visi sekolah", blank=True)
    indikator_visi = models.TextField("Indikator visi (satu per baris)", blank=True)
    misi = models.TextField("Misi sekolah (satu per baris)", blank=True)
    tujuan = models.TextField("Tujuan sekolah (satu per baris)", blank=True)
    catatan_sarpras = models.TextField("Catatan sarana & prasarana", blank=True)
    potensi_daerah = models.TextField("Potensi dan kekhasan daerah", blank=True)

    data_peserta_didik = models.JSONField("Data peserta didik per kelas", default=list, blank=True)
    data_peserta_didik_agama = models.JSONField("Data peserta didik per agama", default=list, blank=True)
    prestasi = models.JSONField("Prestasi sekolah", default=list, blank=True)
    data_tambahan = models.JSONField("Data tambahan", default=dict, blank=True)

    aktif = models.BooleanField("Aktif", default=True)
    dibuat_pada = models.DateTimeField(auto_now_add=True)
    diperbarui_pada = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nama"]
        verbose_name = "Satuan pendidikan"
        verbose_name_plural = "Satuan pendidikan"

    def __str__(self) -> str:
        return f"{self.nama} ({self.npsn})"

    @property
    def total_guru(self) -> int:
        return (self.jumlah_guru_asn or 0) + (self.jumlah_guru_nonasn or 0)

    @property
    def total_tendik(self) -> int:
        return (self.jumlah_tendik_asn or 0) + (self.jumlah_tendik_nonasn or 0)

    @property
    def total_pendapatan(self):
        return (self.dana_bos or 0) + (self.dana_pbpsd or 0) + (self.dana_komite or 0)

    def daftar_baris(self, teks: str) -> list[str]:
        return [baris.strip(" -•\t") for baris in (teks or "").splitlines() if baris.strip(" -•\t")]


class RaporPendidikan(models.Model):
    """Berkas Rapor Pendidikan (hasil unduhan platform) yang sudah diparse."""

    satuan = models.ForeignKey(SatuanPendidikan, on_delete=models.CASCADE, related_name="rapor")
    tahun = models.PositiveSmallIntegerField("Tahun Rapor Pendidikan")
    judul = models.CharField("Judul laporan", max_length=255, blank=True)
    nama_file = models.CharField("Nama berkas asli", max_length=255, blank=True)
    path_file = models.CharField("Path berkas arsip", max_length=500, blank=True)
    hash_file = models.CharField("Hash SHA-256", max_length=64, blank=True)
    ringkasan = models.JSONField("Ringkasan hasil parse", default=dict, blank=True)
    diunggah_oleh = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="rapor_diunggah"
    )
    diunggah_pada = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-tahun", "-diunggah_pada"]
        verbose_name = "Rapor pendidikan"
        verbose_name_plural = "Rapor pendidikan"

    def __str__(self) -> str:
        return f"Rapor {self.satuan.nama} {self.tahun}"


class IndikatorRapor(models.Model):
    LEVEL = [
        ("UTAMA", "Indikator utama"),
        ("SUB", "Subindikator"),
        ("PROPORSI", "Proporsi/komponen"),
    ]
    ARAH = [
        ("NAIK", "Naik"),
        ("TURUN", "Turun"),
        ("TETAP", "Tidak berubah"),
        ("TIDAK_TERSEDIA", "Tidak tersedia"),
    ]

    rapor = models.ForeignKey(RaporPendidikan, on_delete=models.CASCADE, related_name="indikator")
    urutan = models.PositiveIntegerField(default=0)
    kode = models.CharField("Kode indikator", max_length=32, blank=True)
    induk_kode = models.CharField("Kode induk", max_length=32, blank=True)
    nama = models.CharField("Nama indikator", max_length=255)
    deskripsi = models.TextField("Deskripsi/definisi indikator", blank=True)
    level = models.CharField("Level", max_length=12, choices=LEVEL, default="SUB")
    capaian = models.CharField("Capaian", max_length=255, blank=True)
    kategori_capaian = models.CharField("Kategori capaian", max_length=64, blank=True)
    skor_text = models.CharField("Skor (teks asli)", max_length=128, blank=True)
    skor = models.DecimalField("Skor numerik", max_digits=10, decimal_places=2, null=True, blank=True)
    satuan = models.CharField("Satuan skor", max_length=16, blank=True)
    definisi_capaian = models.TextField("Definisi capaian", blank=True)
    perubahan_text = models.CharField("Perubahan dari tahun lalu", max_length=128, blank=True)
    arah_perubahan = models.CharField("Arah perubahan", max_length=16, choices=ARAH, blank=True)
    skor_tahun_lalu_text = models.CharField("Skor tahun lalu", max_length=64, blank=True)
    skor_tahun_lalu = models.DecimalField("Skor tahun lalu (numerik)", max_digits=10, decimal_places=2, null=True, blank=True)
    peringkat_kab = models.CharField("Peringkat kab/kota", max_length=128, blank=True)
    peringkat_nasional = models.CharField("Peringkat nasional", max_length=128, blank=True)
    sumber_data = models.CharField("Sumber data", max_length=128, blank=True)

    class Meta:
        ordering = ["urutan"]
        verbose_name = "Indikator rapor"
        verbose_name_plural = "Indikator rapor"

    def __str__(self) -> str:
        return f"{self.kode or '-'} {self.nama}"


class RekomendasiPBD(models.Model):
    JENIS = [
        ("PRIORITAS", "Rekomendasi prioritas"),
        ("KESELURUHAN", "Rekomendasi keseluruhan"),
    ]

    rapor = models.ForeignKey(RaporPendidikan, on_delete=models.CASCADE, related_name="rekomendasi")
    jenis = models.CharField(max_length=12, choices=JENIS, default="PRIORITAS")
    no_urut = models.PositiveIntegerField(default=0)
    indikator_kode = models.CharField(max_length=32, blank=True)
    indikator_nama = models.CharField(max_length=255)
    capaian = models.CharField(max_length=255, blank=True)
    skor_text = models.CharField(max_length=64, blank=True)
    akar_level1_kode = models.CharField(max_length=32, blank=True)
    akar_level1_nama = models.CharField(max_length=255, blank=True)
    akar_kode = models.CharField(max_length=32, blank=True)
    akar_nama = models.CharField(max_length=255, blank=True)
    penjelasan_akar = models.TextField(blank=True)
    inspirasi_kegiatan = models.JSONField(default=list, blank=True)
    tautan = models.CharField(max_length=500, blank=True)
    kategori_arkas = models.CharField(max_length=120, blank=True)
    kegiatan_arkas = models.JSONField(default=list, blank=True)
    kegiatan_arkas_raw = models.TextField(blank=True)

    class Meta:
        ordering = ["jenis", "no_urut"]
        verbose_name = "Rekomendasi PBD"
        verbose_name_plural = "Rekomendasi PBD"

    def __str__(self) -> str:
        return f"{self.jenis} {self.no_urut}: {self.indikator_nama}"


class DokumenPerencanaan(models.Model):
    JENIS = [
        ("RKT_RKAS", "RKT & RKAS"),
        ("RKJM", "RKJM"),
    ]
    STATUS = [
        ("DRAFT", "Draft"),
        ("DITINJAU", "Sedang ditinjau"),
        ("DISETUJUI", "Disetujui"),
        ("PERLU_REVISI", "Perlu revisi"),
    ]
    MODE = [
        ("DETERMINISTIK", "Analisis deterministik (offline)"),
        ("DETERMINISTIK+AI", "Analisis deterministik + AI"),
        ("AI", "AI"),
    ]

    satuan = models.ForeignKey(SatuanPendidikan, on_delete=models.CASCADE, related_name="dokumen")
    rapor = models.ForeignKey(RaporPendidikan, on_delete=models.SET_NULL, null=True, blank=True, related_name="dokumen")
    jenis = models.CharField("Jenis dokumen", max_length=12, choices=JENIS)
    tahun_awal = models.PositiveSmallIntegerField("Tahun awal")
    tahun_akhir = models.PositiveSmallIntegerField("Tahun akhir")
    judul = models.CharField("Judul dokumen", max_length=255)
    status = models.CharField("Status", max_length=16, choices=STATUS, default="DRAFT")
    mode_analisis = models.CharField("Mode analisis", max_length=32, choices=MODE, default="DETERMINISTIK")
    konteks = models.JSONField("Konteks analisis & narasi", default=dict, blank=True)
    ringkasan = models.JSONField("Ringkasan dokumen", default=dict, blank=True)
    total_estimasi = models.DecimalField("Total estimasi anggaran", max_digits=16, decimal_places=2, default=0)
    total_bos = models.DecimalField("Total ditandai BOS", max_digits=16, decimal_places=2, default=0)
    total_non_bos = models.DecimalField("Total ditandai non-BOS", max_digits=16, decimal_places=2, default=0)
    total_belum = models.DecimalField("Total belum ditentukan", max_digits=16, decimal_places=2, default=0)
    versi = models.PositiveIntegerField("Versi berkas", default=0)
    catatan = models.TextField("Catatan penyusun", blank=True)
    dibuat_oleh = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="dokumen_dibuat"
    )
    dibuat_pada = models.DateTimeField(auto_now_add=True)
    diperbarui_pada = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-dibuat_pada"]
        verbose_name = "Dokumen perencanaan"
        verbose_name_plural = "Dokumen perencanaan"

    def __str__(self) -> str:
        return f"{self.get_jenis_display()} {self.satuan.nama} {self.tahun_awal}-{self.tahun_akhir}"

    @property
    def label_tahun(self) -> str:
        if self.tahun_awal == self.tahun_akhir:
            return str(self.tahun_awal)
        return f"{self.tahun_awal}-{self.tahun_akhir}"


class ItemProgram(models.Model):
    SUMBER = [
        ("BOS", "Dana BOS/BOSP"),
        ("NON_BOS", "Non-BOS (Komite/PBPSD/Swadaya/Lainnya)"),
        ("BELUM_DITENTUKAN", "Belum ditentukan — sesuaikan manual"),
    ]
    PENANDA = [
        ("OTOMATIS", "Otomatis"),
        ("MANUAL", "Disetujui manual"),
    ]
    VERIFIKASI = [
        ("OTOMATIS", "Hasil generate"),
        ("DISETUJUI", "Disetujui"),
        ("DIREVISI", "Direvisi"),
    ]

    dokumen = models.ForeignKey(DokumenPerencanaan, on_delete=models.CASCADE, related_name="program")
    urutan = models.PositiveIntegerField(default=0)
    tahun_ke = models.PositiveSmallIntegerField("Tahun ke-", default=1)
    tahun_targets = models.JSONField("Tahun target (indeks 1..n)", default=list, blank=True)
    prioritas = models.PositiveIntegerField("Urutan prioritas", default=1)
    indikator_kode = models.CharField("Kode indikator prioritas", max_length=32, blank=True)
    indikator_nama = models.CharField("Indikator prioritas", max_length=255, blank=True)
    capaian = models.CharField("Capaian indikator", max_length=255, blank=True)
    akar_kode = models.CharField("Kode akar masalah", max_length=32, blank=True)
    akar_nama = models.CharField("Akar masalah", max_length=255, blank=True)
    akar_level1 = models.CharField("Indikator level 1", max_length=255, blank=True)
    benahi = models.CharField("Kegiatan benahi/program", max_length=500, blank=True)
    kegiatan = models.CharField("Kegiatan", max_length=500, blank=True)
    penjelasan = models.TextField("Penjelasan kegiatan", blank=True)
    perlu_biaya = models.BooleanField("Memerlukan biaya", default=False)
    estimasi_biaya = models.DecimalField("Estimasi biaya", max_digits=16, decimal_places=2, default=0)
    sumber_pembiayaan = models.CharField("Penanda sumber pembiayaan", max_length=20, choices=SUMBER, default="BELUM_DITENTUKAN")
    label_sumber_dana = models.CharField("Label sumber dana", max_length=120, blank=True)
    status_penanda = models.CharField("Status penanda sumber", max_length=12, choices=PENANDA, default="OTOMATIS")
    catatan_penanda = models.TextField("Catatan penyesuaian sumber dana", blank=True)
    bulan = models.JSONField("Bulan pelaksanaan (1-12)", default=list, blank=True)
    status_verifikasi = models.CharField(max_length=12, choices=VERIFIKASI, default="OTOMATIS")
    catatan_verifikasi = models.TextField("Catatan verifikasi", blank=True)

    class Meta:
        ordering = ["urutan", "pk"]
        verbose_name = "Kegiatan program"
        verbose_name_plural = "Kegiatan program"

    def __str__(self) -> str:
        return self.kegiatan or self.benahi or f"Program #{self.pk}"

    @property
    def bulan_label(self) -> str:
        from .katalog_bulan import BULAN_SINGKAT

        return ", ".join(BULAN_SINGKAT[b - 1] for b in sorted(self.bulan or []) if 1 <= int(b) <= 12)


class ItemAnggaran(models.Model):
    SUMBER = ItemProgram.SUMBER
    PENANDA = ItemProgram.PENANDA

    dokumen = models.ForeignKey(DokumenPerencanaan, on_delete=models.CASCADE, related_name="anggaran")
    program = models.ForeignKey(ItemProgram, on_delete=models.SET_NULL, null=True, blank=True, related_name="anggaran")
    urutan = models.PositiveIntegerField(default=0)
    tahun_ke = models.PositiveSmallIntegerField("Tahun ke-", default=1)
    prioritas = models.PositiveIntegerField("Urutan prioritas", default=1)
    indikator_nama = models.CharField("Indikator prioritas", max_length=255, blank=True)
    kegiatan_benahi = models.CharField("Kegiatan benahi", max_length=500, blank=True)
    penjelasan = models.TextField("Penjelasan implementasi", blank=True)
    kegiatan_arkas = models.CharField("Padanan kegiatan ARKAS", max_length=500, blank=True)
    uraian = models.CharField("Uraian kegiatan/barang-jasa", max_length=500)
    kode_rekening = models.CharField("Kode rekening (opsional)", max_length=64, blank=True)
    bulan = models.PositiveSmallIntegerField("Bulan dianggarkan", default=1)
    jumlah = models.DecimalField("Jumlah", max_digits=14, decimal_places=2, default=1)
    satuan = models.CharField("Satuan", max_length=64, default="paket")
    harga_satuan = models.DecimalField("Harga satuan", max_digits=16, decimal_places=2, default=0)
    total = models.DecimalField("Total", max_digits=18, decimal_places=2, default=0)
    sumber_pembiayaan = models.CharField("Penanda sumber pembiayaan", max_length=20, choices=SUMBER, default="BELUM_DITENTUKAN")
    label_sumber_dana = models.CharField("Label sumber dana", max_length=120, blank=True)
    status_penanda = models.CharField("Status penanda sumber", max_length=12, choices=PENANDA, default="OTOMATIS")
    perlu_validasi = models.BooleanField("Perlu validasi manual", default=True)
    catatan_penyesuaian = models.TextField("Catatan penyesuaian manual", blank=True)

    class Meta:
        ordering = ["urutan", "pk"]
        verbose_name = "Baris anggaran RKAS"
        verbose_name_plural = "Baris anggaran RKAS"

    def __str__(self) -> str:
        return self.uraian

    def save(self, *args, **kwargs):
        try:
            self.total = (self.jumlah or 0) * (self.harga_satuan or 0)
        except Exception:
            self.total = 0
        super().save(*args, **kwargs)

    @property
    def bulan_label(self) -> str:
        from .katalog_bulan import BULAN_PANJANG

        return BULAN_PANJANG[self.bulan - 1] if 1 <= (self.bulan or 0) <= 12 else "-"


class FileDokumen(models.Model):
    JENIS = [
        ("RKT_RKAS_DOCX", "RKT & RKAS (.docx)"),
        ("RKT_RKAS_XLSX", "RKT & RKAS (.xlsx)"),
        ("RKJM_DOCX", "RKJM (.docx)"),
        ("RKJM_XLSX", "RKJM (.xlsx)"),
        ("ANALISIS_XLSX", "Analisis Rapor (.xlsx)"),
    ]

    dokumen = models.ForeignKey(DokumenPerencanaan, on_delete=models.CASCADE, related_name="berkas")
    jenis = models.CharField(max_length=20, choices=JENIS)
    nama_file = models.CharField(max_length=255)
    path_file = models.CharField(max_length=500)
    versi = models.PositiveIntegerField(default=1)
    ukuran = models.PositiveIntegerField(default=0)
    hash_file = models.CharField(max_length=64, blank=True)
    dibuat_pada = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-versi", "-dibuat_pada", "jenis"]
        verbose_name = "Berkas dokumen"
        verbose_name_plural = "Berkas dokumen"

    def __str__(self) -> str:
        return f"{self.get_jenis_display()} v{self.versi}"


class EvaluasiDokumen(models.Model):
    STATUS = [
        ("LAYAK", "Layak"),
        ("PERLU_REVISI", "Perlu revisi"),
        ("DISETUJUI", "Disetujui"),
    ]
    SUMBER = [
        ("OTOMATIS", "Otomatis"),
        ("MANUAL", "Manual"),
    ]

    dokumen = models.ForeignKey(DokumenPerencanaan, on_delete=models.CASCADE, related_name="evaluasi")
    versi = models.PositiveIntegerField(default=1)
    sumber = models.CharField(max_length=12, choices=SUMBER, default="OTOMATIS")
    status = models.CharField(max_length=16, choices=STATUS, default="PERLU_REVISI")
    skor = models.PositiveSmallIntegerField(default=0)
    ringkasan = models.JSONField("Ringkasan temuan", default=dict, blank=True)
    catatan = models.TextField("Catatan evaluator", blank=True)
    oleh = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    tanggal = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-tanggal"]
        verbose_name = "Evaluasi dokumen"
        verbose_name_plural = "Evaluasi dokumen"

    def __str__(self) -> str:
        return f"Evaluasi v{self.versi} ({self.skor})"


class DokumenAcuan(models.Model):
    JENIS = [
        ("RKJM", "RKJM"),
        ("RKT_RKAS", "RKT/RKAS"),
        ("LAINNYA", "Dokumen lain"),
    ]

    satuan = models.ForeignKey(SatuanPendidikan, on_delete=models.SET_NULL, null=True, blank=True, related_name="acuan")
    jenis = models.CharField(max_length=12, choices=JENIS)
    judul = models.CharField(max_length=255, blank=True)
    tahun_awal = models.PositiveSmallIntegerField(null=True, blank=True)
    tahun_akhir = models.PositiveSmallIntegerField(null=True, blank=True)
    nama_file = models.CharField(max_length=255, blank=True)
    path_file = models.CharField(max_length=500, blank=True)
    hash_file = models.CharField(max_length=64, blank=True)
    parsed = models.JSONField("Hasil ekstraksi dokumen", default=dict, blank=True)
    hasil_relevansi = models.JSONField("Hasil analisis relevansi", default=dict, blank=True)
    diunggah_oleh = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="acuan_diunggah"
    )
    diunggah_pada = models.DateTimeField(auto_now_add=True)
    dianalisis_pada = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-diunggah_pada"]
        verbose_name = "Dokumen acuan"
        verbose_name_plural = "Dokumen acuan"

    def __str__(self) -> str:
        return self.judul or self.nama_file or f"Acuan #{self.pk}"


class KonfigurasiAI(models.Model):
    """Konfigurasi AI opsional (OpenAI-compatible). Tidak wajib untuk generate dokumen."""

    aktif = models.BooleanField("Aktifkan pengayaan narasi dengan AI", default=False)
    base_url = models.CharField("Base URL API (OpenAI-compatible)", max_length=255, default="https://api.openai.com/v1")
    model = models.CharField("Nama model", max_length=120, default="gpt-4o-mini")
    api_key = models.CharField("API Key", max_length=500, blank=True)
    catatan = models.TextField("Catatan", blank=True)
    diperbarui_pada = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Konfigurasi AI"
        verbose_name_plural = "Konfigurasi AI"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def ambil(cls) -> "KonfigurasiAI":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self) -> str:
        return "Konfigurasi AI"
