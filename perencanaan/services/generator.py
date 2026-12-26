"""Generator dokumen RKT/RKAS dan RKJM dari Rapor Pendidikan."""
from __future__ import annotations

import hashlib
import logging
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from ..models import (
    DokumenPerencanaan,
    FileDokumen,
    ItemAnggaran,
    ItemProgram,
    RaporPendidikan,
    SatuanPendidikan,
)
from . import ai as ai_service
from .analisis import (
    daftar_prioritas,
    fmt_angka,
    hitung_target,
    indikator_dict,
    indikator_menurun,
    indikator_terendah,
    indikator_utama,
    susun_narasi,
)
from .evaluasi import buat_evaluasi_otomatis, hitung_ulang_total
from .katalog import pilih_template
from ..penyimpanan import simpan_bytes

log = logging.getLogger("perencanaan.generator")

JUDUL_DOKUMEN = {
    "RKT_RKAS": "Rencana Kegiatan dan Anggaran Sekolah",
    "RKJM": "Rencana Kerja Jangka Menengah",
}


def _siapkan_konteks(
    satuan: SatuanPendidikan,
    rapor: RaporPendidikan,
    jenis: str,
    tahun_awal: int,
    tahun_akhir: int,
    pakai_ai: bool = False,
) -> tuple[dict, bool, str]:
    prioritas = daftar_prioritas(rapor)
    utama = indikator_utama(rapor)
    target = hitung_target(rapor, tahun_awal, tahun_akhir)
    data_angka = {
        "indikator_utama": [indikator_dict(i) for i in utama],
        "prioritas": prioritas,
        "terendah": [
            {"kode": i.kode, "nama": i.nama, "skor": float(i.skor) if i.skor is not None else None, "skor_text": i.skor_text, "capaian": i.capaian}
            for i in indikator_terendah(rapor, 8)
        ],
        "menurun": [
            {"kode": i.kode, "nama": i.nama, "perubahan_text": i.perubahan_text}
            for i in indikator_menurun(rapor, 8)
        ],
        "targets": target,
    }
    narasi = susun_narasi(satuan, rapor, tahun_target=tahun_awal)
    konteks = {**narasi, **data_angka, "tahun_rapor": rapor.tahun, "tahun_target": tahun_awal}
    konteks["ai_status"] = "Narasi deterministik (tanpa AI)."
    mode_ai = False
    if pakai_ai:
        satuan_ringkas = {
            "nama": satuan.nama,
            "npsn": satuan.npsn,
            "jenjang": satuan.jenjang,
            "kabupaten": satuan.kabupaten,
            "provinsi": satuan.provinsi,
        }
        perubahan, pesan = ai_service.perkaya_narasi({**data_angka, **narasi}, prioritas, satuan_ringkas)
        konteks["ai_status"] = pesan
        if perubahan:
            for k, v in perubahan.items():
                if k in ("target_ringkas", "rekomendasi_tindakan") or isinstance(v, str):
                    konteks[k] = v
            mode_ai = True
        else:
            log.info("AI enrichment dilewati: %s", pesan)
    return konteks, mode_ai, konteks.get("ai_status", "")


def _target_tahun(teks: str, perlu_biaya: bool, idx: int, jumlah_tahun: int) -> list[int]:
    rendah = (teks or "").lower()
    if any(k in rendah for k in ("sarana", "pemeliharaan", "pengadaan", "buku", "media", "pojok baca", "poster", "perbaikan")):
        target = [1] if idx % 3 == 0 else ([1, 3] if idx % 3 == 1 else [2, 4])
    elif any(k in rendah for k in ("pelatihan", "kompetensi", "workshop", "kurikulum", "asesmen", "pengembangan diri")):
        target = [1, 2] if idx % 2 == 0 else [1, 3]
    elif perlu_biaya:
        target = [1, 2, 3, 4] if idx % 2 == 0 else [1, 3]
    else:
        target = [1, 2, 3, 4]
    hasil = [t for t in target if 1 <= t <= jumlah_tahun]
    return hasil or [1]


def _pilih_inspirasi(inspirasi: list[str], teks_kegiatan: str) -> str:
    from .relevansi import kemiripan

    if not inspirasi:
        return ""
    return max(inspirasi, key=lambda x: kemiripan(x, teks_kegiatan))


@transaction.atomic
def bangun_program_dan_anggaran(dok: DokumenPerencanaan, rapor: RaporPendidikan) -> None:
    """Buat ItemProgram & ItemAnggaran dari rekomendasi prioritas."""
    prioritas = daftar_prioritas(rapor)
    urutan_program = 0
    urutan_anggaran = 0
    dipakai_indikator: dict[str, set[str]] = {}
    jumlah_tahun_rkjm = max(1, min(10, (dok.tahun_akhir or dok.tahun_awal) - dok.tahun_awal + 1))

    for p in prioritas:
        kode_ind = p["indikator_kode"]
        dipakai_indikator.setdefault(kode_ind, set())
        for akar in p["akar_masalah"]:
            kandidat = [k for k in (akar.get("kegiatan_arkas") or []) if k]
            if not kandidat:
                insp = akar.get("inspirasi_kegiatan") or []
                kandidat = [insp[0][:180]] if insp else [f"Kegiatan benahi untuk {akar.get('akar_nama') or p['indikator_nama']}"]
            # Ambil maksimal 3 kegiatan bernama unik; utamakan yang belum dipakai untuk indikator ini,
            # tetapi izinkan kegiatan yang sama dengan penekanan akar masalah berbeda.
            terpilih: list[str] = []
            for k in kandidat:
                if k not in terpilih:
                    terpilih.append(k)
                if len(terpilih) >= 3:
                    break
            for idx, nama_kegiatan in enumerate(terpilih):
                ctx = " ".join(
                    [
                        nama_kegiatan,
                        akar.get("akar_nama") or "",
                        p["indikator_nama"] or "",
                        (akar.get("inspirasi_kegiatan") or [""])[0][:300],
                    ]
                )
                tpl = pilih_template(ctx)
                inspirasi = akar.get("inspirasi_kegiatan") or []
                penjelasan = _pilih_inspirasi(inspirasi, nama_kegiatan) or tpl.penjelasan
                perlu = bool(tpl.perlu_biaya)
                estimasi = (tpl.volume * tpl.harga_satuan) if perlu else Decimal("0")
                # Pastikan kegiatan yang jelas tanpa biaya tidak salah ditandai berbiaya.
                if any(k in nama_kegiatan.lower() for k in ("komunitas belajar", "supervisi", "refleksi", "sosialisasi", "pembiasaan", "rapat")):
                    if "pelatihan" not in nama_kegiatan.lower():
                        perlu = False
                        estimasi = Decimal("0")
                if perlu:
                    sumber = tpl.sumber
                    label = tpl.label_sumber
                    catatan = tpl.catatan
                else:
                    sumber = "BOS"
                    label = "Tanpa biaya (internal sekolah)"
                    catatan = tpl.catatan or "Tidak memerlukan anggaran khusus."
                if dok.jenis == "RKJM":
                    targets = _target_tahun(nama_kegiatan, perlu, urutan_program + idx, jumlah_tahun_rkjm)
                    tahun_ke = min(targets)
                    bulan = list(tpl.bulan)
                else:
                    targets = [1]
                    tahun_ke = 1
                    bulan = list(tpl.bulan)
                urutan_program += 1
                prog = ItemProgram.objects.create(
                    dokumen=dok,
                    urutan=urutan_program,
                    tahun_ke=tahun_ke,
                    tahun_targets=targets,
                    prioritas=p["prioritas"],
                    indikator_kode=kode_ind,
                    indikator_nama=p["indikator_nama"],
                    capaian=p["capaian"],
                    akar_kode=akar.get("akar_kode", ""),
                    akar_nama=akar.get("akar_nama", ""),
                    akar_level1=akar.get("akar_level1_nama", ""),
                    benahi=tpl.nama_program,
                    kegiatan=nama_kegiatan[:500],
                    penjelasan=penjelasan,
                    perlu_biaya=perlu,
                    estimasi_biaya=estimasi,
                    sumber_pembiayaan=sumber,
                    label_sumber_dana=label[:120],
                    status_penanda="OTOMATIS",
                    catatan_penanda=catatan,
                    bulan=bulan,
                )
                dipakai_indikator[kode_ind].add(nama_kegiatan)
                if perlu:
                    tahun_anggaran = targets if dok.jenis == "RKJM" else [1]
                    for ke in tahun_anggaran:
                        urutan_anggaran += 1
                        ItemAnggaran.objects.create(
                            dokumen=dok,
                            program=prog,
                            urutan=urutan_anggaran,
                            tahun_ke=ke,
                            prioritas=p["prioritas"],
                            indikator_nama=p["indikator_nama"],
                            kegiatan_benahi=tpl.nama_program,
                            penjelasan=penjelasan,
                            kegiatan_arkas=nama_kegiatan[:500],
                            uraian=tpl.uraian or f"Paket kegiatan {nama_kegiatan}",
                            kode_rekening=tpl.kode_rekening,
                            bulan=(tpl.bulan[0] if tpl.bulan else 8),
                            jumlah=tpl.volume,
                            satuan=tpl.satuan,
                            harga_satuan=tpl.harga_satuan,
                            sumber_pembiayaan=sumber,
                            label_sumber_dana=label[:120],
                            status_penanda="OTOMATIS",
                            perlu_validasi=(sumber != "BOS"),
                            catatan_penyesuaian=catatan,
                        )
    hitung_ulang_total(dok)


def simpan_berkas_dokumen(dok: DokumenPerencanaan, versi: int | None = None) -> list[FileDokumen]:
    """Render file .docx/.xlsx dan simpan permanen sebagai FileDokumen."""
    from ..exporters.docx_rkjm import bangun_docx_rkjm
    from ..exporters.docx_rkt import bangun_docx_rkt
    from ..exporters.xlsx_export import bangun_xlsx_analisis, bangun_xlsx_dokumen

    versi = versi or ((dok.berkas.order_by("-versi").values_list("versi", flat=True).first() or 0) + 1)
    dibuat: list[FileDokumen] = []
    label_tahun = dok.label_tahun

    if dok.jenis == "RKT_RKAS":
        docx_bytes = bangun_docx_rkt(dok)
        nama_docx = f"RKT_RKAS_{dok.satuan.npsn}_{label_tahun}.docx"
        pasangan = [("RKT_RKAS_DOCX", nama_docx, docx_bytes)]
    else:
        docx_bytes = bangun_docx_rkjm(dok)
        nama_docx = f"RKJM_{dok.satuan.npsn}_{label_tahun}.docx"
        pasangan = [("RKJM_DOCX", nama_docx, docx_bytes)]

    xlsx_bytes = bangun_xlsx_dokumen(dok)
    jenis_xlsx = "RKT_RKAS_XLSX" if dok.jenis == "RKT_RKAS" else "RKJM_XLSX"
    nama_xlsx = f"{'RKT_RKAS' if dok.jenis == 'RKT_RKAS' else 'RKJM'}_{dok.satuan.npsn}_{label_tahun}.xlsx"
    pasangan.append((jenis_xlsx, nama_xlsx, xlsx_bytes))

    if dok.rapor_id:
        analisis_bytes = bangun_xlsx_analisis(dok)
        pasangan.append(("ANALISIS_XLSX", f"Analisis_Rapor_{dok.satuan.npsn}_{dok.rapor.tahun}.xlsx", analisis_bytes))

    for jenis, nama, konten in pasangan:
        rel, hash_file, ukuran = simpan_bytes(f"dokumen/{dok.pk}", nama, konten)
        dibuat.append(
            FileDokumen.objects.create(
                dokumen=dok,
                jenis=jenis,
                nama_file=nama,
                path_file=rel,
                versi=versi,
                ukuran=ukuran,
                hash_file=hash_file,
            )
        )
    dok.versi = versi
    dok.save(update_fields=["versi", "diperbarui_pada"])
    return dibuat


@transaction.atomic
def generate_dokumen(
    satuan: SatuanPendidikan,
    rapor: RaporPendidikan,
    jenis: str,
    tahun_awal: int,
    tahun_akhir: int,
    user=None,
    pakai_ai: bool = False,
    catatan: str = "",
) -> DokumenPerencanaan:
    if rapor.satuan_id != satuan.pk:
        raise ValueError("Rapor Pendidikan tidak sesuai dengan satuan pendidikan yang dipilih.")
    if jenis == "RKT_RKAS":
        tahun_akhir = tahun_awal
    if tahun_akhir < tahun_awal:
        raise ValueError("Tahun akhir tidak boleh lebih kecil dari tahun awal.")
    konteks, mode_ai, pesan_ai = _siapkan_konteks(satuan, rapor, jenis, tahun_awal, tahun_akhir, pakai_ai)
    judul = f"{JUDUL_DOKUMEN[jenis]} {satuan.nama} Tahun {tahun_awal}" + (
        f" s.d. {tahun_akhir}" if tahun_akhir != tahun_awal else ""
    )
    dok = DokumenPerencanaan.objects.create(
        satuan=satuan,
        rapor=rapor,
        jenis=jenis,
        tahun_awal=tahun_awal,
        tahun_akhir=tahun_akhir,
        judul=judul,
        status="DRAFT",
        mode_analisis="DETERMINISTIK+AI" if mode_ai else "DETERMINISTIK",
        konteks=konteks,
        catatan=catatan,
        dibuat_oleh=user if getattr(user, "is_authenticated", False) else None,
        versi=0,
    )
    bangun_program_dan_anggaran(dok, rapor)
    simpan_berkas_dokumen(dok, versi=1)
    buat_evaluasi_otomatis(dok, versi=1)
    _perbarui_ringkasan_dokumen(dok)
    return dok


def _perbarui_ringkasan_dokumen(dok: DokumenPerencanaan) -> None:
    ringkasan = dict(dok.ringkasan or {})
    ringkasan.update(
        {
            "jumlah_program": dok.program.count(),
            "jumlah_baris_anggaran": dok.anggaran.count(),
            "total_estimasi": str(dok.total_estimasi),
            "total_bos": str(dok.total_bos),
            "total_non_bos": str(dok.total_non_bos),
            "total_belum": str(dok.total_belum),
            "ai_status": (dok.konteks or {}).get("ai_status", ""),
            "diperbarui": timezone.now().isoformat(),
        }
    )
    dok.ringkasan = ringkasan
    dok.save(update_fields=["ringkasan", "diperbarui_pada"])


@transaction.atomic
def regenerasi_dokumen(dok: DokumenPerencanaan) -> DokumenPerencanaan:
    """Buat ulang berkas setelah perubahan manual; versi lama tetap tersimpan."""
    hitung_ulang_total(dok)
    versi_baru = ((dok.berkas.order_by("-versi").values_list("versi", flat=True).first() or 0) + 1)
    simpan_berkas_dokumen(dok, versi=versi_baru)
    buat_evaluasi_otomatis(dok, versi=versi_baru)
    _perbarui_ringkasan_dokumen(dok)
    return dok
