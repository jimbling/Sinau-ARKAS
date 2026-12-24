"""Perbandingan versi anggaran (AWAL / PERGESERAN / PERUBAHAN) dan dampak realisasi.

Modul ini hanya MEMBACA data lokal (PostgreSQL arkas_bridge) dan data hasil ekstraksi
snapshot ARKAS. Tidak pernah menulis ke ARKAS dan tidak mengubah transaksi lama.

Kunci pencocokan realisasi antarversi adalah ``(tahun, sumber dana, bulan RAPBS,
kode rekening)``, bukan ID baris RAPBS ARKAS, karena setiap versi ARKAS membuat ID
``rapbs`` / ``rapbs_periode`` yang baru.
"""
from __future__ import annotations

from collections import defaultdict

from .mapping import BULAN_ID, KELOMPOK_KODE, KELOMPOK_NAMA, format_rupiah
from .models import KelompokBelanja, SumberDana, Transaksi, label_versi_dari
from .services import (
    JENIS_REALISASI,
    KODE_BKU_REALISASI,
    TAHUN_BKU_MULAI,
    kelompok_untuk_kode,
    peta_kelompok_override,
)


# ---------------------------------------------------------------------------
# Normalisasi data versi (model DB maupun dict snapshot ARKAS)
# ---------------------------------------------------------------------------
def _pagu_lengkap(pagu: dict | None) -> dict[str, int]:
    data = pagu or {}
    return {kode: int(data.get(kode) or 0) for kode in KELOMPOK_KODE}


def _float_atau_none(nilai):
    if nilai is None or nilai == "":
        return None
    try:
        return float(nilai)
    except (TypeError, ValueError):
        return None


def _norm_rp(rp: dict) -> dict:
    return {
        "bulan": int(rp.get("bulan") or 0),
        "kode_rekening": (rp.get("kode_rekening") or "").strip(),
        "nama_rekening": (rp.get("nama_rekening") or "").strip(),
        "uraian": (rp.get("uraian") or "").strip(),
        "volume": _float_atau_none(rp.get("volume")),
        "satuan": (rp.get("satuan") or "").strip(),
        "harga_satuan": int(rp.get("harga_satuan") or 0),
        "jumlah": int(rp.get("jumlah") or 0),
    }


def data_versi_db(versi) -> dict:
    """Normalisasi AnggaranVersi model menjadi dict pembanding."""
    pagu = {}
    for p in versi.pagu.all():
        try:
            pagu[p.kelompok.kode] = int(p.pagu or 0)
        except KelompokBelanja.DoesNotExist:
            continue
    rapbs_periode = []
    for rp in versi.rapbs_periode.all():
        rapbs_periode.append(
            {
                "bulan": rp.bulan,
                "kode_rekening": rp.kode_rekening,
                "nama_rekening": rp.nama_rekening,
                "uraian": rp.uraian,
                "volume": rp.volume,
                "satuan": rp.satuan,
                "harga_satuan": rp.harga_satuan,
                "jumlah": rp.jumlah,
            }
        )
    sumber_arkas_id = None
    if versi.sumber_dana_id:
        try:
            sumber_arkas_id = versi.sumber_dana.arkas_id
        except SumberDana.DoesNotExist:
            sumber_arkas_id = None
    return {
        "arkas_id": versi.arkas_id,
        "tahun": versi.tahun,
        "sumber_arkas_id": sumber_arkas_id,
        "nama_sumber_dana": versi.nama_sumber_dana,
        "is_revisi": versi.is_revisi,
        "jenis_versi": versi.jenis_versi,
        "nomor_versi": versi.nomor_versi,
        "label_versi": versi.label_versi,
        "is_approve": bool(versi.is_approve),
        "total_pagu": int(versi.total_pagu or 0),
        "pagu": _pagu_lengkap(pagu),
        "rapbs_periode": [_norm_rp(x) for x in rapbs_periode],
    }


def data_versi_snapshot(v: dict) -> dict:
    """Normalisasi dict versi hasil ``ekstrak_arkas`` menjadi dict pembanding."""
    label = label_versi_dari(v.get("is_revisi"))
    return {
        "arkas_id": v.get("arkas_id") or "",
        "tahun": int(v.get("tahun") or 0),
        "sumber_arkas_id": v.get("sumber_arkas_id"),
        "nama_sumber_dana": v.get("nama_sumber_dana") or "",
        "is_revisi": int(v.get("is_revisi") or 0),
        "jenis_versi": v.get("jenis_versi") or "AWAL",
        "nomor_versi": int(v.get("nomor_versi") or 0),
        "label_versi": label,
        "is_approve": bool(v.get("is_approve")),
        "total_pagu": int(v.get("total_pagu") or 0),
        "pagu": _pagu_lengkap(v.get("pagu")),
        "rapbs_periode": [_norm_rp(x) for x in (v.get("rapbs_periode") or [])],
    }


# ---------------------------------------------------------------------------
# Perbandingan isi versi (pagu, item RAPBS)
# ---------------------------------------------------------------------------
def _item_map(data: dict) -> dict[tuple, list[dict]]:
    """Kelompokkan detail RAPBS per (bulan, kode, uraian, satuan)."""
    hasil: dict[tuple, list[dict]] = defaultdict(list)
    for rp in data.get("rapbs_periode") or []:
        kunci = (
            int(rp.get("bulan") or 0),
            (rp.get("kode_rekening") or "").strip(),
            (rp.get("uraian") or "").strip(),
            (rp.get("satuan") or "").strip(),
        )
        hasil[kunci].append(
            {
                "volume": _float_atau_none(rp.get("volume")),
                "satuan": (rp.get("satuan") or "").strip(),
                "harga_satuan": int(rp.get("harga_satuan") or 0),
                "jumlah": int(rp.get("jumlah") or 0),
            }
        )
    for baris in hasil.values():
        baris.sort(
            key=lambda r: (
                r["volume"] is not None,
                r["volume"] or 0.0,
                r["harga_satuan"],
                r["jumlah"],
            )
        )
    return hasil


def _kode_map(data: dict) -> dict[tuple[int, str], dict]:
    """Total anggaran per (bulan, kode rekening) + salah satu uraian/nama."""
    hasil: dict[tuple[int, str], dict] = {}
    for rp in data.get("rapbs_periode") or []:
        kunci = (int(rp.get("bulan") or 0), (rp.get("kode_rekening") or "").strip())
        if kunci not in hasil:
            hasil[kunci] = {"jumlah": 0, "uraian": (rp.get("nama_rekening") or rp.get("uraian") or "").strip()}
        hasil[kunci]["jumlah"] += int(rp.get("jumlah") or 0)
        if not hasil[kunci]["uraian"]:
            hasil[kunci]["uraian"] = (rp.get("nama_rekening") or rp.get("uraian") or "").strip()
    return hasil


def _nama_bulan(bulan: int) -> str:
    if 1 <= int(bulan or 0) <= 12:
        return BULAN_ID[int(bulan) - 1]
    return str(bulan or "")


def _teks_volume(vol) -> str:
    if vol is None:
        return "-"
    try:
        f = float(vol)
    except (TypeError, ValueError):
        return str(vol)
    return str(int(f)) if f.is_integer() else f"{f:g}"


def _teks_detail(rows: list[dict]) -> str:
    bagian = []
    for r in rows or []:
        vol = _teks_volume(r.get("volume"))
        satuan = r.get("satuan") or ""
        harga = format_rupiah(r.get("harga_satuan") or 0)
        jumlah = format_rupiah(r.get("jumlah") or 0)
        bagian.append(f"{vol} {satuan} x Rp {harga} = Rp {jumlah}".replace("  ", " ").strip())
    return "; ".join(bagian)


def _teks_delta(pagu_baris: list[dict]) -> str:
    bagian = []
    for r in pagu_baris:
        if r["delta"] > 0:
            bagian.append(f"{r['nama']} +Rp {format_rupiah(r['delta'])}")
        elif r["delta"] < 0:
            bagian.append(f"{r['nama']} -Rp {format_rupiah(abs(r['delta']))}")
    return "; ".join(bagian)


def bandingkan_data(lama: dict, baru: dict) -> dict:
    """Bandingkan dua data versi (lama/induk vs baru) tanpa analisis realisasi."""
    pagu_lama = _pagu_lengkap(lama.get("pagu"))
    pagu_baru = _pagu_lengkap(baru.get("pagu"))
    pagu_baris = []
    for kode in KELOMPOK_KODE:
        n_lama = int(pagu_lama.get(kode, 0))
        n_baru = int(pagu_baru.get(kode, 0))
        delta = n_baru - n_lama
        pagu_baris.append(
            {
                "kode": kode,
                "nama": KELOMPOK_NAMA.get(kode, kode),
                "lama": n_lama,
                "baru": n_baru,
                "delta": delta,
                "status": "naik" if delta > 0 else ("turun" if delta < 0 else "tetap"),
            }
        )
    total_lama = sum(int(pagu_lama.get(k, 0)) for k in KELOMPOK_KODE)
    total_baru = sum(int(pagu_baru.get(k, 0)) for k in KELOMPOK_KODE)
    total_delta = total_baru - total_lama

    # Ringkasan nominal per (bulan, kode rekening)
    kode_lama = _kode_map(lama)
    kode_baru = _kode_map(baru)
    kode_berubah = []
    for kunci in sorted(set(kode_lama) | set(kode_baru)):
        l = int((kode_lama.get(kunci) or {}).get("jumlah", 0))
        b = int((kode_baru.get(kunci) or {}).get("jumlah", 0))
        if kunci not in kode_lama:
            status = "baru"
        elif kunci not in kode_baru:
            status = "dihapus"
        elif l != b:
            status = "berubah"
        else:
            status = "tetap"
        if status == "tetap":
            continue
        uraian = (kode_baru.get(kunci) or {}).get("uraian") or (kode_lama.get(kunci) or {}).get("uraian") or ""
        kode_berubah.append(
            {
                "bulan": kunci[0],
                "bulan_nama": _nama_bulan(kunci[0]),
                "kode_rekening": kunci[1],
                "uraian": uraian,
                "lama": l,
                "baru": b,
                "delta": b - l,
                "status": status,
            }
        )

    # Detail item per (bulan, kode, uraian, satuan): nilai volume/harga/jumlah
    item_lama = _item_map(lama)
    item_baru = _item_map(baru)
    jumlah_item = {"tetap": 0, "berubah": 0, "baru": 0, "dihapus": 0}
    item_berubah: list[dict] = []
    item_baru_saja: list[dict] = []
    item_dihapus: list[dict] = []
    for kunci in sorted(set(item_lama) | set(item_baru)):
        lrows = item_lama.get(kunci, [])
        brows = item_baru.get(kunci, [])
        bulan, kode, uraian, satuan = kunci
        if lrows and brows and lrows == brows:
            jumlah_item["tetap"] += len(lrows)
            continue
        rec = {
            "bulan": bulan,
            "bulan_nama": _nama_bulan(bulan),
            "kode_rekening": kode,
            "uraian": uraian,
            "satuan": satuan,
            "lama": lrows,
            "baru": brows,
            "lama_teks": _teks_detail(lrows),
            "baru_teks": _teks_detail(brows),
        }
        if lrows and brows:
            rec["status"] = "berubah"
            jumlah_item["berubah"] += max(len(lrows), len(brows))
            item_berubah.append(rec)
        elif brows:
            rec["status"] = "baru"
            jumlah_item["baru"] += len(brows)
            item_baru_saja.append(rec)
        else:
            rec["status"] = "dihapus"
            jumlah_item["dihapus"] += len(lrows)
            item_dihapus.append(rec)

    catatan: list[str] = []
    peringatan: list[str] = []
    jenis = (baru.get("jenis_versi") or "").upper()
    ada_delta = any(r["delta"] != 0 for r in pagu_baris)
    if ada_delta:
        teks = _teks_delta(pagu_baris)
        if jenis == "PERGESERAN":
            peringatan.append(
                "Pergeseran seharusnya tidak mengubah pagu kelompok. Sumber ARKAS menunjukkan "
                f"perubahan pagu: {teks}. Perlu dicek di ARKAS; data tetap diimpor apa adanya."
            )
        elif jenis == "PERUBAHAN":
            catatan.append(
                "PERUBAHAN boleh mengubah pagu lintas kelompok: " + teks + "."
            )

    return {
        "pagu_baris": pagu_baris,
        "total_lama": total_lama,
        "total_baru": total_baru,
        "total_delta": total_delta,
        "ada_delta_pagu": ada_delta,
        "jumlah_item": jumlah_item,
        "kode_berubah": kode_berubah,
        "item_berubah": item_berubah,
        "item_baru": item_baru_saja,
        "item_dihapus": item_dihapus,
        "catatan": catatan,
        "peringatan": peringatan,
    }


# ---------------------------------------------------------------------------
# Dampak ke realisasi berjalan (khusus tahun >= TAHUN_BKU_MULAI / 2027+)
# ---------------------------------------------------------------------------
def analisis_dampak(data_baru: dict, sumber=None) -> dict | None:
    """Hitung dampak versi baru ke realisasi berjalan. Tahun arsip diabaikan."""
    tahun = int(data_baru.get("tahun") or 0)
    if tahun < TAHUN_BKU_MULAI:
        return None

    sid = data_baru.get("sumber_arkas_id")
    if sumber is None:
        if sid is None:
            sumber = None
            trx_qs = Transaksi.objects.filter(sumber_dana__isnull=True)
        else:
            sumber = SumberDana.objects.filter(arkas_id=sid).first()
            trx_qs = Transaksi.objects.filter(sumber_dana=sumber) if sumber else Transaksi.objects.none()
    else:
        trx_qs = Transaksi.objects.filter(sumber_dana=sumber)

    trx_qs = (
        trx_qs.filter(
            tahun=tahun,
            ada_di_arkas=True,
            kode_bku__in=KODE_BKU_REALISASI,
            jenis_mutasi__in=JENIS_REALISASI,
            saldo__gt=0,
        )
        .select_related("kelompok", "rapbs_periode")
        .order_by("tanggal", "id")
    )
    semua = list(trx_qs)

    # Realisasi per kelompok memakai pemetaan efektif (sama dengan Rekapitulasi).
    override_map = peta_kelompok_override()
    kelompok_by_kode = {k.kode: k for k in KelompokBelanja.objects.all()}
    real_kel: dict[str, int] = defaultdict(int)
    for t in semua:
        kel = kelompok_untuk_kode(t.kode_rekening, override_map, kelompok_by_kode) or t.kelompok
        if kel is not None:
            real_kel[kel.kode] += int(t.saldo or 0)

    pagu_map = _pagu_lengkap(data_baru.get("pagu"))
    baris = []
    total_pagu = total_real = 0
    peringatan: list[str] = []
    for kode in KELOMPOK_KODE:
        pagu = int(pagu_map.get(kode, 0))
        real = int(real_kel.get(kode, 0))
        sisa = pagu - real
        melebihi = real > pagu
        baris.append(
            {
                "kode": kode,
                "nama": KELOMPOK_NAMA.get(kode, kode),
                "pagu": pagu,
                "realisasi": real,
                "sisa": sisa,
                "melebihi": melebihi,
            }
        )
        total_pagu += pagu
        total_real += real
        if melebihi:
            peringatan.append(
                f"Pagu {KELOMPOK_NAMA.get(kode, kode)} versi baru Rp {format_rupiah(pagu)} lebih kecil "
                f"dari realisasi berjalan Rp {format_rupiah(real)} (kurang Rp {format_rupiah(real - pagu)}). "
                "Realisasi lama tetap tercatat; realisasi baru tetap diblokir."
            )

    # Pemakaian item RAPBS antarversi: kunci (bulan, kode rekening)
    per_kode_baru: dict[tuple[int, str], int] = defaultdict(int)
    nama_kode_baru: dict[tuple[int, str], str] = {}
    for rp in data_baru.get("rapbs_periode") or []:
        kunci = (int(rp.get("bulan") or 0), (rp.get("kode_rekening") or "").strip())
        per_kode_baru[kunci] += int(rp.get("jumlah") or 0)
        nama_kode_baru.setdefault(
            kunci, (rp.get("nama_rekening") or rp.get("uraian") or "").strip()
        )

    real_item: dict[tuple[int, str], int] = defaultdict(int)
    transaksi_tanpa_padanan: list[dict] = []
    for t in semua:
        if not (t.kode_bku == "BPU" and t.jenis_mutasi == Transaksi.JENIS_BELANJA):
            continue
        rp = t.rapbs_periode if t.rapbs_periode_id else None
        bulan = t.rapbs_bulan or (rp.bulan if rp is not None else None)
        kode = ((rp.kode_rekening if rp is not None else "") or t.kode_rekening or "").strip()
        kunci = (int(bulan or 0), kode) if bulan and kode else None
        if kunci and kunci in per_kode_baru:
            real_item[kunci] += int(t.saldo or 0)
            continue
        transaksi_tanpa_padanan.append(
            {
                "pk": t.pk,
                "no_bukti": t.no_bukti or "-",
                "tanggal": t.tanggal.isoformat() if t.tanggal else "",
                "asal": t.asal,
                "asal_label": t.get_asal_display(),
                "kode_rekening": kode or "-",
                "uraian": (t.uraian or "").strip() or (t.uraian_rapbs or ""),
                "saldo": int(t.saldo or 0),
                "bulan": int(bulan) if bulan else None,
                "bulan_nama": _nama_bulan(bulan) if bulan else "-",
            }
        )

    item_kurang = []
    for kunci, real in sorted(real_item.items()):
        anggaran = int(per_kode_baru.get(kunci, 0))
        if real > anggaran:
            item_kurang.append(
                {
                    "bulan": kunci[0],
                    "bulan_nama": _nama_bulan(kunci[0]),
                    "kode_rekening": kunci[1],
                    "uraian": nama_kode_baru.get(kunci, ""),
                    "anggaran_baru": anggaran,
                    "realisasi": real,
                    "kekurangan": real - anggaran,
                }
            )
    if transaksi_tanpa_padanan:
        peringatan.append(
            f"{len(transaksi_tanpa_padanan)} transaksi BPU berjalan belum menemukan padanan "
            "anggaran induk (bulan + kode rekening) di versi baru. Transaksi lama tetap tercatat; "
            "realisasi berikutnya harus memilih RAPBS versi baru."
        )
    if item_kurang:
        peringatan.append(
            f"{len(item_kurang)} anggaran induk (bulan + kode rekening) di versi baru lebih kecil "
            "dari realisasi yang sudah berjalan."
        )

    nama_sumber = (
        sumber.nama
        if sumber is not None
        else (data_baru.get("nama_sumber_dana") or "")
    )
    return {
        "ada": True,
        "tahun": tahun,
        "sumber_nama": nama_sumber,
        "baris": baris,
        "total_pagu": total_pagu,
        "total_realisasi": total_real,
        "total_sisa": total_pagu - total_real,
        "ada_melebihi": any(b["melebihi"] for b in baris),
        "transaksi_tanpa_padanan": transaksi_tanpa_padanan,
        "item_kurang": item_kurang,
        "peringatan": peringatan,
    }


def _susun_perbandingan(
    lama: dict,
    baru: dict,
    *,
    status_aktif_label: str,
    status_aktif_kelas: str,
) -> dict:
    hasil = bandingkan_data(lama, baru)
    hasil.update(
        {
            "baru_arkas_id": baru.get("arkas_id"),
            "lama_arkas_id": lama.get("arkas_id"),
            "baru_label": baru.get("label_versi") or "",
            "lama_label": lama.get("label_versi") or "",
            "jenis_versi": baru.get("jenis_versi") or "",
            "is_approve_baru": bool(baru.get("is_approve")),
            "mode_uji_coba": bool(
                int(baru.get("tahun") or 0) >= TAHUN_BKU_MULAI and not baru.get("is_approve")
            ),
            "status_aktif_label": status_aktif_label,
            "status_aktif_kelas": status_aktif_kelas,
        }
    )
    dampak = analisis_dampak(baru)
    hasil["dampak"] = dampak
    if dampak:
        hasil["peringatan"].extend(dampak.get("peringatan") or [])
    return hasil


def status_versi_model(versi) -> tuple[str, str]:
    """Label & kelas badge status versi (Aktif vs riwayat vs calon belum disahkan)."""
    if versi.is_terkini:
        if versi.tahun >= TAHUN_BKU_MULAI and not versi.is_approve:
            return ("Aktif - belum disahkan (uji coba)", "badge-warn")
        return ("Aktif", "badge-primary")
    if versi.tahun >= TAHUN_BKU_MULAI and not versi.is_approve:
        return ("Calon perubahan (belum disahkan, nonaktif)", "badge-warn")
    return ("Riwayat (nonaktif)", "badge-muted")


def perbandingan_model(versi, induk=None) -> dict | None:
    """Perbandingan versi DB terhadap versi induknya (termasuk dampak realisasi).

    Tahun arsip <= 2026 diabaikan (tidak dibuat perbandingan/dampak baru).
    """
    if int(getattr(versi, "tahun", 0) or 0) < TAHUN_BKU_MULAI:
        return None
    if induk is None:
        if versi.induk_id:
            induk = versi.induk
        elif versi.induk_arkas_id:
            from .models import AnggaranVersi

            induk = AnggaranVersi.objects.filter(arkas_id=versi.induk_arkas_id).first()
    if induk is None:
        return None
    label, kelas = status_versi_model(versi)
    data_lama = data_versi_db(induk)
    data_baru = data_versi_db(versi)
    return _susun_perbandingan(data_lama, data_baru, status_aktif_label=label, status_aktif_kelas=kelas)


def perbandingan_snapshot(
    baru_snapshot: dict,
    data_lama: dict,
    label_lama: str,
    *,
    status_aktif_label: str,
    status_aktif_kelas: str,
) -> dict:
    """Perbandingan versi calon (dict snapshot ARKAS) terhadap data lama."""
    data_baru = data_versi_snapshot(baru_snapshot)
    data_lama = {**data_lama, "label_versi": label_lama}
    return _susun_perbandingan(
        data_lama, data_baru, status_aktif_label=status_aktif_label, status_aktif_kelas=status_aktif_kelas
    )
