"""Launcher desktop ARKAS Bridge (mode terpasang / portable).

Menjalankan PostgreSQL portable, menyiapkan database secara otomatis,
menjalankan migrasi, menyalakan server Waitress di 127.0.0.1 (default port
2667), membuka browser, serta menyediakan ikon tray untuk membuka aplikasi,
mencadangkan database, dan keluar dengan rapi.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import logging
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime
from pathlib import Path

APP_NAME = "ARKAS Bridge"
APP_VERSION = "1.0.0"
MUTEX_NAME = "Local\\ARKASBridge_SingleInstance_v1"
CREATE_NO_WINDOW = 0x08000000

if not getattr(sys, "frozen", False):
    _ROOT = Path(__file__).resolve().parent
    if str(_ROOT) not in sys.path:
        sys.path.insert(0, str(_ROOT))


def _resource_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent


def _app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


RESOURCE_DIR = _resource_dir()
APP_DIR = _app_dir()


def _siapkan_env_awal() -> tuple[Path, Path]:
    """Tentukan folder data & config sebelum mengimpor modul aplikasi."""
    data_env = os.environ.get("ARKAS_BRIDGE_DATA_DIR")
    if data_env:
        data_dir = Path(data_env)
    elif (APP_DIR / "portable.mode").is_file() or os.environ.get("ARKAS_BRIDGE_PORTABLE") == "1":
        data_dir = APP_DIR / "data"
    elif getattr(sys, "frozen", False):
        data_dir = Path(os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or Path.home()) / "ARKAS Bridge"
    else:
        data_dir = APP_DIR / "data-dev"
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "logs").mkdir(parents=True, exist_ok=True)
    config_path = Path(os.environ.get("ARKAS_BRIDGE_CONFIG") or (data_dir / "config.json"))
    os.environ["ARKAS_BRIDGE_DATA_DIR"] = str(data_dir)
    os.environ["ARKAS_BRIDGE_CONFIG"] = str(config_path)
    os.environ["ARKAS_BRIDGE_PACKAGED"] = "1"
    return data_dir, config_path


DATA_DIR, CONFIG_PATH = _siapkan_env_awal()


def _lampirkan_konsol_induk() -> bool:
    """Untuk mode CLI (--version/--selftest/--backup) pada exe windowed.

    Exe windowed tidak punya konsol sendiri. Bila dijalankan dari cmd/PowerShell,
    lampirkan output ke konsol induk agar hasil diagnostik terlihat.
    """
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return False
    if not any(arg in sys.argv[1:] for arg in ("--version", "--selftest", "--backup")):
        return False
    try:
        if not ctypes.windll.kernel32.AttachConsole(-1):
            return False
        sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)  # noqa: SIM115
        sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)  # noqa: SIM115
        return True
    except Exception:  # noqa: BLE001
        return False


if sys.stdout is None or sys.stderr is None:
    if not _lampirkan_konsol_induk():
        _log_stream = open(DATA_DIR / "logs" / "launcher-console.log", "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = _log_stream
        if sys.stderr is None:
            sys.stderr = _log_stream

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s %(name)s: %(message)s",
    handlers=[logging.FileHandler(DATA_DIR / "logs" / "launcher.log", encoding="utf-8")],
)
log = logging.getLogger("arkas.launcher")

from bridge import runtime_config  # noqa: E402


# ---------------------------------------------------------------------------
# Konfigurasi & port
# ---------------------------------------------------------------------------
def _config_default() -> dict:
    appdata = os.environ.get("APPDATA") or str(Path.home())
    return {
        "schema": 1,
        "secret_key": secrets.token_urlsafe(48),
        "db_name": "arkas_bridge",
        "db_user": "arkas_bridge",
        "db_password": secrets.token_urlsafe(24),
        "db_host": "127.0.0.1",
        "db_port": runtime_config.PORT_DB_UTAMA,
        "web_port": runtime_config.PORT_WEB_UTAMA,
        "arkas_db_file": os.path.join(appdata, "Arkas", "arkas.db"),
        "arkas_db_key": "",
        "browser_channel": "msedge",
        "installed_version": APP_VERSION,
    }


def muat_atau_buat_config() -> tuple[dict, bool]:
    baru = False
    data: dict = {}
    if CONFIG_PATH.is_file():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            log.exception("config.json rusak, dibuat ulang")
            data = {}
    else:
        baru = True
    default = _config_default()
    berubah = baru
    for kunci, nilai in default.items():
        if kunci not in data or data[kunci] in (None, ""):
            if kunci == "arkas_db_key" and kunci in data:
                continue
            data[kunci] = nilai
            berubah = True
    if berubah:
        _tulis_config(data)
    return data, baru


def _tulis_config(cfg: dict) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.replace(tmp, CONFIG_PATH)
    finally:
        tmp.unlink(missing_ok=True)


def _port_bebas(port: int) -> bool:
    if not port or not (1 <= int(port) <= 65535):
        return False
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        s.bind(("127.0.0.1", int(port)))
        return True
    except OSError:
        return False
    finally:
        s.close()


def pilih_port(preferred: int, utama: int, rentang: tuple[int, int], hindari: set[int] | None = None) -> int:
    hindari = hindari or set()
    kandidat: list[int] = []
    for p in [preferred, utama, *range(rentang[0], rentang[1] + 1)]:
        if p and p not in kandidat:
            kandidat.append(int(p))
    for p in kandidat:
        if p in hindari:
            continue
        if _port_bebas(p):
            return p
    # Ambil port ephemeral dari OS sebagai cadangan terakhir.
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])
    finally:
        s.close()


def siapkan_port(cfg: dict, pg_berjalan: bool = False, pilih_web: bool = True) -> tuple[dict, bool]:
    berubah = False
    db_lama = int(cfg.get("db_port") or runtime_config.PORT_DB_UTAMA)
    web_lama = int(cfg.get("web_port") or runtime_config.PORT_WEB_UTAMA)
    if pilih_web:
        web_baru = pilih_port(
            web_lama,
            runtime_config.PORT_WEB_UTAMA,
            runtime_config.PORT_WEB_RENTANG,
            hindari={db_lama} if pg_berjalan else None,
        )
        if web_baru != web_lama:
            log.warning("Port web %s sedang dipakai; beralih ke %s", web_lama, web_baru)
            cfg["web_port"] = web_baru
            berubah = True
    if not pg_berjalan:
        db_baru = pilih_port(
            db_lama,
            runtime_config.PORT_DB_UTAMA,
            runtime_config.PORT_DB_RENTANG,
            hindari={int(cfg["web_port"])},
        )
        if db_baru != db_lama:
            log.warning("Port PostgreSQL %s sedang dipakai; beralih ke %s", db_lama, db_baru)
            cfg["db_port"] = db_baru
            berubah = True
    if berubah:
        _tulis_config(cfg)
    return cfg, berubah


# ---------------------------------------------------------------------------
# PostgreSQL portable
# ---------------------------------------------------------------------------
def _pg_bin() -> Path:
    kandidat = []
    if os.environ.get("ARKAS_BRIDGE_PGSQL_DIR"):
        kandidat.append(Path(os.environ["ARKAS_BRIDGE_PGSQL_DIR"]) / "bin")
    kandidat.extend([RESOURCE_DIR / "pgsql" / "bin", APP_DIR / "pgsql" / "bin"])
    for p in kandidat:
        if (p / "pg_ctl.exe").is_file():
            return p
    raise RuntimeError(f"PostgreSQL portable tidak ditemukan (dicari di {kandidat[0]}).")


def _jalankan(perintah: list[str], timeout: int = 120, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        perintah,
        capture_output=True,
        timeout=timeout,
        env=env,
        creationflags=CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    )


def _keluaran(hasil: subprocess.CompletedProcess) -> str:
    gabung = b"\n".join(x for x in (hasil.stdout, hasil.stderr) if x)
    for enc in ("utf-8", "mbcs", "cp1252"):
        try:
            return gabung.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return gabung.decode("utf-8", "replace")


def _pg_running(pgdata: Path, pg_bin: Path) -> bool:
    if not (pgdata / "PG_VERSION").is_file():
        return False
    try:
        hasil = _jalankan([str(pg_bin / "pg_ctl.exe"), "status", "-D", str(pgdata)], timeout=15)
        return hasil.returncode == 0
    except Exception:  # noqa: BLE001
        return False


def inisialisasi_postgres(cfg: dict, pg_bin: Path, pgdata: Path) -> None:
    if (pgdata / "PG_VERSION").is_file():
        return
    log.info("Inisialisasi PostgreSQL portable di %s", pgdata)
    pgdata.parent.mkdir(parents=True, exist_ok=True)
    tmp_pass = DATA_DIR / "logs" / "pg_init_pass.tmp"
    tmp_pass.write_text(cfg["db_password"], encoding="utf-8")
    try:
        hasil = _jalankan(
            [
                str(pg_bin / "initdb.exe"),
                "-D",
                str(pgdata),
                "-U",
                "postgres",
                "--pwfile",
                str(tmp_pass),
                "--auth-local=scram-sha-256",
                "--auth-host=scram-sha-256",
                "--encoding=UTF8",
                "--locale=C",
                "--no-instructions",
            ],
            timeout=180,
        )
    finally:
        tmp_pass.unlink(missing_ok=True)
    if hasil.returncode != 0:
        raise RuntimeError("initdb gagal:\n" + _keluaran(hasil))
    # Pastikan hanya loopback yang didengarkan.
    hba = pgdata / "pg_hba.conf"
    if hba.is_file():
        isi = hba.read_text(encoding="utf-8", errors="replace")
        if "host    all             all             127.0.0.1/32" not in isi:
            with hba.open("a", encoding="utf-8") as fh:
                fh.write("\nhost    all             all             127.0.0.1/32            scram-sha-256\n")


def jalankan_postgres(cfg: dict, pg_bin: Path, pgdata: Path) -> None:
    if _pg_running(pgdata, pg_bin):
        return
    log.info("Menyalakan PostgreSQL portable port %s", cfg["db_port"])
    logfile = DATA_DIR / "logs" / "postgres.log"
    opsi = f'-p {int(cfg["db_port"])} -h 127.0.0.1 -c listen_addresses=127.0.0.1'
    # Penting: jangan memakai PIPE untuk pg_ctl start. Proses postgres.exe yang
    # di-spawn mewarisi handle pipe sehingga subprocess.run bisa menggantung.
    hasil = subprocess.run(
        [
            str(pg_bin / "pg_ctl.exe"),
            "start",
            "-D",
            str(pgdata),
            "-l",
            str(logfile),
            "-o",
            opsi,
            "-w",
            "-t",
            "60",
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=90,
        creationflags=CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    )
    if hasil.returncode != 0:
        isi_log = ""
        try:
            isi_log = logfile.read_text(encoding="utf-8", errors="replace")[-2000:]
        except OSError:
            pass
        raise RuntimeError(f"Gagal menyalakan PostgreSQL (kode {hasil.returncode}).\n{isi_log}")


def hentikan_postgres(pg_bin: Path, pgdata: Path) -> None:
    try:
        if _pg_running(pgdata, pg_bin):
            log.info("Menghentikan PostgreSQL portable")
            _jalankan([str(pg_bin / "pg_ctl.exe"), "stop", "-D", str(pgdata), "-m", "fast", "-w", "-t", "30"], timeout=45)
    except Exception:  # noqa: BLE001
        log.exception("Gagal menghentikan PostgreSQL")


def pastikan_role_database(cfg: dict) -> None:
    import psycopg
    from psycopg import sql

    conninfo = {
        "host": cfg["db_host"],
        "port": int(cfg["db_port"]),
        "user": "postgres",
        "password": cfg["db_password"],
        "dbname": "postgres",
        "connect_timeout": 5,
    }
    terakhir: Exception | None = None
    for percobaan in range(15):
        try:
            with psycopg.connect(**conninfo, autocommit=True) as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (cfg["db_user"],))
                    if cur.fetchone():
                        cur.execute(
                            sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {}").format(
                                sql.Identifier(cfg["db_user"]), sql.Literal(cfg["db_password"])
                            )
                        )
                    else:
                        cur.execute(
                            sql.SQL("CREATE ROLE {} WITH LOGIN PASSWORD {}").format(
                                sql.Identifier(cfg["db_user"]), sql.Literal(cfg["db_password"])
                            )
                        )
                    cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (cfg["db_name"],))
                    if not cur.fetchone():
                        cur.execute(
                            sql.SQL("CREATE DATABASE {} OWNER {} ENCODING 'UTF8'").format(
                                sql.Identifier(cfg["db_name"]), sql.Identifier(cfg["db_user"])
                            )
                        )
            return
        except Exception as exc:  # noqa: BLE001
            terakhir = exc
            time.sleep(0.5)
    raise RuntimeError(f"Gagal menyiapkan role/database PostgreSQL: {terakhir}")


def env_django(cfg: dict) -> None:
    os.environ.update(
        {
            "DJANGO_SETTINGS_MODULE": "config.settings",
            "DJANGO_SECRET_KEY": str(cfg["secret_key"]),
            "DJANGO_DEBUG": "0",
            "DJANGO_ALLOWED_HOSTS": "127.0.0.1,localhost",
            "DB_NAME": str(cfg["db_name"]),
            "DB_USER": str(cfg["db_user"]),
            "DB_PASSWORD": str(cfg["db_password"]),
            "DB_HOST": str(cfg["db_host"]),
            "DB_PORT": str(int(cfg["db_port"])),
            "ARKAS_DB_FILE": str(cfg.get("arkas_db_file") or ""),
            "ARKAS_DB_DIR": str(Path(str(cfg.get("arkas_db_file") or "")).parent),
            "ARKAS_DB_KEY": str(cfg.get("arkas_db_key") or ""),
            "BEND26_BROWSER_CHANNEL": str(cfg.get("browser_channel") or "msedge"),
        }
    )


def siapkan_django(cfg: dict) -> None:
    env_django(cfg)
    import django

    django.setup()
    from django.core.management import call_command

    log.info("Menjalankan migrasi database...")
    import contextlib
    import io

    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        call_command("migrate", interactive=False, verbosity=0)
        call_command("seed_kelompok", verbosity=0)
    log.info("Database siap.")


# ---------------------------------------------------------------------------
# Pencadangan
# ---------------------------------------------------------------------------
def cadangkan_database(cfg: dict, pg_bin: Path | None = None) -> Path:
    pg_bin = pg_bin or _pg_bin()
    folder = DATA_DIR / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    nama = folder / f"arkas_bridge_{datetime.now().strftime('%Y%m%d_%H%M%S')}.dump"
    env = os.environ.copy()
    env["PGPASSWORD"] = str(cfg["db_password"])
    hasil = _jalankan(
        [
            str(pg_bin / "pg_dump.exe"),
            "-h",
            str(cfg["db_host"]),
            "-p",
            str(int(cfg["db_port"])),
            "-U",
            str(cfg["db_user"]),
            "-d",
            str(cfg["db_name"]),
            "--format=custom",
            "--no-owner",
            "--no-privileges",
            "--file",
            str(nama),
        ],
        timeout=120,
        env=env,
    )
    if hasil.returncode != 0:
        raise RuntimeError("pg_dump gagal:\n" + _keluaran(hasil))
    for lama in sorted(folder.glob("arkas_bridge_*.dump"), key=lambda p: p.stat().st_mtime, reverse=True)[14:]:
        lama.unlink(missing_ok=True)
    log.info("Cadangan tersimpan: %s", nama)
    return nama


# ---------------------------------------------------------------------------
# Tray & server
# ---------------------------------------------------------------------------
class AplikasiDesktop:
    def __init__(self, cfg: dict, pg_bin: Path, pgdata: Path, web_port: int):
        self.cfg = cfg
        self.pg_bin = pg_bin
        self.pgdata = pgdata
        self.web_port = web_port
        self.url = f"http://127.0.0.1:{web_port}/"
        self.server = None
        self.server_thread: threading.Thread | None = None
        self.berhenti_diminta = threading.Event()
        self.icon = None

    def mulai_server(self) -> None:
        from waitress import create_server
        from config.wsgi import application

        self.server = create_server(application, host="127.0.0.1", port=self.web_port, threads=8)
        self.server_thread = threading.Thread(target=self.server.run, name="waitress", daemon=True)
        self.server_thread.start()
        batas = time.time() + 8
        while time.time() < batas:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(0.3)
            try:
                if s.connect_ex(("127.0.0.1", self.web_port)) == 0:
                    break
            finally:
                s.close()
            time.sleep(0.1)

    def buka_browser(self) -> None:
        try:
            webbrowser.open(self.url)
        except Exception:  # noqa: BLE001
            log.exception("Gagal membuka browser")

    def buka_folder_data(self) -> None:
        try:
            os.startfile(str(DATA_DIR))  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            log.exception("Gagal membuka folder data")

    def buka_log(self) -> None:
        try:
            os.startfile(str(DATA_DIR / "logs"))  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            log.exception("Gagal membuka folder log")

    def buat_cadangan(self, icon=None, item=None) -> None:
        try:
            hasil = cadangkan_database(self.cfg, self.pg_bin)
            if icon is not None:
                try:
                    icon.notify(f"Cadangan tersimpan: {hasil.name}", APP_NAME)
                except Exception:  # noqa: BLE001
                    pass
        except Exception as exc:  # noqa: BLE001
            log.exception("Cadangan gagal")
            if icon is not None:
                try:
                    icon.notify(f"Cadangan gagal: {exc}", APP_NAME)
                except Exception:  # noqa: BLE001
                    pass

    def hentikan(self) -> None:
        if self.berhenti_diminta.is_set():
            return
        self.berhenti_diminta.set()
        log.info("Menghentikan ARKAS Bridge...")
        try:
            if self.server is not None:
                self.server.close()
                try:
                    self.server.task_dispatcher.shutdown(cancel_pending=True, timeout=3)
                except Exception:  # noqa: BLE001
                    pass
        except Exception:  # noqa: BLE001
            log.exception("Gagal menghentikan server")
        hentikan_postgres(self.pg_bin, self.pgdata)
        log.info("ARKAS Bridge berhenti.")

    def keluar(self, icon=None, item=None) -> None:
        self.hentikan()
        if self.icon is not None:
            try:
                self.icon.stop()
            except Exception:  # noqa: BLE001
                pass

    def jalankan(self, buka_browser: bool = True) -> int:
        self.mulai_server()
        if buka_browser:
            self.buka_browser()
        try:
            import pystray
            from PIL import Image, ImageDraw

            img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.rounded_rectangle((2, 2, 62, 62), radius=14, fill=(14, 107, 87, 255))
            d.line([(18, 48), (32, 16), (46, 48)], fill=(255, 255, 255, 255), width=6, joint="curve")
            d.line([(23, 37), (41, 37)], fill=(255, 255, 255, 255), width=5)
            menu = pystray.Menu(
                pystray.MenuItem("Buka ARKAS Bridge", lambda icon, item: self.buka_browser(), default=True),
                pystray.MenuItem("Cadangkan Database", lambda icon, item: threading.Thread(
                    target=self.buat_cadangan, args=(icon, item), daemon=True
                ).start()),
                pystray.MenuItem("Buka Folder Data", lambda icon, item: self.buka_folder_data()),
                pystray.MenuItem("Buka Folder Log", lambda icon, item: self.buka_log()),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Keluar", self.keluar),
            )
            self.icon = pystray.Icon("ARKASBridge", img, f"{APP_NAME} - {self.url}", menu)
            log.info("Server berjalan di %s", self.url)
            self.icon.run()
        except Exception:  # noqa: BLE001
            log.exception("Tray gagal; beralih ke mode konsol")
            try:
                while not self.berhenti_diminta.is_set():
                    time.sleep(0.5)
            except KeyboardInterrupt:
                pass
        finally:
            self.hentikan()
        return 0


def _mutex_diperoleh() -> bool:
    if sys.platform != "win32":
        return True
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
        if not handle:
            return True
        # Simpan handle agar mutex hidup selama proses berjalan.
        _mutex_diperoleh.handle = handle  # type: ignore[attr-defined]
        return ctypes.get_last_error() != 183
    except Exception:  # noqa: BLE001
        return True


def _pesan_error(pesan: str) -> None:
    log.error(pesan)
    if sys.platform == "win32":
        try:
            ctypes.windll.user32.MessageBoxW(None, pesan, f"{APP_NAME} - Gagal", 0x10)
        except Exception:  # noqa: BLE001
            pass


def _buka_instance_yang_ada() -> None:
    cfg = {}
    try:
        if CONFIG_PATH.is_file():
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        cfg = {}
    port = int(cfg.get("web_port") or runtime_config.PORT_WEB_UTAMA)
    try:
        webbrowser.open(f"http://127.0.0.1:{port}/")
    except Exception:  # noqa: BLE001
        pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ARKASBridge", add_help=False)
    parser.add_argument("--autostart", action="store_true", help="Dijalankan otomatis saat Windows mulai (tanpa membuka browser).")
    parser.add_argument("--no-browser", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--backup", action="store_true", help="Cadangkan database lalu keluar.")
    parser.add_argument("--selftest", action="store_true", help="Uji start server lokal lalu berhenti (diagnostik).")
    parser.add_argument("--version", action="store_true", help="Tampilkan versi.")
    args, _ = parser.parse_known_args(argv)

    if args.version:
        print(f"{APP_NAME} {APP_VERSION}")
        return 0

    if not args.backup and not _mutex_diperoleh():
        if not (args.autostart or args.no_browser):
            _buka_instance_yang_ada()
        return 0

    cfg, baru = muat_atau_buat_config()

    try:
        pg_bin = _pg_bin()
        pgdata = DATA_DIR / "pgdata"

        if args.backup:
            were_running = _pg_running(pgdata, pg_bin)
            if not were_running:
                inisialisasi_postgres(cfg, pg_bin, pgdata)
            cfg, _ = siapkan_port(cfg, pg_berjalan=were_running, pilih_web=False)
            if not were_running:
                jalankan_postgres(cfg, pg_bin, pgdata)
            hasil = cadangkan_database(cfg, pg_bin)
            if not were_running:
                hentikan_postgres(pg_bin, pgdata)
            print(str(hasil))
            return 0

        pg_berjalan = _pg_running(pgdata, pg_bin)
        inisialisasi_postgres(cfg, pg_bin, pgdata)
        cfg, _ = siapkan_port(cfg, pg_berjalan=pg_berjalan)
        jalankan_postgres(cfg, pg_bin, pgdata)
        pastikan_role_database(cfg)
        siapkan_django(cfg)

        aplikasi = AplikasiDesktop(cfg, pg_bin, pgdata, int(cfg["web_port"]))
        if args.selftest:
            import urllib.request

            try:
                aplikasi.mulai_server()
                with urllib.request.urlopen(aplikasi.url + "mulai/", timeout=15) as resp:
                    isi = resp.read().decode("utf-8", "replace")
                    if resp.status != 200 or "Persiapan Awal" not in isi:
                        raise RuntimeError(f"Halaman awal tidak sesuai (status {resp.status})")
                log.info("SELFTEST OK: %s (port %s)", aplikasi.url, cfg["web_port"])
                print("SELFTEST OK", aplikasi.url)
                return 0
            finally:
                aplikasi.hentikan()
        buka = not (args.autostart or args.no_browser)
        return aplikasi.jalankan(buka_browser=buka)
    except Exception as exc:  # noqa: BLE001
        log.exception("Aplikasi gagal dijalankan")
        if not args.selftest:
            _pesan_error(f"{APP_NAME} gagal dijalankan:\n\n{exc}\n\nLog: {DATA_DIR / 'logs' / 'launcher.log'}")
        else:
            print(f"GAGAL: {exc}")
        try:
            if "pg_bin" in locals() and "pgdata" in locals():
                hentikan_postgres(pg_bin, pgdata)
        except Exception:  # noqa: BLE001
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
