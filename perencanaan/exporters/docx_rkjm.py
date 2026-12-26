"""Pembuat dokumen RKJM (.docx) berbasis data dokumen tersimpan."""
from __future__ import annotations

import io
from collections import defaultdict
from decimal import Decimal

from ..services.analisis import fmt_angka, indikator_utama
from ..services.evaluasi import ringkas_keuangan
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
    tabel_program_rkjm,
    tabel_rkas,
)


def bangun_docx_rkjm(dok) -> bytes:
    satuan = dok.satuan
    rapor = dok.rapor
    konteks = dok.konteks or {}
    tahun_awal = dok.tahun_awal
    tahun_akhir = dok.tahun_akhir
    tahun_labels = list(range(tahun_awal, tahun_akhir + 1))
    tahun_teks = f"{tahun_awal} s.d. {tahun_akhir}"
    doc = buat_dokumen()

    halaman_cover(doc, satuan, "Rencana Kerja Jangka Menengah", f"Tahun {tahun_awal} s.d. {tahun_akhir}")
    lembar_pengesahan(doc, satuan, "Rencana Kerja Jangka Menengah (RKJM)", tahun_teks)
    kata_pengantar(doc, satuan, "Rencana Kerja Jangka Menengah", "RKJM", tahun_teks)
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
            ("BAB III PROSES PENYUSUNAN RENCANA KERJA JANGKA MENENGAH", 0),
            ("BAB IV RENCANA KERJA", 0),
            ("BAB V RENCANA PEMBIAYAAN JANGKA MENENGAH", 0),
            ("BAB VI PENUTUP", 0),
            ("LAMPIRAN: REKAPITULASI PENANDA SUMBER PEMBIAYAAN", 0),
        ],
    )
    bab_pendahuluan(doc, satuan, rapor, konteks, "RKJM", tahun_awal, tahun_akhir)
    bab_profil_sekolah(doc, satuan)

    # ---------------- BAB III (portrait) ----------------
    heading(doc, "BAB III\nPROSES PENYUSUNAN RENCANA KERJA JANGKA MENENGAH", level=1, center=True)
    heading(doc, "3.1 Metode Penyusunan", level=2)
    paragraf(
        doc,
        f"Tim Pengembang Sekolah menyusun RKJM {satuan.nama} Tahun {tahun_teks} melalui tahapan Perencanaan "
        "Berbasis Data (PBD), yaitu: identifikasi (mengumpulkan dan memaknai data Rapor Pendidikan serta data "
        "pendukung), refleksi (menganalisis akar masalah dan menetapkan prioritas), benahi (merumuskan program dan "
        "kegiatan pada aspek pembelajaran, pengembangan profesional PTK, dan pengelolaan sumber daya), serta "
        "memasukkan hasilnya ke dalam dokumen perencanaan dan RKAS. Pelaksanaan kegiatan dievaluasi secara berkala.",
        align="justify",
    )
    heading(doc, "3.2 Kondisi Sekolah Sesuai Rapor Pendidikan", level=2)
    paragraf(
        doc,
        f"Analisis pada bagian ini menggunakan Rapor Pendidikan Tahun {rapor.tahun if rapor else '-'}. "
        "Data tersebut menjadi baseline untuk menetapkan target jangka menengah.",
        italic=True,
    )
    bagian_narasi = [
        ("a. Karakteristik Murid", "karakteristik_murid"),
        ("b. Karakteristik Pendidik dan Tenaga Kependidikan", "karakteristik_ptk"),
        ("c. Kualitas Pembelajaran", "kualitas_pembelajaran"),
        ("d. Iklim Keamanan dan Kebinekaan", "iklim_keamanan_kebinekaan"),
        ("e. Aspek Sosial, Ekonomi, dan Budaya", "sosial_ekonomi_budaya"),
        ("f. Potensi dan Kekhasan Daerah", "potensi_daerah"),
        ("g. Keterlibatan Orang Tua untuk Mendukung Perkembangan Murid", "keterlibatan_orang_tua"),
        ("h. Kondisi Sarana dan Prasarana", "sarana_prasarana"),
    ]
    for judul, kunci in bagian_narasi:
        if konteks.get(kunci):
            heading(doc, judul, level=3)
            paragraf_multibaris(doc, konteks[kunci])

    heading(doc, "3.3 Capaian Indikator Utama Rapor Pendidikan", level=2)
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
                    i.peringkat_nasional or "-",
                ]
            )
        tabel(
            doc,
            ["Kode", "Indikator", "Capaian", "Skor", "Perubahan", "Peringkat Nasional"],
            baris,
            size=7.5,
            lebar_cm=[1.2, 4.0, 3.0, 1.7, 2.0, 2.5],
        )

    heading(doc, "3.4 Rekomendasi Prioritas dan Akar Masalah", level=2)
    prioritas = konteks.get("prioritas") or []
    if prioritas:
        baris = []
        for p in prioritas:
            akar = p.get("akar_masalah") or []
            baris.append(
                [
                    str(p.get("prioritas", "")),
                    f"{p.get('indikator_kode', '')} {p.get('indikator_nama', '')}".strip(),
                    p.get("capaian", "-") or "-",
                    p.get("skor_text", "-") or "-",
                    "\n".join(f"{a.get('akar_kode', '')} {a.get('akar_nama', '')}".strip() for a in akar),
                    "\n".join((a.get("kegiatan_arkas") or ["-"])[0] for a in akar),
                ]
            )
        tabel(
            doc,
            ["No", "Identifikasi", "Capaian", "Skor", "Akar Masalah", "Kegiatan Benahi"],
            baris,
            size=7.5,
            lebar_cm=[0.8, 3.1, 2.2, 1.2, 3.8, 4.4],
        )

    heading(doc, "3.5 Target Jangka Menengah per Indikator Prioritas", level=2)
    targets = konteks.get("targets") or []
    if targets:
        header = ["Indikator Prioritas", "Baseline"] + [f"Target {th}" for th in tahun_labels]
        baris = []
        for t in targets:
            label = "%" if t.get("satuan") == "%" else "poin"
            nilai_targets = t.get("targets") or []
            baris.append(
                [f"{t.get('indikator_kode', '')} {t.get('indikator_nama', '')}".strip(), t.get("baseline_text", "-") or "-"]
                + [f"{fmt_angka(v)} {label}".strip() if v is not None else "-" for v in nilai_targets]
            )
        tabel(doc, header, baris, size=7.5, lebar_cm=[4.6, 1.8] + [max(1.2, 8.0 / max(1, len(tahun_labels)))] * len(tahun_labels))
    if konteks.get("target_ringkas"):
        paragraf(doc, "Ringkasan target:", bold=True)
        daftar_poin(doc, konteks["target_ringkas"])
    doc.add_page_break()

    # ---------------- Landscape: BAB IV Rencana Kerja ----------------
    section_baru(doc, landscape=True)
    heading(doc, "BAB IV\nRENCANA KERJA", level=1, center=True)
    paragraf(
        doc,
        f"Program prioritas RKJM {tahun_teks} disusun untuk menjawab indikator prioritas dan akar masalah "
        "Rapor Pendidikan. Tanda ✓ menunjukkan tahun pelaksanaan kegiatan. Kegiatan yang berulang dilaksanakan "
        "setiap tahun sebagai bagian dari pembiasaan dan penguatan berkelanjutan.",
        align="justify",
    )
    program = list(dok.program.all())
    tabel_program_rkjm(doc, program, tahun_labels)
    paragraf(doc, "", space_after=4)
    # Rekap program per tahun
    hitung = defaultdict(int)
    for p in program:
        for t in (p.tahun_targets or [p.tahun_ke or 1]):
            hitung[int(t)] += 1
    tabel(
        doc,
        ["Tahun"] + [str(th) for th in tahun_labels],
        [["Jumlah kegiatan"] + [str(hitung.get(i + 1, 0)) for i in range(len(tahun_labels))]],
        size=8,
    )

    # ---------------- Landscape: BAB V Pembiayaan ----------------
    doc.add_page_break()
    heading(doc, "BAB V\nRENCANA PEMBIAYAAN JANGKA MENENGAH", level=1, center=True)
    paragraf_multibaris(
        doc,
        "Rencana pembiayaan jangka menengah bersifat indikatif dan disesuaikan setiap tahun melalui RKT/RKAS. "
        "Setiap kegiatan diberi penanda sumber pembiayaan: Dana BOS/BOSP, Non-BOS (Komite/PBPSD/Swadaya/Lainnya), "
        "atau Belum ditentukan yang perlu disesuaikan manual. Kegiatan prioritas tidak selalu harus menggunakan dana BOS.",
        align="justify",
    )
    anggaran = list(dok.anggaran.select_related("program").order_by("tahun_ke", "urutan"))
    # Rekap per tahun
    rekap = {i + 1: {"bos": Decimal("0"), "non": Decimal("0"), "belum": Decimal("0")} for i in range(len(tahun_labels))}
    for a in anggaran:
        ke = int(a.tahun_ke or 1)
        if ke not in rekap:
            rekap[ke] = {"bos": Decimal("0"), "non": Decimal("0"), "belum": Decimal("0")}
        if a.sumber_pembiayaan == "BOS":
            rekap[ke]["bos"] += a.total or 0
        elif a.sumber_pembiayaan == "NON_BOS":
            rekap[ke]["non"] += a.total or 0
        else:
            rekap[ke]["belum"] += a.total or 0
    baris = []
    for i, th in enumerate(tahun_labels, start=1):
        r = rekap.get(i, {"bos": 0, "non": 0, "belum": 0})
        baris.append([str(th), rupiah(r["bos"]), rupiah(r["non"]), rupiah(r["belum"]), rupiah(r["bos"] + r["non"] + r["belum"])])
    baris.append(
        [
            "Total",
            rupiah(sum(r["bos"] for r in rekap.values())),
            rupiah(sum(r["non"] for r in rekap.values())),
            rupiah(sum(r["belum"] for r in rekap.values())),
            rupiah(sum(r["bos"] + r["non"] + r["belum"] for r in rekap.values())),
        ]
    )
    tabel(
        doc,
        ["Tahun", "Usulan BOS/BOSP", "Usulan Non-BOS", "Belum Ditentukan", "Total"],
        baris,
        size=8,
        align_kolom={1: "right", 2: "right", 3: "right", 4: "right"},
    )
    for i, th in enumerate(tahun_labels, start=1):
        items = [a for a in anggaran if int(a.tahun_ke or 1) == i]
        if not items:
            continue
        paragraf(doc, "", space_after=4)
        paragraf(doc, f"Rincian indikatif Tahun {th} (Tahun ke-{i}):", bold=True)
        tabel_rkas(doc, items)
    daftar_belum = [a for a in anggaran if a.sumber_pembiayaan == "BELUM_DITENTUKAN"]
    if daftar_belum:
        paragraf(doc, "", space_after=4)
        paragraf(doc, "Catatan Penyesuaian Manual Sumber Pembiayaan:", bold=True)
        daftar_poin(
            doc,
            [
                f"Tahun {tahun_labels[min(len(tahun_labels)-1, max(0, int(a.tahun_ke or 1)-1))]}: {a.kegiatan_arkas} — {a.uraian} ({rupiah(a.total)}): {a.catatan_penyesuaian or 'tentukan sumber dana BOS/Non-BOS.'}"
                for a in daftar_belum
            ],
        )

    # ---------------- Portrait: BAB VI Penutup + Lampiran ----------------
    section_baru(doc, landscape=False)
    heading(doc, "BAB VI\nPENUTUP", level=1, center=True)
    paragraf_multibaris(
        doc,
        f"RKJM {satuan.nama} Tahun {tahun_teks} telah disusun sebagai pedoman pengembangan sekolah dan peningkatan "
        "mutu layanan pendidikan secara berkelanjutan. Dokumen ini bersifat dinamis dan dapat disesuaikan "
        "berdasarkan perubahan kondisi murid, dinamika pembelajaran, ketersediaan anggaran, serta umpan balik "
        "pemangku kepentingan.\n\n"
        "Setiap tahun, prioritas RKJM dijabarkan ke dalam RKT dan RKAS dengan memperhatikan penanda sumber "
        "pembiayaan agar kesesuaian dengan ketentuan BOSP dan sumber dana lain terjaga.\n\n"
        "Kritik dan saran untuk perbaikan dokumen ini sangat diharapkan. Semoga rencana yang disusun dapat "
        "terlaksana dengan maksimal sehingga tujuan pendidikan tercapai.",
        align="justify",
    )
    doc.add_page_break()
    heading(doc, "LAMPIRAN\nREKAPITULASI PENANDA SUMBER PEMBIAYAAN", level=1, center=True)
    if anggaran:
        baris = []
        for i, a in enumerate(anggaran, start=1):
            baris.append(
                [
                    str(i),
                    str(tahun_labels[min(len(tahun_labels) - 1, max(0, int(a.tahun_ke or 1) - 1))]),
                    a.kegiatan_arkas,
                    rupiah(a.total),
                    a.get_sumber_pembiayaan_display(),
                    a.label_sumber_dana,
                    a.catatan_penyesuaian or "-",
                ]
            )
        tabel(
            doc,
            ["No", "Tahun", "Kegiatan", "Total", "Penanda Sumber", "Label Sumber", "Catatan Penyesuaian"],
            baris,
            size=7.5,
        )

    paksa_font_dokumen(doc)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
