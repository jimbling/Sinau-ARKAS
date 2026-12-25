"""Pembaca snapshot database ARKAS (SQLite terenkripsi format SQLCipher) secara aman.

Prinsip keamanan:
  * Database ARKAS TIDAK PERNAH dibuka langsung untuk ditulis.
  * Aplikasi menyalin `arkas.db` (+ `arkas.db-wal` dan `arkas.db-shm` bila ada)
    ke folder sementara milik proyek, lalu membuka SALINAN tersebut dengan
    sqlite3.dll SQLite3 Multiple Ciphers (kompatibel format SQLCipher; read-only).
  * Folder instalasi ARKAS tidak pernah disentuh sama sekali.
"""
from __future__ import annotations

import ctypes
import hashlib
import os
import shutil
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from django.conf import settings

SQLITE_OK = 0
SQLITE_ROW = 100
SQLITE_DONE = 101

SQLITE_INTEGER = 1
SQLITE_FLOAT = 2
SQLITE_TEXT = 3
SQLITE_BLOB = 4
SQLITE_NULL = 5

SQLITE_OPEN_READWRITE = 0x00000002  # hanya dipakai pada SALINAN di folder sementara


class ArkasError(Exception):
    """Kesalahan umum saat membaca ARKAS."""


class ArkasTidakDitemukan(ArkasError):
    pass


class ArkasDekripsiGagal(ArkasError):
    pass


class _Sqlite:
    """Pembungkus minimal sqlite3.dll (SQLite3 Multiple Ciphers) via ctypes."""

    def __init__(self, dll_path: str):
        self.dll_path = dll_path
        dll_dir = os.path.dirname(dll_path)
        if hasattr(os, "add_dll_directory"):
            try:
                self._dll_dir_handle = os.add_dll_directory(dll_dir)
            except OSError:
                self._dll_dir_handle = None
        lib = ctypes.CDLL(dll_path)
        self.lib = lib

        lib.sqlite3_open_v2.argtypes = [ctypes.c_char_p, ctypes.POINTER(ctypes.c_void_p), ctypes.c_int, ctypes.c_char_p]
        lib.sqlite3_open_v2.restype = ctypes.c_int
        lib.sqlite3_close.argtypes = [ctypes.c_void_p]
        lib.sqlite3_close.restype = ctypes.c_int
        lib.sqlite3_errmsg.argtypes = [ctypes.c_void_p]
        lib.sqlite3_errmsg.restype = ctypes.c_char_p
        lib.sqlite3_key.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        lib.sqlite3_key.restype = ctypes.c_int
        lib.sqlite3_exec.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_char_p)]
        lib.sqlite3_exec.restype = ctypes.c_int
        lib.sqlite3_free.argtypes = [ctypes.c_void_p]
        lib.sqlite3_free.restype = None
        lib.sqlite3_prepare_v2.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_char_p)]
        lib.sqlite3_prepare_v2.restype = ctypes.c_int
        lib.sqlite3_step.argtypes = [ctypes.c_void_p]
        lib.sqlite3_step.restype = ctypes.c_int
        lib.sqlite3_finalize.argtypes = [ctypes.c_void_p]
        lib.sqlite3_finalize.restype = ctypes.c_int
        lib.sqlite3_column_count.argtypes = [ctypes.c_void_p]
        lib.sqlite3_column_count.restype = ctypes.c_int
        lib.sqlite3_column_name.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.sqlite3_column_name.restype = ctypes.c_char_p
        lib.sqlite3_column_type.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.sqlite3_column_type.restype = ctypes.c_int
        lib.sqlite3_column_int64.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.sqlite3_column_int64.restype = ctypes.c_int64
        lib.sqlite3_column_double.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.sqlite3_column_double.restype = ctypes.c_double
        lib.sqlite3_column_text.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.sqlite3_column_text.restype = ctypes.c_void_p
        lib.sqlite3_column_bytes.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.sqlite3_column_bytes.restype = ctypes.c_int
        lib.sqlite3_column_blob.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.sqlite3_column_blob.restype = ctypes.c_void_p

    # -- helper internal ----------------------------------------------------
    def _errmsg(self, db) -> str:
        msg = self.lib.sqlite3_errmsg(db)
        return msg.decode("utf-8", "replace") if msg else "kesalahan tidak diketahui"

    def exec(self, db, sql: str) -> None:
        err = ctypes.c_char_p()
        rc = self.lib.sqlite3_exec(db, sql.encode("utf-8"), None, None, ctypes.byref(err))
        if rc != SQLITE_OK:
            pesan = (err.value or self._errmsg(db).encode()).decode("utf-8", "replace")
            if err.value:
                self.lib.sqlite3_free(ctypes.cast(err, ctypes.c_void_p))
            raise ArkasError(f"SQL gagal: {pesan}")

    def query(self, db, sql: str) -> list[dict[str, Any]]:
        stmt = ctypes.c_void_p()
        rc = self.lib.sqlite3_prepare_v2(db, sql.encode("utf-8"), -1, ctypes.byref(stmt), None)
        if rc != SQLITE_OK:
            raise ArkasError(f"Prepare gagal: {self._errmsg(db)}")
        try:
            jumlah = self.lib.sqlite3_column_count(stmt)
            kolom = []
            for i in range(jumlah):
                nama = self.lib.sqlite3_column_name(stmt, i)
                kolom.append(nama.decode("utf-8", "replace") if nama else f"kolom{i}")
            hasil: list[dict[str, Any]] = []
            while True:
                rc = self.lib.sqlite3_step(stmt)
                if rc == SQLITE_ROW:
                    baris: dict[str, Any] = {}
                    for i in range(jumlah):
                        tipe = self.lib.sqlite3_column_type(stmt, i)
                        if tipe == SQLITE_NULL:
                            nilai = None
                        elif tipe == SQLITE_INTEGER:
                            nilai = self.lib.sqlite3_column_int64(stmt, i)
                        elif tipe == SQLITE_FLOAT:
                            nilai = self.lib.sqlite3_column_double(stmt, i)
                        elif tipe == SQLITE_BLOB:
                            ptr = self.lib.sqlite3_column_blob(stmt, i)
                            n = self.lib.sqlite3_column_bytes(stmt, i)
                            nilai = ctypes.string_at(ptr, n) if ptr and n else b""
                        else:
                            ptr = self.lib.sqlite3_column_text(stmt, i)
                            n = self.lib.sqlite3_column_bytes(stmt, i)
                            nilai = ctypes.string_at(ptr, n).decode("utf-8", "replace") if ptr and n else ""
                        baris[kolom[i]] = nilai
                    hasil.append(baris)
                elif rc == SQLITE_DONE:
                    break
                else:
                    raise ArkasError(f"Query gagal: {self._errmsg(db)}")
            return hasil
        finally:
            self.lib.sqlite3_finalize(stmt)


_SQLITE_CACHE: dict[str, _Sqlite] = {}


def _sqlite() -> _Sqlite:
    dll_path = getattr(settings, "ARKAS_SQLITE_DLL", "") or ""
    if not dll_path or not os.path.isfile(dll_path):
        raise ArkasError(
            "sqlite3.dll (SQLCipher) tidak ditemukan. Letakkan di folder vendor/sqlite3.dll "
            "atau atur ARKAS_SQLITE_DLL di .env."
        )
    kunci = os.path.normcase(os.path.abspath(dll_path))
    if kunci not in _SQLITE_CACHE:
        _SQLITE_CACHE[kunci] = _Sqlite(dll_path)
    return _SQLITE_CACHE[kunci]


def _db_key() -> bytes:
    key = getattr(settings, "ARKAS_DB_KEY", "") or os.environ.get("ARKAS_DB_KEY", "")
    if not key:
        raise ArkasDekripsiGagal("ARKAS_DB_KEY belum diatur di .env.")
    return key.encode("utf-8")


def arkas_source_path() -> str:
    path = getattr(settings, "ARKAS_DB_FILE", "") or ""
    return path


def _copy_with_retry(src: str, dst: str, retries: int = 4, delay: float = 0.35) -> None:
    last_err: Exception | None = None
    for _ in range(retries):
        try:
            shutil.copy2(src, dst)
            return
        except PermissionError as exc:  # ARKAS mungkin sedang menulis
            last_err = exc
            time.sleep(delay)
    raise ArkasError(f"Gagal menyalin snapshot {os.path.basename(src)}: {last_err}")


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for blok in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(blok)
    return h.hexdigest()


class SnapshotArkas:
    """Koneksi ke salinan snapshot ARKAS di folder sementara."""

    def __init__(self, source_file: str, temp_dir: str, db_handle, sqlite: _Sqlite, source_hash: str):
        self.source_file = source_file
        self.temp_dir = temp_dir
        self._db = db_handle
        self._sqlite = sqlite
        self.source_hash = source_hash
        self._closed = False

    def query(self, sql: str) -> list[dict[str, Any]]:
        if self._closed:
            raise ArkasError("Snapshot sudah ditutup.")
        return self._sqlite.query(self._db, sql)

    def tutup(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._sqlite.lib.sqlite3_close(self._db)
        finally:
            shutil.rmtree(self.temp_dir, ignore_errors=True)


@contextmanager
def buka_snapshot(source_file: str | None = None):
    """Salin DB ARKAS ke folder sementara lalu buka salinannya (aman, read-only ke sumber)."""
    source = source_file or arkas_source_path()
    if not source or not os.path.isfile(source):
        raise ArkasTidakDitemukan(f"Database ARKAS tidak ditemukan di: {source or '(belum diatur)'}")

    sqlite = _sqlite()
    key = _db_key()

    base_tmp = Path(getattr(settings, "SNAPSHOT_TMP_DIR", tempfile.gettempdir()))
    base_tmp.mkdir(parents=True, exist_ok=True)
    temp_dir = tempfile.mkdtemp(prefix="arkas_snap_", dir=str(base_tmp))
    try:
        salinan = os.path.join(temp_dir, "arkas.db")
        _copy_with_retry(source, salinan)
        for suffix in ("-wal", "-shm"):
            src_extra = source + suffix
            if os.path.isfile(src_extra):
                try:
                    _copy_with_retry(src_extra, salinan + suffix, retries=2)
                except ArkasError:
                    pass
        source_hash = sha256_file(salinan)
        wal_path = salinan + "-wal"
        if os.path.isfile(wal_path):
            source_hash = hashlib.sha256((source_hash + sha256_file(wal_path)).encode()).hexdigest()

        db = ctypes.c_void_p()
        rc = sqlite.lib.sqlite3_open_v2(salinan.encode("utf-8"), ctypes.byref(db), SQLITE_OPEN_READWRITE, None)
        if rc != SQLITE_OK:
            pesan = sqlite._errmsg(db) if db.value else "tidak dapat membuka salinan"
            if db.value:
                sqlite.lib.sqlite3_close(db)
            raise ArkasError(f"Gagal membuka snapshot ARKAS: {pesan}")

        try:
            sqlite.exec(db, "PRAGMA cipher='sqlcipher'")
            sqlite.exec(db, "PRAGMA legacy=4")
            sqlite.exec(db, "PRAGMA busy_timeout=3000")
            rc_key = sqlite.lib.sqlite3_key(db, key, len(key))
            if rc_key != SQLITE_OK:
                raise ArkasDekripsiGagal("sqlite3_key gagal.")
            # Uji dekripsi: query ringan ke sqlite_master.
            try:
                sqlite.query(db, "SELECT count(*) AS n FROM sqlite_master")
            except ArkasError as exc:
                raise ArkasDekripsiGagal(
                    "Database ARKAS tidak dapat didekripsi. Periksa ARKAS_DB_KEY / versi ARKAS."
                ) from exc
        except Exception:
            sqlite.lib.sqlite3_close(db)
            raise

        snap = SnapshotArkas(source, temp_dir, db, sqlite, source_hash)
        try:
            yield snap
        finally:
            snap.tutup()
    except Exception:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise
