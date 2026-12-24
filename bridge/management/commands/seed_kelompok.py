from django.core.management.base import BaseCommand

from bridge.mapping import KELOMPOK
from bridge.models import KelompokBelanja


class Command(BaseCommand):
    help = "Seed/pastikan 7 kelompok belanja tersedia di database."

    def handle(self, *args, **options):
        for kode, nama, urutan, aturan in KELOMPOK:
            obj, dibuat = KelompokBelanja.objects.update_or_create(
                kode=kode, defaults={"nama": nama, "urutan": urutan, "aturan": aturan}
            )
            self.stdout.write(f"{'BARU ' if dibuat else 'ADA  '} {obj.urutan}. {obj.kode} — {obj.nama}")
        self.stdout.write(self.style.SUCCESS("7 kelompok belanja siap."))
