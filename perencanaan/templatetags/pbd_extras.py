"""Filter template khusus modul perencanaan."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()


def _to_float(nilai):
    if nilai is None or nilai == "":
        return None
    try:
        return float(nilai)
    except (TypeError, ValueError, InvalidOperation):
        return None


@register.filter
def rupiah(nilai) -> str:
    angka = _to_float(nilai)
    if angka is None:
        return "Rp 0"
    bulat = int(round(angka))
    return "Rp " + f"{bulat:,}".replace(",", ".")


@register.filter
def angka(nilai, desimal: int = 2) -> str:
    f = _to_float(nilai)
    if f is None:
        return "-"
    teks = f"{f:.{int(desimal)}f}".rstrip("0").rstrip(".")
    return teks.replace(".", ",")


@register.filter
def persen(nilai) -> str:
    f = _to_float(nilai)
    if f is None:
        return "-"
    teks = f"{f:.2f}".rstrip("0").rstrip(".").replace(".", ",")
    return f"{teks}%"


@register.filter
def get_item(kamus, kunci):
    if isinstance(kamus, dict):
        return kamus.get(kunci)
    return None


@register.filter
def badge_evaluasi(status: str) -> str:
    return {"LAYAK": "badge-ok", "DISETUJUI": "badge-primary", "PERLU_REVISI": "badge-warn"}.get(status or "", "badge-muted")


@register.filter
def badge_level(level: str) -> str:
    return {"ok": "badge-ok", "warn": "badge-warn", "danger": "badge-danger", "info": "badge-info"}.get(level or "", "badge-info")


@register.filter
def badge_sumber(sumber: str) -> str:
    return {
        "BOS": "badge-info",
        "NON_BOS": "badge-purple",
        "BELUM_DITENTUKAN": "badge-warn",
    }.get(sumber or "", "badge-muted")


@register.filter
def badge_status_relevansi(status: str) -> str:
    return {
        "MASIH_RELEVAN": "badge-ok",
        "MASIH_RELEVAN_SEBAGAI_PENGUATAN": "badge-info",
        "TIDAK_LAGI_PRIORITAS": "badge-warn",
        "TIDAK_DITEMUKAN_DI_RAPOR": "badge-muted",
    }.get(status or "", "badge-muted")


@register.filter
def badge_tahun(status: str) -> str:
    return {
        "KADALUWARSA": "badge-danger",
        "MASIH_KOMPATIBEL_PERLU_REVISI": "badge-warn",
        "SESUAI_TAHUN": "badge-ok",
        "PERLU_PENYESUAIAN_TAHUN": "badge-info",
    }.get(status or "", "badge-muted")


@register.filter
def tipe_naik(arah: str) -> str:
    return {"NAIK": "pbd-up", "TURUN": "pbd-down"}.get(arah or "", "pbd-flat")
