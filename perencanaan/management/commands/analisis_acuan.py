"""Analisis relevansi dokumen acuan (.docx) terhadap Rapor Pendidikan.

Contoh pemakaian:
    python manage.py analisis_acuan "acuan/RKT_RKAS 2026.docx" "acuan/RKJM 2026-2029.docx" --rapor-xlsx acuan/rapor_pendidikan_2026.xlsx
    python manage.py analisis_acuan dokumen.docx --rapor-id 1 --json
"""
from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from perencanaan.models import RaporPendidikan, SatuanPendidikan
from perencanaan.parsers.dokumen_parser import parse_dokumen_acuan
from perencanaan.parsers.rapor_parser import parse_rapor_xlsx
from perencanaan.services.rapor_io import hapus_rapor, impor_rapor
from perencanaan.services.relevansi import analisis_relevansi


class Command(BaseCommand):
    help = "Menilai relevansi dokumen RKT/RKAS/RKJM acuan (.docx) terhadap Rapor Pendidikan terbaru."

    def add_arguments(self, parser):
        parser.add_argument("files", nargs="+", help="Satu atau lebih berkas dokumen acuan (.docx).")
        parser.add_argument("--rapor-id", type=int, help="ID RaporPendidikan yang sudah tersimpan di database.")
        parser.add_argument(
            "--rapor-xlsx",
            help="Berkas Excel Rapor Pendidikan untuk diparse sementara (tanpa disimpan kecuali --simpan).",
        )
        parser.add_argument("--satuan-id", type=int, help="Satuan pendidikan untuk rapor-xlsx (opsional).")
        parser.add_argument("--simpan", action="store_true", help="Simpan rapor dari --rapor-xlsx ke database.")
        parser.add_argument("--json", action="store_true", help="Keluarkan hasil dalam format JSON.")

    def _siapkan_rapor(self, options):
        if options.get("rapor_id"):
            rapor = RaporPendidikan.objects.filter(pk=options["rapor_id"]).first()
            if not rapor:
                raise CommandError(f"RaporPendidikan id {options['rapor_id']} tidak ditemukan.")
            return rapor, None, None, True

        if options.get("rapor_xlsx"):
            path = Path(options["rapor_xlsx"])
            if not path.is_file():
                raise CommandError(f"Berkas rapor tidak ditemukan: {path}")
            konten = path.read_bytes()
            hasil = parse_rapor_xlsx(konten)
            satuan_dibuat = False
            if options.get("satuan_id"):
                satuan = SatuanPendidikan.objects.filter(pk=options["satuan_id"]).first()
                if not satuan:
                    raise CommandError(f"SatuanPendidikan id {options['satuan_id']} tidak ditemukan.")
            else:
                npsn = (hasil.get("npsn") or "").strip() or "TEMP-ANALISIS"
                satuan = SatuanPendidikan.objects.filter(npsn=npsn).first()
                if not satuan:
                    satuan = SatuanPendidikan.objects.create(
                        npsn=npsn,
                        nama=(hasil.get("nama_satuan") or hasil.get("nama_sekolah") or "Satuan Sementara")[:200],
                    )
                    satuan_dibuat = True
            tahun = hasil.get("tahun")
            rapor = impor_rapor(satuan, konten, path.name, tahun=tahun, user=None)
            return rapor, satuan, satuan_dibuat, bool(options.get("simpan"))

        rapor = RaporPendidikan.objects.order_by("-tahun", "-diunggah_pada").first()
        if not rapor:
            raise CommandError("Belum ada Rapor Pendidikan di database. Gunakan --rapor-xlsx atau unggah rapor terlebih dahulu.")
        return rapor, None, None, True

    def handle(self, *args, **options):
        rapor, satuan_temp, satuan_dibuat, permanen = self._siapkan_rapor(options)
        hasil_semua = []
        try:
            for nama_berkas in options["files"]:
                path = Path(nama_berkas)
                if not path.is_file():
                    raise CommandError(f"Berkas tidak ditemukan: {path}")
                parsed = parse_dokumen_acuan(path.read_bytes())
                hasil = analisis_relevansi(parsed, rapor)
                hasil_semua.append(
                    {
                        "berkas": str(path),
                        "judul": parsed.get("judul", ""),
                        "jenis": parsed.get("jenis"),
                        "tahun_awal": parsed.get("tahun_awal"),
                        "tahun_akhir": parsed.get("tahun_akhir"),
                        "tahun_rapor_disebut": parsed.get("tahun_rapor_disebut"),
                        "jumlah_program": parsed.get("jumlah_program", 0),
                        "hasil": hasil,
                    }
                )

            if options.get("json"):
                self.stdout.write(json.dumps(hasil_semua, ensure_ascii=False, indent=2, default=str))
            else:
                self.stdout.write(
                    self.style.MIGRATE_HEADING(
                        f"Rapor pembanding: {rapor.satuan.nama} — Tahun {rapor.tahun} (target PBD {rapor.tahun + 1})"
                    )
                )
                for item in hasil_semua:
                    h = item["hasil"]
                    self.stdout.write("")
                    self.stdout.write(self.style.HTTP_INFO(f"== {item['judul'] or Path(item['berkas']).name} =="))
                    self.stdout.write(
                        f"   Jenis: {item['jenis']} | Periode: {item['tahun_awal'] or '?'}–{item['tahun_akhir'] or '?'} | "
                        f"Program: {item['jumlah_program']} | Rapor disebut: {item['tahun_rapor_disebut'] or '-'}"
                    )
                    self.stdout.write(
                        f"   Skor relevansi: {h['skor_relevansi']}/100 — {h['putusan']}"
                    )
                    self.stdout.write(
                        f"   Status tahun: {h['status_tahun']} | Cakupan prioritas: {h['cakupan_prioritas_persen']}% "
                        f"({h['ringkasan']['jumlah_prioritas_tercakup']}/{h['ringkasan']['jumlah_indikator_prioritas_baru']})"
                    )
                    self.stdout.write("   Temuan:")
                    for t in h["temuan"]:
                        self.stdout.write(f"     - {t}")
                    self.stdout.write("   Tindakan:")
                    for t in h["tindakan"]:
                        self.stdout.write(f"     - {t}")
                    belum = h.get("prioritas_rapor_terbaru") or []
                    baru = [p for p in belum if not p["sudah_tercakup"]]
                    if baru:
                        self.stdout.write("   Prioritas baru yang belum tercakup:")
                        for p in baru:
                            self.stdout.write(f"     - {p['kode']} {p['nama']} ({p['capaian'] or '-'}; {p['skor_text'] or '-'})")
        finally:
            if not permanen:
                hapus_rapor(rapor)
                if satuan_dibuat and satuan_temp is not None:
                    satuan_temp.delete()
