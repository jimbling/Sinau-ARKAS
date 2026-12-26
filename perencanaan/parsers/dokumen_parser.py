"""Parser dokumen acuan (RKT/RKAS/RKJM .docx) untuk analisis relevansi."""
from __future__ import annotations

import io
import re

import docx
from docx.table import Table
from docx.text.paragraph import Paragraph


def _bersih(teks: str) -> str:
    return re.sub(r"\s+", " ", (teks or "").replace("\xa0", " ")).strip()


def _cari_tabel_program(doc) -> list[dict]:
    program: list[dict] = []
    for tabel in doc.tables:
        if len(tabel.rows) < 2 or len(tabel.columns) < 5:
            continue
        header_teks = " ".join(
            _bersih(c.text).lower() for baris in tabel.rows[:2] for c in baris.cells
        )
        if "identifikasi" not in header_teks or "kegiatan" not in header_teks:
            continue
        # Deteksi indeks kolom dari baris header pertama yang memuat label.
        kolom: dict[str, int] = {}
        for ri in range(min(2, len(tabel.rows))):
            sel = [_bersih(c.text).lower() for c in tabel.rows[ri].cells]
            for idx, teks in enumerate(sel):
                if "no" == teks or teks.startswith("no "):
                    kolom.setdefault("no", idx)
                elif "identifikasi" in teks:
                    kolom.setdefault("indikator", idx)
                elif "akar masalah" in teks or "refleksi akar" in teks:
                    kolom.setdefault("akar", idx)
                elif teks.startswith("benahi"):
                    kolom.setdefault("benahi", idx)
                elif teks.startswith("kegiatan") and "arkas" not in teks:
                    kolom.setdefault("kegiatan", idx)
                elif "penjelasan" in teks:
                    kolom.setdefault("penjelasan", idx)
        if "indikator" not in kolom:
            continue
        if "kegiatan" not in kolom:
            kolom["kegiatan"] = kolom.get("benahi", kolom["indikator"] + 2)
        if "benahi" not in kolom:
            kolom["benahi"] = max(kolom["indikator"] + 1, 0)

        indikator_berjalan = ""
        akar_berjalan = ""
        for baris in tabel.rows[2:]:
            sel = [_bersih(c.text) for c in baris.cells]
            if not any(sel):
                continue

            def ambil(kunci):
                idx = kolom.get(kunci)
                return sel[idx] if idx is not None and idx < len(sel) else ""

            indikator = ambil("indikator")
            akar = ambil("akar")
            if indikator and not re.fullmatch(r"\d+", indikator):
                indikator_berjalan = indikator
            else:
                indikator = indikator_berjalan
            if akar and akar != indikator:
                akar_berjalan = akar
            else:
                akar = akar_berjalan if not akar else akar
            kegiatan = ambil("kegiatan") or ambil("benahi")
            benahi = ambil("benahi")
            penjelasan = ambil("penjelasan")
            if not (indikator or kegiatan or benahi):
                continue
            if not kegiatan and not benahi:
                continue
            program.append(
                {
                    "indikator": indikator,
                    "akar": akar,
                    "benahi": benahi,
                    "kegiatan": kegiatan,
                    "penjelasan": penjelasan,
                }
            )
    return program


def parse_dokumen_acuan(sumber, jenis: str | None = None) -> dict:
    """Ekstrak tahun, identitas, dan daftar program dari dokumen .docx."""
    if isinstance(sumber, (bytes, bytearray)):
        sumber = io.BytesIO(sumber)
    doc = docx.Document(sumber)
    paragraf = [_bersih(p.text) for p in doc.paragraphs if _bersih(p.text)]
    teks_gabung = "\n".join(paragraf)

    tahun_awal = tahun_akhir = None
    m_range = re.search(r"TAHUN\s+(\d{4})\s+s\.?\s*d\.?\s+(\d{4})", teks_gabung, re.I)
    if m_range:
        tahun_awal, tahun_akhir = int(m_range.group(1)), int(m_range.group(2))
    else:
        m_tunggal = re.search(r"(?:TAHUN|RKAS\s+Sekolah\s+.+?Tahun)\s+(\d{4})", teks_gabung, re.I)
        if m_tunggal:
            tahun_awal = tahun_akhir = int(m_tunggal.group(1))
        else:
            m_sd = re.search(r"Tahun\s+(\d{4})\s*(?:s\.?d\.?|-|–)\s*(\d{4})", teks_gabung, re.I)
            if m_sd:
                tahun_awal, tahun_akhir = int(m_sd.group(1)), int(m_sd.group(2))
    if tahun_awal and not tahun_akhir:
        tahun_akhir = tahun_awal

    m_rapor = re.search(r"Rapor Pendidikan Tahun\s+(\d{4})", teks_gabung, re.I)
    tahun_rapor_disebut = int(m_rapor.group(1)) if m_rapor else None

    identitas: dict[str, str] = {}
    for label, pola in (
        ("nama", r"Nama\s*:\s*(.+)"),
        ("npsn", r"NPSN\s*:\s*(.+)"),
        ("alamat", r"Alamat\s*:\s*(.+)"),
        ("visi", r"Visi\s+.+?\s+adalah\s*:\s*[“\"']?(.+?)[”\"']?\s*$"),
    ):
        m = re.search(pola, teks_gabung, re.I | re.M)
        if m:
            identitas[label] = _bersih(m.group(1))[:255]

    judul = ""
    if paragraf:
        kandidat = [p for p in paragraf[:20] if len(p) > 8 and not p.lower().startswith("halaman")]
        # Cari baris "RENCANA ..." di halaman judul
        for p in paragraf[:25]:
            if p.upper().startswith("RENCANA KERJA") or p.upper().startswith("RENCANA KEGIATAN"):
                judul = p[:255]
                break
        if not judul and kandidat:
            judul = kandidat[0][:255]

    program = _cari_tabel_program(doc)
    if not jenis:
        jenis = "RKJM" if (tahun_awal and tahun_akhir and tahun_akhir > tahun_awal) or "JANGKA MENENGAH" in teks_gabung.upper() else "RKT_RKAS"

    # Ekstrak daftar kegiatan unik & indikator unik
    indikator_unik: list[str] = []
    akar_unik: list[str] = []
    for p in program:
        if p["indikator"] and p["indikator"] not in indikator_unik:
            indikator_unik.append(p["indikator"])
        if p["akar"] and p["akar"] not in akar_unik:
            akar_unik.append(p["akar"])

    return {
        "jenis": jenis,
        "judul": judul,
        "tahun_awal": tahun_awal,
        "tahun_akhir": tahun_akhir,
        "tahun_rapor_disebut": tahun_rapor_disebut,
        "identitas": identitas,
        "program": program,
        "indikator_unik": indikator_unik,
        "akar_unik": akar_unik,
        "jumlah_program": len(program),
        "jumlah_indikator": len(indikator_unik),
        "jumlah_tabel": len(doc.tables),
    }
