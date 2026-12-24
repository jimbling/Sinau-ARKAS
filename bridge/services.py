"""Layanan bisnis: rekap pagu vs realisasi, hard-block pagu, mapping, cetak BEND26."""
from __future__ import annotations

import calendar
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from django.db import transaction
from django.db.models import Count, Q, Sum
from django.db.models.functions import ExtractMonth
from django.utils import timezone as dj_tz

from .mapping import (
    BULAN_ID,
    KELOMPOK_KODE,
    format_rupiah,
    format_rupiah_sen,
    format_tanggal_panjang,
    format_tanggal_pendek,
    format_tanggal_singkat,
    kelompok_otomatis,
    nama_singkat_sekolah,
    terbilang_rupiah,
)
from .pajak import PAJAK_FIELDS, hitung_pajak_otomatis, total_pajak
from .models import (
    AnggaranVersi,
    AuditLog,
    KelompokBelanja,
    MappingRekening,
    PaguKelompok,
    PenjabTahun,
    PenutupanBKU,
    PeriodeBKU,
    ProfilSekolah,
    RapbsPeriode,
    SaldoAwalBulanan,
    SumberDana,
    Transaksi,
)

KODE_BKU_REALISASI = ("BNU", "BPU")
JENIS_REALISASI = (Transaksi.JENIS_BELANJA, Transaksi.JENIS_PENERIMAAN)
POS_DARI_METODE = {
    Transaksi.METODE_TUNAI: Transaksi.POS_TUNAI,
    Transaksi.METODE_EKSTRAKURIKULER: Transaksi.POS_TUNAI,
    Transaksi.METODE_SIPLAH: Transaksi.POS_BANK,
}


def pos_kas_dari_metode(metode: str | None) -> str:
    """SIPLah -> Bank/Non Tunai; Tunai & Ekstrakurikuler -> Kas Tunai."""
    return POS_DARI_METODE.get((metode or "").upper(), Transaksi.POS_TUNAI)


TAHUN_BKU_MULAI = 2027  # BKU lokal hanya untuk tahun anggaran berjalan (2027+); tahun lama = arsip ARKAS


class PaguTerlampaui(Exception):
    """Dilempar saat simpan ditolak karena realisasi akan melebihi pagu kelompok."""

    def __init__(self, pesan: str, rincian: dict | None = None):
        super().__init__(pesan)
        self.pesan = pesan
        self.rincian = rincian or {}


# ---------------------------------------------------------------------------
# Hak akses sederhana (RBAC)
# ---------------------------------------------------------------------------
def boleh_ubah(user) -> bool:
    """Admin / kelompok Bendahara boleh sync, ubah mapping, dan simpan transaksi."""
    if not getattr(user, "is_authenticated", False):
        return False
    if user.is_superuser or user.is_staff:
        return True
    return user.groups.filter(name__in=("Bendahara", "Admin")).exists()


def catat_audit(user, aksi: str, objek: str = "", objek_id: str = "", keterangan: str = "", detail: dict | None = None) -> None:
    pengguna = user if (user is not None and getattr(user, "is_authenticated", False)) else None
    AuditLog.objects.create(
        pengguna=pengguna, aksi=aksi, objek=objek, objek_id=str(objek_id or ""), keterangan=keterangan, detail=detail or {}
    )


# ---------------------------------------------------------------------------
# Query rekap
# ---------------------------------------------------------------------------
def daftar_tahun() -> list[int]:
    return list(
        AnggaranVersi.objects.filter(dihapus_di_arkas=False)
        .values_list("tahun", flat=True)
        .distinct()
        .order_by("-tahun")
    )


def daftar_sumber_dana(tahun: int | None = None) -> list[SumberDana]:
    qs = SumberDana.objects.all()
    if tahun is not None:
        ids = AnggaranVersi.objects.filter(tahun=tahun, dihapus_di_arkas=False).values_list("sumber_dana_id", flat=True)
        qs = qs.filter(id__in=list(ids))
    return list(qs.order_by("nama"))


def versi_terkini_list(tahun: int, sumber_dana_id: int | None = None) -> list[AnggaranVersi]:
    qs = AnggaranVersi.objects.filter(tahun=tahun, is_terkini=True, dihapus_di_arkas=False).select_related("sumber_dana")
    if sumber_dana_id:
        qs = qs.filter(sumber_dana_id=sumber_dana_id)
    return list(qs.order_by("nama_sumber_dana"))


def rekap_tahun(tahun: int, sumber_dana_id: int | None = None) -> dict[str, Any]:
    """Rekap pagu rencana vs realisasi per kelompok untuk satu tahun (opsional per sumber dana)."""
    kelompok = list(KelompokBelanja.objects.all().order_by("urutan"))
    versi = versi_terkini_list(tahun, sumber_dana_id)

    pagu_map: dict[int, int] = defaultdict(int)
    if versi:
        for pk in PaguKelompok.objects.filter(versi__in=versi).values("kelompok_id").annotate(total=Sum("pagu")):
            pagu_map[pk["kelompok_id"]] += int(pk["total"] or 0)

    trx_qs = Transaksi.objects.filter(
        tahun=tahun,
        ada_di_arkas=True,
        kode_bku__in=KODE_BKU_REALISASI,
        jenis_mutasi__in=JENIS_REALISASI,
        saldo__gt=0,
        kelompok__isnull=False,
    )
    if sumber_dana_id:
        trx_qs = trx_qs.filter(sumber_dana_id=sumber_dana_id)
    real_map: dict[int, int] = defaultdict(int)
    for baris in trx_qs.values("kelompok_id").annotate(total=Sum("saldo")):
        real_map[baris["kelompok_id"]] += int(baris["total"] or 0)

    baris_rekap = []
    total_pagu = total_real = 0
    for kel in kelompok:
        pagu = pagu_map.get(kel.id, 0)
        real = real_map.get(kel.id, 0)
        sisa = pagu - real
        if real > pagu:
            status = "melebihi"
        elif pagu > 0 and real == pagu:
            status = "habis"
        else:
            status = "aman"
        persen = round((real / pagu * 100), 1) if pagu > 0 else (100.0 if real > 0 else 0.0)
        baris_rekap.append(
            {
                "kelompok": kel,
                "pagu": pagu,
                "realisasi": real,
                "sisa": sisa,
                "persen": persen,
                "status": status,
            }
        )
        total_pagu += pagu
        total_real += real

    return {
        "tahun": tahun,
        "sumber_dana_id": sumber_dana_id,
        "versi": versi,
        "baris": baris_rekap,
        "total_pagu": total_pagu,
        "total_realisasi": total_real,
        "total_sisa": total_pagu - total_real,
        "persen_total": round(total_real / total_pagu * 100, 1) if total_pagu > 0 else (100.0 if total_real > 0 else 0.0),
        "ada_melebihi": any(b["status"] == "melebihi" for b in baris_rekap),
    }


# ---------------------------------------------------------------------------
# Mapping efektif (override manual didahulukan dari aturan otomatis)
# ---------------------------------------------------------------------------
def peta_kelompok_override() -> dict[str, KelompokBelanja]:
    return {m.kode_rekening: m.kelompok for m in MappingRekening.objects.select_related("kelompok")}


def kelompok_untuk_kode(
    kode_rekening: str | None,
    override_map: dict[str, KelompokBelanja] | None = None,
    kelompok_by_kode: dict[str, KelompokBelanja] | None = None,
) -> KelompokBelanja | None:
    """Kelompok belanja efektif untuk sebuah kode rekening (override lalu aturan otomatis)."""
    kode = (kode_rekening or "").strip()
    if not kode:
        return None
    if override_map is None:
        m = MappingRekening.objects.select_related("kelompok").filter(kode_rekening=kode).first()
        if m:
            return m.kelompok
    elif kode in override_map:
        return override_map[kode]
    kode_kel = kelompok_otomatis(kode)
    if not kode_kel:
        return None
    if kelompok_by_kode is not None:
        return kelompok_by_kode.get(kode_kel)
    return KelompokBelanja.objects.filter(kode=kode_kel).first()


def rapbs_periode_tersedia(
    tahun: int,
    sumber_dana_id: int | None,
    bulan_maks: int | None = None,
    versi_id: int | None = None,
):
    """Query rincian RAPBS bulanan versi terkini; bulan <= bulan_maks bila diisi."""
    qs = RapbsPeriode.objects.select_related("versi").filter(
        versi__tahun=tahun,
        versi__is_terkini=True,
        versi__dihapus_di_arkas=False,
    )
    if versi_id:
        qs = qs.filter(versi_id=versi_id)
    if sumber_dana_id:
        qs = qs.filter(versi__sumber_dana_id=sumber_dana_id)
    else:
        qs = qs.none()
    if bulan_maks:
        qs = qs.filter(bulan__lte=bulan_maks)
    return qs.order_by("bulan", "kode_rekening", "uraian", "id")


@dataclass
class IndukRapbsBulanan:
    """Satu baris anggaran induk per (bulan, kode rekening) untuk pilihan BKU.

    Detail barang pada rincian RAPBS bulanan (mis. Kertas HVS, Pembersih) digabung
    ke kode rekeningnya sehingga jumlah induk = total seluruh detail pada bulan itu.
    """

    kunci: str
    bulan: int
    kode_rekening: str
    uraian: str
    jumlah: int
    versi: AnggaranVersi
    perwakilan: RapbsPeriode
    rincian: list[RapbsPeriode] = field(default_factory=list)
    program: str = ""
    sub_program: str = ""
    sub_kegiatan: str = ""
    kelompok_efektif: KelompokBelanja | None = None
    terpakai: int = 0

    @property
    def id(self):
        return self.kunci

    @property
    def sisa(self) -> int:
        return int(self.jumlah or 0) - int(self.terpakai or 0)

    @property
    def habis(self) -> bool:
        return self.sisa <= 0

    @property
    def arkas_id(self) -> str:
        return self.kunci

    @property
    def rapbs_arkas_id(self) -> str:
        return self.perwakilan.rapbs_arkas_id

    @property
    def nama_bulan(self) -> str:
        return self.perwakilan.get_bulan_display()

    @property
    def label(self) -> str:
        bagian = [
            self.nama_bulan,
            self.kode_rekening,
            self.uraian,
            f"Rp {format_rupiah(self.jumlah)}",
        ]
        if self.terpakai > 0:
            bagian.append(f"sisa Rp {format_rupiah(max(self.sisa, 0))}")
        return " · ".join(str(x) for x in bagian if x)


def _q_kunci_rapbs(bulan: int, kode: str) -> tuple[Q, Q]:
    """Filter transaksi yang memakai kunci anggaran (bulan RAPBS, kode rekening).

    ``rapbs_bulan`` diutamakan; untuk transaksi lama yang belum punya kolom itu
    dipakai fallback relasi ``rapbs_periode``. ID baris RAPBS tidak dipakai agar
    pemakaian anggaran tetap terpadan antarversi (AWAL/PERGESERAN/PERUBAHAN).
    """
    q_bulan = Q(rapbs_bulan=bulan) | Q(rapbs_bulan__isnull=True, rapbs_periode__bulan=bulan)
    # Kode rekening transaksi normalnya sama dengan kode RAPBS; terima keduanya agar
    # transaksi ARKAS yang kode kas_umum-nya berbeda tetap terpadan ke item RAPBS.
    q_kode = Q(kode_rekening=kode) | Q(rapbs_periode__kode_rekening=kode)
    return q_bulan, q_kode


def realisasi_induk_rapbs(
    tahun: int,
    sumber_dana_id: int | None,
    bulan: int,
    kode_rekening: str,
    kecuali_pk: int | None = None,
) -> int:
    """Total realisasi BPU yang sudah memakai anggaran induk (bulan, kode rekening).

    Dihitung lintas versi anggaran: transaksi yang dicatat saat versi lama tetap
    mengurangi anggaran induk dengan kunci bulan + kode rekening yang sama di versi
    baru, walaupun ID baris RAPBS berubah.
    """
    kode = (kode_rekening or "").strip()
    if not kode:
        return 0
    q_bulan, q_kode = _q_kunci_rapbs(int(bulan), kode)
    qs = Transaksi.objects.filter(
        tahun=tahun,
        ada_di_arkas=True,
        kode_bku="BPU",
        jenis_mutasi=Transaksi.JENIS_BELANJA,
        saldo__gt=0,
    ).filter(q_bulan, q_kode)
    if sumber_dana_id:
        qs = qs.filter(sumber_dana_id=sumber_dana_id)
    else:
        qs = qs.filter(sumber_dana__isnull=True)
    if kecuali_pk:
        qs = qs.exclude(pk=kecuali_pk)
    return int(qs.aggregate(total=Sum("saldo"))["total"] or 0)


def rapbs_induk_bulanan(
    tahun: int,
    sumber_dana_id: int | None,
    bulan_maks: int | None = None,
    versi_id: int | None = None,
    kecuali_pk: int | None = None,
) -> list[IndukRapbsBulanan]:
    """Agregasi rincian RAPBS bulanan menjadi anggaran induk per kode rekening.

    Pengelompokan dilakukan per bulan (bukan kumulatif), sesuai pilihan pengguna:
    setiap (bulan, kode rekening) menjadi satu pilihan dengan jumlah = total detail.
    Nilai ``terpakai`` dihitung dari BPU yang sudah tersimpan sehingga pilihan yang
    sudah habis (sisa <= 0) dapat disembunyikan dari form.
    """
    qs = rapbs_periode_tersedia(tahun, sumber_dana_id, bulan_maks=bulan_maks, versi_id=versi_id)
    grup: dict[str, IndukRapbsBulanan] = {}
    for rp in qs:
        kode = (rp.kode_rekening or "").strip()
        kunci = f"{rp.bulan}:{kode}"
        induk = grup.get(kunci)
        if induk is None:
            nama_induk = (rp.nama_rekening or "").strip() or rp.uraian
            induk = IndukRapbsBulanan(
                kunci=kunci,
                bulan=rp.bulan,
                kode_rekening=kode,
                uraian=nama_induk,
                jumlah=0,
                versi=rp.versi,
                perwakilan=rp,
                program=rp.program,
                sub_program=rp.sub_program,
                sub_kegiatan=rp.sub_kegiatan,
            )
            grup[kunci] = induk
        induk.rincian.append(rp)
        induk.jumlah += int(rp.jumlah or 0)

    # Realisasi per (bulan, kode rekening) dari BPU tersimpan, lintas versi anggaran.
    trx_qs = Transaksi.objects.filter(
        tahun=tahun,
        ada_di_arkas=True,
        kode_bku="BPU",
        jenis_mutasi=Transaksi.JENIS_BELANJA,
        saldo__gt=0,
    ).filter(Q(rapbs_bulan__isnull=False) | Q(rapbs_periode__isnull=False))
    if sumber_dana_id:
        trx_qs = trx_qs.filter(sumber_dana_id=sumber_dana_id)
    else:
        trx_qs = trx_qs.filter(sumber_dana__isnull=True)
    if kecuali_pk:
        trx_qs = trx_qs.exclude(pk=kecuali_pk)
    terpakai_map: dict[tuple[int, str], int] = defaultdict(int)
    baris_terpakai = trx_qs.values(
        "rapbs_bulan", "rapbs_periode__bulan", "kode_rekening", "rapbs_periode__kode_rekening"
    ).annotate(total=Sum("saldo"))
    for baris in baris_terpakai:
        bulan_eff = baris["rapbs_bulan"] or baris["rapbs_periode__bulan"]
        kode_eff = (
            baris["rapbs_periode__kode_rekening"] or baris["kode_rekening"] or ""
        ).strip()
        if not bulan_eff or not kode_eff:
            continue
        kunci_use = (int(bulan_eff), kode_eff)
        terpakai_map[kunci_use] += int(baris["total"] or 0)
    for induk in grup.values():
        induk.terpakai = terpakai_map.get((induk.bulan, induk.kode_rekening), 0)

    return sorted(grup.values(), key=lambda x: (x.bulan, x.kode_rekening))


# ---------------------------------------------------------------------------
# Periode / tutup buku BKU per bulan
# ---------------------------------------------------------------------------
def _user_audit(user):
    return user if (user is not None and getattr(user, "is_authenticated", False)) else None


def pastikan_periode_tahun(tahun: int) -> list[PeriodeBKU]:
    """Buat 12 baris periode BKU bila tahun belum punya; Januari dimulai aktif."""
    periode = list(PeriodeBKU.objects.filter(tahun=tahun).order_by("bulan"))
    if periode:
        return periode
    now = dj_tz.now()
    buat = [
        PeriodeBKU(
            tahun=tahun,
            bulan=b,
            status=PeriodeBKU.STATUS_BUKA if b == 1 else PeriodeBKU.STATUS_BELUM,
            dibuka_pada=now if b == 1 else None,
        )
        for b in range(1, 13)
    ]
    with transaction.atomic():
        PeriodeBKU.objects.bulk_create(buat, ignore_conflicts=True)
    return list(PeriodeBKU.objects.filter(tahun=tahun).order_by("bulan"))


def periode_aktif(tahun: int) -> PeriodeBKU | None:
    return PeriodeBKU.objects.filter(tahun=tahun, status=PeriodeBKU.STATUS_BUKA).order_by("bulan").first()


# ---------------------------------------------------------------------------
# BKU bulanan lengkap: saldo awal, ledger bank/tunai, transfer, penutupan
# ---------------------------------------------------------------------------
def _penutupan_bulan(tahun: int, bulan: int, sumber_dana_id: int) -> PenutupanBKU | None:
    return PenutupanBKU.objects.filter(
        tahun=tahun, bulan=bulan, sumber_dana_id=sumber_dana_id
    ).first()


def saldo_awal_efektif(tahun: int, bulan: int, sumber_dana_id: int) -> dict[str, Any]:
    """Saldo awal efektif: snapshot tutup buku bulan sebelumnya, atau input manual.

    Bulan setelah bulan yang sudah ditutup selalu memakai saldo akhir tutup buku
    sebelumnya (otomatis). Bila belum ada penutupan sebelumnya, dipakai baris
    ``SaldoAwalBulanan`` (input manual, mis. Januari di awal tahun).
    """
    prev = _penutupan_bulan(tahun, bulan - 1, sumber_dana_id) if bulan > 1 else None
    row = SaldoAwalBulanan.objects.filter(
        tahun=tahun, bulan=bulan, sumber_dana_id=sumber_dana_id
    ).first()
    if prev is not None:
        return {
            "bank": int(prev.saldo_bank or 0),
            "tunai": int(prev.saldo_tunai or 0),
            "row": row,
            "asal": SaldoAwalBulanan.ASAL_OTOMATIS,
            "ada": True,
            "dari_penutupan": prev,
        }
    if row is not None:
        return {
            "bank": int(row.saldo_bank or 0),
            "tunai": int(row.saldo_tunai or 0),
            "row": row,
            "asal": row.asal,
            "ada": True,
            "dari_penutupan": None,
        }
    return {
        "bank": 0,
        "tunai": 0,
        "row": None,
        "asal": "",
        "ada": False,
        "dari_penutupan": None,
    }


def _normal_baris(item) -> dict[str, Any]:
    if isinstance(item, dict):
        return {
            "tanggal": item["tanggal"],
            "pk": item.get("pk"),
            "order": int(item.get("order") or 0),
            "kode_bku": (item.get("kode_bku") or "BPU").upper(),
            "saldo": int(item.get("saldo") or 0),
            "pos_kas": item.get("pos_kas") or Transaksi.POS_BANK,
            "obj": item.get("obj"),
        }
    return {
        "tanggal": item.tanggal,
        "pk": item.pk,
        "order": 0,
        "kode_bku": item.kode_bku,
        "saldo": int(item.saldo or 0),
        "pos_kas": item.pos_kas,
        "obj": item,
    }


def _hitung_baris(
    tahun: int,
    bulan: int,
    sumber_dana_id: int | None,
    awal_bank: int,
    awal_tunai: int,
    tambahan: list[dict] | None = None,
    kecuali_ids: list[int] | None = None,
    strict: bool = True,
) -> dict[str, Any]:
    qs = Transaksi.objects.filter(tahun=tahun, tanggal__year=tahun, tanggal__month=bulan)
    if sumber_dana_id:
        qs = qs.filter(sumber_dana_id=sumber_dana_id)
    else:
        qs = qs.filter(sumber_dana__isnull=True)
    if kecuali_ids:
        qs = qs.exclude(pk__in=kecuali_ids)
    baris = [_normal_baris(t) for t in qs]
    for i, item in enumerate(tambahan or [], start=1):
        n = _normal_baris(item)
        if n["pk"] is None:
            n["order"] = i
        baris.append(n)

    baris.sort(key=lambda x: (x["tanggal"], x["pk"] if x["pk"] is not None else 10**12 + x["order"]))

    bank = int(awal_bank or 0)
    tunai = int(awal_tunai or 0)
    total_penerimaan = bank + tunai
    total_pengeluaran = 0
    saldo_negatif = False
    hasil = []
    for b in baris:
        is_masuk = b["kode_bku"] == "BNU"
        masuk = b["saldo"] if is_masuk else 0
        keluar = 0 if is_masuk else b["saldo"]
        if b["pos_kas"] == Transaksi.POS_BANK:
            bank += masuk - keluar
        else:
            tunai += masuk - keluar
        total_penerimaan += masuk
        total_pengeluaran += keluar
        if bank < 0 or tunai < 0:
            saldo_negatif = True
            if strict:
                pos = "Bank/Non Tunai" if bank < 0 else "Kas Tunai"
                saldo_pos = bank if bank < 0 else tunai
                ket = "penerimaan" if is_masuk else "pengeluaran"
                raise ValueError(
                    f"Saldo {pos} tidak cukup pada {b['tanggal']:%d-%m-%Y} untuk {ket} "
                    f"Rp {format_rupiah(b['saldo'])} (saldo menjadi Rp {format_rupiah(abs(saldo_pos))} minus)."
                )
        b.update(
            {
                "penerimaan": masuk,
                "pengeluaran": keluar,
                "saldo": bank + tunai,
                "saldo_bank": bank,
                "saldo_tunai": tunai,
            }
        )
        hasil.append(b)
    return {
        "baris": hasil,
        "saldo_bank": bank,
        "saldo_tunai": tunai,
        "saldo_akhir": bank + tunai,
        "total_penerimaan": total_penerimaan,
        "total_pengeluaran": total_pengeluaran,
        "penerimaan_baris": total_penerimaan - (int(awal_bank or 0) + int(awal_tunai or 0)),
        "saldo_negatif": saldo_negatif,
    }


def hitung_bku_bulanan(tahun: int, bulan: int, sumber_dana_id: int) -> dict[str, Any]:
    """Data buku kas lengkap satu bulan: saldo awal, baris berjalan, saldo akhir."""
    awal = saldo_awal_efektif(tahun, bulan, sumber_dana_id)
    hasil = _hitung_baris(
        tahun, bulan, sumber_dana_id, awal["bank"], awal["tunai"], strict=False
    )
    penutupan = _penutupan_bulan(tahun, bulan, sumber_dana_id)
    hasil.update(
        {
            "tahun": tahun,
            "bulan": bulan,
            "sumber_dana_id": sumber_dana_id,
            "awal_bank": awal["bank"],
            "awal_tunai": awal["tunai"],
            "awal_total": awal["bank"] + awal["tunai"],
            "awal": awal,
            "ada_awal": awal["ada"],
            "asal_awal": awal["asal"],
            "penutupan": penutupan,
            "jumlah_baris": len(hasil["baris"]),
        }
    )
    return hasil


def validasi_saldo_bku(
    tahun: int,
    bulan: int,
    sumber_dana_id: int | None,
    tambahan: list[dict] | None = None,
    kecuali_ids: list[int] | None = None,
) -> dict[str, Any] | None:
    """Validasi saldo Bank/Tunai tidak minus. Dilewati bila saldo awal belum diisi."""
    if not sumber_dana_id:
        return None
    awal = saldo_awal_efektif(tahun, bulan, sumber_dana_id)
    if not awal["ada"]:
        return None
    return _hitung_baris(
        tahun,
        bulan,
        sumber_dana_id,
        awal["bank"],
        awal["tunai"],
        tambahan=tambahan,
        kecuali_ids=kecuali_ids,
        strict=True,
    )


def simpan_saldo_awal_manual(
    tahun: int,
    bulan: int,
    sumber: SumberDana,
    saldo_bank: int,
    saldo_tunai: int,
    user=None,
) -> SaldoAwalBulanan:
    bank = int(saldo_bank or 0)
    tunai = int(saldo_tunai or 0)
    if bank < 0 or tunai < 0:
        raise ValueError("Saldo awal Bank dan Tunai tidak boleh negatif.")
    if _penutupan_bulan(tahun, bulan - 1, sumber.id) is not None:
        raise ValueError(
            "Saldo awal bulan ini otomatis dari tutup buku bulan sebelumnya dan tidak dapat diubah manual."
        )
    periode = PeriodeBKU.objects.filter(tahun=tahun, bulan=bulan).first()
    if periode is not None and periode.status != PeriodeBKU.STATUS_BUKA:
        raise ValueError("Saldo awal hanya dapat diisi pada bulan yang sedang aktif (buka).")
    # Pastikan saldo awal baru tidak membuat saldo akhir minus.
    _hitung_baris(tahun, bulan, sumber.id, bank, tunai, strict=True)
    with transaction.atomic():
        row, _ = SaldoAwalBulanan.objects.update_or_create(
            tahun=tahun,
            bulan=bulan,
            sumber_dana=sumber,
            defaults={
                "saldo_bank": bank,
                "saldo_tunai": tunai,
                "asal": SaldoAwalBulanan.ASAL_MANUAL,
                "diisi_oleh": _user_audit(user),
            },
        )
    catat_audit(
        user,
        "BKU_SALDO_AWAL",
        "SaldoAwalBulanan",
        row.pk,
        f"Saldo awal {bulan:02d}/{tahun} {sumber.nama}: bank {format_rupiah(bank)}, tunai {format_rupiah(tunai)}",
        {"tahun": tahun, "bulan": bulan, "sumber": sumber.id, "saldo_bank": bank, "saldo_tunai": tunai},
    )
    return row


def _uraian_terima_dana(tahap: str, keterangan: str = "") -> str:
    judul = f"Terima Dana dari Pusat Tahap {tahap}"
    ket = (keterangan or "").strip()
    return f"{judul} — {ket}" if ket else judul


def keterangan_terima_dana(trx: Transaksi) -> str:
    """Ambil kembali keterangan tambahan dari uraian Terima Dana dari Pusat."""
    judul = f"Terima Dana dari Pusat Tahap {trx.tahap}"
    if trx.uraian == judul:
        return ""
    if trx.uraian.startswith(judul + " — "):
        return trx.uraian[len(judul) + 3 :]
    return trx.uraian


def _q_dana_pusat(tahun: int, sumber_dana_id: int | None):
    qs = Transaksi.objects.filter(
        tahun=tahun,
        kode_bku="BNU",
        jenis_mutasi=Transaksi.JENIS_DANA_PUSAT,
    )
    if sumber_dana_id:
        qs = qs.filter(sumber_dana_id=sumber_dana_id)
    else:
        qs = qs.filter(sumber_dana__isnull=True)
    return qs


def _tanggal_dana_pusat_pertama(
    tahun: int,
    sumber_dana_id: int | None,
    kecuali_ids: list[int] | None = None,
    tambahan_tanggal: date | None = None,
) -> date | None:
    qs = _q_dana_pusat(tahun, sumber_dana_id)
    if kecuali_ids:
        qs = qs.exclude(pk__in=kecuali_ids)
    tanggal = qs.order_by("tanggal", "pk").values_list("tanggal", flat=True).first()
    if tambahan_tanggal is not None and (tanggal is None or tambahan_tanggal < tanggal):
        tanggal = tambahan_tanggal
    return tanggal


def _tanggal_tarik_tunai_pertama(
    tahun: int,
    sumber_dana_id: int | None,
    kecuali_ids: list[int] | None = None,
) -> date | None:
    qs = Transaksi.objects.filter(
        tahun=tahun,
        jenis_mutasi=Transaksi.JENIS_TRANSFER,
        kode_bku="BPU",
    )
    if sumber_dana_id:
        qs = qs.filter(sumber_dana_id=sumber_dana_id)
    else:
        qs = qs.filter(sumber_dana__isnull=True)
    if kecuali_ids:
        qs = qs.exclude(pk__in=kecuali_ids)
    return qs.order_by("tanggal", "pk").values_list("tanggal", flat=True).first()


def validasi_tarik_tunai_setelah_dana(
    tahun: int,
    sumber_dana_id: int | None,
    tanggal: date,
) -> None:
    """Tarik Tunai harus setelah (atau pada hari yang sama dengan) dana diterima."""
    tgl_dana = _tanggal_dana_pusat_pertama(tahun, sumber_dana_id)
    if tgl_dana is None:
        raise ValueError(
            "Tarik Tunai tidak boleh dilakukan sebelum dana diterima. "
            "Catat Terima Dana dari Pusat terlebih dahulu."
        )
    if tanggal < tgl_dana:
        raise ValueError(
            f"Tarik Tunai tanggal {tanggal:%d-%m-%Y} tidak boleh sebelum dana diterima dari pusat "
            f"(penerimaan pertama tanggal {tgl_dana:%d-%m-%Y})."
        )


def _validasi_urutan_terima_dana(
    tahun: int,
    sumber_dana_id: int | None,
    tanggal_baru: date,
    kecuali_ids: list[int] | None = None,
) -> None:
    """Pastikan tidak ada Tarik Tunai yang jatuh sebelum dana pusat diterima."""
    tgl_dana = _tanggal_dana_pusat_pertama(
        tahun, sumber_dana_id, kecuali_ids=kecuali_ids, tambahan_tanggal=tanggal_baru
    )
    tgl_tarik = _tanggal_tarik_tunai_pertama(tahun, sumber_dana_id)
    if tgl_tarik is not None and (tgl_dana is None or tgl_tarik < tgl_dana):
        if tgl_dana is None:
            raise ValueError(
                f"Tidak dapat menghapus Terima Dana dari Pusat karena sudah ada Tarik Tunai tanggal "
                f"{tgl_tarik:%d-%m-%Y}. Hapus/perbaiki Tarik Tunai terlebih dahulu."
            )
        raise ValueError(
            f"Tanggal Terima Dana dari Pusat {tanggal_baru:%d-%m-%Y} membuat Tarik Tunai tanggal "
            f"{tgl_tarik:%d-%m-%Y} menjadi sebelum dana diterima. Perbaiki tanggal Tarik Tunai terlebih dahulu."
        )


def periksa_dan_simpan_terima_dana(
    data: dict[str, Any],
    user,
    instance: Transaksi | None = None,
) -> Transaksi:
    """Simpan Terima Dana dari Pusat (BNU non tunai/Bank, 2 tahap per tahun).

    Tidak memakai RAPBS/kelompok sehingga tidak dihitung sebagai realisasi belanja/pagu
    dan tidak masuk BEND26. Harus dipanggil di dalam ``transaction.atomic()``.
    """
    tahun = int(data["tahun"])
    bulan = int(data.get("bulan") or data["tanggal"].month)
    sumber = data.get("sumber_dana")
    tanggal = data["tanggal"]
    tanggal_transfer = data.get("tanggal_transfer")
    jumlah = int(data.get("saldo") or 0)
    tahap = str(data.get("tahap") or "").strip()
    no_bukti = (data.get("no_bukti") or "").strip()
    keterangan = (data.get("keterangan") or "").strip()

    if sumber is None:
        raise ValueError("Sumber dana wajib dipilih untuk Terima Dana dari Pusat.")
    if tanggal.year != tahun or tanggal.month != bulan:
        raise ValueError("Tanggal dana diterima harus berada pada bulan BKU yang dipilih.")
    if tanggal_transfer is None:
        raise ValueError("Tanggal transfer dari pusat wajib diisi.")
    if tanggal_transfer > tanggal:
        raise ValueError(
            "Tanggal transfer dari pusat tidak boleh setelah tanggal dana diterima di sekolah."
        )
    if tahap not in ("1", "2"):
        raise ValueError("Tahap penerimaan wajib dipilih: Tahap 1 atau Tahap 2.")
    if jumlah <= 0:
        raise ValueError("Nominal Terima Dana dari Pusat wajib lebih dari 0.")

    periode = PeriodeBKU.objects.select_for_update().filter(tahun=tahun, bulan=bulan).first()
    if periode is None:
        raise ValueError("Periode BKU bulan ini belum diinisialisasi.")
    if periode.status != PeriodeBKU.STATUS_BUKA:
        raise ValueError(
            "Bulan transaksi tidak aktif. Tambah Terima Dana hanya bisa pada bulan aktif; "
            "bulan tertutup harus dibuka kembali terlebih dahulu."
        )
    awal = saldo_awal_efektif(tahun, bulan, sumber.id)
    if not awal["ada"]:
        raise ValueError(
            "Isi saldo awal Bank & Kas Tunai bulan ini terlebih dahulu sebelum mencatat Terima Dana."
        )

    dup_qs = Transaksi.objects.filter(
        tahun=tahun,
        sumber_dana=sumber,
        asal=Transaksi.ASAL_LOKAL,
        jenis_mutasi=Transaksi.JENIS_DANA_PUSAT,
        tahap=tahap,
    )
    if instance is not None and instance.pk:
        dup_qs = dup_qs.exclude(pk=instance.pk)
    duplikat = dup_qs.first()
    if duplikat is not None:
        raise ValueError(
            f"Terima Dana Tahap {tahap} untuk {sumber.nama} tahun {tahun} sudah dicatat "
            f"(No. bukti {duplikat.no_bukti or ('#' + str(duplikat.pk))})."
        )

    kecuali_ids = [instance.pk] if instance is not None and instance.pk else None
    _validasi_urutan_terima_dana(tahun, sumber.id, tanggal, kecuali_ids=kecuali_ids)
    validasi_saldo_bku(
        tahun,
        bulan,
        sumber.id,
        tambahan=[
            {
                "pk": instance.pk if instance is not None else None,
                "tanggal": tanggal,
                "kode_bku": "BNU",
                "pos_kas": Transaksi.POS_BANK,
                "saldo": jumlah,
            }
        ],
        kecuali_ids=kecuali_ids,
    )

    obj = instance or Transaksi(asal=Transaksi.ASAL_LOKAL)
    obj.asal = Transaksi.ASAL_LOKAL
    obj.ada_di_arkas = True
    obj.tahun = tahun
    obj.sumber_dana = sumber
    obj.tanggal = tanggal
    obj.tanggal_transfer = tanggal_transfer
    obj.tahap = tahap
    obj.tanggal_kegiatan = None
    obj.no_bukti = no_bukti
    obj.kode_bku = "BNU"
    obj.nama_bku = f"Terima Dana dari Pusat Tahap {tahap}"
    obj.metode_pembayaran = Transaksi.METODE_SIPLAH
    obj.pos_kas = Transaksi.POS_BANK
    obj.jenis_mutasi = Transaksi.JENIS_DANA_PUSAT
    obj.kode_rekening = ""
    obj.uraian = _uraian_terima_dana(tahap, keterangan)
    obj.saldo = jumlah
    obj.kelompok = None
    obj.pasangan = None
    obj.rapbs_periode = None
    obj.rapbs_arkas_id = ""
    obj.uraian_rapbs = ""
    obj.program = ""
    obj.sub_program = ""
    obj.sub_kegiatan = ""
    obj.teks_bend26 = ""
    obj.bkp_rek = ""
    if instance is None:
        obj.dibuat_oleh = user if getattr(user, "is_authenticated", False) else None
    obj.save()

    catat_audit(
        user,
        "BKU_TERIMA_DANA",
        "Transaksi",
        obj.pk,
        f"Terima Dana dari Pusat Tahap {tahap} {format_rupiah(jumlah)} {tanggal:%d-%m-%Y}",
        {
            "tahun": tahun,
            "bulan": bulan,
            "sumber": sumber.id,
            "tahap": tahap,
            "tanggal_transfer": tanggal_transfer.isoformat(),
            "saldo": jumlah,
        },
    )
    return obj


def simpan_transfer_kas(
    tahun: int,
    bulan: int,
    sumber: SumberDana,
    tanggal: date,
    jumlah: int,
    no_bukti: str,
    user=None,
) -> tuple[Transaksi, Transaksi]:
    """Tarik Tunai: keluar dari Bank (BPU) + masuk ke Kas Tunai (BNU) sekaligus."""
    jumlah = int(jumlah or 0)
    if jumlah <= 0:
        raise ValueError("Nilai Tarik Tunai harus lebih dari 0.")
    if tanggal.year != tahun or tanggal.month != bulan:
        raise ValueError("Tanggal Tarik Tunai harus berada pada bulan BKU yang dipilih.")
    periode = PeriodeBKU.objects.select_for_update().filter(tahun=tahun, bulan=bulan).first()
    if periode is None or periode.status != PeriodeBKU.STATUS_BUKA:
        raise ValueError("Bulan BKU tidak aktif. Tarik Tunai hanya bisa dicatat pada bulan aktif.")
    awal = saldo_awal_efektif(tahun, bulan, sumber.id)
    if not awal["ada"]:
        raise ValueError("Isi saldo awal bulan ini terlebih dahulu sebelum mencatat Tarik Tunai.")
    validasi_tarik_tunai_setelah_dana(tahun, sumber.id, tanggal)
    no_bukti = (no_bukti or "").strip()
    kandidat = [
        {
            "tanggal": tanggal,
            "kode_bku": "BPU",
            "pos_kas": Transaksi.POS_BANK,
            "saldo": jumlah,
            "order": 1,
        },
        {
            "tanggal": tanggal,
            "kode_bku": "BNU",
            "pos_kas": Transaksi.POS_TUNAI,
            "saldo": jumlah,
            "order": 2,
        },
    ]
    validasi_saldo_bku(tahun, bulan, sumber.id, tambahan=kandidat)
    pelaku = _user_audit(user)
    with transaction.atomic():
        keluar = Transaksi.objects.create(
            asal=Transaksi.ASAL_LOKAL,
            ada_di_arkas=True,
            tahun=tahun,
            sumber_dana=sumber,
            tanggal=tanggal,
            no_bukti=no_bukti,
            kode_bku="BPU",
            nama_bku="Tarik Tunai",
            metode_pembayaran=Transaksi.METODE_TUNAI,
            kode_rekening="",
            uraian="Tarik Tunai",
            saldo=jumlah,
            pos_kas=Transaksi.POS_BANK,
            jenis_mutasi=Transaksi.JENIS_TRANSFER,
            kelompok=None,
            dibuat_oleh=pelaku,
        )
        masuk = Transaksi.objects.create(
            asal=Transaksi.ASAL_LOKAL,
            ada_di_arkas=True,
            tahun=tahun,
            sumber_dana=sumber,
            tanggal=tanggal,
            no_bukti=no_bukti,
            kode_bku="BNU",
            nama_bku="Pergeseran Uang di Bank",
            metode_pembayaran=Transaksi.METODE_TUNAI,
            kode_rekening="",
            uraian="Pergeseran Uang di Bank",
            saldo=jumlah,
            pos_kas=Transaksi.POS_TUNAI,
            jenis_mutasi=Transaksi.JENIS_TRANSFER,
            kelompok=None,
            pasangan=keluar,
            dibuat_oleh=pelaku,
        )
        keluar.pasangan = masuk
        keluar.save(update_fields=["pasangan", "diperbarui_pada"])
    catat_audit(
        user,
        "BKU_TRANSFER",
        "Transaksi",
        keluar.pk,
        f"Tarik Tunai {format_rupiah(jumlah)} {tanggal:%d-%m-%Y}",
        {"keluar": keluar.pk, "masuk": masuk.pk, "jumlah": jumlah},
    )
    return keluar, masuk


def _pasangan_transfer(trx: Transaksi) -> tuple[Transaksi, Transaksi]:
    if trx.pasangan_id:
        a, b = trx, trx.pasangan
    else:
        balik = Transaksi.objects.filter(pasangan=trx).first()
        if balik is None:
            raise ValueError("Pasangan transaksi transfer tidak ditemukan.")
        a, b = trx, balik
    keluar, masuk = (a, b) if a.pos_kas == Transaksi.POS_BANK else (b, a)
    return keluar, masuk


def ubah_transfer_kas(trx: Transaksi, tanggal: date, jumlah: int, no_bukti: str, user=None) -> tuple[Transaksi, Transaksi]:
    jumlah = int(jumlah or 0)
    if jumlah <= 0:
        raise ValueError("Nilai Tarik Tunai harus lebih dari 0.")
    if tanggal.year != trx.tahun or tanggal.month != trx.bulan:
        raise ValueError("Tanggal Tarik Tunai harus berada pada bulan BKU yang sama.")
    keluar, masuk = _pasangan_transfer(trx)
    awal = saldo_awal_efektif(trx.tahun, trx.bulan, trx.sumber_dana_id)
    if not awal["ada"]:
        raise ValueError("Saldo awal bulan ini belum diisi.")
    validasi_tarik_tunai_setelah_dana(trx.tahun, trx.sumber_dana_id, tanggal)
    kandidat = [
        {
            "pk": keluar.pk,
            "tanggal": tanggal,
            "kode_bku": "BPU",
            "pos_kas": Transaksi.POS_BANK,
            "saldo": jumlah,
            "order": 1,
        },
        {
            "pk": masuk.pk,
            "tanggal": tanggal,
            "kode_bku": "BNU",
            "pos_kas": Transaksi.POS_TUNAI,
            "saldo": jumlah,
            "order": 2,
        },
    ]
    validasi_saldo_bku(
        trx.tahun, trx.bulan, trx.sumber_dana_id,
        tambahan=kandidat, kecuali_ids=[keluar.pk, masuk.pk],
    )
    no_bukti = (no_bukti or "").strip()
    with transaction.atomic():
        keluar.tanggal = tanggal
        keluar.no_bukti = no_bukti
        keluar.saldo = jumlah
        keluar.save(update_fields=["tanggal", "no_bukti", "saldo", "diperbarui_pada"])
        masuk.tanggal = tanggal
        masuk.no_bukti = no_bukti
        masuk.saldo = jumlah
        masuk.save(update_fields=["tanggal", "no_bukti", "saldo", "diperbarui_pada"])
    catat_audit(
        user,
        "BKU_TRANSFER_UBAH",
        "Transaksi",
        keluar.pk,
        f"Ubah Tarik Tunai {format_rupiah(jumlah)} {tanggal:%d-%m-%Y}",
        {"keluar": keluar.pk, "masuk": masuk.pk, "jumlah": jumlah},
    )
    return keluar, masuk


def validasi_hapus_transaksi(trx: Transaksi) -> list[int]:
    """Kembalikan daftar id yang akan dihapus (termasuk pasangan) setelah cek saldo."""
    ids = [trx.pk]
    if trx.pasangan_id:
        ids.append(trx.pasangan_id)
    ids += list(Transaksi.objects.filter(pasangan=trx).values_list("pk", flat=True))
    ids = sorted(set(ids))
    if trx.jenis_mutasi == Transaksi.JENIS_DANA_PUSAT:
        tgl_dana = _tanggal_dana_pusat_pertama(
            trx.tahun, trx.sumber_dana_id, kecuali_ids=ids
        )
        tgl_tarik = _tanggal_tarik_tunai_pertama(trx.tahun, trx.sumber_dana_id)
        if tgl_tarik is not None and (tgl_dana is None or tgl_tarik < tgl_dana):
            raise ValueError(
                f"Tidak dapat menghapus Terima Dana dari Pusat karena sudah ada Tarik Tunai tanggal "
                f"{tgl_tarik:%d-%m-%Y} yang akan menjadi sebelum dana diterima. "
                "Hapus/perbaiki Tarik Tunai terlebih dahulu."
            )
    validasi_saldo_bku(
        trx.tahun, trx.bulan, trx.sumber_dana_id, kecuali_ids=ids
    )
    return ids


def tutup_buku(tahun: int, bulan: int, user=None) -> tuple[PeriodeBKU, PeriodeBKU | None]:
    """Tutup buku bulan aktif: simpan snapshot saldo Bank/Tunai & aktifkan bulan berikutnya."""
    pelaku = _user_audit(user)
    with transaction.atomic():
        target = PeriodeBKU.objects.select_for_update().get(tahun=tahun, bulan=bulan)
        if target.status != PeriodeBKU.STATUS_BUKA:
            raise ValueError("Hanya bulan yang sedang aktif yang dapat ditutup buku.")

        # Sumber dana yang wajib ditutup: yang punya saldo awal atau transaksi di bulan ini.
        sumber_ids = set(
            SaldoAwalBulanan.objects.filter(tahun=tahun, bulan=bulan).values_list("sumber_dana_id", flat=True)
        )
        sumber_ids |= set(
            Transaksi.objects.filter(tahun=tahun, tanggal__year=tahun, tanggal__month=bulan)
            .exclude(sumber_dana__isnull=True)
            .values_list("sumber_dana_id", flat=True)
        )
        if not sumber_ids:
            sumber_ids = set(
                AnggaranVersi.objects.filter(tahun=tahun, is_terkini=True, dihapus_di_arkas=False)
                .exclude(sumber_dana__isnull=True)
                .values_list("sumber_dana_id", flat=True)
            )
        if not sumber_ids:
            raise ValueError("Belum ada sumber dana/saldo awal pada bulan ini yang dapat ditutup buku.")

        profil = ProfilSekolah.objects.filter(pk=1).first()
        penjab = penjab_untuk_tahun(tahun)
        tanggal_tutup = date(tahun, bulan, calendar.monthrange(tahun, bulan)[1])
        rekap_penutupan: dict[int, dict[str, Any]] = {}
        for sid in sorted(sumber_ids):
            sumber = SumberDana.objects.get(pk=sid)
            awal = saldo_awal_efektif(tahun, bulan, sid)
            if not awal["ada"]:
                raise ValueError(
                    f"Saldo awal {BULAN_ID[bulan - 1]} {tahun} untuk sumber dana {sumber.nama} belum diisi. "
                    "Isi saldo awal Bank & Tunai terlebih dahulu sebelum tutup buku."
                )
            hasil = _hitung_baris(tahun, bulan, sid, awal["bank"], awal["tunai"], strict=True)
            PenutupanBKU.objects.update_or_create(
                tahun=tahun,
                bulan=bulan,
                sumber_dana=sumber,
                defaults={
                    "tanggal_tutup": tanggal_tutup,
                    "tempat": (profil.tempat_ttd if profil else "") or "",
                    "saldo_bank": hasil["saldo_bank"],
                    "saldo_tunai": hasil["saldo_tunai"],
                    "total_saldo": hasil["saldo_akhir"],
                    "total_penerimaan": hasil["total_penerimaan"],
                    "total_pengeluaran": hasil["total_pengeluaran"],
                    "nama_kepsek": (penjab.nama_kepsek if penjab else "") or "",
                    "nip_kepsek": (penjab.nip_kepsek if penjab else "") or "",
                    "nama_bendahara": (penjab.nama_bendahara if penjab else "") or "",
                    "nip_bendahara": (penjab.nip_bendahara if penjab else "") or "",
                    "ditutup_oleh": pelaku,
                },
            )
            rekap_penutupan[sid] = hasil

        now = dj_tz.now()
        target.status = PeriodeBKU.STATUS_TUTUP
        target.ditutup_pada = now
        target.ditutup_oleh = pelaku
        target.save(update_fields=["status", "ditutup_pada", "ditutup_oleh"])

        # Pastikan tidak ada bulan lain yang masih BUKA.
        lain = list(
            PeriodeBKU.objects.select_for_update()
            .filter(tahun=tahun, status=PeriodeBKU.STATUS_BUKA)
            .exclude(pk=target.pk)
        )
        for p in lain:
            p.status = PeriodeBKU.STATUS_TUTUP
            p.ditutup_pada = p.ditutup_pada or now
            p.ditutup_oleh = p.ditutup_oleh or pelaku
            p.save(update_fields=["status", "ditutup_pada", "ditutup_oleh"])

        berikut = None
        if bulan < 12:
            berikut = PeriodeBKU.objects.select_for_update().get(tahun=tahun, bulan=bulan + 1)
            berikut.status = PeriodeBKU.STATUS_BUKA
            berikut.dibuka_pada = now
            berikut.dibuka_oleh = pelaku
            berikut.ditutup_pada = None
            berikut.ditutup_oleh = None
            berikut.save(
                update_fields=["status", "dibuka_pada", "dibuka_oleh", "ditutup_pada", "ditutup_oleh"]
            )
            # Saldo awal bulan berikutnya otomatis = saldo akhir penutupan bulan ini.
            for sid, hasil in rekap_penutupan.items():
                SaldoAwalBulanan.objects.update_or_create(
                    tahun=tahun,
                    bulan=bulan + 1,
                    sumber_dana_id=sid,
                    defaults={
                        "saldo_bank": hasil["saldo_bank"],
                        "saldo_tunai": hasil["saldo_tunai"],
                        "asal": SaldoAwalBulanan.ASAL_OTOMATIS,
                        "diisi_oleh": pelaku,
                    },
                )
        return target, berikut


def buka_kembali(tahun: int, bulan: int, user=None) -> tuple[PeriodeBKU, list[PeriodeBKU]]:
    """Buka kembali bulan yang sudah ditutup; invalidasi penutupan bulan ini & sesudahnya."""
    pelaku = _user_audit(user)
    with transaction.atomic():
        target = PeriodeBKU.objects.select_for_update().get(tahun=tahun, bulan=bulan)
        if target.status == PeriodeBKU.STATUS_BUKA:
            return target, []
        if target.status != PeriodeBKU.STATUS_TUTUP:
            raise ValueError(
                "Bulan ini belum pernah dibuka. Selesaikan tutup buku bulan sebelumnya untuk membukanya."
            )
        if not PenutupanBKU.objects.filter(tahun=tahun, bulan=bulan).exists():
            nama = BULAN_ID[bulan - 1] if 1 <= bulan <= 12 else str(bulan)
            raise ValueError(
                f"Bulan {nama} {tahun} belum ditutup buku / snapshot penutupannya sudah tidak valid. "
                "Tutup buku bulan sebelumnya terlebih dahulu agar bulan ini terbuka otomatis."
            )
        now = dj_tz.now()
        nonaktif = list(
            PeriodeBKU.objects.select_for_update()
            .filter(tahun=tahun, status=PeriodeBKU.STATUS_BUKA)
            .exclude(pk=target.pk)
            .order_by("bulan")
        )
        for p in nonaktif:
            p.status = PeriodeBKU.STATUS_TUTUP
            p.ditutup_pada = now
            p.ditutup_oleh = pelaku
            p.save(update_fields=["status", "ditutup_pada", "ditutup_oleh"])
        target.status = PeriodeBKU.STATUS_BUKA
        target.dibuka_pada = now
        target.dibuka_oleh = pelaku
        target.ditutup_pada = None
        target.ditutup_oleh = None
        target.save(
            update_fields=["status", "dibuka_pada", "dibuka_oleh", "ditutup_pada", "ditutup_oleh"]
        )
        # Snapshot penutupan bulan ini & bulan-bulan sesudahnya tidak lagi valid.
        PenutupanBKU.objects.filter(tahun=tahun, bulan__gte=bulan).delete()
        # Saldo awal otomatis bulan-bulan sesudahnya juga tidak valid; akan dibuat ulang saat tutup buku.
        SaldoAwalBulanan.objects.filter(
            tahun=tahun, bulan__gt=bulan, asal=SaldoAwalBulanan.ASAL_OTOMATIS
        ).delete()
        return target, nonaktif


def rekap_bulanan_tahun(tahun: int, sumber_dana_id: int | None = None) -> dict:
    """Rekap realisasi vs pagu anggaran (RAPBS bulanan) per bulan untuk satu tahun.

    Kriteria realisasi sama dengan ``rekap_tahun`` sehingga jumlah realisasi
    seluruh bulan = total realisasi tahunan di Dashboard.
    """
    periode_map = {p.bulan: p for p in PeriodeBKU.objects.filter(tahun=tahun)}
    qs = Transaksi.objects.filter(
        tahun=tahun,
        ada_di_arkas=True,
        kode_bku__in=KODE_BKU_REALISASI,
        jenis_mutasi__in=JENIS_REALISASI,
        saldo__gt=0,
        kelompok__isnull=False,
    )
    if sumber_dana_id:
        qs = qs.filter(sumber_dana_id=sumber_dana_id)
    agregat = {
        baris["bulan"]: baris
        for baris in qs.annotate(bulan=ExtractMonth("tanggal"))
        .values("bulan")
        .annotate(jumlah=Count("id"), total=Sum("saldo"))
    }

    # Pagu anggaran bulanan = jumlah RAPBS per bulan pada versi terkini,
    # dikelompokkan memakai pemetaan efektif (override lalu otomatis).
    versi_qs = AnggaranVersi.objects.filter(tahun=tahun, is_terkini=True, dihapus_di_arkas=False)
    if sumber_dana_id:
        versi_qs = versi_qs.filter(sumber_dana_id=sumber_dana_id)
    override_map = peta_kelompok_override()
    kelompok_by_kode = {k.kode: k for k in KelompokBelanja.objects.all()}
    pagu_per_bulan: dict[int, int] = defaultdict(int)
    for rp in RapbsPeriode.objects.filter(versi__in=versi_qs).only("bulan", "kode_rekening", "jumlah"):
        if kelompok_untuk_kode(rp.kode_rekening, override_map, kelompok_by_kode) is None:
            continue
        pagu_per_bulan[rp.bulan] += int(rp.jumlah or 0)

    hasil = []
    total_semua = 0
    jumlah_semua = 0
    total_pagu = 0
    for b in range(1, 13):
        a = agregat.get(b) or {}
        total = int(a.get("total") or 0)
        jumlah = int(a.get("jumlah") or 0)
        pagu = pagu_per_bulan.get(b, 0)
        total_semua += total
        jumlah_semua += jumlah
        total_pagu += pagu
        p = periode_map.get(b)
        hasil.append(
            {
                "bulan": b,
                "nama": BULAN_ID[b - 1],
                "status": p.status if p else PeriodeBKU.STATUS_BELUM,
                "status_label": p.get_status_display() if p else "Belum dibuka",
                "jumlah": jumlah,
                "total": total,
                "pagu": pagu,
                "sisa": pagu - total,
            }
        )
    return {
        "tahun": tahun,
        "baris": hasil,
        "total_pagu": total_pagu,
        "total_realisasi": total_semua,
        "total_sisa": total_pagu - total_semua,
        "total_transaksi": jumlah_semua,
    }


def rekap_pagu_kelompok(
    tahun: int,
    sumber_dana_id: int | None = None,
    bulan: int | None = None,
) -> dict[str, Any]:
    """Rekap 7 kelompok pagu anggaran vs realisasi bulanan/tahunan + rincian belanja.

    Kriteria realisasi sama dengan ``rekap_tahun`` (BNU/BPU, BELANJA/PENERIMAAN,
    saldo > 0, kelompok terpetakan). Kategori detail mengikuti pemetaan efektif
    kode rekening (override manual lalu aturan resmi ARKAS), sehingga selalu
    sinkron dengan kelompok pagu.

    - ``bulan=None``: pagu tahunan (PaguKelompok versi terkini), realisasi setahun.
    - ``bulan=1..12``: pagu tahunan tetap ditampilkan; ``pagu_bulan`` = RAPBS bulan
      terpilih; realisasi = bulan terpilih; ``realisasi_ytd`` = s.d. bulan terpilih;
      sisa & serapan dihitung terhadap pagu tahunan (sama dengan hard-block).
    """
    if bulan not in range(1, 13):
        bulan = None
    kelompok = list(KelompokBelanja.objects.all().order_by("urutan"))
    versi = versi_terkini_list(tahun, sumber_dana_id)
    override_map = peta_kelompok_override()
    kelompok_by_kode = {k.kode: k for k in kelompok}

    pagu_tahun_map: dict[int, int] = defaultdict(int)
    if versi:
        for baris in PaguKelompok.objects.filter(versi__in=versi).values("kelompok_id").annotate(
            total=Sum("pagu")
        ):
            pagu_tahun_map[baris["kelompok_id"]] += int(baris["total"] or 0)

    pagu_bulan_map: dict[int, int] = defaultdict(int)
    if bulan:
        for rp in RapbsPeriode.objects.filter(versi__in=versi, bulan=bulan).only(
            "kode_rekening", "jumlah"
        ):
            kel = kelompok_untuk_kode(rp.kode_rekening, override_map, kelompok_by_kode)
            if kel is None:
                continue
            pagu_bulan_map[kel.id] += int(rp.jumlah or 0)

    qs = Transaksi.objects.filter(
        tahun=tahun,
        ada_di_arkas=True,
        kode_bku__in=KODE_BKU_REALISASI,
        jenis_mutasi__in=JENIS_REALISASI,
        saldo__gt=0,
    ).select_related("kelompok", "sumber_dana", "rapbs_periode")
    if sumber_dana_id:
        qs = qs.filter(sumber_dana_id=sumber_dana_id)
    semua_trx = list(qs.order_by("tanggal", "id"))

    realisasi_map: dict[int, int] = defaultdict(int)
    ytd_map: dict[int, int] = defaultdict(int)
    rincian_map: dict[int, list[Transaksi]] = defaultdict(list)
    tanpa_kelompok: list[Transaksi] = []
    for trx in semua_trx:
        # Detail dikelompokkan memakai pemetaan efektif kode rekening agar Jasa
        # selalu masuk JASA, Pemeliharaan masuk PEMELIHARAAN, dst.
        kel = kelompok_untuk_kode(trx.kode_rekening, override_map, kelompok_by_kode) or trx.kelompok
        if kel is None:
            tanpa_kelompok.append(trx)
            continue
        m = trx.tanggal.month
        if bulan is None:
            realisasi_map[kel.id] += trx.saldo
            ytd_map[kel.id] += trx.saldo
            rincian_map[kel.id].append(trx)
        else:
            if m <= bulan:
                ytd_map[kel.id] += trx.saldo
            if m == bulan:
                realisasi_map[kel.id] += trx.saldo
                rincian_map[kel.id].append(trx)

    baris_rekap = []
    total_pagu = total_pagu_bulan = total_realisasi = total_ytd = 0
    total_item = 0
    for kel in kelompok:
        pagu_tahun = pagu_tahun_map.get(kel.id, 0)
        realisasi = realisasi_map.get(kel.id, 0)
        ytd = ytd_map.get(kel.id, 0)
        sisa = pagu_tahun - ytd
        if ytd > pagu_tahun:
            status = "melebihi"
        elif pagu_tahun > 0 and ytd == pagu_tahun:
            status = "habis"
        elif ytd == 0:
            status = "belum"
        else:
            status = "aman"
        persen = (
            round((ytd / pagu_tahun * 100), 1)
            if pagu_tahun > 0
            else (100.0 if ytd > 0 else 0.0)
        )
        rincian = rincian_map.get(kel.id, [])
        baris_rekap.append(
            {
                "kelompok": kel,
                "pagu_tahun": pagu_tahun,
                "pagu": pagu_tahun,
                "pagu_bulan": pagu_bulan_map.get(kel.id, 0) if bulan else None,
                "realisasi": realisasi,
                "realisasi_ytd": ytd,
                "sisa": sisa,
                "persen": persen,
                "status": status,
                "rincian": rincian,
                "jumlah_item": len(rincian),
            }
        )
        total_pagu += pagu_tahun
        if bulan:
            total_pagu_bulan += pagu_bulan_map.get(kel.id, 0)
        total_realisasi += realisasi
        total_ytd += ytd
        total_item += len(rincian)

    return {
        "tahun": tahun,
        "sumber_dana_id": sumber_dana_id,
        "bulan": bulan,
        "nama_bulan": BULAN_ID[bulan - 1] if bulan else "",
        "versi": versi,
        "baris": baris_rekap,
        "total_pagu": total_pagu,
        "total_pagu_bulan": total_pagu_bulan,
        "total_realisasi": total_realisasi,
        "total_realisasi_ytd": total_ytd,
        "total_sisa": total_pagu - total_ytd,
        "total_item": total_item,
        "persen_total": (
            round((total_ytd / total_pagu * 100), 1)
            if total_pagu > 0
            else (100.0 if total_ytd > 0 else 0.0)
        ),
        "ada_melebihi": any(b["status"] == "melebihi" for b in baris_rekap),
        "tanpa_kelompok": tanpa_kelompok,
        "jumlah_tanpa_kelompok": len(tanpa_kelompok),
        "total_tanpa_kelompok": sum(int(t.saldo or 0) for t in tanpa_kelompok),
    }


def pagu_kelompok_terkini(kelompok_id: int, tahun: int, sumber_dana_id: int | None) -> PaguKelompok | None:
    qs = PaguKelompok.objects.filter(
        kelompok_id=kelompok_id,
        versi__tahun=tahun,
        versi__is_terkini=True,
        versi__dihapus_di_arkas=False,
    ).select_related("versi", "kelompok")
    if sumber_dana_id:
        qs = qs.filter(versi__sumber_dana_id=sumber_dana_id)
    return qs.order_by("-versi__is_revisi").first()


def realisasi_berjalan(
    tahun: int,
    sumber_dana_id: int | None,
    kelompok_id: int,
    kecuali_pk: int | None = None,
) -> int:
    qs = Transaksi.objects.filter(
        tahun=tahun,
        kelompok_id=kelompok_id,
        ada_di_arkas=True,
        kode_bku__in=KODE_BKU_REALISASI,
        jenis_mutasi__in=JENIS_REALISASI,
        saldo__gt=0,
    )
    if sumber_dana_id:
        qs = qs.filter(sumber_dana_id=sumber_dana_id)
    else:
        qs = qs.filter(sumber_dana__isnull=True)
    if kecuali_pk:
        qs = qs.exclude(pk=kecuali_pk)
    return int(qs.aggregate(total=Sum("saldo"))["total"] or 0)


def _kunci_pagu(kelompok_id: int, tahun: int, sumber_dana_id: int | None) -> PaguKelompok | None:
    """SELECT ... FOR UPDATE pada baris pagu kelompok versi terkini."""
    qs = PaguKelompok.objects.select_for_update().filter(
        kelompok_id=kelompok_id,
        versi__tahun=tahun,
        versi__is_terkini=True,
        versi__dihapus_di_arkas=False,
    )
    if sumber_dana_id:
        qs = qs.filter(versi__sumber_dana_id=sumber_dana_id)
    else:
        qs = qs.filter(versi__sumber_dana__isnull=True)
    return qs.order_by("-versi__is_revisi").first()


# ---------------------------------------------------------------------------
# Hard-block: simpan transaksi
# ---------------------------------------------------------------------------
def periksa_dan_simpan_transaksi(
    data: dict[str, Any],
    user,
    instance: Transaksi | None = None,
) -> Transaksi:
    """Simpan transaksi (baru/ubah) dengan penguncian baris pagu & hard-block.

    Harus dipanggil di dalam `transaction.atomic()`.
    `data` berisi field: tahun, sumber_dana, tanggal, no_bukti, kode_bku, kode_rekening,
    uraian, saldo, kelompok, teks_bend26, bkp_rek.
    """
    tahun = int(data["tahun"])
    sumber = data.get("sumber_dana")
    kelompok = data.get("kelompok")
    rp = data.get("rapbs_periode")
    rp_row = getattr(rp, "perwakilan", rp) if rp is not None else None
    tanggal = data["tanggal"]
    tanggal_kegiatan = data.get("tanggal_kegiatan") or None
    if tanggal_kegiatan and tanggal and tanggal_kegiatan > tanggal:
        raise ValueError(
            "Tanggal kegiatan/transaksi nyata tidak boleh setelah tanggal pencatatan BKU."
        )
    saldo = int(data.get("saldo") or 0)
    kode_bku = (data.get("kode_bku") or "BPU").upper()

    metode = (data.get("metode_pembayaran") or "").strip().upper()
    if metode not in dict(Transaksi.METODE_PEMBAYARAN):
        raise ValueError("Kriteria pembayaran wajib dipilih: Tunai, SIPLah, atau Ekstrakurikuler.")
    jenis_default = Transaksi.JENIS_BELANJA if kode_bku == "BPU" else Transaksi.JENIS_PENERIMAAN
    jenis_mutasi = (data.get("jenis_mutasi") or jenis_default).strip().upper()
    if jenis_mutasi not in dict(Transaksi.JENIS_MUTASI):
        raise ValueError("Jenis mutasi BKU tidak dikenal.")
    if jenis_mutasi in (Transaksi.JENIS_TRANSFER, Transaksi.JENIS_DANA_PUSAT):
        raise ValueError(
            "Transaksi Tarik Tunai dan Terima Dana dari Pusat dicatat lewat menu khusus di Penatausahaan, bukan form ini."
        )
    pos_kas = pos_kas_dari_metode(metode)
    if jenis_mutasi == Transaksi.JENIS_SETORAN:
        rp = None
        rp_row = None
        kelompok = None
        if saldo <= 0:
            raise ValueError("Nilai setoran/pajak/SIPLah wajib lebih dari 0.")
        if not (data.get("uraian") or "").strip():
            raise ValueError("Uraian wajib diisi untuk setoran/pajak/SIPLah.")

    if tahun >= TAHUN_BKU_MULAI:
        periode = PeriodeBKU.objects.select_for_update().filter(tahun=tahun, bulan=tanggal.month).first()
        if periode is None:
            raise ValueError("Periode BKU bulan ini belum diinisialisasi.")
        if periode.status != PeriodeBKU.STATUS_BUKA:
            raise ValueError(
                "Bulan transaksi tidak aktif. Tambah BKU hanya bisa pada bulan aktif; "
                "bulan tertutup harus dibuka kembali terlebih dahulu."
            )
    if rp is not None:
        if rp.bulan > tanggal.month:
            raise ValueError("Rincian anggaran bulan ini tidak boleh dipakai untuk BKU bulan sebelumnya.")
        if rp.versi.tahun != tahun or (sumber and rp.versi.sumber_dana_id != sumber.id):
            raise ValueError("Rincian anggaran tidak sesuai tahun/sumber dana transaksi.")
        if tahun >= TAHUN_BKU_MULAI and not (rp_row.versi.is_terkini and not rp_row.versi.dihapus_di_arkas):
            raise ValueError(
                f"RAPBS yang dipilih berasal dari versi {rp_row.versi.label_versi} yang sudah tidak aktif. "
                "Muat ulang formulir lalu pilih anggaran induk dari versi aktif."
            )
    # Kelompok selalu disinkronkan dengan pemetaan efektif kode rekening (override
    # manual lalu aturan resmi ARKAS). Jasa tidak bisa masuk Pemeliharaan hanya
    # karena pilihan kelompok manual atau uraian bebas.
    if jenis_mutasi != Transaksi.JENIS_SETORAN:
        kode_acuan = (
            rp.kode_rekening if rp is not None else (data.get("kode_rekening") or "")
        ).strip()
        if kode_acuan:
            kel_efektif = kelompok_untuk_kode(kode_acuan)
            if kel_efektif is not None:
                kelompok = kel_efektif
    if rp is not None and kode_bku == "BPU" and kelompok is None:
        raise ValueError("Rincian anggaran ini belum terpetakan ke kelompok pagu.")

    # Pajak dipungut: dihitung otomatis dari kode rekening & nilai bruto, kecuali
    # mode manual (pajak_otomatis=False). Tidak mengurangi saldo/pagu.
    kode_pajak = (rp.kode_rekening if rp is not None else (data.get("kode_rekening") or "")).strip()
    pajak_otomatis = bool(data.get("pajak_otomatis", True))
    if kode_bku == "BPU" and jenis_mutasi == Transaksi.JENIS_BELANJA and saldo > 0:
        if pajak_otomatis:
            nilai_pajak = hitung_pajak_otomatis(kode_pajak, saldo)
        else:
            nilai_pajak = {field: int(data.get(field) or 0) for field in PAJAK_FIELDS}
            if any(v < 0 for v in nilai_pajak.values()):
                raise ValueError("Nominal pajak tidak boleh negatif.")
            total = total_pajak(nilai_pajak)
            if total > saldo:
                raise ValueError(
                    f"Total pajak Rp {format_rupiah(total)} tidak boleh melebihi nilai transaksi "
                    f"Rp {format_rupiah(saldo)}."
                )
    else:
        pajak_otomatis = False
        nilai_pajak = {field: 0 for field in PAJAK_FIELDS}
    if rp is not None and kode_bku == "BPU" and saldo > 0:
        anggaran_induk = int(rp.jumlah or 0)
        if not isinstance(rp, IndukRapbsBulanan):
            total_induk = RapbsPeriode.objects.filter(
                versi=rp.versi, bulan=rp.bulan, kode_rekening=rp.kode_rekening
            ).aggregate(total=Sum("jumlah"))["total"]
            anggaran_induk = int(total_induk or anggaran_induk)
        terpakai_induk = realisasi_induk_rapbs(
            tahun,
            sumber.id if sumber else None,
            rp.bulan,
            rp.kode_rekening,
            kecuali_pk=instance.pk if instance else None,
        )
        sisa_induk = anggaran_induk - terpakai_induk
        if saldo > sisa_induk:
            nama_bulan = BULAN_ID[rp.bulan - 1] if 1 <= rp.bulan <= 12 else str(rp.bulan)
            raise ValueError(
                f"Anggaran induk {rp.kode_rekening} bulan {nama_bulan} tidak cukup: "
                f"anggaran {format_rupiah(anggaran_induk)}, terpakai {format_rupiah(terpakai_induk)}, "
                f"sisa {format_rupiah(max(sisa_induk, 0))}, transaksi {format_rupiah(saldo)}. "
                "Simpan diblokir agar tidak terjadi pengeluaran ganda."
            )

    obj = instance or Transaksi(asal=Transaksi.ASAL_LOKAL)
    obj.tanggal = tanggal
    obj.tanggal_kegiatan = tanggal_kegiatan
    if instance is None:
        obj.asal = Transaksi.ASAL_LOKAL
        obj.ada_di_arkas = True

    dihitung = (
        bool(kelompok)
        and kode_bku in KODE_BKU_REALISASI
        and jenis_mutasi in JENIS_REALISASI
        and saldo > 0
    )

    rincian_pagu = None
    if dihitung:
        pagu_row = _kunci_pagu(kelompok.id, tahun, sumber.id if sumber else None)
        pagu = int(pagu_row.pagu) if pagu_row else 0
        terpakai = realisasi_berjalan(tahun, sumber.id if sumber else None, kelompok.id, kecuali_pk=obj.pk)
        total_baru = terpakai + saldo
        if total_baru > pagu:
            sisa = pagu - terpakai
            rincian_pagu = {
                "kelompok": kelompok.nama,
                "tahun": tahun,
                "pagu": pagu,
                "terpakai": terpakai,
                "sisa": sisa,
                "saldo": saldo,
                "total_baru": total_baru,
                "kelebihan": total_baru - pagu,
            }
            raise PaguTerlampaui(
                f"Realisasi {kelompok.nama} akan melebihi pagu: terpakai {format_rupiah(terpakai)} + "
                f"transaksi {format_rupiah(saldo)} = {format_rupiah(total_baru)}, sedangkan pagu "
                f"{format_rupiah(pagu)} (sisa {format_rupiah(sisa)}). Simpan diblokir.",
                rincian_pagu,
            )

    obj.tahun = tahun
    obj.sumber_dana = sumber
    obj.no_bukti = (data.get("no_bukti") or "").strip()
    obj.kode_bku = kode_bku
    if data.get("nama_bku"):
        obj.nama_bku = data.get("nama_bku")
    elif jenis_mutasi == Transaksi.JENIS_SETORAN:
        obj.nama_bku = "Setor Pajak/SIPLah" if kode_bku == "BPU" else "Terima Pajak/SIPLah"
    else:
        obj.nama_bku = "Kas Keluar" if kode_bku == "BPU" else "Terima Dana"
    obj.metode_pembayaran = metode
    obj.pos_kas = pos_kas
    obj.jenis_mutasi = jenis_mutasi
    if rp is not None:
        obj.kode_rekening = (rp.kode_rekening or "").strip()
        obj.uraian = (data.get("uraian") or rp.uraian or "").strip()
        obj.rapbs_periode = rp_row
        obj.rapbs_bulan = int(rp.bulan if rp.bulan is not None else rp_row.bulan)
        obj.versi = rp_row.versi
        obj.rapbs_arkas_id = rp_row.rapbs_arkas_id
        obj.uraian_rapbs = rp.uraian
        obj.program = rp.program
        obj.sub_program = rp.sub_program
        obj.sub_kegiatan = rp.sub_kegiatan
    else:
        obj.kode_rekening = (data.get("kode_rekening") or "").strip()
        obj.uraian = (data.get("uraian") or "").strip()
        obj.rapbs_periode = None
        obj.rapbs_bulan = None
        obj.rapbs_arkas_id = ""
        obj.uraian_rapbs = ""
        obj.program = ""
        obj.sub_program = ""
        obj.sub_kegiatan = ""
    obj.saldo = saldo
    obj.kelompok = kelompok
    obj.pajak_otomatis = pajak_otomatis
    for field, nilai in nilai_pajak.items():
        setattr(obj, field, int(nilai))
    obj.teks_bend26 = data.get("teks_bend26") or ""
    obj.bkp_rek = (data.get("bkp_rek") or "").strip()
    if instance is None:
        obj.dibuat_oleh = user if getattr(user, "is_authenticated", False) else None
    if tahun >= TAHUN_BKU_MULAI:
        validasi_saldo_bku(
            tahun,
            tanggal.month,
            sumber.id if sumber else None,
            tambahan=[
                {
                    "pk": obj.pk,
                    "tanggal": tanggal,
                    "kode_bku": kode_bku,
                    "pos_kas": pos_kas,
                    "saldo": saldo,
                }
            ],
            kecuali_ids=[obj.pk] if obj.pk else None,
        )
    obj.save()

    catat_audit(
        user,
        "TRANSAKSI_SIMPAN" if instance is None else "TRANSAKSI_UBAH",
        "Transaksi",
        obj.pk,
        f"{obj.no_bukti} {obj.uraian[:60]} saldo {format_rupiah(obj.saldo)}",
        {
            "tahun": tahun,
            "kelompok": kelompok.kode if kelompok else "",
            "saldo": saldo,
            "metode_pembayaran": obj.metode_pembayaran,
            "pos_kas": obj.pos_kas,
            "jenis_mutasi": obj.jenis_mutasi,
            "tanggal_kegiatan": tanggal_kegiatan.isoformat() if tanggal_kegiatan else "",
            "rapbs_periode": getattr(rp, "kunci", None) or (rp.arkas_id if rp else ""),
            "rapbs_periode_arkas": rp_row.arkas_id if rp is not None else "",
            "rapbs_bulan": obj.rapbs_bulan,
            "versi_anggaran": obj.versi.label_versi if obj.versi_id else "",
            "pagu_dicek": rincian_pagu,
            "pajak_otomatis": obj.pajak_otomatis,
            "pajak": {field: int(getattr(obj, field) or 0) for field in PAJAK_FIELDS},
            "pajak_total": obj.pajak_total,
        },
    )
    return obj


# ---------------------------------------------------------------------------
# Hard-block: ubah / hapus override mapping kode rekening
# ---------------------------------------------------------------------------
def _terapkan_mapping_baru(
    kode_rekening: str,
    kelompok_baru: KelompokBelanja | None,
    user,
    simpan_override: bool = True,
) -> None:
    """Ubah pemetaan satu kode rekening dengan row lock + hard-block (harus di dalam atomic).

    `simpan_override=False` dipakai saat menghapus override: transaksi dikembalikan ke
    kelompok otomatis tanpa menyimpan baris override baru.
    """
    kode_rekening = (kode_rekening or "").strip()
    if not kode_rekening:
        raise ValueError("Kode rekening kosong.")

    trx_terdampak = list(
        Transaksi.objects.filter(
            kode_rekening=kode_rekening,
            ada_di_arkas=True,
            jenis_mutasi__in=JENIS_REALISASI,
        ).select_related("kelompok", "sumber_dana")
    )
    dihitung = [t for t in trx_terdampak if t.kode_bku in KODE_BKU_REALISASI and (t.saldo or 0) > 0]

    # Kunci baris pagu yang relevan (urut deterministik supaya tidak deadlock)
    pasangan = sorted({(t.tahun, t.sumber_dana_id) for t in dihitung}, key=lambda x: (x[0], x[1] or 0))
    kunci_grup: dict[tuple[int, int | None, int], PaguKelompok | None] = {}
    for tahun, sid in pasangan:
        for kel in KelompokBelanja.objects.all().order_by("id"):
            if kelompok_baru is None or kel.id == kelompok_baru.id or any(
                t.kelompok_id == kel.id and t.tahun == tahun and t.sumber_dana_id == sid for t in dihitung
            ):
                kunci_grup[(tahun, sid, kel.id)] = _kunci_pagu(kel.id, tahun, sid)

    # Hitung realisasi sesudah perubahan per (tahun, sumber, kelompok)
    delta: dict[tuple[int, int | None, int], int] = defaultdict(int)
    for t in dihitung:
        if t.kelompok_id:
            delta[(t.tahun, t.sumber_dana_id, t.kelompok_id)] -= int(t.saldo)
        if kelompok_baru is not None:
            delta[(t.tahun, t.sumber_dana_id, kelompok_baru.id)] += int(t.saldo)

    for (tahun, sid, kel_id), perubahan in delta.items():
        if perubahan <= 0:
            continue
        pagu_row = kunci_grup.get((tahun, sid, kel_id))
        if pagu_row is None and (tahun, sid, kel_id) in kunci_grup:
            pagu_row = kunci_grup[(tahun, sid, kel_id)]
        if pagu_row is None:
            pagu_row = _kunci_pagu(kel_id, tahun, sid)
        pagu = int(pagu_row.pagu) if pagu_row else 0
        terpakai = realisasi_berjalan(tahun, sid, kel_id)
        total_baru = terpakai + perubahan
        if total_baru > pagu:
            nama_kel = KelompokBelanja.objects.get(pk=kel_id).nama
            rincian = {
                "kelompok": nama_kel,
                "tahun": tahun,
                "pagu": pagu,
                "terpakai": terpakai,
                "perubahan": perubahan,
                "total_baru": total_baru,
                "kelebihan": total_baru - pagu,
            }
            raise PaguTerlampaui(
                f"Perubahan mapping {kode_rekening} ke {nama_kel} ditolak: realisasi tahun {tahun} menjadi "
                f"{format_rupiah(total_baru)} melebihi pagu {format_rupiah(pagu)} (kelebihan "
                f"{format_rupiah(total_baru - pagu)}). Simpan diblokir.",
                rincian,
            )

    # Lolos pemeriksaan: simpan/hapus override & perbarui transaksi
    MappingRekening.objects.filter(kode_rekening=kode_rekening).delete()
    if simpan_override and kelompok_baru is not None:
        MappingRekening.objects.create(
            kode_rekening=kode_rekening,
            kelompok=kelompok_baru,
            diubah_oleh=user if getattr(user, "is_authenticated", False) else None,
            catatan="Override manual",
        )
    Transaksi.objects.filter(kode_rekening=kode_rekening, jenis_mutasi__in=JENIS_REALISASI).update(
        kelompok=kelompok_baru
    )

    catat_audit(
        user,
        "MAPPING_UBAH",
        "MappingRekening",
        kode_rekening,
        f"Mapping {kode_rekening} -> {kelompok_baru.nama if kelompok_baru else 'otomatis'}",
        {"kelompok": kelompok_baru.kode if kelompok_baru else None, "transaksi_terdampak": len(trx_terdampak)},
    )


def ubah_mapping(kode_rekening: str, kelompok: KelompokBelanja, user) -> None:
    with transaction.atomic():
        _terapkan_mapping_baru(kode_rekening, kelompok, user)


def hapus_mapping(kode_rekening: str, user) -> None:
    kode = (kode_rekening or "").strip()
    kode_auto = kelompok_otomatis(kode)
    kelompok_baru = KelompokBelanja.objects.filter(kode=kode_auto).first() if kode_auto else None
    with transaction.atomic():
        _terapkan_mapping_baru(kode, kelompok_baru, user, simpan_override=False)
        catat_audit(user, "MAPPING_HAPUS", "MappingRekening", kode, f"Override mapping {kode} dihapus (kembali ke aturan otomatis).", {})


# ---------------------------------------------------------------------------
# Data cetak BEND26
# ---------------------------------------------------------------------------
def bersihkan_uraian(teks: str | None) -> str:
    t = " ".join((teks or "").replace("\r", " ").replace("\n", " ").split())
    return t.strip().rstrip("-–—").strip()


LAMPIRAN_BEND26 = {
    Transaksi.METODE_TUNAI: "(Nota Terlampir)",
    Transaksi.METODE_SIPLAH: "(Surat Pesanan Terlampir)",
    Transaksi.METODE_EKSTRAKURIKULER: "(Daftar Penerimaan Terlampir)",
}


def lampiran_bend26(trx: Transaksi) -> str:
    """Keterangan lampiran BEND26 sesuai kriteria pembayaran transaksi."""
    return LAMPIRAN_BEND26.get(trx.metode_pembayaran, LAMPIRAN_BEND26[Transaksi.METODE_TUNAI])


def _terapkan_lampiran_bend26(teks: str, lampiran: str) -> str:
    """Pastikan teks BEND26 (termasuk teks khusus) memakai lampiran sesuai kriteria."""
    hasil = (teks or "").strip()
    for penanda in LAMPIRAN_BEND26.values():
        if penanda != lampiran:
            hasil = hasil.replace(penanda, lampiran)
    if lampiran not in hasil:
        hasil = f"{hasil} {lampiran}".strip()
    return hasil


def teks_bend26_default(trx: Transaksi, profil: ProfilSekolah) -> str:
    bagian: list[str] = []
    uraian = bersihkan_uraian(trx.uraian)
    if uraian:
        bagian.append(uraian)
    if trx.uraian_rapbs:
        bagian.append(f"dalam rangka {bersihkan_uraian(trx.uraian_rapbs)}")
    if trx.sub_program:
        bagian.append(f"sub program {trx.sub_program}" + (f" ({trx.program})" if trx.program else ""))
    bagian.append(
        f"{nama_singkat_sekolah(profil.nama)} pada tanggal {format_tanggal_panjang(trx.tanggal_nyata)}"
    )
    bagian.append(
        f"Sub Kegiatan {profil.sub_kegiatan} Kegiatan {profil.kegiatan} Tahun Anggaran {trx.tahun}."
    )
    bagian.append(lampiran_bend26(trx))
    return " ".join(bagian)


def data_slip_bend26(trx: Transaksi, profil: ProfilSekolah, penjab: PenjabTahun | None) -> dict[str, Any]:
    teks = (trx.teks_bend26 or "").strip() or teks_bend26_default(trx, profil)
    teks = _terapkan_lampiran_bend26(teks, lampiran_bend26(trx))
    nama_kepsek = (penjab.nama_kepsek if penjab else "") or ""
    nip_kepsek = (penjab.nip_kepsek if penjab else "") or ""
    nama_bendahara = (penjab.nama_bendahara if penjab else "") or ""
    nip_bendahara = (penjab.nip_bendahara if penjab else "") or ""
    terima_dari = f"Bendahara {profil.nama} {profil.kecamatan}".strip()
    bendahara_ttd = f"Bendahara {nama_singkat_sekolah(profil.nama)}".strip()
    return {
        "trx": trx,
        "lembar": profil.label_lembar or "I/II",
        "terima_dari": terima_dari,
        "terbilang": f"#  {terbilang_rupiah(trx.saldo)}  #",
        "teks": teks,
        "rupiah": format_rupiah_sen(trx.saldo),
        "tempat": profil.tempat_ttd or "",
        "tanggal_panjang": format_tanggal_panjang(trx.tanggal),
        "tanggal_pendek": format_tanggal_pendek(trx.tanggal),
        "tanggal_singkat": format_tanggal_singkat(trx.tanggal),
        "tanggal_kegiatan_panjang": format_tanggal_panjang(trx.tanggal_nyata),
        "no_bukti": trx.no_bukti or "-",
        "bkp_rek": trx.bkp_rek or trx.kode_rekening or "-",
        "metode_pembayaran": trx.metode_pembayaran,
        "metode_label": trx.get_metode_pembayaran_display(),
        "kepala_sekolah": nama_kepsek,
        "nip_kepsek": nip_kepsek,
        "bendahara": bendahara_ttd,
        "nama_bendahara": nama_bendahara,
        "nip_bendahara": nip_bendahara,
        "pajak": {
            "ppn": int(trx.pajak_ppn or 0),
            "pph21": int(trx.pajak_pph21 or 0),
            "pph22": int(trx.pajak_pph22 or 0),
            "pph23": int(trx.pajak_pph23 or 0),
            "phr": int(trx.pajak_pph4 or 0),
            "total": trx.pajak_total,
        },
    }


def penjab_untuk_tahun(tahun: int) -> PenjabTahun | None:
    return PenjabTahun.objects.filter(tahun=tahun).first()
