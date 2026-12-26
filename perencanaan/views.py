"""Views modul Perencanaan (PBD, RKT/RKAS, RKJM, Rapor, dan Analisis Relevansi)."""
from __future__ import annotations

import json
import logging
from collections import OrderedDict

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from bridge.services import boleh_ubah, catat_audit

from . import penyimpanan
from .forms import (
    EvaluasiManualForm,
    GenerateForm,
    ImporIdentitasForm,
    ItemAnggaranForm,
    ItemProgramForm,
    KonfigurasiAIForm,
    SatuanPendidikanForm,
    UploadAcuanForm,
    UploadRaporForm,
)
from .models import (
    DokumenAcuan,
    DokumenPerencanaan,
    EvaluasiDokumen,
    FileDokumen,
    ItemAnggaran,
    ItemProgram,
    KonfigurasiAI,
    RaporPendidikan,
    SatuanPendidikan,
)
from .parsers.dokumen_parser import parse_dokumen_acuan
from .services import ai as ai_service
from .services.analisis import (
    daftar_prioritas,
    fmt_angka,
    indikator_utama,
    susun_ringkasan_rapor,
)
from .services.evaluasi import buat_evaluasi_otomatis, hitung_ulang_total, nilai_dokumen, ringkas_keuangan
from .services.generator import (
    bangun_program_dan_anggaran,
    generate_dokumen,
    regenerasi_dokumen,
)
from .services.impor import data_profil_bridge, impor_identitas_dari_bridge
from .services.pdf_pratinjau import (
    JENIS_DOCX,
    PratinjauError,
    berkas_docx_terpilih,
    hapus_pratinjau_dokumen,
    siapkan_pratinjau,
)
from .services.rapor_io import hapus_rapor, impor_rapor
from .services.relevansi import analisis_relevansi
from .services.tren import tren_per_satuan

log = logging.getLogger("perencanaan.views")


def _boleh_ubah(request) -> bool:
    if boleh_ubah(request.user):
        return True
    messages.error(request, "Anda tidak memiliki hak untuk melakukan aksi ini (hanya Admin/Bendahara).")
    return False


def _kembali_aman(request) -> str:
    """Ambil URL tujuan kembali yang aman (hanya di dalam modul perencanaan)."""
    kandidat = (request.POST.get("kembali") or request.GET.get("kembali") or "").strip()
    if not kandidat or not kandidat.startswith("/perencanaan/"):
        return ""
    if not url_has_allowed_host_and_scheme(
        kandidat, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return ""
    return kandidat


def _pisah_berkas_per_versi(dok: DokumenPerencanaan) -> list[dict]:
    grup: "OrderedDict[int, list[FileDokumen]]" = OrderedDict()
    for f in dok.berkas.all().order_by("-versi", "jenis", "-dibuat_pada"):
        grup.setdefault(f.versi, []).append(f)
    versi_tertinggi = max(grup) if grup else 0
    return [
        {"versi": versi, "files": files, "terbaru": versi == versi_tertinggi}
        for versi, files in grup.items()
    ]


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
@login_required
def dashboard(request):
    jumlah_satuan = SatuanPendidikan.objects.count()
    jumlah_rapor = RaporPendidikan.objects.count()
    jumlah_dokumen = DokumenPerencanaan.objects.count()
    jumlah_acuan = DokumenAcuan.objects.count()
    dokumen_terbaru = list(
        DokumenPerencanaan.objects.select_related("satuan", "rapor").order_by("-diperbarui_pada")[:8]
    )
    for d in dokumen_terbaru:
        d.eval_terakhir = d.evaluasi.first()
    rapor_terbaru = list(RaporPendidikan.objects.select_related("satuan").order_by("-diunggah_pada")[:5])
    acuan_terbaru = list(DokumenAcuan.objects.select_related("satuan").order_by("-diunggah_pada")[:5])
    untuk_ditinjau = EvaluasiDokumen.objects.filter(status="PERLU_REVISI").count()
    konteks = {
        "judul": "Perencanaan (PBD)",
        "jumlah_satuan": jumlah_satuan,
        "jumlah_rapor": jumlah_rapor,
        "jumlah_dokumen": jumlah_dokumen,
        "jumlah_acuan": jumlah_acuan,
        "untuk_ditinjau": untuk_ditinjau,
        "dokumen_terbaru": dokumen_terbaru,
        "rapor_terbaru": rapor_terbaru,
        "acuan_terbaru": acuan_terbaru,
        "tren_rapor": tren_per_satuan(),
        "ai_status": ai_service.status_ringkas(),
        "menu_aktif": "dashboard",
    }
    return render(request, "perencanaan/dashboard.html", konteks)


# ---------------------------------------------------------------------------
# Satuan Pendidikan
# ---------------------------------------------------------------------------
@login_required
def satuan_list(request):
    q = (request.GET.get("q") or "").strip()
    qs = SatuanPendidikan.objects.annotate(jml_rapor=Count("rapor", distinct=True), jml_dokumen=Count("dokumen", distinct=True))
    if q:
        qs = qs.filter(
            Q(nama__icontains=q) | Q(npsn__icontains=q) | Q(kabupaten__icontains=q) | Q(kecamatan__icontains=q)
        )
    daftar = list(qs.order_by("nama"))
    profil = data_profil_bridge()
    return render(
        request,
        "perencanaan/satuan_list.html",
        {
            "judul": "Satuan Pendidikan",
            "daftar": daftar,
            "q": q,
            "profil_bridge": profil,
            "menu_aktif": "satuan",
        },
    )


@login_required
def satuan_baru(request):
    if request.method == "POST":
        if not _boleh_ubah(request):
            return redirect("perencanaan:satuan_list")
        form = SatuanPendidikanForm(request.POST)
        if form.is_valid():
            obj = form.save()
            catat_audit(request.user, "PBD_SATUAN_TAMBAH", "SatuanPendidikan", str(obj.pk), f"Satuan pendidikan {obj.nama} ditambahkan.", {"npsn": obj.npsn})
            messages.success(request, f"Satuan pendidikan {obj.nama} berhasil disimpan.")
            return redirect("perencanaan:satuan_detail", pk=obj.pk)
    else:
        inisial = {}
        if request.GET.get("dari_bridge"):
            data = data_profil_bridge()
            for k, v in data.items():
                if not k.startswith("_") and hasattr(SatuanPendidikan, k):
                    inisial[k] = v
            messages.info(request, "Form diisi dari Profil Sekolah & Penjab ARKAS (bila tersedia). Periksa dan lengkapi sebelum menyimpan.")
        form = SatuanPendidikanForm(initial=inisial)
    return render(
        request,
        "perencanaan/satuan_form.html",
        {"judul": "Tambah Satuan Pendidikan", "form": form, "obj": None, "menu_aktif": "satuan"},
    )


@login_required
def satuan_ubah(request, pk: int):
    obj = get_object_or_404(SatuanPendidikan, pk=pk)
    kembali = _kembali_aman(request)
    tujuan = kembali or reverse("perencanaan:satuan_detail", args=[obj.pk])
    if request.method == "POST":
        if not _boleh_ubah(request):
            return redirect(tujuan)
        form = SatuanPendidikanForm(request.POST, instance=obj)
        if form.is_valid():
            obj = form.save()
            catat_audit(request.user, "PBD_SATUAN_UBAH", "SatuanPendidikan", str(obj.pk), f"Identitas {obj.nama} diperbarui.", {})
            messages.success(request, "Identitas satuan pendidikan berhasil diperbarui.")
            return redirect(tujuan)
    else:
        form = SatuanPendidikanForm(instance=obj)
    return render(
        request,
        "perencanaan/satuan_form.html",
        {"judul": f"Ubah Identitas — {obj.nama}", "form": form, "obj": obj, "kembali": kembali, "menu_aktif": "satuan"},
    )


@login_required
def satuan_detail(request, pk: int):
    obj = get_object_or_404(SatuanPendidikan, pk=pk)
    rapor_list = list(obj.rapor.order_by("-tahun", "-diunggah_pada"))
    dokumen_list = list(obj.dokumen.select_related("rapor").order_by("-dibuat_pada"))
    for d in dokumen_list:
        d.eval_terakhir = d.evaluasi.first()
    acuan_list = list(obj.acuan.order_by("-diunggah_pada"))
    rapor_terbaru = rapor_list[0] if rapor_list else None
    prioritas = daftar_prioritas(rapor_terbaru) if rapor_terbaru else []
    return render(
        request,
        "perencanaan/satuan_detail.html",
        {
            "judul": obj.nama,
            "obj": obj,
            "rapor_list": rapor_list,
            "dokumen_list": dokumen_list,
            "acuan_list": acuan_list,
            "rapor_terbaru": rapor_terbaru,
            "prioritas": prioritas,
            "menu_aktif": "satuan",
        },
    )


@login_required
@require_POST
def satuan_hapus(request, pk: int):
    if not _boleh_ubah(request):
        return redirect("perencanaan:satuan_detail", pk=pk)
    obj = get_object_or_404(SatuanPendidikan, pk=pk)
    if obj.dokumen.exists() or obj.rapor.exists():
        messages.error(request, "Satuan pendidikan yang memiliki rapor/dokumen tidak dapat dihapus. Hapus dokumen & rapor terkait terlebih dahulu.")
        return redirect("perencanaan:satuan_detail", pk=pk)
    nama = obj.nama
    for acuan in obj.acuan.all():
        acuan.satuan = None
        acuan.save(update_fields=["satuan"])
    obj.delete()
    catat_audit(request.user, "PBD_SATUAN_HAPUS", "SatuanPendidikan", str(pk), f"Satuan pendidikan {nama} dihapus.", {})
    messages.success(request, f"Satuan pendidikan {nama} dihapus.")
    return redirect("perencanaan:satuan_list")


@login_required
def satuan_impor(request, pk: int | None = None):
    obj = get_object_or_404(SatuanPendidikan, pk=pk) if pk else None
    if request.method == "POST":
        if not _boleh_ubah(request):
            return redirect("perencanaan:satuan_detail", pk=obj.pk) if obj else redirect("perencanaan:satuan_list")
        form = ImporIdentitasForm(request.POST)
        if form.is_valid():
            tahun = form.cleaned_data.get("tahun_penjab")
            try:
                satuan, diisi = impor_identitas_dari_bridge(
                    satuan=obj,
                    tahun=int(tahun) if tahun else None,
                    timpa=bool(form.cleaned_data.get("timpa")),
                )
            except ValueError as exc:
                messages.error(request, str(exc))
                return redirect(request.path)
            catat_audit(
                request.user, "PBD_SATUAN_IMPOR", "SatuanPendidikan", str(satuan.pk),
                f"Identitas {satuan.nama} diimpor dari profil ARKAS.", {"field_diisi": diisi},
            )
            if diisi:
                messages.success(request, f"Identitas berhasil diimpor dari ARKAS ({len(diisi)} field: {', '.join(diisi[:8])}{'…' if len(diisi) > 8 else ''}).")
            else:
                messages.info(request, "Tidak ada field yang diubah (semua sudah terisi atau profil ARKAS kosong).")
            return redirect("perencanaan:satuan_detail", pk=satuan.pk)
    else:
        form = ImporIdentitasForm()
    profil = data_profil_bridge()
    return render(
        request,
        "perencanaan/satuan_impor.html",
        {
            "judul": "Impor Identitas dari Profil ARKAS",
            "form": form,
            "obj": obj,
            "profil": profil,
            "menu_aktif": "satuan",
        },
    )


# ---------------------------------------------------------------------------
# Rapor Pendidikan
# ---------------------------------------------------------------------------
@login_required
def rapor_list(request):
    satuan_id = request.GET.get("satuan") or ""
    qs = RaporPendidikan.objects.select_related("satuan").order_by("-tahun", "-diunggah_pada")
    if satuan_id.isdigit():
        qs = qs.filter(satuan_id=int(satuan_id))
    daftar = list(qs)
    terbaru_per_satuan: dict[int, int] = {}
    for r in daftar:
        terbaru_per_satuan.setdefault(r.satuan_id, r.pk)
    for r in daftar:
        r.adalah_terbaru = terbaru_per_satuan.get(r.satuan_id) == r.pk
    return render(
        request,
        "perencanaan/rapor_list.html",
        {
            "judul": "Rapor Pendidikan",
            "daftar": daftar,
            "satuan_list": SatuanPendidikan.objects.order_by("nama"),
            "satuan_id": satuan_id,
            "menu_aktif": "rapor",
        },
    )


@login_required
def rapor_upload(request):
    inisial = {}
    if request.GET.get("satuan"):
        inisial["satuan"] = request.GET.get("satuan")
    if request.method == "POST":
        if not _boleh_ubah(request):
            return redirect("perencanaan:rapor_list")
        form = UploadRaporForm(request.POST, request.FILES)
        if form.is_valid():
            satuan = form.cleaned_data["satuan"]
            tahun = form.cleaned_data["tahun"]
            berkas = form.cleaned_data["file"]
            konten = berkas.read()
            try:
                rapor = impor_rapor(satuan, konten, berkas.name, tahun=tahun, user=request.user)
            except Exception as exc:  # noqa: BLE001
                log.warning("Gagal impor rapor: %s", exc)
                form.add_error("file", f"Gagal membaca berkas Rapor Pendidikan: {exc}")
            else:
                catat_audit(
                    request.user, "PBD_RAPOR_IMPOR", "RaporPendidikan", str(rapor.pk),
                    f"Rapor Pendidikan {satuan.nama} tahun {rapor.tahun} diimpor.",
                    {"jumlah_indikator": rapor.indikator.count(), "jumlah_rekomendasi": rapor.rekomendasi.count()},
                )
                messages.success(
                    request,
                    f"Rapor Pendidikan {satuan.nama} tahun {rapor.tahun} berhasil dibaca: "
                    f"{rapor.indikator.count()} indikator, {rapor.rekomendasi.filter(jenis='PRIORITAS').count()} rekomendasi prioritas.",
                )
                return redirect("perencanaan:rapor_detail", pk=rapor.pk)
    else:
        form = UploadRaporForm(initial=inisial)
    return render(
        request,
        "perencanaan/rapor_upload.html",
        {"judul": "Unggah Rapor Pendidikan", "form": form, "menu_aktif": "rapor"},
    )


@login_required
def rapor_detail(request, pk: int):
    rapor = get_object_or_404(RaporPendidikan.objects.select_related("satuan"), pk=pk)
    ringkasan = rapor.ringkasan or susun_ringkasan_rapor(rapor)
    utama = indikator_utama(rapor)
    prioritas = daftar_prioritas(rapor)
    sub_terendah = list(
        rapor.indikator.filter(level="SUB", skor__isnull=False).exclude(kategori_capaian="Tidak Tersedia").order_by("skor", "urutan")[:12]
    )
    dokumen_list = list(rapor.dokumen.order_by("-dibuat_pada"))
    adalah_pembanding = rapor.satuan.rapor.filter(tahun__gt=rapor.tahun).exists()
    return render(
        request,
        "perencanaan/rapor_detail.html",
        {
            "judul": f"Rapor Pendidikan {rapor.satuan.nama} {rapor.tahun}",
            "rapor": rapor,
            "ringkasan": ringkasan,
            "utama": utama,
            "prioritas": prioritas,
            "sub_terendah": sub_terendah,
            "dokumen_list": dokumen_list,
            "adalah_pembanding": adalah_pembanding,
            "menu_aktif": "rapor",
        },
    )


@login_required
@require_POST
def rapor_hapus(request, pk: int):
    rapor = get_object_or_404(RaporPendidikan, pk=pk)
    if not _boleh_ubah(request):
        return redirect("perencanaan:rapor_detail", pk=pk)
    if rapor.dokumen.exists():
        messages.error(request, "Rapor yang sudah dipakai dokumen perencanaan tidak dapat dihapus (traceability).")
        return redirect("perencanaan:rapor_detail", pk=pk)
    satuan_id = rapor.satuan_id
    judul = f"{rapor.satuan.nama} {rapor.tahun}"
    hapus_rapor(rapor)
    catat_audit(request.user, "PBD_RAPOR_HAPUS", "RaporPendidikan", str(pk), f"Rapor Pendidikan {judul} dihapus.", {})
    messages.success(request, f"Rapor Pendidikan {judul} dihapus.")
    return redirect("perencanaan:satuan_detail", pk=satuan_id)


@login_required
def rapor_unduh(request, pk: int):
    rapor = get_object_or_404(RaporPendidikan, pk=pk)
    if not rapor.path_file:
        raise Http404("Berkas arsip tidak tersedia.")
    return penyimpanan.unduh(rapor.path_file, rapor.nama_file or f"rapor_{rapor.tahun}.xlsx")


# ---------------------------------------------------------------------------
# Dokumen Perencanaan
# ---------------------------------------------------------------------------
@login_required
def dokumen_list(request):
    jenis = request.GET.get("jenis") or ""
    satuan_id = request.GET.get("satuan") or ""
    qs = DokumenPerencanaan.objects.select_related("satuan", "rapor").order_by("-diperbarui_pada")
    if jenis in ("RKT_RKAS", "RKJM"):
        qs = qs.filter(jenis=jenis)
    if satuan_id.isdigit():
        qs = qs.filter(satuan_id=int(satuan_id))
    daftar = list(qs)
    for d in daftar:
        d.eval_terakhir = d.evaluasi.first()
    return render(
        request,
        "perencanaan/dokumen_list.html",
        {
            "judul": "Dokumen RKT/RKAS & RKJM",
            "daftar": daftar,
            "jenis": jenis,
            "satuan_id": satuan_id,
            "satuan_list": SatuanPendidikan.objects.order_by("nama"),
            "menu_aktif": "dokumen",
        },
    )


@login_required
def dokumen_generate(request):
    inisial = {}
    if request.GET.get("satuan"):
        inisial["satuan"] = request.GET.get("satuan")
    if request.GET.get("jenis") in ("RKT_RKAS", "RKJM"):
        inisial["jenis"] = request.GET.get("jenis")
    rapor_preselect = request.GET.get("rapor")
    if rapor_preselect and rapor_preselect.isdigit():
        inisial["rapor"] = rapor_preselect
        rp = RaporPendidikan.objects.filter(pk=int(rapor_preselect)).first()
        if rp and not inisial.get("satuan"):
            inisial["satuan"] = rp.satuan_id
        if rp and "tahun_awal" not in inisial:
            inisial["tahun_awal"] = rp.tahun + 1

    if request.method == "POST":
        if not _boleh_ubah(request):
            return redirect("perencanaan:dokumen_list")
        form = GenerateForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            try:
                dok = generate_dokumen(
                    satuan=data["satuan"],
                    rapor=data["rapor"],
                    jenis=data["jenis"],
                    tahun_awal=data["tahun_awal"],
                    tahun_akhir=data["tahun_akhir"] or data["tahun_awal"],
                    user=request.user,
                    pakai_ai=bool(data.get("pakai_ai")),
                    catatan=data.get("catatan") or "",
                )
            except ValueError as exc:
                form.add_error(None, str(exc))
            else:
                ai_status = (dok.konteks or {}).get("ai_status", "")
                catat_audit(
                    request.user, "PBD_DOKUMEN_GENERATE", "DokumenPerencanaan", str(dok.pk),
                    f"{dok.judul} dihasilkan ({dok.get_mode_analisis_display()}).",
                    {"program": dok.program.count(), "anggaran": dok.anggaran.count(), "mode": dok.mode_analisis},
                )
                messages.success(
                    request,
                    f"{dok.judul} berhasil dihasilkan: {dok.program.count()} kegiatan program, "
                    f"{dok.anggaran.count()} baris anggaran, versi berkas {dok.versi}. {ai_status}",
                )
                return redirect("perencanaan:dokumen_detail", pk=dok.pk)
    else:
        form = GenerateForm(initial=inisial)

    rapor_map = {str(r.pk): r.satuan_id for r in RaporPendidikan.objects.only("pk", "satuan_id")}
    return render(
        request,
        "perencanaan/dokumen_generate.html",
        {
            "judul": "Generate RKT/RKAS atau RKJM",
            "form": form,
            "rapor_map_json": json.dumps(rapor_map),
            "ai_status": ai_service.status_ringkas(),
            "menu_aktif": "dokumen",
        },
    )


@login_required
def dokumen_detail(request, pk: int):
    dok = get_object_or_404(DokumenPerencanaan.objects.select_related("satuan", "rapor"), pk=pk)
    program_list = list(dok.program.all().order_by("urutan", "pk"))
    anggaran_list = list(dok.anggaran.select_related("program").order_by("tahun_ke", "urutan", "pk"))
    tahun_map = {i + 1: th for i, th in enumerate(range(dok.tahun_awal, dok.tahun_akhir + 1))}
    for a in anggaran_list:
        a.tahun_label = tahun_map.get(a.tahun_ke, str(dok.tahun_awal))
    for p in program_list:
        p.tahun_label = ", ".join(str(tahun_map.get(int(t), t)) for t in (p.tahun_targets or [p.tahun_ke]))
    evaluasi_list = list(dok.evaluasi.select_related("oleh").order_by("-tanggal"))
    evaluasi = evaluasi_list[0] if evaluasi_list else None
    konteks = dok.konteks or {}
    return render(
        request,
        "perencanaan/dokumen_detail.html",
        {
            "judul": dok.judul,
            "dok": dok,
            "program_list": program_list,
            "anggaran_list": anggaran_list,
            "keu": ringkas_keuangan(dok),
            "evaluasi": evaluasi,
            "evaluasi_list": evaluasi_list,
            "berkas_versi": _pisah_berkas_per_versi(dok),
            "tahun_labels": list(range(dok.tahun_awal, dok.tahun_akhir + 1)),
            "prioritas": konteks.get("prioritas") or [],
            "targets": konteks.get("targets") or [],
            "ai_status": konteks.get("ai_status", ""),
            "menu_aktif": "dokumen",
        },
    )


@login_required
def dokumen_pratinjau(request, pk: int):
    """Halaman khusus pratinjau PDF RKT/RKAS atau RKJM sebelum unduh Word."""
    dok = get_object_or_404(DokumenPerencanaan.objects.select_related("satuan", "rapor"), pk=pk)
    versi = request.GET.get("versi")
    versi = int(versi) if versi and str(versi).isdigit() else None

    docx_files = list(dok.berkas.filter(jenis__in=JENIS_DOCX).order_by("-versi", "-dibuat_pada", "-pk"))
    versi_map: "OrderedDict[int, FileDokumen]" = OrderedDict()
    for f in docx_files:
        versi_map.setdefault(f.versi, f)
    daftar_versi = [
        {"versi": v, "berkas": f, "terbaru": idx == 0}
        for idx, (v, f) in enumerate(versi_map.items())
    ]

    docx = berkas_docx_terpilih(dok, versi)
    pdf_error = ""
    pdf_siap = False
    try:
        docx, _path_pdf, _dibuat_baru = siapkan_pratinjau(dok, versi)
        pdf_siap = True
    except PratinjauError as exc:
        pdf_error = str(exc)
    except Exception as exc:  # noqa: BLE001
        log.exception("Gagal menyiapkan pratinjau PDF dokumen %s: %s", dok.pk, exc)
        pdf_error = f"Pratinjau PDF gagal disiapkan: {exc}"

    data_berubah = False
    if docx is not None:
        satuan = dok.satuan
        if satuan.diperbarui_pada and satuan.diperbarui_pada > docx.dibuat_pada:
            data_berubah = True
        ringkasan = dok.ringkasan or {}
        if "jumlah_program" in ringkasan and ringkasan.get("jumlah_program") != dok.program.count():
            data_berubah = True
        if "jumlah_baris_anggaran" in ringkasan and ringkasan.get("jumlah_baris_anggaran") != dok.anggaran.count():
            data_berubah = True
        if "total_estimasi" in ringkasan and str(ringkasan.get("total_estimasi")) != str(dok.total_estimasi):
            data_berubah = True

    return render(
        request,
        "perencanaan/pratinjau.html",
        {
            "judul": f"Pratinjau PDF — {dok.judul}",
            "dok": dok,
            "docx": docx,
            "daftar_versi": daftar_versi,
            "versi_terpilih": docx.versi if docx else versi,
            "pdf_error": pdf_error,
            "pdf_siap": pdf_siap,
            "data_berubah": data_berubah,
            "jumlah_misi": len(dok.satuan.daftar_baris(dok.satuan.misi)),
            "jumlah_indikator_visi": len(dok.satuan.daftar_baris(dok.satuan.indikator_visi)),
            "jumlah_tujuan": len(dok.satuan.daftar_baris(dok.satuan.tujuan)),
            "menu_aktif": "dokumen",
        },
    )


@login_required
def dokumen_pratinjau_pdf(request, pk: int):
    """Sajikan berkas PDF pratinjau secara inline (dibuat/di-cache otomatis)."""
    dok = get_object_or_404(DokumenPerencanaan, pk=pk)
    versi = request.GET.get("versi")
    versi = int(versi) if versi and str(versi).isdigit() else None
    try:
        docx, path_pdf, _ = siapkan_pratinjau(dok, versi)
    except PratinjauError as exc:
        return HttpResponse(str(exc), status=503, content_type="text/plain; charset=utf-8")
    except Exception as exc:  # noqa: BLE001
        log.exception("Gagal menyajikan pratinjau PDF dokumen %s: %s", dok.pk, exc)
        return HttpResponse(
            "Pratinjau PDF gagal disiapkan. Periksa konfigurasi Microsoft Word/LibreOffice di server.",
            status=500,
            content_type="text/plain; charset=utf-8",
        )
    nama_pdf = (docx.nama_file.rsplit(".", 1)[0] if docx.nama_file else f"Pratinjau_{dok.pk}") + ".pdf"
    resp = FileResponse(
        path_pdf.open("rb"),
        as_attachment=False,
        filename=nama_pdf,
        content_type="application/pdf",
    )
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Cache-Control"] = "private, max-age=300"
    return resp


@login_required
@require_POST
def dokumen_pratinjau_visi_misi(request, pk: int):
    """Simpan koreksi visi/misi/tujuan dari halaman pratinjau tanpa keluar halaman."""
    dok = get_object_or_404(DokumenPerencanaan.objects.select_related("satuan"), pk=pk)
    if not _boleh_ubah(request):
        return redirect("perencanaan:dokumen_pratinjau", pk=dok.pk)
    satuan = dok.satuan
    nama_field = ("visi", "indikator_visi", "misi", "tujuan")
    berubah = []
    for nama in nama_field:
        if nama in request.POST:
            nilai = (request.POST.get(nama) or "").strip()
            if getattr(satuan, nama) != nilai:
                setattr(satuan, nama, nilai)
                berubah.append(nama)
    if berubah:
        satuan.save(update_fields=[*berubah, "diperbarui_pada"])
        catat_audit(
            request.user, "PBD_SATUAN_VISI_MISI", "SatuanPendidikan", str(satuan.pk),
            f"Visi/misi/tujuan {satuan.nama} diperbarui dari halaman pratinjau {dok.judul}.",
            {"field": berubah},
        )
        messages.success(
            request,
            "Visi, misi, dan tujuan tersimpan di sistem. Klik \"Buat Ulang Berkas\" agar perubahan tampil di PDF pratinjau dan Word.",
        )
    else:
        messages.info(request, "Tidak ada perubahan pada visi, misi, dan tujuan.")
    return redirect("perencanaan:dokumen_pratinjau", pk=dok.pk)


@login_required
@require_POST
def dokumen_regenerasi(request, pk: int):
    dok = get_object_or_404(DokumenPerencanaan, pk=pk)
    if not _boleh_ubah(request):
        return redirect("perencanaan:dokumen_detail", pk=pk)
    regenerasi_dokumen(dok)
    catat_audit(
        request.user, "PBD_DOKUMEN_REGENERASI", "DokumenPerencanaan", str(dok.pk),
        f"Berkas {dok.judul} dibuat ulang (versi {dok.versi}).", {"versi": dok.versi},
    )
    messages.success(request, f"Berkas berhasil dibuat ulang sebagai versi {dok.versi}. Versi lama tetap tersimpan.")
    tujuan = _kembali_aman(request) or reverse("perencanaan:dokumen_detail", args=[dok.pk])
    return redirect(tujuan)


@login_required
@require_POST
def dokumen_status(request, pk: int):
    dok = get_object_or_404(DokumenPerencanaan, pk=pk)
    if not _boleh_ubah(request):
        return redirect("perencanaan:dokumen_detail", pk=pk)
    status_baru = request.POST.get("status")
    pilihan = {k for k, _ in DokumenPerencanaan.STATUS}
    if status_baru not in pilihan:
        messages.error(request, "Status dokumen tidak dikenal.")
    else:
        dok.status = status_baru
        dok.save(update_fields=["status", "diperbarui_pada"])
        catat_audit(request.user, "PBD_DOKUMEN_STATUS", "DokumenPerencanaan", str(dok.pk), f"Status dokumen menjadi {dok.get_status_display()}.", {})
        messages.success(request, f"Status dokumen diubah menjadi {dok.get_status_display()}.")
    return redirect("perencanaan:dokumen_detail", pk=dok.pk)


@login_required
@require_POST
def dokumen_hapus(request, pk: int):
    dok = get_object_or_404(DokumenPerencanaan, pk=pk)
    if not _boleh_ubah(request):
        return redirect("perencanaan:dokumen_detail", pk=pk)
    judul = dok.judul
    for f in dok.berkas.all():
        penyimpanan.hapus(f.path_file)
    hapus_pratinjau_dokumen(dok.pk)
    dok.delete()
    catat_audit(request.user, "PBD_DOKUMEN_HAPUS", "DokumenPerencanaan", str(pk), f"{judul} dihapus beserta berkasnya.", {})
    messages.success(request, f"{judul} dihapus.")
    return redirect("perencanaan:dokumen_list")


# ---------------------------------------------------------------------------
# Edit Program & Anggaran
# ---------------------------------------------------------------------------
@login_required
def program_tambah(request, dok_pk: int):
    dok = get_object_or_404(DokumenPerencanaan, pk=dok_pk)
    if request.method == "POST":
        if not _boleh_ubah(request):
            return redirect("perencanaan:dokumen_detail", pk=dok.pk)
        form = ItemProgramForm(request.POST)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.dokumen = dok
            urutan = dok.program.order_by("-urutan").values_list("urutan", flat=True).first() or 0
            obj.urutan = urutan + 1
            if not obj.tahun_targets:
                obj.tahun_targets = [obj.tahun_ke or 1]
            obj.save()
            hitung_ulang_total(dok)
            catat_audit(request.user, "PBD_PROGRAM_TAMBAH", "ItemProgram", str(obj.pk), f"Kegiatan program ditambahkan ke {dok.judul}.", {})
            messages.success(request, "Kegiatan program berhasil ditambahkan. Buat ulang berkas agar tercantum di dokumen.")
            return redirect(reverse("perencanaan:dokumen_detail", args=[dok.pk]) + f"#program-{obj.pk}")
    else:
        prioritas_terakhir = dok.program.order_by("-prioritas").values_list("prioritas", flat=True).first() or 1
        form = ItemProgramForm(
            initial={
                "tahun_ke": 1,
                "prioritas": prioritas_terakhir,
                "sumber_pembiayaan": "BELUM_DITENTUKAN",
                "perlu_biaya": True,
                "label_sumber_dana": "Sesuaikan manual (BOS/Non-BOS)",
                "status_penanda": "OTOMATIS",
                "bulan_csv": "7, 8",
                "tahun_targets_csv": "1",
            }
        )
    return render(
        request,
        "perencanaan/program_form.html",
        {"judul": "Tambah Kegiatan Program", "form": form, "dok": dok, "obj": None, "menu_aktif": "dokumen"},
    )


@login_required
def program_ubah(request, pk: int):
    obj = get_object_or_404(ItemProgram.objects.select_related("dokumen"), pk=pk)
    dok = obj.dokumen
    if request.method == "POST":
        if not _boleh_ubah(request):
            return redirect("perencanaan:dokumen_detail", pk=dok.pk)
        form = ItemProgramForm(request.POST, instance=obj)
        if form.is_valid():
            obj = form.save()
            catat_audit(request.user, "PBD_PROGRAM_UBAH", "ItemProgram", str(obj.pk), f"Kegiatan program diubah pada {dok.judul}.", {})
            messages.success(request, "Kegiatan program diperbarui. Buat ulang berkas agar perubahan tercantum di dokumen.")
            return redirect(reverse("perencanaan:dokumen_detail", args=[dok.pk]) + f"#program-{obj.pk}")
    else:
        form = ItemProgramForm(instance=obj)
    return render(
        request,
        "perencanaan/program_form.html",
        {"judul": "Ubah Kegiatan Program", "form": form, "dok": dok, "obj": obj, "menu_aktif": "dokumen"},
    )


@login_required
@require_POST
def program_hapus(request, pk: int):
    obj = get_object_or_404(ItemProgram.objects.select_related("dokumen"), pk=pk)
    dok = obj.dokumen
    if not _boleh_ubah(request):
        return redirect("perencanaan:dokumen_detail", pk=dok.pk)
    judul = obj.kegiatan or obj.benahi
    obj.delete()
    hitung_ulang_total(dok)
    catat_audit(request.user, "PBD_PROGRAM_HAPUS", "ItemProgram", str(pk), f"Kegiatan program '{judul}' dihapus dari {dok.judul}.", {})
    messages.success(request, "Kegiatan program dihapus. Baris anggaran terkait tetap tersimpan tanpa tautan program.")
    return redirect("perencanaan:dokumen_detail", pk=dok.pk)


@login_required
def anggaran_tambah(request, dok_pk: int):
    dok = get_object_or_404(DokumenPerencanaan, pk=dok_pk)
    if request.method == "POST":
        if not _boleh_ubah(request):
            return redirect("perencanaan:dokumen_detail", pk=dok.pk)
        form = ItemAnggaranForm(request.POST)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.dokumen = dok
            urutan = dok.anggaran.order_by("-urutan").values_list("urutan", flat=True).first() or 0
            obj.urutan = urutan + 1
            obj.save()
            hitung_ulang_total(dok)
            catat_audit(request.user, "PBD_ANGGARAN_TAMBAH", "ItemAnggaran", str(obj.pk), f"Baris anggaran ditambahkan ke {dok.judul}.", {"total": str(obj.total)})
            messages.success(request, "Baris anggaran berhasil ditambahkan. Buat ulang berkas agar tercantum di dokumen.")
            return redirect(reverse("perencanaan:dokumen_detail", args=[dok.pk]) + f"#anggaran-{obj.pk}")
        # Batasi queryset program ke dokumen ini
        form.fields["program"].queryset = ItemProgram.objects.filter(dokumen=dok).order_by("urutan")
    else:
        form = ItemAnggaranForm(
            initial={
                "tahun_ke": 1,
                "prioritas": 1,
                "bulan": 7,
                "jumlah": 1,
                "satuan": "paket",
                "harga_satuan": 0,
                "sumber_pembiayaan": "BELUM_DITENTUKAN",
                "label_sumber_dana": "Sesuaikan manual (BOS/Non-BOS)",
                "status_penanda": "OTOMATIS",
                "perlu_validasi": True,
            }
        )
        form.fields["program"].queryset = ItemProgram.objects.filter(dokumen=dok).order_by("urutan")
    return render(
        request,
        "perencanaan/anggaran_form.html",
        {"judul": "Tambah Baris Anggaran", "form": form, "dok": dok, "obj": None, "menu_aktif": "dokumen"},
    )


@login_required
def anggaran_ubah(request, pk: int):
    obj = get_object_or_404(ItemAnggaran.objects.select_related("dokumen"), pk=pk)
    dok = obj.dokumen
    if request.method == "POST":
        if not _boleh_ubah(request):
            return redirect("perencanaan:dokumen_detail", pk=dok.pk)
        form = ItemAnggaranForm(request.POST, instance=obj)
        if form.is_valid():
            obj = form.save()
            hitung_ulang_total(dok)
            catat_audit(
                request.user, "PBD_ANGGARAN_UBAH", "ItemAnggaran", str(obj.pk),
                f"Baris anggaran diubah pada {dok.judul} ({obj.get_sumber_pembiayaan_display()}).",
                {"sumber_pembiayaan": obj.sumber_pembiayaan, "status_penanda": obj.status_penanda, "total": str(obj.total)},
            )
            messages.success(
                request,
                f"Baris anggaran diperbarui (penanda: {obj.get_sumber_pembiayaan_display()}, status: {obj.get_status_penanda_display()}). "
                "Buat ulang berkas agar perubahan tercantum di dokumen.",
            )
            return redirect(reverse("perencanaan:dokumen_detail", args=[dok.pk]) + f"#anggaran-{obj.pk}")
    else:
        form = ItemAnggaranForm(instance=obj)
    return render(
        request,
        "perencanaan/anggaran_form.html",
        {"judul": "Ubah Baris Anggaran", "form": form, "dok": dok, "obj": obj, "menu_aktif": "dokumen"},
    )


@login_required
@require_POST
def anggaran_hapus(request, pk: int):
    obj = get_object_or_404(ItemAnggaran.objects.select_related("dokumen"), pk=pk)
    dok = obj.dokumen
    if not _boleh_ubah(request):
        return redirect("perencanaan:dokumen_detail", pk=dok.pk)
    obj.delete()
    hitung_ulang_total(dok)
    catat_audit(request.user, "PBD_ANGGARAN_HAPUS", "ItemAnggaran", str(pk), f"Baris anggaran dihapus dari {dok.judul}.", {})
    messages.success(request, "Baris anggaran dihapus.")
    return redirect("perencanaan:dokumen_detail", pk=dok.pk)


# ---------------------------------------------------------------------------
# Evaluasi
# ---------------------------------------------------------------------------
@login_required
@require_POST
def evaluasi_otomatis(request, pk: int):
    dok = get_object_or_404(DokumenPerencanaan, pk=pk)
    if not _boleh_ubah(request):
        return redirect("perencanaan:dokumen_detail", pk=pk)
    ev = buat_evaluasi_otomatis(dok, versi=dok.versi or 1)
    catat_audit(request.user, "PBD_EVALUASI_OTOMATIS", "DokumenPerencanaan", str(dok.pk), f"Evaluasi otomatis dijalankan (skor {ev.skor}).", {"skor": ev.skor, "status": ev.status})
    messages.success(request, f"Evaluasi otomatis selesai: skor {ev.skor}/100 ({ev.get_status_display()}).")
    return redirect("perencanaan:dokumen_detail", pk=dok.pk)


@login_required
def evaluasi_manual(request, pk: int):
    dok = get_object_or_404(DokumenPerencanaan, pk=pk)
    hitung = nilai_dokumen(dok)
    if request.method == "POST":
        if not _boleh_ubah(request):
            return redirect("perencanaan:dokumen_detail", pk=dok.pk)
        form = EvaluasiManualForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            skor = data.get("skor")
            if skor is None:
                skor = hitung["skor"]
            ev = EvaluasiDokumen.objects.create(
                dokumen=dok,
                versi=dok.versi or 1,
                sumber="MANUAL",
                status=data["status"],
                skor=skor,
                ringkasan=hitung,
                catatan=data.get("catatan") or "",
                oleh=request.user if request.user.is_authenticated else None,
            )
            if data["status"] == "DISETUJUI":
                dok.status = "DISETUJUI"
            elif data["status"] == "PERLU_REVISI":
                dok.status = "PERLU_REVISI"
            dok.save(update_fields=["status", "diperbarui_pada"])
            catat_audit(
                request.user, "PBD_EVALUASI_MANUAL", "DokumenPerencanaan", str(dok.pk),
                f"Evaluasi manual: {ev.get_status_display()} (skor {ev.skor}).", {"status": ev.status, "skor": ev.skor},
            )
            messages.success(request, f"Evaluasi manual disimpan: {ev.get_status_display()} (skor {ev.skor}/100).")
            return redirect("perencanaan:dokumen_detail", pk=dok.pk)
    else:
        form = EvaluasiManualForm(initial={"skor": hitung["skor"], "status": "LAYAK" if hitung["skor"] >= 80 else "PERLU_REVISI"})
    return render(
        request,
        "perencanaan/evaluasi_form.html",
        {
            "judul": f"Evaluasi Manual — {dok.judul}",
            "form": form,
            "dok": dok,
            "hitung": hitung,
            "menu_aktif": "dokumen",
        },
    )


@login_required
def berkas_unduh(request, pk: int):
    berkas = get_object_or_404(FileDokumen, pk=pk)
    if not berkas.path_file:
        raise Http404("Berkas tidak tersedia.")
    return penyimpanan.unduh(berkas.path_file, berkas.nama_file)


# ---------------------------------------------------------------------------
# Dokumen Acuan & Relevansi
# ---------------------------------------------------------------------------
def _jalankan_relevansi(acuan: DokumenAcuan, rapor: RaporPendidikan | None) -> dict | None:
    if rapor is None:
        return None
    parsed = acuan.parsed or {}
    hasil = analisis_relevansi(parsed, rapor)
    acuan.hasil_relevansi = hasil
    if not acuan.satuan_id:
        acuan.satuan = rapor.satuan
    acuan.dianalisis_pada = timezone.now()
    acuan.save(update_fields=["hasil_relevansi", "satuan", "dianalisis_pada"])
    return hasil


@login_required
def acuan_list(request):
    daftar = list(DokumenAcuan.objects.select_related("satuan").order_by("-diunggah_pada"))
    for a in daftar:
        a.skor = (a.hasil_relevansi or {}).get("skor_relevansi")
        a.putusan = (a.hasil_relevansi or {}).get("putusan", "")
    return render(
        request,
        "perencanaan/acuan_list.html",
        {"judul": "Analisis Relevansi Dokumen Acuan", "daftar": daftar, "menu_aktif": "acuan"},
    )


@login_required
def acuan_upload(request):
    if request.method == "POST":
        if not _boleh_ubah(request):
            return redirect("perencanaan:acuan_list")
        form = UploadAcuanForm(request.POST, request.FILES)
        if form.is_valid():
            berkas = form.cleaned_data["file"]
            konten = berkas.read()
            try:
                parsed = parse_dokumen_acuan(konten)
            except Exception as exc:  # noqa: BLE001
                log.warning("Gagal parse dokumen acuan: %s", exc)
                form.add_error("file", f"Gagal membaca dokumen acuan: {exc}")
            else:
                rel, hash_file, _uk = penyimpanan.simpan_bytes("acuan", berkas.name, konten)
                jenis = form.cleaned_data.get("jenis") or "RKT_RKAS"
                if parsed.get("jenis") in ("RKJM", "RKT_RKAS"):
                    jenis = parsed["jenis"]
                rapor = form.cleaned_data.get("rapor")
                satuan = form.cleaned_data.get("satuan")
                if rapor and not satuan:
                    satuan = rapor.satuan
                if not rapor and satuan:
                    rapor = satuan.rapor.order_by("-tahun", "-diunggah_pada").first()
                acuan = DokumenAcuan.objects.create(
                    satuan=satuan,
                    jenis=jenis,
                    judul=(parsed.get("judul") or berkas.name)[:255],
                    tahun_awal=parsed.get("tahun_awal"),
                    tahun_akhir=parsed.get("tahun_akhir"),
                    nama_file=berkas.name[:255],
                    path_file=rel,
                    hash_file=hash_file,
                    parsed=parsed,
                    diunggah_oleh=request.user if request.user.is_authenticated else None,
                )
                hasil = _jalankan_relevansi(acuan, rapor)
                catat_audit(
                    request.user, "PBD_ACUAN_IMPOR", "DokumenAcuan", str(acuan.pk),
                    f"Dokumen acuan '{acuan.judul}' diunggah & dianalisis.",
                    {"jenis": jenis, "program": parsed.get("jumlah_program"), "skor_relevansi": (hasil or {}).get("skor_relevansi")},
                )
                if hasil:
                    messages.success(
                        request,
                        f"Dokumen acuan dibaca ({parsed.get('jumlah_program', 0)} program) dan dianalisis: "
                        f"skor relevansi {hasil['skor_relevansi']}/100 — {hasil['putusan']}.",
                    )
                else:
                    messages.warning(
                        request,
                        f"Dokumen acuan dibaca ({parsed.get('jumlah_program', 0)} program), tetapi belum ada Rapor Pendidikan "
                        "pembanding. Pilih rapor pada halaman detail untuk menjalankan analisis relevansi.",
                    )
                return redirect("perencanaan:acuan_detail", pk=acuan.pk)
    else:
        inisial = {}
        if request.GET.get("satuan"):
            inisial["satuan"] = request.GET.get("satuan")
        if request.GET.get("rapor"):
            inisial["rapor"] = request.GET.get("rapor")
        form = UploadAcuanForm(initial=inisial)
    return render(
        request,
        "perencanaan/acuan_upload.html",
        {"judul": "Unggah Dokumen Acuan", "form": form, "menu_aktif": "acuan"},
    )


@login_required
def acuan_detail(request, pk: int):
    acuan = get_object_or_404(DokumenAcuan.objects.select_related("satuan"), pk=pk)
    rapor_tersedia = RaporPendidikan.objects.select_related("satuan").order_by("-tahun", "satuan__nama")
    hasil = acuan.hasil_relevansi or {}
    program = (acuan.parsed or {}).get("program") or []
    rapor_terpilih_id = None
    if acuan.satuan_id:
        rp = acuan.satuan.rapor.order_by("-tahun").first()
        rapor_terpilih_id = rp.pk if rp else None
    if request.method == "POST":
        if not _boleh_ubah(request):
            return redirect("perencanaan:acuan_detail", pk=acuan.pk)
        rapor_id = request.POST.get("rapor") or ""
        rapor = RaporPendidikan.objects.filter(pk=int(rapor_id)).first() if rapor_id.isdigit() else None
        if rapor is None and acuan.satuan_id:
            rapor = acuan.satuan.rapor.order_by("-tahun", "-diunggah_pada").first()
        if rapor is None:
            messages.error(request, "Pilih Rapor Pendidikan pembanding terlebih dahulu.")
        else:
            _jalankan_relevansi(acuan, rapor)
            catat_audit(request.user, "PBD_ACUAN_ANALISIS", "DokumenAcuan", str(acuan.pk), f"Analisis relevansi dijalankan ulang dengan Rapor {rapor.tahun}.", {})
            messages.success(request, f"Analisis relevansi diperbarui terhadap Rapor Pendidikan {rapor.tahun} ({rapor.satuan.nama}).")
            return redirect("perencanaan:acuan_detail", pk=acuan.pk)
    return render(
        request,
        "perencanaan/acuan_detail.html",
        {
            "judul": f"Relevansi — {acuan.judul}",
            "acuan": acuan,
            "hasil": hasil,
            "program": program,
            "rapor_tersedia": rapor_tersedia,
            "rapor_terpilih_id": rapor_terpilih_id,
            "menu_aktif": "acuan",
        },
    )


@login_required
@require_POST
def acuan_hapus(request, pk: int):
    acuan = get_object_or_404(DokumenAcuan, pk=pk)
    if not _boleh_ubah(request):
        return redirect("perencanaan:acuan_detail", pk=pk)
    judul = acuan.judul or acuan.nama_file
    if acuan.path_file:
        penyimpanan.hapus(acuan.path_file)
    acuan.delete()
    catat_audit(request.user, "PBD_ACUAN_HAPUS", "DokumenAcuan", str(pk), f"Dokumen acuan '{judul}' dihapus.", {})
    messages.success(request, f"Dokumen acuan '{judul}' dihapus.")
    return redirect("perencanaan:acuan_list")


# ---------------------------------------------------------------------------
# Konfigurasi AI
# ---------------------------------------------------------------------------
@login_required
def konfigurasi_ai(request):
    konf = KonfigurasiAI.ambil()
    if request.method == "POST":
        if not _boleh_ubah(request):
            return redirect("perencanaan:konfigurasi_ai")
        form = KonfigurasiAIForm(request.POST, instance=konf)
        aksi = request.POST.get("aksi") or "simpan"
        if form.is_valid():
            obj = form.save()
            catat_audit(
                request.user, "PBD_AI_KONFIGURASI", "KonfigurasiAI", str(obj.pk),
                f"Konfigurasi AI diperbarui (aktif={obj.aktif}, model={obj.model}).",
                {"aktif": obj.aktif, "base_url": obj.base_url, "model": obj.model, "api_key_diubah": bool((request.POST.get("api_key") or "").strip())},
            )
            if aksi == "uji":
                berhasil, pesan = ai_service.uji_koneksi()
                if berhasil and not obj.aktif:
                    messages.warning(request, pesan)
                else:
                    (messages.success if berhasil else messages.error)(request, pesan)
            elif obj.api_key and not obj.aktif:
                messages.warning(
                    request,
                    "Konfigurasi AI disimpan dan API key tersimpan (ditampilkan tersamar), tetapi AI masih nonaktif. "
                    "Centang \"Aktifkan pengayaan narasi dengan AI\" lalu simpan agar dapat digunakan saat generate.",
                )
            else:
                messages.success(request, "Konfigurasi AI disimpan. API key tidak pernah ditampilkan penuh.")
            return redirect("perencanaan:konfigurasi_ai")
    else:
        form = KonfigurasiAIForm(instance=konf)
    return render(
        request,
        "perencanaan/ai_form.html",
        {
            "judul": "Konfigurasi AI (Opsional)",
            "form": form,
            "status": ai_service.status_ringkas(),
            "menu_aktif": "ai",
        },
    )
