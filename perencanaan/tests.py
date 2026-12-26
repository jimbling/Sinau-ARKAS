"""Tes modul perencanaan (parser Rapor, generator, relevansi, RBAC, AI opsional)."""
from __future__ import annotations

import io
import tempfile
from collections import Counter
from pathlib import Path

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
