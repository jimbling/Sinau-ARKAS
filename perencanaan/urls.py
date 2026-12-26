from django.urls import path

from . import views

app_name = "perencanaan"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    # Satuan pendidikan
    path("satuan/", views.satuan_list, name="satuan_list"),
    path("satuan/baru/", views.satuan_baru, name="satuan_baru"),
    path("satuan/impor/", views.satuan_impor, name="satuan_impor"),
    path("satuan/<int:pk>/", views.satuan_detail, name="satuan_detail"),
    path("satuan/<int:pk>/ubah/", views.satuan_ubah, name="satuan_ubah"),
    path("satuan/<int:pk>/hapus/", views.satuan_hapus, name="satuan_hapus"),
    path("satuan/<int:pk>/impor/", views.satuan_impor, name="satuan_impor_detail"),
    # Rapor pendidikan
    path("rapor/", views.rapor_list, name="rapor_list"),
    path("rapor/unggah/", views.rapor_upload, name="rapor_upload"),
    path("rapor/<int:pk>/", views.rapor_detail, name="rapor_detail"),
    path("rapor/<int:pk>/hapus/", views.rapor_hapus, name="rapor_hapus"),
    path("rapor/<int:pk>/unduh/", views.rapor_unduh, name="rapor_unduh"),
    # Dokumen perencanaan
    path("dokumen/", views.dokumen_list, name="dokumen_list"),
    path("dokumen/generate/", views.dokumen_generate, name="dokumen_generate"),
    path("dokumen/<int:pk>/", views.dokumen_detail, name="dokumen_detail"),
    path("dokumen/<int:pk>/pratinjau/", views.dokumen_pratinjau, name="dokumen_pratinjau"),
    path("dokumen/<int:pk>/pratinjau/pdf/", views.dokumen_pratinjau_pdf, name="dokumen_pratinjau_pdf"),
    path("dokumen/<int:pk>/pratinjau/visi-misi/", views.dokumen_pratinjau_visi_misi, name="dokumen_pratinjau_visi_misi"),
    path("dokumen/<int:pk>/regenerasi/", views.dokumen_regenerasi, name="dokumen_regenerasi"),
    path("dokumen/<int:pk>/status/", views.dokumen_status, name="dokumen_status"),
    path("dokumen/<int:pk>/hapus/", views.dokumen_hapus, name="dokumen_hapus"),
    path("dokumen/<int:pk>/evaluasi-otomatis/", views.evaluasi_otomatis, name="evaluasi_otomatis"),
    path("dokumen/<int:pk>/evaluasi-manual/", views.evaluasi_manual, name="evaluasi_manual"),
    path("dokumen/<int:dok_pk>/program/tambah/", views.program_tambah, name="program_tambah"),
    path("dokumen/<int:dok_pk>/anggaran/tambah/", views.anggaran_tambah, name="anggaran_tambah"),
    path("program/<int:pk>/ubah/", views.program_ubah, name="program_ubah"),
    path("program/<int:pk>/hapus/", views.program_hapus, name="program_hapus"),
    path("anggaran/<int:pk>/ubah/", views.anggaran_ubah, name="anggaran_ubah"),
    path("anggaran/<int:pk>/hapus/", views.anggaran_hapus, name="anggaran_hapus"),
    path("berkas/<int:pk>/unduh/", views.berkas_unduh, name="berkas_unduh"),
    # Dokumen acuan & relevansi
    path("acuan/", views.acuan_list, name="acuan_list"),
    path("acuan/unggah/", views.acuan_upload, name="acuan_upload"),
    path("acuan/<int:pk>/", views.acuan_detail, name="acuan_detail"),
    path("acuan/<int:pk>/analisis/", views.acuan_detail, name="acuan_analisis"),
    path("acuan/<int:pk>/hapus/", views.acuan_hapus, name="acuan_hapus"),
    # Konfigurasi AI
    path("ai/", views.konfigurasi_ai, name="konfigurasi_ai"),
]
