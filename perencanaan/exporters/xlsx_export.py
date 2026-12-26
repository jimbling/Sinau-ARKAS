"""Ekspor tabel analisis & dokumen ke Excel (.xlsx)."""
from __future__ import annotations

import io
from decimal import Decimal

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ..katalog_bulan import BULAN_SINGKAT
from ..models import IndikatorRapor, RekomendasiPBD
from ..services.analisis import daftar_prioritas, fmt_angka

HEADER_FILL = PatternFill("solid", fgColor="0E6B57")
HEADER_FONT = Font(bold=True, color="FFFFFF", size=10)
TITLE_FONT = Font(bold=True, size=14, color="0E6B57")
BOLD = Font(bold=True)
THIN = Side(style="thin", color="B7C4BF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP = Alignment(wrap_text=True, vertical="top")
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
FILL_WARN = PatternFill("solid", fgColor="FCE8C8")
FILL_DANGER = PatternFill("solid", fgColor="F8D7DA")
FILL_OK = PatternFill("solid", fgColor="D4EDDA")
FILL_INFO = PatternFill("solid", fgColor="DCEBF7")


def _tulis_tabel(ws, mulai_baris: int, headers: list[str], rows: list[list], lebar: list[float] | None = None):
    for c, h in enumerate(headers, start=1):
        cell = ws.cell(row=mulai_baris, column=c, value=h)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = CENTER
        cell.border = BORDER
    for r_idx, row in enumerate(rows, start=mulai_baris + 1):
        for c_idx, val in enumerate(row, start=1):
            cell = ws.cell(row=r_idx, column=c_idx, value=val)
            cell.border = BORDER
            cell.alignment = WRAP if isinstance(val, str) and len(val) > 25 else Alignment(vertical="top", wrap_text=True)
    if lebar:
        for i, w in enumerate(lebar, start=1):
            ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = ws.cell(row=mulai_baris + 1, column=1)
    if rows:
        ws.auto_filter.ref = f"A{mulai_baris}:{get_column_letter(len(headers))}{mulai_baris + len(rows)}"
    return mulai_baris + len(rows) + 2


def _sheet_ringkasan(wb, dok) -> None:
    ws = wb.active
    ws.title = "Ringkasan"
    ws["A1"] = dok.judul
    ws["A1"].font = TITLE_FONT
    ws.merge_cells("A1:D1")
    ws["A2"] = f"Dibuat dari Rapor Pendidikan Tahun {dok.rapor.tahun if dok.rapor else '-'} • Mode: {dok.get_mode_analisis_display()}"
    ws["A2"].font = Font(italic=True, size=10, color="555555")
    ws.merge_cells("A2:D2")

    baris = [
        ("Satuan Pendidikan", dok.satuan.nama),
        ("NPSN", dok.satuan.npsn),
        ("Jenis Dokumen", dok.get_jenis_display()),
        ("Tahun", dok.label_tahun),
        ("Rapor Pendidikan", f"Tahun {dok.rapor.tahun}" if dok.rapor else "-"),
        ("Status", dok.get_status_display()),
        ("Versi Berkas", dok.versi),
        ("Jumlah Kegiatan Program", dok.program.count()),
        ("Jumlah Baris RKAS", dok.anggaran.count()),
        ("Total Usulan BOS/BOSP", int(dok.total_bos or 0)),
        ("Total Usulan Non-BOS", int(dok.total_non_bos or 0)),
        ("Total Belum Ditentukan", int(dok.total_belum or 0)),
        ("Total Estimasi", int(dok.total_estimasi or 0)),
        ("Pagu BOS/BOSP Sekolah", int(dok.satuan.dana_bos or 0)),
        ("Catatan AI", (dok.konteks or {}).get("ai_status", "-")),
        ("Catatan Penyusun", dok.catatan or "-"),
    ]
    r = 4
    for label, value in baris:
        ws.cell(row=r, column=1, value=label).font = BOLD
        c = ws.cell(row=r, column=2, value=value)
        c.alignment = Alignment(wrap_text=True)
        if label.startswith("Total") or "Pagu" in label:
            c.number_format = '"Rp" #,##0'
        r += 1
    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 55

    ev = dok.evaluasi.first()
    if ev:
        r += 1
        ws.cell(row=r, column=1, value="Evaluasi Terakhir").font = TITLE_FONT
        r += 1
        ws.cell(row=r, column=1, value="Skor / Status").font = BOLD
        ws.cell(row=r, column=2, value=f"{ev.skor}/100 — {ev.get_status_display()} ({ev.get_sumber_display()}, versi {ev.versi})")
        r += 2
        temuan = (ev.ringkasan or {}).get("temuan") or []
        if temuan:
            ws.cell(row=r, column=1, value="Temuan").font = BOLD
            r += 1
            for t in temuan:
                ws.cell(row=r, column=1, value=t.get("judul", ""))
                ws.cell(row=r, column=2, value=t.get("pesan", ""))
                ws.cell(row=r, column=1).fill = {
                    "ok": FILL_OK,
                    "warn": FILL_WARN,
                    "danger": FILL_DANGER,
                    "info": FILL_INFO,
                }.get(t.get("level"), FILL_INFO)
                r += 1


def _sheet_indikator(wb, rapor) -> None:
    ws = wb.create_sheet("Indikator Rapor")
    headers = [
        "Urutan", "Kode", "Induk", "Level", "Nama Indikator", "Capaian", "Kategori", "Skor",
        "Satuan", "Perubahan", "Arah", "Skor Tahun Lalu", "Peringkat Kab/Kota", "Peringkat Nasional",
        "Sumber Data", "Definisi Capaian", "Deskripsi",
    ]
    rows = []
    for i in rapor.indikator.all():
        rows.append(
            [
                i.urutan, i.kode, i.induk_kode, i.get_level_display(), i.nama, i.capaian, i.kategori_capaian,
                float(i.skor) if i.skor is not None else None, i.satuan, i.perubahan_text,
                i.get_arah_perubahan_display(), float(i.skor_tahun_lalu) if i.skor_tahun_lalu is not None else None,
                i.peringkat_kab, i.peringkat_nasional, i.sumber_data, i.definisi_capaian, i.deskripsi,
            ]
        )
    _tulis_tabel(
        ws, 1, headers, rows,
        lebar=[7, 9, 9, 16, 42, 28, 12, 9, 8, 14, 12, 12, 20, 20, 18, 40, 50],
    )


def _sheet_prioritas(wb, rapor) -> None:
    ws = wb.create_sheet("Prioritas PBD")
    headers = [
        "Prioritas", "No Rekomendasi", "Kode Indikator", "Indikator Prioritas", "Capaian", "Skor",
        "Akar Level 1", "Kode Akar", "Akar Masalah", "Penjelasan Akar", "Inspirasi Kegiatan Benahi",
        "Tautan Referensi", "Kategori ARKAS", "Padanan Kegiatan ARKAS",
    ]
    rows = []
    for p in daftar_prioritas(rapor):
        for a in p["akar_masalah"]:
            rows.append(
                [
                    p["prioritas"], a["no_urut"], p["indikator_kode"], p["indikator_nama"], p["capaian"], p["skor_text"],
                    a["akar_level1_nama"], a["akar_kode"], a["akar_nama"], a["penjelasan_akar"],
                    "\n".join(f"{i+1}. {x}" for i, x in enumerate(a["inspirasi_kegiatan"])),
                    a["tautan"], a["kategori_arkas"], "\n".join(f"- {k}" for k in a["kegiatan_arkas"]),
                ]
            )
    _tulis_tabel(
        ws, 1, headers, rows,
        lebar=[8, 10, 10, 32, 22, 9, 28, 9, 34, 42, 60, 28, 20, 60],
    )


def _sheet_program(wb, dok) -> None:
    nama = "RKT" if dok.jenis == "RKT_RKAS" else "Program RKJM"
    ws = wb.create_sheet(nama)
    headers = [
        "No", "Tahun ke-", "Tahun Target", "Prioritas", "Indikator Prioritas", "Capaian", "Akar Masalah",
        "Benahi / Program", "Kegiatan", "Penjelasan", "Perlu Biaya", "Estimasi Biaya",
        "Penanda Sumber", "Label Sumber Dana", "Status Penanda", "Catatan Penanda",
        "Bulan", "Tahun Pelaksanaan", "Status Verifikasi", "Catatan Verifikasi",
    ]
    rows = []
    for idx, p in enumerate(dok.program.all(), start=1):
        rows.append(
            [
                idx, p.tahun_ke, ", ".join(str(x) for x in (p.tahun_targets or [])),
                p.prioritas, p.indikator_nama, p.capaian, p.akar_nama,
                p.benahi, p.kegiatan, p.penjelasan, "Ya" if p.perlu_biaya else "Tidak",
                int(p.estimasi_biaya or 0), p.get_sumber_pembiayaan_display(), p.label_sumber_dana,
                p.get_status_penanda_display(), p.catatan_penanda, p.bulan_label,
                ", ".join(str(x) for x in (p.tahun_targets or [])),
                p.get_status_verifikasi_display(), p.catatan_verifikasi,
            ]
        )
    mulai = _tulis_tabel(
        ws, 1, headers, rows,
        lebar=[5, 8, 10, 8, 28, 20, 26, 32, 40, 48, 9, 14, 28, 24, 14, 34, 20, 12, 14, 24],
    )
    ws.cell(row=1, column=1)
    if mulai:
        # format kolom estimasi (L)
        for r in range(2, 2 + len(rows)):
            ws.cell(row=r, column=12).number_format = '"Rp" #,##0'


def _sheet_rkas(wb, dok) -> None:
    ws = wb.create_sheet("RKAS")
    headers = [
        "No", "Tahun ke-", "Prioritas", "Indikator Prioritas", "Kegiatan Benahi", "Penjelasan Implementasi",
        "Kegiatan ARKAS", "Uraian Kegiatan/Barang-Jasa", "Kode Rekening", "Bulan", "Jumlah", "Satuan",
        "Harga Satuan", "Total", "Penanda Sumber Pembiayaan", "Label Sumber Dana", "Status Penanda",
        "Perlu Validasi Manual", "Catatan Penyesuaian",
    ]
    rows = []
    for idx, a in enumerate(dok.anggaran.all(), start=1):
        rows.append(
            [
                idx, a.tahun_ke, a.prioritas, a.indikator_nama, a.kegiatan_benahi, a.penjelasan,
                a.kegiatan_arkas, a.uraian, a.kode_rekening, a.bulan_label, float(a.jumlah), a.satuan,
                float(a.harga_satuan), float(a.total), a.get_sumber_pembiayaan_display(), a.label_sumber_dana,
                a.get_status_penanda_display(), "Ya" if a.perlu_validasi else "Tidak", a.catatan_penyesuaian,
            ]
        )
    _tulis_tabel(
        ws, 1, headers, rows,
        lebar=[5, 8, 8, 26, 30, 40, 40, 38, 14, 11, 9, 10, 15, 16, 28, 26, 13, 12, 38],
    )
    for r in range(2, 2 + len(rows)):
        ws.cell(row=r, column=13).number_format = '"Rp" #,##0'
        ws.cell(row=r, column=14).number_format = '"Rp" #,##0'
        val = rows[r - 2][14]
        if "Belum" in str(val):
            for c in range(1, len(headers) + 1):
                ws.cell(row=r, column=c).fill = FILL_WARN
        elif "Non-BOS" in str(val):
            for c in range(1, len(headers) + 1):
                ws.cell(row=r, column=c).fill = FILL_INFO
    # total row
    if rows:
        r_total = 2 + len(rows)
        ws.cell(row=r_total, column=7, value="TOTAL").font = BOLD
        ws.cell(row=r_total, column=14, value=f"=SUM(N2:N{r_total - 1})").font = BOLD
        ws.cell(row=r_total, column=14).number_format = '"Rp" #,##0'


def _sheet_penyesuaian(wb, dok) -> None:
    ws = wb.create_sheet("Penyesuaian Sumber Dana")
    headers = [
        "No", "Tahun ke-", "Kegiatan ARKAS", "Uraian", "Total", "Penanda Saat Ini", "Label Saat Ini",
        "Usulan Penyesuaian", "Catatan untuk Bendahara/Kepala Sekolah",
    ]
    rows = []
    for idx, a in enumerate(dok.anggaran.all(), start=1):
        if a.sumber_pembiayaan == "BOS" and not a.perlu_validasi:
            continue
        saran = "Tinjau: BOS / Non-BOS / Tunda"
        if a.sumber_pembiayaan == "BELUM_DITENTUKAN":
            saran = "Belum ditentukan → sesuaikan manual"
        elif a.sumber_pembiayaan == "NON_BOS":
            saran = "Non-BOS → pastikan dana tersedia"
        rows.append(
            [
                idx, a.tahun_ke, a.kegiatan_arkas, a.uraian, float(a.total), a.get_sumber_pembiayaan_display(),
                a.label_sumber_dana, saran, a.catatan_penyesuaian or "",
            ]
        )
    _tulis_tabel(
        ws, 1, headers, rows,
        lebar=[5, 8, 42, 42, 16, 28, 28, 32, 50],
    )
    for r in range(2, 2 + len(rows)):
        ws.cell(row=r, column=5).number_format = '"Rp" #,##0'


def _sheet_targets(wb, dok) -> None:
    ws = wb.create_sheet("Target Tahunan")
    targets = (dok.konteks or {}).get("targets") or []
    tahun_labels = list(range(dok.tahun_awal, dok.tahun_akhir + 1))
    headers = ["Kode", "Indikator Prioritas", "Baseline", "Satuan"] + [f"Target {t}" for t in tahun_labels]
    rows = []
    for t in targets:
        rows.append(
            [
                t.get("indikator_kode"), t.get("indikator_nama"), t.get("baseline_text"),
                t.get("satuan"),
            ]
            + [v for v in (t.get("targets") or [])]
        )
    _tulis_tabel(ws, 1, headers, rows)


def _sheet_rekomendasi_detail(wb, rapor) -> None:
    ws = wb.create_sheet("Rekomendasi Lengkap")
    headers = ["Jenis", "No", "Kode Indikator", "Indikator", "Capaian", "Skor", "Akar Level 1", "Akar Masalah", "Penjelasan", "Kegiatan Benahi (Inspirasi)", "Kegiatan ARKAS"]
    rows = []
    for r in RekomendasiPBD.objects.filter(rapor=rapor).order_by("jenis", "no_urut", "pk"):
        rows.append(
            [
                r.get_jenis_display(), r.no_urut, r.indikator_kode, r.indikator_nama, r.capaian, r.skor_text,
                r.akar_level1_nama, r.akar_nama, r.penjelasan_akar,
                "\n".join(r.inspirasi_kegiatan or []), "\n".join(r.kegiatan_arkas or []),
            ]
        )
    _tulis_tabel(ws, 1, headers, rows, lebar=[22, 6, 10, 30, 22, 9, 26, 34, 40, 60, 50])


def bangun_xlsx_dokumen(dok) -> bytes:
    wb = openpyxl.Workbook()
    _sheet_ringkasan(wb, dok)
    if dok.rapor_id:
        _sheet_indikator(wb, dok.rapor)
        _sheet_prioritas(wb, dok.rapor)
        _sheet_rekomendasi_detail(wb, dok.rapor)
    _sheet_program(wb, dok)
    _sheet_rkas(wb, dok)
    _sheet_penyesuaian(wb, dok)
    _sheet_targets(wb, dok)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def bangun_xlsx_analisis(dok) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Ringkasan Analisis"
    ws["A1"] = f"Analisis Rapor Pendidikan {dok.satuan.nama} Tahun {dok.rapor.tahun if dok.rapor else '-'}"
    ws["A1"].font = TITLE_FONT
    ws.merge_cells("A1:D1")
    if dok.rapor:
        ring = dok.rapor.ringkasan or {}
        baris = [
            ("Satuan Pendidikan", dok.satuan.nama),
            ("NPSN", dok.satuan.npsn),
            ("Tahun Rapor", dok.rapor.tahun),
            ("Jumlah Indikator Terurai", ring.get("jumlah_indikator", dok.rapor.indikator.count())),
            ("Jumlah Indikator Prioritas", ring.get("jumlah_indikator_prioritas", "-")),
            ("Jumlah Rekomendasi Prioritas (pasangan akar)", ring.get("jumlah_prioritas", "-")),
            ("Jumlah Rekomendasi Keseluruhan", ring.get("jumlah_keseluruhan", "-")),
            ("Total Estimasi RKAS", int(dok.total_estimasi or 0)),
            ("Usulan BOS", int(dok.total_bos or 0)),
            ("Usulan Non-BOS", int(dok.total_non_bos or 0)),
            ("Belum Ditentukan", int(dok.total_belum or 0)),
            ("Putusan Evaluasi", dok.evaluasi.first().get_status_display() if dok.evaluasi.exists() else "-"),
        ]
        r = 3
        for label, value in baris:
            ws.cell(row=r, column=1, value=label).font = BOLD
            c = ws.cell(row=r, column=2, value=value)
            if label.startswith(("Total", "Usulan", "Belum")):
                c.number_format = '"Rp" #,##0'
            r += 1
        ws.column_dimensions["A"].width = 34
        ws.column_dimensions["B"].width = 50
        r += 1
        ws.cell(row=r, column=1, value="Indikator Terendah").font = TITLE_FONT
        r += 1
        for item in ring.get("terendah") or []:
            ws.cell(row=r, column=1, value=f"{item.get('kode')} {item.get('nama')}")
            ws.cell(row=r, column=2, value=f"{item.get('capaian')} ({item.get('skor_text')})")
            r += 1
        r += 1
        ws.cell(row=r, column=1, value="Indikator Menurun").font = TITLE_FONT
        r += 1
        for item in ring.get("menurun") or []:
            ws.cell(row=r, column=1, value=f"{item.get('kode')} {item.get('nama')}")
            ws.cell(row=r, column=2, value=item.get("perubahan_text"))
            r += 1
        _sheet_indikator(wb, dok.rapor)
        _sheet_prioritas(wb, dok.rapor)
        _sheet_rekomendasi_detail(wb, dok.rapor)
        _sheet_targets(wb, dok)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
