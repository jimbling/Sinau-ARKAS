"""Tes modul perencanaan (parser Rapor, generator, relevansi, RBAC, AI opsional)."""
from __future__ import annotations

import io
import tempfile
import zipfile
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from django.conf import settings as django_settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from perencanaan import penyimpanan
from perencanaan.forms import SatuanPendidikanForm
from perencanaan.models import (
    DokumenAcuan,
    DokumenPerencanaan,
    EvaluasiDokumen,
    FileDokumen,
    IndikatorRapor,
    ItemAnggaran,
    ItemProgram,
    KonfigurasiAI,
    RaporPendidikan,
    RekomendasiPBD,
    SatuanPendidikan,
)
from perencanaan.parsers.dokumen_parser import parse_dokumen_acuan
from perencanaan.parsers.rapor_parser import parse_rapor_xlsx
from perencanaan.services import ai as ai_service
from perencanaan.services.analisis import daftar_prioritas, hitung_target, susun_narasi
from perencanaan.services.evaluasi import nilai_dokumen
from perencanaan.services.generator import generate_dokumen, regenerasi_dokumen
from perencanaan.services.rapor_io import impor_rapor
from perencanaan.services.relevansi import analisis_relevansi
from perencanaan.services.tren import bandingkan_rapor, tren_per_satuan

BASE_DIR = Path(django_settings.BASE_DIR)
ACUAN = BASE_DIR / "acuan"
RAPOR_XLSX = ACUAN / "rapor_pendidikan_2026.xlsx"
RKT_2026 = ACUAN / "RKT_RKAS 2026.docx"
RKJM_2026 = ACUAN / "RKJM 2026-2029.docx"


def _data_satuan_test(npsn: str = "99999999") -> dict:
    form = SatuanPendidikanForm()
    data = {}
    for nm, field in form.fields.items():
        if nm.endswith("_teks"):
            data[nm] = "{}" if "tambahan" in nm else "[]"
            continue
        if getattr(field.widget, "input_type", "") == "checkbox":
            data[nm] = "on" if nm == "aktif" else ""
            continue
        if nm in ("tanggal_lahir_kepala", "tanggal_ttd"):
            continue
        nilai = field.initial
        if nilai is None:
            nilai = 0 if nm.startswith(("jumlah_", "dana_", "tahun_")) else ""
        if nm == "npsn":
            nilai = npsn
        if nm == "nama":
            nilai = "SD UJI COBA PBD"
        data[nm] = str(nilai)
    data["visi"] = "Terwujudnya murid berkarakter"
    data["misi"] = "Menyelenggarakan pembelajaran bermutu"
    data["dana_bos"] = "60000000"
    return data


class PerencanaanTestBase(TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._override = override_settings(DATA_DIR=Path(self._tmp.name))
        self._override.enable()
        self.satuan = SatuanPendidikan.objects.create(
            npsn="99999999",
            nama="SD UJI COBA PBD",
            jenjang="SD",
            kabupaten="Kab. Uji",
            provinsi="Prov. Uji",
            nama_kepala="Kepala Uji",
            nama_komite="Komite Uji",
            tempat_ttd="Kab. Uji",
            jumlah_siswa=50,
            jumlah_rombel=6,
            jumlah_guru_asn=4,
            jumlah_guru_nonasn=2,
            jumlah_tendik_asn=1,
            jumlah_tendik_nonasn=1,
            dana_bos=60000000,
            visi="Terwujudnya murid berkarakter",
            misi="Menyelenggarakan pembelajaran bermutu",
        )

    def tearDown(self):
        self._override.disable()
        self._tmp.cleanup()

    def _impor_rapor(self) -> RaporPendidikan:
        if not RAPOR_XLSX.is_file():
            self.skipTest("Berkas acuan rapor_pendidikan_2026.xlsx tidak tersedia.")
        konten = RAPOR_XLSX.read_bytes()
        return impor_rapor(self.satuan, konten, RAPOR_XLSX.name, tahun=2026)


class ParserRaporTests(PerencanaanTestBase):
    def test_parser_dan_impor_rapor_2026(self):
        if not RAPOR_XLSX.is_file():
            self.skipTest("Berkas acuan rapor tidak tersedia.")
        hasil = parse_rapor_xlsx(RAPOR_XLSX.read_bytes())
        self.assertEqual(hasil["tahun"], 2026)
        self.assertEqual(len(hasil["indikator"]), 119)
        prioritas = [r for r in hasil["rekomendasi"] if r["jenis"] == "PRIORITAS"]
        self.assertEqual(len(prioritas), 12)
        self.assertEqual(len({r["indikator_kode"] for r in prioritas}), 6)
        self.assertEqual(len(hasil["rekomendasi"]), 132)

        rapor = self._impor_rapor()
        self.assertEqual(rapor.indikator.count(), 119)
        self.assertEqual(rapor.rekomendasi.filter(jenis="PRIORITAS").count(), 12)
        self.assertEqual(rapor.ringkasan.get("jumlah_prioritas"), 12)
        self.assertEqual(rapor.ringkasan.get("jumlah_indikator_prioritas"), 6)
        self.assertTrue(rapor.path_file)
        self.assertTrue(penyimpanan.resolve(rapor.path_file).is_file())

        prio = daftar_prioritas(rapor)
        self.assertEqual(len(prio), 6)
        self.assertTrue(all(len(p["akar_masalah"]) == 2 for p in prio))
        self.assertEqual(prio[0]["prioritas"], 1)

        targets = hitung_target(rapor, 2027, 2030)
        self.assertEqual(len(targets), 6)
        self.assertEqual(len(targets[0]["targets"]), 4)
        self.assertTrue(all(t >= targets[0]["baseline"] for t in targets[0]["targets"]))

        narasi = susun_narasi(self.satuan, rapor, tahun_target=2027)
        self.assertIn("Rapor Pendidikan tahun 2026", narasi["latar_belakang"])
        self.assertIn("tidak selalu bersumber dari dana BOS", narasi["latar_belakang"])
        self.assertTrue(narasi["karakteristik_murid"])
        self.assertTrue(narasi["rekomendasi_prioritas"])


class GeneratorTests(PerencanaanTestBase):
    def test_generate_rkt_versi_berkas_evaluasi_dan_edit_manual(self):
        rapor = self._impor_rapor()
        dok = generate_dokumen(self.satuan, rapor, "RKT_RKAS", 2027, 2027, catatan="Uji")
        self.assertEqual(dok.jenis, "RKT_RKAS")
        self.assertEqual(dok.tahun_akhir, 2027)
        self.assertEqual(dok.mode_analisis, "DETERMINISTIK")
        self.assertGreater(dok.program.count(), 0)
        self.assertGreater(dok.anggaran.count(), 0)
        self.assertEqual(dok.versi, 1)
        jenis_berkas = set(dok.berkas.values_list("jenis", flat=True))
        self.assertEqual(jenis_berkas, {"RKT_RKAS_DOCX", "RKT_RKAS_XLSX", "ANALISIS_XLSX"})

        # setiap baris anggaran memiliki penanda sumber yang sah
        sumber = Counter(dok.anggaran.values_list("sumber_pembiayaan", flat=True))
        self.assertTrue(set(sumber).issubset({"BOS", "NON_BOS", "BELUM_DITENTUKAN"}))
        self.assertGreater(sumber.get("BELUM_DITENTUKAN", 0), 0)

        # berkas .docx dan .xlsx valid
        import docx
        import openpyxl

        for berkas in dok.berkas.all():
            isi = penyimpanan.baca_bytes(berkas.path_file)
            if berkas.nama_file.endswith(".docx"):
                dokumen = docx.Document(io.BytesIO(isi))
                self.assertGreater(len(dokumen.paragraphs), 20)
                self.assertGreater(len(dokumen.tables), 0)
            else:
                wb = openpyxl.load_workbook(io.BytesIO(isi), data_only=True)
                if berkas.jenis == "ANALISIS_XLSX":
                    self.assertIn("Ringkasan Analisis", wb.sheetnames)
                    self.assertIn("Indikator Rapor", wb.sheetnames)
                else:
                    self.assertIn("RKAS", wb.sheetnames)
                    self.assertIn("Penyesuaian Sumber Dana", wb.sheetnames)

        # evaluasi otomatis
        ev = dok.evaluasi.first()
        self.assertIsNotNone(ev)
        self.assertEqual(ev.sumber, "OTOMATIS")
        self.assertGreaterEqual(ev.skor, 75)
        self.assertEqual(ev.status, "LAYAK")
        hitung = nilai_dokumen(dok)
        self.assertEqual(hitung["cakupan_prioritas_persen"], 100.0)

        # edit manual penanda sumber dana -> regenerasi jadi versi 2
        a = dok.anggaran.first()
        a.sumber_pembiayaan = "NON_BOS"
        a.label_sumber_dana = "Komite Sekolah"
        a.status_penanda = "MANUAL"
        a.perlu_validasi = False
        a.catatan_penyesuaian = "Disetujui rapat komite"
        a.save()
        regenerasi_dokumen(dok)
        dok.refresh_from_db()
        self.assertEqual(dok.versi, 2)
        self.assertEqual(dok.berkas.filter(versi=2).count(), 3)
        self.assertEqual(dok.berkas.filter(versi=1).count(), 3)
        self.assertEqual(dok.evaluasi.count(), 2)

    def test_font_docx_hasil_generate_memakai_arial(self):
        import docx

        rapor = self._impor_rapor()
        for jenis, tahun_akhir in (("RKT_RKAS", 2027), ("RKJM", 2030)):
            dok = generate_dokumen(self.satuan, rapor, jenis, 2027, tahun_akhir)
            berkas = dok.berkas.filter(jenis__in=["RKT_RKAS_DOCX", "RKJM_DOCX"]).first()
            self.assertIsNotNone(berkas)
            isi = penyimpanan.baca_bytes(berkas.path_file)
            dokumen = docx.Document(io.BytesIO(isi))
            self.assertEqual(dokumen.styles["Normal"].font.name, "Arial")

            def semua_paragraf(d):
                yield from d.paragraphs
                for t in d.tables:
                    for row in t.rows:
                        for cell in row.cells:
                            yield from cell.paragraphs

            for p in semua_paragraf(dokumen):
                for run in p.runs:
                    if run.text.strip():
                        self.assertEqual(run.font.name, "Arial", f"Run bukan Arial pada {jenis}: {run.text[:40]!r}")
            with zipfile.ZipFile(io.BytesIO(isi)) as z:
                # Periksa bagian yang menentukan font teks (bukan tabel/theme font bawaan template).
                for nama in z.namelist():
                    penting = nama in ("word/styles.xml", "word/document.xml") or (
                        nama.startswith(("word/header", "word/footer")) and nama.endswith(".xml")
                    )
                    if penting:
                        xml = z.read(nama).decode("utf-8")
                        self.assertNotIn("Times New Roman", xml, f"{jenis}: {nama} masih memuat Times New Roman")
                styles_xml = z.read("word/styles.xml").decode("utf-8")
                self.assertIn('w:ascii="Arial"', styles_xml)
                self.assertNotIn("asciiTheme", styles_xml)

    def test_generate_rkjm_berentang_tahun_dan_pembagian_tahun(self):
        rapor = self._impor_rapor()
        dok = generate_dokumen(self.satuan, rapor, "RKJM", 2027, 2030)
        self.assertEqual(dok.tahun_awal, 2027)
        self.assertEqual(dok.tahun_akhir, 2030)
        self.assertIn("2027 s.d. 2030", dok.judul)
        self.assertEqual(set(dok.berkas.values_list("jenis", flat=True)), {"RKJM_DOCX", "RKJM_XLSX", "ANALISIS_XLSX"})
        for p in dok.program.all():
            self.assertTrue(p.tahun_targets)
            self.assertTrue(set(p.tahun_targets).issubset({1, 2, 3, 4}))
        # anggaran hanya untuk kegiatan berbiaya, tersebar pada tahun target
        for a in dok.anggaran.all():
            self.assertIn(a.tahun_ke, {1, 2, 3, 4})
        tahun_anggaran = set(dok.anggaran.values_list("tahun_ke", flat=True))
        self.assertGreater(len(tahun_anggaran), 1)
        self.assertEqual((dok.konteks or {}).get("targets")[0]["tahun_labels"], [2027, 2028, 2029, 2030])


class RelevansiTests(PerencanaanTestBase):
    def test_relevansi_rkt_2026_kadaluwarsa_dan_rkjm_perlu_revisi(self):
        if not RKT_2026.is_file() or not RKJM_2026.is_file():
            self.skipTest("Berkas acuan docx tidak tersedia.")
        rapor = self._impor_rapor()

        parsed_rkt = parse_dokumen_acuan(RKT_2026.read_bytes())
        self.assertEqual(parsed_rkt["jenis"], "RKT_RKAS")
        self.assertEqual(parsed_rkt["tahun_awal"], 2026)
        self.assertGreater(parsed_rkt["jumlah_program"], 0)
        hasil_rkt = analisis_relevansi(parsed_rkt, rapor)
        self.assertEqual(hasil_rkt["status_tahun"], "KADALUWARSA")
        self.assertLessEqual(hasil_rkt["skor_relevansi"], 40)
        self.assertEqual(hasil_rkt["putusan"], "PERLU DISUSUN ULANG")
        self.assertTrue(hasil_rkt["akar_baru_belum_tercakup"])

        parsed_rkjm = parse_dokumen_acuan(RKJM_2026.read_bytes())
        self.assertEqual(parsed_rkjm["jenis"], "RKJM")
        self.assertEqual(parsed_rkjm["tahun_awal"], 2026)
        self.assertEqual(parsed_rkjm["tahun_akhir"], 2029)
        self.assertEqual(parsed_rkjm["tahun_rapor_disebut"], 2025)
        hasil_rkjm = analisis_relevansi(parsed_rkjm, rapor)
        self.assertEqual(hasil_rkjm["status_tahun"], "MASIH_KOMPATIBEL_PERLU_REVISI")
        self.assertTrue(hasil_rkjm["baseline_diperbarui"])
        self.assertIn("RELEVAN SEBAGIAN", hasil_rkjm["putusan"])
        self.assertGreater(len(hasil_rkjm["akar_baru_belum_tercakup"]), 0)
        self.assertTrue(any("Rapor 2025" in t for t in hasil_rkjm["tindakan"]))
        self.assertEqual(hasil_rkjm["ringkasan"]["jumlah_prioritas_tercakup"], 6)


class TrenRaporTests(PerencanaanTestBase):
    def setUp(self):
        super().setUp()
        self.rapor_baru = self._impor_rapor()
        User = get_user_model()
        self.admin = User.objects.create_user(
            username="admin_tren_pbd", password="SandiKuat123!", is_superuser=True, is_staff=True
        )
        self.client.force_login(self.admin)

    def _buat_rapor_lama(self) -> RaporPendidikan:
        lama = RaporPendidikan.objects.create(
            satuan=self.satuan,
            tahun=2025,
            judul="Rapor Pendidikan 2025",
            nama_file="rapor_2025.xlsx",
        )
        data = [
            ("A.1", "Kemampuan Literasi", "UTAMA", "92.31", "92,31%"),
            ("A.2", "Kemampuan Numerasi", "UTAMA", "69.23", "69,23%"),
            ("A.3", "Karakter", "UTAMA", "60.75", "60,75"),
            ("D.2", "Refleksi dan Perbaikan Pembelajaran oleh Guru", "UTAMA", "64.01", "64,01"),
            ("A.1.1", "Kompetensi Membaca Teks Informasi", "SUB", "72.71", "72,71"),
        ]
        for kode, nama, level, skor, skor_text in data:
            IndikatorRapor.objects.create(
                rapor=lama,
                kode=kode,
                nama=nama,
                level=level,
                skor=skor,
                skor_text=skor_text,
            )
        return lama

    def test_bandingkan_rapor_menandai_naik_turun_tetap_dan_instrumen_berbeda(self):
        lama = self._buat_rapor_lama()
        hasil = bandingkan_rapor(self.rapor_baru, lama)
        peta = {item["kode"]: item for item in hasil["semua"]}

        self.assertEqual(peta["A.1"]["status"], "TURUN")
        self.assertEqual(peta["A.1"]["delta_text"], "−4,81")
        self.assertEqual(peta["A.2"]["status"], "NAIK")
        self.assertEqual(peta["A.2"]["delta_text"], "+18,27")
        self.assertEqual(peta["D.2"]["status"], "TURUN")
        self.assertEqual(peta["D.2"]["delta_text"], "−7,41")
        self.assertEqual(peta["A.1.1"]["status"], "TURUN")
        self.assertEqual(peta["A.1.1"]["delta_text"], "−10,53")
        # Rapor 2026 menandai A.3 dengan instrumen penilaian berbeda.
        self.assertEqual(peta["A.3"]["status"], "INSTRUMEN_BERBEDA")
        self.assertEqual(peta["A.3"]["delta_text"], "-")
        self.assertEqual(hasil["ringkasan"]["TOTAL"], len(hasil["semua"]))
        self.assertGreaterEqual(hasil["ringkasan"]["NAIK"], 1)
        self.assertGreaterEqual(hasil["ringkasan"]["TURUN"], 3)
        self.assertGreaterEqual(hasil["ringkasan"]["INSTRUMEN_BERBEDA"], 1)

    def test_tren_memilih_rapor_terbaru_dan_pembanding_tahun_sebelumnya(self):
        sebelum = tren_per_satuan()
        self.assertEqual(len(sebelum), 1)
        self.assertFalse(sebelum[0]["ada_pembanding"])
        self.assertEqual(sebelum[0]["tahun_baru"], 2026)

        resp = self.client.get(reverse("perencanaan:dashboard"))
        self.assertContains(resp, "Belum ada Rapor Pendidikan tahun sebelumnya")
        self.assertContains(resp, f"{reverse('perencanaan:rapor_upload')}?satuan={self.satuan.pk}")

        self._buat_rapor_lama()
        sesudah = tren_per_satuan()
        self.assertEqual(len(sesudah), 1)
        self.assertTrue(sesudah[0]["ada_pembanding"])
        self.assertEqual(sesudah[0]["tahun_lama"], 2025)
        self.assertEqual(sesudah[0]["rapor_baru"].pk, self.rapor_baru.pk)

        resp = self.client.get(reverse("perencanaan:dashboard"))
        self.assertContains(resp, "Tren Rapor Pendidikan Antar Tahun")
        self.assertContains(resp, "Skor 2025")
        self.assertContains(resp, "Skor 2026")
        self.assertContains(resp, "Kemampuan Literasi")
        self.assertContains(resp, "Instrumen berbeda")
        self.assertContains(resp, "Rincian subindikator")

    def test_rapor_detail_memakai_tabel_kolom_rapat_dan_pembungkus_teks(self):
        resp = self.client.get(reverse("perencanaan:rapor_detail", args=[self.rapor_baru.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "pbd-table-rapot")
        self.assertContains(resp, "pbd-wrap")
        self.assertNotContains(resp, 'pbd-nowrap" title="Tidak Tersedia')

        # Rapor lama ditandai sebagai pembanding tren di daftar rapor.
        lama = self._buat_rapor_lama()
        resp = self.client.get(reverse("perencanaan:rapor_list"))
        self.assertContains(resp, "Pembanding tren")
        resp = self.client.get(reverse("perencanaan:rapor_detail", args=[lama.pk]))
        self.assertContains(resp, "Rapor ini tetap tersimpan sebagai <strong>pembanding tren</strong>")


class PratinjauPdfTests(PerencanaanTestBase):
    def setUp(self):
        super().setUp()
        User = get_user_model()
        self.admin = User.objects.create_user(
            username="admin_pratinjau_pbd", password="SandiKuat123!", is_superuser=True, is_staff=True
        )
        self.biasa = User.objects.create_user(username="pimpinan_pratinjau_pbd", password="SandiKuat123!")
        self.client.force_login(self.admin)
        self.rapor = self._impor_rapor()
        self.dok = generate_dokumen(self.satuan, self.rapor, "RKT_RKAS", 2027, 2027)

    @staticmethod
    def _tulis_pdf_palsu(sumber, tujuan):
        tujuan.write_bytes(b"%PDF-1.4\n%uji pratinjau pdf\n" + b"0" * 200)

    def test_link_pratinjau_dari_berkas_versi_dan_halaman_terpisah(self):
        url_detail = reverse("perencanaan:dokumen_detail", args=[self.dok.pk])
        url_pratinjau = reverse("perencanaan:dokumen_pratinjau", args=[self.dok.pk])
        resp = self.client.get(url_detail)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Pratinjau PDF Sebelum Unduh Word")
        self.assertContains(resp, url_pratinjau)
        # Berkas versi tampil sebagai daftar tanpa tabel scroll samping:
        # nama berkas penuh tersedia lewat tooltip, tombol aksi tetap utuh.
        berkas_docx = self.dok.berkas.filter(jenis="RKT_RKAS_DOCX").first()
        self.assertContains(resp, "pbd-berkas-row")
        self.assertContains(resp, "pbd-grup-terbaru")
        self.assertContains(resp, f'title="{berkas_docx.nama_file}"')
        self.assertContains(resp, "Pratinjau PDF")
        self.assertNotContains(resp, "<th>Nama Berkas</th>")

        target = "perencanaan.services.pdf_pratinjau._konversi_docx_ke_pdf"
        with patch(target, side_effect=self._tulis_pdf_palsu) as konversi:
            resp = self.client.get(url_pratinjau)
            self.assertEqual(resp.status_code, 200)
            # Konfirmasi Buat Ulang Berkas memakai modal (bukan confirm() bawaan browser).
            self.assertContains(resp, "pbd-modal-regenerasi")
            self.assertContains(resp, 'data-buka-modal="pbd-modal-regenerasi"')
            self.assertContains(resp, "Ya, Buat Versi Baru")
            self.assertNotContains(resp, "confirm(")
            self.assertContains(resp, "pbd-pdf-frame")
            self.assertContains(resp, "Periksa &amp; Perbaiki Data Sumber")
            self.assertContains(resp, "Simpan Visi, Misi")
            self.assertContains(resp, reverse("perencanaan:dokumen_pratinjau_pdf", args=[self.dok.pk]))
            self.assertEqual(konversi.call_count, 1)

            url_pdf = reverse("perencanaan:dokumen_pratinjau_pdf", args=[self.dok.pk])
            resp_pdf = self.client.get(url_pdf)
            self.assertEqual(resp_pdf.status_code, 200)
            self.assertEqual(resp_pdf["Content-Type"], "application/pdf")
            self.assertIn("inline", resp_pdf["Content-Disposition"])
            isi = b"".join(resp_pdf.streaming_content)
            self.assertTrue(isi.startswith(b"%PDF-1.4"))
            resp_pdf.close()
            # PDF pratinjau di-cache; konversi tidak diulang.
            self.assertEqual(konversi.call_count, 1)
            resp_lagi = self.client.get(url_pratinjau)
            self.assertEqual(resp_lagi.status_code, 200)
            self.assertEqual(konversi.call_count, 1)

    def test_edit_visi_misi_dari_pratinjau_dan_buat_ulang_versi(self):
        url_visi = reverse("perencanaan:dokumen_pratinjau_visi_misi", args=[self.dok.pk])
        resp = self.client.post(
            url_visi,
            {
                "visi": "Terwujudnya murid berkarakter dan bernalar kritis",
                "indikator_visi": "Beriman\nBernalar kritis",
                "misi": "Menyelenggarakan pembelajaran bermutu\nMemperkuat karakter",
                "tujuan": "Meningkatkan literasi dan numerasi",
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.satuan.refresh_from_db()
        self.assertIn("bernalar kritis", self.satuan.visi)
        self.assertIn("Memperkuat karakter", self.satuan.misi)
        self.assertIn("Meningkatkan literasi", self.satuan.tujuan)

        url_pratinjau = reverse("perencanaan:dokumen_pratinjau", args=[self.dok.pk])
        target = "perencanaan.services.pdf_pratinjau._konversi_docx_ke_pdf"
        with patch(target, side_effect=self._tulis_pdf_palsu):
            resp = self.client.get(url_pratinjau)
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, "Data sumber berubah setelah berkas versi")
            step_1 = self.dok.berkas.filter(jenis="RKT_RKAS_DOCX", versi=1).first()

        resp = self.client.post(
            reverse("perencanaan:dokumen_regenerasi", args=[self.dok.pk]),
            {"kembali": url_pratinjau},
        )
        self.assertRedirects(resp, url_pratinjau)
        self.dok.refresh_from_db()
        self.assertEqual(self.dok.versi, 2)
        step_2 = self.dok.berkas.filter(jenis="RKT_RKAS_DOCX", versi=2).first()
        self.assertIsNotNone(step_2)
        self.assertNotEqual(step_1.pk, step_2.pk)
        isi_baru = penyimpanan.baca_bytes(step_2.path_file)
        import docx

        teks = "\n".join(p.text for p in docx.Document(io.BytesIO(isi_baru)).paragraphs)
        self.assertIn("Memperkuat karakter", teks)

        # Akses versi arsip lewat parameter ?versi=1 tetap tersedia.
        url_versi1 = f"{url_pratinjau}?versi=1"
        resp = self.client.get(url_versi1)
        self.assertContains(resp, "Versi 1 (Arsip)")

        # Pengguna tanpa hak tulis tidak dapat mengubah visi/misi lewat pratinjau.
        self.client.force_login(self.biasa)
        resp = self.client.post(url_visi, {"visi": "Tidak boleh"})
        self.assertEqual(resp.status_code, 302)
        self.satuan.refresh_from_db()
        self.assertNotEqual(self.satuan.visi, "Tidak boleh")

    def test_pratinjau_dokumen_tanpa_berkas_word_menampilkan_pesan(self):
        dok_kosong = DokumenPerencanaan.objects.create(
            satuan=self.satuan,
            rapor=self.rapor,
            jenis="RKJM",
            tahun_awal=2027,
            tahun_akhir=2030,
            judul="RKJM Uji Tanpa Berkas",
        )
        resp = self.client.get(reverse("perencanaan:dokumen_pratinjau", args=[dok_kosong.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Berkas Word (.docx) belum tersedia")
        resp_pdf = self.client.get(reverse("perencanaan:dokumen_pratinjau_pdf", args=[dok_kosong.pk]))
        self.assertEqual(resp_pdf.status_code, 503)


class AiOpsionalTests(TestCase):
    def test_tanpa_api_key_ai_nonaktif_dan_fallback(self):
        KonfigurasiAI.objects.update_or_create(pk=1, defaults={"aktif": True, "api_key": ""})
        status = ai_service.status_ringkas()
        self.assertFalse(status["aktif"])
        hasil, pesan = ai_service.perkaya_narasi({}, [], {})
        self.assertEqual(hasil, {})
        self.assertIn("tidak aktif", pesan.lower())
        ok, pesan_uji = ai_service.uji_koneksi()
        self.assertFalse(ok)

    def test_uji_koneksi_tetap_bisa_dengan_key_saat_ai_nonaktif(self):
        KonfigurasiAI.objects.update_or_create(
            pk=1,
            defaults={"aktif": False, "api_key": "sk-uji-nonaktif-123456", "base_url": "https://contoh.test/v1", "model": "model-uji"},
        )
        with patch("perencanaan.services.ai._panggil_chat", return_value="OK"):
            ok, pesan = ai_service.uji_koneksi()
        self.assertTrue(ok)
        self.assertIn("Koneksi AI berhasil", pesan)
        self.assertIn("masih nonaktif", pesan)

    def test_api_key_ditampilkan_tersamar(self):
        KonfigurasiAI.objects.update_or_create(
            pk=1,
            defaults={"aktif": True, "api_key": "sk-uji-rahasia-1234567890", "base_url": "https://contoh.test/v1", "model": "model-uji"},
        )
        konf = ai_service.ambil_konfigurasi_efektif()
        self.assertTrue(konf["aktif"])
        self.assertNotIn("rahasia", konf["api_key_masked"])
        self.assertIn("•", konf["api_key_masked"])
        self.assertEqual(konf["sumber_key"], "database")


class ViewsRbacTests(PerencanaanTestBase):
    def setUp(self):
        super().setUp()
        User = get_user_model()
        self.admin = User.objects.create_user(username="admin_pbd", password="SandiKuat123!", is_superuser=True, is_staff=True)
        self.biasa = User.objects.create_user(username="pimpinan_pbd", password="SandiKuat123!")
        self.rapor = self._impor_rapor()

    def test_halaman_butuh_login(self):
        resp = self.client.get(reverse("perencanaan:dashboard"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/masuk/", resp["Location"])

    def test_pimpinan_tidak_boleh_menulis(self):
        self.client.force_login(self.biasa)
        resp = self.client.get(reverse("perencanaan:dashboard"))
        self.assertEqual(resp.status_code, 200)
        resp = self.client.post(reverse("perencanaan:satuan_baru"), _data_satuan_test("88888888"))
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(SatuanPendidikan.objects.filter(npsn="88888888").exists())
        resp = self.client.post(
            reverse("perencanaan:dokumen_generate"),
            {"satuan": str(self.satuan.pk), "rapor": str(self.rapor.pk), "jenis": "RKT_RKAS", "tahun_awal": "2027"},
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(DokumenPerencanaan.objects.count(), 0)

    def test_admin_generate_dan_edit_lewat_web(self):
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse("perencanaan:dokumen_generate"),
            {"satuan": str(self.satuan.pk), "rapor": str(self.rapor.pk), "jenis": "RKT_RKAS", "tahun_awal": "2027"},
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        dok = DokumenPerencanaan.objects.first()
        self.assertIsNotNone(dok)
        self.assertEqual(dok.dibuat_oleh, self.admin)
        resp = self.client.get(reverse("perencanaan:dokumen_detail", args=[dok.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Penanda Sumber Pembiayaan")
        self.assertContains(resp, "pbd-table-scroll")
        self.assertContains(resp, "pbd-table-program")
        self.assertContains(resp, "pbd-col-penjelasan")

        a = dok.anggaran.first()
        resp = self.client.post(
            reverse("perencanaan:anggaran_ubah", args=[a.pk]),
            {
                "program": str(a.program_id or ""),
                "tahun_ke": str(a.tahun_ke),
                "prioritas": str(a.prioritas),
                "indikator_nama": a.indikator_nama,
                "kegiatan_benahi": a.kegiatan_benahi,
                "penjelasan": a.penjelasan,
                "kegiatan_arkas": a.kegiatan_arkas,
                "uraian": a.uraian,
                "kode_rekening": a.kode_rekening,
                "bulan": str(a.bulan),
                "jumlah": str(a.jumlah),
                "satuan": a.satuan,
                "harga_satuan": str(a.harga_satuan),
                "sumber_pembiayaan": "NON_BOS",
                "label_sumber_dana": "Komite Sekolah",
                "status_penanda": "MANUAL",
                "catatan_penyesuaian": "Disetujui komite",
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        a.refresh_from_db()
        self.assertEqual(a.sumber_pembiayaan, "NON_BOS")
        self.assertEqual(a.status_penanda, "MANUAL")
        self.assertFalse(a.perlu_validasi)

        resp = self.client.post(reverse("perencanaan:evaluasi_manual", args=[dok.pk]), {"status": "DISETUJUI", "skor": "95", "catatan": "OK"}, follow=True)
        self.assertEqual(resp.status_code, 200)
        ev = EvaluasiDokumen.objects.filter(dokumen=dok, sumber="MANUAL").first()
        self.assertIsNotNone(ev)
        self.assertEqual(ev.skor, 95)
        self.assertEqual(ev.oleh, self.admin)

    def test_konfigurasi_ai_menyimpan_api_key_dan_uji_koneksi(self):
        self.client.force_login(self.admin)
        url = reverse("perencanaan:konfigurasi_ai")
        rahasia = "sk-uji-tersimpan-1234567890"
        resp = self.client.post(
            url,
            {
                "aktif": "on",
                "base_url": "https://tokenharbor.ai/v1",
                "model": "deepseek-v4.1-flash:free",
                "api_key": rahasia,
                "catatan": "uji simpan",
                "aksi": "simpan",
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        konf = KonfigurasiAI.ambil()
        self.assertEqual(konf.api_key, rahasia)
        self.assertTrue(konf.aktif)
        self.assertContains(resp, "Database lokal")
        self.assertNotContains(resp, rahasia)
        self.assertContains(resp, rahasia[:4] + "•" * 8 + rahasia[-4:])

        # Menyimpan ulang dengan API key kosong tidak menghapus key yang sudah tersimpan.
        resp = self.client.post(
            url,
            {
                "aktif": "on",
                "base_url": "https://tokenharbor.ai/v1",
                "model": "deepseek-v4.1-flash:free",
                "api_key": "",
                "catatan": "tanpa ganti key",
                "aksi": "simpan",
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        konf.refresh_from_db()
        self.assertEqual(konf.api_key, rahasia)

        # Simpan & Uji Koneksi memakai key tersimpan.
        with patch("perencanaan.services.ai._panggil_chat", return_value="OK") as panggil:
            resp = self.client.post(
                url,
                {
                    "aktif": "on",
                    "base_url": "https://tokenharbor.ai/v1",
                    "model": "deepseek-v4.1-flash:free",
                    "api_key": "",
                    "catatan": "uji koneksi",
                    "aksi": "uji",
                },
                follow=True,
            )
        self.assertEqual(panggil.call_count, 1)
        self.assertContains(resp, "Koneksi AI berhasil")

    def test_sidebar_perencanaan_satu_menu_dan_navigasi_lewat_tab_halaman(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("perencanaan:dashboard"))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode("utf-8")
        sidebar = html.split('id="sidebar"', 1)[1].split("</aside>", 1)[0]
        self.assertIn("Dashboard PBD", sidebar)
        self.assertIn(reverse("perencanaan:dashboard"), sidebar)
        for name in ("satuan_list", "rapor_list", "dokumen_list", "acuan_list", "konfigurasi_ai"):
            self.assertNotIn(reverse(f"perencanaan:{name}"), sidebar)
        self.assertIn("pbd-subnav", html)
        self.assertIn('aria-current="page"', html)
        self.assertIn(reverse("perencanaan:satuan_list"), html)

    def test_upload_acuan_dan_konfigurasi_ai(self):
        if not RKJM_2026.is_file():
            self.skipTest("Berkas acuan RKJM tidak tersedia.")
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse("perencanaan:acuan_upload"),
            {
                "rapor": str(self.rapor.pk),
                "jenis": "RKJM",
                "file": SimpleUploadedFile(
                    RKJM_2026.name,
                    RKJM_2026.read_bytes(),
                    content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ),
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        acuan = DokumenAcuan.objects.first()
        self.assertIsNotNone(acuan)
        self.assertEqual(acuan.jenis, "RKJM")
        self.assertEqual(acuan.hasil_relevansi.get("status_tahun"), "MASIH_KOMPATIBEL_PERLU_REVISI")

        resp = self.client.post(
            reverse("perencanaan:konfigurasi_ai"),
            {"base_url": "https://api.contoh.test/v1", "model": "model-uji", "catatan": "uji"},
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        konf = KonfigurasiAI.ambil()
        self.assertFalse(konf.aktif)
        self.assertEqual(konf.model, "model-uji")
        resp = self.client.get(reverse("perencanaan:konfigurasi_ai"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Konfigurasi AI")
