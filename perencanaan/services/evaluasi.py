"""Evaluasi kesiapan dokumen perencanaan (otomatis & bahan evaluasi manual)."""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from django.db.models import Sum

from ..models import DokumenPerencanaan, EvaluasiDokumen
from .analisis import daftar_prioritas


def ringkas_keuangan(dok: DokumenPerencanaan) -> dict:
    agg = dok.anggaran.values("sumber_pembiayaan").annotate(total=Sum("total"))
    per = {a["sumber_pembiayaan"]: a["total"] or Decimal("0") for a in agg}
    total = sum(per.values(), Decimal("0"))
    bos = per.get("BOS", Decimal("0"))
    non_bos = per.get("NON_BOS", Decimal("0"))
    belum = per.get("BELUM_DITENTUKAN", Decimal("0"))
    return {"total": total, "bos": bos, "non_bos": non_bos, "belum": belum, "per_sumber": per}


def hitung_ulang_total(dok: DokumenPerencanaan) -> dict:
    r = ringkas_keuangan(dok)
    dok.total_estimasi = r["total"]
    dok.total_bos = r["bos"]
    dok.total_non_bos = r["non_bos"]
    dok.total_belum = r["belum"]
    dok.save(update_fields=["total_estimasi", "total_bos", "total_non_bos", "total_belum", "diperbarui_pada"])
    return r


def nilai_dokumen(dok: DokumenPerencanaan) -> dict:
    """Hitung temuan, skor, dan rekomendasi tanpa menyimpan."""
    keuangan = ringkas_keuangan(dok)
    program = list(dok.program.all())
    anggaran = list(dok.anggaran.all())
    temuan: list[dict] = []
    rekomendasi: list[str] = []

    prioritas = daftar_prioritas(dok.rapor) if dok.rapor else []
    kode_prioritas = {p["indikator_kode"] for p in prioritas if p["indikator_kode"]}
    kode_program = {p.indikator_kode for p in program if p.indikator_kode}
    cakupan = (len(kode_prioritas & kode_program) / len(kode_prioritas)) if kode_prioritas else (1.0 if program else 0.0)
    if kode_prioritas:
        belum_tercakup = sorted(kode_prioritas - kode_program)
        if belum_tercakup:
            temuan.append(
                {
                    "level": "danger",
                    "judul": "Cakupan prioritas belum lengkap",
                    "pesan": f"{len(belum_tercakup)} indikator prioritas belum memiliki kegiatan: {', '.join(belum_tercakup)}.",
                }
            )
            rekomendasi.append("Tambahkan kegiatan untuk indikator prioritas yang belum tercakup.")
        else:
            temuan.append(
                {
                    "level": "ok",
                    "judul": "Cakupan prioritas lengkap",
                    "pesan": f"Seluruh {len(kode_prioritas)} indikator prioritas Rapor Pendidikan sudah memiliki kegiatan.",
                }
            )

    perlu_biaya = [p for p in program if p.perlu_biaya]
    berbiaya_tanpa_anggaran = [p for p in perlu_biaya if not p.anggaran.exists()]
    if berbiaya_tanpa_anggaran:
        temuan.append(
            {
                "level": "warn",
                "judul": "Kegiatan berbiaya belum masuk RKAS",
                "pesan": f"{len(berbiaya_tanpa_anggaran)} kegiatan ditandai memerlukan biaya tetapi belum memiliki baris anggaran.",
            }
        )
        rekomendasi.append("Buat baris RKAS untuk kegiatan yang ditandai memerlukan biaya.")
    elif perlu_biaya:
        temuan.append(
            {
                "level": "ok",
                "judul": "Konsistensi program–anggaran",
                "pesan": f"Seluruh {len(perlu_biaya)} kegiatan berbiaya sudah tertaut ke baris RKAS.",
            }
        )

    if not program:
        temuan.append({"level": "danger", "judul": "Belum ada kegiatan", "pesan": "Dokumen belum memiliki daftar kegiatan program."})

    n_anggaran = len(anggaran)
    n_belum = sum(1 for a in anggaran if a.sumber_pembiayaan == "BELUM_DITENTUKAN")
    n_non = sum(1 for a in anggaran if a.sumber_pembiayaan == "NON_BOS")
    n_bos = sum(1 for a in anggaran if a.sumber_pembiayaan == "BOS")
    n_manual = sum(1 for a in anggaran if a.status_penanda == "MANUAL")
    if n_belum:
        temuan.append(
            {
                "level": "warn",
                "judul": "Sumber pembiayaan perlu ditentukan manual",
                "pesan": (
                    f"{n_belum} dari {n_anggaran} baris RKAS masih berstatus 'Belum ditentukan' "
                    f"(nilai Rp {int(keuangan['belum']):,}). Tentukan apakah memakai BOS, non-BOS, atau ditunda."
                ).replace(",", "."),
            }
        )
        rekomendasi.append("Tinjau kolom penanda sumber pembiayaan pada baris RKAS yang berstatus belum ditentukan.")
    elif anggaran:
        temuan.append(
            {
                "level": "ok",
                "judul": "Sumber pembiayaan sudah ditentukan",
                "pesan": f"Semua baris RKAS sudah memiliki penanda sumber pembiayaan ({n_bos} BOS, {n_non} non-BOS, {n_manual} disetujui manual).",
            }
        )
    if n_non:
        temuan.append(
            {
                "level": "info",
                "judul": "Kegiatan non-BOS",
                "pesan": f"{n_non} baris RKAS ditandai bersumber non-BOS. Pastikan kesediaan dana komite/PBPSD/APBD/swadaya.",
            }
        )

    pagu_bos = dok.satuan.dana_bos or Decimal("0")
    if pagu_bos > 0:
        if keuangan["bos"] > pagu_bos:
            temuan.append(
                {
                    "level": "danger",
                    "judul": "Usulan BOS melebihi pagu",
                    "pesan": (
                        f"Total usulan bersumber BOS Rp {int(keuangan['bos']):,} melebihi pagu BOS/BOSP "
                        f"Rp {int(pagu_bos):,} (selisih Rp {int(keuangan['bos'] - pagu_bos):,})."
                    ).replace(",", "."),
                }
            )
            rekomendasi.append("Kurangi atau geser sebagian kegiatan BOS ke sumber dana lain / skala prioritas.")
        else:
            temuan.append(
                {
                    "level": "ok",
                    "judul": "Usulan BOS dalam pagu",
                    "pesan": (
                        f"Total usulan BOS Rp {int(keuangan['bos']):,} berada dalam pagu Rp {int(pagu_bos):,} "
                        f"(sisa Rp {int(pagu_bos - keuangan['bos']):,})."
                    ).replace(",", "."),
                }
            )

    bulan_tidak_valid = [a for a in anggaran if not (1 <= (a.bulan or 0) <= 12)]
    if bulan_tidak_valid:
        temuan.append({"level": "warn", "judul": "Bulan anggaran tidak valid", "pesan": f"{len(bulan_tidak_valid)} baris memiliki bulan di luar 1–12."})

    program_tanpa_bulan = [p for p in program if not p.bulan and not p.tahun_targets]
    if program_tanpa_bulan:
        temuan.append(
            {
                "level": "warn",
                "judul": "Jadwal pelaksanaan belum lengkap",
                "pesan": f"{len(program_tanpa_bulan)} kegiatan belum memiliki jadwal bulan/tahun pelaksanaan.",
            }
        )

    # skor 0-100
    skor_cakupan = cakupan * 35
    if perlu_biaya:
        skor_konsistensi = (len(perlu_biaya) - len(berbiaya_tanpa_anggaran)) / len(perlu_biaya) * 20
    else:
        skor_konsistensi = 20
    skor_kejelasan = (1 - (n_belum / n_anggaran)) * 20 if n_anggaran else 0
    skor_kelengkapan = 15 * (
        (0.4 if program else 0)
        + (0.3 if anggaran or not perlu_biaya else 0)
        + (0.3 if not program_tanpa_bulan else 0)
    )
    if pagu_bos > 0:
        skor_fiskal = 10 if keuangan["bos"] <= pagu_bos else max(0, 10 * float(pagu_bos / keuangan["bos"]) if keuangan["bos"] else 10)
    else:
        skor_fiskal = 10
    skor = int(round(skor_cakupan + skor_konsistensi + skor_kejelasan + skor_kelengkapan + skor_fiskal))
    skor = max(0, min(100, skor))
    status = "LAYAK" if skor >= 80 else "PERLU_REVISI"

    rekomendasi.extend(
        [
            "Pastikan penanda sumber pembiayaan setiap baris RKAS sudah ditinjau sebelum penginputan ke ARKAS.",
            "Perbarui dokumen bila Rapor Pendidikan tahun berikutnya terbit atau ada perubahan pagu/sumber dana.",
        ]
    )

    ringkasan = {
        "skor": skor,
        "status": status,
        "cakupan_prioritas_persen": round(cakupan * 100, 1),
        "jumlah_program": len(program),
        "jumlah_program_perlu_biaya": len(perlu_biaya),
        "jumlah_program_tanpa_biaya": len(program) - len(perlu_biaya),
        "jumlah_baris_anggaran": n_anggaran,
        "baris_bos": n_bos,
        "baris_non_bos": n_non,
        "baris_belum_ditentukan": n_belum,
        "baris_disetujui_manual": n_manual,
        "total_estimasi": str(keuangan["total"]),
        "total_bos": str(keuangan["bos"]),
        "total_non_bos": str(keuangan["non_bos"]),
        "total_belum": str(keuangan["belum"]),
        "pagu_bos": str(pagu_bos),
        "temuan": temuan,
        "rekomendasi": rekomendasi,
    }
    return ringkasan


def buat_evaluasi_otomatis(dok: DokumenPerencanaan, versi: int | None = None) -> EvaluasiDokumen:
    data = nilai_dokumen(dok)
    return EvaluasiDokumen.objects.create(
        dokumen=dok,
        versi=versi or dok.versi or 1,
        sumber="OTOMATIS",
        status=data["status"],
        skor=data["skor"],
        ringkasan=data,
        catatan="Evaluasi otomatis oleh engine PBD.",
    )
