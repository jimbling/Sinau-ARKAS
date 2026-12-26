from django.contrib import admin

from .models import (
    DokumenAcuan,
    DokumenPerencanaan,
    EvaluasiDokumen,
    FileDokumen,
    IndikatorRapor,
    ItemAnggaran,
    ItemProgram,
    KonfigurasiAI,
    RaporPendidikan,
    RekomendasiPBD,
    SatuanPendidikan,
)


@admin.register(SatuanPendidikan)
class SatuanPendidikanAdmin(admin.ModelAdmin):
    list_display = ("npsn", "nama", "jenjang", "kabupaten", "jumlah_siswa", "aktif")
    search_fields = ("npsn", "nama", "kabupaten", "kecamatan")
    list_filter = ("jenjang", "aktif")


@admin.register(RaporPendidikan)
class RaporPendidikanAdmin(admin.ModelAdmin):
    list_display = ("satuan", "tahun", "judul", "diunggah_pada")
    list_filter = ("tahun",)
    search_fields = ("satuan__nama", "satuan__npsn")


@admin.register(IndikatorRapor)
class IndikatorRaporAdmin(admin.ModelAdmin):
    list_display = ("rapor", "kode", "nama", "level", "capaian", "skor_text")
    list_filter = ("level",)
    search_fields = ("kode", "nama")


@admin.register(RekomendasiPBD)
class RekomendasiPBDAdmin(admin.ModelAdmin):
    list_display = ("rapor", "jenis", "no_urut", "indikator_kode", "indikator_nama", "akar_nama")
    list_filter = ("jenis",)
    search_fields = ("indikator_nama", "akar_nama")


class ItemProgramInline(admin.TabularInline):
    model = ItemProgram
    extra = 0
    fields = ("urutan", "prioritas", "indikator_nama", "benahi", "kegiatan", "perlu_biaya", "sumber_pembiayaan")


class ItemAnggaranInline(admin.TabularInline):
    model = ItemAnggaran
    extra = 0
    fields = ("urutan", "tahun_ke", "uraian", "bulan", "jumlah", "satuan", "harga_satuan", "total", "sumber_pembiayaan")


@admin.register(DokumenPerencanaan)
class DokumenPerencanaanAdmin(admin.ModelAdmin):
    list_display = ("judul", "jenis", "satuan", "tahun_awal", "tahun_akhir", "status", "versi", "diperbarui_pada")
    list_filter = ("jenis", "status", "mode_analisis")
    search_fields = ("judul", "satuan__nama", "satuan__npsn")
    inlines = [ItemProgramInline, ItemAnggaranInline]


@admin.register(FileDokumen)
class FileDokumenAdmin(admin.ModelAdmin):
    list_display = ("dokumen", "jenis", "versi", "nama_file", "ukuran", "dibuat_pada")
    list_filter = ("jenis", "versi")


@admin.register(EvaluasiDokumen)
class EvaluasiDokumenAdmin(admin.ModelAdmin):
    list_display = ("dokumen", "versi", "sumber", "status", "skor", "tanggal")
    list_filter = ("sumber", "status")


@admin.register(DokumenAcuan)
class DokumenAcuanAdmin(admin.ModelAdmin):
    list_display = ("judul", "jenis", "tahun_awal", "tahun_akhir", "satuan", "diunggah_pada")
    list_filter = ("jenis",)


@admin.register(KonfigurasiAI)
class KonfigurasiAIAdmin(admin.ModelAdmin):
    list_display = ("aktif", "base_url", "model", "diperbarui_pada")

    def has_add_permission(self, request):
        return not KonfigurasiAI.objects.exists()
