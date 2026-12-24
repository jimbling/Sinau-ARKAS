"""Sync ARKAS dari baris perintah.

Contoh:
    python manage.py sync_arkas             # deteksi perubahan saja (tidak menulis data anggaran)
    python manage.py sync_arkas --terapkan  # deteksi lalu langsung terapkan (aktivasi versi baru)
    python manage.py sync_arkas --json      # keluaran ringkasan JSON
"""
import json

from django.core.management.base import BaseCommand, CommandError

from bridge import arkas_sync
from bridge.arkas_reader import ArkasError
from bridge.mapping import format_rupiah


class Command(BaseCommand):
    help = "Baca snapshot database ARKAS (read-only) dan sinkronkan ke PostgreSQL arkas_bridge."

    def add_arguments(self, parser):
        parser.add_argument("--terapkan", action="store_true", help="Langsung terapkan perubahan (tanpa konfirmasi interaktif).")
        parser.add_argument("--json", action="store_true", help="Cetak ringkasan dalam format JSON.")

    def handle(self, *args, **options):
        try:
            batch = arkas_sync.mulai_sync(None)
        except ArkasError as exc:
            raise CommandError(f"Gagal membaca ARKAS: {exc}") from exc

        ringkasan = batch.ringkasan or {}
        if options["json"]:
            self.stdout.write(json.dumps({"status": batch.status, **ringkasan}, ensure_ascii=False, indent=2, default=str))
        else:
            self.stdout.write(f"Status   : {batch.get_status_display()}")
            self.stdout.write(f"Hash     : {batch.sumber_hash[:16]}…")
            if batch.status == "MENUNGGU_KONFIRMASI":
                self.stdout.write("\nVersi anggaran BARU:")
                for v in ringkasan.get("versi_baru", []):
                    tanda = " [ANOMALI LINTAS KELOMPOK]" if v.get("anomali") else ""
                    self.stdout.write(
                        f"  - {v['tahun']} {v['sumber']}: {v['label']} total Rp {format_rupiah(v['total_pagu'])} "
                        f"({'disahkan' if v['is_approve'] else 'belum disahkan'}){tanda}"
                    )
                if ringkasan.get("versi_berubah"):
                    self.stdout.write("\nVersi anggaran BERUBAH:")
                    for v in ringkasan["versi_berubah"]:
                        self.stdout.write(
                            f"  - {v['tahun']} {v['sumber']}: {v['label']} total Rp {format_rupiah(v['total_pagu'])}"
                        )
                if ringkasan.get("versi_dihapus"):
                    self.stdout.write("\nVersi anggaran DIHAPUS di ARKAS:")
                    for v in ringkasan["versi_dihapus"]:
                        self.stdout.write(f"  - {v['tahun']} {v['sumber']}: {v['label']}")
                self.stdout.write(
                    f"\nTransaksi: {ringkasan.get('transaksi_baru', 0)} baru, "
                    f"{ringkasan.get('transaksi_berubah', 0)} berubah, {ringkasan.get('transaksi_dihapus', 0)} dihapus."
                )
                for a in ringkasan.get("anomali_baru", []):
                    self.stdout.write(self.style.WARNING(f"  ANOMALI {a['tahun']} {a['sumber']} {a['label']}: {a['deskripsi']}"))
            elif batch.status == "TIDAK_ADA_PERUBAHAN":
                self.stdout.write("Data ARKAS sama dengan data lokal.")
            self.stdout.write(f"\n{batch.pesan}")

        if options["terapkan"] and batch.status == "MENUNGGU_KONFIRMASI":
            try:
                batch = arkas_sync.terapkan_batch(batch.pk, None)
            except (ArkasError, ValueError) as exc:
                raise CommandError(f"Gagal menerapkan: {exc}") from exc
            self.stdout.write(self.style.SUCCESS(f"\n{batch.pesan}"))
