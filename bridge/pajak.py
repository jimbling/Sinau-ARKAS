"""Aturan pajak dipungut untuk transaksi belanja (BEND26).

Pemetaan memakai kode rekening RAPBS/ARKAS (bukan kata pada uraian):

    makanan / minuman (snack) : 5.1.02.01.01.0052, 5.1.02.01.01.0055
                                -> PPh 23 2% + PHR/pajak daerah 8%
    honorarium                : 5.1.02.02.01.0001 - 5.1.02.02.01.0013
                                -> PPh 21 2,5%
    pemeliharaan              : 5.1.02.03*
                                -> PPh 23 2%
    lainnya                   : 0% (dapat diisi manual di form BKU)

Semua tarif dihitung dari nilai bruto transaksi dan dibulatkan ke bawah ke
rupiah penuh per jenis pajak. Pajak hanya informasi "dipungut" pada BEND26 dan
tidak mengurangi saldo BKU maupun realisasi/pagu.
"""
from __future__ import annotations

from typing import Any, Mapping

from .mapping import format_rupiah

PAJAK_FIELDS: tuple[str, ...] = (
    "pajak_ppn",
    "pajak_pph21",
    "pajak_pph22",
    "pajak_pph23",
    "pajak_pph4",
)

# Nilai dalam basis point (1% = 100 bps), sama dengan atribut data-* di form.
PAJAK_BPS: dict[str, int] = {
    "pajak_ppn": 0,
    "pajak_pph21": 0,
    "pajak_pph22": 0,
    "pajak_pph23": 0,
    "pajak_pph4": 0,
}

PAJAK_LABEL: dict[str, str] = {
    "pajak_ppn": "PPN",
    "pajak_pph21": "PPh 21",
    "pajak_pph22": "PPh 22",
    "pajak_pph23": "PPh 23 2%",
    "pajak_pph4": "PHR 8%",
}

KODE_MAKAN_MINUM = ("5.1.02.01.01.0052", "5.1.02.01.01.0055")
KODE_HONOR_PREFIX = "5.1.02.02.01."
KODE_HONOR_MIN = 1
KODE_HONOR_MAX = 13
PREFIX_PEMELIHARAAN = "5.1.02.03"

BPS_MAKAN_MINUM = {"pajak_pph23": 200, "pajak_pph4": 800}
BPS_HONOR = {"pajak_pph21": 250}
BPS_PEMELIHARAAN = {"pajak_pph23": 200}


def _kode_normal(kode_rekening: str | None) -> str:
    return (kode_rekening or "").strip()


def aturan_pajak(kode_rekening: str | None) -> dict[str, int]:
    """Basis point tarif pajak otomatis untuk sebuah kode rekening."""
    kode = _kode_normal(kode_rekening)
    hasil = {field: PAJAK_BPS[field] for field in PAJAK_FIELDS}
    if not kode:
        return hasil
    if kode in KODE_MAKAN_MINUM:
        hasil.update(BPS_MAKAN_MINUM)
        return hasil
    if kode.startswith(KODE_HONOR_PREFIX):
        suffix = kode[len(KODE_HONOR_PREFIX):]
        if suffix.isdigit() and KODE_HONOR_MIN <= int(suffix) <= KODE_HONOR_MAX:
            hasil.update(BPS_HONOR)
            return hasil
    if kode.startswith(PREFIX_PEMELIHARAAN):
        hasil.update(BPS_PEMELIHARAAN)
        return hasil
    return hasil


def _komponen(nilai: int, bps: int) -> int:
    if nilai <= 0 or bps <= 0:
        return 0
    return (int(nilai) * int(bps)) // 10000


def hitung_pajak_otomatis(kode_rekening: str | None, saldo: int | None) -> dict[str, int]:
    """Hitung komponen pajak otomatis dari kode rekening dan nilai bruto."""
    nilai = max(int(saldo or 0), 0)
    bps = aturan_pajak(kode_rekening)
    return {field: _komponen(nilai, bps[field]) for field in PAJAK_FIELDS}


def deskripsi_aturan_pajak(kode_rekening: str | None) -> str:
    """Keterangan singkat aturan otomatis untuk ditampilkan di form."""
    kode = _kode_normal(kode_rekening)
    if not kode:
        return "Pilih anggaran induk RAPBS untuk melihat aturan pajak otomatis."
    if kode in KODE_MAKAN_MINUM:
        return "Makanan/minuman: PPh 23 2% + PHR 8% dari nilai bruto."
    if kode.startswith(KODE_HONOR_PREFIX):
        suffix = kode[len(KODE_HONOR_PREFIX):]
        if suffix.isdigit() and KODE_HONOR_MIN <= int(suffix) <= KODE_HONOR_MAX:
            return "Honorarium: PPh 21 2,5% dari nilai bruto."
    if kode.startswith(PREFIX_PEMELIHARAAN):
        return "Pemeliharaan: PPh 23 2% dari nilai bruto."
    return "Tidak ada aturan pajak otomatis untuk kode rekening ini; isi manual bila perlu."


def _nilai_field(sumber: Any, field: str) -> int:
    if isinstance(sumber, Mapping):
        return int(sumber.get(field) or 0)
    return int(getattr(sumber, field, 0) or 0)


def total_pajak(sumber: Any) -> int:
    """Jumlahkan seluruh komponen pajak dari dict atau objek Transaksi."""
    return sum(max(_nilai_field(sumber, field), 0) for field in PAJAK_FIELDS)


def rincian_pajak(sumber: Any) -> list[tuple[str, int]]:
    """Daftar (label, nominal) komponen pajak yang bernilai > 0."""
    hasil: list[tuple[str, int]] = []
    for field in PAJAK_FIELDS:
        nilai = _nilai_field(sumber, field)
        if nilai > 0:
            hasil.append((PAJAK_LABEL[field], nilai))
    return hasil


def uraian_pajak(sumber: Any) -> str:
    """Ringkasan teks pajak, mis. 'PPh 23 2% Rp 3.000 · PHR 8% Rp 12.000'."""
    bagian = [f"{label} Rp {format_rupiah(nilai)}" for label, nilai in rincian_pajak(sumber)]
    return " · ".join(bagian)
