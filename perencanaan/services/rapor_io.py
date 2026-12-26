"""Impor Rapor Pendidikan (.xlsx) ke basis data modul perencanaan."""
from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from ..models import IndikatorRapor, RaporPendidikan, RekomendasiPBD
from ..parsers.rapor_parser import parse_rapor_xlsx
from ..penyimpanan import simpan_bytes
from .analisis import susun_ringkasan_rapor


def _bersih_teks(nilai, maks: int = 255) -> str:
    if nilai is None:
        return ""
    return str(nilai).strip()[:maks]


@transaction.atomic
def impor_rapor(
    satuan,
    konten: bytes,
    nama_file: str,
    tahun: int | None = None,
    user=None,
) -> RaporPendidikan:
    """Parse berkas Excel Rapor Pendidikan lalu simpan beserta indikator & rekomendasi."""
    if not konten:
        raise ValueError("Berkas Rapor Pendidikan kosong.")
    hasil = parse_rapor_xlsx(konten)
    indikator = hasil.get("indikator") or []
    rekomendasi = hasil.get("rekomendasi") or []
    if not indikator:
        raise ValueError(
            "Tidak ada indikator yang dapat dibaca dari berkas. Pastikan berkas adalah unduhan "
            "Rapor Pendidikan (.xlsx) yang memuat sheet Laporan Rapor Pendidikan."
        )
    tahun_final = int(tahun or hasil.get("tahun") or timezone.localdate().year)

    rel, hash_file, _ukuran = simpan_bytes(f"rapor/{satuan.pk}", nama_file or "rapor.xlsx", konten)
    rapor = RaporPendidikan.objects.create(
        satuan=satuan,
        tahun=tahun_final,
        judul=_bersih_teks(hasil.get("judul") or f"Rapor Pendidikan {satuan.nama} {tahun_final}"),
        nama_file=_bersih_teks(nama_file, 255),
        path_file=rel,
        hash_file=hash_file,
        diunggah_oleh=user if getattr(user, "is_authenticated", False) else None,
    )

    objek_indikator = []
    for i, item in enumerate(indikator, start=1):
        objek_indikator.append(
            IndikatorRapor(
                rapor=rapor,
                urutan=item.get("urutan") or i,
                kode=_bersih_teks(item.get("kode"), 32),
                induk_kode=_bersih_teks(item.get("induk_kode"), 32),
                nama=_bersih_teks(item.get("nama") or "-", 255),
                deskripsi=item.get("deskripsi") or "",
                level=item.get("level") or "SUB",
                capaian=_bersih_teks(item.get("capaian")),
                kategori_capaian=_bersih_teks(item.get("kategori_capaian"), 64),
                skor_text=_bersih_teks(item.get("skor_text"), 128),
                skor=item.get("skor"),
                satuan=_bersih_teks(item.get("satuan"), 16),
                definisi_capaian=item.get("definisi_capaian") or "",
                perubahan_text=_bersih_teks(item.get("perubahan_text"), 128),
                arah_perubahan=item.get("arah_perubahan") or "",
                skor_tahun_lalu_text=_bersih_teks(item.get("skor_tahun_lalu_text"), 64),
                skor_tahun_lalu=item.get("skor_tahun_lalu"),
                peringkat_kab=_bersih_teks(item.get("peringkat_kab"), 128),
                peringkat_nasional=_bersih_teks(item.get("peringkat_nasional"), 128),
                sumber_data=_bersih_teks(item.get("sumber_data"), 128),
            )
        )
    IndikatorRapor.objects.bulk_create(objek_indikator)

    objek_rekomendasi = []
    for item in rekomendasi:
        objek_rekomendasi.append(
            RekomendasiPBD(
                rapor=rapor,
                jenis=item.get("jenis") or "KESELURUHAN",
                no_urut=item.get("no_urut") or 0,
                indikator_kode=_bersih_teks(item.get("indikator_kode"), 32),
                indikator_nama=_bersih_teks(item.get("indikator_nama") or "-", 255),
                capaian=_bersih_teks(item.get("capaian")),
                skor_text=_bersih_teks(item.get("skor_text"), 64),
                akar_level1_kode=_bersih_teks(item.get("akar_level1_kode"), 32),
                akar_level1_nama=_bersih_teks(item.get("akar_level1_nama")),
                akar_kode=_bersih_teks(item.get("akar_kode"), 32),
                akar_nama=_bersih_teks(item.get("akar_nama")),
                penjelasan_akar=item.get("penjelasan_akar") or "",
                inspirasi_kegiatan=item.get("inspirasi_kegiatan") or [],
                tautan=_bersih_teks(item.get("tautan"), 500),
                kategori_arkas=_bersih_teks(item.get("kategori_arkas"), 120),
                kegiatan_arkas=item.get("kegiatan_arkas") or [],
                kegiatan_arkas_raw=item.get("kegiatan_arkas_raw") or "",
            )
        )
    RekomendasiPBD.objects.bulk_create(objek_rekomendasi)

    ringkasan = susun_ringkasan_rapor(rapor)
    ringkasan["jumlah_keseluruhan"] = len([r for r in rekomendasi if r.get("jenis") == "KESELURUHAN"])
    ringkasan["meta_parse"] = hasil.get("meta") or {}
    ringkasan["nama_satuan_rapor"] = hasil.get("nama_satuan") or ""
    ringkasan["npsn_rapor"] = hasil.get("npsn") or ""
    rapor.ringkasan = ringkasan
    rapor.save(update_fields=["ringkasan"])
    return rapor


def hapus_rapor(rapor: RaporPendidikan) -> None:
    from ..penyimpanan import hapus

    path = rapor.path_file
    rapor.delete()
    if path:
        hapus(path)
