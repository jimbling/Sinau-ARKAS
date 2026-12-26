"""Engine analisis Rapor Pendidikan & penyusun narasi deterministik (tanpa AI).

Semua angka dan kesimpulan dihitung langsung dari hasil parse Rapor
Pendidikan sehingga dapat direproduksi dan diaudit.
"""
from __future__ import annotations

from collections import OrderedDict
from decimal import Decimal, ROUND_HALF_UP

from ..models import IndikatorRapor, RaporPendidikan, RekomendasiPBD, SatuanPendidikan


def _f(nilai) -> float | None:
    if nilai is None or nilai == "":
        return None
    try:
        return float(nilai)
    except (TypeError, ValueError):
        return None


def fmt_angka(nilai, desimal: int = 2) -> str:
    if nilai is None or nilai == "":
        return "-"
    try:
        f = float(nilai)
    except (TypeError, ValueError):
        return str(nilai)
    teks = f"{f:.{desimal}f}".rstrip("0").rstrip(".")
    return teks.replace(".", ",")


def fmt_persen(nilai) -> str:
    if nilai is None or nilai == "":
        return "-"
    return f"{fmt_angka(nilai, 2)}%"


def indikator_dict(i: IndikatorRapor) -> dict:
    return {
        "kode": i.kode,
        "induk_kode": i.induk_kode,
        "nama": i.nama,
        "level": i.level,
        "capaian": i.capaian,
        "kategori_capaian": i.kategori_capaian,
        "skor_text": i.skor_text,
        "skor": _f(i.skor),
        "satuan": i.satuan,
        "perubahan_text": i.perubahan_text,
        "arah_perubahan": i.arah_perubahan,
        "skor_tahun_lalu": _f(i.skor_tahun_lalu),
        "peringkat_kab": i.peringkat_kab,
        "peringkat_nasional": i.peringkat_nasional,
        "sumber_data": i.sumber_data,
        "deskripsi": i.deskripsi,
        "definisi_capaian": i.definisi_capaian,
    }


def indikator_utama(rapor: RaporPendidikan) -> list[IndikatorRapor]:
    return list(
        rapor.indikator.filter(level="UTAMA").exclude(kode__endswith=".skor").order_by("urutan")
    )


def indikator_skor_rerata(rapor: RaporPendidikan) -> list[IndikatorRapor]:
    return list(rapor.indikator.filter(level="UTAMA", kode__endswith=".skor").order_by("urutan"))


def indikator_sub(rapor: RaporPendidikan) -> list[IndikatorRapor]:
    return list(rapor.indikator.filter(level="SUB").order_by("urutan"))


def daftar_prioritas(rapor: RaporPendidikan) -> list[dict]:
    """Kelompokkan rekomendasi prioritas per indikator prioritas."""
    baris = list(
        RekomendasiPBD.objects.filter(rapor=rapor, jenis="PRIORITAS").order_by("no_urut", "pk")
    )
    grup: "OrderedDict[str, dict]" = OrderedDict()
    for r in baris:
        kunci = r.indikator_kode or r.indikator_nama
        if kunci not in grup:
            grup[kunci] = {
                "indikator_kode": r.indikator_kode,
                "indikator_nama": r.indikator_nama,
                "capaian": r.capaian,
                "skor_text": r.skor_text,
                "no_awal": r.no_urut,
                "akar_masalah": [],
            }
        grup[kunci]["akar_masalah"].append(
            {
                "no_urut": r.no_urut,
                "akar_kode": r.akar_kode,
                "akar_nama": r.akar_nama,
                "akar_level1_kode": r.akar_level1_kode,
                "akar_level1_nama": r.akar_level1_nama,
                "penjelasan_akar": r.penjelasan_akar,
                "inspirasi_kegiatan": r.inspirasi_kegiatan or [],
                "tautan": r.tautan,
                "kategori_arkas": r.kategori_arkas,
                "kegiatan_arkas": r.kegiatan_arkas or [],
            }
        )
    hasil = list(grup.values())
    for idx, g in enumerate(hasil, start=1):
        g["prioritas"] = idx
    return hasil


def indikator_terendah(rapor: RaporPendidikan, batas: int = 8) -> list[IndikatorRapor]:
    return list(
        rapor.indikator.filter(level="SUB", skor__isnull=False)
        .exclude(kategori_capaian="Tidak Tersedia")
        .order_by("skor", "urutan")[:batas]
    )


def indikator_menurun(rapor: RaporPendidikan, batas: int = 8) -> list[IndikatorRapor]:
    return list(
        rapor.indikator.filter(level="SUB", arah_perubahan="TURUN", skor__isnull=False).order_by("urutan")[:batas]
    )


def _cari_indikator(rapor: RaporPendidikan, kode: str) -> IndikatorRapor | None:
    if not kode:
        return None
    return rapor.indikator.filter(kode=kode).order_by("urutan").first()


def _kalimat_indikator(i: IndikatorRapor | None, label: str | None = None) -> str:
    if i is None:
        return "-"
    nama = label or i.nama
    skor = i.skor_text or (fmt_persen(i.skor) if i.satuan == "%" else fmt_angka(i.skor))
    capaian = i.capaian or "-"
    arah = {
        "NAIK": "mengalami kenaikan",
        "TURUN": "mengalami penurunan",
        "TETAP": "tidak berubah",
        "TIDAK_TERSEDIA": "belum tersedia pembanding",
    }.get(i.arah_perubahan, "belum tersedia pembanding")
    detail = f" ({i.perubahan_text})" if i.perubahan_text and i.arah_perubahan in ("NAIK", "TURUN") else ""
    return f"{nama}: {capaian} dengan skor {skor}, {arah}{detail}."


def hitung_target(rapor: RaporPendidikan, tahun_awal: int, tahun_akhir: int) -> list[dict]:
    """Target indikator prioritas per tahun (berbasis baseline & laju perbaikan)."""
    prioritas = daftar_prioritas(rapor)
    jumlah_tahun = max(1, tahun_akhir - tahun_awal + 1)
    hasil: list[dict] = []
    for p in prioritas:
        ind = _cari_indikator(rapor, p["indikator_kode"])
        baseline = _f(ind.skor) if ind else None
        satuan = (ind.satuan if ind else "") or ("%" if p["skor_text"].strip().endswith("%") else "poin")
        if baseline is None and p.get("skor_text"):
            teks = p["skor_text"].replace("%", "").replace(",", ".").strip()
            try:
                baseline = float(teks)
            except ValueError:
                baseline = None
        targets = []
        if baseline is not None:
            langkah = 5.0 if satuan == "%" else (5.0 if baseline < 55 else 4.0)
            batas = 95.0 if satuan == "%" else 90.0
            nilai = baseline
            for _ in range(jumlah_tahun):
                nilai = min(batas, nilai + langkah)
                targets.append(round(nilai, 2))
        else:
            targets = [None] * jumlah_tahun
        hasil.append(
            {
                "prioritas": p["prioritas"],
                "indikator_kode": p["indikator_kode"],
                "indikator_nama": p["indikator_nama"],
                "baseline_text": ind.skor_text if ind and ind.skor_text else p.get("skor_text", "-"),
                "baseline": baseline,
                "satuan": satuan,
                "targets": targets,
                "tahun_labels": list(range(tahun_awal, tahun_akhir + 1)),
            }
        )
    return hasil


def susun_narasi(satuan: SatuanPendidikan, rapor: RaporPendidikan, tahun_target: int | None = None) -> dict:
    """Susun seluruh narasi dokumen dari data rapor (deterministik)."""
    utama = {i.kode: i for i in indikator_utama(rapor)}
    rerata = {i.kode.replace(".skor", ""): i for i in indikator_skor_rerata(rapor)}
    sub = {i.kode: i for i in indikator_sub(rapor) if i.kode}
    prioritas = daftar_prioritas(rapor)
    terendah = indikator_terendah(rapor, 6)
    menurun = indikator_menurun(rapor, 6)

    lit = utama.get("A.1")
    num = utama.get("A.2")
    kar = utama.get("A.3")
    lit_skor = rerata.get("A.1")
    num_skor = rerata.get("A.2")
    d1 = utama.get("D.1") or rerata.get("D.1")
    d2 = utama.get("D.2") or rerata.get("D.2")
    d4 = utama.get("D.4") or rerata.get("D.4")
    d8 = utama.get("D.8") or rerata.get("D.8")
    e1 = utama.get("E.1")
    e5 = utama.get("E.5")
    e7 = utama.get("E.7")
    tahun_rapor = rapor.tahun
    tahun_target = tahun_target or (tahun_rapor + 1)

    # ---- Latar belakang
    latar = (
        f"Rencana Kegiatan dan Anggaran Sekolah (RKAS) dan Rencana Kerja Tahunan (RKT) "
        f"{satuan.nama} tahun {tahun_target} disusun berdasarkan Perencanaan Berbasis Data (PBD) "
        f"menggunakan Rapor Pendidikan tahun {tahun_rapor}. Rapor Pendidikan memberikan gambaran "
        f"kondisi layanan pendidikan yang mencakup capaian hasil belajar murid, kualitas pembelajaran, "
        f"serta iklim satuan pendidikan, sehingga perencanaan diarahkan pada perbaikan yang terukur dan "
        f"berbasis bukti."
    )
    if lit or num:
        latar += (
            f" Pada Rapor Pendidikan {tahun_rapor}, kemampuan literasi berada pada kategori "
            f"{lit.kategori_capaian if lit else '-'} ({lit.capaian if lit else '-'}) dan kemampuan numerasi "
            f"berada pada kategori {num.kategori_capaian if num else '-'} ({num.capaian if num else '-'})."
        )
    latar += (
        " Penyusunan rencana dilakukan melalui tahapan identifikasi, refleksi, benahi, serta "
        "monitoring dan evaluasi bersama kepala sekolah, pendidik, tenaga kependidikan, komite sekolah, "
        "dan pemangku kepentingan. Kegiatan prioritas tidak selalu bersumber dari dana BOS; setiap "
        "kegiatan diberi penanda sumber pembiayaan agar dapat disesuaikan dengan sumber dana yang tersedia."
    )

    # ---- Karakteristik murid
    murid = []
    if lit:
        bagian = [
            f"Kemampuan literasi murid berada pada kategori {lit.kategori_capaian} dengan skor "
            f"{lit.skor_text or fmt_persen(lit.skor)} ({lit.capaian})."
        ]
        if lit.perubahan_text and lit.arah_perubahan in ("NAIK", "TURUN"):
            bagian.append(f"Capaian ini {lit.perubahan_text.lower()} dibandingkan tahun sebelumnya.")
        if lit_skor:
            bagian.append(
                f"Rerata skor literasi tercatat {fmt_angka(lit_skor.skor)}"
                + (f" dan {lit_skor.perubahan_text.lower()}" if lit_skor.perubahan_text else "")
                + "."
            )
        murid.append(" ".join(bagian))
    if num:
        bagian = [
            f"Kemampuan numerasi murid berada pada kategori {num.kategori_capaian} dengan skor "
            f"{num.skor_text or fmt_persen(num.skor)} ({num.capaian})."
        ]
        if num.perubahan_text and num.arah_perubahan in ("NAIK", "TURUN"):
            bagian.append(f"Capaian numerasi {num.perubahan_text.lower()} dibandingkan tahun sebelumnya.")
        if num_skor:
            bagian.append(f"Rerata skor numerasi tercatat {fmt_angka(num_skor.skor)}.")
        murid.append(" ".join(bagian))
    if kar:
        murid.append(
            f"Pada dimensi karakter, capaian keseluruhan berada pada kategori {kar.kategori_capaian} "
            f"dengan skor {kar.skor_text or fmt_angka(kar.skor)}. Dimensi karakter yang perlu menjadi "
            f"perhatian adalah: "
            + ", ".join(
                f"{i.nama} ({i.capaian}, {i.skor_text or fmt_angka(i.skor)})"
                for i in sorted(
                    [x for x in sub.values() if x.kode.startswith("A.3.") and x.skor is not None],
                    key=lambda x: x.skor or 0,
                )[:3]
            )
            + "."
        )
    if terendah:
        murid.append(
            "Subindikator dengan capaian terendah yang menjadi fokus perbaikan: "
            + "; ".join(f"{i.nama} ({i.skor_text or fmt_angka(i.skor)})" for i in terendah)
            + "."
        )
    if menurun:
        murid.append(
            "Subindikator yang menunjukkan penurunan perlu diprioritaskan, antara lain: "
            + "; ".join(f"{i.nama} ({i.perubahan_text})" for i in menurun)
            + "."
        )

    # ---- Karakteristik PTK
    ptk = []
    if d2:
        ptk.append(_kalimat_indikator(d2))
    if d1:
        ptk.append(_kalimat_indikator(d1))
    pengembangan = []
    for kode in ("D.2.1", "D.2.2", "D.2.3", "D.3.1", "D.3.2", "D.3.3", "C.3", "C.4"):
        i = sub.get(kode)
        if i and i.skor is not None:
            pengembangan.append(f"{i.nama} ({i.capaian}, {i.skor_text or fmt_angka(i.skor)}; {i.perubahan_text or 'tidak ada pembanding'})")
    if pengembangan:
        ptk.append(
            "Gambaran kompetensi dan dukungan pengembangan pendidik: " + "; ".join(pengembangan) + "."
        )
    ptk.append(
        "Pengembangan profesional pendidik dan tenaga kependidikan diarahkan pada peningkatan kompetensi "
        "pedagogis, refleksi praktik mengajar, serta penerapan praktik inovatif yang berdampak pada murid."
    )

    # ---- Kualitas pembelajaran
    kualitas = []
    if d1:
        kualitas.append(_kalimat_indikator(d1))
    for kode in ("D.1.1", "D.1.2", "D.1.3", "D.1.6", "D.2.2", "D.2.3"):
        i = sub.get(kode)
        if i and i.skor is not None:
            kualitas.append(
                f"{i.nama}: {i.capaian} ({i.skor_text or fmt_angka(i.skor)}; {i.perubahan_text or 'tidak ada pembanding'})."
            )
    if kualitas:
        kualitas.append(
            "Kualitas pembelajaran perlu terus diperkuat melalui metode yang interaktif, asesmen yang "
            "berorientasi perbaikan, serta pembiasaan refleksi bersama pendidik."
        )

    # ---- Iklim keamanan & kebinekaan
    iklim = []
    if d4:
        iklim.append(_kalimat_indikator(d4))
    if d8:
        iklim.append(_kalimat_indikator(d8))
    for kode in ("D.4.1", "D.4.4", "D.8.1", "D.8.3", "D.10.1", "D.10.3", "E.5.1", "E.5.3", "E.5.4"):
        i = sub.get(kode)
        if i and i.skor is not None:
            iklim.append(f"{i.nama}: {i.capaian} ({i.skor_text or fmt_angka(i.skor)}; {i.perubahan_text or 'tidak ada pembanding'}).")
    if iklim:
        iklim.append(
            "Upaya pencegahan perundungan, kekerasan, serta penguatan sikap inklusif dan toleran perlu "
            "menjadi program berkelanjutan yang melibatkan seluruh warga sekolah."
        )

    # ---- Sosial ekonomi budaya
    sosbud = []
    if e1:
        sosbud.append(_kalimat_indikator(e1))
    if e5:
        sosbud.append(_kalimat_indikator(e5))
    for kode in ("E.1.1", "E.1.2", "E.2.1", "E.2.2", "E.3.1", "E.3.2", "E.5.5", "E.5.6"):
        i = sub.get(kode)
        if i and i.skor is not None:
            sosbud.append(f"{i.nama}: {i.capaian} ({i.skor_text or fmt_angka(i.skor)}; {i.perubahan_text or 'tidak ada pembanding'}).")
    if sosbud:
        sosbud.append(
            "Partisipasi warga sekolah, keterlibatan orang tua, serta pemanfaatan sumber daya dan TIK "
            "menjadi modal sosial untuk mendukung peningkatan mutu layanan pendidikan."
        )

    # ---- Sarpras
    sarpras = []
    if e7:
        sarpras.append(_kalimat_indikator(e7))
    for kode in ("E.6", "E.6.1", "E.6.2", "E.7.1", "E.7.2", "E.7.4", "E.7.5", "E.7.6", "E.8"):
        i = sub.get(kode)
        if i and i.skor is not None:
            sarpras.append(f"{i.nama}: {i.capaian} ({i.skor_text or fmt_angka(i.skor)}; {i.perubahan_text or 'tidak ada pembanding'}).")
    if satuan.catatan_sarpras:
        sarpras.append(satuan.catatan_sarpras)
    else:
        sarpras.append(
            "Ketersediaan dan kelayakan sarana-prasarana, buku, serta fasilitas pendukung pembelajaran "
            "perlu dipelihara dan ditingkatkan secara bertahap sesuai prioritas."
        )

    # ---- Potensi daerah
    potensi = satuan.potensi_daerah or (
        "Potensi dan kekhasan daerah setempat dapat dimanfaatkan sebagai konteks pembelajaran yang nyata, "
        "termasuk kearifan lokal, budaya, lingkungan, dan kemitraan dengan masyarakat."
    )

    # ---- Keterlibatan orang tua
    ortu = []
    i_ortu = sub.get("E.1.1")
    if i_ortu:
        ortu.append(_kalimat_indikator(i_ortu))
    ortu.append(
        "Keterlibatan orang tua/wali dan masyarakat perlu diperkuat melalui komunikasi rutin, kegiatan "
        "parenting, serta pelibatan dalam pembelajaran dan program pencegahan kekerasan."
    )

    # ---- Rekomendasi prioritas
    rekom = []
    for p in prioritas:
        rekom.append(
            f"{p['prioritas']}. {p['indikator_nama']} ({p['capaian'] or '-'}; {p['skor_text'] or '-'}) — akar masalah: "
            + "; ".join(a["akar_nama"] or a["akar_kode"] for a in p["akar_masalah"])
        )

    # ---- Ringkasan target
    targets = hitung_target(rapor, tahun_target, tahun_target + 3)
    target_ringkas = []
    for t in targets:
        label = {"%": "%", "poin": "poin"}.get(t["satuan"], t["satuan"])
        target_ringkas.append(
            f"{t['indikator_nama']}: baseline {t['baseline_text']} → target "
            + ", ".join(f"{fmt_angka(x)} {label}".strip() for x in t["targets"] if x is not None)
        )

    return {
        "latar_belakang": latar,
        "karakteristik_murid": "\n\n".join(murid),
        "karakteristik_ptk": "\n\n".join(ptk),
        "kualitas_pembelajaran": "\n\n".join(kualitas),
        "iklim_keamanan_kebinekaan": "\n\n".join(iklim),
        "sosial_ekonomi_budaya": "\n\n".join(sosbud),
        "sarana_prasarana": "\n\n".join(sarpras),
        "potensi_daerah": potensi,
        "keterlibatan_orang_tua": "\n\n".join(ortu),
        "rekomendasi_prioritas": rekom,
        "target_ringkas": target_ringkas,
    }


def susun_ringkasan_rapor(rapor: RaporPendidikan) -> dict:
    """Data ringkas yang disimpan di RaporPendidikan.ringkasan."""
    utama = [
        {
            "kode": i.kode,
            "nama": i.nama,
            "capaian": i.capaian,
            "kategori_capaian": i.kategori_capaian,
            "skor_text": i.skor_text,
            "skor": _f(i.skor),
            "satuan": i.satuan,
            "arah_perubahan": i.arah_perubahan,
            "perubahan_text": i.perubahan_text,
        }
        for i in indikator_utama(rapor)
    ]
    prioritas = daftar_prioritas(rapor)
    return {
        "indikator_utama": utama,
        "jumlah_indikator": rapor.indikator.count(),
        "jumlah_prioritas": sum(len(p["akar_masalah"]) for p in prioritas),
        "jumlah_indikator_prioritas": len(prioritas),
        "indikator_prioritas": [
            {
                "kode": p["indikator_kode"],
                "nama": p["indikator_nama"],
                "capaian": p["capaian"],
                "skor_text": p["skor_text"],
                "akar": [a["akar_nama"] for a in p["akar_masalah"]],
            }
            for p in prioritas
        ],
        "terendah": [
            {"kode": i.kode, "nama": i.nama, "skor_text": i.skor_text, "capaian": i.capaian}
            for i in indikator_terendah(rapor, 8)
        ],
        "menurun": [
            {"kode": i.kode, "nama": i.nama, "perubahan_text": i.perubahan_text}
            for i in indikator_menurun(rapor, 8)
        ],
    }
