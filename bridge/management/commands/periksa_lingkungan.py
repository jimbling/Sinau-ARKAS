"""Periksa kesiapan lingkungan ARKAS Bridge di komputer ini.

Hanya MEMERIKSA (read-only): tidak menulis ke ARKAS, tidak mengubah database.
Contoh:
    .venv\\Scripts\\python.exe manage.py periksa_lingkungan
"""
from __future__ import annotations

import importlib
import os
import platform
import shutil
import sys
import tempfile
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

OK = "[ OK ]"
WARN = "[PERINGATAN]"
FAIL = "[GAGAL]"

BROWSER_KANDIDAT = {
    "msedge": [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ],
    "chrome": [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    ],
}


class Command(BaseCommand):
    help = "Periksa kesiapan lingkungan (Python, .env, PostgreSQL, ARKAS, SQLCipher, browser PDF)."

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.gagal = 0
        self.peringatan = 0

    # -- util keluaran -----------------------------------------------------
    def lapor(self, status: str, judul: str, detail: str = "") -> None:
        if status == FAIL:
            self.gagal += 1
        elif status == WARN:
            self.peringatan += 1
        baris = f"{status:13s} {judul}"
        if detail:
            baris += f" - {detail}"
        self.stdout.write(baris)

    # -- pemeriksaan -------------------------------------------------------
    def cek_python(self) -> None:
        v = sys.version_info
        arsitektur = platform.architecture()[0]
        self.lapor(OK, "Python", f"{platform.python_version()} ({arsitektur})")
        if v < (3, 13):
            self.lapor(FAIL, "Versi Python", "butuh Python 3.13 atau lebih baru (64-bit); 3.14 juga didukung")
        elif arsitektur != "64bit":
            self.lapor(FAIL, "Arsitektur Python", "butuh Python 64-bit; pasang ulang Python 3.13+ 64-bit")

    def cek_env(self) -> None:
        env_path = Path(settings.BASE_DIR) / ".env"
        if not env_path.is_file():
            self.lapor(FAIL, "File .env", "belum ada; salin .env.example menjadi .env lalu isi nilainya")
            return
        self.lapor(OK, "File .env", str(env_path))

        secret = getattr(settings, "SECRET_KEY", "") or ""
        contoh = {"ganti-dengan-string-acak-panjang", "dev-insecure-secret-key-change-me"}
        if not secret or secret in contoh or secret.startswith("django-insecure"):
            self.lapor(FAIL, "DJANGO_SECRET_KEY", "masih kosong/contoh; isi string acak panjang di .env")
        else:
            self.lapor(OK, "DJANGO_SECRET_KEY", "terisi")

        db_pass = getattr(settings, "DATABASES", {}).get("default", {}).get("PASSWORD", "") or ""
        if not db_pass or db_pass.startswith("ISI_"):
            self.lapor(FAIL, "DB_PASSWORD", "belum diisi di .env")
        else:
            self.lapor(OK, "DB_PASSWORD", "terisi (tidak ditampilkan)")

        kunci = getattr(settings, "ARKAS_DB_KEY", "") or os.environ.get("ARKAS_DB_KEY", "")
        if not kunci:
            self.lapor(FAIL, "ARKAS_DB_KEY", "belum diisi di .env; tanpa ini DB ARKAS tidak bisa didekripsi")
        else:
            self.lapor(OK, "ARKAS_DB_KEY", "terisi (tidak ditampilkan)")

        if getattr(settings, "DEBUG", False):
            self.lapor(WARN, "DJANGO_DEBUG", "masih aktif; sebaiknya DJANGO_DEBUG=0 untuk pemakaian normal")

    def cek_paket(self) -> None:
        for nama in ("django", "psycopg", "dotenv", "whitenoise", "waitress", "playwright"):
            try:
                mod = importlib.import_module(nama)
                versi = getattr(mod, "__version__", "")
                self.lapor(OK, f"Paket {nama}", versi)
            except Exception as exc:  # noqa: BLE001
                self.lapor(FAIL, f"Paket {nama}", f"tidak bisa diimpor: {exc}")

    def cek_sqlcipher(self) -> None:
        dll = getattr(settings, "ARKAS_SQLITE_DLL", "") or ""
        if not dll or not os.path.isfile(dll):
            self.lapor(FAIL, "sqlite3.dll (SQLCipher)", "tidak ditemukan di vendor/sqlite3.dll maupun folder ARKAS")
            return
        try:
            from bridge.arkas_reader import _sqlite

            _sqlite()
            self.lapor(OK, "sqlite3.dll (SQLCipher)", dll)
        except Exception as exc:  # noqa: BLE001
            self.lapor(FAIL, "sqlite3.dll (SQLCipher)", f"gagal dimuat: {exc}")

    def cek_postgres(self) -> None:
        try:
            connection.ensure_connection()
            with connection.cursor() as cur:
                cur.execute("SHOW server_version")
                pg_ver = cur.fetchone()[0]
            self.lapor(OK, "PostgreSQL", f"tersambung ke {settings.DATABASES['default'].get('NAME')} (server {pg_ver})")
        except Exception as exc:  # noqa: BLE001
            self.lapor(
                FAIL,
                "PostgreSQL",
                f"tidak tersambung: {exc}. Pastikan service PostgreSQL berjalan dan DB/role sudah dibuat.",
            )
            return

        try:
            executor = MigrationExecutor(connection)
            plan = executor.migration_plan(executor.loader.graph.leaf_nodes())
            if plan:
                self.lapor(WARN, "Migrasi Django", f"{len(plan)} migrasi belum diterapkan; jalankan: manage.py migrate")
            else:
                self.lapor(OK, "Migrasi Django", "semua sudah diterapkan")
        except Exception as exc:  # noqa: BLE001
            self.lapor(WARN, "Migrasi Django", f"tidak dapat diperiksa: {exc}")

        try:
            from django.contrib.auth import get_user_model

            jumlah = get_user_model().objects.count()
            if jumlah:
                self.lapor(OK, "Akun pengguna", f"{jumlah} akun terdaftar")
            else:
                self.lapor(WARN, "Akun pengguna", "belum ada akun; buat dengan: manage.py buat_pengguna --username admin --nama Admin --peran admin")
        except Exception as exc:  # noqa: BLE001
            self.lapor(WARN, "Akun pengguna", f"tidak dapat diperiksa: {exc}")

    def cek_arkas(self) -> None:
        path = getattr(settings, "ARKAS_DB_FILE", "") or ""
        if not path or not os.path.isfile(path):
            self.lapor(
                FAIL,
                "Database ARKAS",
                f"tidak ditemukan di {path or '(belum diatur)'}; jalankan ARKAS sekali atau atur ARKAS_DB_DIR/ARKAS_DB_FILE di .env",
            )
            return
        stat = os.stat(path)
        self.lapor(OK, "Database ARKAS", f"{path} ({stat.st_size / 1024 / 1024:.1f} MB)")

        for suffix in ("-wal", "-shm"):
            if os.path.isfile(path + suffix):
                self.lapor(OK, f"Berkas {suffix}", "ada (akan ikut disalin saat snapshot)")

        try:
            from bridge.arkas_reader import buka_snapshot

            with buka_snapshot(path) as snap:
                jml_anggaran = snap.query("SELECT COUNT(*) AS n FROM anggaran WHERE ifnull(soft_delete,0)=0")[0]["n"]
                jml_trx = snap.query(
                    "SELECT COUNT(*) AS n FROM kas_umum WHERE ifnull(soft_delete,0)=0 "
                    "AND ifnull(parent_id_kas_umum,'')=''"
                )[0]["n"]
                tahun = snap.query(
                    "SELECT ifnull(max(tahun_anggaran),'-') AS t FROM anggaran WHERE ifnull(soft_delete,0)=0"
                )[0]["t"]
            self.lapor(
                OK,
                "Snapshot ARKAS",
                f"berhasil didekripsi & dibaca: {jml_anggaran} versi anggaran, {jml_trx} transaksi, tahun terbaru {tahun}",
            )
        except Exception as exc:  # noqa: BLE001
            self.lapor(
                FAIL,
                "Snapshot ARKAS",
                f"gagal dibaca: {exc}. Periksa ARKAS_DB_KEY dan pastikan ARKAS tidak sedang mengunci file.",
            )

    def cek_folder(self) -> None:
        tmp = Path(getattr(settings, "SNAPSHOT_TMP_DIR", tempfile.gettempdir()))
        try:
            tmp.mkdir(parents=True, exist_ok=True)
            p = tmp / ".tulis_uji"
            p.write_text("ok", encoding="utf-8")
            p.unlink()
            self.lapor(OK, "Folder snapshot", f"{tmp} dapat ditulis")
        except Exception as exc:  # noqa: BLE001
            self.lapor(FAIL, "Folder snapshot", f"{tmp} tidak dapat ditulis: {exc}")

    def cek_browser(self) -> None:
        channel = (getattr(settings, "BEND26_BROWSER_CHANNEL", "") or "").strip()
        if not channel:
            self.lapor(OK, "Browser PDF BEND26", "otomatis (channel kosong); butuh browser Playwright/Edge")
            return
        kandidat = BROWSER_KANDIDAT.get(channel, [])
        found = next((k for k in kandidat if os.path.isfile(k)), None) or shutil.which(channel)
        if found:
            self.lapor(OK, "Browser PDF BEND26", f"{channel} ditemukan: {found}")
        else:
            self.lapor(
                WARN,
                "Browser PDF BEND26",
                f"{channel} tidak ditemukan; tombol Pratinjau > Cetak > Simpan sebagai PDF tetap bisa dipakai",
            )

    # -- utama -------------------------------------------------------------
    def handle(self, *args, **options):
        self.stdout.write("ARKAS Bridge - pemeriksaan lingkungan (read-only)\n")
        self.cek_python()
        self.cek_env()
        self.cek_paket()
        self.cek_sqlcipher()
        self.cek_postgres()
        self.cek_arkas()
        self.cek_folder()
        self.cek_browser()
        self.stdout.write("")
        if self.gagal:
            self.stdout.write(
                self.style.ERROR(f"HASIL: {self.gagal} pemeriksaan GAGAL, {self.peringatan} peringatan. Perbaiki dulu sebelum menjalankan aplikasi.")
            )
            sys.exit(1)
        elif self.peringatan:
            self.stdout.write(
                self.style.WARNING(f"HASIL: siap dengan {self.peringatan} peringatan. Aplikasi tetap bisa dijalankan.")
            )
        else:
            self.stdout.write(self.style.SUCCESS("HASIL: lingkungan siap. Jalankan jalankan.bat lalu buka http://127.0.0.1:8000"))
