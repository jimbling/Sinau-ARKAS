"""Buat pengguna aplikasi beserta grup RBAC.

Peran:
  admin      -> superuser (akses penuh + Django admin)
  bendahara  -> grup "Bendahara": sync, mapping, simpan transaksi, cetak, pengaturan
  pimpinan   -> grup "Pimpinan": hanya melihat (read-only)

Contoh:
    python manage.py buat_pengguna --username bendahara --nama "Rekha" --peran bendahara
"""
from getpass import getpass

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand, CommandError

PERAN = ("admin", "bendahara", "pimpinan")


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
            bagian = options["nama"].split(" ", 1)
            user.first_name = bagian[0]
            user.last_name = bagian[1] if len(bagian) > 1 else ""
        user.email = options["email"] or user.email
        user.is_active = True
        if peran == "admin":
            user.is_superuser = True
            user.is_staff = True
        else:
            user.is_superuser = False
            user.is_staff = False
        user.save()

        # Grup & permission
        for nama_grup in ("Bendahara", "Pimpinan"):
            Group.objects.get_or_create(name=nama_grup)
        user.groups.clear()
        if peran == "bendahara":
            grup = Group.objects.get(name="Bendahara")
            # Semua permission aplikasi bridge (kecuali hapus audit) untuk grup Bendahara
            perms = Permission.objects.filter(content_type__app_label="bridge").exclude(codename__startswith="delete_auditlog")
            grup.permissions.set(perms)
            user.groups.add(grup)
        elif peran == "pimpinan":
            user.groups.add(Group.objects.get(name="Pimpinan"))

        self.stdout.write(self.style.SUCCESS(f"Pengguna '{username}' ({peran}) siap."))
