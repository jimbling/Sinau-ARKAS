"""Analisis relevansi dokumen acuan (RKT/RKAS/RKJM lama) terhadap Rapor Pendidikan terbaru."""
from __future__ import annotations

import difflib
import re

from ..models import RaporPendidikan
from .analisis import _cari_indikator, daftar_prioritas, fmt_angka, indikator_utama, indikator_sub


def normalisasi(teks: str) -> str:
    teks = (teks or "").lower()
    teks = re.sub(r"^\s*[a-z](?:\.\d+)+\s*", "", teks)
    teks = re.sub(r"[^a-z0-9\s]", " ", teks)
    teks = re.sub(r"\s+", " ", teks).strip()
    return teks


STOP = {"dan", "di", "ke", "dari", "yang", "untuk", "pada", "dengan", "dalam", "atau", "serta", "the", "of"}


def token_set(teks: str) -> set[str]:
    return {t for t in normalisasi(teks).split() if t not in STOP and len(t) > 2}


def kemiripan(a: str, b: str) -> float:
    na, nb = normalisasi(a), normalisasi(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    if na in nb or nb in na:
        return 0.92
    ta, tb = token_set(a), token_set(b)
    if ta and tb:
        jaccard = len(ta & tb) / len(ta | tb)
        overlap = len(ta & tb) / min(len(ta), len(tb))
    else:
        jaccard = overlap = 0.0
    rasio = difflib.SequenceMatcher(None, na, nb).ratio()
    return max(rasio, jaccard, overlap * 0.9)


def terbaik(nama: str, kandidat: list[dict], kunci_nama: str = "nama") -> tuple[dict | None, float]:
    skor_terbaik = 0.0
    terpilih = None
    for k in kandidat:
        s = kemiripan(nama, k.get(kunci_nama, ""))
        if s > skor_terbaik:
            skor_terbaik, terpilih = s, k
    return terpilih, skor_terbaik


def analisis_relevansi(acuan: dict, rapor: RaporPendidikan) -> dict:
    """Bandingkan program/indikator dokumen acuan dengan prioritas Rapor terbaru."""
    tahun_rapor = rapor.tahun
    tahun_target = tahun_rapor + 1
    prioritas = daftar_prioritas(rapor)
    utama = indikator_utama(rapor)
    semua_indikator = [
        {
            "kode": i.kode,
            "nama": i.nama,
            "skor": float(i.skor) if i.skor is not None else None,
            "skor_text": i.skor_text,
            "capaian": i.capaian,
            "kategori": i.kategori_capaian,
            "arah": i.arah_perubahan,
            "perubahan_text": i.perubahan_text,
        }
        for i in utama
    ]
    # tambahkan subindikator utama yang menjadi akar masalah
    for i in indikator_sub(rapor):
        if i.skor is None:
            continue
        semua_indikator.append(
            {
                "kode": i.kode,
                "nama": i.nama,
                "skor": float(i.skor),
                "skor_text": i.skor_text,
                "capaian": i.capaian,
                "kategori": i.kategori_capaian,
                "arah": i.arah_perubahan,
                "perubahan_text": i.perubahan_text,
                "sub": True,
            }
        )
    prioritas_map = {
        p["indikator_kode"]: {
            "kode": p["indikator_kode"],
            "nama": p["indikator_nama"],
            "capaian": p["capaian"],
            "skor_text": p["skor_text"],
            "akar": [a["akar_nama"] for a in p["akar_masalah"] if a["akar_nama"]],
        }
        for p in prioritas
    }
    nama_prioritas = [{"kode": v["kode"], "nama": v["nama"], "ref": v} for v in prioritas_map.values()]

    # Kelompokkan program acuan per indikator
    grup_lama: dict[str, dict] = {}
    for prog in acuan.get("program", []):
        nama = (prog.get("indikator") or "").strip()
        if not nama:
            continue
        if nama not in grup_lama:
            grup_lama[nama] = {"indikator": nama, "akar": [], "kegiatan": []}
        if prog.get("akar") and prog["akar"] not in grup_lama[nama]["akar"]:
            grup_lama[nama]["akar"].append(prog["akar"])
        keg = prog.get("kegiatan") or prog.get("benahi")
        if keg and keg not in grup_lama[nama]["kegiatan"]:
            grup_lama[nama]["kegiatan"].append(keg)

    evaluasi_indikator: list[dict] = []
    cocok_prioritas_baru: set[str] = set()
    for nama_lama, g in grup_lama.items():
        # cocokkan dulu ke indikator prioritas baru, lalu ke semua indikator
        p_match, skor_p = terbaik(nama_lama, nama_prioritas)
        if p_match is None or skor_p < 0.58:
            p_match = None
        if p_match:
            ref = p_match["ref"]
            cocok_prioritas_baru.add(ref["kode"])
            ind_baru = _cari_indikator(rapor, ref["kode"])
            status = "MASIH_RELEVAN"
            catatan = (
                f"Indikator masih menjadi prioritas PBD {tahun_target} ({ref['kode']} {ref['nama']}). "
                f"Capaian terbaru: {ref['capaian'] or '-'} ({ref['skor_text'] or '-'})."
            )
            if ind_baru and (ind_baru.arah_perubahan == "TURUN" or ind_baru.kategori_capaian in ("Kurang", "Sedang")):
                catatan += (
                    f" Kondisi memburuk/masih perlu penguatan"
                    + (f" ({ind_baru.perubahan_text})" if ind_baru.perubahan_text else "")
                    + "."
                )
            indikator_baru = {
                "kode": ref["kode"],
                "nama": ref["nama"],
                "capaian": ref["capaian"],
                "skor_text": ref["skor_text"],
                "kategori": ind_baru.kategori_capaian if ind_baru else "",
                "arah": ind_baru.arah_perubahan if ind_baru else "",
                "perubahan_text": ind_baru.perubahan_text if ind_baru else "",
            }
            akar_baru = ref["akar"]
            # akar masalah lama yang masih relevan / tidak lagi disebut
            akar_cocok = []
            akar_tidak = []
            for a_lama in g["akar"]:
                m, s = terbaik(a_lama, [{"nama": x} for x in akar_baru])
                if m and s >= 0.58:
                    akar_cocok.append({"lama": a_lama, "baru": m["nama"], "skor": round(s, 2)})
                else:
                    akar_tidak.append(a_lama)
        else:
            ind_baru, skor_i = terbaik(nama_lama, [x for x in semua_indikator if not x.get("sub")])
            if ind_baru and skor_i >= 0.58:
                skor = ind_baru.get("skor")
                if (skor is not None and skor < 60) or ind_baru.get("arah") == "TURUN":
                    status = "MASIH_RELEVAN_SEBAGAI_PENGUATAN"
                    catatan = (
                        f"Tidak lagi masuk daftar prioritas utama PBD {tahun_target}, tetapi capaian "
                        f"{ind_baru['kode']} {ind_baru['nama']} masih {ind_baru.get('capaian') or '-'} "
                        f"({ind_baru.get('skor_text') or '-'})"
                        + (f" dan {ind_baru.get('perubahan_text','').lower()}" if ind_baru.get("perubahan_text") else "")
                        + ", sehingga layak dipertahankan sebagai kegiatan penguatan."
                    )
                else:
                    status = "TIDAK_LAGI_PRIORITAS"
                    catatan = (
                        f"Bukan prioritas PBD {tahun_target}; capaian {ind_baru['kode']} {ind_baru['nama']} "
                        f"sudah {ind_baru.get('capaian') or '-'} ({ind_baru.get('skor_text') or '-'}). "
                        "Kegiatan dapat dikurangi atau dihentikan."
                    )
                indikator_baru = {
                    "kode": ind_baru["kode"],
                    "nama": ind_baru["nama"],
                    "capaian": ind_baru.get("capaian"),
                    "skor_text": ind_baru.get("skor_text"),
                    "kategori": ind_baru.get("kategori"),
                    "arah": ind_baru.get("arah"),
                    "perubahan_text": ind_baru.get("perubahan_text"),
                }
                akar_baru = []
                akar_cocok = []
                akar_tidak = g["akar"]
            else:
                status = "TIDAK_DITEMUKAN_DI_RAPOR"
                catatan = "Nama indikator pada dokumen tidak ditemukan padanannya pada Rapor Pendidikan terbaru; perlu dicek ulang."
                indikator_baru = None
                akar_baru = []
                akar_cocok = []
                akar_tidak = g["akar"]
        evaluasi_indikator.append(
            {
                "indikator_dokumen": nama_lama,
                "jumlah_kegiatan": len(g["kegiatan"]),
                "contoh_kegiatan": g["kegiatan"][:4],
                "akar_dokumen": g["akar"],
                "status": status,
                "indikator_rapor": indikator_baru,
                "akar_baru_prioritas": akar_baru,
                "akar_cocok": akar_cocok,
                "akar_tidak_lagi_prioritas": akar_tidak,
                "catatan": catatan,
            }
        )

    prioritas_baru: list[dict] = []
    for p in prioritas:
        sudah = p["indikator_kode"] in cocok_prioritas_baru
        # cari apakah ada program lama yang mirip akar masalahnya walau indikator beda
        prioritas_baru.append(
            {
                "kode": p["indikator_kode"],
                "nama": p["indikator_nama"],
                "capaian": p["capaian"],
                "skor_text": p["skor_text"],
                "sudah_tercakup": sudah,
                "status": "SUDAH_ADA_DI_DOKUMEN" if sudah else "BARU_PERLU_DITAMBAHKAN",
                "akar_masalah": [a["akar_nama"] for a in p["akar_masalah"]],
            }
        )

    cakupan = (
        sum(1 for p in prioritas_baru if p["sudah_tercakup"]) / len(prioritas_baru)
        if prioritas_baru
        else 0.0
    )

    # Analisis tahun
    tahun_awal = acuan.get("tahun_awal") or acuan.get("tahun")
    tahun_akhir = acuan.get("tahun_akhir") or tahun_awal
    jenis = acuan.get("jenis", "RKT_RKAS")
    if not tahun_awal:
        status_tahun = "TAHUN_TIDAK_TERDETEKSI"
        catatan_tahun = "Tahun dokumen tidak terdeteksi; pastikan periode dokumen sesuai."
    elif tahun_akhir < tahun_target:
        status_tahun = "KADALUWARSA"
        catatan_tahun = (
            f"Dokumen berakhir tahun {tahun_akhir}, sedangkan perencanaan PBD berbasis Rapor "
            f"{tahun_rapor} ditujukan untuk tahun {tahun_target}. Dokumen perlu disusun ulang."
        )
    elif jenis == "RKJM" and tahun_awal <= tahun_target <= tahun_akhir:
        status_tahun = "MASIH_KOMPATIBEL_PERLU_REVISI"
        catatan_tahun = (
            f"Periode RKJM {tahun_awal}-{tahun_akhir} masih mencakup tahun {tahun_target}, tetapi "
            f"baseline, target, dan prioritas perlu diselaraskan dengan Rapor {tahun_rapor}."
        )
    elif tahun_awal <= tahun_target <= tahun_akhir:
        status_tahun = "SESUAI_TAHUN"
        catatan_tahun = f"Tahun dokumen ({tahun_awal}) sesuai dengan tahun perencanaan {tahun_target}."
    else:
        status_tahun = "PERLU_PENYESUAIAN_TAHUN"
        catatan_tahun = f"Tahun dokumen {tahun_awal or '-'} tidak sama dengan tahun perencanaan {tahun_target}."

    tahun_rapor_disebut = acuan.get("tahun_rapor_disebut")
    baseline_diperbarui = bool(tahun_rapor_disebut and tahun_rapor_disebut != tahun_rapor)

    # Akar masalah prioritas terbaru yang belum muncul di dokumen
    akar_baru_total: list[dict] = []
    akar_lama_text = " ".join(a for g in grup_lama.values() for a in g["akar"])
    for p in prioritas:
        for a in p["akar_masalah"]:
            nama = a["akar_nama"] or a["akar_kode"]
            if not nama:
                continue
            s = kemiripan(nama, akar_lama_text) if akar_lama_text else 0
            # lebih akurat: cocokkan per-akar
            skor_maks = max(
                (kemiripan(nama, al) for g in grup_lama.values() for al in g["akar"]),
                default=0.0,
            )
            if skor_maks < 0.58:
                akar_baru_total.append(
                    {
                        "indikator": p["indikator_nama"],
                        "indikator_kode": p["indikator_kode"],
                        "akar_kode": a["akar_kode"],
                        "akar_nama": nama,
                        "rekomendasi_kegiatan": (a.get("kegiatan_arkas") or [])[:3],
                    }
                )

    # Temuan & skor
    temuan: list[str] = []
    if status_tahun == "KADALUWARSA":
        temuan.append(catatan_tahun)
    elif status_tahun.startswith("MASIH_KOMPATIBEL"):
        temuan.append(catatan_tahun)
    if baseline_diperbarui:
        temuan.append(
            f"Dokumen masih mengacu pada data Rapor Pendidikan Tahun {tahun_rapor_disebut}, sedangkan "
            f"data terbaru yang tersedia adalah Tahun {tahun_rapor}. Baseline dan target indikator perlu diperbarui."
        )
    belum = [p for p in prioritas_baru if not p["sudah_tercakup"]]
    if belum:
        temuan.append(
            f"{len(belum)} indikator prioritas Rapor {tahun_rapor} belum tercakup dalam dokumen: "
            + ", ".join(f"{p['kode']} {p['nama']}" for p in belum)
            + "."
        )
    else:
        temuan.append("Seluruh indikator prioritas Rapor terbaru sudah memiliki padanan program dalam dokumen.")
    if akar_baru_total:
        temuan.append(
            f"{len(akar_baru_total)} akar masalah prioritas terbaru belum tampak dalam program dokumen, antara lain: "
            + "; ".join(f"{a['akar_nama']} ({a['indikator_kode']})" for a in akar_baru_total[:5])
            + "."
        )
    tidak_lagi = [e for e in evaluasi_indikator if e["status"] in ("TIDAK_LAGI_PRIORITAS", "TIDAK_DITEMUKAN_DI_RAPOR")]
    if tidak_lagi:
        temuan.append(
            f"{len(tidak_lagi)} indikator pada dokumen tidak lagi menjadi prioritas: "
            + ", ".join(e["indikator_dokumen"] for e in tidak_lagi[:5])
            + "."
        )

    # skor relevansi 0-100
    total_akar_prioritas = sum(len(p["akar_masalah"]) for p in prioritas)
    rasio_akar_belum = (len(akar_baru_total) / total_akar_prioritas) if total_akar_prioritas else 0.0
    skor_cakupan = cakupan * 35
    skor_indikator = (
        sum(1 for e in evaluasi_indikator if e["status"] in ("MASIH_RELEVAN", "MASIH_RELEVAN_SEBAGAI_PENGUATAN"))
        / len(evaluasi_indikator)
        * 15
        if evaluasi_indikator
        else 0
    )
    skor_akar = 30 * max(0.0, 1 - min(1.0, rasio_akar_belum))
    if baseline_diperbarui:
        skor_baseline = 0
    elif tahun_rapor_disebut == tahun_rapor:
        skor_baseline = 10
    else:
        skor_baseline = 5  # tahun rapor tidak disebut eksplisit di dokumen
    skor_tahun = {
        "SESUAI_TAHUN": 10,
        "MASIH_KOMPATIBEL_PERLU_REVISI": 6,
        "PERLU_PENYESUAIAN_TAHUN": 4,
        "KADALUWARSA": 0,
        "TAHUN_TIDAK_TERDETEKSI": 2,
    }.get(status_tahun, 2)
    skor_total = int(round(min(100, skor_cakupan + skor_indikator + skor_akar + skor_baseline + skor_tahun)))
    if status_tahun == "KADALUWARSA":
        skor_total = min(skor_total, 40)
    elif status_tahun == "TAHUN_TIDAK_TERDETEKSI":
        skor_total = min(skor_total, 60)

    if skor_total >= 75:
        putusan = "MASIH RELEVAN — PERLU PEMBARUAN BASELINE/TARGET"
    elif skor_total >= 45:
        putusan = "RELEVAN SEBAGIAN — PERLU REVISI PRIORITAS, AKAR MASALAH, DAN TARGET"
    else:
        putusan = "PERLU DISUSUN ULANG"

    tindakan: list[str] = []
    if status_tahun == "KADALUWARSA":
        tindakan.append(f"Susun dokumen baru untuk tahun {tahun_target} berdasarkan Rapor Pendidikan {tahun_rapor}.")
    elif jenis == "RKJM":
        tindakan.append(
            f"Perbarui RKJM agar periodisasinya mencakup {tahun_target} (mis. {tahun_target}-{tahun_target+3}), "
            f"dengan baseline Rapor {tahun_rapor} dan target tahunan yang terukur."
        )
    if baseline_diperbarui:
        tindakan.append(f"Ganti seluruh data baseline lama (Rapor {tahun_rapor_disebut}) dengan data Rapor {tahun_rapor}.")
    if belum:
        tindakan.append(
            "Tambahkan program untuk prioritas baru: "
            + "; ".join(f"{p['kode']} {p['nama']}" for p in belum)
            + "."
        )
    if akar_baru_total:
        tindakan.append(
            "Sesuaikan kegiatan benahi agar menjawab akar masalah terbaru, khususnya: "
            + "; ".join(a["akar_nama"] for a in akar_baru_total[:4])
            + "."
        )
    if tidak_lagi:
        tindakan.append(
            "Kaji ulang/hentikan kegiatan untuk indikator yang tidak lagi prioritas: "
            + ", ".join(e["indikator_dokumen"] for e in tidak_lagi[:5])
            + "."
        )
    tindakan.append(
        "Tandai setiap kegiatan RKAS dengan sumber pembiayaan (BOS/Non-BOS/Belum ditentukan) sesuai ketentuan BOSP."
    )

    return {
        "tahun_rapor": tahun_rapor,
        "tahun_target": tahun_target,
        "jenis": jenis,
        "tahun_dokumen_awal": tahun_awal,
        "tahun_dokumen_akhir": tahun_akhir,
        "tahun_rapor_disebut": tahun_rapor_disebut,
        "baseline_diperbarui": baseline_diperbarui,
        "status_tahun": status_tahun,
        "catatan_tahun": catatan_tahun,
        "skor_relevansi": skor_total,
        "putusan": putusan,
        "cakupan_prioritas_persen": round(cakupan * 100, 1),
        "evaluasi_indikator": evaluasi_indikator,
        "prioritas_rapor_terbaru": prioritas_baru,
        "akar_baru_belum_tercakup": akar_baru_total,
        "temuan": temuan,
        "tindakan": tindakan,
        "ringkasan": {
            "jumlah_indikator_dokumen": len(evaluasi_indikator),
            "jumlah_indikator_prioritas_baru": len(prioritas_baru),
            "jumlah_prioritas_tercakup": sum(1 for p in prioritas_baru if p["sudah_tercakup"]),
            "jumlah_akar_baru": len(akar_baru_total),
            "jumlah_akar_prioritas": total_akar_prioritas,
            "jumlah_program_dokumen": acuan.get("jumlah_program", 0),
        },
    }
