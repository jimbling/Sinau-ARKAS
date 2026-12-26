"""Perbandingan tren antar tahun Rapor Pendidikan untuk tiap satuan pendidikan.

Rapor tahun sebelumnya cukup diunggah dan tersimpan; tidak dipakai otomatis
sebagai dasar PBD, tetapi dipakai untuk mengetahui indikator yang naik, turun,
tetap/stagnan, atau tidak sebanding karena instrumen berubah.
"""
from __future__ import annotations

from collections import OrderedDict

from ..models import RaporPendidikan
from .analisis import fmt_angka

STATUS_TREN = {
    "NAIK": {"label": "Naik", "class": "pbd-up", "badge": "badge-ok"},
    "TURUN": {"label": "Turun", "class": "pbd-down", "badge": "badge-danger"},
    "TETAP": {"label": "Tetap / stagnan", "class": "pbd-flat", "badge": "badge-muted"},
    "INSTRUMEN_BERBEDA": {"label": "Instrumen berbeda", "class": "pbd-flat", "badge": "badge-warn"},
    "TIDAK_LENGKAP": {"label": "Data tidak lengkap", "class": "pbd-flat", "badge": "badge-muted"},
    "BARU": {"label": "Indikator baru", "class": "pbd-flat", "badge": "badge-info"},
}


def _skor(i) -> float | None:
    if i is None or i.skor is None:
        return None
    try:
        return float(i.skor)
    except (TypeError, ValueError):
        return None


def _instrumen_berbeda(i) -> bool:
    teks = (getattr(i, "perubahan_text", "") or "").lower()
    return "instrumen" in teks and "berbeda" in teks


def _delta_teks(delta: float | None) -> str:
    if delta is None:
        return "-"
    if abs(delta) < 0.005:
        return "0"
    tanda = "+" if delta > 0 else "−"
    return f"{tanda}{fmt_angka(abs(delta))}"


def bandingkan_rapor(rapor_baru: RaporPendidikan, rapor_lama: RaporPendidikan) -> dict:
    """Bandingkan indikator Rapor baru terhadap Rapor tahun sebelumnya.

    Hanya indikator ber-kode yang dibandingkan (level UTAMA/SUB, tanpa baris
    rerata ``*.skor`` dan tanpa PROPORSI yang tidak memiliki kode). Indikator
    dengan instrumen penilaian berbeda ditandai terpisah agar tidak dibaca
    sebagai kenaikan/penurunan yang dapat diperbandingkan.
    """
    indikator_baru = list(rapor_baru.indikator.all())
    indikator_lama = list(rapor_lama.indikator.all())

    peta_lama = {}
    for i in indikator_lama:
        if i.kode and not i.kode.endswith(".skor"):
            peta_lama.setdefault(i.kode, i)

    item_semua: list[dict] = []
    for i in indikator_baru:
        if not i.kode or i.kode.endswith(".skor"):
            continue
        if i.level not in ("UTAMA", "SUB"):
            continue
        lama = peta_lama.get(i.kode)
        skor_baru = _skor(i)
        skor_lama = _skor(lama) if lama else None

        if lama is None:
            status = "BARU"
        elif skor_baru is None or skor_lama is None:
            status = "TIDAK_LENGKAP"
        elif _instrumen_berbeda(i):
            status = "INSTRUMEN_BERBEDA"
        else:
            delta_hitung = skor_baru - skor_lama
            if abs(delta_hitung) < 0.005:
                status = "TETAP"
            elif delta_hitung > 0:
                status = "NAIK"
            else:
                status = "TURUN"

        if status in ("NAIK", "TURUN", "TETAP"):
            delta = skor_baru - skor_lama
        else:
            delta = None

        meta = STATUS_TREN[status]
        item_semua.append(
            {
                "kode": i.kode,
                "nama": i.nama,
                "level": i.level,
                "urutan": i.urutan,
                "skor_baru": skor_baru,
                "skor_lama": skor_lama,
                "skor_baru_text": i.skor_text or (fmt_angka(skor_baru) if skor_baru is not None else "-"),
                "skor_lama_text": (
                    (lama.skor_text or fmt_angka(skor_lama))
                    if lama is not None and skor_lama is not None
                    else "-"
                ),
                "delta": delta,
                "delta_text": _delta_teks(delta),
                "status": status,
                "status_label": meta["label"],
                "status_class": meta["class"],
                "status_badge": meta["badge"],
                "capaian": i.capaian,
                "kategori_capaian": i.kategori_capaian,
                "perubahan_rapor_text": i.perubahan_text,
            }
        )

    ringkasan = {kode: 0 for kode in STATUS_TREN}
    for item in item_semua:
        ringkasan[item["status"]] = ringkasan.get(item["status"], 0) + 1
    ringkasan["TOTAL"] = len(item_semua)

    utama = [item for item in item_semua if item["level"] == "UTAMA"]
    rincian = [item for item in item_semua if item["level"] != "UTAMA"]
    # Rincian subindikator diurutkan dari perubahan terbesar (naik/turun).
    rincian.sort(
        key=lambda x: (
            x["delta"] is None,
            -abs(x["delta"]) if x["delta"] is not None else 0,
            x["urutan"],
        )
    )

    return {
        "rapor_baru": rapor_baru,
        "rapor_lama": rapor_lama,
        "tahun_baru": rapor_baru.tahun,
        "tahun_lama": rapor_lama.tahun,
        "ringkasan": ringkasan,
        "utama": utama,
        "rincian": rincian,
        "semua": item_semua,
    }


def tren_per_satuan() -> list[dict]:
    """Susun tren Rapor terbaru vs Rapor tahun sebelumnya untuk setiap satuan.

    Rapor terbaru tiap satuan menjadi acuan; rapor pembanding dipilih dari tahun
    terbesar yang lebih lama dari rapor terbaru. Penggunaannya hanya untuk tren,
    bukan pengganti analisis PBD pada rapor terbaru.
    """
    daftar_rapor = list(
        RaporPendidikan.objects.select_related("satuan")
        .prefetch_related("indikator")
        .order_by("satuan_id", "-tahun", "-diunggah_pada", "-pk")
    )
    per_satuan: "OrderedDict[int, list[RaporPendidikan]]" = OrderedDict()
    for rapor in daftar_rapor:
        per_satuan.setdefault(rapor.satuan_id, []).append(rapor)

    hasil: list[dict] = []
    for daftar in per_satuan.values():
        terbaru = daftar[0]
        pembanding = next((r for r in daftar[1:] if r.tahun < terbaru.tahun), None)
        perbandingan = bandingkan_rapor(terbaru, pembanding) if pembanding else None
        hasil.append(
            {
                "satuan": terbaru.satuan,
                "rapor_baru": terbaru,
                "rapor_lama": pembanding,
                "ada_pembanding": pembanding is not None,
                "hasil": perbandingan,
                "tahun_baru": terbaru.tahun,
                "tahun_lama": pembanding.tahun if pembanding else None,
            }
        )
    hasil.sort(key=lambda x: (-x["tahun_baru"], x["satuan"].nama))
    return hasil
