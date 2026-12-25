from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

app_name = "bridge"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path(
        "masuk/",
        auth_views.LoginView.as_view(template_name="bridge/login.html", redirect_authenticated_user=True),
        name="login",
    ),
    path("keluar/", auth_views.LogoutView.as_view(), name="logout"),
    path("sinkron/", views.sinkron, name="sinkron"),
    path("sinkron/mulai/", views.sinkron_mulai, name="sinkron_mulai"),
    path("sinkron/<int:pk>/terapkan/", views.sinkron_terapkan, name="sinkron_terapkan"),
    path("sinkron/<int:pk>/batal/", views.sinkron_batal, name="sinkron_batal"),
    path("pagu/", views.pagu_list, name="pagu_list"),
    path("pagu/<int:pk>/", views.pagu_detail, name="pagu_detail"),
    path("transaksi/", views.transaksi_list, name="transaksi_list"),
    path("transaksi/baru/", views.transaksi_baru, name="transaksi_baru"),
    path("transaksi/<int:pk>/ubah/", views.transaksi_ubah, name="transaksi_ubah"),
    path("transaksi/<int:pk>/hapus/", views.transaksi_hapus, name="transaksi_hapus"),
    path("bku/", views.bku_workspace, name="bku_workspace"),
    path("bku/<int:tahun>/<int:bulan>/", views.bku_bulanan, name="bku_bulanan"),
    path("bku/<int:tahun>/<int:bulan>/saldo-awal/", views.bku_saldo_awal, name="bku_saldo_awal"),
    path("bku/<int:tahun>/<int:bulan>/tambah/<str:jenis>/", views.bku_tambah, name="bku_tambah"),
    path("bku/<int:tahun>/<int:bulan>/cetak/", views.bku_cetak, name="bku_cetak"),
    path("bku/terima/<int:pk>/ubah/", views.bku_terima_ubah, name="bku_terima_ubah"),
    path("bku/transfer/<int:pk>/ubah/", views.bku_transfer_ubah, name="bku_transfer_ubah"),
    path("bku/setoran/<int:pk>/ubah/", views.bku_setoran_ubah, name="bku_setoran_ubah"),
    path("bku/<int:tahun>/<int:bulan>/tutup/", views.bku_tutup, name="bku_tutup"),
    path("bku/<int:tahun>/<int:bulan>/buka/", views.bku_buka, name="bku_buka"),
    path("mapping/", views.mapping_list, name="mapping_list"),
    path("anomali/", views.anomali_list, name="anomali_list"),
    path("cetak/bend26/", views.cetak_pilih, name="cetak_pilih"),
    path("cetak/bend26/pratinjau/", views.cetak_preview, name="cetak_preview"),
    path("cetak/bend26/catat/", views.catat_cetak_bend26, name="catat_cetak_bend26"),
    path("cetak/bend26/pdf/", views.cetak_pdf, name="cetak_pdf"),
    path("audit/", views.audit_list, name="audit_list"),
    path("akun/", views.akun_saya, name="akun_saya"),
    path("akun/sandi/", views.akun_ganti_sandi, name="akun_ganti_sandi"),
    path("akun/kelola/", views.akun_list, name="akun_list"),
    path("akun/kelola/baru/", views.akun_baru, name="akun_baru"),
    path("akun/kelola/<int:pk>/ubah/", views.akun_ubah, name="akun_ubah"),
    path("akun/kelola/<int:pk>/sandi/", views.akun_reset_sandi, name="akun_reset_sandi"),
    path("pengaturan/", views.pengaturan, name="pengaturan"),
]
