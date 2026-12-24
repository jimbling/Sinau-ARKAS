from django.db import migrations

KELOMPOK = [
    ("PAKAI_HABIS", "PAKAI HABIS", 1, "Kode rekening berawalan 5.1.02.01"),
    ("JASA", "JASA", 2, "Kode rekening berawalan 5.1.02.02 kecuali 5.1.02.02.01.0013"),
    ("PERALATAN_MESIN", "PERALATAN & MESIN", 3, "Kode rekening berawalan 5.2.02 atau 5.2.04"),
    ("ASET_TETAP_LAINNYA", "ASET TETAP LAINNYA", 4, "Kode rekening berawalan 5.2.05"),
    ("HONORARIUM", "HONORARIUM", 5, "Kode rekening 5.1.02.02.01.0013"),
    ("PEMELIHARAAN", "PEMELIHARAAN", 6, "Kode rekening berawalan 5.1.02.03"),
    ("PERJALANAN_DINAS", "PERJALANAN DINAS", 7, "Kode rekening berawalan 5.1.02.04"),
]


def seed(apps, schema_editor):
    KelompokBelanja = apps.get_model("bridge", "KelompokBelanja")
    for kode, nama, urutan, aturan in KELOMPOK:
        KelompokBelanja.objects.update_or_create(
            kode=kode, defaults={"nama": nama, "urutan": urutan, "aturan": aturan}
        )


def hapus(apps, schema_editor):
    # Jangan hapus jika sudah dipakai transaksi/pagu (PROTECT); cukup no-op.
    pass


class Migration(migrations.Migration):
    dependencies = [("bridge", "0001_initial")]

    operations = [migrations.RunPython(seed, hapus)]
