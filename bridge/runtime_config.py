"""Konfigurasi runtime ARKAS Bridge.

Dipakai oleh launcher desktop (mode terpasang/portable) dan oleh halaman web
untuk menyimpan lokasi + kunci database ARKAS. Pada mode pengembangan biasa
(tanpa ``ARKAS_BRIDGE_CONFIG``), perubahan ARKAS disimpan ke file ``.env``
seperti sebelumnya.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

NAMA_APP = "ARKAS Bridge"
VERSI_APP = "1.1.0"

# Port web utama yang mudah diingat dan jarang dipakai aplikasi lain.
PORT_WEB_UTAMA = 2667
PORT_WEB_RENTANG = (2668, 2699)
# Port internal PostgreSQL portable (loopback saja).
PORT_DB_UTAMA = 17860
PORT_DB_RENTANG = (17861, 17899)


def mode_terpaket() -> bool:
    return os.environ.get("ARKAS_BRIDGE_PACKAGED") == "1" or bool(getattr(sys, "frozen", False))


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resource_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", app_dir()))
    return Path(__file__).resolve().parent.parent


def _folder_lokal_appdata() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if base:
        return Path(base) / "ARKAS Bridge"
    return Path.home() / "ARKAS Bridge"


def mode_portable() -> bool:
    return (app_dir() / "portable.mode").is_file() or os.environ.get("ARKAS_BRIDGE_PORTABLE") == "1"


def data_dir() -> Path:
    env = os.environ.get("ARKAS_BRIDGE_DATA_DIR")
    if env:
        return Path(env)
    if mode_portable():
        return app_dir() / "data"
    if mode_terpaket() and getattr(sys, "frozen", False):
        return _folder_lokal_appdata()
    return Path(__file__).resolve().parent.parent


def config_path() -> Path | None:
    env = os.environ.get("ARKAS_BRIDGE_CONFIG")
    if env:
        return Path(env)
    if mode_terpaket() and getattr(sys, "frozen", False):
        return data_dir() / "config.json"
    return None


def baca_config() -> dict:
    path = config_path()
    if not path or not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def simpan_config(perubahan: dict) -> dict:
    path = config_path()
    if path is None:
        return {}
    data = baca_config()
    data.update(perubahan)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return data


def _format_nilai_env(nilai: str) -> str:
    if nilai == "" or any(ch in nilai for ch in " #\"'\t"):
        return '"' + nilai.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return nilai


def _simpan_ke_env(path: Path, nilai: dict[str, str]) -> None:
    baris_lama = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    tersisa = dict(nilai)
    hasil: list[str] = []
    for baris in baris_lama:
        stripped = baris.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            nama = stripped.split("=", 1)[0].strip()
            if nama in tersisa:
                hasil.append(f"{nama}={_format_nilai_env(tersisa.pop(nama))}")
                continue
        hasil.append(baris)
    for nama, isi in tersisa.items():
        hasil.append(f"{nama}={_format_nilai_env(isi)}")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text("\n".join(hasil) + "\n", encoding="utf-8")
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def terapkan_ke_settings(db_file: str, db_key: str) -> None:
    file_bersih = (db_file or "").strip()
    kunci_bersih = (db_key or "").strip()
    os.environ["ARKAS_DB_FILE"] = file_bersih
    os.environ["ARKAS_DB_DIR"] = str(Path(file_bersih).parent) if file_bersih else ""
    os.environ["ARKAS_DB_KEY"] = kunci_bersih
    try:
        from django.conf import settings

        if settings.configured:
            settings.ARKAS_DB_FILE = file_bersih
            settings.ARKAS_DB_DIR = os.environ["ARKAS_DB_DIR"]
            settings.ARKAS_DB_KEY = kunci_bersih
    except Exception:  # noqa: BLE001 - settings mungkin belum siap (launcher)
        pass


def simpan_arkas_config(db_file: str, db_key: str) -> None:
    """Simpan lokasi & kunci ARKAS dan langsung terapkan ke proses berjalan."""
    file_bersih = (db_file or "").strip()
    kunci_bersih = (db_key or "").strip()
    path = config_path()
    if path is not None:
        simpan_config({"arkas_db_file": file_bersih, "arkas_db_key": kunci_bersih})
    else:
        from django.conf import settings

        env_path = Path(settings.BASE_DIR) / ".env"
        _simpan_ke_env(env_path, {"ARKAS_DB_DIR": "", "ARKAS_DB_FILE": file_bersih, "ARKAS_DB_KEY": kunci_bersih})
    terapkan_ke_settings(file_bersih, kunci_bersih)


def uji_koneksi_arkas(db_file: str, db_key: str) -> tuple[bool, str]:
    """Coba buka snapshot ARKAS dengan path/kunci yang diberikan (read-only)."""
    file_bersih = (db_file or "").strip()
    kunci_bersih = (db_key or "").strip()
    if not file_bersih:
        return False, "Lokasi file arkas.db belum diisi."
    if not os.path.isfile(file_bersih):
        return False, f"File arkas.db tidak ditemukan: {file_bersih}"
    if not kunci_bersih:
        return False, "Kunci dekripsi ARKAS (ARKAS_DB_KEY) belum diisi."
    from django.conf import settings

    before = (getattr(settings, "ARKAS_DB_FILE", ""), getattr(settings, "ARKAS_DB_KEY", ""))
    try:
        from .arkas_reader import buka_snapshot

        terapkan_ke_settings(file_bersih, kunci_bersih)
        with buka_snapshot() as snap:
            baris = snap.query(
                "SELECT COUNT(*) AS jumlah FROM kas_umum k JOIN ref_bku b ON b.id_ref_bku = k.id_ref_bku "
                "WHERE ifnull(k.soft_delete,0)=0 AND ifnull(k.parent_id_kas_umum,'')='' "
                "AND b.kode_bku IN ('BNU','BPU')"
            )
            jumlah = baris[0]["jumlah"] if baris else 0
            sekolah = snap.query("SELECT nama FROM mst_sekolah WHERE ifnull(soft_delete,0)=0 LIMIT 1")
            nama = (sekolah[0].get("nama") if sekolah else "") or ""
        info = f"Snapshot ARKAS berhasil dibaca ({jumlah} transaksi)"
        if nama:
            info += f" - {nama}"
        return True, info
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)
    finally:
        terapkan_ke_settings(before[0], before[1])
