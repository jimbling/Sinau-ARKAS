"""Penyimpanan berkas modul perencanaan (tetap tersimpan di folder data aplikasi)."""
from __future__ import annotations

import hashlib
import re
import uuid
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404


def folder_dasar() -> Path:
    # Sengaja memakai nama folder berbeda dari paket Python `perencanaan`
    # agar berkas data tidak bercampur dengan kode sumber saat DATA_DIR = BASE_DIR.
    base = Path(settings.DATA_DIR) / "perencanaan_data"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _nama_aman(nama: str) -> str:
    nama = Path(nama or "berkas").name
    nama = re.sub(r"[^A-Za-z0-9._-]+", "_", nama).strip("._") or "berkas"
    return nama[:120]


def simpan_bytes(subfolder: str, nama_asli: str, konten: bytes) -> tuple[str, str, int]:
    """Simpan isi berkas; kembalikan (path_relatif, hash_sha256, ukuran)."""
    folder = folder_dasar() / subfolder
    folder.mkdir(parents=True, exist_ok=True)
    nama = f"{uuid.uuid4().hex[:10]}_{_nama_aman(nama_asli)}"
    tujuan = folder / nama
    tujuan.write_bytes(konten)
    rel = tujuan.relative_to(folder_dasar()).as_posix()
    return rel, hashlib.sha256(konten).hexdigest(), len(konten)


def baca_bytes(rel: str) -> bytes:
    path = resolve(rel)
    return path.read_bytes()


def resolve(rel: str) -> Path:
    base = folder_dasar().resolve()
    path = (base / rel).resolve()
    if base not in path.parents and path != base:
        raise Http404("Berkas tidak ditemukan")
    return path


def hapus(rel: str) -> None:
    try:
        resolve(rel).unlink(missing_ok=True)
    except Exception:
        pass


def unduh(rel: str, nama_unduhan: str | None = None) -> FileResponse:
    path = resolve(rel)
    if not path.is_file():
        raise Http404("Berkas tidak ditemukan")
    return FileResponse(path.open("rb"), as_attachment=True, filename=nama_unduhan or path.name)
