"""Pembuat dokumen RKT & RKAS (.docx) berbasis data dokumen tersimpan."""
from __future__ import annotations

from ..models import DokumenPerencanaan
from ..services.analisis import fmt_angka, indikator_utama
from ..services.evaluasi import nilai_dokumen, ringkas_keuangan
from .docx_common import (
    bab_pendahuluan,
    bab_profil_sekolah,
    buat_dokumen,
    daftar_isi,
    daftar_poin,
    heading,
    halaman_cover,
    kata_pengantar,
    lembar_pengesahan,
    paksa_font_dokumen,
    paragraf,
    paragraf_multibaris,
    rupiah,
    section_baru,
    tabel,
    tabel_bulanan_rkt,
    tabel_rkas,
)


def bangun_docx_rkt(dok: DokumenPerencanaan) -> bytes:
    satuan = dok.satuan
    rapor = dok.rapor
    konteks = dok.konteks or {}
    tahun = dok.tahun_awal
    doc = buat_dokumen()

    halaman_cover(
        doc,
        satuan,
        "Rencana Kegiatan dan Anggaran Sekolah",
        f"Tahun {tahun}",
    )
    lembar_pengesahan(doc, satuan, "Rencana Kegiatan dan Anggaran Sekolah (RKAS)", str(tahun))
    kata_pengantar(doc, satuan, "Rencana Kegiatan dan Anggaran Sekolah", "RKAS", str(tahun))
    daftar_isi(
        doc,
        [
            ("HALAMAN JUDUL", 0),
            ("LEMBAR PENGESAHAN", 0),
            ("KATA PENGANTAR", 0),
            ("DAFTAR ISI", 0),
            ("BAB I PENDAHULUAN", 0),
            ("1.1 Latar Belakang", 1),
            ("1.2 Landasan Hukum", 1),
            ("1.3 Tujuan", 1),
            ("1.4 Manfaat", 1),
            ("1.5 Ruang Lingkup", 1),
            ("BAB II PROFIL SEKOLAH", 0),
            ("2.1 Visi Sekolah", 1),
            ("2.2 Misi Sekolah", 1),
            ("2.3 Tujuan Sekolah", 1),
            ("2.4 Data Sekolah", 1),
            (f"BAB III RENCANA KERJA TAHUNAN {tahun}", 0),
            (f"BAB IV RENCANA KEGIATAN DAN ANGGARAN SEKOLAH (RKAS) {tahun}", 0),
            ("BAB V PENUTUP", 0),
            ("LAMPIRAN: REKAPITULASI PENANDA SUMBER PEMBIAYAAN", 0),
        ],
    )
    bab_pendahuluan(doc, satuan, rapor, konteks, "RKT_RKAS", tahun, tahun)
    bab_profil_sekolah(doc, satuan)

    # ---------------- BAB III (portrait: analisis & prioritas) ----------------
    heading(doc, f"BAB III\nRENCANA KERJA TAHUNAN {tahun}", level=1, center=True)
    paragraf(
        doc,
        f"Rencana Kerja Tahunan (RKT) {satuan.nama} tahun {tahun} disusun berdasarkan Rapor Pendidikan "
        f"Tahun {rapor.tahun if rapor else '-'} dengan pendekatan Perencanaan Berbasis Data (PBD). "
        "Tahapan yang dilakukan meliputi identifikasi capaian, refleksi akar masalah, perumusan kegiatan benahi, "
        "serta penetapan kegiatan yang memerlukan biaya dan sumber pembiayaannya.",
        align="justify",
    )
    heading(doc, "A. Capaian Indikator Utama Rapor Pendidikan", level=2)
    if rapor:
        baris = []
        for i in indikator_utama(rapor):
            baris.append(
                [
                    i.kode,
                    i.nama,
                    i.capaian or "-",
                    i.skor_text or (fmt_angka(i.skor) if i.skor is not None else "-"),
                    (i.perubahan_text or "-") if i.arah_perubahan != "TIDAK_TERSEDIA" else "Tidak tersedia",
                    i.peringkat_kab or "-",
                    i.peringkat_nasional or "-",
                ]
            )
        tabel(
            doc,
            ["Kode", "Indikator", "Capaian", "Skor", "Perubahan", "Peringkat Kab/Kota", "Peringkat Nasional"],
            baris,
            size=7.5,
            lebar_cm=[1.2, 3.6, 2.6, 1.6, 1.8, 2.0, 2.0],
        )
    paragraf(doc, "", space_after=4)
    heading(doc, "B. Rekomendasi Prioritas dan Akar Masalah", level=2)
    prioritas = konteks.get("prioritas") or []
    if prioritas:
        baris = []
        for p in prioritas:
            akar_list = p.get("akar_masalah") or []
            baris.append(
                [
                    str(p.get("prioritas", "")),
                    f"{p.get('indikator_kode', '')} {p.get('indikator_nama', '')}".strip(),
                    p.get("capaian", "-") or "-",
                    p.get("skor_text", "-") or "-",
                    "\n".join(f"{a.get('akar_kode', '')} {a.get('akar_nama', '')}".strip() for a in akar_list),
                ]
            )
        tabel(doc, ["No", "Indikator Prioritas", "Capaian", "Skor", "Akar Masalah"], baris, size=7.5, lebar_cm=[0.8, 3.6, 2.6, 1.4, 6.4])
    else:
        paragraf(doc, "Tidak terdapat rekomendasi prioritas pada Rapor Pendidikan yang diunggah.")
    paragraf(doc, "", space_after=4)
    heading(doc, "C. Target Peningkatan Indikator", level=2)
    targets = konteks.get("targets") or []
    if targets:
        baris = []
        for t in targets:
            target_teks = t.get("targets") or []
            nilai = target_teks[0] if target_teks else None
            label = "%" if t.get("satuan") == "%" else "poin"
            baris.append(
                [
                    f"{t.get('indikator_kode', '')} {t.get('indikator_nama', '')}".strip(),
                    t.get("baseline_text", "-") or "-",
                    f"{fmt_angka(nilai)} {label}".strip() if nilai is not None else "Sesuai rencana",
                ]
            )
        tabel(doc, ["Indikator Prioritas", "Baseline", f"Target {tahun}"], baris, size=8, lebar_cm=[7.0, 3.0, 3.0])
    paragraf(doc, "", space_after=4)
    heading(doc, "D. Analisis Kondisi dan Refleksi", level=2)
    for subjudul, kunci in (
        ("Karakteristik Murid", "karakteristik_murid"),
        ("Karakteristik Pendidik dan Tenaga Kependidikan", "karakteristik_ptk"),
        ("Kualitas Pembelajaran", "kualitas_pembelajaran"),
    ):
        if konteks.get(kunci):
            heading(doc, subjudul, level=3)
            paragraf_multibaris(doc, konteks[kunci])
    doc.add_page_break()

    # ---------------- Landscape: tabel RKT & RKAS ----------------
    section_baru(doc, landscape=True)
    heading(doc, f"RENCANA KERJA TAHUNAN (RKT) {tahun}", level=2, center=True)
    paragraf(
        doc,
        "Jadwal pelaksanaan kegiatan per bulan. Tanda ✓ menunjukkan bulan pelaksanaan kegiatan. "
        "Penanda sumber pembiayaan diuraikan pada tabel RKAS.",
        italic=True,
        size=9,
    )
    tabel_bulanan_rkt(doc, list(dok.program.all()), tahun)

    doc.add_page_break()
    heading(doc, f"BAB IV\nRENCANA KEGIATAN DAN ANGGARAN SEKOLAH (RKAS) TAHUN {tahun}", level=1, center=True)
    paragraf_multibaris(
        doc,
        "Rencana Kegiatan dan Anggaran Sekolah (RKAS) meliputi kegiatan sekolah yang dibiayai dengan anggaran "
        "sekolah. Setiap baris anggaran diberi penanda sumber pembiayaan: Dana BOS/BOSP, Non-BOS "
        "(Komite/PBPSD/Swadaya/Lainnya), atau Belum ditentukan yang harus disesuaikan secara manual. "
        "Kegiatan prioritas tidak selalu harus bersumber dari dana BOS.",
        align="justify",
    )
    anggaran = list(dok.anggaran.select_related("program").order_by("urutan"))
    if anggaran:
        tabel_rkas(doc, anggaran)
        paragraf(doc, "", space_after=4)
        keu = ringkas_keuangan(dok)
        tabel(
            doc,
            ["Rekapitulasi Pembiayaan", "Jumlah"],
            [
                ["Total kegiatan memerlukan biaya (Dana BOS/BOSP)", rupiah(keu["bos"])],
                ["Total kegiatan memerlukan biaya (Non-BOS)", rupiah(keu["non_bos"])],
                ["Total belum ditentukan (perlu penyesuaian manual)", rupiah(keu["belum"])],
                ["Total estimasi keseluruhan", rupiah(keu["total"])],
                ["Pagu dana BOS/BOSP satuan pendidikan", rupiah(satuan.dana_bos)],
            ],
            size=8,
            lebar_cm=[12.0, 5.0],
            align_kolom={1: "right"},
            header_center=False,
        )
    else:
        paragraf(doc, "Belum ada baris anggaran pada dokumen ini.")
    daftar_belum = [a for a in anggaran if a.sumber_pembiayaan == "BELUM_DITENTUKAN"]
    if daftar_belum:
        paragraf(doc, "", space_after=4)
        paragraf(doc, "Catatan Penyesuaian Manual Sumber Pembiayaan:", bold=True)
        daftar_poin(
            doc,
            [
                f"{a.kegiatan_arkas} — {a.uraian} ({rupiah(a.total)}): {a.catatan_penyesuaian or 'tentukan sumber dana BOS/Non-BOS.'}"
                for a in daftar_belum
            ],
        )
    if dok.catatan:
        paragraf(doc, "", space_after=4)
        paragraf(doc, f"Catatan penyusun: {dok.catatan}", italic=True)

    # ---------------- Portrait: Penutup ----------------
    section_baru(doc, landscape=False)
    heading(doc, "BAB V\nPENUTUP", level=1, center=True)
    paragraf_multibaris(
        doc,
        f"RKT dan RKAS {satuan.nama} Tahun {tahun} telah disusun dan dapat digunakan sebagai panduan bagi sekolah "
        "dalam melaksanakan kegiatan untuk mencapai tujuan dengan memanfaatkan sumber daya secara efektif dan efisien "
        "demi peningkatan mutu pendidikan. Dokumen ini juga dapat dimanfaatkan pemangku kepentingan untuk ikut "
        "berperan serta sesuai tugas dan kewenangan masing-masing.\n\n"
        "Kegiatan yang ditandai belum ditentukan sumber pembiayaannya agar ditinjau kembali oleh Kepala Sekolah, "
        "bendahara, dan tim pengembang sekolah sebelum diinput ke ARKAS. Penandaan ulang dapat dilakukan pada aplikasi "
        "tanpa mengubah berkas ini; berkas hasil regenerasi akan tersimpan sebagai versi baru.\n\n"
        "Kami menyadari masih terdapat kekurangan dalam dokumen ini. Kritik dan saran sangat diharapkan agar "
        "perencanaan sekolah dapat terlaksana dengan maksimal dan tujuan pendidikan tercapai.",
        align="justify",
    )
    doc.add_page_break()
    heading(doc, "LAMPIRAN\nREKAPITULASI PENANDA SUMBER PEMBIAYAAN", level=1, center=True)
    ringkas = dok.evaluasi.first()
    if ringkas:
        data = ringkas.ringkasan or {}
        temuan = data.get("temuan") or []
        if temuan:
            paragraf(doc, f"Hasil evaluasi otomatis versi {ringkas.versi}: skor {ringkas.skor}/100 ({ringkas.get_status_display()}).", bold=True)
            daftar_poin(doc, [f"[{t.get('level', 'info').upper()}] {t.get('judul', '')}: {t.get('pesan', '')}" for t in temuan])
    paragraf(doc, "", space_after=4)
    if anggaran:
        rows = []
        for i, a in enumerate(anggaran, start=1):
            rows.append(
                [
                    str(i),
                    a.kegiatan_arkas,
                    a.bulan_label,
                    rupiah(a.total),
                    a.get_sumber_pembiayaan_display(),
                    a.label_sumber_dana,
                    a.get_status_penanda_display(),
                    a.catatan_penyesuaian or "-",
                ]
            )
        tabel(
            doc,
            ["No", "Kegiatan", "Bulan", "Total", "Penanda Sumber", "Label Sumber", "Status", "Catatan Penyesuaian"],
            rows,
            size=7.5,
        )

    import io

    paksa_font_dokumen(doc)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
