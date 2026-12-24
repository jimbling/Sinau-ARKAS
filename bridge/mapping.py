"""Aturan pemetaan 7 kelompok belanja, terbilang, dan format angka/tanggal.

Aturan pemetaan mengikuti SQL resmi dashboard ARKAS
(`getSummaryAntarJenisBelanjaByIdAnggaran`):

    honorarium                 : kode_rekening = 5.1.02.02.01.0013
    barang (PAKAI HABIS)       : 5.1.02.01*
    jasa                       : 5.1.02.02* kecuali 5.1.02.02.01.0013
    pemeliharaan               : 5.1.02.03*
    perjalanan_dinas           : 5.1.02.04*
    modal_peralatan_mesin      : 5.2.02*, 5.2.04*
    modal_aset_tetap_lainnya   : 5.2.05*
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation

# (kode internal, nama tampilan, urutan, aturan)
KELOMPOK: list[tuple[str, str, int, str]] = [
    ("PAKAI_HABIS", "PAKAI HABIS", 1, "Kode rekening berawalan 5.1.02.01"),
    ("JASA", "JASA", 2, "Kode rekening berawalan 5.1.02.02 kecuali 5.1.02.02.01.0013"),
    ("PERALATAN_MESIN", "PERALATAN & MESIN", 3, "Kode rekening berawalan 5.2.02 atau 5.2.04"),
    ("ASET_TETAP_LAINNYA", "ASET TETAP LAINNYA", 4, "Kode rekening berawalan 5.2.05"),
    ("HONORARIUM", "HONORARIUM", 5, "Kode rekening 5.1.02.02.01.0013"),
    ("PEMELIHARAAN", "PEMELIHARAAN", 6, "Kode rekening berawalan 5.1.02.03"),
    ("PERJALANAN_DINAS", "PERJALANAN DINAS", 7, "Kode rekening berawalan 5.1.02.04"),
]
KELOMPOK_KODE = [k[0] for k in KELOMPOK]
KELOMPOK_NAMA = {k[0]: k[1] for k in KELOMPOK}
KELOMPOK_URUTAN = {k[0]: k[2] for k in KELOMPOK}
KELOMPOK_ATURAN = {k[0]: k[3] for k in KELOMPOK}
KELOMPOK_PREFIX = {
    "PAKAI_HABIS": "5.1.02.01",
    "JASA": "5.1.02.02",
    "PERALATAN_MESIN": "5.2.02 / 5.2.04",
    "ASET_TETAP_LAINNYA": "5.2.05",
    "HONORARIUM": "5.1.02.02.01.0013",
    "PEMELIHARAAN": "5.1.02.03",
    "PERJALANAN_DINAS": "5.1.02.04",
}

KODE_HONORARIUM = "5.1.02.02.01.0013"


def kelompok_otomatis(kode_rekening: str | None) -> str | None:
    """Kembalikan kode kelompok (mis. 'PAKAI_HABIS') atau None bila tak terpetakan."""
    kode = (kode_rekening or "").strip()
    if not kode:
        return None
    if kode == KODE_HONORARIUM:
        return "HONORARIUM"
    if kode.startswith("5.1.02.01"):
        return "PAKAI_HABIS"
    if kode.startswith("5.1.02.02"):
        return "JASA"
    if kode.startswith("5.1.02.03"):
        return "PEMELIHARAAN"
    if kode.startswith("5.1.02.04"):
        return "PERJALANAN_DINAS"
    if kode.startswith("5.2.02") or kode.startswith("5.2.04"):
        return "PERALATAN_MESIN"
    if kode.startswith("5.2.05"):
        return "ASET_TETAP_LAINNYA"
    return None


_SINGKATAN_SEKOLAH = {
    "SD", "SDN", "SMP", "SMPN", "SMA", "SMAN", "SMK", "SMKN", "SLB", "TK", "PAUD", "MI", "MTS", "MA",
}


def rapikan_nama_sekolah(nama: str | None) -> str:
    """'SD NEGERI KEDUNGREJO' -> 'SD Negeri Kedungrejo'."""
    kata = []
    for token in (nama or "").split():
        inti = token.upper().strip(".,")
        if inti in _SINGKATAN_SEKOLAH:
            kata.append(token.upper())
        elif token.isupper():
            kata.append(token.capitalize())
        else:
            kata.append(token)
    return " ".join(kata).strip()


def nama_singkat_sekolah(nama: str | None) -> str:
    """'SD Negeri Kedungrejo' -> 'SDN Kedungrejo' (untuk tanda tangan Bendahara)."""
    n = (nama or "").strip()
    for panjang, singkat in (
        ("SD Negeri ", "SDN "),
        ("SMP Negeri ", "SMPN "),
        ("SMA Negeri ", "SMAN "),
        ("SMK Negeri ", "SMKN "),
        ("SD Swasta ", "SDS "),
        ("SMP Swasta ", "SMPS "),
    ):
        if n.lower().startswith(panjang.lower()):
            return singkat + n[len(panjang):]
    return n


# ---------------------------------------------------------------------------
# Format angka & tanggal Indonesia
# ---------------------------------------------------------------------------
def ke_int(nilai) -> int:
    if nilai is None or nilai == "":
        return 0
    if isinstance(nilai, bool):
        return int(nilai)
    if isinstance(nilai, int):
        return nilai
    if isinstance(nilai, (float, Decimal)):
        return int(round(float(nilai)))
    try:
        return int(round(float(str(nilai).replace(",", ""))))
    except (ValueError, InvalidOperation):
        return 0


def format_rupiah(nilai, dengan_prefix: bool = False) -> str:
    """1234567 -> '1.234.567' (atau 'Rp 1.234.567')."""
    try:
        angka = ke_int(nilai)
    except Exception:
        angka = 0
    negatif = angka < 0
    teks = f"{abs(angka):,}".replace(",", ".")
    if negatif:
        teks = "-" + teks
    return f"Rp {teks}" if dengan_prefix else teks


def format_rupiah_sen(nilai) -> str:
    """1234567 -> '1.234.567,00'."""
    angka = ke_int(nilai)
    negatif = angka < 0
    teks = f"{abs(angka):,}".replace(",", ".") + ",00"
    return ("-" if negatif else "") + teks


BULAN_ID = [
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
]
BULAN_ID_SHORT = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


def format_tanggal_panjang(tanggal) -> str:
    """date(2026,11,16) -> '16 November 2026'."""
    if not tanggal:
        return ""
    if isinstance(tanggal, str):
        try:
            tanggal = datetime.strptime(tanggal[:10], "%Y-%m-%d").date()
        except ValueError:
            return tanggal
    if isinstance(tanggal, datetime):
        tanggal = tanggal.date()
    return f"{tanggal.day} {BULAN_ID[tanggal.month - 1]} {tanggal.year}"


def format_tanggal_pendek(tanggal) -> str:
    """date(2026,11,16) -> '16/11/2026'."""
    if not tanggal:
        return ""
    if isinstance(tanggal, str):
        try:
            tanggal = datetime.strptime(tanggal[:10], "%Y-%m-%d").date()
        except ValueError:
            return tanggal
    if isinstance(tanggal, datetime):
        tanggal = tanggal.date()
    return tanggal.strftime("%d/%m/%Y")


def format_tanggal_singkat(tanggal) -> str:
    """date(2026,11,16) -> '16/11/26' (seperti kolom Buku Tgl pada contoh BEND26)."""
    if not tanggal:
        return ""
    if isinstance(tanggal, str):
        try:
            tanggal = datetime.strptime(tanggal[:10], "%Y-%m-%d").date()
        except ValueError:
            return tanggal
    if isinstance(tanggal, datetime):
        tanggal = tanggal.date()
    return tanggal.strftime("%d/%m/%y")


def parse_tanggal(nilai):
    if not nilai:
        return None
    if isinstance(nilai, datetime):
        return nilai.date()
    if isinstance(nilai, date):
        return nilai
    parsed = parse_datetime(nilai)
    return parsed.date() if parsed else None


def parse_datetime(nilai):
    if not nilai:
        return None
    if isinstance(nilai, datetime):
        return nilai
    teks = str(nilai).strip()
    try:
        return datetime.fromisoformat(teks.replace("Z", "+00:00"))
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(teks, fmt)
        except ValueError:
            continue
    return None


# ---------------------------------------------------------------------------
# Terbilang bahasa Indonesia
# ---------------------------------------------------------------------------
_SATUAN = ["", "satu", "dua", "tiga", "empat", "lima", "enam", "tujuh", "delapan", "sembilan", "sepuluh", "sebelas"]


def _terbilang_bagian(n: int) -> str:
    if n < 12:
        return _SATUAN[n]
    if n < 20:
        return f"{_SATUAN[n - 10]} belas"
    if n < 100:
        sisa = n % 10
        return f"{_SATUAN[n // 10]} puluh" + (f" {_SATUAN[sisa]}" if sisa else "")
    if n < 200:
        return "seratus" + (f" {_terbilang_bagian(n - 100)}" if n - 100 else "")
    if n < 1000:
        sisa = n % 100
        return f"{_SATUAN[n // 100]} ratus" + (f" {_terbilang_bagian(sisa)}" if sisa else "")
    if n < 2000:
        return "seribu" + (f" {_terbilang_bagian(n - 1000)}" if n - 1000 else "")
    if n < 1_000_000:
        sisa = n % 1000
        return f"{_terbilang_bagian(n // 1000)} ribu" + (f" {_terbilang_bagian(sisa)}" if sisa else "")
    if n < 1_000_000_000:
        sisa = n % 1_000_000
        return f"{_terbilang_bagian(n // 1_000_000)} juta" + (f" {_terbilang_bagian(sisa)}" if sisa else "")
    if n < 1_000_000_000_000:
        sisa = n % 1_000_000_000
        return f"{_terbilang_bagian(n // 1_000_000_000)} miliar" + (f" {_terbilang_bagian(sisa)}" if sisa else "")
    sisa = n % 1_000_000_000_000
    return f"{_terbilang_bagian(n // 1_000_000_000_000)} triliun" + (f" {_terbilang_bagian(sisa)}" if sisa else "")


def terbilang(nilai) -> str:
    """1234567 -> 'Satu juta dua ratus tiga puluh empat ribu lima ratus enam puluh tujuh'."""
    n = abs(ke_int(nilai))
    if n == 0:
        return "Nol"
    teks = _terbilang_bagian(n).strip()
    teks = " ".join(teks.split())
    return teks[:1].upper() + teks[1:]


def terbilang_rupiah(nilai) -> str:
    """Seperti pada BEND26: 'Tiga ratus delapan puluh tujuh ribu rupiah' (kapital di awal)."""
    return f"{terbilang(nilai)} rupiah"
