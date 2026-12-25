"""Buat pengguna aplikasi beserta grup RBAC.

Peran:
  admin      -> superuser (akses penuh + Django admin + kelola akun)
  bendahara  -> grup "Bendahara": sync, mapping, simpan transaksi, cetak, pengaturan
  pimpinan   -> grup "Pimpinan": hanya melihat (read-only)

Akun pertama (bootstrap) dibuat lewat perintah ini; selanjutnya akun dapat
dikelola lewat halaman web Kelola Akun (Administrator) dan Akun Saya.

Contoh:
    python manage.py buat_pengguna --username bendahara --nama "Rekha" --peran bendahara
"""
from getpass import getpass

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from bridge.akun import PERAN, pisah_nama, terapkan_peran


class Command(BaseCommand):
    help = "Membuat pengguna aplikasi (admin / bendahara / pimpinan)."

    def add_arguments(self, parser):
        parser.add_argument("--username", required=True)
        parser.add_argument("--password", help="Kosongkan untuk diminta secara interaktif (disarankan).")
        parser.add_argument("--nama", default="", help="Nama lengkap.")
        parser.add_argument("--email", default="")
        parser.add_argument("--peran", choices=PERAN, default="bendahara")
        parser.add_argument("--ubah", action="store_true", help="Perbarui pengguna yang sudah ada.")

    def handle(self, *args, **options):
        User = get_user_model()
        username = options["username"].strip()
        peran = options["peran"]
        user = User.objects.filter(username=username).first()
        if user and not options["ubah"]:
            raise CommandError(f"Pengguna '{username}' sudah ada. Tambahkan --ubah untuk memperbarui.")
        if not user:
            user = User(username=username)

        password = options["password"]
        if not password:
            p1 = getpass("Kata sandi: ")
            p2 = getpass("Ulangi kata sandi: ")
            if p1 != p2:
                raise CommandError("Kata sandi tidak sama.")
            password = p1
        if len(password) < 8:
            raise CommandError("Kata sandi minimal 8 karakter.")
        user.set_password(password)
        if options["nama"]:
            user.first_name, user.last_name = pisah_nama(options["nama"])
        user.email = options["email"] or user.email
        user.is_active = True
        user.save()
        terapkan_peran(user, peran)

        self.stdout.write(self.style.SUCCESS(f"Pengguna '{username}' ({peran}) siap."))
