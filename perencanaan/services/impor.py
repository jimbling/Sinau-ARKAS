"""Impor identitas satuan pendidikan dari data bridge (ProfilSekolah & PenjabTahun)."""
from __future__ import annotations

from bridge.models import PenjabTahun, ProfilSekolah

from ..models import SatuanPendidikan

# Pemetaan field ProfilSekolah -> SatuanPendidikan
_PETA_PROFIL = {
    "nama": "nama",
    "npsn": "npsn",
    "alamat": "alamat",
    "telepon": "telepon",
    "kecamatan": "kecamatan",
    "kabupaten": "kabupaten",
    "provinsi": "provinsi",
    "jumlah_siswa": "jumlah_siswa",
    "tempat_ttd": "tempat_ttd",
}

# Pemetaan field PenjabTahun -> SatuanPendidikan
_PETA_PENJAB = {
    "nama_kepsek": "nama_kepala",
    "nip_kepsek": "nip_kepala",
    "nama_bendahara": "nama_bendahara",
    "nip_bendahara": "nip_bendahara",
    "nama_komite": "nama_komite",
    "nip_komite": "nip_komite",
}


def data_profil_bridge(tahun: int | None = None) -> dict:
    """Ambil gabungan identitas dari ProfilSekolah + PenjabTahun terbaru/pilihan."""
    hasil: dict = {}
    profil = ProfilSekolah.objects.filter(pk=1).first()
    if profil:
        for asal, tujuan in _PETA_PROFIL.items():
            nilai = getattr(profil, asal, None)
            if nilai not in (None, ""):
                hasil[tujuan] = nilai
    if tahun:
        penjab = PenjabTahun.objects.filter(tahun=tahun).first()
    else:
        penjab = PenjabTahun.objects.order_by("-tahun").first()
    if penjab:
        for asal, tujuan in _PETA_PENJAB.items():
            nilai = getattr(penjab, asal, None)
            if nilai not in (None, ""):
                hasil[tujuan] = nilai
        hasil["_tahun_penjab"] = penjab.tahun
    return hasil


def impor_identitas_dari_bridge(
    satuan: SatuanPendidikan | None = None,
    tahun: int | None = None,
    timpa: bool = False,
) -> tuple[SatuanPendidikan, list[str]]:
    """Buat/perbarui SatuanPendidikan dari profil bridge.

    Bila ``satuan`` None, dicari berdasarkan NPSN; bila belum ada dibuat baru.
    Bila ``timpa`` False hanya field yang masih kosong yang diisi.
    Mengembalikan (satuan, daftar_field_yang_diisi).
    """
    data = data_profil_bridge(tahun)
    npsn = str(data.get("npsn") or "").strip()
    if satuan is None:
        if not npsn:
            raise ValueError(
                "Profil sekolah di ARKAS belum memiliki NPSN. Lengkapi NPSN di menu Pengaturan "
                "atau isi identitas satuan secara manual."
            )
        satuan = SatuanPendidikan.objects.filter(npsn=npsn).first()
        if satuan is None:
            if not data.get("nama"):
                raise ValueError("Profil sekolah di ARKAS belum memiliki nama sekolah.")
            satuan = SatuanPendidikan(npsn=npsn, nama=str(data.get("nama"))[:200])

    diisi: list[str] = []
    for tujuan, nilai in data.items():
        if tujuan.startswith("_"):
            continue
        if tujuan == "npsn":
            continue
        if not hasattr(satuan, tujuan):
            continue
        kosong = getattr(satuan, tujuan) in (None, "", 0)
        if timpa or kosong:
            setattr(satuan, tujuan, nilai)
            diisi.append(tujuan)
    satuan.save()
    return satuan, diisi
