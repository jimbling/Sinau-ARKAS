"""Sinkronisasi read-only dari database ARKAS ke PostgreSQL arkas_bridge.

Alur:
  1. `mulai_sync(user)`  : salin snapshot ARKAS -> ekstrak -> bandingkan dengan DB lokal.
                           Bila ada perubahan, buat ImportBatch berstatus MENUNGGU_KONFIRMASI
                           (belum menulis data anggaran/transaksi). Bila sama, tandai
                           TIDAK_ADA_PERUBAHAN.
  2. `terapkan_batch(id)` : baca ulang snapshot ARKAS -> terapkan perubahan dalam satu transaksi
                           database (versi baru, pagu, RAPBS, transaksi, anomali, audit log).
"""
from __future__ import annotations

import hashlib
import json
import logging
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.utils import timezone as dj_tz

from .arkas_reader import ArkasError, buka_snapshot
from .mapping import (
    KELOMPOK_KODE,
    KELOMPOK_NAMA,
    format_rupiah,
    ke_int,
    kelompok_otomatis,
    parse_datetime,
    parse_tanggal,
    rapikan_nama_sekolah,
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
    ProfilSekolah,
    RapbsItem,
    RapbsPeriode,
    SumberDana,
    Transaksi,
    label_versi_dari,
)
from .services import TAHUN_BKU_MULAI
from .versi import data_versi_db, data_versi_snapshot, perbandingan_snapshot

log = logging.getLogger("bridge.sync")

JENIS_AWAL = "AWAL"
JENIS_PERUBAHAN = "PERUBAHAN"
JENIS_PERGESERAN = "PERGESERAN"


# ---------------------------------------------------------------------------
# Util
# ---------------------------------------------------------------------------
def _json_default(obj):
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, (datetime,)):
        return obj.isoformat()
    if isinstance(obj, (set, tuple)):
        return list(obj)
    return str(obj)


def _hash(obj: Any) -> str:
    teks = json.dumps(obj, sort_keys=True, ensure_ascii=False, default=_json_default)
    return hashlib.sha256(teks.encode("utf-8")).hexdigest()


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _iso(dt: datetime | None) -> str:
    return _aware(dt).isoformat() if dt else ""


def jenis_dan_nomor(is_revisi: int | None) -> tuple[str, int]:
    """AWAL (0), PERUBAHAN ke-N (kelipatan 100), PERGESERAN ke-N (selain itu).

    PERGESERAN dengan ``is_revisi`` >= 100 adalah pergeseran di atas versi
    PERUBAHAN (pita kelipatan 100), sesuai cara ARKAS mencatat revisi.
    """
    r = int(is_revisi or 0)
    if r <= 0:
        return JENIS_AWAL, 0
    if r % 100 == 0:
        return JENIS_PERUBAHAN, r // 100
    return JENIS_PERGESERAN, r % 100


def _pagu_kosong() -> dict[str, int]:
    return {k: 0 for k in KELOMPOK_KODE}


# ---------------------------------------------------------------------------
# Ekstraksi snapshot ARKAS
# ---------------------------------------------------------------------------
def _nama_wilayah(rows: list[dict], kode: str) -> dict[str, str]:
    """Telusuri rantai wilayah: kecamatan -> kabupaten -> provinsi."""
    by_kode = {r["kode_wilayah"]: r for r in rows}
    hasil = {"kecamatan": "", "kabupaten": "", "provinsi": "", "kode_wilayah": kode or ""}
    cur = by_kode.get(kode or "")
    tingkat = 0
    guard = 0
    while cur and guard < 8:
        guard += 1
        nama = (cur.get("nama") or "").strip()
        level = cur.get("id_level_wilayah")
        if tingkat == 0:
            hasil["kecamatan_raw"] = nama
        elif tingkat == 1 or level == 2:
            hasil["kabupaten"] = nama
        elif level == 1 or tingkat >= 2:
            hasil["provinsi"] = nama
        induk = cur.get("mst_kode_wilayah")
        if not induk or induk == "000000" or induk == cur.get("kode_wilayah"):
            break
        cur = by_kode.get(induk)
        tingkat += 1
    return hasil


def _rapikan_wilayah(info: dict[str, str]) -> dict[str, str]:
    def buang(teks: str, prefix: tuple[str, ...]) -> str:
        t = (teks or "").strip()
        for p in prefix:
            if t.lower().startswith(p.lower()):
                return t[len(p):].strip()
        return t

    kec_raw = info.get("kecamatan_raw", "")
    kec_nama = buang(kec_raw, ("Kec. ", "Kecamatan ", "Kapanewon ", "Distrik "))
    prov = buang(info.get("provinsi", ""), ("Prov. ", "Provinsi "))
    kab = buang(info.get("kabupaten", ""), ("Kab. ", "Kabupaten ", "Kota "))
    is_diy = "yogyakarta" in prov.lower()
    kec_label = f"{'Kapanewon' if is_diy else 'Kecamatan'} {kec_nama}".strip()
    return {
        "kecamatan": kec_label,
        "kabupaten": kab,
        "provinsi": prov,
    }


def ekstrak_arkas(snap) -> dict[str, Any]:
    """Baca tabel-tabel ARKAS yang diperlukan dari snapshot lalu normalisasi."""
    # --- sekolah & wilayah -------------------------------------------------
    sekolah_rows = snap.query("SELECT * FROM mst_sekolah WHERE ifnull(soft_delete,0)=0 LIMIT 1")
    sekolah_raw = sekolah_rows[0] if sekolah_rows else {}
    wilayah_rows = snap.query("SELECT kode_wilayah, mst_kode_wilayah, id_level_wilayah, nama FROM mst_wilayah")
    wilayah = _nama_wilayah(wilayah_rows, sekolah_raw.get("kode_wilayah") or "")
    wilayah_rapi = _rapikan_wilayah(wilayah)
    sekolah = {
        "arkas_id": sekolah_raw.get("sekolah_id") or "",
        "nama": rapikan_nama_sekolah(sekolah_raw.get("nama") or ""),
        "npsn": sekolah_raw.get("npsn") or "",
        "alamat": (sekolah_raw.get("alamat") or "").strip(),
        "telepon": sekolah_raw.get("telepon") or "",
        "kode_wilayah": sekolah_raw.get("kode_wilayah") or "",
        "kecamatan": wilayah_rapi["kecamatan"],
        "kabupaten": wilayah_rapi["kabupaten"],
        "provinsi": wilayah_rapi["provinsi"],
        "jumlah_siswa": ke_int(sekolah_raw.get("jumlah_siswa")),
        "kepsek": (sekolah_raw.get("kepsek") or "").strip(),
        "nip_kepsek": (sekolah_raw.get("nip_kepsek") or "").strip(),
    }

    # --- penjab per tahun (ambil baris terbaru per tahun) -------------------
    penjab_rows = snap.query(
        "SELECT * FROM sekolah_penjab WHERE ifnull(soft_delete,0)=0 ORDER BY tahun, tanggal_mulai"
    )
    penjab_per_tahun: dict[int, dict] = {}
    for r in penjab_rows:
        th = ke_int(r.get("tahun"))
        if th:
            penjab_per_tahun[th] = {
                "tahun": th,
                "arkas_id": r.get("id_penjab") or "",
                "tanggal_mulai": parse_tanggal(r.get("tanggal_mulai")),
                "tanggal_selesai": parse_tanggal(r.get("tanggal_selesai")),
                "nama_kepsek": (r.get("ks") or "").strip(),
                "nip_kepsek": (r.get("nip_ks") or "").strip(),
                "nama_bendahara": (r.get("bendahara") or "").strip(),
                "nip_bendahara": (r.get("nip_bendahara") or "").strip(),
                "nama_komite": (r.get("komite") or "").strip(),
                "nip_komite": (r.get("nip_komite") or "").strip(),
            }
    penjab = list(penjab_per_tahun.values())

    # --- sumber dana ---------------------------------------------------------
    sumber_rows = snap.query("SELECT id_ref_sumber_dana, kode, nama_sumber_dana FROM ref_sumber_dana")
    sumber: dict[int, dict] = {}
    for r in sumber_rows:
        sid = ke_int(r.get("id_ref_sumber_dana"))
        sumber[sid] = {
            "arkas_id": sid,
            "kode": (r.get("kode") or "").strip(),
            "nama": (r.get("nama_sumber_dana") or "").strip() or f"Sumber dana {sid}",
        }

    # --- anggaran ------------------------------------------------------------
    anggaran_rows = snap.query("SELECT * FROM anggaran ORDER BY tahun_anggaran, is_revisi")
    anggaran_by_id: dict[str, dict] = {r["id_anggaran"]: r for r in anggaran_rows}
    aktif_ids = {r["id_anggaran"] for r in anggaran_rows if not ke_int(r.get("soft_delete"))}

    # --- ref_kode (nama program / sub program / sub kegiatan) --------------
    refk_rows = snap.query(
        "SELECT id_ref_kode, parent_kode, uraian_kode, id_level_kode, tahun "
        "FROM ref_kode WHERE expired_date IS NULL"
    )
    refk: dict[tuple[int, str], dict] = {}
    for r in refk_rows:
        refk[(ke_int(r.get("tahun")), r.get("id_ref_kode") or "")] = r

    def rantai_ref(tahun: int, id_ref_kode: str) -> dict[int, str]:
        hasil: dict[int, str] = {}
        cur = id_ref_kode or ""
        guard = 0
        while cur and guard < 8:
            guard += 1
            rk = refk.get((tahun, cur))
            if not rk:
                break
            lvl = ke_int(rk.get("id_level_kode"))
            if lvl not in hasil:
                hasil[lvl] = (rk.get("uraian_kode") or "").strip()
            cur = rk.get("parent_kode") or ""
        return hasil

    # --- nama rekening (level induk kode rekening) ---------------------------
    rekening_rows = snap.query("SELECT kode_rekening, rekening, tahun FROM ref_rekening")
    rekening_per_tahun: dict[tuple[int, str], str] = {}
    rekening_umum: dict[str, str] = {}
    for r in rekening_rows:
        kode_rek = (r.get("kode_rekening") or "").strip()
        nama_rek = (r.get("rekening") or "").strip()
        if not kode_rek or not nama_rek:
            continue
        rekening_per_tahun[(ke_int(r.get("tahun")), kode_rek)] = nama_rek
        rekening_umum.setdefault(kode_rek, nama_rek)

    # --- rapbs ---------------------------------------------------------------
    rapbs_rows = snap.query(
        "SELECT id_rapbs, id_anggaran, id_ref_kode, kode_rekening, uraian, volume, satuan, "
        "harga_satuan, jumlah FROM rapbs WHERE ifnull(soft_delete,0)=0"
    )
    rapbs_per_anggaran: dict[str, list[dict]] = defaultdict(list)
    for r in rapbs_rows:
        aid = r.get("id_anggaran")
        if aid not in anggaran_by_id:
            continue
        a = anggaran_by_id[aid]
        rantai = rantai_ref(ke_int(a.get("tahun_anggaran")), r.get("id_ref_kode") or "")
        item = {
            "arkas_id": r["id_rapbs"],
            "kode_rekening": (r.get("kode_rekening") or "").strip(),
            "uraian": (r.get("uraian") or "").strip(),
            "volume": float(r["volume"]) if r.get("volume") is not None else None,
            "satuan": (r.get("satuan") or "").strip(),
            "harga_satuan": ke_int(r.get("harga_satuan")),
            "jumlah": ke_int(r.get("jumlah")),
            "id_ref_kode": r.get("id_ref_kode") or "",
            "program": rantai.get(1, ""),
            "sub_program": rantai.get(2, ""),
            "sub_kegiatan": rantai.get(3, ""),
        }
        rapbs_per_anggaran[aid].append(item)

    # --- rincian RAPBS per bulan (rapbs_periode) ----------------------------
    rapbs_ke_induk: dict[str, dict] = {}
    for aid, items in rapbs_per_anggaran.items():
        for it in items:
            rapbs_ke_induk[it["arkas_id"]] = {"id_anggaran": aid, "item": it}

    rp_rows = snap.query(
        "SELECT id_rapbs_periode, id_rapbs, id_periode, volume, satuan, "
        "harga_satuan, jumlah FROM rapbs_periode WHERE ifnull(soft_delete,0)=0"
    )
    rapbs_periode_per_anggaran: dict[str, list[dict]] = defaultdict(list)
    for r in rp_rows:
        id_periode = ke_int(r.get("id_periode"))
        # ARKAS memakai id_periode 81..92 untuk Januari..Desember.
        if not (81 <= id_periode <= 92):
            continue
        induk = rapbs_ke_induk.get(r.get("id_rapbs"))
        if not induk:
            continue
        aid = induk["id_anggaran"]
        it = induk["item"]
        tahun_anggaran = ke_int(anggaran_by_id.get(aid, {}).get("tahun_anggaran"))
        nama_rekening = rekening_per_tahun.get(
            (tahun_anggaran, it["kode_rekening"]), rekening_umum.get(it["kode_rekening"], "")
        )
        rapbs_periode_per_anggaran[aid].append(
            {
                "arkas_id": r["id_rapbs_periode"],
                "rapbs_arkas_id": r["id_rapbs"],
                "bulan": id_periode - 80,
                "kode_rekening": it["kode_rekening"],
                "nama_rekening": nama_rekening,
                "uraian": it["uraian"],
                "volume": float(r["volume"]) if r.get("volume") is not None else None,
                "satuan": (r.get("satuan") or "").strip(),
                "harga_satuan": ke_int(r.get("harga_satuan")),
                "jumlah": ke_int(r.get("jumlah")),
                "id_ref_kode": it["id_ref_kode"],
                "program": it["program"],
                "sub_program": it["sub_program"],
                "sub_kegiatan": it["sub_kegiatan"],
            }
        )
    for aid in rapbs_periode_per_anggaran:
        rapbs_periode_per_anggaran[aid].sort(key=lambda x: (x["bulan"], x["arkas_id"]))

    # --- susun semua versi anggaran (termasuk soft_delete untuk pembanding) --
    pagu_semua: dict[str, dict[str, int]] = {}
    total_semua: dict[str, int] = {}
    items_per_anggaran: dict[str, dict[str, dict]] = {}
    for aid, a in anggaran_by_id.items():
        items = rapbs_per_anggaran.get(aid, [])
        pagu = _pagu_kosong()
        for it in items:
            kel = kelompok_otomatis(it["kode_rekening"])
            if kel:
                pagu[kel] += it["jumlah"]
        pagu_semua[aid] = pagu
        total_semua[aid] = sum(it["jumlah"] for it in items) if items else ke_int(a.get("jumlah"))
        items_per_anggaran[aid] = {it["arkas_id"]: it for it in items}

    versi_list: list[dict] = []
    for aid, a in anggaran_by_id.items():
        if aid not in aktif_ids:
            continue
        tahun = ke_int(a.get("tahun_anggaran"))
        sid = ke_int(a.get("id_ref_sumber_dana"))
        is_revisi = ke_int(a.get("is_revisi"))
        jenis, nomor = jenis_dan_nomor(is_revisi)
        induk = a.get("updater_id") or ""
        if induk not in anggaran_by_id:
            induk = ""
        items = sorted(rapbs_per_anggaran.get(aid, []), key=lambda x: x["arkas_id"])
        pagu = pagu_semua[aid]
        meta = {
            "arkas_id": aid,
            "tahun": tahun,
            "sumber_arkas_id": sid,
            "nama_sumber_dana": (sumber.get(sid, {}).get("nama") or f"Sumber dana {sid}"),
            "is_revisi": is_revisi,
            "is_approve": bool(ke_int(a.get("is_approve"))),
            "total_pagu": total_semua[aid],
            "tanggal_pengesahan": _iso(parse_datetime(a.get("tanggal_pengesahan"))),
            "alasan_penolakan": (a.get("alasan_penolakan") or "").strip(),
            "pagu": pagu,
            "rapbs": items,
            "rapbs_periode": rapbs_periode_per_anggaran.get(aid, []),
        }
        fingerprint = _hash(meta)

        # Deteksi pergeseran lintas kelompok terhadap versi induk
        anomali = False
        anomali_detail: dict[str, Any] = {}
        if jenis == JENIS_PERGESERAN and induk and induk in pagu_semua:
            sebelum = pagu_semua[induk]
            delta = {k: pagu.get(k, 0) - sebelum.get(k, 0) for k in KELOMPOK_KODE}
            delta = {k: v for k, v in delta.items() if v != 0}
            naik = {k: v for k, v in delta.items() if v > 0}
            turun = {k: v for k, v in delta.items() if v < 0}
            if naik and turun:
                anomali = True
                anomali_detail = {
                    "delta": delta,
                    "naik": naik,
                    "turun": turun,
                    "pagu_sebelum": {k: sebelum.get(k, 0) for k in KELOMPOK_KODE},
                    "pagu_sesudah": {k: pagu.get(k, 0) for k in KELOMPOK_KODE},
                }

        versi_list.append(
            {
                "arkas_id": aid,
                "tahun": tahun,
                "sumber_arkas_id": sid,
                "nama_sumber_dana": meta["nama_sumber_dana"],
                "is_revisi": is_revisi,
                "jenis_versi": jenis,
                "nomor_versi": nomor,
                "is_approve": meta["is_approve"],
                "total_pagu": meta["total_pagu"],
                "tanggal_pengesahan": meta["tanggal_pengesahan"],
                "arkas_create_date": _iso(parse_datetime(a.get("create_date"))),
                "arkas_last_update": _iso(parse_datetime(a.get("last_update"))),
                "alasan_penolakan": meta["alasan_penolakan"],
                "induk_arkas_id": induk,
                "pagu": pagu,
                "rapbs": items,
                "rapbs_periode": rapbs_periode_per_anggaran.get(aid, []),
                "fingerprint": fingerprint,
                "anomali_lintas_kelompok": anomali,
                "anomali_detail": anomali_detail,
            }
        )
    versi_list.sort(key=lambda v: (v["tahun"], v["nama_sumber_dana"], v["is_revisi"], v["arkas_id"]))
    versi_per_id = {v["arkas_id"]: v for v in versi_list}

    # --- transaksi BKU (root BNU/BPU) ---------------------------------------
    rp_rows = snap.query("SELECT id_rapbs_periode, id_rapbs, id_periode FROM rapbs_periode WHERE ifnull(soft_delete,0)=0")
    rp_ke_rapbs = {r["id_rapbs_periode"]: r["id_rapbs"] for r in rp_rows}
    rp_ke_bulan = {}
    for r in rp_rows:
        id_periode = ke_int(r.get("id_periode"))
        if 81 <= id_periode <= 92:
            rp_ke_bulan[r["id_rapbs_periode"]] = id_periode - 80

    kas_rows = snap.query(
        "SELECT k.id_kas_umum, k.id_kas_nota, k.id_rapbs_periode, k.kode_rekening, k.id_anggaran, "
        "k.tanggal_transaksi, k.no_bukti, k.uraian, k.saldo, k.volume, "
        "k.is_ppn, k.is_pph_21, k.is_pph_22, k.is_pph_23, k.is_pph_4, "
        "b.kode_bku, b.bku AS nama_bku "
        "FROM kas_umum k JOIN ref_bku b ON b.id_ref_bku = k.id_ref_bku "
        "WHERE ifnull(k.soft_delete,0)=0 AND ifnull(k.parent_id_kas_umum,'')='' "
        "AND b.kode_bku IN ('BNU','BPU')"
    )
    transaksi_list: list[dict] = []
    for k in kas_rows:
        aid = k.get("id_anggaran")
        v = versi_per_id.get(aid)
        if not v:
            continue
        saldo = ke_int(k.get("saldo"))
        kode_rek = (k.get("kode_rekening") or "").strip()
        if saldo <= 0 or not kode_rek:
            continue
        tgl = parse_tanggal(k.get("tanggal_transaksi"))
        if not tgl:
            continue
        rapbs_id = rp_ke_rapbs.get(k.get("id_rapbs_periode")) or ""
        item = items_per_anggaran.get(aid, {}).get(rapbs_id) if rapbs_id else None
        rec = {
            "arkas_id": k["id_kas_umum"],
            "arkas_versi_id": aid,
            "tahun": v["tahun"],
            "sumber_arkas_id": v["sumber_arkas_id"],
            "tanggal": tgl.isoformat(),
            "no_bukti": (k.get("no_bukti") or "").strip(),
            "kode_bku": (k.get("kode_bku") or "").strip(),
            "nama_bku": (k.get("nama_bku") or "").strip(),
            "kode_rekening": kode_rek,
            "uraian": (k.get("uraian") or "").strip(),
            "saldo": saldo,
            "rapbs_arkas_id": item["arkas_id"] if item else "",
            "uraian_rapbs": item["uraian"] if item else "",
            "program": item["program"] if item else "",
            "sub_program": item["sub_program"] if item else "",
            "sub_kegiatan": item["sub_kegiatan"] if item else "",
            "is_ppn": bool(ke_int(k.get("is_ppn"))),
            "is_pph_21": bool(ke_int(k.get("is_pph_21"))),
            "is_pph_22": bool(ke_int(k.get("is_pph_22"))),
            "is_pph_23": bool(ke_int(k.get("is_pph_23"))),
            "is_pph_4": bool(ke_int(k.get("is_pph_4"))),
        }
        # Tahun arsip <= 2026 memakai fingerprint field lama agar transaksi ARKAS yang
        # sudah ada tidak dianggap berubah. Untuk 2027+ field baru ikut fingerprint.
        id_rp_arkas = k.get("id_rapbs_periode") or ""
        if int(v["tahun"]) >= TAHUN_BKU_MULAI:
            rec["rapbs_periode_arkas_id"] = id_rp_arkas
            rec["rapbs_bulan"] = rp_ke_bulan.get(id_rp_arkas)
            rec["fingerprint"] = _hash(rec)
        else:
            rec["fingerprint"] = _hash(rec)
            rec["rapbs_periode_arkas_id"] = id_rp_arkas
            rec["rapbs_bulan"] = rp_ke_bulan.get(id_rp_arkas)
        transaksi_list.append(rec)
    transaksi_list.sort(key=lambda t: (t["tahun"], t["tanggal"], t["arkas_id"]))

    return {
        "hash": snap.source_hash,
        "sekolah": sekolah,
        "penjab": penjab,
        "sumber": list(sumber.values()),
        "versi": versi_list,
        "transaksi": transaksi_list,
        "sumber_meta": sumber,
    }


# ---------------------------------------------------------------------------
# Bandingkan snapshot dengan DB lokal
# ---------------------------------------------------------------------------
def _label_versi(v: dict) -> str:
    return label_versi_dari(v.get("is_revisi"))


def _ringkas_versi(v: dict) -> dict:
    return {
        "arkas_id": v["arkas_id"],
        "tahun": v["tahun"],
        "sumber": v["nama_sumber_dana"],
        "is_revisi": v["is_revisi"],
        "label": _label_versi(v),
        "jenis_versi": v["jenis_versi"],
        "nomor_versi": v["nomor_versi"],
        "is_approve": v["is_approve"],
        "total_pagu": v["total_pagu"],
        "tanggal_pengesahan": v["tanggal_pengesahan"],
        "anomali": v["anomali_lintas_kelompok"],
        "anomali_detail": v["anomali_detail"],
        "label_anomali": _teks_anomali(v),
    }


def _teks_anomali(v: dict) -> str:
    if not v.get("anomali_lintas_kelompok"):
        return ""
    detail = v.get("anomali_detail") or {}
    naik = detail.get("naik") or {}
    turun = detail.get("turun") or {}
    bagian_naik = ", ".join(f"{KELOMPOK_NAMA.get(k, k)} +{format_rupiah(val)}" for k, val in naik.items())
    bagian_turun = ", ".join(f"{KELOMPOK_NAMA.get(k, k)} {format_rupiah(val)}" for k, val in turun.items())
    return f"Pergeseran lintas kelompok: {bagian_naik}; {bagian_turun}"


def _kunci_urutan_versi(v: dict):
    return (
        int(v.get("is_revisi") or 0),
        v.get("tanggal_pengesahan") or "",
        v.get("arkas_last_update") or "",
        v.get("arkas_create_date") or "",
    )


def pilih_versi_aktif(daftar: list[dict]) -> dict | None:
    """Pilih versi aktif per (tahun, sumber dana).

    Aturan:
    - Tahun >= 2027 (TAHUN_BKU_MULAI): utamakan versi terbaru yang SUDAH DISAHKAN.
      Bila belum ada satu pun yang disahkan (masa review, mis. 2027), pakai versi
      terbaru yang tersedia sebagai mode uji coba.
    - Tahun arsip <= 2026: aturan lama dipertahankan (versi terbaru apa adanya).
    """
    if not daftar:
        return None
    tahun = int(daftar[0].get("tahun") or 0)
    if tahun >= TAHUN_BKU_MULAI:
        urut = sorted(daftar, key=_kunci_urutan_versi)
        disahkan = [v for v in urut if v.get("is_approve")]
        if disahkan:
            return disahkan[-1]
        return urut[-1]
    return sorted(daftar, key=_kunci_urutan_versi)[-1]


def _status_calon_versi(v: dict, terpilih: dict | None) -> tuple[str, str]:
    """Label badge untuk versi yang baru/berubah pada ringkasan sync."""
    terpilih = terpilih or {}
    akan_aktif = terpilih.get("arkas_id") == v.get("arkas_id")
    if akan_aktif:
        if int(v.get("tahun") or 0) >= TAHUN_BKU_MULAI and not v.get("is_approve"):
            return "Akan aktif - belum disahkan (uji coba)", "badge-warn"
        return "Akan aktif", "badge-primary"
    if not v.get("is_approve"):
        return "Belum disahkan - calon perubahan (nonaktif)", "badge-warn"
    return "Bukan versi aktif (tergantikan)", "badge-muted"


def bandingkan(snap_hasil: dict) -> dict:
    """Bandingkan hasil ekstraksi ARKAS dengan isi DB lokal (tanpa menulis)."""
    db_versi = {v.arkas_id: v for v in AnggaranVersi.objects.all()}
    snap_versi_by_id = {v["arkas_id"]: v for v in snap_hasil["versi"]}

    versi_baru: list[dict] = []
    versi_berubah: list[dict] = []
    versi_dihapus: list[dict] = []
    id_snap = {v["arkas_id"] for v in snap_hasil["versi"]}

    for v in snap_hasil["versi"]:
        dv = db_versi.get(v["arkas_id"])
        if dv is None:
            versi_baru.append(v)
        elif dv.dihapus_di_arkas or dv.fingerprint != v["fingerprint"]:
            versi_berubah.append(v)

    for aid, dv in db_versi.items():
        if aid not in id_snap and not dv.dihapus_di_arkas:
            versi_dihapus.append(dv)

    # Transaksi
    db_trx = {t.arkas_id: t for t in Transaksi.objects.filter(asal=Transaksi.ASAL_ARKAS)}
    id_trx_snap = {t["arkas_id"] for t in snap_hasil["transaksi"]}
    trx_baru = 0
    trx_berubah = 0
    trx_dihapus = 0
    for t in snap_hasil["transaksi"]:
        dt = db_trx.get(t["arkas_id"])
        if dt is None:
            trx_baru += 1
        elif (not dt.ada_di_arkas) or dt.fingerprint != t["fingerprint"]:
            trx_berubah += 1
    for aid, dt in db_trx.items():
        if aid not in id_trx_snap and dt.ada_di_arkas:
            trx_dihapus += 1

    berubah_atau_baru = versi_baru + versi_berubah

    # Perbandingan versi & dampak realisasi (khusus tahun >= 2027; arsip <= 2026 diabaikan)
    perubahan_versi: list[dict] = []
    versi_aktif_baru: list[dict] = []
    id_berubah_2027 = {
        v["arkas_id"] for v in berubah_atau_baru if int(v.get("tahun") or 0) >= TAHUN_BKU_MULAI
    }
    if id_berubah_2027:
        grup_snap: dict[tuple[int, int | None], list[dict]] = defaultdict(list)
        for v in snap_hasil["versi"]:
            if int(v.get("tahun") or 0) >= TAHUN_BKU_MULAI:
                grup_snap[(int(v["tahun"]), v.get("sumber_arkas_id"))].append(v)
        terpilih_map: dict[tuple[int, int | None], dict | None] = {
            kunci: pilih_versi_aktif(daftar) for kunci, daftar in grup_snap.items()
        }

        def _aktif_lokal(tahun: int, sid):
            qs = AnggaranVersi.objects.filter(tahun=tahun, is_terkini=True, dihapus_di_arkas=False)
            if sid is not None:
                qs = qs.filter(sumber_dana__arkas_id=sid)
            else:
                qs = qs.filter(sumber_dana__isnull=True)
            return qs.first()

        for v in sorted(
            [x for x in berubah_atau_baru if x["arkas_id"] in id_berubah_2027],
            key=lambda x: (int(x.get("tahun") or 0), x.get("nama_sumber_dana") or "", int(x.get("is_revisi") or 0), x["arkas_id"]),
        ):
            kunci_grup = (int(v["tahun"]), v.get("sumber_arkas_id"))
            terpilih = terpilih_map.get(kunci_grup)
            label_status, kelas_status = _status_calon_versi(v, terpilih)

            induk_id = v.get("induk_arkas_id") or ""
            data_lama = None
            label_lama = ""
            if induk_id:
                if induk_id in snap_versi_by_id:
                    parent = snap_versi_by_id[induk_id]
                    data_lama = data_versi_snapshot(parent)
                    label_lama = _label_versi(parent)
                elif induk_id in db_versi:
                    parent_db = db_versi[induk_id]
                    data_lama = data_versi_db(parent_db)
                    label_lama = parent_db.label_versi
            if data_lama is None:
                lama_aktif = _aktif_lokal(kunci_grup[0], kunci_grup[1])
                if lama_aktif is not None and lama_aktif.arkas_id != v["arkas_id"]:
                    data_lama = data_versi_db(lama_aktif)
                    label_lama = lama_aktif.label_versi
            if data_lama is None:
                continue

            p = perbandingan_snapshot(
                v,
                data_lama,
                label_lama,
                status_aktif_label=label_status,
                status_aktif_kelas=kelas_status,
            )
            p.update(
                {
                    "tahun": int(v["tahun"]),
                    "sumber": v.get("nama_sumber_dana") or "",
                    "arkas_id": v["arkas_id"],
                    "label": _label_versi(v),
                    "is_approve": bool(v.get("is_approve")),
                    "akan_aktif": bool(terpilih and terpilih.get("arkas_id") == v["arkas_id"]),
                }
            )
            perubahan_versi.append(p)

        for kunci_grup in sorted(grup_snap, key=lambda x: (x[0], x[1] or 0)):
            daftar = grup_snap[kunci_grup]
            if not any(v["arkas_id"] in id_berubah_2027 for v in daftar):
                continue
            terpilih = terpilih_map.get(kunci_grup)
            if not terpilih:
                continue
            tahun_g, sid_g = kunci_grup
            lama_aktif = _aktif_lokal(tahun_g, sid_g)
            lama_info = (
                {
                    "arkas_id": lama_aktif.arkas_id,
                    "label": lama_aktif.label_versi,
                    "is_approve": bool(lama_aktif.is_approve),
                }
                if lama_aktif is not None
                else None
            )
            versi_aktif_baru.append(
                {
                    "arkas_id": terpilih["arkas_id"],
                    "tahun": tahun_g,
                    "sumber": terpilih.get("nama_sumber_dana") or "",
                    "label": _label_versi(terpilih),
                    "jenis_versi": terpilih.get("jenis_versi") or "",
                    "is_revisi": int(terpilih.get("is_revisi") or 0),
                    "is_approve": bool(terpilih.get("is_approve")),
                    "mode_uji_coba": bool(
                        tahun_g >= TAHUN_BKU_MULAI and not terpilih.get("is_approve")
                    ),
                    "menggantikan": (
                        lama_info
                        if lama_info is not None and lama_info["arkas_id"] != terpilih["arkas_id"]
                        else None
                    ),
                    "berubah": bool(lama_info is None or lama_info["arkas_id"] != terpilih["arkas_id"]),
                }
            )

    anomali_baru = [
        {
            "versi_arkas_id": v["arkas_id"],
            "tahun": v["tahun"],
            "sumber": v["nama_sumber_dana"],
            "label": _label_versi(v),
            "deskripsi": _teks_anomali(v),
            "detail": v["anomali_detail"],
        }
        for v in berubah_atau_baru
        if v["anomali_lintas_kelompok"]
    ]

    tahun_terdampak = sorted(
        {v["tahun"] for v in berubah_atau_baru}
        | {v.tahun for v in versi_dihapus}
        | ({t["tahun"] for t in snap_hasil["transaksi"]} if (trx_baru or trx_berubah or trx_dihapus) else set())
    )

    ada_perubahan = bool(
        versi_baru or versi_berubah or versi_dihapus or trx_baru or trx_berubah or trx_dihapus
    ) or not ProfilSekolah.objects.filter(pk=1, nama__gt="").exists()

    ringkasan = {
        "sumber_hash": snap_hasil["hash"],
        "diambil_pada": dj_tz.now().isoformat(),
        "ada_perubahan": ada_perubahan,
        "versi_baru": [_ringkas_versi(v) for v in versi_baru],
        "versi_berubah": [_ringkas_versi(v) for v in versi_berubah],
        "versi_dihapus": [
            {
                "arkas_id": v.arkas_id,
                "tahun": v.tahun,
                "sumber": v.nama_sumber_dana,
                "is_revisi": v.is_revisi,
                "label": v.label_versi,
            }
            for v in versi_dihapus
        ],
        "transaksi_baru": trx_baru,
        "transaksi_berubah": trx_berubah,
        "transaksi_dihapus": trx_dihapus,
        "jumlah_transaksi_arkas": len(snap_hasil["transaksi"]),
        "anomali_baru": anomali_baru,
        "perubahan_versi": perubahan_versi,
        "versi_aktif_baru": versi_aktif_baru,
        "tahun_terdampak": tahun_terdampak,
        "total_versi_arkas": len(snap_hasil["versi"]),
        "total_versi_lokal": len(db_versi),
    }
    return ringkasan


def baca_dan_bandingkan() -> tuple[dict, dict]:
    """Buka snapshot ARKAS, ekstrak, lalu bandingkan dengan DB lokal."""
    with buka_snapshot() as snap:
        hasil = ekstrak_arkas(snap)
    ringkasan = bandingkan(hasil)
    return hasil, ringkasan


# ---------------------------------------------------------------------------
# Tahap 1: mulai sync (deteksi perubahan, minta konfirmasi)
# ---------------------------------------------------------------------------
def mulai_sync(user=None) -> ImportBatch:
    ImportBatch.objects.filter(status="MENUNGGU_KONFIRMASI").update(status="DIBATALKAN", pesan="Digantikan oleh permintaan sync yang lebih baru.")

    batch = ImportBatch.objects.create(status="BERJALAN", dipicu_oleh=user)
    try:
        hasil, ringkasan = baca_dan_bandingkan()
    except ArkasError as exc:
        batch.status = "GAGAL"
        batch.pesan = str(exc)
        batch.selesai = dj_tz.now()
        batch.save(update_fields=["status", "pesan", "selesai"])
        raise
    except Exception as exc:  # noqa: BLE001
        log.exception("Sync ARKAS gagal")
        batch.status = "GAGAL"
        batch.pesan = f"Kesalahan tak terduga: {exc}"
        batch.selesai = dj_tz.now()
        batch.save(update_fields=["status", "pesan", "selesai"])
        raise

    batch.sumber_hash = hasil["hash"]
    batch.ringkasan = ringkasan
    batch.selesai = dj_tz.now()
    if ringkasan["ada_perubahan"]:
        batch.status = "MENUNGGU_KONFIRMASI"
        batch.pesan = "Perubahan dari ARKAS terdeteksi. Periksa ringkasan lalu konfirmasi untuk mengaktifkan versi baru."
    else:
        batch.status = "TIDAK_ADA_PERUBAHAN"
        batch.pesan = "Data ARKAS sama dengan data lokal. Tidak ada yang perlu diimpor."
    batch.save()
    _catat_audit(
        user,
        "SYNC_DETEKSI",
        "ImportBatch",
        str(batch.pk),
        batch.pesan,
        {"status": batch.status, "hash": batch.sumber_hash, **{k: ringkasan[k] for k in (
            "transaksi_baru", "transaksi_berubah", "transaksi_dihapus", "tahun_terdampak"
        )}, "versi_baru": len(ringkasan["versi_baru"]), "versi_berubah": len(ringkasan["versi_berubah"])},
    )
    return batch


# ---------------------------------------------------------------------------
# Tahap 2: terapkan hasil sync (aktivasi versi baru & impor)
# ---------------------------------------------------------------------------
def _pilih_versi_terkini(daftar: list[dict]) -> str | None:
    return pilih_versi_aktif(daftar)["arkas_id"] if daftar else None


def _terapkan_profil(hasil: dict) -> None:
    s = hasil["sekolah"]
    profil = ProfilSekolah.ambil()
    if s:
        profil.nama = s.get("nama") or profil.nama
        profil.npsn = s.get("npsn") or ""
        profil.alamat = s.get("alamat") or ""
        profil.telepon = s.get("telepon") or ""
        profil.kode_wilayah = s.get("kode_wilayah") or ""
        profil.kecamatan = s.get("kecamatan") or ""
        profil.kabupaten = s.get("kabupaten") or ""
        profil.provinsi = s.get("provinsi") or ""
        profil.jumlah_siswa = ke_int(s.get("jumlah_siswa"))
        profil.save()

    for p in hasil["penjab"]:
        PenjabTahun.objects.update_or_create(
            tahun=p["tahun"],
            defaults={
                "arkas_id": p.get("arkas_id") or "",
                "tanggal_mulai": p.get("tanggal_mulai"),
                "tanggal_selesai": p.get("tanggal_selesai"),
                "nama_kepsek": p.get("nama_kepsek") or "",
                "nip_kepsek": p.get("nip_kepsek") or "",
                "nama_bendahara": p.get("nama_bendahara") or "",
                "nip_bendahara": p.get("nip_bendahara") or "",
                "nama_komite": p.get("nama_komite") or "",
                "nip_komite": p.get("nip_komite") or "",
            },
        )


def _terapkan_snapshot(hasil: dict, batch: ImportBatch, user) -> None:
    # Kelompok harus sudah ter-seed; pastikan ada.
    if not KelompokBelanja.objects.exists():
        from .mapping import KELOMPOK

        for kode, nama, urutan, aturan in KELOMPOK:
            KelompokBelanja.objects.update_or_create(kode=kode, defaults={"nama": nama, "urutan": urutan, "aturan": aturan})
    kelompok = {k.kode: k for k in KelompokBelanja.objects.all()}

    _terapkan_profil(hasil)

    # Sumber dana
    sumber_map: dict[int, SumberDana] = {}
    for s in hasil["sumber"]:
        obj, _ = SumberDana.objects.update_or_create(
            arkas_id=s["arkas_id"], defaults={"kode": s.get("kode") or "", "nama": s["nama"]}
        )
        sumber_map[s["arkas_id"]] = obj

    # Versi anggaran (baru / berubah)
    for v in hasil["versi"]:
        induk_obj = None
        if v.get("induk_arkas_id"):
            induk_obj = AnggaranVersi.objects.filter(arkas_id=v["induk_arkas_id"]).first()
        versi, dibuat = AnggaranVersi.objects.update_or_create(
            arkas_id=v["arkas_id"],
            defaults={
                "tahun": v["tahun"],
                "sumber_dana": sumber_map.get(v["sumber_arkas_id"]),
                "nama_sumber_dana": v["nama_sumber_dana"],
                "is_revisi": v["is_revisi"],
                "jenis_versi": v["jenis_versi"],
                "nomor_versi": v["nomor_versi"],
                "is_approve": v["is_approve"],
                "dihapus_di_arkas": False,
                "induk_arkas_id": v.get("induk_arkas_id") or "",
                "induk": induk_obj,
                "total_pagu": v["total_pagu"],
                "tanggal_pengesahan": parse_datetime(v.get("tanggal_pengesahan")),
                "arkas_create_date": parse_datetime(v.get("arkas_create_date")),
                "arkas_last_update": parse_datetime(v.get("arkas_last_update")),
                "alasan_penolakan": v.get("alasan_penolakan") or "",
                "fingerprint": v["fingerprint"],
                "anomali_lintas_kelompok": v["anomali_lintas_kelompok"],
                "anomali_detail": v["anomali_detail"] or {},
            },
        )

        # Ganti pagu & RAPBS versi ini agar konsisten dengan ARKAS
        versi.pagu.all().delete()
        PaguKelompok.objects.bulk_create(
            [
                PaguKelompok(versi=versi, kelompok=kelompok[kode], pagu=int(v["pagu"].get(kode, 0)))
                for kode in KELOMPOK_KODE
                if kode in kelompok
            ]
        )
        # Sinkronkan RAPBS & rincian bulanan tanpa menghapus ID yang masih sama
        daftar_rapbs = v["rapbs"]
        for it in daftar_rapbs:
            RapbsItem.objects.update_or_create(
                versi=versi,
                arkas_id=it["arkas_id"],
                defaults={
                    "kode_rekening": it["kode_rekening"],
                    "uraian": it["uraian"],
                    "volume": it["volume"],
                    "satuan": it["satuan"],
                    "harga_satuan": ke_int(it["harga_satuan"]),
                    "jumlah": ke_int(it["jumlah"]),
                    "id_ref_kode": it["id_ref_kode"],
                    "program": it["program"],
                    "sub_program": it["sub_program"],
                    "sub_kegiatan": it["sub_kegiatan"],
                },
            )
        id_rapbs_snap = {it["arkas_id"] for it in daftar_rapbs}
        versi.rapbs.exclude(arkas_id__in=id_rapbs_snap).delete()

        daftar_periode = v.get("rapbs_periode", [])
        for rp in daftar_periode:
            RapbsPeriode.objects.update_or_create(
                arkas_id=rp["arkas_id"],
                defaults={
                    "versi": versi,
                    "rapbs_arkas_id": rp["rapbs_arkas_id"],
                    "bulan": rp["bulan"],
                    "kode_rekening": rp["kode_rekening"],
                    "nama_rekening": rp.get("nama_rekening") or "",
                    "uraian": rp["uraian"],
                    "volume": rp["volume"],
                    "satuan": rp["satuan"],
                    "harga_satuan": ke_int(rp["harga_satuan"]),
                    "jumlah": ke_int(rp["jumlah"]),
                    "id_ref_kode": rp.get("id_ref_kode") or "",
                    "program": rp.get("program") or "",
                    "sub_program": rp.get("sub_program") or "",
                    "sub_kegiatan": rp.get("sub_kegiatan") or "",
                },
            )
        id_periode_snap = {rp["arkas_id"] for rp in daftar_periode}
        # Baris RAPBS yang masih direferensikan transaksi (2027+) tidak boleh dihapus;
        # transaksi lama tetap memakai snapshot baris lamanya untuk riwayat/cetak.
        id_periode_terpakai = set(
            Transaksi.objects.filter(rapbs_periode__versi=versi).values_list("rapbs_periode_id", flat=True)
        )
        (
            versi.rapbs_periode.exclude(arkas_id__in=id_periode_snap)
            .exclude(pk__in=id_periode_terpakai)
            .delete()
        )

        # Anomali
        if v["anomali_lintas_kelompok"]:
            AnomaliImpor.objects.update_or_create(
                versi=versi,
                jenis=AnomaliImpor.JENIS_LINTAS_KELOMPOK,
                defaults={
                    "tahun": v["tahun"],
                    "nama_sumber_dana": v["nama_sumber_dana"],
                    "deskripsi": _teks_anomali(v),
                    "detail": v["anomali_detail"] or {},
                },
            )
        else:
            AnomaliImpor.objects.filter(versi=versi, jenis=AnomaliImpor.JENIS_LINTAS_KELOMPOK).delete()

    # Tandai versi yang hilang / di-soft-delete di ARKAS
    id_snap = {v["arkas_id"] for v in hasil["versi"]}
    for dv in AnggaranVersi.objects.filter(dihapus_di_arkas=False).exclude(arkas_id__in=id_snap):
        dv.dihapus_di_arkas = True
        dv.is_terkini = False
        dv.save(update_fields=["dihapus_di_arkas", "is_terkini"])

    # Tentukan versi terkini per (tahun, sumber dana)
    # Catat versi aktif sebelum perubahan untuk jejak audit (khusus 2027+).
    aktif_sebelum: dict[tuple[int, int | None], AnggaranVersi] = {}
    for dv in AnggaranVersi.objects.filter(is_terkini=True, dihapus_di_arkas=False).select_related("sumber_dana"):
        sid_lama = dv.sumber_dana.arkas_id if dv.sumber_dana_id and dv.sumber_dana else None
        aktif_sebelum[(dv.tahun, sid_lama)] = dv

    AnggaranVersi.objects.filter(is_terkini=True).update(is_terkini=False)
    kelompok_versi: dict[tuple[int, int], list[dict]] = defaultdict(list)
    for v in hasil["versi"]:
        kelompok_versi[(v["tahun"], v["sumber_arkas_id"])].append(v)
    transisi_aktif: list[dict] = []
    for (tahun, sid), daftar in kelompok_versi.items():
        terpilih = _pilih_versi_terkini(daftar)
        if not terpilih:
            continue
        AnggaranVersi.objects.filter(arkas_id=terpilih).update(is_terkini=True)
        if tahun < TAHUN_BKU_MULAI:
            continue
        baru_obj = (
            AnggaranVersi.objects.filter(arkas_id=terpilih)
            .select_related("sumber_dana")
            .first()
        )
        if baru_obj is None:
            continue
        lama_obj = aktif_sebelum.get((tahun, sid))
        if lama_obj is not None and lama_obj.arkas_id == baru_obj.arkas_id:
            continue
        info = {
            "tahun": tahun,
            "sumber": baru_obj.nama_sumber_dana,
            "lama_id": lama_obj.arkas_id if lama_obj is not None else "",
            "lama": lama_obj.label_versi if lama_obj is not None else "",
            "baru_id": baru_obj.arkas_id,
            "baru": baru_obj.label_versi,
            "baru_is_approve": bool(baru_obj.is_approve),
            "mode_uji_coba": bool(not baru_obj.is_approve),
        }
        transisi_aktif.append(info)
        _catat_audit(
            user,
            "VERSI_AKTIF",
            "AnggaranVersi",
            str(baru_obj.pk),
            f"Versi aktif {tahun} {baru_obj.nama_sumber_dana}: "
            f"{lama_obj.label_versi if lama_obj is not None else '(belum ada)'} -> {baru_obj.label_versi}"
            + (" (belum disahkan - uji coba)" if not baru_obj.is_approve else ""),
            info,
        )

    # Relasikan induk (bisa jadi induk baru saja diimpor setelah anak)
    for v in hasil["versi"]:
        if v.get("induk_arkas_id"):
            AnggaranVersi.objects.filter(arkas_id=v["arkas_id"], induk__isnull=True).update(
                induk=AnggaranVersi.objects.filter(arkas_id=v["induk_arkas_id"]).first()
            )

    # Mapping override (kode rekening -> kelompok)
    override = {m.kode_rekening: m.kelompok_id for m in MappingRekening.objects.select_related("kelompok")}
    kelompok_id = {k: obj.id for k, obj in kelompok.items()}

    def kelompok_untuk(kode_rekening: str) -> int | None:
        if kode_rekening in override:
            return override[kode_rekening]
        kode = kelompok_otomatis(kode_rekening)
        return kelompok_id.get(kode) if kode else None

    versi_obj = {v.arkas_id: v for v in AnggaranVersi.objects.all()}

    # Transaksi dari ARKAS
    id_rp_2027 = {
        (t.get("rapbs_periode_arkas_id") or "")
        for t in hasil["transaksi"]
        if int(t.get("tahun") or 0) >= TAHUN_BKU_MULAI and t.get("rapbs_periode_arkas_id")
    }
    rp_obj_2027 = (
        {rp.arkas_id: rp for rp in RapbsPeriode.objects.filter(arkas_id__in=id_rp_2027)}
        if id_rp_2027
        else {}
    )
    trx_lama = {
        t.arkas_id: t
        for t in Transaksi.objects.filter(asal=Transaksi.ASAL_ARKAS).only("arkas_id", "pos_kas")
    }
    for t in hasil["transaksi"]:
        versi = versi_obj.get(t["arkas_versi_id"])
        kode_bku = t["kode_bku"]
        jenis = Transaksi.JENIS_BELANJA if kode_bku == "BPU" else Transaksi.JENIS_PENERIMAAN
        lama = trx_lama.get(t["arkas_id"])
        defaults = {
            "versi": versi,
            "tahun": t["tahun"],
            "sumber_dana": sumber_map.get(t["sumber_arkas_id"]),
            "tanggal": parse_tanggal(t["tanggal"]),
            "no_bukti": t["no_bukti"],
            "kode_bku": kode_bku,
            "nama_bku": t["nama_bku"],
            "kode_rekening": t["kode_rekening"],
            "uraian": t["uraian"],
            "saldo": t["saldo"],
            "jenis_mutasi": jenis,
            "pos_kas": lama.pos_kas if lama is not None else Transaksi.POS_TUNAI,
            "kelompok_id": kelompok_untuk(t["kode_rekening"]),
            "rapbs_arkas_id": t["rapbs_arkas_id"],
            "uraian_rapbs": t["uraian_rapbs"],
            "program": t["program"],
            "sub_program": t["sub_program"],
            "sub_kegiatan": t["sub_kegiatan"],
            "is_ppn": t["is_ppn"],
            "is_pph_21": t["is_pph_21"],
            "is_pph_22": t["is_pph_22"],
            "is_pph_23": t["is_pph_23"],
            "is_pph_4": t["is_pph_4"],
            "ada_di_arkas": True,
            "fingerprint": t["fingerprint"],
        }
        if int(t.get("tahun") or 0) >= TAHUN_BKU_MULAI:
            id_rp_arkas = t.get("rapbs_periode_arkas_id") or ""
            defaults["rapbs_periode"] = rp_obj_2027.get(id_rp_arkas) if kode_bku == "BPU" else None
            defaults["rapbs_bulan"] = t.get("rapbs_bulan") if kode_bku == "BPU" else None
        Transaksi.objects.update_or_create(arkas_id=t["arkas_id"], defaults=defaults)

    # Transaksi ARKAS yang tidak ada lagi di snapshot
    id_trx_snap = {t["arkas_id"] for t in hasil["transaksi"]}
    Transaksi.objects.filter(asal=Transaksi.ASAL_ARKAS, ada_di_arkas=True).exclude(arkas_id__in=id_trx_snap).update(
        ada_di_arkas=False
    )
    return transisi_aktif


def terapkan_batch(batch_id: int, user=None) -> ImportBatch:
    with transaction.atomic():
        batch = ImportBatch.objects.select_for_update().get(pk=batch_id)
        if batch.status not in ("MENUNGGU_KONFIRMASI",):
            raise ValueError("Batch ini tidak sedang menunggu konfirmasi.")
        batch.status = "BERJALAN"
        batch.diterapkan_oleh = user
        batch.save(update_fields=["status", "diterapkan_oleh"])

    try:
        with buka_snapshot() as snap:
            hasil = ekstrak_arkas(snap)
        ringkasan = bandingkan(hasil)
        with transaction.atomic():
            batch = ImportBatch.objects.select_for_update().get(pk=batch_id)
            if not ringkasan["ada_perubahan"]:
                batch.status = "TIDAK_ADA_PERUBAHAN"
                batch.ringkasan = ringkasan
                batch.sumber_hash = hasil["hash"]
                batch.pesan = "Data ARKAS sudah sama dengan data lokal saat konfirmasi. Tidak ada yang diimpor."
                batch.selesai = dj_tz.now()
                batch.save()
                _catat_audit(user, "SYNC_TERAPKAN", "ImportBatch", str(batch.pk), batch.pesan, {"status": batch.status})
                return batch

            # Simpan ringkasan sebagai jejak, lalu terapkan.
            transisi_aktif = _terapkan_snapshot(hasil, batch, user) or []
            batch.status = "DITERAPKAN"
            batch.ringkasan = ringkasan
            batch.sumber_hash = hasil["hash"]
            batch.pesan = (
                f"Sync diterapkan: {len(ringkasan['versi_baru'])} versi baru, "
                f"{len(ringkasan['versi_berubah'])} versi berubah, "
                f"{ringkasan['transaksi_baru']} transaksi baru, "
                f"{ringkasan['transaksi_berubah']} transaksi berubah, "
                f"{ringkasan['transaksi_dihapus']} transaksi dihapus."
            )
            batch.selesai = dj_tz.now()
            batch.diterapkan_pada = dj_tz.now()
            batch.diterapkan_oleh = user
            batch.save()
            _catat_audit(
                user,
                "SYNC_TERAPKAN",
                "ImportBatch",
                str(batch.pk),
                batch.pesan,
                {
                    "hash": hasil["hash"],
                    "versi_baru": [v["arkas_id"] for v in ringkasan["versi_baru"]],
                    "versi_berubah": [v["arkas_id"] for v in ringkasan["versi_berubah"]],
                    "tahun": ringkasan["tahun_terdampak"],
                    "anomali": ringkasan["anomali_baru"],
                    "transisi_aktif": transisi_aktif,
                },
            )
            return batch
    except ArkasError as exc:
        ImportBatch.objects.filter(pk=batch_id).update(status="GAGAL", pesan=str(exc), selesai=dj_tz.now())
        raise
    except Exception as exc:  # noqa: BLE001
        log.exception("Gagal menerapkan batch sync #%s", batch_id)
        ImportBatch.objects.filter(pk=batch_id).update(status="GAGAL", pesan=f"Kesalahan tak terduga: {exc}", selesai=dj_tz.now())
        raise


def batalkan_batch(batch_id: int, user=None) -> None:
    batch = ImportBatch.objects.get(pk=batch_id)
    if batch.status == "MENUNGGU_KONFIRMASI":
        batch.status = "DIBATALKAN"
        batch.pesan = "Dibatalkan oleh pengguna."
        batch.selesai = dj_tz.now()
        batch.save(update_fields=["status", "pesan", "selesai"])
        _catat_audit(user, "SYNC_BATAL", "ImportBatch", str(batch.pk), batch.pesan, {})


def _catat_audit(user, aksi: str, objek: str, objek_id: str, keterangan: str = "", detail: dict | None = None) -> None:
    pengguna = user if (user is not None and getattr(user, "is_authenticated", False)) else None
    AuditLog.objects.create(
        pengguna=pengguna, aksi=aksi, objek=objek, objek_id=objek_id, keterangan=keterangan, detail=detail or {}
    )
