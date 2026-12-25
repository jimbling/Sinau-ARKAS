"""Peran dan hak akses akun pengguna ARKAS Bridge.

Peran disimpan memakai grup & flag bawaan Django agar tetap kompatibel dengan
perintah ``manage.py buat_pengguna``:

  admin      -> superuser + staff (akses penuh, termasuk kelola akun)
  bendahara  -> grup "Bendahara" (sync, transaksi, mapping, cetak, pengaturan)
  pimpinan   -> grup "Pimpinan" (hanya melihat)
"""
from __future__ import annotations

from django.contrib.auth.models import Group, Permission

PERAN = ("admin", "bendahara", "pimpinan")
LABEL_PERAN = {"admin": "Admin", "bendahara": "Bendahara", "pimpinan": "Pimpinan"}
GRUP_BENDAHARA = "Bendahara"
GRUP_PIMPINAN = "Pimpinan"


def pisah_nama(nama: str) -> tuple[str, str]:
    """Pisahkan nama lengkap menjadi (first_name, last_name) seperti perintah CLI."""
    bagian = (nama or "").strip().split(" ", 1)
    if not bagian or not bagian[0]:
        return "", ""
    return bagian[0], (bagian[1] if len(bagian) > 1 else "")


def pastikan_grup() -> None:
    """Pastikan grup peran ada dan permission grup Bendahara lengkap."""
    bendahara, _ = Group.objects.get_or_create(name=GRUP_BENDAHARA)
    Group.objects.get_or_create(name=GRUP_PIMPINAN)
    perms = Permission.objects.filter(content_type__app_label="bridge").exclude(
        codename__startswith="delete_auditlog"
    )
    bendahara.permissions.set(perms)


def peran_pengguna(user) -> str:
    if getattr(user, "is_superuser", False):
        return "admin"
    if user.pk and user.groups.filter(name=GRUP_BENDAHARA).exists():
        return "bendahara"
    return "pimpinan"


def label_peran(user) -> str:
    return LABEL_PERAN.get(peran_pengguna(user), "Pimpinan")


def terapkan_peran(user, peran: str) -> None:
    """Simpan pengguna lalu samakan flag admin dan keanggotaan grup sesuai peran."""
    if peran not in PERAN:
        raise ValueError(f"Peran tidak dikenal: {peran}")
    user.is_superuser = peran == "admin"
    user.is_staff = peran == "admin"
    user.save()
    pastikan_grup()
    user.groups.clear()
    if peran == "bendahara":
        user.groups.add(Group.objects.get(name=GRUP_BENDAHARA))
    elif peran == "pimpinan":
        user.groups.add(Group.objects.get(name=GRUP_PIMPINAN))


def boleh_kelola_akun(user) -> bool:
    """Hanya Administrator (superuser) yang boleh mengelola akun pengguna lain."""
    return bool(getattr(user, "is_authenticated", False) and getattr(user, "is_superuser", False))
