from __future__ import annotations

import calendar
import logging
import os
from collections import defaultdict
from datetime import date

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Max, Q, Sum
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import arkas_sync, runtime_config
from .akun import boleh_kelola_akun, label_peran, pastikan_grup, peran_pengguna
from .arkas_reader import ArkasError
from .dialog import pilih_file_arkas
from .forms import (
    REKON_BARIS_BELANJA,
    REKON_OV_ANGKA,
    REKON_OV_TANGGAL,
    REKON_OV_TEKS,
    AkunSayaForm,
    ArkasConfigForm,
    GantiSandiForm,
    MappingForm,
    PenggunaBaruForm,
    PenggunaUbahForm,
    ProfilForm,
    RekonPeriodeForm,
    ResetSandiForm,
    SaldoAwalForm,
    SetoranForm,
    SetupWizardForm,
    TerimaDanaForm,
    TransaksiArkassEditForm,
    TransaksiLokalForm,
    TransferKasForm,
)
from .mapping import (
    BULAN_ID,
    KELOMPOK,
    KELOMPOK_KODE,
    KELOMPOK_NAMA,
    format_rupiah,
    format_tanggal_panjang,
    kelompok_otomatis,
)
from .models import (
    AnggaranVersi,
    AnomaliImpor,
    AuditLog,
    ImportBatch,
    KelompokBelanja,
    MappingRekening,
    PaguKelompok,
    PenjabTahun,
    PenutupanBKU,
    PeriodeBKU,
    ProfilSekolah,
    RapbsItem,
    RapbsPeriode,
    RekonPeriode,
    SaldoAwalBulanan,
    SumberDana,
    Transaksi,
)
from .services import (
    PaguTerlampaui,
    TAHUN_BKU_MULAI,
    boleh_ubah,
    buka_kembali,
    catat_audit,
    daftar_sumber_dana,
    daftar_tahun,
    data_slip_bend26,
    get_rekon_data,
    hapus_mapping,
    hitung_bku_bulanan,
    keterangan_terima_dana,
    kelompok_untuk_kode,
    pastikan_periode_tahun,
    penjab_untuk_tahun,
    periksa_dan_simpan_terima_dana,
    periksa_dan_simpan_transaksi,
    periode_aktif,
    pos_kas_dari_metode,
    rapbs_induk_bulanan,
    rekap_bulanan_tahun,
    rekap_pagu_kelompok,
    rekap_tahun,
    saldo_awal_efektif,
    simpan_saldo_awal_manual,
    simpan_transfer_kas,
    teks_bend26_default,
    tutup_buku,
    ubah_mapping,
    ubah_transfer_kas,
    validasi_hapus_transaksi,
    versi_terkini_list,
)
from .versi import perbandingan_model, status_versi_model

log = logging.getLogger("bridge.views")


def _to_int(nilai, default=None):
    try:
        if nilai is None or nilai == "":
            return default
        return int(nilai)
    except (TypeError, ValueError):
        return default


def _wajib_boleh_ubah(request) -> bool:
    if boleh_ubah(request.user):
        return True
    messages.error(request, "Anda tidak memiliki hak untuk melakukan aksi ini (hanya Admin/Bendahara).")
    return False


# ---------------------------------------------------------------------------
# Wizard awal instalasi & pemilih file ARKAS
# ---------------------------------------------------------------------------
def _arkas_default_path() -> str:
    bawaan = os.path.join(os.environ.get("APPDATA", str(os.path.expanduser("~"))), "Arkas", "arkas.db")
    if os.path.isfile(bawaan):
        return bawaan
    return bawaan


def setup(request):
    """Wizard awal: buat Admin pertama + atur lokasi/kunci ARKAS."""
    User = get_user_model()
    if User.objects.exists():
        return redirect("bridge:dashboard" if request.user.is_authenticated else "bridge:login")

    if request.method == "POST":
        form = SetupWizardForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            nama_depan, nama_belakang = "", ""
            nama_pengguna = (data.get("nama") or "").strip().split(" ", 1)
            if nama_pengguna and nama_pengguna[0]:
                nama_depan = nama_pengguna[0]
                nama_belakang = nama_pengguna[1] if len(nama_pengguna) > 1 else ""
            with transaction.atomic():
                user = User.objects.create_user(
                    username=data["username"],
                    email=data.get("email") or "",
                    password=data["password1"],
                    first_name=nama_depan,
                    last_name=nama_belakang,
                )
                user.is_superuser = True
                user.is_staff = True
                user.save(update_fields=["is_superuser", "is_staff"])
                pastikan_grup()
            if not data.get("lewati_arkas"):
                runtime_config.simpan_arkas_config(data["arkas_db_file"], data["arkas_db_key"])
            catat_audit(user, "AKUN_TAMBAH", "User", str(user.pk), "Akun Admin pertama dibuat melalui wizard awal.", {})
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            if data.get("lewati_arkas"):
                messages.info(request, "Akun Admin berhasil dibuat. Atur lokasi dan kunci ARKAS di menu Pengaturan.")
                return redirect("bridge:pengaturan")
            try:
                batch = arkas_sync.mulai_sync(user)
                if batch.status == "MENUNGGU_KONFIRMASI":
                    messages.warning(
                        request,
                        "Data ARKAS berhasil dibaca. Periksa ringkasan sinkronisasi lalu klik Konfirmasi & Terapkan.",
                    )
                elif batch.status == "TIDAK_ADA_PERUBAHAN":
                    messages.info(request, batch.pesan or "Data ARKAS sudah sama.")
                else:
                    messages.success(request, batch.pesan or "Sinkronisasi ARKAS selesai.")
            except Exception as exc:  # noqa: BLE001
                log.exception("Sync awal melalui wizard gagal")
                messages.warning(request, f"Akun dibuat, tetapi sinkronisasi awal gagal: {exc}")
            return redirect("bridge:sinkron")
    else:
        file_awal = runtime_config.baca_config().get("arkas_db_file") or settings.ARKAS_DB_FILE or _arkas_default_path()
        form = SetupWizardForm(
            initial={
                "arkas_db_file": file_awal,
                "arkas_db_key": runtime_config.baca_config().get("arkas_db_key") or settings.ARKAS_DB_KEY or "",
            }
        )
    return render(
        request,
        "bridge/setup.html",
        {
            "form": form,
            "judul": "Persiapan Awal",
            "port_web": runtime_config.baca_config().get("web_port", runtime_config.PORT_WEB_UTAMA),
        },
    )


def setup_pilih_file(request):
    """Buka dialog file Windows untuk memilih arkas.db (hanya lokal)."""
    if not get_user_model().objects.exists():
        boleh = True
    else:
        boleh = request.user.is_authenticated and boleh_ubah(request.user)
    if not boleh:
        return JsonResponse({"ok": False, "pesan": "Tidak diizinkan."}, status=403)
    path = pilih_file_arkas()
    return JsonResponse({"ok": bool(path), "path": path})


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
@login_required
def dashboard(request):
    tahun_tersedia = daftar_tahun()
    tahun = _to_int(request.GET.get("tahun"))
    if tahun not in tahun_tersedia:
        tahun = tahun_tersedia[0] if tahun_tersedia else timezone.localdate().year
    sumber_tersedia = daftar_sumber_dana(tahun) if tahun_tersedia else []
    sumber_id = _to_int(request.GET.get("sumber"))
    if sumber_id not in [s.id for s in sumber_tersedia]:
        sumber_id = None
    rekap = rekap_tahun(tahun, sumber_id) if tahun_tersedia else None
    anomali = list(AnomaliImpor.objects.select_related("versi").order_by("-tahun", "-id")[:5])
    batch_terakhir = ImportBatch.objects.first()
    jumlah_transaksi = Transaksi.objects.filter(ada_di_arkas=True).count()
    konteks = {
        "tahun": tahun,
        "tahun_tersedia": tahun_tersedia,
        "sumber_tersedia": sumber_tersedia,
        "sumber_id": sumber_id,
        "rekap": rekap,
        "anomali": anomali,
        "batch_terakhir": batch_terakhir,
        "jumlah_transaksi": jumlah_transaksi,
        "judul": "Dashboard",
    }
    return render(request, "bridge/dashboard.html", konteks)


# ---------------------------------------------------------------------------
# Sinkronisasi ARKAS
# ---------------------------------------------------------------------------
def _info_arkas() -> dict:
    db_file = settings.ARKAS_DB_FILE
    dll = settings.ARKAS_SQLITE_DLL
    return {
        "dir": settings.ARKAS_DB_DIR,
        "db_file": db_file,
        "db_ada": bool(db_file and os.path.isfile(db_file)),
        "dll": dll,
        "dll_ada": bool(dll and os.path.isfile(dll)),
        "key_ok": bool(settings.ARKAS_DB_KEY),
    }


@login_required
def sinkron(request):
    pending = ImportBatch.objects.filter(status="MENUNGGU_KONFIRMASI").select_related("dipicu_oleh").first()
    riwayat = list(ImportBatch.objects.select_related("dipicu_oleh", "diterapkan_oleh")[:20])
    konteks = {
        "pending": pending,
        "riwayat": riwayat,
        "info": _info_arkas(),
        "jumlah_versi": AnggaranVersi.objects.filter(dihapus_di_arkas=False).count(),
        "jumlah_transaksi": Transaksi.objects.filter(asal=Transaksi.ASAL_ARKAS, ada_di_arkas=True).count(),
        "judul": "Sinkronisasi ARKAS",
    }
    return render(request, "bridge/sinkron.html", konteks)


@require_POST
@login_required
def sinkron_mulai(request):
    if not _wajib_boleh_ubah(request):
        return redirect("bridge:sinkron")
    try:
        batch = arkas_sync.mulai_sync(request.user)
        if batch.status == "TIDAK_ADA_PERUBAHAN":
            messages.info(request, batch.pesan)
        elif batch.status == "MENUNGGU_KONFIRMASI":
            messages.warning(request, "Perubahan dari ARKAS terdeteksi. Periksa ringkasan dan konfirmasi untuk mengaktifkan versi baru.")
        else:
            messages.info(request, batch.pesan or "Sync selesai.")
    except ArkasError as exc:
        messages.error(request, f"Sync gagal: {exc}")
    except Exception as exc:  # noqa: BLE001
        log.exception("Sync gagal")
        messages.error(request, f"Sync gagal: {exc}")
    return redirect("bridge:sinkron")


@require_POST
@login_required
def sinkron_terapkan(request, pk: int):
    if not _wajib_boleh_ubah(request):
        return redirect("bridge:sinkron")
    try:
        batch = arkas_sync.terapkan_batch(pk, request.user)
        if batch.status == "DITERAPKAN":
            messages.success(request, batch.pesan)
        else:
            messages.info(request, batch.pesan)
    except (ArkasError, ValueError) as exc:
        messages.error(request, f"Gagal menerapkan: {exc}")
    except Exception as exc:  # noqa: BLE001
        log.exception("Gagal menerapkan batch #%s", pk)
        messages.error(request, f"Gagal menerapkan: {exc}")
    return redirect("bridge:sinkron")


@require_POST
@login_required
def sinkron_batal(request, pk: int):
    if not _wajib_boleh_ubah(request):
        return redirect("bridge:sinkron")
    try:
        arkas_sync.batalkan_batch(pk, request.user)
        messages.info(request, "Permintaan sync dibatalkan.")
    except ImportBatch.DoesNotExist:
        messages.error(request, "Batch tidak ditemukan.")
    return redirect("bridge:sinkron")


# ---------------------------------------------------------------------------
# Pagu & riwayat versi
# ---------------------------------------------------------------------------
@login_required
def pagu_list(request):
    tahun_tersedia = daftar_tahun()
    tahun = _to_int(request.GET.get("tahun"))
    if tahun not in tahun_tersedia:
        tahun = tahun_tersedia[0] if tahun_tersedia else None
    qs = AnggaranVersi.objects.filter(dihapus_di_arkas=False).select_related("sumber_dana").prefetch_related("pagu__kelompok")
    if tahun:
        qs = qs.filter(tahun=tahun)
    versi = list(qs.order_by("-tahun", "nama_sumber_dana", "is_revisi"))
    kelompok = list(KelompokBelanja.objects.all())
    baris = []
    for v in versi:
        pagu_map = {p.kelompok_id: p.pagu for p in v.pagu.all()}
        baris.append(
            {
                "versi": v,
                "pagu": [pagu_map.get(k.id, 0) for k in kelompok],
                "total": sum(pagu_map.values()),
            }
        )
    konteks = {
        "tahun": tahun,
        "tahun_tersedia": tahun_tersedia,
        "kelompok": kelompok,
        "baris": baris,
        "judul": "Pagu & Versi Anggaran",
    }
    return render(request, "bridge/pagu_list.html", konteks)


@login_required
def pagu_detail(request, pk: int):
    versi = get_object_or_404(
        AnggaranVersi.objects.select_related("sumber_dana", "induk").prefetch_related("pagu__kelompok", "rapbs"),
        pk=pk,
    )
    pagu = {p.kelompok.kode: p for p in versi.pagu.all()}
    baris_pagu = []
    kelompok_list = list(KelompokBelanja.objects.all())
    for kel in kelompok_list:
        p = pagu.get(kel.kode)
        baris_pagu.append({"kelompok": kel, "pagu": p.pagu if p else 0})
    rapbs_rows = []
    for item in sorted(versi.rapbs.all(), key=lambda x: (x.kode_rekening, x.uraian)):
        kel = kelompok_untuk_kode(item.kode_rekening)
        rapbs_rows.append({"item": item, "kelompok": kel.nama if kel else "Tidak terpetakan"})
    # Versi lain pada tahun + sumber yang sama
    kerabat = list(
        AnggaranVersi.objects.filter(tahun=versi.tahun, sumber_dana=versi.sumber_dana, dihapus_di_arkas=False)
        .order_by("is_revisi")
    )
    anomali = list(versi.anomali.all())
    perbandingan = perbandingan_model(versi, versi.induk)
    status_label, status_kelas = status_versi_model(versi)
    konteks = {
        "versi": versi,
        "status_label": status_label,
        "status_kelas": status_kelas,
        "baris_pagu": baris_pagu,
        "rapbs_rows": rapbs_rows,
        "kerabat": kerabat,
        "anomali": anomali,
        "perbandingan": perbandingan,
        "judul": f"Versi {versi.tahun} {versi.nama_sumber_dana} — {versi.label_versi}",
    }
    return render(request, "bridge/pagu_detail.html", konteks)


# ---------------------------------------------------------------------------
# Transaksi
# ---------------------------------------------------------------------------
@login_required
def transaksi_list(request):
    tahun_tersedia = daftar_tahun()
    tahun = _to_int(request.GET.get("tahun"))
    if tahun is None:
        tahun = tahun_tersedia[0] if tahun_tersedia else timezone.localdate().year
    sumber_tersedia = daftar_sumber_dana(tahun)
    sumber_id = _to_int(request.GET.get("sumber"))
    if sumber_id not in [s.id for s in sumber_tersedia]:
        sumber_id = None
    bulan = _to_int(request.GET.get("bulan"))
    if bulan not in range(1, 13):
        bulan = None

    periode_list = list(PeriodeBKU.objects.filter(tahun=tahun).order_by("bulan"))
    if not periode_list and tahun and tahun >= TAHUN_BKU_MULAI:
        periode_list = pastikan_periode_tahun(tahun)
    periode_aktif = next((p for p in periode_list if p.status == PeriodeBKU.STATUS_BUKA), None)

    rekap = rekap_pagu_kelompok(tahun, sumber_id, bulan)
    rekap_bulanan = rekap_bulanan_tahun(tahun, sumber_id)
    # Query string tanpa bulan, untuk tautan "setahun penuh" / bulan lain.
    params_tanpa_bulan = request.GET.copy()
    params_tanpa_bulan.pop("bulan", None)
    params_tanpa_bulan.pop("hal", None)
    konteks = {
        "tahun": tahun,
        "tahun_tersedia": tahun_tersedia,
        "sumber_tersedia": sumber_tersedia,
        "sumber_id": sumber_id,
        "bulan": bulan,
        "periode_list": periode_list,
        "periode_aktif": periode_aktif,
        "rekap": rekap,
        "rekap_bulanan": rekap_bulanan,
        "querystring_tanpa_bulan": params_tanpa_bulan.urlencode(),
        "judul": "Rekapitulasi",
    }
    return render(request, "bridge/transaksi_list.html", konteks)


@require_POST
@login_required
def bku_tutup(request, tahun: int, bulan: int):
    if not _wajib_boleh_ubah(request):
        return redirect(f"{reverse('bridge:transaksi_list')}?tahun={tahun}")
    try:
        target, berikut = tutup_buku(tahun, bulan, request.user)
    except PeriodeBKU.DoesNotExist:
        messages.error(request, "Periode BKU tidak ditemukan.")
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        pesan = f"Tutup buku {target.nama_bulan} {tahun} berhasil."
        if berikut:
            pesan += f" Bulan {berikut.nama_bulan} {tahun} sekarang aktif."
        else:
            pesan += " Ini bulan terakhir; tidak ada bulan berikutnya."
        messages.success(request, pesan)
        catat_audit(request.user, "BKU_TUTUP_BUKU", "PeriodeBKU", f"{tahun}-{bulan:02d}", pesan, {})
    tujuan = _url_bku_aman(request, f"{reverse('bridge:transaksi_list')}?tahun={tahun}")
    return redirect(tujuan)


@require_POST
@login_required
def bku_buka(request, tahun: int, bulan: int):
    if not _wajib_boleh_ubah(request):
        return redirect(f"{reverse('bridge:transaksi_list')}?tahun={tahun}")
    try:
        target, nonaktif = buka_kembali(tahun, bulan, request.user)
    except PeriodeBKU.DoesNotExist:
        messages.error(request, "Periode BKU tidak ditemukan.")
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        pesan = f"Bulan {target.nama_bulan} {tahun} dibuka kembali (aktif)."
        if nonaktif:
            pesan += " Bulan lain dinonaktifkan: " + ", ".join(
                f"{p.nama_bulan} {tahun}" for p in nonaktif
            ) + "."
        messages.success(request, pesan)
        catat_audit(request.user, "BKU_BUKA_KEMBALI", "PeriodeBKU", f"{tahun}-{bulan:02d}", pesan, {})
    tujuan = _url_bku_aman(request, f"{reverse('bridge:transaksi_list')}?tahun={tahun}")
    return redirect(tujuan)


def _url_bku(tahun: int, bulan: int, sumber_id: int | None = None) -> str:
    url = reverse("bridge:bku_bulanan", args=[tahun, bulan])
    if sumber_id:
        url += f"?sumber={sumber_id}"
    return url


def _url_bku_aman(request, fallback: str) -> str:
    tujuan = request.POST.get("next") or ""
    if tujuan and url_has_allowed_host_and_scheme(
        tujuan, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return tujuan
    return fallback


def _sumber_workspace(request, tahun: int) -> tuple[list[SumberDana], SumberDana | None]:
    daftar = daftar_sumber_dana(tahun)
    if not daftar:
        daftar = list(SumberDana.objects.all())
    sumber_id = _to_int(request.POST.get("sumber") if request.method == "POST" else request.GET.get("sumber"))
    sumber = next((s for s in daftar if s.id == sumber_id), None)
    if sumber is None and daftar:
        sumber = daftar[0]
    return daftar, sumber


def _tahapan_penerimaan(tahun: int, sumber: SumberDana | None, bulan: int | None = None) -> list[dict]:
    """Ringkasan Tahap 1/2 Terima Dana Pusat untuk tampilan (bukan validasi)."""
    peta: dict[str, Transaksi] = {}
    if sumber is not None:
        qs = Transaksi.objects.filter(
            tahun=tahun,
            sumber_dana=sumber,
            asal=Transaksi.ASAL_LOKAL,
            jenis_mutasi=Transaksi.JENIS_DANA_PUSAT,
        ).order_by("tanggal", "pk")
        for trx in qs:
            if trx.tahap and str(trx.tahap) not in peta:
                peta[str(trx.tahap)] = trx
    hasil = []
    for kode, label in Transaksi.TAHAP_PENERIMAAN:
        trx = peta.get(str(kode))
        hasil.append(
            {
                "tahap": str(kode),
                "label": label,
                "trx": trx,
                "ada": trx is not None,
                "bulan_ini": bool(
                    trx is not None
                    and trx.tanggal.year == tahun
                    and (bulan is None or trx.tanggal.month == bulan)
                ),
            }
        )
    return hasil


def _tanggal_penerimaan_pertama(tahun: int, sumber: SumberDana | None):
    if sumber is None:
        return None
    return (
        Transaksi.objects.filter(
            tahun=tahun,
            sumber_dana=sumber,
            asal=Transaksi.ASAL_LOKAL,
            jenis_mutasi=Transaksi.JENIS_DANA_PUSAT,
        )
        .order_by("tanggal", "pk")
        .values_list("tanggal", flat=True)
        .first()
    )


def _reopen_bulan_untuk_ubah(tahun: int, bulan: int, user) -> str:
    periode = PeriodeBKU.objects.select_for_update().filter(tahun=tahun, bulan=bulan).first()
    if periode is None:
        raise ValueError("Periode BKU bulan ini belum diinisialisasi.")
    if periode.status == PeriodeBKU.STATUS_TUTUP:
        target, nonaktif = buka_kembali(tahun, bulan, user)
        pesan = f" Bulan {target.nama_bulan} {tahun} dibuka kembali"
        if nonaktif:
            pesan += " dan bulan " + ", ".join(f"{p.nama_bulan}" for p in nonaktif) + f" {tahun} dinonaktifkan"
        pesan += "."
        catat_audit(
            user,
            "BKU_BUKA_KEMBALI",
            "PeriodeBKU",
            f"{tahun}-{bulan:02d}",
            f"Otomatis saat koreksi BKU: {pesan.strip()}",
            {},
        )
        return pesan
    if periode.status != PeriodeBKU.STATUS_BUKA:
        raise ValueError("Bulan transaksi belum pernah dibuka. Selesaikan tutup buku bulan sebelumnya.")
    return ""


def _form_terima_modal_awal(
    tahun: int,
    bulan: int,
    periode: PeriodeBKU | None,
    tahapan: list[dict],
    tahap_diminta: str | None = None,
) -> TerimaDanaForm:
    """Form Terima Dana Pusat untuk modal (auto_id khusus agar tidak bentrok dengan modal lain)."""
    initial = {"tanggal": _tanggal_default_periode(periode)}
    if tahap_diminta and any((not t["ada"] and t["tahap"] == tahap_diminta) for t in tahapan):
        initial["tahap"] = tahap_diminta
    else:
        sisa = next((t["tahap"] for t in tahapan if not t["ada"]), None)
        if sisa:
            initial["tahap"] = sisa
    return TerimaDanaForm(tahun=tahun, bulan=bulan, initial=initial, auto_id="id_terima_%s")


def _konteks_landing(
    request,
    tahun: int | None = None,
    form_terima: TerimaDanaForm | None = None,
    modal_terima_open: bool = False,
) -> dict:
    """Konteks halaman awal menu Penatausahaan: rekap 12 bulan + modal Terima Dana Pusat.

    Tahun 2027+ memakai alur BKU lokal (periode, saldo awal, tutup buku). Tahun
    sebelumnya ditampilkan sebagai arsip ARKAS read-only: hanya ringkasan data
    yang sudah diimpor, tanpa membuat periode/perubahan BKU lokal.
    """
    semua_tahun = daftar_tahun()
    tahun_berlaku = [t for t in semua_tahun if t >= TAHUN_BKU_MULAI]
    tahun_tersedia = semua_tahun
    if tahun is None:
        tahun = _to_int(request.GET.get("tahun"))
    if tahun not in tahun_tersedia:
        tahun = tahun_berlaku[0] if tahun_berlaku else (tahun_tersedia[0] if tahun_tersedia else timezone.localdate().year)
    mode_arsip = tahun < TAHUN_BKU_MULAI
    daftar, sumber = _sumber_workspace(request, tahun)
    boleh = boleh_ubah(request.user)
    versi_aktif = versi_terkini_list(tahun, sumber.id if sumber else None)
    uji_coba = bool(tahun >= TAHUN_BKU_MULAI and versi_aktif and not all(v.is_approve for v in versi_aktif))

    if mode_arsip:
        periode_list: list[PeriodeBKU] = []
        aktif = None
        tahapan_aktif: list[dict] = []
        semua_tahap = False
        ledger_aktif = None
        form_terima = None
        modal_terima_open = False
        rekap_arsip = rekap_tahun(tahun, sumber.id if sumber else None)
        bulanan_arsip = rekap_bulanan_tahun(tahun, sumber.id if sumber else None)
        status_tahun = "Arsip read-only"
        bulan_ringkas = []
        return {
            "tahun": tahun,
            "tahun_tersedia": tahun_tersedia,
            "tahun_berlaku": tahun_berlaku,
            "mode_arsip": True,
            "periode_list": periode_list,
            "sumber_list": daftar,
            "sumber": sumber,
            "sumber_id": sumber.id if sumber else None,
            "aktif": aktif,
            "bulan_ringkas": bulan_ringkas,
            "status_tahun": status_tahun,
            "versi_aktif": versi_aktif,
            "uji_coba": uji_coba,
            "form_terima": form_terima,
            "bulan_terima": aktif,
            "tahapan_penerimaan": tahapan_aktif,
            "semua_tahap": semua_tahap,
            "bisa_terima": False,
            "ledger_aktif": ledger_aktif,
            "modal_terima_open": modal_terima_open,
            "rekap_arsip": rekap_arsip,
            "bulanan_arsip": bulanan_arsip,
            "judul": f"Arsip ARKAS {tahun} (read-only)",
        }

    periode_list = pastikan_periode_tahun(tahun)
    aktif = next((p for p in periode_list if p.status == PeriodeBKU.STATUS_BUKA), None)
    tahapan_aktif = _tahapan_penerimaan(tahun, sumber, aktif.bulan if aktif else None) if sumber else []
    semua_tahap = bool(tahapan_aktif) and all(t["ada"] for t in tahapan_aktif)
    ledger_aktif = hitung_bku_bulanan(tahun, aktif.bulan, sumber.id) if (aktif and sumber) else None
    bisa_terima = bool(
        boleh and aktif and sumber and ledger_aktif and ledger_aktif["ada_awal"] and not semua_tahap
    )
    if form_terima is None and bisa_terima:
        form_terima = _form_terima_modal_awal(tahun, aktif.bulan, aktif, tahapan_aktif)
    if form_terima is None:
        modal_terima_open = False

    label_status = {
        PeriodeBKU.STATUS_BUKA: "Aktif",
        PeriodeBKU.STATUS_TUTUP: "Ditutup",
        PeriodeBKU.STATUS_BELUM: "Belum",
    }
    bulan_ringkas = []
    for p in periode_list:
        bisa_dibuka = bool(sumber and p.status != PeriodeBKU.STATUS_BELUM)
        bulan_ringkas.append(
            {
                "bulan": p.bulan,
                "nama_bulan": p.nama_bulan,
                "status": p.status,
                "status_label": label_status.get(p.status, p.get_status_display()),
                "bisa_dibuka": bisa_dibuka,
                "url": _url_bku(tahun, p.bulan, sumber.id) if bisa_dibuka else "",
            }
        )
    if periode_list and all(p.status == PeriodeBKU.STATUS_TUTUP for p in periode_list):
        status_tahun = "Sudah Selesai"
    elif aktif is not None:
        status_tahun = "Aktif"
    else:
        status_tahun = "Belum Aktif"

    return {
        "tahun": tahun,
        "tahun_tersedia": tahun_tersedia,
        "tahun_berlaku": tahun_berlaku,
        "mode_arsip": False,
        "periode_list": periode_list,
        "sumber_list": daftar,
        "sumber": sumber,
        "sumber_id": sumber.id if sumber else None,
        "aktif": aktif,
        "bulan_ringkas": bulan_ringkas,
        "status_tahun": status_tahun,
        "versi_aktif": versi_aktif,
        "uji_coba": uji_coba,
        "form_terima": form_terima,
        "bulan_terima": aktif,
        "tahapan_penerimaan": tahapan_aktif,
        "semua_tahap": semua_tahap,
        "bisa_terima": bisa_terima,
        "ledger_aktif": ledger_aktif,
        "modal_terima_open": modal_terima_open,
        "rekap_arsip": None,
        "bulanan_arsip": None,
        "judul": "Penatausahaan",
    }


def _konteks_bulanan(
    request,
    tahun: int,
    bulan: int,
    form_transfer: TransferKasForm | None = None,
    modal_transfer_open: bool = False,
) -> dict:
    """Konteks halaman rincian BKU satu bulan (ledger + modal Tarik Tunai)."""
    periode_list = pastikan_periode_tahun(tahun)
    periode = next((p for p in periode_list if p.bulan == bulan), None)
    if periode is None:
        raise PeriodeBKU.DoesNotExist("Periode BKU tidak ditemukan.")
    daftar, sumber = _sumber_workspace(request, tahun)
    boleh = boleh_ubah(request.user)
    ledger = hitung_bku_bulanan(tahun, bulan, sumber.id) if sumber else None
    penutupan = ledger["penutupan"] if ledger else None
    # Tab tampilan Buku Kas: semua / Bank / Tunai (memakai saldo berjalan yang sudah ada)
    tab_pos = (request.GET.get("pos") or "semua").lower()
    if tab_pos not in ("semua", "bank", "tunai"):
        tab_pos = "semua"
    baris_tampil = ledger["baris"] if ledger else []
    if ledger:
        if tab_pos == "bank":
            baris_tampil = [b for b in ledger["baris"] if b["pos_kas"] == Transaksi.POS_BANK]
            total_penerimaan_tampil = ledger["awal_bank"] + sum(b["penerimaan"] for b in baris_tampil)
            total_pengeluaran_tampil = sum(b["pengeluaran"] for b in baris_tampil)
            saldo_tampil = ledger["saldo_bank"]
        elif tab_pos == "tunai":
            baris_tampil = [b for b in ledger["baris"] if b["pos_kas"] == Transaksi.POS_TUNAI]
            total_penerimaan_tampil = ledger["awal_tunai"] + sum(b["penerimaan"] for b in baris_tampil)
            total_pengeluaran_tampil = sum(b["pengeluaran"] for b in baris_tampil)
            saldo_tampil = ledger["saldo_tunai"]
        else:
            total_penerimaan_tampil = ledger["total_penerimaan"]
            total_pengeluaran_tampil = ledger["total_pengeluaran"]
            saldo_tampil = ledger["saldo_akhir"]
    else:
        total_penerimaan_tampil = 0
        total_pengeluaran_tampil = 0
        saldo_tampil = 0
    tahapan = _tahapan_penerimaan(tahun, sumber, bulan) if sumber else []
    ada_penerimaan = any(t["ada"] for t in tahapan)
    semua_tahap = bool(tahapan) and all(t["ada"] for t in tahapan)
    bulan_berikut = next((p for p in periode_list if p.bulan == bulan + 1), None)
    bisa_ubah_saldo_awal = bool(
        boleh
        and periode.status == PeriodeBKU.STATUS_BUKA
        and ledger
        and ledger["awal"]["dari_penutupan"] is None
    )
    bisa_entri = bool(boleh and periode.status == PeriodeBKU.STATUS_BUKA and ledger and ledger["ada_awal"])
    saldo_awal_form = SaldoAwalForm(
        initial={
            "saldo_bank": ledger["awal_bank"] if ledger and ledger["ada_awal"] else 0,
            "saldo_tunai": ledger["awal_tunai"] if ledger and ledger["ada_awal"] else 0,
        }
    )
    if form_transfer is None and bisa_entri:
        form_transfer = TransferKasForm(
            tahun=tahun,
            bulan=bulan,
            initial={"tanggal": _tanggal_default_periode(periode)},
            auto_id="id_transfer_%s",
        )
    if form_transfer is None:
        modal_transfer_open = False
    konteks = {
        "tahun": tahun,
        "bulan": bulan,
        "nama_bulan": periode.nama_bulan,
        "periode": periode,
        "periode_list": periode_list,
        "sumber_list": daftar,
        "sumber": sumber,
        "sumber_id": sumber.id if sumber else None,
        "ledger": ledger,
        "penutupan": penutupan,
        "boleh_ubah": boleh,
        "bulan_buka": periode.status == PeriodeBKU.STATUS_BUKA,
        "bisa_entri": bisa_entri,
        "bisa_ubah_saldo_awal": bisa_ubah_saldo_awal,
        "saldo_awal_form": saldo_awal_form,
        "tab_pos": tab_pos,
        "baris_tampil": baris_tampil,
        "total_penerimaan_tampil": total_penerimaan_tampil,
        "total_pengeluaran_tampil": total_pengeluaran_tampil,
        "saldo_tampil": saldo_tampil,
        "tahapan_penerimaan": tahapan,
        "ada_penerimaan": ada_penerimaan,
        "semua_tahap": semua_tahap,
        "bulan_berikut": bulan_berikut,
        "form_transfer": form_transfer,
        "modal_transfer_open": modal_transfer_open,
        "saldo_bank": ledger["saldo_bank"] if ledger else 0,
        "saldo_tunai": ledger["saldo_tunai"] if ledger else 0,
        "tgl_dana_pertama": _tanggal_penerimaan_pertama(tahun, sumber) if sumber else None,
        "judul": f"BKU {periode.nama_bulan} {tahun}",
    }
    return konteks


@login_required
def bku_workspace(request):
    """Halaman awal menu Penatausahaan: rekap 12 bulan + modal Terima Dana Pusat."""
    return render(request, "bridge/bku_landing.html", _konteks_landing(request))


@login_required
def bku_bulanan(request, tahun: int, bulan: int):
    if tahun < TAHUN_BKU_MULAI or not (1 <= bulan <= 12):
        messages.error(request, f"Workspace BKU hanya tersedia untuk tahun {TAHUN_BKU_MULAI} ke atas.")
        return redirect(f"{reverse('bridge:transaksi_list')}?tahun={tahun}")
    try:
        konteks = _konteks_bulanan(request, tahun, bulan)
    except PeriodeBKU.DoesNotExist:
        messages.error(request, "Periode BKU tidak ditemukan.")
        return redirect("bridge:bku_workspace")
    return render(request, "bridge/bku_workspace.html", konteks)


@login_required
def bku_cetak(request, tahun: int, bulan: int):
    """Tampilan cetak BKU bulanan (format buku kas, siap Ctrl+P / Simpan PDF)."""
    if tahun < TAHUN_BKU_MULAI or not (1 <= bulan <= 12):
        messages.error(request, f"Cetak BKU hanya tersedia untuk tahun {TAHUN_BKU_MULAI} ke atas.")
        return redirect(f"{reverse('bridge:transaksi_list')}?tahun={tahun}")
    periode_list = pastikan_periode_tahun(tahun)
    periode = next((p for p in periode_list if p.bulan == bulan), None)
    if periode is None:
        messages.error(request, "Periode BKU tidak ditemukan.")
        return redirect("bridge:bku_workspace")
    daftar, sumber = _sumber_workspace(request, tahun)
    if sumber is None:
        messages.error(request, "Sumber dana tidak ditemukan.")
        return redirect("bridge:bku_workspace")
    ledger = hitung_bku_bulanan(tahun, bulan, sumber.id)
    penutupan = ledger["penutupan"]
    profil = ProfilSekolah.ambil()
    penjab = penjab_untuk_tahun(tahun)
    tgl_tutup = penutupan.tanggal_tutup if penutupan else date(tahun, bulan, calendar.monthrange(tahun, bulan)[1])
    hari = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"][tgl_tutup.weekday()]
    konteks = {
        "tahun": tahun,
        "bulan": bulan,
        "periode": periode,
        "sumber": sumber,
        "ledger": ledger,
        "penutupan": penutupan,
        "profil": profil,
        "hari_tutup": hari,
        "tanggal_tutup": tgl_tutup,
        "tanggal_tutup_panjang": format_tanggal_panjang(tgl_tutup),
        "nama_kepsek": (penutupan.nama_kepsek if penutupan else (penjab.nama_kepsek if penjab else "")) or "",
        "nip_kepsek": (penutupan.nip_kepsek if penutupan else (penjab.nip_kepsek if penjab else "")) or "",
        "nama_bendahara": (penutupan.nama_bendahara if penutupan else (penjab.nama_bendahara if penjab else "")) or "",
        "nip_bendahara": (penutupan.nip_bendahara if penutupan else (penjab.nip_bendahara if penjab else "")) or "",
        "judul": f"Cetak BKU {periode.nama_bulan} {tahun}",
    }
    return render(request, "bridge/bku_cetak.html", konteks)


@require_POST
@login_required
def bku_saldo_awal(request, tahun: int, bulan: int):
    daftar, sumber = _sumber_workspace(request, tahun)
    fallback = _url_bku(tahun, bulan, sumber.id if sumber else None)
    if not _wajib_boleh_ubah(request):
        return redirect(fallback)
    if sumber is None:
        messages.error(request, "Sumber dana tidak ditemukan.")
        return redirect(fallback)
    form = SaldoAwalForm(request.POST)
    if not form.is_valid():
        pesan = "; ".join(f"{k}: {', '.join(v)}" for k, v in form.errors.items())
        messages.error(request, f"Saldo awal tidak valid. {pesan}")
        return redirect(fallback)
    try:
        with transaction.atomic():
            simpan_saldo_awal_manual(
                tahun,
                bulan,
                sumber,
                form.cleaned_data.get("saldo_bank") or 0,
                form.cleaned_data.get("saldo_tunai") or 0,
                request.user,
            )
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"Saldo awal bulan {bulan:02d}/{tahun} disimpan.")
    return redirect(fallback)


@login_required
def bku_tambah(request, tahun: int, bulan: int, jenis: str):
    if jenis not in ("belanja", "terima", "transfer", "setoran"):
        messages.error(request, "Jenis entri BKU tidak dikenal.")
        return redirect("bridge:bku_workspace")
    if not boleh_ubah(request.user):
        messages.error(request, "Hanya Admin/Bendahara yang dapat menambah BKU.")
        return redirect(_url_bku(tahun, bulan))
    periode_list = pastikan_periode_tahun(tahun)
    periode = next((p for p in periode_list if p.bulan == bulan), None)
    if periode is None:
        messages.error(request, "Periode BKU tidak ditemukan.")
        return redirect("bridge:bku_workspace")
    daftar, sumber = _sumber_workspace(request, tahun)
    fallback = _url_bku(tahun, bulan, sumber.id if sumber else None)
    if sumber is None:
        messages.error(request, "Sumber dana tidak ditemukan.")
        return redirect(fallback)
    if periode.status != PeriodeBKU.STATUS_BUKA:
        messages.error(
            request,
            "Bulan ini tidak aktif. Tambah BKU hanya bisa pada bulan aktif; buka kembali bulan tertutup terlebih dahulu.",
        )
        return redirect(fallback)
    ledger = hitung_bku_bulanan(tahun, bulan, sumber.id)
    if not ledger["ada_awal"]:
        messages.error(request, "Isi saldo awal Bank & Kas Tunai bulan ini terlebih dahulu sebelum menambah transaksi.")
        return redirect(fallback)

    tanggal_default = _tanggal_default_periode(periode)
    if jenis == "belanja":
        kode_bku = "BPU"
        if request.method == "POST":
            data_post = request.POST.copy()
            data_post["tahun"] = tahun
            data_post["sumber_dana"] = sumber.id
            data_post["kode_bku"] = kode_bku
            form = TransaksiLokalForm(
                data_post,
                tahun=tahun,
                sumber_dana_id=sumber.id,
                bulan=bulan,
                tahun_fixed=tahun,
                bulan_fixed=bulan,
                mode="baru",
            )
        else:
            form = TransaksiLokalForm(
                initial={
                    "tahun": tahun,
                    "sumber_dana": sumber.id,
                    "tanggal": tanggal_default,
                    "kode_bku": kode_bku,
                    "pajak_otomatis": True,
                },
                tahun=tahun,
                sumber_dana_id=sumber.id,
                bulan=bulan,
                tahun_fixed=tahun,
                bulan_fixed=bulan,
                mode="baru",
            )
        if request.method == "POST":
            if form.is_valid():
                try:
                    with transaction.atomic():
                        p_now = PeriodeBKU.objects.select_for_update().get(tahun=tahun, bulan=bulan)
                        if p_now.status != PeriodeBKU.STATUS_BUKA:
                            raise ValueError("Bulan aktif berubah saat proses simpan. Muat ulang halaman.")
                        data = _data_dari_form(form.cleaned_data)
                        data["sumber_dana"] = sumber
                        data["tahun"] = tahun
                        data["tanggal"] = form.cleaned_data["tanggal"]
                        trx = periksa_dan_simpan_transaksi(data, request.user)
                    messages.success(
                        request,
                        f"BKU {trx.no_bukti or ('#' + str(trx.pk))} disimpan di {periode.nama_bulan} {tahun} "
                        f"pada pos {'Bank/Non Tunai' if trx.pos_kas == Transaksi.POS_BANK else 'Kas Tunai'}.",
                    )
                    return redirect(_url_bku(tahun, bulan, sumber.id))
                except PaguTerlampaui as exc:
                    form.add_error(None, exc.pesan)
                    messages.error(request, "Simpan diblokir: realisasi melebihi pagu kelompok.")
                except ValueError as exc:
                    form.add_error(None, str(exc))
                    messages.error(request, str(exc))
            else:
                messages.error(request, "Periksa kembali isian formulir.")
        konteks = {
            "form": form,
            "mode": "baru",
            "trx": None,
            "daftar_kelompok": KelompokBelanja.objects.all(),
            "periode_aktif": periode,
            "kode_bku_tetap": kode_bku,
            "jenis_judul": "Belanja (BPU)",
            "kembali_url": fallback,
            "next_url": fallback,
            "sumber": sumber,
            "judul": f"Tambah Belanja — {periode.nama_bulan} {tahun}",
            "versi_aktif": _versi_aktif_konteks(tahun, sumber.id),
        }
        return render(request, "bridge/transaksi_form.html", konteks)

    if jenis == "terima":
        tahapan = _tahapan_penerimaan(tahun, sumber, bulan)
        modal_terima = request.method == "POST" and request.POST.get("modal") == "1"
        if modal_terima:
            form = TerimaDanaForm(request.POST, tahun=tahun, bulan=bulan, auto_id="id_terima_%s")
        else:
            initial_terima = {"tanggal": tanggal_default} if request.method != "POST" else None
            if initial_terima is not None:
                tahap_diminta = (request.GET.get("tahap") or "").strip()
                if any(not t["ada"] and t["tahap"] == tahap_diminta for t in tahapan):
                    initial_terima["tahap"] = tahap_diminta
                else:
                    sisa_tahap = next((t["tahap"] for t in tahapan if not t["ada"]), None)
                    if sisa_tahap:
                        initial_terima["tahap"] = sisa_tahap
            form = TerimaDanaForm(
                request.POST if request.method == "POST" else None,
                tahun=tahun,
                bulan=bulan,
                initial=initial_terima,
            )
        if request.method == "POST" and form.is_valid():
            cd = form.cleaned_data
            try:
                with transaction.atomic():
                    p_now = PeriodeBKU.objects.select_for_update().get(tahun=tahun, bulan=bulan)
                    if p_now.status != PeriodeBKU.STATUS_BUKA:
                        raise ValueError("Bulan aktif berubah saat proses simpan. Muat ulang halaman.")
                    trx = periksa_dan_simpan_terima_dana(
                        {
                            "tahun": tahun,
                            "bulan": bulan,
                            "sumber_dana": sumber,
                            "tanggal": cd["tanggal"],
                            "tanggal_transfer": cd["tanggal_transfer"],
                            "tahap": cd["tahap"],
                            "no_bukti": cd.get("no_bukti") or "",
                            "keterangan": cd.get("keterangan") or "",
                            "saldo": cd["saldo"],
                        },
                        request.user,
                    )
                messages.success(
                    request,
                    f"Terima Dana dari Pusat Tahap {trx.tahap} sebesar Rp {format_rupiah(trx.saldo)} "
                    f"disimpan di pos Bank / Non Tunai ({periode.nama_bulan} {tahun}).",
                )
                return redirect(_url_bku(tahun, bulan, sumber.id))
            except ValueError as exc:
                form.add_error(None, str(exc))
                messages.error(request, str(exc))
        elif request.method == "POST":
            messages.error(request, "Periksa kembali isian formulir.")
        if modal_terima:
            konteks_landing = _konteks_landing(
                request,
                tahun=tahun,
                form_terima=form,
                modal_terima_open=True,
            )
            if konteks_landing["bulan_terima"] is None:
                return redirect("bridge:bku_workspace")
            return render(request, "bridge/bku_landing.html", konteks_landing)
        return render(
            request,
            "bridge/bku_item_form.html",
            {
                "form": form,
                "jenis": "terima",
                "judul": f"Terima Dana dari Pusat — {periode.nama_bulan} {tahun}",
                "periode": periode,
                "sumber": sumber,
                "kembali_url": fallback,
                "ledger": ledger,
                "tahapan_penerimaan": tahapan,
                "trx": None,
            },
        )

    if jenis == "transfer":
        modal_transfer = request.method == "POST" and request.POST.get("modal") == "1"
        form_kwargs = {"tahun": tahun, "bulan": bulan}
        if modal_transfer:
            form_kwargs["auto_id"] = "id_transfer_%s"
        form = TransferKasForm(
            request.POST if request.method == "POST" else None,
            initial={"tanggal": tanggal_default} if request.method != "POST" else None,
            **form_kwargs,
        )
        if request.method == "POST" and form.is_valid():
            try:
                with transaction.atomic():
                    keluar, masuk = simpan_transfer_kas(
                        tahun,
                        bulan,
                        sumber,
                        form.cleaned_data["tanggal"],
                        form.cleaned_data["jumlah"],
                        form.cleaned_data.get("no_bukti") or "",
                        request.user,
                    )
                messages.success(
                    request,
                    f"Tarik Tunai Rp {format_rupiah(keluar.saldo)} dicatat: Tarik Tunai (Bank) dan "
                    "Pergeseran Uang di Bank (Kas Tunai). Saldo total tidak berubah.",
                )
                return redirect(_url_bku(tahun, bulan, sumber.id))
            except ValueError as exc:
                form.add_error(None, str(exc))
                messages.error(request, str(exc))
        elif request.method == "POST":
            messages.error(request, "Periksa kembali isian formulir.")
        if modal_transfer:
            konteks_bulanan = _konteks_bulanan(
                request,
                tahun,
                bulan,
                form_transfer=form,
                modal_transfer_open=True,
            )
            return render(request, "bridge/bku_workspace.html", konteks_bulanan)
        return render(
            request,
            "bridge/bku_item_form.html",
            {
                "form": form,
                "jenis": "transfer",
                "judul": f"Tarik Tunai — {periode.nama_bulan} {tahun}",
                "periode": periode,
                "sumber": sumber,
                "kembali_url": fallback,
                "ledger": ledger,
                "saldo_bank": ledger["saldo_bank"],
                "saldo_tunai": ledger["saldo_tunai"],
                "tgl_dana_pertama": _tanggal_penerimaan_pertama(tahun, sumber),
                "trx": None,
            },
        )

    # jenis == "setoran"
    form = SetoranForm(
        request.POST if request.method == "POST" else None,
        tahun=tahun,
        bulan=bulan,
        initial={"tanggal": tanggal_default, "kode_bku": "BNU"} if request.method != "POST" else None,
    )
    if request.method == "POST" and form.is_valid():
        cd = form.cleaned_data
        try:
            with transaction.atomic():
                p_now = PeriodeBKU.objects.select_for_update().get(tahun=tahun, bulan=bulan)
                if p_now.status != PeriodeBKU.STATUS_BUKA:
                    raise ValueError("Bulan aktif berubah saat proses simpan. Muat ulang halaman.")
                trx = periksa_dan_simpan_transaksi(
                    {
                        "tahun": tahun,
                        "sumber_dana": sumber,
                        "tanggal": cd["tanggal"],
                        "tanggal_kegiatan": cd.get("tanggal_kegiatan"),
                        "no_bukti": cd.get("no_bukti") or "",
                        "kode_bku": cd["kode_bku"],
                        "metode_pembayaran": cd["metode_pembayaran"],
                        "jenis_mutasi": Transaksi.JENIS_SETORAN,
                        "kode_rekening": cd.get("kode_rekening") or "",
                        "uraian": cd.get("uraian") or "",
                        "saldo": cd.get("saldo") or 0,
                        "kelompok": None,
                        "rapbs_periode": None,
                        "teks_bend26": "",
                        "bkp_rek": "",
                    },
                    request.user,
                )
            messages.success(
                request,
                f"Entri {trx.kode_bku} {trx.uraian[:50]} Rp {format_rupiah(trx.saldo)} disimpan "
                f"di pos {'Bank/Non Tunai' if trx.pos_kas == Transaksi.POS_BANK else 'Kas Tunai'} "
                "(tidak dihitung sebagai realisasi belanja).",
            )
            return redirect(_url_bku(tahun, bulan, sumber.id))
        except ValueError as exc:
            form.add_error(None, str(exc))
            messages.error(request, str(exc))
    elif request.method == "POST":
        messages.error(request, "Periksa kembali isian formulir.")
    return render(
        request,
        "bridge/bku_item_form.html",
        {
            "form": form,
            "jenis": "setoran",
            "judul": f"Setor Pajak / SIPLah — {periode.nama_bulan} {tahun}",
            "periode": periode,
            "sumber": sumber,
            "kembali_url": fallback,
            "ledger": ledger,
            "trx": None,
        },
    )


@login_required
def bku_terima_ubah(request, pk: int):
    trx = get_object_or_404(
        Transaksi.objects.select_related("sumber_dana"), pk=pk
    )
    if trx.asal != Transaksi.ASAL_LOKAL or trx.jenis_mutasi != Transaksi.JENIS_DANA_PUSAT:
        messages.error(request, "Transaksi ini bukan Terima Dana dari Pusat lokal.")
        return redirect("bridge:bku_workspace")
    if not boleh_ubah(request.user):
        messages.error(request, "Hanya Admin/Bendahara yang dapat mengubah BKU.")
        return redirect(_url_bku(trx.tahun, trx.bulan, trx.sumber_dana_id))
    if trx.sumber_dana_id is None:
        messages.error(request, "Sumber dana transaksi tidak ditemukan.")
        return redirect(_url_bku(trx.tahun, trx.bulan))
    pastikan_periode_tahun(trx.tahun)
    fallback = _url_bku(trx.tahun, trx.bulan, trx.sumber_dana_id)
    initial = {
        "tanggal": trx.tanggal,
        "tanggal_transfer": trx.tanggal_transfer,
        "tahap": trx.tahap,
        "saldo": trx.saldo,
        "no_bukti": trx.no_bukti,
        "keterangan": keterangan_terima_dana(trx),
    }
    if request.method == "POST":
        form = TerimaDanaForm(request.POST, tahun=trx.tahun, bulan=trx.bulan)
        if form.is_valid():
            cd = form.cleaned_data
            try:
                reopen_msg = ""
                with transaction.atomic():
                    reopen_msg = _reopen_bulan_untuk_ubah(trx.tahun, trx.bulan, request.user)
                    periksa_dan_simpan_terima_dana(
                        {
                            "tahun": trx.tahun,
                            "bulan": trx.bulan,
                            "sumber_dana": trx.sumber_dana,
                            "tanggal": cd["tanggal"],
                            "tanggal_transfer": cd["tanggal_transfer"],
                            "tahap": cd["tahap"],
                            "no_bukti": cd.get("no_bukti") or "",
                            "keterangan": cd.get("keterangan") or "",
                            "saldo": cd["saldo"],
                        },
                        request.user,
                        instance=trx,
                    )
                messages.success(
                    request,
                    f"Terima Dana dari Pusat Tahap {cd['tahap']} diperbarui.{reopen_msg}",
                )
                return redirect(fallback)
            except ValueError as exc:
                form.add_error(None, str(exc))
                messages.error(request, str(exc))
        else:
            messages.error(request, "Periksa kembali isian formulir.")
    else:
        form = TerimaDanaForm(tahun=trx.tahun, bulan=trx.bulan, initial=initial)
    return render(
        request,
        "bridge/bku_item_form.html",
        {
            "form": form,
            "jenis": "terima",
            "judul": f"Ubah Terima Dana dari Pusat — {trx.no_bukti or ('#' + str(trx.pk))}",
            "periode": PeriodeBKU.objects.filter(tahun=trx.tahun, bulan=trx.bulan).first(),
            "sumber": trx.sumber_dana,
            "kembali_url": fallback,
            "ledger": None,
            "tahapan_penerimaan": _tahapan_penerimaan(trx.tahun, trx.sumber_dana, trx.bulan),
            "trx": trx,
        },
    )


@login_required
def bku_transfer_ubah(request, pk: int):
    trx = get_object_or_404(
        Transaksi.objects.select_related("pasangan", "sumber_dana"), pk=pk
    )
    if trx.asal != Transaksi.ASAL_LOKAL or trx.jenis_mutasi != Transaksi.JENIS_TRANSFER:
        messages.error(request, "Transaksi ini bukan Tarik Tunai lokal.")
        return redirect("bridge:bku_workspace")
    if not boleh_ubah(request.user):
        messages.error(request, "Hanya Admin/Bendahara yang dapat mengubah BKU.")
        return redirect(_url_bku(trx.tahun, trx.bulan, trx.sumber_dana_id))
    pasangan = trx.pasangan or Transaksi.objects.filter(pasangan=trx).first()
    if pasangan is None:
        messages.error(request, "Pasangan transaksi Tarik Tunai tidak ditemukan.")
        return redirect(_url_bku(trx.tahun, trx.bulan, trx.sumber_dana_id))
    keluar, masuk = (trx, pasangan) if trx.pos_kas == Transaksi.POS_BANK else (pasangan, trx)
    pastikan_periode_tahun(trx.tahun)
    fallback = _url_bku(trx.tahun, trx.bulan, trx.sumber_dana_id)
    if request.method == "POST":
        form = TransferKasForm(request.POST, tahun=trx.tahun, bulan=trx.bulan)
        if form.is_valid():
            try:
                reopen_msg = ""
                with transaction.atomic():
                    reopen_msg = _reopen_bulan_untuk_ubah(trx.tahun, trx.bulan, request.user)
                    ubah_transfer_kas(
                        keluar,
                        form.cleaned_data["tanggal"],
                        form.cleaned_data["jumlah"],
                        form.cleaned_data.get("no_bukti") or "",
                        request.user,
                    )
                messages.success(request, f"Tarik Tunai diperbarui.{reopen_msg}")
                return redirect(_url_bku(trx.tahun, trx.bulan, trx.sumber_dana_id))
            except ValueError as exc:
                form.add_error(None, str(exc))
                messages.error(request, str(exc))
        else:
            messages.error(request, "Periksa kembali isian formulir.")
    else:
        form = TransferKasForm(
            tahun=trx.tahun,
            bulan=trx.bulan,
            initial={"tanggal": keluar.tanggal, "no_bukti": keluar.no_bukti, "jumlah": keluar.saldo},
        )
    ledger_ubah = hitung_bku_bulanan(trx.tahun, trx.bulan, trx.sumber_dana_id)
    # Saldo tersedia untuk form ubah: hitung tanpa paket Tarik Tunai yang sedang diedit.
    saldo_bank_form = ledger_ubah["saldo_bank"] + keluar.saldo
    saldo_tunai_form = ledger_ubah["saldo_tunai"] - keluar.saldo
    return render(
        request,
        "bridge/bku_item_form.html",
        {
            "form": form,
            "jenis": "transfer",
            "judul": f"Ubah Tarik Tunai — {keluar.tanggal:%d-%m-%Y}",
            "periode": PeriodeBKU.objects.filter(tahun=trx.tahun, bulan=trx.bulan).first(),
            "sumber": trx.sumber_dana,
            "kembali_url": fallback,
            "ledger": ledger_ubah,
            "saldo_bank": saldo_bank_form,
            "saldo_tunai": saldo_tunai_form,
            "tgl_dana_pertama": _tanggal_penerimaan_pertama(trx.tahun, trx.sumber_dana),
            "trx": trx,
        },
    )


@login_required
def bku_setoran_ubah(request, pk: int):
    trx = get_object_or_404(
        Transaksi.objects.select_related("kelompok", "sumber_dana", "versi", "rapbs_periode"), pk=pk
    )
    if trx.asal != Transaksi.ASAL_LOKAL or trx.jenis_mutasi != Transaksi.JENIS_SETORAN:
        messages.error(request, "Transaksi ini bukan setoran/pajak/SIPLah lokal.")
        return redirect("bridge:bku_workspace")
    if not boleh_ubah(request.user):
        messages.error(request, "Hanya Admin/Bendahara yang dapat mengubah BKU.")
        return redirect(_url_bku(trx.tahun, trx.bulan, trx.sumber_dana_id))
    pastikan_periode_tahun(trx.tahun)
    fallback = _url_bku(trx.tahun, trx.bulan, trx.sumber_dana_id)
    initial = {
        "tanggal": trx.tanggal,
        "tanggal_kegiatan": trx.tanggal_kegiatan,
        "no_bukti": trx.no_bukti,
        "kode_bku": trx.kode_bku,
        "metode_pembayaran": trx.metode_pembayaran,
        "kode_rekening": trx.kode_rekening,
        "uraian": trx.uraian,
        "saldo": trx.saldo,
    }
    if request.method == "POST":
        form = SetoranForm(request.POST, tahun=trx.tahun, bulan=trx.bulan)
        if form.is_valid():
            cd = form.cleaned_data
            try:
                reopen_msg = ""
                with transaction.atomic():
                    reopen_msg = _reopen_bulan_untuk_ubah(trx.tahun, trx.bulan, request.user)
                    periksa_dan_simpan_transaksi(
                        {
                            "tahun": trx.tahun,
                            "sumber_dana": trx.sumber_dana,
                            "tanggal": cd["tanggal"],
                            "tanggal_kegiatan": cd.get("tanggal_kegiatan"),
                            "no_bukti": cd.get("no_bukti") or "",
                            "kode_bku": cd["kode_bku"],
                            "metode_pembayaran": cd["metode_pembayaran"],
                            "jenis_mutasi": Transaksi.JENIS_SETORAN,
                            "kode_rekening": cd.get("kode_rekening") or "",
                            "uraian": cd.get("uraian") or "",
                            "saldo": cd.get("saldo") or 0,
                            "kelompok": None,
                            "rapbs_periode": None,
                            "teks_bend26": "",
                            "bkp_rek": "",
                        },
                        request.user,
                        instance=trx,
                    )
                messages.success(request, f"Setoran/pajak/SIPLah diperbarui.{reopen_msg}")
                return redirect(_url_bku(trx.tahun, trx.bulan, trx.sumber_dana_id))
            except (PaguTerlampaui, ValueError) as exc:
                pesan = exc.pesan if isinstance(exc, PaguTerlampaui) else str(exc)
                form.add_error(None, pesan)
                messages.error(request, pesan)
        else:
            messages.error(request, "Periksa kembali isian formulir.")
    else:
        form = SetoranForm(tahun=trx.tahun, bulan=trx.bulan, initial=initial)
    return render(
        request,
        "bridge/bku_item_form.html",
        {
            "form": form,
            "jenis": "setoran",
            "judul": f"Ubah Setor Pajak / SIPLah — {trx.no_bukti or trx.pk}",
            "periode": PeriodeBKU.objects.filter(tahun=trx.tahun, bulan=trx.bulan).first(),
            "sumber": trx.sumber_dana,
            "kembali_url": fallback,
            "ledger": None,
            "trx": trx,
        },
    )


def _versi_aktif_konteks(tahun: int, sumber_dana_id: int | None = None) -> list[dict]:
    """Versi anggaran aktif (is_terkini) untuk badge di form BKU."""
    hasil = []
    for v in versi_terkini_list(tahun, sumber_dana_id):
        hasil.append(
            {
                "versi": v,
                "uji_coba": bool(tahun >= TAHUN_BKU_MULAI and not v.is_approve),
            }
        )
    return hasil


def _kunci_rapbs_periode(trx: Transaksi) -> str:
    rp = trx.rapbs_periode if trx.rapbs_periode_id else None
    bulan = trx.rapbs_bulan or (rp.bulan if rp is not None else None)
    if not bulan:
        return ""
    kode = ((rp.kode_rekening if rp is not None else "") or trx.kode_rekening or "").strip()
    return f"{bulan}:{kode}" if kode else ""


def _peringatan_rapbs_aktif(trx: Transaksi, form) -> str:
    """Peringatan bila RAPBS asal transaksi tidak ada di pilihan versi aktif."""
    if trx.kode_bku != "BPU" or trx.jenis_mutasi != Transaksi.JENIS_BELANJA:
        return ""
    kunci = _kunci_rapbs_periode(trx)
    if not kunci:
        return ""
    peta_pilihan = getattr(form, "_induk_map", {}) or {}
    if kunci in peta_pilihan:
        return ""
    rp = trx.rapbs_periode if trx.rapbs_periode_id else None
    bulan = trx.rapbs_bulan or (rp.bulan if rp is not None else None)
    kode = (rp.kode_rekening if rp is not None else "") or trx.kode_rekening or ""
    nama_bulan = BULAN_ID[int(bulan) - 1] if bulan and 1 <= int(bulan) <= 12 else str(bulan or "")
    return (
        f"RAPBS asal transaksi ({nama_bulan} - {kode}) tidak tersedia di pilihan versi anggaran aktif "
        "(tidak ada padanan di versi baru atau anggarannya sudah habis). "
        "Pilih anggaran induk dari versi aktif sebelum menyimpan."
    )


def _data_dari_form(cd: dict) -> dict:
    return {
        "tahun": cd["tahun"],
        "sumber_dana": cd.get("sumber_dana"),
        "tanggal": cd["tanggal"],
        "tanggal_kegiatan": cd.get("tanggal_kegiatan"),
        "no_bukti": cd.get("no_bukti") or "",
        "kode_bku": cd.get("kode_bku") or "BPU",
        "metode_pembayaran": cd.get("metode_pembayaran") or "",
        "kode_rekening": cd.get("kode_rekening") or "",
        "uraian": cd.get("uraian") or "",
        "saldo": cd.get("saldo") or 0,
        "kelompok": cd.get("kelompok"),
        "rapbs_periode": cd.get("rapbs_periode"),
        "teks_bend26": cd.get("teks_bend26") or "",
        "bkp_rek": cd.get("bkp_rek") or "",
        "pajak_otomatis": bool(cd.get("pajak_otomatis")),
        "pajak_ppn": cd.get("pajak_ppn") or 0,
        "pajak_pph21": cd.get("pajak_pph21") or 0,
        "pajak_pph22": cd.get("pajak_pph22") or 0,
        "pajak_pph23": cd.get("pajak_pph23") or 0,
        "pajak_pph4": cd.get("pajak_pph4") or 0,
    }


def _tanggal_default_periode(periode: PeriodeBKU | None) -> date:
    if periode is None:
        return timezone.localdate()
    hari_ini = timezone.localdate()
    if hari_ini.year == periode.tahun and hari_ini.month == periode.bulan:
        return hari_ini
    return date(periode.tahun, periode.bulan, 1)


def _sumber_default(tahun: int) -> SumberDana | None:
    daftar = daftar_sumber_dana(tahun)
    return daftar[0] if daftar else None


@login_required
def transaksi_baru(request):
    if not boleh_ubah(request.user):
        messages.error(request, "Hanya Admin/Bendahara yang dapat menambah BKU.")
        return redirect("bridge:transaksi_list")

    tahun_param = _to_int(request.POST.get("tahun") if request.method == "POST" else request.GET.get("tahun"))
    if tahun_param is None:
        tahun_param = daftar_tahun()[0] if daftar_tahun() else timezone.localdate().year
    if tahun_param < TAHUN_BKU_MULAI:
        messages.error(
            request,
            f"BKU hanya dapat ditambah untuk tahun {TAHUN_BKU_MULAI} ke atas. "
            "Tahun sebelumnya adalah arsip ARKAS yang tidak diubah.",
        )
        return redirect(f"{reverse('bridge:transaksi_list')}?tahun={tahun_param}")
    periode_list = pastikan_periode_tahun(tahun_param)
    aktif = next((p for p in periode_list if p.status == PeriodeBKU.STATUS_BUKA), None)
    if aktif is None:
        messages.error(
            request,
            f"Tidak ada bulan aktif untuk tahun {tahun_param}. "
            "Buka kembali bulan yang sudah ditutup terlebih dahulu.",
        )
        return redirect(f"{reverse('bridge:transaksi_list')}?tahun={tahun_param}")

    sumber_post = _to_int(request.POST.get("sumber_dana"))
    sumber_default = _sumber_default(tahun_param)
    sumber_dipilih = sumber_post or (sumber_default.id if sumber_default else None)

    if request.method == "POST":
        form = TransaksiLokalForm(
            request.POST,
            tahun=aktif.tahun,
            sumber_dana_id=sumber_post,
            bulan=aktif.bulan,
            tahun_fixed=aktif.tahun,
            bulan_fixed=aktif.bulan,
            mode="baru",
        )
        if form.is_valid():
            if (
                tahun_param >= TAHUN_BKU_MULAI
                and (form.cleaned_data.get("kode_bku") or "").upper() == "BNU"
            ):
                pesan_dana = (
                    "Terima Dana dari Pusat tidak dicatat melalui form BKU biasa. "
                    "Gunakan tombol Tambah Penerimaan Dana di halaman awal menu Penatausahaan (non tunai, 2 tahap per tahun)."
                )
                form.add_error("kode_bku", pesan_dana)
                messages.error(request, pesan_dana)
            else:
                try:
                    with transaction.atomic():
                        p_now = PeriodeBKU.objects.select_for_update().get(tahun=aktif.tahun, bulan=aktif.bulan)
                        if p_now.status != PeriodeBKU.STATUS_BUKA:
                            raise ValueError("Bulan aktif berubah saat proses simpan. Muat ulang halaman.")
                        trx = periksa_dan_simpan_transaksi(_data_dari_form(form.cleaned_data), request.user)
                    messages.success(
                        request,
                        f"BKU {trx.no_bukti or ('#' + str(trx.pk))} bulan {aktif.nama_bulan} {aktif.tahun} disimpan. "
                        "Pagu kelompok mencukupi.",
                    )
                    return redirect(f"{reverse('bridge:transaksi_list')}?tahun={aktif.tahun}&bulan={aktif.bulan}")
                except PaguTerlampaui as exc:
                    form.add_error(None, exc.pesan)
                    messages.error(request, "Simpan diblokir: realisasi melebihi pagu kelompok.")
                except ValueError as exc:
                    form.add_error(None, str(exc))
                    messages.error(request, str(exc))
        else:
            messages.error(request, "Periksa kembali isian formulir.")
    else:
        form = TransaksiLokalForm(
            initial={
                "tahun": aktif.tahun,
                "sumber_dana": sumber_dipilih,
                "tanggal": _tanggal_default_periode(aktif),
                "kode_bku": "BPU",
                "pajak_otomatis": True,
            },
            tahun=aktif.tahun,
            sumber_dana_id=sumber_dipilih,
            bulan=aktif.bulan,
            tahun_fixed=aktif.tahun,
            bulan_fixed=aktif.bulan,
            mode="baru",
        )
    konteks = {
        "form": form,
        "mode": "baru",
        "trx": None,
        "daftar_kelompok": KelompokBelanja.objects.all(),
        "periode_aktif": aktif,
        "judul": f"Tambah BKU — {aktif.nama_bulan} {aktif.tahun}",
        "versi_aktif": _versi_aktif_konteks(aktif.tahun, sumber_dipilih),
    }
    return render(request, "bridge/transaksi_form.html", konteks)


@login_required
def transaksi_ubah(request, pk: int):
    trx = get_object_or_404(
        Transaksi.objects.select_related("kelompok", "sumber_dana", "versi", "rapbs_periode"), pk=pk
    )
    if not boleh_ubah(request.user):
        messages.error(request, "Hanya Admin/Bendahara yang dapat mengubah transaksi.")
        return redirect("bridge:transaksi_list")
    if trx.asal == Transaksi.ASAL_LOKAL and trx.jenis_mutasi == Transaksi.JENIS_SETORAN:
        return redirect("bridge:bku_setoran_ubah", pk=trx.pk)
    if trx.asal == Transaksi.ASAL_LOKAL and trx.jenis_mutasi == Transaksi.JENIS_DANA_PUSAT:
        return redirect("bridge:bku_terima_ubah", pk=trx.pk)
    if trx.asal == Transaksi.ASAL_LOKAL and trx.jenis_mutasi == Transaksi.JENIS_TRANSFER:
        return redirect("bridge:bku_transfer_ubah", pk=trx.pk)

    if trx.asal == Transaksi.ASAL_ARKAS:
        if request.method == "POST":
            form = TransaksiArkassEditForm(request.POST)
            if form.is_valid():
                tanggal_kegiatan = form.cleaned_data.get("tanggal_kegiatan") or None
                if tanggal_kegiatan and tanggal_kegiatan > trx.tanggal:
                    form.add_error(
                        "tanggal_kegiatan",
                        "Tanggal kegiatan/transaksi nyata tidak boleh setelah tanggal pencatatan BKU.",
                    )
                else:
                    pos_baru = pos_kas_dari_metode(
                        form.cleaned_data.get("metode_pembayaran") or Transaksi.METODE_TUNAI
                    )
                    reopen_msg = ""
                    try:
                        with transaction.atomic():
                            if trx.tahun >= TAHUN_BKU_MULAI:
                                pastikan_periode_tahun(trx.tahun)
                                reopen_msg = _reopen_bulan_untuk_ubah(
                                    trx.tahun, trx.bulan, request.user
                                )
                                validasi_saldo_bku(
                                    trx.tahun,
                                    trx.bulan,
                                    trx.sumber_dana_id,
                                    tambahan=[
                                        {
                                            "pk": trx.pk,
                                            "tanggal": trx.tanggal,
                                            "kode_bku": trx.kode_bku,
                                            "pos_kas": pos_baru,
                                            "saldo": trx.saldo,
                                        }
                                    ],
                                    kecuali_ids=[trx.pk],
                                )
                            trx.teks_bend26 = form.cleaned_data.get("teks_bend26") or ""
                            trx.bkp_rek = (form.cleaned_data.get("bkp_rek") or "").strip()
                            trx.metode_pembayaran = (
                                form.cleaned_data.get("metode_pembayaran") or Transaksi.METODE_TUNAI
                            )
                            trx.pos_kas = pos_baru
                            trx.tanggal_kegiatan = tanggal_kegiatan
                            trx.save(
                                update_fields=[
                                    "teks_bend26",
                                    "bkp_rek",
                                    "metode_pembayaran",
                                    "pos_kas",
                                    "tanggal_kegiatan",
                                    "diperbarui_pada",
                                ]
                            )
                            catat_audit(
                                request.user, "TRANSAKSI_UBAH_CETAK", "Transaksi", trx.pk,
                                f"Ubah teks cetak BEND26 {trx.no_bukti}",
                                {
                                    "bkp_rek": trx.bkp_rek,
                                    "metode_pembayaran": trx.metode_pembayaran,
                                    "pos_kas": trx.pos_kas,
                                    "tanggal_kegiatan": tanggal_kegiatan.isoformat() if tanggal_kegiatan else "",
                                    "reopen": reopen_msg.strip(),
                                },
                            )
                    except ValueError as exc:
                        form.add_error(None, str(exc))
                        messages.error(request, str(exc))
                    else:
                        messages.success(
                            request,
                            "Teks cetak BEND26, kriteria pembayaran & tanggal kegiatan diperbarui "
                            f"(tidak akan tertimpa sync).{reopen_msg}",
                        )
                        tujuan = request.POST.get("next") or ""
                        if not url_has_allowed_host_and_scheme(tujuan, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
                            tujuan = reverse("bridge:transaksi_list")
                        return redirect(tujuan)
        else:
            form = TransaksiArkassEditForm(
                initial={
                    "metode_pembayaran": trx.metode_pembayaran,
                    "tanggal_kegiatan": trx.tanggal_kegiatan,
                    "teks_bend26": trx.teks_bend26,
                    "bkp_rek": trx.bkp_rek,
                }
            )
        next_arkas = request.GET.get("next") or ""
        if not (next_arkas and url_has_allowed_host_and_scheme(next_arkas, allowed_hosts={request.get_host()}, require_https=request.is_secure())):
            next_arkas = ""
        konteks = {
            "form": form,
            "mode": "arkas",
            "trx": trx,
            "teks_otomatis": teks_bend26_default(trx, ProfilSekolah.ambil()),
            "kembali_url": next_arkas or f"{reverse('bridge:transaksi_list')}?tahun={trx.tahun}",
            "next_url": next_arkas,
            "judul": f"Ubah Teks Cetak — {trx.no_bukti}",
        }
        return render(request, "bridge/transaksi_form.html", konteks)

    # Transaksi lokal: form lengkap + hard-block pagu + buka kembali bulan tertutup
    tahun_trx = trx.tahun
    bulan_trx = trx.bulan
    pastikan_periode_tahun(tahun_trx)
    periode = PeriodeBKU.objects.filter(tahun=tahun_trx, bulan=bulan_trx).first()
    initial = {
        "tahun": trx.tahun,
        "sumber_dana": trx.sumber_dana_id,
        "tanggal": trx.tanggal,
        "tanggal_kegiatan": trx.tanggal_kegiatan,
        "no_bukti": trx.no_bukti,
        "kode_bku": trx.kode_bku,
        "metode_pembayaran": trx.metode_pembayaran,
        "rapbs_periode": _kunci_rapbs_periode(trx),
        "kode_rekening": trx.kode_rekening,
        "uraian": trx.uraian,
        "saldo": trx.saldo,
        "kelompok": trx.kelompok_id,
        "teks_bend26": trx.teks_bend26,
        "bkp_rek": trx.bkp_rek,
        "pajak_otomatis": trx.pajak_otomatis,
        "pajak_ppn": trx.pajak_ppn,
        "pajak_pph21": trx.pajak_pph21,
        "pajak_pph22": trx.pajak_pph22,
        "pajak_pph23": trx.pajak_pph23,
        "pajak_pph4": trx.pajak_pph4,
    }
    if request.method == "POST":
        sumber_post = _to_int(request.POST.get("sumber_dana")) or trx.sumber_dana_id
        form = TransaksiLokalForm(
            request.POST,
            tahun=tahun_trx,
            sumber_dana_id=sumber_post,
            bulan=bulan_trx,
            tahun_fixed=tahun_trx,
            bulan_fixed=bulan_trx,
            mode="ubah",
            kecuali_pk=trx.pk,
        )
        if form.is_valid():
            try:
                reopen_msg = ""
                with transaction.atomic():
                    if periode is not None:
                        p_now = PeriodeBKU.objects.select_for_update().get(pk=periode.pk)
                        if p_now.status == PeriodeBKU.STATUS_TUTUP:
                            target, nonaktif = buka_kembali(tahun_trx, bulan_trx, request.user)
                            reopen_msg = f" Bulan {target.nama_bulan} {tahun_trx} dibuka kembali"
                            if nonaktif:
                                reopen_msg += (
                                    " dan bulan "
                                    + ", ".join(f"{p.nama_bulan}" for p in nonaktif)
                                    + f" {tahun_trx} dinonaktifkan"
                                )
                            reopen_msg += "."
                            catat_audit(
                                request.user,
                                "BKU_BUKA_KEMBALI",
                                "PeriodeBKU",
                                f"{tahun_trx}-{bulan_trx:02d}",
                                f"Otomatis saat edit BKU: {reopen_msg.strip()}",
                                {},
                            )
                        elif p_now.status != PeriodeBKU.STATUS_BUKA:
                            raise ValueError(
                                "Bulan transaksi belum pernah dibuka. Selesaikan tutup buku bulan sebelumnya."
                            )
                    periksa_dan_simpan_transaksi(
                        _data_dari_form(form.cleaned_data), request.user, instance=trx
                    )
                messages.success(request, f"BKU diperbarui. Pagu kelompok mencukupi.{reopen_msg}")
                fallback = f"{reverse('bridge:transaksi_list')}?tahun={tahun_trx}&bulan={bulan_trx}"
                return redirect(_url_bku_aman(request, fallback))
            except PaguTerlampaui as exc:
                form.add_error(None, exc.pesan)
                messages.error(request, "Simpan diblokir: realisasi melebihi pagu kelompok.")
            except ValueError as exc:
                form.add_error(None, str(exc))
                messages.error(request, str(exc))
        else:
            messages.error(request, "Periksa kembali isian formulir.")
    else:
        form = TransaksiLokalForm(
            initial=initial,
            tahun=tahun_trx,
            sumber_dana_id=trx.sumber_dana_id,
            bulan=bulan_trx,
            tahun_fixed=tahun_trx,
            bulan_fixed=bulan_trx,
            mode="ubah",
            kecuali_pk=trx.pk,
        )
    next_get = request.GET.get("next") or ""
    if not (next_get and url_has_allowed_host_and_scheme(next_get, allowed_hosts={request.get_host()}, require_https=request.is_secure())):
        next_get = ""
    konteks = {
        "form": form,
        "mode": "lokal",
        "trx": trx,
        "periode": periode,
        "bulan_ditutup": bool(periode and periode.status == PeriodeBKU.STATUS_TUTUP),
        "kembali_url": next_get or f"{reverse('bridge:transaksi_list')}?tahun={tahun_trx}&bulan={bulan_trx}",
        "next_url": next_get,
        "judul": f"Ubah BKU — {trx.no_bukti or trx.pk}",
        "versi_aktif": _versi_aktif_konteks(tahun_trx, trx.sumber_dana_id),
        "peringatan_rapbs": _peringatan_rapbs_aktif(trx, form),
    }
    return render(request, "bridge/transaksi_form.html", konteks)


@require_POST
@login_required
def transaksi_hapus(request, pk: int):
    if not _wajib_boleh_ubah(request):
        return redirect("bridge:transaksi_list")
    trx = get_object_or_404(Transaksi, pk=pk)
    if trx.asal != Transaksi.ASAL_LOKAL:
        messages.error(request, "Transaksi hasil sync ARKAS tidak dapat dihapus di aplikasi ini.")
        return redirect("bridge:transaksi_list")
    ringkas = f"{trx.no_bukti} {trx.uraian[:60]} {trx.saldo}"
    tahun_trx = trx.tahun
    bulan_trx = trx.bulan
    pastikan_periode_tahun(tahun_trx)
    periode = PeriodeBKU.objects.filter(tahun=tahun_trx, bulan=bulan_trx).first()
    reopen_msg = ""
    try:
        with transaction.atomic():
            if periode is not None:
                p_now = PeriodeBKU.objects.select_for_update().get(pk=periode.pk)
                if p_now.status == PeriodeBKU.STATUS_TUTUP:
                    target, nonaktif = buka_kembali(tahun_trx, bulan_trx, request.user)
                    reopen_msg = f" Bulan {target.nama_bulan} {tahun_trx} dibuka kembali"
                    if nonaktif:
                        reopen_msg += (
                            " dan bulan "
                            + ", ".join(f"{p.nama_bulan}" for p in nonaktif)
                            + f" {tahun_trx} dinonaktifkan"
                        )
                    reopen_msg += "."
                elif p_now.status != PeriodeBKU.STATUS_BUKA:
                    raise ValueError(
                        "Bulan transaksi belum pernah dibuka. Selesaikan tutup buku bulan sebelumnya."
                    )
            ids_hapus = validasi_hapus_transaksi(trx)
            Transaksi.objects.filter(pk__in=ids_hapus).delete()
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect(_url_bku_aman(request, f"{reverse('bridge:transaksi_list')}?tahun={tahun_trx}"))
    catat_audit(
        request.user,
        "TRANSAKSI_HAPUS",
        "Transaksi",
        pk,
        f"Transaksi lokal dihapus: {ringkas}",
        {"tahun": tahun_trx, "bulan": bulan_trx, "reopen": reopen_msg.strip(), "ids": ids_hapus},
    )
    messages.success(request, f"BKU lokal dihapus.{reopen_msg}")
    return redirect(
        _url_bku_aman(request, f"{reverse('bridge:transaksi_list')}?tahun={tahun_trx}&bulan={bulan_trx}")
    )


# ---------------------------------------------------------------------------
# Mapping kode rekening -> 7 kelompok
# ---------------------------------------------------------------------------
@login_required
def mapping_list(request):
    if request.method == "POST":
        if not _wajib_boleh_ubah(request):
            return redirect("bridge:mapping_list")
        aksi = request.POST.get("aksi")
        kode = (request.POST.get("kode") or "").strip()
        try:
            if aksi == "hapus":
                hapus_mapping(kode, request.user)
                messages.success(request, f"Override mapping {kode} dihapus; kembali ke aturan otomatis ARKAS.")
            else:
                form = MappingForm(request.POST)
                if not form.is_valid() or not kode:
                    messages.error(request, "Pilih kelompok belanja yang valid.")
                else:
                    ubah_mapping(kode, form.cleaned_data["kelompok"], request.user)
                    messages.success(request, f"Mapping {kode} disimpan ke {form.cleaned_data['kelompok'].nama}.")
        except PaguTerlampaui as exc:
            messages.error(request, f"Perubahan mapping diblokir (hard-block pagu): {exc.pesan}")
        except ValueError as exc:
            messages.error(request, str(exc))
        q = request.POST.get("q") or ""
        url = reverse("bridge:mapping_list")
        return redirect(f"{url}?q={q}" if q else url)

    q = (request.GET.get("q") or "").strip()
    overrides = {m.kode_rekening: m for m in MappingRekening.objects.select_related("kelompok", "diubah_oleh")}

    kode_set = set(Transaksi.objects.exclude(kode_rekening="").values_list("kode_rekening", flat=True))
    kode_set |= set(
        RapbsItem.objects.filter(versi__is_terkini=True, versi__dihapus_di_arkas=False)
        .exclude(kode_rekening="")
        .values_list("kode_rekening", flat=True)
    )

    # Nama/uraian contoh dari RAPBS versi terkini, fallback transaksi
    nama_rek: dict[str, str] = {}
    for kode, uraian in (
        RapbsItem.objects.filter(versi__is_terkini=True, versi__dihapus_di_arkas=False)
        .exclude(kode_rekening="")
        .values_list("kode_rekening", "uraian")
    ):
        if kode not in nama_rek and uraian:
            nama_rek[kode] = uraian
    for kode, uraian in Transaksi.objects.exclude(kode_rekening="").order_by("-tanggal", "-id").values_list("kode_rekening", "uraian"):
        if kode not in nama_rek and uraian:
            nama_rek[kode] = uraian

    agregat = {
        baris["kode_rekening"]: baris
        for baris in Transaksi.objects.filter(
            ada_di_arkas=True,
            kode_bku__in=("BNU", "BPU"),
            jenis_mutasi__in=Transaksi.JENIS_DIHITUNG_REALISASI,
            saldo__gt=0,
            kelompok__isnull=False,
        )
        .exclude(kode_rekening="")
        .values("kode_rekening")
        .annotate(jumlah=Count("id"), total=Sum("saldo"))
    }
    semua_terpakai = {
        baris["kode_rekening"]: baris
        for baris in Transaksi.objects.exclude(kode_rekening="")
        .values("kode_rekening")
        .annotate(jumlah=Count("id"), total=Sum("saldo"))
    }

    kelompok_by_id = {k.id: k for k in KelompokBelanja.objects.all()}
    baris = []
    for kode in sorted(kode_set):
        nama = nama_rek.get(kode, "")
        if q and q.lower() not in kode.lower() and q.lower() not in nama.lower():
            continue
        auto_kode = kelompok_otomatis(kode)
        ov = overrides.get(kode)
        aktif_kel = ov.kelompok if ov else (kelompok_by_id.get(next((k.id for k in kelompok_by_id.values() if k.kode == auto_kode), None)) if auto_kode else None)
        agg = semua_terpakai.get(kode) or agregat.get(kode) or {}
        baris.append(
            {
                "kode": kode,
                "nama": nama,
                "auto_kode": auto_kode,
                "auto_nama": KELOMPOK_NAMA.get(auto_kode, "Tidak terpetakan") if auto_kode else "Tidak terpetakan",
                "override": ov,
                "aktif": aktif_kel.nama if aktif_kel else "Tidak terpetakan",
                "di_realisasi": bool(agregat.get(kode)),
                "jumlah": agg.get("jumlah") or 0,
                "total": agg.get("total") or 0,
            }
        )
    # Override yang kodenya tidak ada di transaksi/RAPBS tetap ditampilkan
    for kode, ov in overrides.items():
        if kode not in kode_set:
            baris.append(
                {
                    "kode": kode, "nama": "(tidak ada di data terkini)",
                    "auto_kode": kelompok_otomatis(kode),
                    "auto_nama": KELOMPOK_NAMA.get(kelompok_otomatis(kode), "Tidak terpetakan") if kelompok_otomatis(kode) else "Tidak terpetakan",
                    "override": ov, "aktif": ov.kelompok.nama, "di_realisasi": False, "jumlah": 0, "total": 0,
                }
            )
    konteks = {
        "baris": baris,
        "q": q,
        "kelompok_list": KelompokBelanja.objects.all(),
        "aturan": KELOMPOK,
        "judul": "Mapping Kode Rekening",
    }
    return render(request, "bridge/mapping.html", konteks)


# ---------------------------------------------------------------------------
# Anomali impor
# ---------------------------------------------------------------------------
@login_required
def anomali_list(request):
    if request.method == "POST":
        if not _wajib_boleh_ubah(request):
            return redirect("bridge:anomali_list")
        pk = _to_int(request.POST.get("pk"))
        anomali = AnomaliImpor.objects.filter(pk=pk).first()
        if anomali:
            anomali.diakui = True
            anomali.diakui_oleh = request.user
            anomali.save(update_fields=["diakui", "diakui_oleh"])
            catat_audit(request.user, "ANOMALI_DIAKUI", "AnomaliImpor", anomali.pk, anomali.deskripsi[:200], {})
            messages.success(request, "Anomali ditandai sudah diketahui. Data tetap diimpor apa adanya sesuai kebijakan.")
        return redirect("bridge:anomali_list")

    daftar = list(AnomaliImpor.objects.select_related("versi", "diakui_oleh").order_by("diakui", "-tahun", "-id"))
    return render(request, "bridge/anomali.html", {"daftar": daftar, "judul": "Anomali Impor"})


# ---------------------------------------------------------------------------
# Cetak BEND26
# ---------------------------------------------------------------------------
@login_required
def cetak_pilih(request):
    tahun_tersedia = daftar_tahun()
    tahun = _to_int(request.GET.get("tahun"))
    if tahun not in tahun_tersedia:
        tahun = tahun_tersedia[0] if tahun_tersedia else None
    sumber_id = _to_int(request.GET.get("sumber"))
    bulan = _to_int(request.GET.get("bulan"))
    kelompok_kode = request.GET.get("kelompok") or ""
    metode = (request.GET.get("metode") or "").strip().upper()
    if metode not in dict(Transaksi.METODE_PEMBAYARAN):
        metode = ""
    q = (request.GET.get("q") or "").strip()

    qs = Transaksi.objects.select_related("kelompok", "sumber_dana")
    if tahun:
        qs = qs.filter(tahun=tahun)
    qs = qs.filter(
        ada_di_arkas=True, kode_bku="BPU", jenis_mutasi=Transaksi.JENIS_BELANJA, kelompok__isnull=False
    )
    if sumber_id:
        qs = qs.filter(sumber_dana_id=sumber_id)
    if bulan:
        qs = qs.filter(tanggal__month=bulan)
    if kelompok_kode:
        qs = qs.filter(kelompok__kode=kelompok_kode)
    if metode:
        qs = qs.filter(metode_pembayaran=metode)
    if q:
        qs = qs.filter(Q(no_bukti__icontains=q) | Q(uraian__icontains=q) | Q(kode_rekening__icontains=q))
    qs = qs.order_by("tanggal", "no_bukti", "id")
    daftar = list(qs[:300])
    ids_daftar = [str(t.pk) for t in daftar]
    riwayat_cetak: dict[str, dict] = {}
    if ids_daftar:
        catatan_baru = AuditLog.objects.filter(
            aksi="BEND26_CETAK",
            objek="Transaksi",
            objek_id__in=ids_daftar,
        ).values("objek_id").annotate(jumlah=Count("id"), terakhir=Max("waktu"))
        for catatan in catatan_baru:
            riwayat_cetak[catatan["objek_id"]] = {
                "jumlah": catatan["jumlah"],
                "terakhir": catatan["terakhir"],
            }

        # Bawa hitungan PDF dari log lama yang masih berbentuk satu catatan batch.
        for log_lama in AuditLog.objects.filter(aksi="CETAK_PDF", objek="BEND26").only(
            "objek_id", "waktu", "detail"
        ):
            if (log_lama.detail or {}).get("pelacakan_per_transaksi"):
                continue
            for pk in set(filter(None, log_lama.objek_id.split(","))):
                if pk not in ids_daftar:
                    continue
                riwayat = riwayat_cetak.setdefault(pk, {"jumlah": 0, "terakhir": None})
                riwayat["jumlah"] += 1
                if riwayat["terakhir"] is None or log_lama.waktu > riwayat["terakhir"]:
                    riwayat["terakhir"] = log_lama.waktu

    profil = ProfilSekolah.ambil()
    for t in daftar:
        t.siap_cetak = bool((t.teks_bend26 or "").strip())
        riwayat = riwayat_cetak.get(str(t.pk), {})
        t.jumlah_cetak_bend26 = riwayat.get("jumlah", 0)
        t.terakhir_cetak_bend26 = riwayat.get("terakhir")
    konteks = {
        "daftar": daftar,
        "tahun": tahun,
        "tahun_tersedia": tahun_tersedia,
        "sumber_tersedia": daftar_sumber_dana(tahun),
        "sumber_id": sumber_id,
        "bulan": bulan,
        "bulan_list": list(range(1, 13)),
        "kelompok_kode": kelompok_kode,
        "kelompok_list": KelompokBelanja.objects.all(),
        "metode": metode,
        "metode_list": Transaksi.METODE_PEMBAYARAN,
        "q": q,
        "profil": profil,
        "judul": "Cetak BEND26",
    }
    return render(request, "bridge/cetak_pilih.html", konteks)


def _muat_slip_dari_ids(ids: list[int]) -> list[dict]:
    trx = list(
        Transaksi.objects.filter(
            pk__in=ids,
            ada_di_arkas=True,
            kode_bku="BPU",
            jenis_mutasi=Transaksi.JENIS_BELANJA,
            kelompok__isnull=False,
        ).select_related("kelompok", "sumber_dana")
    )
    by_id = {t.pk: t for t in trx}
    profil = ProfilSekolah.ambil()
    penjab_cache: dict[int, PenjabTahun | None] = {}
    slips = []
    for pk in ids:
        t = by_id.get(pk)
        if not t:
            continue
        if t.tahun not in penjab_cache:
            penjab_cache[t.tahun] = penjab_untuk_tahun(t.tahun)
        slips.append(data_slip_bend26(t, profil, penjab_cache[t.tahun]))
    return slips


def _parse_ids(request) -> list[int]:
    # Form pemilihan mengirim `ids` berulang (satu per checkbox), sedangkan
    # tautan unduh PDF mengirim satu nilai CSV. Dukung kedua format tersebut.
    mentah = [
        bagian
        for nilai in (request.POST if request.method == "POST" else request.GET).getlist("ids")
        for bagian in nilai.split(",")
    ]
    hasil = []
    for m in mentah:
        n = _to_int(m.strip())
        if n and n not in hasil:
            hasil.append(n)
    return hasil[:120]


def _catat_cetak_bend26(user, slips: list[dict], metode: str) -> None:
    """Simpan satu riwayat cetak per transaksi tanpa mengubah data sumber BKU."""
    for s in slips:
        trx = s["trx"]
        catat_audit(
            user,
            "BEND26_CETAK",
            "Transaksi",
            trx.pk,
            f"BEND26 {metode} dimulai/dibuat.",
            {"metode": metode, "tahun": trx.tahun, "no_bukti": trx.no_bukti or ""},
        )


@require_POST
@login_required
def catat_cetak_bend26(request):
    ids = _parse_ids(request)
    if not ids:
        return HttpResponseBadRequest("Tidak ada transaksi dipilih.")
    slips = _muat_slip_dari_ids(ids)
    if not slips:
        return HttpResponseBadRequest("Transaksi yang dipilih tidak ditemukan.")
    _catat_cetak_bend26(request.user, slips, "browser")
    return HttpResponse(status=204)


def _halaman_slip(slips: list[dict]) -> list[list[dict]]:
    return [slips[i : i + 2] for i in range(0, len(slips), 2)]


@login_required
def cetak_preview(request):
    ids = _parse_ids(request)
    if not ids:
        messages.warning(request, "Pilih minimal satu transaksi untuk dicetak.")
        return redirect("bridge:cetak_pilih")
    slips = _muat_slip_dari_ids(ids)
    if not slips:
        messages.warning(request, "Transaksi yang dipilih tidak ditemukan.")
        return redirect("bridge:cetak_pilih")
    konteks = {
        "halaman": _halaman_slip(slips),
        "jumlah": len(slips),
        "ids_csv": ",".join(str(s["trx"].pk) for s in slips),
        "auto_print": request.GET.get("auto") == "1",
        "untuk_pdf": False,
        "judul": "Pratinjau BEND26",
    }
    return render(request, "bridge/bend26.html", konteks)


@login_required
def cetak_pdf(request):
    ids = _parse_ids(request)
    if not ids:
        return HttpResponseBadRequest("Tidak ada transaksi dipilih.")
    slips = _muat_slip_dari_ids(ids)
    if not slips:
        return HttpResponseBadRequest("Transaksi tidak ditemukan.")
    html = render_to_string(
        "bridge/bend26.html",
        {
            "halaman": _halaman_slip(slips),
            "jumlah": len(slips),
            "ids_csv": ",".join(str(s["trx"].pk) for s in slips),
            "auto_print": False,
            "untuk_pdf": True,
        },
        request=request,
    )
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            channel = settings.BEND26_BROWSER_CHANNEL or None
            launch_kwargs = {"headless": True}
            if channel:
                launch_kwargs["channel"] = channel
            browser = p.chromium.launch(**launch_kwargs)
            page = browser.new_page()
            page.set_content(html, wait_until="load")
            pdf_bytes = page.pdf(
                width="216mm",
                height="330mm",
                print_background=True,
                prefer_css_page_size=True,
                margin={"top": "0", "bottom": "0", "left": "0", "right": "0"},
            )
            browser.close()
    except Exception as exc:  # noqa: BLE001
        log.exception("Gagal membuat PDF BEND26")
        pesan = (
            "Gagal membuat PDF otomatis (Edge/Chrome untuk Playwright tidak tersedia). "
            "Gunakan tombol Cetak lalu pilih 'Simpan sebagai PDF'. Detail: " + str(exc)
        )
        return HttpResponse(pesan, status=503, content_type="text/plain; charset=utf-8")

    nama_file = f"BEND26_{timezone.localtime().strftime('%Y%m%d_%H%M%S')}.pdf"
    resp = HttpResponse(pdf_bytes, content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="{nama_file}"'
    _catat_cetak_bend26(request.user, slips, "PDF")
    catat_audit(
        request.user,
        "CETAK_PDF",
        "BEND26",
        ",".join(str(s["trx"].pk) for s in slips[:20]),
        f"PDF {len(slips)} transaksi",
        {"jumlah": len(slips), "pelacakan_per_transaksi": True},
    )
    return resp


# ---------------------------------------------------------------------------
# Audit log & pengaturan
# ---------------------------------------------------------------------------
@login_required
def audit_list(request):
    qs = AuditLog.objects.select_related("pengguna")
    aksi = request.GET.get("aksi") or ""
    if aksi:
        qs = qs.filter(aksi=aksi)
    paginator = Paginator(qs, 60)
    halaman = paginator.get_page(request.GET.get("hal"))
    aksi_tersedia = list(AuditLog.objects.values_list("aksi", flat=True).distinct().order_by("aksi"))
    return render(
        request,
        "bridge/audit.html",
        {"halaman": halaman, "aksi": aksi, "aksi_tersedia": aksi_tersedia, "judul": "Audit Log"},
    )


@login_required
def pengaturan(request):
    profil = ProfilSekolah.ambil()
    arkas_form = ArkasConfigForm(
        initial={
            "arkas_db_file": settings.ARKAS_DB_FILE or "",
            "arkas_db_key": settings.ARKAS_DB_KEY or "",
        }
    )
    if request.method == "POST":
        if not _wajib_boleh_ubah(request):
            return redirect("bridge:pengaturan")
        if request.POST.get("aksi") == "arkas":
            arkas_form = ArkasConfigForm(request.POST)
            if arkas_form.is_valid():
                file_db = arkas_form.cleaned_data["arkas_db_file"]
                kunci = arkas_form.cleaned_data["arkas_db_key"]
                ok, pesan = runtime_config.uji_koneksi_arkas(file_db, kunci)
                if not ok:
                    arkas_form.add_error("arkas_db_key", f"Koneksi ARKAS gagal: {pesan}")
                    messages.error(request, f"Koneksi ARKAS gagal: {pesan}")
                elif request.POST.get("uji") == "1":
                    messages.success(request, f"Tes koneksi berhasil: {pesan}")
                else:
                    runtime_config.simpan_arkas_config(file_db, kunci)
                    catat_audit(
                        request.user,
                        "PENGATURAN_UBAH",
                        "ArkasConfig",
                        "",
                        "Lokasi/kunci database ARKAS diperbarui.",
                        {"arkas_db_file": file_db},
                    )
                    messages.success(request, "Konfigurasi ARKAS disimpan. Silakan lakukan sinkronisasi untuk menarik data terbaru.")
                    return redirect("bridge:pengaturan")
            form = ProfilForm(
                initial={
                    "nama": profil.nama,
                    "kecamatan": profil.kecamatan,
                    "tempat_ttd": profil.tempat_ttd,
                    "label_lembar": profil.label_lembar,
                    "sub_kegiatan": profil.sub_kegiatan,
                    "kegiatan": profil.kegiatan,
                }
            )
        else:
            form = ProfilForm(request.POST)
            if form.is_valid():
                for field in ("nama", "kecamatan", "tempat_ttd", "label_lembar", "sub_kegiatan", "kegiatan"):
                    setattr(profil, field, form.cleaned_data[field])
                profil.save()
                catat_audit(request.user, "PENGATURAN_UBAH", "ProfilSekolah", profil.pk, "Pengaturan profil & cetak diperbarui.", {})
                messages.success(request, "Pengaturan disimpan. Pengaturan cetak tidak ditimpa oleh sync.")
                return redirect("bridge:pengaturan")
    else:
        form = ProfilForm(
            initial={
                "nama": profil.nama,
                "kecamatan": profil.kecamatan,
                "tempat_ttd": profil.tempat_ttd,
                "label_lembar": profil.label_lembar,
                "sub_kegiatan": profil.sub_kegiatan,
                "kegiatan": profil.kegiatan,
            }
        )
    penjab = list(PenjabTahun.objects.order_by("-tahun"))
    return render(
        request,
        "bridge/pengaturan.html",
        {
            "form": form,
            "arkas_form": arkas_form,
            "arkas_info": _info_arkas(),
            "profil": profil,
            "penjab": penjab,
            "judul": "Pengaturan",
        },
    )


# ---------------------------------------------------------------------------
# Akun pengguna
# ---------------------------------------------------------------------------
def _wajib_admin(request):
    if boleh_kelola_akun(request.user):
        return None
    messages.error(request, "Hanya Administrator yang dapat mengelola akun pengguna.")
    return redirect("bridge:akun_saya")


def _konteks_akun_saya(request, form_akun=None, form_sandi=None) -> dict:
    user = request.user
    return {
        "judul": "Akun Saya",
        "form_akun": form_akun
        or AkunSayaForm(user=user, initial={"nama": user.get_full_name(), "email": user.email}),
        "form_sandi": form_sandi or GantiSandiForm(user),
        "peran_kode": peran_pengguna(user),
        "peran_label": label_peran(user),
    }


@login_required
def akun_saya(request):
    user = request.user
    if request.method == "POST":
        form = AkunSayaForm(request.POST, user=user)
        if form.is_valid():
            sebelum = {"nama": user.get_full_name(), "email": user.email}
            form.save()
            sesudah = {"nama": user.get_full_name(), "email": user.email}
            if sebelum != sesudah:
                catat_audit(
                    request.user,
                    "AKUN_UBAH",
                    "User",
                    user.pk,
                    "Profil akun sendiri diperbarui.",
                    {"sebelum": sebelum, "sesudah": sesudah},
                )
                messages.success(request, "Profil akun berhasil diperbarui.")
            else:
                messages.info(request, "Tidak ada perubahan pada profil akun.")
            return redirect("bridge:akun_saya")
        return render(request, "bridge/akun_saya.html", _konteks_akun_saya(request, form_akun=form))
    return render(request, "bridge/akun_saya.html", _konteks_akun_saya(request))


@require_POST
@login_required
def akun_ganti_sandi(request):
    form = GantiSandiForm(request.user, request.POST)
    if form.is_valid():
        form.save()
        update_session_auth_hash(request, form.user)
        catat_audit(
            request.user,
            "AKUN_SANDI",
            "User",
            request.user.pk,
            "Kata sandi akun sendiri diganti.",
            {},
        )
        messages.success(request, "Kata sandi berhasil diganti. Sesi Anda saat ini tetap aktif.")
        return redirect("bridge:akun_saya")
    return render(request, "bridge/akun_saya.html", _konteks_akun_saya(request, form_sandi=form))


@login_required
def akun_list(request):
    tolak = _wajib_admin(request)
    if tolak:
        return tolak
    User = get_user_model()
    pengguna = list(User.objects.prefetch_related("groups").order_by("username"))
    daftar = [
        {"user": u, "peran": peran_pengguna(u), "peran_label": label_peran(u)}
        for u in pengguna
    ]
    konteks = {
        "daftar": daftar,
        "total": len(pengguna),
        "jumlah_aktif": sum(1 for u in pengguna if u.is_active),
        "jumlah_admin": sum(1 for r in daftar if r["peran"] == "admin"),
        "judul": "Kelola Akun",
    }
    return render(request, "bridge/akun_list.html", konteks)


@login_required
def akun_baru(request):
    tolak = _wajib_admin(request)
    if tolak:
        return tolak
    if request.method == "POST":
        form = PenggunaBaruForm(request.POST)
        if form.is_valid():
            pengguna = form.save()
            catat_audit(
                request.user,
                "PENGGUNA_TAMBAH",
                "User",
                pengguna.pk,
                f"Akun '{pengguna.username}' dibuat ({label_peran(pengguna)}).",
                {"username": pengguna.username, "peran": peran_pengguna(pengguna)},
            )
            messages.success(request, f"Akun '{pengguna.username}' berhasil dibuat.")
            return redirect("bridge:akun_list")
    else:
        form = PenggunaBaruForm()
    return render(request, "bridge/akun_form.html", {"form": form, "mode": "baru", "judul": "Tambah Akun"})


@login_required
def akun_ubah(request, pk: int):
    tolak = _wajib_admin(request)
    if tolak:
        return tolak
    User = get_user_model()
    target = get_object_or_404(User, pk=pk)
    kunci = target.pk == request.user.pk
    sebelum = {
        "nama": target.get_full_name(),
        "email": target.email,
        "peran": peran_pengguna(target),
        "aktif": target.is_active,
    }
    if request.method == "POST":
        form = PenggunaUbahForm(request.POST, instance=target, kunci_peran=kunci)
        if form.is_valid():
            pengguna = form.save()
            sesudah = {
                "nama": pengguna.get_full_name(),
                "email": pengguna.email,
                "peran": peran_pengguna(pengguna),
                "aktif": pengguna.is_active,
            }
            perubahan = {
                k: {"dari": sebelum[k], "ke": sesudah[k]}
                for k in sebelum
                if sebelum[k] != sesudah[k]
            }
            if perubahan:
                catat_audit(
                    request.user,
                    "PENGGUNA_UBAH",
                    "User",
                    pengguna.pk,
                    f"Akun '{pengguna.username}' diperbarui.",
                    {"username": pengguna.username, "perubahan": perubahan},
                )
                messages.success(request, f"Akun '{pengguna.username}' berhasil diperbarui.")
            else:
                messages.info(request, "Tidak ada perubahan pada akun.")
            return redirect("bridge:akun_list")
    else:
        form = PenggunaUbahForm(instance=target, kunci_peran=kunci)
    return render(
        request,
        "bridge/akun_form.html",
        {
            "form": form,
            "mode": "ubah",
            "target": target,
            "kunci_peran": kunci,
            "judul": f"Ubah Akun — {target.username}",
        },
    )


@login_required
def akun_reset_sandi(request, pk: int):
    tolak = _wajib_admin(request)
    if tolak:
        return tolak
    User = get_user_model()
    target = get_object_or_404(User, pk=pk)
    if request.method == "POST":
        form = ResetSandiForm(target, request.POST)
        if form.is_valid():
            form.save()
            if target.pk == request.user.pk:
                update_session_auth_hash(request, target)
            catat_audit(
                request.user,
                "PENGGUNA_SANDI",
                "User",
                target.pk,
                f"Kata sandi akun '{target.username}' direset oleh Administrator.",
                {"username": target.username},
            )
            messages.success(request, f"Kata sandi akun '{target.username}' berhasil direset.")
            return redirect("bridge:akun_list")
    else:
        form = ResetSandiForm(target)
    return render(
        request,
        "bridge/akun_sandi_admin.html",
        {
            "form": form,
            "target": target,
            "peran_label": label_peran(target),
            "adalah_saya": target.pk == request.user.pk,
            "judul": f"Reset Kata Sandi — {target.username}",
        },
    )


# ---------------------------------------------------------------------------
# Rekonsiliasi bulanan & akhir tahun
# ---------------------------------------------------------------------------
REKON_DOKUMEN = [
    {"kode": "rekap", "judul": "Form Rekapitulasi", "sub": "Rekap penerimaan & realisasi belanja"},
    {"kode": "ba", "judul": "BA Rekonsiliasi", "sub": "Saldo awal, mutasi, saldo akhir"},
    {"kode": "bap", "judul": "BAP Pemeriksaan Kas", "sub": "Berita acara & lampiran register"},
]
REKON_DOK_VALID = {"rekap", "ba", "bap", "semua"}


def _rekon_cari_user(nama: str):
    nama = (nama or "").strip()
    if not nama:
        return None
    for pengguna in get_user_model().objects.all():
        if (pengguna.get_full_name() or "").strip().lower() == nama.lower():
            return pengguna
        if (pengguna.username or "").lower() == nama.lower():
            return pengguna
    return None


def _rekon_sinkron_pejabat(rekon: RekonPeriode) -> None:
    """Tautkan FK KS/Bendahara ke akun yang namanya sama dengan Penjab tahun tersebut."""
    penjab = penjab_untuk_tahun(rekon.tahun)
    if not penjab:
        return
    rekon.kepala_sekolah = _rekon_cari_user(penjab.nama_kepsek)
    rekon.bendahara = _rekon_cari_user(penjab.nama_bendahara)


@login_required
def rekon_list(request):
    tahun_list = set(daftar_tahun())
    tahun_list.update(RekonPeriode.objects.values_list("tahun", flat=True))
    tahun_tersedia = sorted((t for t in tahun_list if t), reverse=True)
    tahun = _to_int(request.GET.get("tahun"))
    if tahun not in tahun_tersedia:
        tahun = None
    qs = RekonPeriode.objects.select_related("sumber_dana", "dibuat_oleh", "kepala_sekolah", "bendahara")
    if tahun:
        qs = qs.filter(tahun=tahun)
    daftar = list(qs.order_by("-tahun", "-bulan", "-dibuat_pada"))
    total = RekonPeriode.objects.count()
    jumlah_draft = RekonPeriode.objects.filter(status=RekonPeriode.STATUS_DRAFT).count()
    jumlah_selesai = RekonPeriode.objects.filter(status=RekonPeriode.STATUS_SELESAI).count()
    jumlah_tahunan = RekonPeriode.objects.filter(tipe=RekonPeriode.TIPE_TAHUNAN).count()
    return render(
        request,
        "bridge/rekon_list.html",
        {
            "judul": "Rekonsiliasi",
            "daftar": daftar,
            "tahun": tahun,
            "tahun_tersedia": tahun_tersedia,
            "total": total,
            "jumlah_draft": jumlah_draft,
            "jumlah_selesai": jumlah_selesai,
            "jumlah_tahunan": jumlah_tahunan,
            "boleh_ubah": boleh_ubah(request.user),
        },
    )


@login_required
def rekon_detail(request, pk: int):
    rekon = get_object_or_404(
        RekonPeriode.objects.select_related("sumber_dana", "kepala_sekolah", "bendahara", "dibuat_oleh"),
        pk=pk,
    )
    data = get_rekon_data(rekon)
    dok = (request.GET.get("dok") or "rekap").lower()
    if dok not in REKON_DOK_VALID:
        dok = "rekap"
    return render(
        request,
        "bridge/rekon_detail.html",
        {
            "judul": f"Rekonsiliasi {rekon.label_periode}",
            "rekon": rekon,
            "data": data,
            "dok": dok,
            "daftar_dok": REKON_DOKUMEN,
            "boleh_ubah": boleh_ubah(request.user),
        },
    )


def _rekon_grup_override() -> dict[str, list[str]]:
    teks = {nama: path for nama, _label, path, _help in REKON_OV_TEKS}
    return {
        "pejabat": ["ov_tempat", "ov_nama_kepsek", "ov_nip_kepsek", "ov_nama_bendahara", "ov_nip_bendahara"],
        "rekap": [nama for nama, _label, path, _help in REKON_OV_ANGKA if path[0] == "rekap"],
        "rekap_kat": [f"ov_rekap_{kolom}_{kode}" for kode, _lbl, _g in REKON_BARIS_BELANJA for kolom in ("reg", "kin")],
        "ba": [nama for nama, _label, path, _help in REKON_OV_ANGKA if path[0] == "ba"] + ["ov_ba_catatan"],
        "bap": [nama for nama, _label, path, _help in REKON_OV_ANGKA if path[0] == "bap"]
        + [nama for nama, _label, _path in REKON_OV_TANGGAL]
        + ["ov_bap_penjelasan_selisih", "ov_bap_jabatan_bendahara"],
    }


@login_required
def rekon_baru(request):
    if not _wajib_boleh_ubah(request):
        return redirect("bridge:rekon_list")
    if request.method == "POST":
        form = RekonPeriodeForm(request.POST, user=request.user)
        if form.is_valid():
            rekon = form.save(commit=False)
            rekon.dibuat_oleh = request.user
            rekon.tanggal_selesai = timezone.now() if rekon.status == RekonPeriode.STATUS_SELESAI else None
            _rekon_sinkron_pejabat(rekon)
            rekon.save()
            catat_audit(
                request.user,
                "REKON_BUAT",
                "RekonPeriode",
                rekon.pk,
                f"Periode rekonsiliasi {rekon.label_periode} dibuat.",
                {"tahun": rekon.tahun, "bulan": rekon.bulan, "tipe": rekon.tipe, "sumber_dana": str(rekon.sumber_dana or "")},
            )
            messages.success(request, "Periode rekonsiliasi dibuat. Periksa pratinjau dokumen sebelum dicetak.")
            return redirect("bridge:rekon_detail", pk=rekon.pk)
    else:
        form = RekonPeriodeForm(user=request.user)
    return render(
        request,
        "bridge/rekon_form.html",
        {
            "judul": "Buat Rekonsiliasi Baru",
            "form": form,
            "rekon": None,
            "data": None,
            "boleh_ubah": True,
            "grup": _rekon_grup_override(),
        },
    )


@login_required
def rekon_ubah(request, pk: int):
    rekon = get_object_or_404(
        RekonPeriode.objects.select_related("sumber_dana", "kepala_sekolah", "bendahara"), pk=pk
    )
    if not _wajib_boleh_ubah(request):
        return redirect("bridge:rekon_detail", pk=pk)
    if request.method == "POST":
        form = RekonPeriodeForm(request.POST, instance=rekon, user=request.user)
        if form.is_valid():
            obj = form.save(commit=False)
            if obj.status == RekonPeriode.STATUS_SELESAI:
                obj.tanggal_selesai = obj.tanggal_selesai or timezone.now()
            else:
                obj.tanggal_selesai = None
            _rekon_sinkron_pejabat(obj)
            obj.save()
            catat_audit(
                request.user,
                "REKON_UBAH",
                "RekonPeriode",
                obj.pk,
                f"Periode rekonsiliasi {obj.label_periode} diperbarui.",
                {"tahun": obj.tahun, "bulan": obj.bulan, "tipe": obj.tipe, "status": obj.status},
            )
            messages.success(request, "Periode rekonsiliasi diperbarui.")
            dok = (request.POST.get("dok_kembali") or "rekap").lower()
            if dok not in REKON_DOK_VALID:
                dok = "rekap"
            return redirect(f"{reverse('bridge:rekon_detail', args=[obj.pk])}?dok={dok}")
    else:
        form = RekonPeriodeForm(instance=rekon, user=request.user)
    data = get_rekon_data(rekon)
    return render(
        request,
        "bridge/rekon_form.html",
        {
            "judul": f"Ubah Rekonsiliasi — {rekon.label_periode}",
            "form": form,
            "rekon": rekon,
            "data": data,
            "boleh_ubah": True,
            "grup": _rekon_grup_override(),
        },
    )


@require_POST
@login_required
def rekon_hapus(request, pk: int):
    rekon = get_object_or_404(RekonPeriode, pk=pk)
    if not _wajib_boleh_ubah(request):
        return redirect("bridge:rekon_detail", pk=pk)
    label = f"{rekon.label_periode} ({rekon.get_tipe_display()})"
    rekon.delete()
    catat_audit(request.user, "REKON_HAPUS", "RekonPeriode", pk, f"Periode rekonsiliasi {label} dihapus.", {})
    messages.success(request, "Periode rekonsiliasi dihapus.")
    return redirect("bridge:rekon_list")


def _rekon_buat_pdf(html: str) -> bytes:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        channel = settings.BEND26_BROWSER_CHANNEL or None
        launch_kwargs = {"headless": True}
        if channel:
            launch_kwargs["channel"] = channel
        browser = p.chromium.launch(**launch_kwargs)
        page = browser.new_page()
        page.set_content(html, wait_until="load")
        pdf_bytes = page.pdf(
            width="216mm",
            height="330mm",
            print_background=True,
            prefer_css_page_size=True,
            margin={"top": "0", "bottom": "0", "left": "0", "right": "0"},
        )
        browser.close()
    return pdf_bytes


@login_required
def rekon_pdf(request, pk: int):
    rekon = get_object_or_404(
        RekonPeriode.objects.select_related("sumber_dana", "kepala_sekolah", "bendahara"), pk=pk
    )
    dok = (request.GET.get("dok") or "rekap").lower()
    if dok not in REKON_DOK_VALID:
        return HttpResponseBadRequest("Jenis dokumen rekonsiliasi tidak dikenal.")
    data = get_rekon_data(rekon)
    dokumen = ["rekap", "ba", "bap"] if dok == "semua" else [dok]
    periode_file = (
        f"{rekon.tahun}"
        if rekon.tipe == RekonPeriode.TIPE_TAHUNAN
        else f"{rekon.tahun}_{rekon.bulan or 0:02d}"
    )
    nama_file = f"Rekonsiliasi_{periode_file}_{dok}.pdf"
    html = render_to_string(
        "bridge/rekon_dokumen.html",
        {"data": data, "dokumen": dokumen, "rekon": rekon, "untuk_pdf": True},
        request=request,
    )
    if request.GET.get("format") == "html":
        nama_html = nama_file[:-4] + ".html"
        resp = HttpResponse(html, content_type="text/html; charset=utf-8")
        resp["Content-Disposition"] = f'inline; filename="{nama_html}"'
        return resp
    try:
        pdf_bytes = _rekon_buat_pdf(html)
    except Exception as exc:  # noqa: BLE001
        log.exception("Gagal membuat PDF rekonsiliasi")
        pesan = (
            "Gagal membuat PDF otomatis (Edge/Chrome untuk Playwright tidak tersedia). "
            "Buka endpoint yang sama dengan ?format=html lalu gunakan Cetak / Simpan sebagai PDF. "
            "Detail: " + str(exc)
        )
        return HttpResponse(pesan, status=503, content_type="text/plain; charset=utf-8")
    resp = HttpResponse(pdf_bytes, content_type="application/pdf")
    disposition = "attachment" if request.GET.get("unduh") == "1" else "inline"
    resp["Content-Disposition"] = f'{disposition}; filename="{nama_file}"'
    if request.GET.get("unduh") == "1" or request.GET.get("catat") == "1":
        catat_audit(
            request.user,
            "REKON_CETAK",
            "RekonPeriode",
            rekon.pk,
            f"Cetak {dok} rekonsiliasi {rekon.label_periode}",
            {"dok": dok, "format": "pdf"},
        )
    return resp
