from django.contrib import admin

from .models import (
    AnggaranVersi,
    AnomaliImpor,
    AuditLog,
    ImportBatch,
    KelompokBelanja,
    MappingRekening,
    PaguKelompok,
    PenjabTahun,
    PeriodeBKU,
    ProfilSekolah,
    RapbsItem,
    RapbsPeriode,
    SumberDana,
    Transaksi,
)


@admin.register(ProfilSekolah)
class ProfilSekolahAdmin(admin.ModelAdmin):
    list_display = ("nama", "npsn", "kecamatan", "kabupaten", "provinsi")


@admin.register(PenjabTahun)
class PenjabTahunAdmin(admin.ModelAdmin):
    list_display = ("tahun", "nama_kepsek", "nip_kepsek", "nama_bendahara", "nip_bendahara")


@admin.register(SumberDana)
class SumberDanaAdmin(admin.ModelAdmin):
    list_display = ("arkas_id", "kode", "nama")


@admin.register(KelompokBelanja)
class KelompokBelanjaAdmin(admin.ModelAdmin):
    list_display = ("urutan", "kode", "nama", "aturan")


class PaguInline(admin.TabularInline):
    model = PaguKelompok
    extra = 0


@admin.register(AnggaranVersi)
class AnggaranVersiAdmin(admin.ModelAdmin):
    list_display = ("tahun", "nama_sumber_dana", "is_revisi", "jenis_versi", "nomor_versi", "is_approve", "is_terkini", "total_pagu", "anomali_lintas_kelompok")
    list_filter = ("tahun", "jenis_versi", "is_approve", "is_terkini", "anomali_lintas_kelompok", "dihapus_di_arkas")
    search_fields = ("nama_sumber_dana", "arkas_id")
    inlines = [PaguInline]


@admin.register(RapbsItem)
class RapbsItemAdmin(admin.ModelAdmin):
    list_display = ("versi", "kode_rekening", "uraian", "volume", "satuan", "harga_satuan", "jumlah")
    search_fields = ("kode_rekening", "uraian")
    list_filter = ("versi__tahun",)


@admin.register(RapbsPeriode)
class RapbsPeriodeAdmin(admin.ModelAdmin):
    list_display = ("versi", "bulan", "kode_rekening", "nama_rekening", "uraian", "volume", "satuan", "harga_satuan", "jumlah")
    list_filter = ("versi__tahun", "bulan")
    search_fields = ("kode_rekening", "uraian")


@admin.register(PeriodeBKU)
class PeriodeBKUAdmin(admin.ModelAdmin):
    list_display = ("tahun", "bulan", "status", "dibuka_pada", "ditutup_pada")
    list_filter = ("tahun", "status")


@admin.register(Transaksi)
class TransaksiAdmin(admin.ModelAdmin):
    list_display = ("tanggal", "tahun", "no_bukti", "kode_bku", "metode_pembayaran", "kode_rekening", "uraian", "saldo", "kelompok", "asal", "ada_di_arkas")
    list_filter = ("tahun", "asal", "kode_bku", "metode_pembayaran", "kelompok", "ada_di_arkas")
    search_fields = ("no_bukti", "uraian", "kode_rekening", "arkas_id")
    date_hierarchy = "tanggal"


@admin.register(MappingRekening)
class MappingRekeningAdmin(admin.ModelAdmin):
    list_display = ("kode_rekening", "kelompok", "diubah_oleh", "diperbarui_pada")


@admin.register(ImportBatch)
class ImportBatchAdmin(admin.ModelAdmin):
    list_display = ("id", "mulai", "selesai", "status", "dipicu_oleh", "sumber_hash")
    list_filter = ("status",)


@admin.register(AnomaliImpor)
class AnomaliImporAdmin(admin.ModelAdmin):
    list_display = ("tahun", "nama_sumber_dana", "jenis", "versi", "diakui", "dibuat_pada")
    list_filter = ("tahun", "jenis", "diakui")


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("waktu", "pengguna", "aksi", "objek", "objek_id", "keterangan")
    list_filter = ("aksi",)
    readonly_fields = ("waktu", "pengguna", "aksi", "objek", "objek_id", "keterangan", "detail")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
