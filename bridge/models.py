from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q

from .mapping import BULAN_ID

BULAN_CHOICES = [(i, nama) for i, nama in enumerate(BULAN_ID, start=1)]


class KelompokBelanja(models.Model):
    """Tujuh kelompok belanja (master tetap, di-seed oleh migrasi/command)."""

    kode = models.CharField(max_length=32, unique=True)
    nama = models.CharField(max_length=64)
    urutan = models.PositiveSmallIntegerField(default=0)
    aturan = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["urutan"]
        verbose_name = "Kelompok belanja"
        verbose_name_plural = "Kelompok belanja"

    def __str__(self) -> str:
        return self.nama

    @property
    def kode_rentang(self) -> str:
        """Rentang kode rekening singkat, mis. '5.1.02.01'."""
        from .mapping import KELOMPOK_PREFIX

        return KELOMPOK_PREFIX.get(self.kode, self.kode)


class ProfilSekolah(models.Model):
    """Identitas sekolah & pengaturan cetak (hasil sync ARKAS + dapat disunting admin)."""

    nama = models.CharField(max_length=200, default="")
    npsn = models.CharField(max_length=32, blank=True)
    alamat = models.CharField(max_length=255, blank=True)
    telepon = models.CharField(max_length=64, blank=True)
    kode_wilayah = models.CharField(max_length=32, blank=True)
    kecamatan = models.CharField(max_length=120, blank=True)
    kabupaten = models.CharField(max_length=120, blank=True)
    provinsi = models.CharField(max_length=120, blank=True)
    jumlah_siswa = models.IntegerField(default=0)

    # Pengaturan cetak BEND26
    tempat_ttd = models.CharField(max_length=100, default="Kulon Progo")
    label_lembar = models.CharField(max_length=32, default="I/II")
    sub_kegiatan = models.CharField(max_length=200, default="Pengelolaan Dana BOS Sekolah Dasar")
    kegiatan = models.CharField(max_length=200, default="Pengelolaan Sekolah Dasar")

    diperbarui_pada = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Profil sekolah"
        verbose_name_plural = "Profil sekolah"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def ambil(cls) -> "ProfilSekolah":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self) -> str:
        return self.nama or "Profil Sekolah"


class PenjabTahun(models.Model):
    """Pejabat penanggung jawab per tahun (kepala sekolah & bendahara pada BEND26)."""

    tahun = models.IntegerField(unique=True)
    arkas_id = models.CharField(max_length=64, blank=True)
    tanggal_mulai = models.DateField(null=True, blank=True)
    tanggal_selesai = models.DateField(null=True, blank=True)
    nama_kepsek = models.CharField(max_length=150, blank=True)
    nip_kepsek = models.CharField(max_length=64, blank=True)
    nama_bendahara = models.CharField(max_length=150, blank=True)
    nip_bendahara = models.CharField(max_length=64, blank=True)
    nama_komite = models.CharField(max_length=150, blank=True)
    nip_komite = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["-tahun"]
        verbose_name = "Penjab tahunan"
        verbose_name_plural = "Penjab tahunan"

    def __str__(self) -> str:
        return f"Penjab {self.tahun}"


class SumberDana(models.Model):
    arkas_id = models.IntegerField(unique=True)
    kode = models.CharField(max_length=32, blank=True)
    nama = models.CharField(max_length=150)

    class Meta:
        ordering = ["nama"]
        verbose_name = "Sumber dana"
        verbose_name_plural = "Sumber dana"

    def __str__(self) -> str:
        return self.nama


class ImportBatch(models.Model):
    STATUS = [
        ("BERJALAN", "Sedang berjalan"),
        ("MENUNGGU_KONFIRMASI", "Menunggu konfirmasi"),
        ("DITERAPKAN", "Diterapkan"),
        ("TIDAK_ADA_PERUBAHAN", "Tidak ada perubahan"),
        ("DIBATALKAN", "Dibatalkan"),
        ("GAGAL", "Gagal"),
    ]

    mulai = models.DateTimeField(auto_now_add=True)
    selesai = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=24, choices=STATUS, default="BERJALAN", db_index=True)
    dipicu_oleh = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    sumber_hash = models.CharField(max_length=64, blank=True)
    ringkasan = models.JSONField(default=dict, blank=True)
    pesan = models.TextField(blank=True)
    diterapkan_pada = models.DateTimeField(null=True, blank=True)
    diterapkan_oleh = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-mulai"]
        verbose_name = "Batch impor"
        verbose_name_plural = "Batch impor"

    def __str__(self) -> str:
        return f"Batch #{self.pk} ({self.get_status_display()})"


class AnggaranVersi(models.Model):
    JENIS_AWAL = "AWAL"
    JENIS_PERUBAHAN = "PERUBAHAN"
    JENIS_PERGESERAN = "PERGESERAN"
    JENIS = [
        (JENIS_AWAL, "AWAL"),
        (JENIS_PERGESERAN, "PERGESERAN"),
        (JENIS_PERUBAHAN, "PERUBAHAN"),
    ]

    arkas_id = models.CharField(max_length=64, unique=True)
    tahun = models.IntegerField(db_index=True)
    sumber_dana = models.ForeignKey(SumberDana, null=True, blank=True, on_delete=models.SET_NULL, related_name="versi")
    nama_sumber_dana = models.CharField(max_length=150, blank=True)

    is_revisi = models.IntegerField(default=0)
    jenis_versi = models.CharField(max_length=16, choices=JENIS, default=JENIS_AWAL)
    nomor_versi = models.PositiveIntegerField(default=0)
    is_approve = models.BooleanField(default=False)
    dihapus_di_arkas = models.BooleanField(default=False)
    is_terkini = models.BooleanField(default=False)

    induk_arkas_id = models.CharField(max_length=64, blank=True)
    induk = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="anak")

    total_pagu = models.BigIntegerField(default=0)
    tanggal_pengesahan = models.DateTimeField(null=True, blank=True)
    arkas_create_date = models.DateTimeField(null=True, blank=True)
    arkas_last_update = models.DateTimeField(null=True, blank=True)
    alasan_penolakan = models.TextField(blank=True)

    fingerprint = models.CharField(max_length=64, blank=True)
    anomali_lintas_kelompok = models.BooleanField(default=False)
    anomali_detail = models.JSONField(default=dict, blank=True)

    dibuat_pada = models.DateTimeField(auto_now_add=True)
    diperbarui_pada = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["tahun", "nama_sumber_dana", "is_revisi"]
        constraints = [
            models.UniqueConstraint(
                fields=["tahun", "sumber_dana"],
                condition=Q(is_terkini=True, dihapus_di_arkas=False),
                name="satu_versi_terkini_per_tahun_sumber",
            )
        ]
        verbose_name = "Versi anggaran"
        verbose_name_plural = "Versi anggaran"

    def __str__(self) -> str:
        return f"{self.tahun} {self.nama_sumber_dana} rev {self.is_revisi}"

    @property
    def label_versi(self) -> str:
        return label_versi_dari(self.is_revisi)

    @property
    def status_pengesahan(self) -> str:
        return "Disahkan" if self.is_approve else "Belum disahkan"


def label_versi_dari(is_revisi: int | None) -> str:
    """Label versi anggaran mengikuti cara ARKAS mencatat ``is_revisi``.

    ARKAS memakai pita kelipatan 100:
    - ``0`` = AWAL.
    - ``1..99`` = PERGESERAN ke-N dari AWAL (boleh berulang kali setelah disahkan).
    - ``100, 200, ...`` = PERUBAHAN ke-M (biasanya baru sekitar September, setelah
      periode BKU selesai).
    - ``101..199, 201..299, ...`` = PERGESERAN ke-N dari PERUBAHAN ke-M.

    Contoh: ``is_revisi = 102`` berarti pergeseran ke-2 di atas Perubahan ke-1.
    """
    r = int(is_revisi or 0)
    if r <= 0:
        return "AWAL"
    m, n = divmod(r, 100)
    if n == 0:
        return f"PERUBAHAN ke-{m}"
    if m > 0:
        return f"PERGESERAN ke-{n} dari Perubahan ke-{m}"
    return f"PERGESERAN ke-{n}"


class PaguKelompok(models.Model):
    versi = models.ForeignKey(AnggaranVersi, on_delete=models.CASCADE, related_name="pagu")
    kelompok = models.ForeignKey(KelompokBelanja, on_delete=models.PROTECT, related_name="pagu")
    pagu = models.BigIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["versi", "kelompok"], name="uniq_pagu_versi_kelompok")]
        verbose_name = "Pagu kelompok"
        verbose_name_plural = "Pagu kelompok"

    def __str__(self) -> str:
        return f"{self.versi} - {self.kelompok}: {self.pagu}"


class RapbsItem(models.Model):
    versi = models.ForeignKey(AnggaranVersi, on_delete=models.CASCADE, related_name="rapbs")
    arkas_id = models.CharField(max_length=64, db_index=True)
    kode_rekening = models.CharField(max_length=40, blank=True, db_index=True)
    uraian = models.TextField(blank=True)
    volume = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    satuan = models.CharField(max_length=40, blank=True)
    harga_satuan = models.BigIntegerField(default=0)
    jumlah = models.BigIntegerField(default=0)
    id_ref_kode = models.CharField(max_length=64, blank=True)
    program = models.CharField(max_length=255, blank=True)
    sub_program = models.CharField(max_length=255, blank=True)
    sub_kegiatan = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["versi", "arkas_id"], name="uniq_rapbs_versi_arkas")]
        verbose_name = "Item RAPBS"
        verbose_name_plural = "Item RAPBS"

    def __str__(self) -> str:
        return f"{self.kode_rekening} {self.uraian[:40]}"


class RapbsPeriode(models.Model):
    """Rincian RAPBS per bulan (hasil sync tabel ARKAS ``rapbs_periode``).

    Satu item RAPBS dapat dipecah ke beberapa bulan. Nilai volume/satuan/harga/jumlah
    mengikuti tabel periode ARKAS, sedangkan kode rekening/uraian/program disalin dari
    item RAPBS induk agar tetap mudah ditampilkan dan ditelusuri.
    """

    versi = models.ForeignKey(AnggaranVersi, on_delete=models.CASCADE, related_name="rapbs_periode")
    arkas_id = models.CharField(max_length=64, unique=True)
    rapbs_arkas_id = models.CharField(max_length=64, db_index=True)
    bulan = models.PositiveSmallIntegerField(choices=BULAN_CHOICES, db_index=True)
    kode_rekening = models.CharField(max_length=40, blank=True, db_index=True)
    nama_rekening = models.CharField(
        max_length=255,
        blank=True,
        help_text="Nama rekening ARKAS (level induk) untuk kode rekening ini.",
    )
    uraian = models.TextField(blank=True)
    volume = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    satuan = models.CharField(max_length=40, blank=True)
    harga_satuan = models.BigIntegerField(default=0)
    jumlah = models.BigIntegerField(default=0)
    id_ref_kode = models.CharField(max_length=64, blank=True)
    program = models.CharField(max_length=255, blank=True)
    sub_program = models.CharField(max_length=255, blank=True)
    sub_kegiatan = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["bulan", "kode_rekening", "id"]
        indexes = [
            models.Index(fields=["versi", "bulan"]),
        ]
        verbose_name = "Rincian RAPBS bulanan"
        verbose_name_plural = "Rincian RAPBS bulanan"

    def __str__(self) -> str:
        return f"{self.get_bulan_display()} {self.kode_rekening} {self.uraian[:40]}"

    @property
    def nama_bulan(self) -> str:
        return self.get_bulan_display()


class MappingRekening(models.Model):
    """Override manual pemetaan kode rekening ke kelompok belanja."""

    kode_rekening = models.CharField(max_length=40, unique=True)
    kelompok = models.ForeignKey(KelompokBelanja, on_delete=models.PROTECT, related_name="mapping_override")
    catatan = models.CharField(max_length=255, blank=True)
    diubah_oleh = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    diperbarui_pada = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["kode_rekening"]
        verbose_name = "Mapping rekening"
        verbose_name_plural = "Mapping rekening"

    def __str__(self) -> str:
        return f"{self.kode_rekening} -> {self.kelompok.kode}"


class PeriodeBKU(models.Model):
    """Status buka/tutup buku BKU per bulan dalam satu tahun.

    Hanya satu bulan yang berstatus BUKA dalam setahun. Bulan berikutnya baru
    dibuka setelah bulan aktif ditutup buku. Bila transaksi pada bulan TUTUP
    diedit, bulan tersebut dibuka kembali dan bulan aktif setelahnya ditutup.
    """

    STATUS_BELUM = "BELUM"
    STATUS_BUKA = "BUKA"
    STATUS_TUTUP = "TUTUP"
    STATUS = [
        (STATUS_BELUM, "Belum dibuka"),
        (STATUS_BUKA, "Aktif / terbuka"),
        (STATUS_TUTUP, "Ditutup"),
    ]

    tahun = models.IntegerField(db_index=True)
    bulan = models.PositiveSmallIntegerField(choices=BULAN_CHOICES)
    status = models.CharField(max_length=8, choices=STATUS, default=STATUS_BELUM, db_index=True)
    dibuka_pada = models.DateTimeField(null=True, blank=True)
    dibuka_oleh = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    ditutup_pada = models.DateTimeField(null=True, blank=True)
    ditutup_oleh = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["tahun", "bulan"]
        constraints = [models.UniqueConstraint(fields=["tahun", "bulan"], name="uniq_periode_bku_tahun_bulan")]
        verbose_name = "Periode BKU"
        verbose_name_plural = "Periode BKU"

    def __str__(self) -> str:
        return f"BKU {self.tahun}-{self.bulan:02d} ({self.get_status_display()})"

    @property
    def nama_bulan(self) -> str:
        return self.get_bulan_display()


class SaldoAwalBulanan(models.Model):
    """Saldo awal Bank & Tunai per bulan/sumber dana.

    Januari (atau bulan pertama yang dipakai) diisi manual. Bulan berikutnya dibuat
    otomatis dari snapshot penutupan bulan sebelumnya saat tutup buku.
    """

    ASAL_MANUAL = "MANUAL"
    ASAL_OTOMATIS = "OTOMATIS"
    ASAL = [
        (ASAL_MANUAL, "Input manual"),
        (ASAL_OTOMATIS, "Otomatis dari tutup buku"),
    ]

    tahun = models.IntegerField(db_index=True)
    bulan = models.PositiveSmallIntegerField(choices=BULAN_CHOICES, db_index=True)
    sumber_dana = models.ForeignKey(SumberDana, on_delete=models.CASCADE, related_name="saldo_awal_bku")
    saldo_bank = models.BigIntegerField(default=0)
    saldo_tunai = models.BigIntegerField(default=0)
    asal = models.CharField(max_length=10, choices=ASAL, default=ASAL_MANUAL)
    diisi_oleh = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    diperbarui_pada = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["tahun", "bulan", "sumber_dana"]
        constraints = [
            models.UniqueConstraint(
                fields=["tahun", "bulan", "sumber_dana"], name="uniq_saldo_awal_bku_tahun_bulan_sumber"
            )
        ]
        verbose_name = "Saldo awal BKU bulanan"
        verbose_name_plural = "Saldo awal BKU bulanan"

    def __str__(self) -> str:
        return f"Saldo awal {self.tahun}-{self.bulan:02d} {self.sumber_dana}: bank {self.saldo_bank} tunai {self.saldo_tunai}"

    @property
    def total(self) -> int:
        return int(self.saldo_bank or 0) + int(self.saldo_tunai or 0)


class PenutupanBKU(models.Model):
    """Snapshot penutupan BKU bulanan per sumber dana (saldo bank, tunai, pejabat)."""

    tahun = models.IntegerField(db_index=True)
    bulan = models.PositiveSmallIntegerField(choices=BULAN_CHOICES, db_index=True)
    sumber_dana = models.ForeignKey(SumberDana, on_delete=models.CASCADE, related_name="penutupan_bku")
    tanggal_tutup = models.DateField(help_text="Tanggal dokumen penutupan (biasanya akhir bulan).")
    tempat = models.CharField(max_length=120, blank=True)
    saldo_bank = models.BigIntegerField(default=0)
    saldo_tunai = models.BigIntegerField(default=0)
    total_saldo = models.BigIntegerField(default=0)
    total_penerimaan = models.BigIntegerField(default=0)
    total_pengeluaran = models.BigIntegerField(default=0)
    nama_kepsek = models.CharField(max_length=150, blank=True)
    nip_kepsek = models.CharField(max_length=64, blank=True)
    nama_bendahara = models.CharField(max_length=150, blank=True)
    nip_bendahara = models.CharField(max_length=64, blank=True)
    ditutup_oleh = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    ditutup_pada = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["tahun", "bulan", "sumber_dana"]
        constraints = [
            models.UniqueConstraint(
                fields=["tahun", "bulan", "sumber_dana"], name="uniq_penutupan_bku_tahun_bulan_sumber"
            )
        ]
        verbose_name = "Penutupan BKU"
        verbose_name_plural = "Penutupan BKU"

    def __str__(self) -> str:
        return f"Penutupan {self.tahun}-{self.bulan:02d} {self.sumber_dana}"


class Transaksi(models.Model):
    ASAL_ARKAS = "ARKAS"
    ASAL_LOKAL = "LOKAL"
    ASAL = [(ASAL_ARKAS, "Sync ARKAS"), (ASAL_LOKAL, "Input lokal")]

    POS_BANK = "BANK"
    POS_TUNAI = "TUNAI"
    POS_KAS = [
        (POS_BANK, "Bank / Non Tunai"),
        (POS_TUNAI, "Kas Tunai"),
    ]

    JENIS_BELANJA = "BELANJA"
    JENIS_PENERIMAAN = "PENERIMAAN"
    JENIS_TRANSFER = "TRANSFER"
    JENIS_SETORAN = "SETORAN"
    JENIS_DANA_PUSAT = "DANA_PUSAT"
    JENIS_MUTASI = [
        (JENIS_BELANJA, "Belanja (BPU)"),
        (JENIS_PENERIMAAN, "Penerimaan (BNU)"),
        (JENIS_DANA_PUSAT, "Terima Dana dari Pusat"),
        (JENIS_TRANSFER, "Tarik Tunai / Pergeseran"),
        (JENIS_SETORAN, "Setor Pajak / SIPLah"),
    ]
    JENIS_DIHITUNG_REALISASI = (JENIS_BELANJA, JENIS_PENERIMAAN)

    TAHAP_1 = "1"
    TAHAP_2 = "2"
    TAHAP_PENERIMAAN = [
        (TAHAP_1, "Tahap 1"),
        (TAHAP_2, "Tahap 2"),
    ]

    arkas_id = models.CharField(max_length=64, unique=True, null=True, blank=True)
    asal = models.CharField(max_length=8, choices=ASAL, default=ASAL_ARKAS)

    versi = models.ForeignKey(AnggaranVersi, null=True, blank=True, on_delete=models.SET_NULL, related_name="transaksi")
    tahun = models.IntegerField(db_index=True)
    sumber_dana = models.ForeignKey(SumberDana, null=True, blank=True, on_delete=models.SET_NULL, related_name="transaksi")

    tanggal = models.DateField(db_index=True, help_text="Tanggal pencatatan BKU (saat dana tunai/non tunai tersedia).")
    tanggal_kegiatan = models.DateField(
        null=True,
        blank=True,
        help_text="Tanggal nyata kegiatan/transaksi (boleh lebih awal dari tanggal pencatatan BKU).",
    )
    no_bukti = models.CharField(max_length=64, blank=True, db_index=True)
    kode_bku = models.CharField(max_length=8, default="BPU", db_index=True)
    nama_bku = models.CharField(max_length=64, blank=True)
    METODE_TUNAI = "TUNAI"
    METODE_SIPLAH = "SIPLAH"
    METODE_EKSTRAKURIKULER = "EKSTRAKURIKULER"
    METODE_PEMBAYARAN = [
        (METODE_TUNAI, "Tunai"),
        (METODE_SIPLAH, "SIPLah"),
        (METODE_EKSTRAKURIKULER, "Ekstrakurikuler"),
    ]
    metode_pembayaran = models.CharField(
        max_length=20,
        choices=METODE_PEMBAYARAN,
        default=METODE_TUNAI,
        db_index=True,
        verbose_name="Kriteria pembayaran",
        help_text="Kriteria pembayaran BKU: Tunai, SIPLah, atau Ekstrakurikuler.",
    )
    kode_rekening = models.CharField(max_length=40, blank=True, db_index=True)
    uraian = models.TextField(blank=True)
    saldo = models.BigIntegerField(default=0)

    pos_kas = models.CharField(
        max_length=8,
        choices=POS_KAS,
        default=POS_BANK,
        db_index=True,
        help_text="Posisi kas BKU: Bank/Non Tunai (SIPLah) atau Kas Tunai (Tunai/Ekstrakurikuler).",
    )
    jenis_mutasi = models.CharField(
        max_length=16,
        choices=JENIS_MUTASI,
        default=JENIS_PENERIMAAN,
        db_index=True,
        help_text="Jenis mutasi BKU; transfer dan setoran pajak/SIPLah tidak dihitung sebagai realisasi belanja.",
    )
    pasangan = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="Baris pasangan untuk transaksi Tarik Tunai / Pergeseran Uang di Bank.",
    )
    tanggal_transfer = models.DateField(
        null=True,
        blank=True,
        help_text="Tanggal transfer dana dari pusat (khusus Terima Dana dari Pusat).",
    )
    tahap = models.CharField(
        max_length=4,
        choices=TAHAP_PENERIMAAN,
        blank=True,
        default="",
        help_text="Tahap penerimaan dana dari pusat dalam satu tahun (Tahap 1 / Tahap 2).",
    )

    kelompok = models.ForeignKey(KelompokBelanja, null=True, blank=True, on_delete=models.PROTECT, related_name="transaksi")

    # Konteks RAPBS (untuk teks BEND26 dan kontrol anggaran bulanan)
    rapbs_periode = models.ForeignKey(
        RapbsPeriode, null=True, blank=True, on_delete=models.SET_NULL, related_name="transaksi"
    )
    rapbs_bulan = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        db_index=True,
        choices=BULAN_CHOICES,
        help_text=(
            "Bulan anggaran RAPBS (1-12) yang dipakai transaksi. Disimpan terpisah dari "
            "relasi baris RAPBS agar pemakaian anggaran tetap terpadan antarversi "
            "(AWAL/PERGESERAN/PERUBAHAN) walau ID baris RAPBS berubah."
        ),
    )
    rapbs_arkas_id = models.CharField(max_length=64, blank=True)
    uraian_rapbs = models.TextField(blank=True)
    program = models.CharField(max_length=255, blank=True)
    sub_program = models.CharField(max_length=255, blank=True)
    sub_kegiatan = models.CharField(max_length=255, blank=True)

    # Flag pajak dari ARKAS
    is_ppn = models.BooleanField(default=False)
    is_pph_21 = models.BooleanField(default=False)
    is_pph_22 = models.BooleanField(default=False)
    is_pph_23 = models.BooleanField(default=False)
    is_pph_4 = models.BooleanField(default=False)

    # Pajak dipungut yang tersimpan untuk BEND26 (informasi, tidak mengurangi
    # saldo BKU/realisasi). Default otomatis dihitung dari kode rekening saat entri.
    pajak_otomatis = models.BooleanField(
        default=True,
        help_text="True = pajak dihitung otomatis dari kode rekening & nilai bruto; False = nominal manual.",
    )
    pajak_ppn = models.BigIntegerField(default=0)
    pajak_pph21 = models.BigIntegerField(default=0)
    pajak_pph22 = models.BigIntegerField(default=0)
    pajak_pph23 = models.BigIntegerField(default=0)
    pajak_pph4 = models.BigIntegerField(default=0, verbose_name="PHR 8% / PPh 4 ayat (2)")

    # Kolom khusus cetak BEND26 (disunting pengguna, tidak ditimpa sync)
    teks_bend26 = models.TextField(blank=True, help_text="Teks lengkap 'Yaitu untuk pembayaran ...' pada BEND26")
    bkp_rek = models.CharField(max_length=64, blank=True, help_text="Nilai 'BKP Rek' pada BEND26 (kosong = kode rekening)")

    ada_di_arkas = models.BooleanField(default=True)
    fingerprint = models.CharField(max_length=64, blank=True)

    dibuat_oleh = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    dibuat_pada = models.DateTimeField(auto_now_add=True)
    diperbarui_pada = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-tanggal", "-id"]
        indexes = [
            models.Index(fields=["tahun", "sumber_dana", "kelompok"]),
            models.Index(fields=["tahun", "kode_bku"]),
        ]
        verbose_name = "Transaksi"
        verbose_name_plural = "Transaksi"

    def __str__(self) -> str:
        return f"{self.no_bukti or '-'} {self.tanggal} {self.uraian[:40]}"

    @property
    def dihitung_realisasi(self) -> bool:
        """Transaksi yang dihitung sebagai realisasi kelompok."""
        return (
            self.ada_di_arkas
            and self.kode_bku in ("BNU", "BPU")
            and self.jenis_mutasi in self.JENIS_DIHITUNG_REALISASI
            and (self.saldo or 0) > 0
            and self.kelompok_id is not None
        )

    @property
    def penerimaan(self) -> int:
        return int(self.saldo or 0) if self.kode_bku == "BNU" else 0

    @property
    def pengeluaran(self) -> int:
        return int(self.saldo or 0) if self.kode_bku == "BPU" else 0

    @property
    def non_tunai(self) -> bool:
        return self.pos_kas == self.POS_BANK

    @property
    def pajak_total(self) -> int:
        return sum(
            max(int(getattr(self, f) or 0), 0)
            for f in ("pajak_ppn", "pajak_pph21", "pajak_pph22", "pajak_pph23", "pajak_pph4")
        )

    @property
    def pajak_rincian(self) -> list[tuple[str, int]]:
        from .pajak import rincian_pajak

        return rincian_pajak(self)

    @property
    def kelompok_kode(self) -> str:
        return self.kelompok.kode if self.kelompok_id else ""

    @property
    def bulan(self) -> int | None:
        return self.tanggal.month if self.tanggal else None

    @property
    def tanggal_nyata(self):
        """Tanggal kegiatan/transaksi nyata; fallback ke tanggal pencatatan BKU."""
        return self.tanggal_kegiatan or self.tanggal

    @property
    def nama_bulan(self) -> str:
        return BULAN_ID[self.bulan - 1] if self.bulan else ""


class AnomaliImpor(models.Model):
    JENIS_LINTAS_KELOMPOK = "LINTAS_KELOMPOK"
    JENIS_LAIN = "LAIN"
    JENIS = [
        (JENIS_LINTAS_KELOMPOK, "Pergeseran lintas kelompok"),
        (JENIS_LAIN, "Lainnya"),
    ]

    versi = models.ForeignKey(AnggaranVersi, null=True, blank=True, on_delete=models.CASCADE, related_name="anomali")
    tahun = models.IntegerField(default=0, db_index=True)
    nama_sumber_dana = models.CharField(max_length=150, blank=True)
    jenis = models.CharField(max_length=32, choices=JENIS, default=JENIS_LINTAS_KELOMPOK)
    deskripsi = models.TextField(blank=True)
    detail = models.JSONField(default=dict, blank=True)
    diakui = models.BooleanField(default=False)
    diakui_oleh = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    dibuat_pada = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-tahun", "-id"]
        constraints = [models.UniqueConstraint(fields=["versi", "jenis"], name="uniq_anomali_versi_jenis")]
        verbose_name = "Anomali impor"
        verbose_name_plural = "Anomali impor"

    def __str__(self) -> str:
        return f"{self.tahun} {self.nama_sumber_dana}: {self.deskripsi[:60]}"


class AuditLog(models.Model):
    waktu = models.DateTimeField(auto_now_add=True, db_index=True)
    pengguna = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    aksi = models.CharField(max_length=64)
    objek = models.CharField(max_length=64, blank=True)
    objek_id = models.CharField(max_length=64, blank=True)
    keterangan = models.TextField(blank=True)
    detail = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-waktu", "-id"]
        verbose_name = "Audit log"
        verbose_name_plural = "Audit log"


class RekonPeriode(models.Model):
    """Wadah rekonsiliasi bulanan/tahunan per sumber dana.

    Data saldo, mutasi, dan realisasi dihitung otomatis dari ``Transaksi``
    (lewat ``get_rekon_data``); kolom ``penyesuaian`` menyimpan override manual
    per dokumen tanpa mengubah data transaksi asli. Struktur JSON ``penyesuaian``
    didokumentasikan di ``services.get_rekon_data``.
    """

    TIPE_BULANAN = "BULANAN"
    TIPE_TAHUNAN = "TAHUNAN"
    TIPE_CHOICES = [
        (TIPE_BULANAN, "Bulanan"),
        (TIPE_TAHUNAN, "Tahunan (Akhir Tahun)"),
    ]

    STATUS_DRAFT = "DRAFT"
    STATUS_SELESAI = "SELESAI"
    STATUS_CHOICES = [
        (STATUS_DRAFT, "Draft"),
        (STATUS_SELESAI, "Selesai"),
    ]

    tahun = models.PositiveIntegerField(db_index=True)
    bulan = models.PositiveIntegerField(null=True, blank=True, help_text="Kosong untuk rekonsiliasi tahunan.")
    tipe = models.CharField(max_length=10, choices=TIPE_CHOICES, default=TIPE_BULANAN, db_index=True)
    sumber_dana = models.ForeignKey(
        SumberDana,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rekon_periode",
        help_text="Sumber dana utama yang direkonsiliasi (mis. BOS Reguler).",
    )

    # Personel: nama petugas diisi manual; KS & Bendahara diambil dari database
    # (PenjabTahun; FK User terisi otomatis bila akun dengan nama sama tersedia).
    petugas_rekon = models.CharField(max_length=255)
    petugas_rekon_2 = models.CharField(max_length=150, blank=True)
    kepala_sekolah = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="rekon_ks"
    )
    bendahara = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="rekon_bendahara"
    )

    tanggal_rekon = models.DateField(null=True, blank=True, help_text="Tanggal dokumen; kosong = akhir bulan/tahun.")
    penyesuaian = models.JSONField(default=dict, blank=True, help_text="Override manual per dokumen (JSON).")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_DRAFT, db_index=True)
    catatan = models.TextField(blank=True)

    tanggal_selesai = models.DateTimeField(null=True, blank=True)
    dibuat_pada = models.DateTimeField(auto_now_add=True)
    dibuat_oleh = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="rekon_creator"
    )

    class Meta:
        ordering = ["-tahun", "-bulan", "-dibuat_pada", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["tahun", "tipe", "bulan", "sumber_dana"],
                name="uniq_rekon_periode_tahun_tipe_bulan_sumber",
                nulls_distinct=False,
            )
        ]
        verbose_name = "Periode Rekonsiliasi"
        verbose_name_plural = "Periode Rekonsiliasi"

    def save(self, *args, **kwargs):
        if self.tipe == self.TIPE_TAHUNAN:
            self.bulan = None
        super().save(*args, **kwargs)

    @property
    def label_periode(self) -> str:
        if self.tipe == self.TIPE_TAHUNAN or not self.bulan:
            return f"Tahun {self.tahun}"
        nama_bulan = dict(BULAN_CHOICES).get(self.bulan, str(self.bulan))
        return f"{nama_bulan} {self.tahun}"

    def __str__(self) -> str:
        label = f"{self.tahun}" if self.tipe == "TAHUNAN" else f"{self.tahun}-{self.bulan or 0:02d}"
        return f"Rekon {label} ({self.get_tipe_display()})"
