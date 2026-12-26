"""Parser berkas Excel Rapor Pendidikan (format unduhan platform Rapor Pendidikan).

Format yang dikenali:
  - "2. LAPORAN RAPOR": daftar indikator utama, subindikator, proporsi, skor, tren, peringkat.
  - "2.1 REKOM. KESELURUHAN" dan "2.2 REKOM. PRIORITAS": rekomendasi PBD per indikator & akar masalah.
  - "3. LEMBAR KERJA RKJP" / "4. LEMBAR KERJA ARKAS": metadata opsional (nama satuan, NPSN).
Parser dibuat toleran terhadap variasi urutan kolom/baris dengan mencari baris header.
"""
from __future__ import annotations

import io
import re
from decimal import Decimal, InvalidOperation

import openpyxl

KODE_RE = re.compile(r"^\s*([A-Z](?:\.\d+)+(?:\.skor)?)\s*(.*)$", re.S)


def _teks(nilai) -> str:
    if nilai is None:
        return ""
    return str(nilai).replace("\xa0", " ").strip()


def _rapikan_sel(nilai) -> str:
    return re.sub(r"[ \t]+", " ", _teks(nilai)).strip()


def _angka(nilai) -> Decimal | None:
    teks = _teks(nilai)
    if not teks:
        return None
    if "tidak tersedia" in teks.lower() or "belum tersedia" in teks.lower():
        return None
    # Format Indonesia: titik ribuan, koma desimal. "1.366" -> 1366 untuk angka ribuan utuh.
    cocok = re.search(r"-?\d+(?:[.,]\d+)?", teks)
    if not cocok:
        return None
    mentah = cocok.group(0)
    if "," in mentah:
        mentah = mentah.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(?:\.\d{3})+", mentah):
        mentah = mentah.replace(".", "")
    try:
        return Decimal(mentah).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def _pisah_kode(teks: str) -> tuple[str, str]:
    teks = _rapikan_sel(teks)
    m = KODE_RE.match(teks)
    if m:
        return m.group(1).strip(), re.sub(r"\s+", " ", m.group(2)).strip()
    return "", teks


def _kategori_capaian(capaian: str) -> str:
    teks = _rapikan_sel(capaian).lower()
    if not teks or "tidak tersedia" in teks or "belum tersedia" in teks:
        return "Tidak Tersedia"
    for kata, label in (("baik", "Baik"), ("sedang", "Sedang"), ("kurang", "Kurang")):
        if teks.startswith(kata):
            return label
    return _rapikan_sel(capaian)[:40]


def _arah_perubahan(perubahan: str) -> tuple[str, str]:
    teks = _rapikan_sel(perubahan)
    rendah = teks.lower()
    if not teks or "tidak tersedia" in rendah or "belum tersedia" in rendah:
        return "TIDAK_TERSEDIA", ""
    if "tidak berubah" in rendah or "tetap" in rendah:
        return "TETAP", ""
    if rendah.startswith("naik"):
        return "NAIK", teks[4:].strip()
    if rendah.startswith("turun"):
        return "TURUN", teks[5:].strip()
    return "TIDAK_TERSEDIA", teks


def _cari_header(ws, kata_kunci: list[str], maks_baris: int = 30) -> tuple[int, dict[str, int]]:
    for r in range(1, min(ws.max_row, maks_baris) + 1):
        nilai = [_teks(c.value).lower() for c in ws[r]]
        kolom: dict[str, int] = {}
        for idx, val in enumerate(nilai):
            if not val:
                continue
            if val in ("no", "no.", "no\n"):
                kolom.setdefault("no", idx)
            elif "identifikasi" in val:
                kolom.setdefault("identifikasi", idx)
            elif "capaian" in val and "definisi" not in val:
                kolom.setdefault("capaian", idx)
            elif val.startswith("skor rapor") or val == "skor":
                kolom.setdefault("skor", idx)
            elif "skor rapor" in val:
                kolom.setdefault("skor_lalu", idx)
            elif "definisi capaian" in val:
                kolom["definisi"] = idx
            elif "perubahan" in val:
                kolom["perubahan"] = idx
            elif "peringkat" in val and ("kab" in val or "kota" in val):
                kolom["peringkat_kab"] = idx
            elif "peringkat" in val and "nasional" in val:
                kolom["peringkat_nasional"] = idx
            elif "sumber data" in val:
                kolom["sumber"] = idx
            elif "indikator" in val:
                kolom.setdefault("indikator", idx)
            elif "level 1" in val:
                kolom["akar1"] = idx
            elif "level 2" in val:
                kolom["akar2"] = idx
            elif "tautan" in val:
                kolom["tautan"] = idx
            elif "kegiatan ark" in val:
                kolom["kegiatan_arkas"] = idx
            elif "inspirasi" in val:
                kolom["inspirasi"] = idx
            elif "kegiatan benahi" in val:
                kolom["kegiatan_benahi"] = idx
            elif "akar masalah" in val:
                kolom.setdefault("akar_masalah", idx)
        if "no" in kolom and "capaian" in kolom and ("indikator" in kolom or "identifikasi" in kolom):
            # Rekomendasi punya dua baris header: kolom Akar Masalah lalu Level 1/Level 2.
            if "identifikasi" in kolom and r < ws.max_row:
                baris_l2 = [_teks(c.value).lower() for c in ws[r + 1]]
                for idx, val in enumerate(baris_l2):
                    if "level 1" in val:
                        kolom["akar1"] = idx
                    elif "level 2" in val:
                        kolom["akar2"] = idx
                if "akar1" not in kolom and "akar_masalah" in kolom:
                    kolom["akar1"] = kolom["akar_masalah"]
                if "akar2" not in kolom and "akar1" in kolom:
                    kolom["akar2"] = kolom["akar1"]
            return r, kolom
    return 0, {}


def _parse_laporan(wb) -> tuple[list[dict], dict]:
    nama_sheet = next((n for n in wb.sheetnames if "laporan rapor" in n.lower() and "rekom" not in n.lower()), None)
    if not nama_sheet:
        # fallback: cari sheet dengan header indikator & skor rapor
        for n in wb.sheetnames:
            ws = wb[n]
            r, k = _cari_header(ws, ["indikator", "capaian"])
            if r and "skor" in k:
                nama_sheet = n
                break
    if not nama_sheet:
        return [], {"judul": "", "tahun": None, "catatan": "Sheet laporan rapor tidak ditemukan"}

    ws = wb[nama_sheet]
    judul = _rapikan_sel(ws.cell(row=1, column=1).value)
    m_tahun = re.search(r"TAHUN\s+(\d{4})", judul, re.I)
    tahun = int(m_tahun.group(1)) if m_tahun else None
    m_sekolah = re.search(r"PENDIDIKAN\s+(.+?)\s+TAHUN\s+\d{4}", judul, re.I)
    nama_sekolah = _rapikan_sel(m_sekolah.group(1)) if m_sekolah else ""

    header_row, kol = _cari_header(ws, ["indikator", "capaian"])
    if not header_row or "indikator" not in kol or "capaian" not in kol:
        return [], {"judul": judul, "tahun": tahun, "catatan": "Baris header laporan rapor tidak dikenali"}

    indikator: list[dict] = []
    induk_terakhir = ""
    urutan = 0
    for r in range(header_row + 1, ws.max_row + 1):
        baris = [c.value for c in ws[r]]
        if not any(_teks(v) for v in baris):
            continue

        def ambil(key):
            idx = kol.get(key)
            return baris[idx] if idx is not None and idx < len(baris) else None

        sel_indikator = _teks(ambil("indikator"))
        sel_no = _teks(ambil("no"))
        if not sel_indikator and not sel_no:
            continue
        if sel_indikator.lower().startswith("no") and sel_no.lower() == "no":
            continue

        kode, nama_dari_no = _pisah_kode(sel_indikator)
        # Kolom No kadang berisi kode indikator (pada file unduhan), kadang hanya nomor urut.
        kode_dari_no, nama_dari_kolom_no = ("", "")
        if sel_no:
            if re.match(r"^[A-Z](?:\.\d+)+", sel_no):
                kode_dari_no, nama_dari_kolom_no = _pisah_kode(sel_no)
        if not kode and kode_dari_no:
            kode = kode_dari_no

        baris_indikator = sel_indikator
        if "\n" in baris_indikator:
            bagian = [b.strip() for b in baris_indikator.splitlines() if b.strip()]
            nama = bagian[0]
            deskripsi = " ".join(bagian[1:])
        else:
            nama = baris_indikator
            deskripsi = ""
        if kode and nama == kode:
            nama = nama_dari_kolom_no or nama

        capaian = _rapikan_sel(ambil("capaian"))
        skor_text = _rapikan_sel(ambil("skor"))
        if not capaian and not skor_text:
            continue

        if kode:
            if kode.endswith(".skor"):
                induk = kode[: -len(".skor")]
                level = "UTAMA"
            elif kode.count(".") == 1:
                induk = ""
                induk_terakhir = kode
                level = "UTAMA"
            else:
                induk = kode.rsplit(".", 1)[0]
                level = "SUB"
        else:
            kode = ""
            induk = induk_terakhir
            level = "PROPORSI"

        skor = _angka(ambil("skor"))
        if skor is None:
            # baris utama dengan capaian "Baik (87,5% ...)" -> ambil persen dari capaian
            m_pct = re.search(r"(\d+(?:[.,]\d+)?)\s*%", capaian)
            if m_pct:
                skor = _angka(m_pct.group(0))
        satuan = "%" if ("%" in skor_text or "%" in capaian) else ("poin" if skor is not None else "")
        arah, delta = _arah_perubahan(_rapikan_sel(ambil("perubahan")))
        skor_lalu_text = _rapikan_sel(ambil("skor_lalu"))
        urutan += 1
        indikator.append(
            {
                "urutan": urutan,
                "kode": kode,
                "induk_kode": induk if level != "UTAMA" or kode.endswith(".skor") else "",
                "nama": nama[:255],
                "deskripsi": deskripsi,
                "level": level,
                "capaian": capaian[:255],
                "kategori_capaian": _kategori_capaian(capaian),
                "skor_text": skor_text[:128],
                "skor": skor,
                "satuan": satuan,
                "definisi_capaian": _teks(ambil("definisi")),
                "perubahan_text": (_rapikan_sel(ambil("perubahan")) or "")[:128],
                "arah_perubahan": arah,
                "skor_tahun_lalu_text": skor_lalu_text[:64],
                "skor_tahun_lalu": _angka(skor_lalu_text),
                "peringkat_kab": _rapikan_sel(ambil("peringkat_kab"))[:128],
                "peringkat_nasional": _rapikan_sel(ambil("peringkat_nasional"))[:128],
                "sumber_data": _rapikan_sel(ambil("sumber"))[:128],
            }
        )

    meta = {"judul": judul, "tahun": tahun, "nama_sekolah": nama_sekolah, "jumlah_indikator": len(indikator)}
    return indikator, meta


def _parse_daftar_inspirasi(teks: str) -> list[str]:
    teks = _teks(teks)
    if not teks:
        return []
    teks = teks.replace("\r", "\n")
    bagian = re.split(r"\n\s*(?=\d+\.\s)", "\n" + teks)
    hasil: list[str] = []
    for b in bagian:
        b = re.sub(r"^\s*\d+\.\s*", "", b).strip()
        b = re.sub(r"[ \t]+", " ", b)
        if b:
            hasil.append(b)
    if not hasil:
        hasil = [re.sub(r"\s+", " ", baris).strip() for baris in teks.splitlines() if baris.strip()]
    return hasil


def _parse_kegiatan_arkas(teks: str) -> tuple[str, list[str]]:
    teks = _teks(teks).replace("\r", "\n")
    if not teks:
        return "", []
    baris = [re.sub(r"\s+", " ", b).strip() for b in teks.splitlines() if b.strip()]
    kategori = ""
    kegiatan: list[str] = []
    for b in baris:
        if b.startswith("-") or b.startswith("•"):
            nama = b.lstrip("-• ").strip()
            if nama:
                kegiatan.append(nama)
        elif not kategori:
            kategori = b
        elif len(b) > 3 and not b.startswith("(") and not b.endswith(":"):
            # baris tanpa bullet (kadang pemisah arti) -> abaikan bila terlalu pendek
            if len(b) > 15 and not kategori.lower().startswith("kegiatan"):
                kegiatan.append(b)
    return kategori[:120], kegiatan


def _parse_rekomendasi(wb) -> list[dict]:
    hasil: list[dict] = []
    for nama_sheet in wb.sheetnames:
        rendah = nama_sheet.lower()
        if "rekom" not in rendah:
            continue
        jenis = "PRIORITAS" if "prioritas" in rendah and "keseluruhan" not in rendah else "KESELURUHAN"
        ws = wb[nama_sheet]
        header_row, kol = _cari_header(ws, ["identifikasi", "capaian"])
        if not header_row:
            continue
        for r in range(header_row + 1, ws.max_row + 1):
            baris = [c.value for c in ws[r]]
            if not any(_teks(v) for v in baris):
                continue

            def ambil(key):
                idx = kol.get(key)
                return baris[idx] if idx is not None and idx < len(baris) else None

            ident = _teks(ambil("identifikasi"))
            no_text = _teks(ambil("no"))
            if not ident:
                continue
            # header baris level 1/2 atau baris keterangan
            if ident.lower() == "identifikasi" or "level 1" in _teks(ambil("akar1")).lower():
                continue
            m_no = re.search(r"\d+", no_text)
            no_urut = int(m_no.group(0)) if m_no else 0
            kode_ind, nama_ind = _pisah_kode(ident)
            kode_a1, nama_a1 = _pisah_kode(_teks(ambil("akar1")))
            kode_a2, nama_a2 = _pisah_kode(_teks(ambil("akar2")))
            if not kode_a2 and "akar2" in kol:
                # kadang kolom akar masalah tergabung
                kode_a2, nama_a2 = _pisah_kode(_teks(ambil("akar2")) or _teks(ambil("akar1")))
            inspirasi_raw = _teks(ambil("inspirasi")) if "inspirasi" in kol else ""
            inspirasi = _parse_daftar_inspirasi(inspirasi_raw)
            kategori, kegiatan_arkas = _parse_kegiatan_arkas(_teks(ambil("kegiatan_arkas")))
            hasil.append(
                {
                    "jenis": jenis,
                    "no_urut": no_urut,
                    "indikator_kode": kode_ind,
                    "indikator_nama": (nama_ind or ident)[:255],
                    "capaian": _rapikan_sel(ambil("capaian"))[:255],
                    "skor_text": _rapikan_sel(ambil("skor"))[:64],
                    "akar_level1_kode": kode_a1,
                    "akar_level1_nama": (nama_a1 or _teks(ambil("akar1")))[:255],
                    "akar_kode": kode_a2,
                    "akar_nama": (nama_a2 or _teks(ambil("akar2")))[:255],
                    "penjelasan_akar": _teks(ambil("kegiatan_benahi")) if "kegiatan_benahi" in kol else "",
                    "inspirasi_kegiatan": inspirasi,
                    "tautan": _teks(ambil("tautan"))[:500],
                    "kategori_arkas": kategori,
                    "kegiatan_arkas": kegiatan_arkas,
                    "kegiatan_arkas_raw": _teks(ambil("kegiatan_arkas")),
                }
            )
    return hasil


def parse_rapor_xlsx(sumber) -> dict:
    """Parse berkas Rapor Pendidikan (.xlsx).

    ``sumber`` boleh berupa path, bytes, atau file-like object.
    Mengembalikan dict:
      {"judul", "tahun", "nama_sekolah", "indikator": [...], "rekomendasi": [...], "meta": {...}}
    """
    if isinstance(sumber, (bytes, bytearray)):
        sumber = io.BytesIO(sumber)
    wb = openpyxl.load_workbook(sumber, data_only=True)
    try:
        indikator, meta = _parse_laporan(wb)
        rekomendasi = _parse_rekomendasi(wb)
        prioritas = [r for r in rekomendasi if r["jenis"] == "PRIORITAS"]
        keseluruhan = [r for r in rekomendasi if r["jenis"] == "KESELURUHAN"]

        nama_satuan = ""
        npsn = ""
        for nama_sheet in wb.sheetnames:
            rendah = nama_sheet.lower()
            if "rkjp" in rendah or "arkas" in rendah:
                ws = wb[nama_sheet]
                for r in range(1, min(ws.max_row, 20) + 1):
                    label = _teks(ws.cell(row=r, column=1).value).lower()
                    nilai = _teks(ws.cell(row=r, column=2).value)
                    if label.startswith("nama satuan") and nilai:
                        nama_satuan = nilai
                    if label.startswith("npsn") and nilai:
                        npsn = nilai
        meta.update(
            {
                "nama_satuan": nama_satuan or meta.get("nama_sekolah", ""),
                "npsn": npsn,
                "jumlah_prioritas": len({(r["indikator_kode"], r["akar_kode"]) for r in prioritas}),
                "jumlah_indikator_prioritas": len({r["indikator_kode"] for r in prioritas if r["indikator_kode"]}),
                "jumlah_keseluruhan": len(keseluruhan),
                "jumlah_program_arkas": sum(len(r["kegiatan_arkas"]) for r in prioritas),
            }
        )
        return {
            "judul": meta.get("judul", ""),
            "tahun": meta.get("tahun"),
            "nama_sekolah": meta.get("nama_sekolah", ""),
            "nama_satuan": meta.get("nama_satuan", ""),
            "npsn": npsn,
            "indikator": indikator,
            "rekomendasi": rekomendasi,
            "meta": meta,
        }
    finally:
        wb.close()
