"""Utilitas pembuatan dokumen Word (.docx) untuk RKT/RKAS dan RKJM."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from docx import Document
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from ..katalog_bulan import BULAN_PANJANG, BULAN_SINGKAT
from ..services.analisis import fmt_angka
from ..services.katalog import LANDASAN_HUKUM

NAMA_BULAN = BULAN_PANJANG
NAMA_BULAN_SINGKAT = BULAN_SINGKAT
FONT_UTAMA = "Arial"


def rupiah(nilai) -> str:
    try:
        angka = int(round(float(nilai or 0)))
    except (TypeError, ValueError):
        angka = 0
    return "Rp " + f"{angka:,}".replace(",", ".")


def tanggal_indonesia(nilai: date | None) -> str:
    if not nilai:
        return ""
    return f"{nilai.day} {BULAN_PANJANG[nilai.month - 1]} {nilai.year}"


def _atur_rfonts(rpr, name: str):
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    for tema in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        rfonts.attrib.pop(qn(tema), None)
    for atribut in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rfonts.set(qn(atribut), name)


def _set_font_style(style, name=FONT_UTAMA, size=11, bold=None, color=None):
    style.font.name = name
    style.font.size = Pt(size)
    if bold is not None:
        style.font.bold = bold
    if color is not None:
        style.font.color.rgb = color
    _atur_rfonts(style.element.get_or_add_rPr(), name)


def _set_run_font(run, name: str = FONT_UTAMA):
    """Pastikan seluruh teks yang dibuat memakai Arial, bukan Times New Roman."""
    run.font.name = name
    _atur_rfonts(run._element.get_or_add_rPr(), name)


def _paksa_rpr_anak(r, name: str = FONT_UTAMA):
    rpr = r.find(qn("w:rPr"))
    if rpr is None:
        rpr = OxmlElement("w:rPr")
        r.insert(0, rpr)
    _atur_rfonts(rpr, name)


def paksa_font_dokumen(doc, name: str = FONT_UTAMA):
    """Pastikan seluruh style, run, header, dan footer memakai Arial."""
    styles_el = doc.styles.element
    defaults = styles_el.find(qn("w:docDefaults"))
    if defaults is not None:
        rpr_def = defaults.find(qn("w:rPrDefault"))
        if rpr_def is None:
            rpr_def = OxmlElement("w:rPrDefault")
            defaults.insert(0, rpr_def)
        rpr = rpr_def.find(qn("w:rPr"))
        if rpr is None:
            rpr = OxmlElement("w:rPr")
            rpr_def.append(rpr)
        _atur_rfonts(rpr, name)
    for style in styles_el.iter(qn("w:style")):
        rpr = style.find(qn("w:rPr"))
        if rpr is None:
            rpr = OxmlElement("w:rPr")
            pengikut = None
            for tag in ("w:tblPr", "w:trPr", "w:tcPr", "w:tblStylePr"):
                pengikut = style.find(qn(tag))
                if pengikut is not None:
                    break
            if pengikut is not None:
                pengikut.addprevious(rpr)
            else:
                style.append(rpr)
        _atur_rfonts(rpr, name)
    for rpr in styles_el.iter(qn("w:rPr")):
        _atur_rfonts(rpr, name)
    akar = [doc.element.body]
    for part in doc.part.package.parts:
        ct = getattr(part, "content_type", "") or ""
        if ct.endswith(("wordprocessingml.header+xml", "wordprocessingml.footer+xml")) and hasattr(part, "element"):
            akar.append(part.element)
    for root in akar:
        for r in root.iter(qn("w:r")):
            _paksa_rpr_anak(r, name)


def atur_section(section, landscape: bool = False):
    if landscape:
        section.orientation = WD_ORIENT.LANDSCAPE
        section.page_width = Cm(29.7)
        section.page_height = Cm(21.0)
        section.left_margin = Cm(2.0)
        section.right_margin = Cm(2.0)
    else:
        section.orientation = WD_ORIENT.PORTRAIT
        section.page_width = Cm(21.0)
        section.page_height = Cm(29.7)
        section.left_margin = Cm(3.0)
        section.right_margin = Cm(2.0)
    section.top_margin = Cm(2.5)
    section.bottom_margin = Cm(2.5)


def buat_dokumen() -> Document:
    doc = Document()
    _set_font_style(doc.styles["Normal"], size=11)
    for nama_style, ukuran, tebal in (
        ("Heading 1", 14, True),
        ("Heading 2", 12, True),
        ("Heading 3", 11, True),
        ("List Bullet", 11, None),
        ("List Paragraph", 11, None),
        ("No Spacing", 11, None),
        ("Title", 16, True),
        ("Subtitle", 12, None),
        ("Caption", 10, None),
        ("Quote", 11, None),
        ("Footer", 10, None),
        ("Header", 10, None),
    ):
        try:
            _set_font_style(doc.styles[nama_style], size=ukuran, bold=tebal, color=RGBColor(0, 0, 0) if nama_style.startswith("Heading") else None)
        except KeyError:
            pass
    atur_section(doc.sections[0], landscape=False)
    # Footer nomor halaman
    footer_p = doc.sections[0].footer.paragraphs[0]
    footer_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = footer_p.add_run()
    _set_run_font(run)
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), "PAGE")
    run._r.addnext(fld)
    return doc


def section_baru(doc: Document, landscape: bool = False):
    sec = doc.add_section(WD_SECTION.NEW_PAGE)
    atur_section(sec, landscape=landscape)
    return sec


def heading(doc: Document, teks: str, level: int = 1, center: bool = False):
    p = doc.add_heading(teks, level=level)
    if center:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for run in p.runs:
        _set_run_font(run)
    return p


def paragraf(doc: Document, teks: str = "", bold: bool = False, italic: bool = False, align: str | None = None, size: int | None = None, space_after: int = 6):
    p = doc.add_paragraph()
    if align == "center":
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    elif align == "justify":
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    elif align == "right":
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p.paragraph_format.space_after = Pt(space_after)
    if teks:
        run = p.add_run(teks)
        _set_run_font(run)
        run.bold = bold
        run.italic = italic
        if size:
            run.font.size = Pt(size)
    return p


def paragraf_multibaris(doc: Document, teks: str, align: str = "justify"):
    for bagian in [b.strip() for b in (teks or "").split("\n\n") if b.strip()]:
        paragraf(doc, bagian, align=align)


def daftar_poin(doc: Document, items: list[str], style: str = "List Bullet"):
    for item in items:
        if not str(item or "").strip():
            continue
        try:
            p = doc.add_paragraph(str(item).strip(), style=style)
        except KeyError:
            p = paragraf(doc, "• " + str(item).strip())
        else:
            for run in p.runs:
                _set_run_font(run)


def daftar_nomor(doc: Document, items: list[str]):
    for idx, item in enumerate(items, start=1):
        if not str(item or "").strip():
            continue
        paragraf(doc, f"{idx}. {str(item).strip()}", align="justify", space_after=3)


def _shade(cell, fill: str = "D9E2F3"):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tcPr.append(shd)


def _set_repeat_header(row):
    trPr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:tblHeader")
    el.set(qn("w:val"), "true")
    trPr.append(el)


def _set_cell_margins(table, top=40, bottom=40, left=70, right=70):
    tblPr = table._tbl.tblPr
    mar = OxmlElement("w:tblCellMar")
    for sisi, val in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        el = OxmlElement(f"w:{sisi}")
        el.set(qn("w:w"), str(val))
        el.set(qn("w:type"), "dxa")
        mar.append(el)
    tblPr.append(mar)


def isi_sel(cell, teks, bold: bool = False, size: float = 8, align: str = "left"):
    cell.text = ""
    lines = str(teks if teks is not None else "").split("\n")
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.space_before = Pt(0)
    if align == "center":
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    elif align == "right":
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    elif align == "justify":
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    for i, line in enumerate(lines):
        if i > 0:
            p = cell.add_paragraph()
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.space_before = Pt(0)
        run = p.add_run(line)
        _set_run_font(run)
        run.bold = bold
        run.font.size = Pt(size)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def tabel(
    doc: Document,
    headers: list[str],
    rows: list[list],
    size: float = 8,
    header_fill: str = "D9E2F3",
    lebar_cm: list[float] | None = None,
    align_kolom: dict[int, str] | None = None,
    header_center: bool = True,
):
    align_kolom = align_kolom or {}
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    _set_cell_margins(table)
    hdr = table.rows[0]
    _set_repeat_header(hdr)
    for idx, h in enumerate(headers):
        isi_sel(hdr.cells[idx], h, bold=True, size=size, align="center" if header_center else "left")
        _shade(hdr.cells[idx], header_fill)
    for row_data in rows:
        row = table.add_row()
        for idx, val in enumerate(row_data):
            align = align_kolom.get(idx, "left")
            isi_sel(row.cells[idx], val, size=size, align=align)
    if lebar_cm:
        for row in table.rows:
            for idx, w in enumerate(lebar_cm):
                if idx < len(row.cells):
                    row.cells[idx].width = Cm(w)
    return table


# ---------------------------------------------------------------------------
# Bagian-bagian dokumen bersama
# ---------------------------------------------------------------------------
def halaman_cover(doc: Document, satuan, judul_utama: str, subjudul_tahun: str):
    for _ in range(3):
        paragraf(doc, "", space_after=6)
    paragraf(doc, judul_utama.upper(), bold=True, align="center", size=16, space_after=6)
    paragraf(doc, (satuan.nama or "").upper(), bold=True, align="center", size=16, space_after=6)
    paragraf(doc, subjudul_tahun.upper(), bold=True, align="center", size=14, space_after=24)
    paragraf(doc, "DISUSUN OLEH:", bold=True, align="center", size=11, space_after=2)
    paragraf(doc, "TIM PENGEMBANG SEKOLAH", bold=True, align="center", size=11, space_after=16)
    paragraf(doc, (satuan.jenjang.upper() + " " + satuan.status_sekolah.upper() + " " + satuan.nama.upper()).strip(), bold=True, align="center", size=12, space_after=4)
    alamat = ", ".join(x for x in (satuan.alamat, satuan.desa, satuan.kecamatan, satuan.kabupaten, satuan.provinsi) if x)
    paragraf(doc, f"ALAMAT: {alamat or '-'}", align="center", size=10, space_after=2)
    if satuan.kode_pos:
        paragraf(doc, f"KODE POS {satuan.kode_pos}", align="center", size=10, space_after=2)
    if satuan.email:
        paragraf(doc, f"e-mail: {satuan.email}", align="center", size=10, space_after=2)
    if satuan.website:
        paragraf(doc, f"website: {satuan.website}", align="center", size=10, space_after=2)
    paragraf(doc, "", space_after=18)
    dinas = satuan.dinas_induk or "Dinas Pendidikan Pemuda dan Olahraga"
    paragraf(doc, dinas.upper(), bold=True, align="center", size=12, space_after=2)
    kab = satuan.nama_kabupaten_dinas or satuan.kabupaten
    if kab:
        paragraf(doc, f"KABUPATEN {kab.upper()}" if not kab.upper().startswith("KABUPATEN") else kab.upper(), bold=True, align="center", size=12, space_after=2)
    paragraf(doc, str(subjudul_tahun.split()[-1] if subjudul_tahun.split() else ""), bold=True, align="center", size=12)
    doc.add_page_break()


def _blok_ttd(cell, pembuka: str, nama: str, nip: str = "", pangkat: str = "", gelar_bawah: str = ""):
    isi_sel(cell, pembuka, size=10)
    for _ in range(4):
        cell.add_paragraph("")
    if nama:
        p = cell.add_paragraph()
        r = p.add_run(nama)
        _set_run_font(r)
        r.bold = True
        r.font.size = Pt(10)
        r.underline = True
    if pangkat:
        p = cell.add_paragraph()
        r = p.add_run(pangkat)
        _set_run_font(r)
        r.font.size = Pt(9)
    if nip:
        p = cell.add_paragraph()
        r = p.add_run(f"NIP {nip}")
        _set_run_font(r)
        r.font.size = Pt(9)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP


def lembar_pengesahan(doc: Document, satuan, jenis_label: str, tahun_teks: str):
    doc.add_page_break()
    heading(doc, "LEMBAR PENGESAHAN", level=1, center=True)
    paragraf(
        doc,
        f"{jenis_label} {satuan.nama} Tahun {tahun_teks} disusun dengan memperhatikan masukan warga sekolah dan pemangku kepentingan lain sebagai pedoman mengembangkan dan meningkatkan mutu sekolah.",
        align="justify",
    )
    paragraf(doc, "", space_after=8)
    tanggal = tanggal_indonesia(satuan.tanggal_ttd) if satuan.tanggal_ttd else f"……………… {tahun_teks.split()[-1]}"
    tempat = satuan.tempat_ttd or satuan.kabupaten or "………………"
    table = doc.add_table(rows=2, cols=2)
    table.style = "Table Grid"
    table.autofit = True
    _blok_ttd(
        table.cell(0, 0),
        "Mengetahui,\nKomite Sekolah\n\n",
        satuan.nama_komite or "………………………………",
        satuan.nip_komite,
    )
    _blok_ttd(
        table.cell(0, 1),
        f"{tempat}, {tanggal}\nKepala Sekolah\n",
        satuan.nama_kepala or "………………………………",
        satuan.nip_kepala,
        " ".join(x for x in (satuan.pangkat_kepala, satuan.golongan_kepala) if x),
    )
    merged = table.cell(1, 0).merge(table.cell(1, 1))
    _blok_ttd(
        merged,
        f"Mengesahkan,\nKepala {satuan.dinas_induk or 'Dinas Pendidikan'}\nKabupaten/Kota {satuan.nama_kabupaten_dinas or satuan.kabupaten or '………………'}\n",
        satuan.nama_kepala_dinas or "………………………………",
        satuan.nip_kepala_dinas,
        satuan.pangkat_kepala_dinas,
    )
    out = []
    for row in table.rows:
        out.append(row.cells[0].width if row.cells else Cm(7))
    doc.add_page_break()


def kata_pengantar(doc: Document, satuan, jenis_label: str, jenis_singkat: str, tahun_teks: str):
    heading(doc, "KATA PENGANTAR", level=1, center=True)
    nama = satuan.nama or "Satuan Pendidikan"
    paragraf(
        doc,
        f"Puji syukur kami panjatkan ke hadirat Tuhan Yang Maha Esa karena atas limpahan rahmat dan hidayah-Nya "
        f"{jenis_label} ({jenis_singkat}) {nama} Tahun {tahun_teks} dapat diselesaikan.",
        align="justify",
    )
    paragraf(
        doc,
        f"Penyelenggaraan pendidikan di {nama} memerlukan pedoman agar terarah dan mencapai tujuan, sehingga perlu "
        f"disusun {jenis_singkat}. Dokumen ini disusun berdasarkan Perencanaan Berbasis Data (PBD) menggunakan "
        f"Rapor Pendidikan serta hasil musyawarah Kepala Sekolah, dewan guru, Komite Sekolah, dan Pengawas Sekolah.",
        align="justify",
    )
    paragraf(doc, "Pada kesempatan ini kami mengucapkan terima kasih kepada:", align="justify")
    daftar_poin(
        doc,
        [
            f"Kepala {satuan.dinas_induk or 'Dinas Pendidikan'} dan jajarannya yang telah memberikan bimbingan dan arahan;",
            "Pengawas Sekolah yang telah memberikan bimbingan dan arahan dalam penyusunan dokumen ini;",
            f"Komite Sekolah {nama} yang telah berperan aktif memberikan sumbangan pemikiran;",
            f"Dewan Guru {nama} yang telah memberikan masukan dan sumbangan pemikiran;",
            "Pihak-pihak lain yang tidak dapat kami sebutkan satu per satu yang telah memberikan bantuan.",
        ],
    )
    paragraf(
        doc,
        "Kami menyadari dokumen ini masih belum sempurna. Oleh karena itu, kritik dan masukan yang membangun sangat "
        "kami harapkan agar perencanaan sekolah menjadi lebih baik dan bermanfaat bagi peningkatan mutu layanan pendidikan.",
        align="justify",
    )
    paragraf(doc, "", space_after=6)
    tanggal = tanggal_indonesia(satuan.tanggal_ttd) if satuan.tanggal_ttd else f"……………… {tahun_teks.split()[-1]}"
    tempat = satuan.tempat_ttd or satuan.kabupaten or "………………"
    p = paragraf(doc, f"{tempat}, {tanggal}", align="right")
    paragraf(doc, "Kepala Sekolah,", align="right")
    for _ in range(3):
        paragraf(doc, "", align="right", space_after=0)
    paragraf(doc, satuan.nama_kepala or "………………………………", bold=True, align="right")
    if satuan.nip_kepala:
        paragraf(doc, f"NIP {satuan.nip_kepala}", align="right")
    doc.add_page_break()


def daftar_isi(doc: Document, daftar: list[tuple[str, int]]):
    heading(doc, "DAFTAR ISI", level=1, center=True)
    for teks, level in daftar:
        p = paragraf(doc, teks, bold=(level == 0), space_after=2)
        if level:
            p.paragraph_format.left_indent = Cm(0.75 * level)
    doc.add_page_break()


def bab_pendahuluan(doc: Document, satuan, rapor, konteks: dict, jenis: str, tahun_awal: int, tahun_akhir: int):
    tahun_teks = str(tahun_awal) if tahun_awal == tahun_akhir else f"{tahun_awal} s.d. {tahun_akhir}"
    singkat = "Rencana Kerja Jangka Menengah (RKJM)" if jenis == "RKJM" else "Rencana Kegiatan dan Anggaran Sekolah (RKAS)"
    heading(doc, "BAB I\nPENDAHULUAN", level=1, center=True)
    heading(doc, "1.1 Latar Belakang", level=2)
    paragraf_multibaris(doc, konteks.get("latar_belakang", ""))
    heading(doc, "1.2 Landasan Hukum", level=2)
    paragraf(doc, f"Penyusunan {singkat} Tahun {tahun_teks} berpedoman pada peraturan dan ketentuan berikut:")
    daftar_poin(doc, LANDASAN_HUKUM)
    if satuan.data_tambahan.get("landasan_hukum_tambahan"):
        tambahan = satuan.data_tambahan["landasan_hukum_tambahan"]
        if isinstance(tambahan, str):
            tambahan = [x.strip() for x in tambahan.splitlines() if x.strip()]
        daftar_poin(doc, tambahan)
    heading(doc, "1.3 Tujuan", level=2)
    paragraf(doc, f"Penyusunan {singkat} ini bertujuan untuk:")
    daftar_poin(
        doc,
        [
            "Menjamin agar tujuan sekolah yang telah ditetapkan dapat dicapai dengan tingkat kepastian yang tinggi dan risiko kecil;",
            "Menyediakan panduan bagi sekolah dalam memanfaatkan sumber daya dan dukungan pemerintah maupun nonpemerintah;",
            "Menjamin terciptanya integrasi, sinkronisasi, dan sinergi antar pelaku kepentingan serta antar waktu;",
            "Menjamin tercapainya penggunaan sumber daya secara efisien, efektif, berkeadilan, dan berkelanjutan;",
            "Menjadi tolok ukur keberhasilan implementasi program peningkatan mutu pendidikan di sekolah;",
            "Membantu sekolah menyusun anggaran secara bijaksana dan responsif terhadap kebutuhan berbasis data.",
        ],
    )
    heading(doc, "1.4 Manfaat", level=2)
    paragraf(doc, f"Hasil penyusunan {singkat} ini diharapkan bermanfaat untuk:")
    daftar_poin(
        doc,
        [
            "Mempermudah Tim Pengembang Sekolah dalam melaksanakan pengembangan sekolah;",
            "Mempermudah Kepala Sekolah dalam melaksanakan monitoring dan evaluasi kegiatan;",
            "Mempermudah Kepala Sekolah mempersiapkan pembinaan dan penilaian oleh dinas terkait;",
            "Menjadi tolok ukur keberhasilan perencanaan dan pencapaian program kerja sekolah.",
        ],
    )
    heading(doc, "1.5 Ruang Lingkup", level=2)
    paragraf(
        doc,
        f"{singkat} Tahun {tahun_teks} disusun melalui tahapan (1) identifikasi masalah pendidikan yang "
        "perlu mendapatkan prioritas, (2) refleksi untuk menemukan akar masalah, (3) penyusunan program/kegiatan "
        "sebagai solusi, dan (4) penyusunan anggaran yang sesuai. Ruang lingkup pembahasan meliputi kemampuan literasi, "
        "kemampuan numerasi, karakter, kualitas pembelajaran, iklim keamanan, iklim kebinekaan, serta aspek pendukung "
        "lain yang tercantum dalam Rapor Pendidikan.",
        align="justify",
    )
    if rapor is not None:
        paragraf(
            doc,
            f"Data utama yang digunakan adalah Rapor Pendidikan Tahun {rapor.tahun} dengan proyeksi perencanaan "
            f"tahun {tahun_awal}.",
            italic=True,
        )
    doc.add_page_break()


def bab_profil_sekolah(doc: Document, satuan):
    heading(doc, "BAB II\nPROFIL SEKOLAH", level=1, center=True)
    heading(doc, "2.1 Visi Sekolah", level=2)
    paragraf(doc, f"Visi {satuan.nama} adalah: “{satuan.visi or '………………………………'}”.", align="justify")
    if satuan.indikator_visi:
        paragraf(doc, "Indikator visi:")
        daftar_poin(doc, satuan.daftar_baris(satuan.indikator_visi))
    heading(doc, "2.2 Misi Sekolah", level=2)
    misi = satuan.daftar_baris(satuan.misi)
    if misi:
        daftar_nomor(doc, misi)
    else:
        paragraf(doc, "………………………………")
    heading(doc, "2.3 Tujuan Sekolah", level=2)
    tujuan = satuan.daftar_baris(satuan.tujuan)
    if tujuan:
        daftar_poin(doc, tujuan)
    else:
        paragraf(doc, "………………………………")

    heading(doc, "2.4 Data Sekolah", level=2)
    paragraf(doc, "A. Identitas Sekolah", bold=True)
    tanggal_berdiri = tanggal_indonesia(satuan.tanggal_berdiri) if hasattr(satuan, "tanggal_berdiri") and satuan.tanggal_berdiri else (str(satuan.tahun_berdiri) if satuan.tahun_berdiri else "-")
    identitas = [
        ("Nama Sekolah", satuan.nama),
        ("NSS", satuan.nss or "-"),
        ("NIS", satuan.nis or "-"),
        ("NPSN", satuan.npsn or "-"),
        ("Alamat", ", ".join(x for x in (satuan.alamat, satuan.desa, satuan.kecamatan, satuan.kabupaten, satuan.provinsi) if x) or "-"),
        ("Kode Pos", satuan.kode_pos or "-"),
        ("Tahun Berdiri", str(satuan.tahun_berdiri or "-")),
        ("Tahun Beroperasi", str(satuan.tahun_beroperasi or "-")),
        ("Status Sekolah", satuan.status_sekolah or "-"),
        ("Akreditasi", satuan.akreditasi or "-"),
        ("Status Tanah", satuan.status_tanah or "-"),
        ("Luas Tanah", f"{satuan.luas_tanah} m2" if satuan.luas_tanah else "-"),
        ("Luas Bangunan", f"{satuan.luas_bangunan} m2" if satuan.luas_bangunan else "-"),
        ("Waktu Belajar", satuan.waktu_belajar or "-"),
        ("Telepon", satuan.telepon or "-"),
        ("Email", satuan.email or "-"),
        ("Website", satuan.website or "-"),
    ]
    tabel(doc, ["Keterangan", "Data"], identitas, size=9, lebar_cm=[5.5, 10.0], header_center=False)

    paragraf(doc, "", space_after=4)
    paragraf(doc, "B. Data Kepala Sekolah", bold=True)
    kepala = [
        ("Nama", satuan.nama_kepala or "-"),
        ("NIP", satuan.nip_kepala or "-"),
        ("Pangkat / Golongan", " ".join(x for x in (satuan.pangkat_kepala, satuan.golongan_kepala) if x) or "-"),
        ("Tempat, Tanggal Lahir", ", ".join(x for x in (satuan.tempat_lahir_kepala, tanggal_indonesia(satuan.tanggal_lahir_kepala)) if x) or "-"),
        ("Agama", satuan.agama_kepala or "-"),
        ("Jenis Kelamin", satuan.jenis_kelamin_kepala or "-"),
        ("Alamat Rumah", satuan.alamat_kepala or "-"),
        ("Nomor HP", satuan.hp_kepala or "-"),
        ("TMT CPNS", satuan.tmt_cpns_kepala or "-"),
        ("TMT Kepala Sekolah", satuan.tmt_kepsek or "-"),
        ("Pendidikan", satuan.pendidikan_kepala or "-"),
    ]
    tabel(doc, ["Keterangan", "Data"], kepala, size=9, lebar_cm=[5.5, 10.0], header_center=False)

    paragraf(doc, "", space_after=4)
    paragraf(doc, "C. Peserta Didik", bold=True)
    data_pd = satuan.data_peserta_didik or []
    if data_pd:
        baris = []
        for i, d in enumerate(data_pd, start=1):
            if isinstance(d, dict):
                baris.append(
                    [
                        str(d.get("no", i)),
                        str(d.get("kelas", d.get("rombel", ""))),
                        str(d.get("rombel", d.get("jml_rombel", ""))),
                        str(d.get("l", "")),
                        str(d.get("p", "")),
                        str(d.get("jml", d.get("jumlah", ""))),
                    ]
                )
        tabel(doc, ["No", "Kelas", "Jml Rombel", "L", "P", "Jumlah"], baris, size=9)
    else:
        paragraf(doc, f"Jumlah peserta didik: {satuan.jumlah_siswa} orang; jumlah rombongan belajar: {satuan.jumlah_rombel}." )

    paragraf(doc, "", space_after=4)
    paragraf(doc, "D. Keadaan Pendidik dan Tenaga Kependidikan", bold=True)
    tabel(
        doc,
        ["No", "Jenis", "ASN", "Non-ASN", "Jumlah"],
        [
            ["1", "Guru", str(satuan.jumlah_guru_asn), str(satuan.jumlah_guru_nonasn), str(satuan.total_guru)],
            ["2", "Tenaga kependidikan", str(satuan.jumlah_tendik_asn), str(satuan.jumlah_tendik_nonasn), str(satuan.total_tendik)],
            ["", "Jumlah", str(satuan.jumlah_guru_asn + satuan.jumlah_tendik_asn), str(satuan.jumlah_guru_nonasn + satuan.jumlah_tendik_nonasn), str(satuan.total_guru + satuan.total_tendik)],
        ],
        size=9,
        align_kolom={2: "center", 3: "center", 4: "center"},
    )

    if satuan.data_peserta_didik_agama:
        paragraf(doc, "", space_after=4)
        paragraf(doc, "E. Data Peserta Didik Menurut Agama", bold=True)
        baris = []
        for i, d in enumerate(satuan.data_peserta_didik_agama, start=1):
            if isinstance(d, dict):
                kelas = d.get("kelas") or {}
                if isinstance(kelas, dict):
                    baris.append([str(i), str(d.get("agama", "")), *[str(kelas.get(k, "-")) for k in ("I", "II", "III", "IV", "V", "VI")], str(d.get("jumlah", "-"))])
                else:
                    baris.append([str(i), str(d.get("agama", "")), str(kelas), str(d.get("jumlah", "-"))])
        if baris and len(baris[0]) == 9:
            tabel(doc, ["No", "Agama", "I", "II", "III", "IV", "V", "VI", "Jumlah"], baris, size=9)
        elif baris:
            tabel(doc, ["No", "Agama", "Kelas", "Jumlah"], baris, size=9)

    if satuan.prestasi:
        paragraf(doc, "", space_after=4)
        paragraf(doc, "F. Prestasi yang Diperoleh", bold=True)
        baris = []
        for i, d in enumerate(satuan.prestasi, start=1):
            if isinstance(d, dict):
                baris.append([str(i), str(d.get("jenis", "")), str(d.get("tingkat", "")), str(d.get("peringkat", "")), str(d.get("tahun", ""))])
            else:
                baris.append([str(i), str(d)])
        tabel(doc, ["No", "Jenis Prestasi", "Tingkat", "Peringkat", "Tahun"], baris, size=9)

    paragraf(doc, "", space_after=4)
    paragraf(doc, "G. Pendapatan dan Belanja Sekolah", bold=True)
    baris = [
        ["Dana BOS/BOSP", rupiah(satuan.dana_bos)],
        ["Dana PBPSD/APBD", rupiah(satuan.dana_pbpsd)],
        ["Dana Komite/Sumbangan", rupiah(satuan.dana_komite)],
        ["Total Pendapatan", rupiah(satuan.total_pendapatan)],
    ]
    tabel(doc, ["Sumber", "Jumlah"], baris, size=9, lebar_cm=[8.0, 7.0], align_kolom={1: "right"}, header_center=False)
    if satuan.data_tambahan:
        catatan = satuan.data_tambahan.get("catatan_profil")
        if catatan:
            paragraf(doc, catatan, align="justify")
    doc.add_page_break()


def tabel_bulanan_rkt(doc: Document, programs, tahun: int):
    """Tabel RKT dengan kolom bulan Jan–Des (18 kolom, landscape)."""
    headers = ["No", "Identifikasi Masalah", "Refleksi Akar Masalah", "Benahi", "Kegiatan", "Penjelasan Kegiatan"]
    n_bulan = 12
    table = doc.add_table(rows=2, cols=6 + n_bulan)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    _set_cell_margins(table, top=25, bottom=25, left=40, right=40)
    # Merge header vertikal untuk 6 kolom teks
    for idx, h in enumerate(headers):
        sel = table.cell(0, idx).merge(table.cell(1, idx))
        isi_sel(sel, h, bold=True, size=7, align="center")
        _shade(sel, "D9E2F3")
    # Merge semester
    sel_s1 = table.cell(0, 6).merge(table.cell(0, 11))
    isi_sel(sel_s1, "Semester 1", bold=True, size=7, align="center")
    _shade(sel_s1, "D9E2F3")
    sel_s2 = table.cell(0, 12).merge(table.cell(0, 17))
    isi_sel(sel_s2, "Semester 2", bold=True, size=7, align="center")
    _shade(sel_s2, "D9E2F3")
    for i, nama in enumerate(NAMA_BULAN_SINGKAT):
        sel = table.cell(1, 6 + i)
        isi_sel(sel, nama, bold=True, size=6.5, align="center")
        _shade(sel, "E8EEF7")
    _set_repeat_header(table.rows[0])
    _set_repeat_header(table.rows[1])

    for prog in programs:
        row = table.add_row()
        bulan_set = {int(b) for b in (prog.bulan or []) if 1 <= int(b) <= 12}
        values = [
            str(prog.prioritas),
            prog.indikator_nama,
            prog.akar_nama or prog.akar_level1,
            prog.benahi,
            prog.kegiatan,
            prog.penjelasan,
        ]
        for idx, val in enumerate(values):
            isi_sel(row.cells[idx], val, size=6.5, align="center" if idx == 0 else "left")
        for i in range(12):
            isi_sel(row.cells[6 + i], "✓" if (i + 1) in bulan_set else "", size=7, align="center")

    # Lebar kolom (total ~25.7 cm)
    widths = [0.8, 3.0, 3.0, 3.6, 3.6, 4.0] + [0.7] * 12
    for row in table.rows:
        for idx, w in enumerate(widths):
            row.cells[idx].width = Cm(w)
    return table


def tabel_program_rkjm(doc: Document, programs, tahun_labels: list[int]):
    headers = ["No", "Identifikasi Masalah", "Refleksi Akar Masalah", "Benahi", "Kegiatan", "Penjelasan Kegiatan"] + [str(t) for t in tahun_labels]
    jumlah_tahun = len(tahun_labels)
    table = doc.add_table(rows=1, cols=6 + jumlah_tahun)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    _set_cell_margins(table, top=25, bottom=25, left=40, right=40)
    hdr = table.rows[0]
    _set_repeat_header(hdr)
    for idx, h in enumerate(headers):
        isi_sel(hdr.cells[idx], h, bold=True, size=7.5, align="center")
        _shade(hdr.cells[idx], "D9E2F3")
    for prog in programs:
        row = table.add_row()
        targets = set(prog.tahun_targets or [prog.tahun_ke or 1])
        values = [
            str(prog.prioritas),
            prog.indikator_nama,
            prog.akar_nama or prog.akar_level1,
            prog.benahi,
            prog.kegiatan,
            prog.penjelasan,
        ] + ["✓" if t in targets else "" for t in range(1, jumlah_tahun + 1)]
        for idx, val in enumerate(values):
            isi_sel(row.cells[idx], val, size=7, align="center" if idx == 0 or idx >= 6 else "left")
    if jumlah_tahun == 4:
        widths = [0.8, 3.2, 3.2, 3.8, 3.8, 4.4, 1.6, 1.6, 1.6, 1.6]
    else:
        lebar_tahun = max(1.2, min(2.0, 10.0 / max(1, jumlah_tahun)))
        widths = [0.8, 3.2, 3.2, 3.8, 3.8, 4.4] + [lebar_tahun] * jumlah_tahun
    for row in table.rows:
        for idx, w in enumerate(widths):
            if idx < len(row.cells):
                row.cells[idx].width = Cm(w)
    return table


def tabel_rkas(doc: Document, anggaran):
    headers = [
        "No",
        "Kegiatan Benahi",
        "Penjelasan Implementasi",
        "Kegiatan ARKAS",
        "Uraian Kegiatan/Barang-Jasa",
        "Bulan",
        "Jumlah",
        "Satuan",
        "Harga Satuan",
        "Total",
        "Sumber Pembiayaan / Penanda",
    ]
    rows = []
    for i, a in enumerate(anggaran, start=1):
        if a.sumber_pembiayaan == "BOS":
            penanda = a.label_sumber_dana or "BOS"
        elif a.sumber_pembiayaan == "NON_BOS":
            penanda = a.label_sumber_dana or "Non-BOS"
        else:
            penanda = f"BELUM DITENTUKAN — sesuaikan manual\n{a.label_sumber_dana or ''}".strip()
        rows.append(
            [
                str(i),
                a.kegiatan_benahi,
                a.penjelasan,
                a.kegiatan_arkas,
                a.uraian,
                a.bulan_label,
                f"{fmt_angka(a.jumlah, 2)}",
                a.satuan,
                rupiah(a.harga_satuan),
                rupiah(a.total),
                penanda + ("\n[MANUAL]" if a.status_penanda == "MANUAL" else "\n[OTOMATIS]"),
            ]
        )
    table = tabel(
        doc,
        headers,
        rows,
        size=7,
        align_kolom={0: "center", 5: "center", 6: "right", 7: "center", 8: "right", 9: "right"},
    )
    widths = [0.7, 2.6, 3.2, 3.0, 3.6, 1.4, 1.0, 1.0, 1.8, 1.9, 2.6]
    for row in table.rows:
        for idx, w in enumerate(widths):
            if idx < len(row.cells):
                row.cells[idx].width = Cm(w)
    return table
