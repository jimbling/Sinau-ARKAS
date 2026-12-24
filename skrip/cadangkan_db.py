"""Cadangkan database PostgreSQL arkas_bridge ke folder backup/.

Pemakaian:
    .venv\\Scripts\\python.exe skrip\\cadangkan_db.py
    .venv\\Scripts\\python.exe skrip\\cadangkan_db.py --folder D:\\backup-arkas

Hanya membaca kredensial dari .env (tidak pernah mencetak password).
Database ARKAS tidak pernah disentuh.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from dotenv import dotenv_values  # noqa: E402


def cari_pg_dump() -> str | None:
    for nama in ("pg_dump.exe", "pg_dump"):
        found = shutil.which(nama)
        if found:
            return found
    kandidat = sorted(Path(r"C:\Program Files\PostgreSQL").glob(r"*\bin\pg_dump.exe"), reverse=True)
    return str(kandidat[0]) if kandidat else None


def main() -> int:
    parser = argparse.ArgumentParser(description="Cadangkan database arkas_bridge (pg_dump format custom).")
    parser.add_argument("--folder", default=str(BASE_DIR / "backup"), help="Folder tujuan file .dump")
    parser.add_argument("--simpan", type=int, default=14, help="Jumlah file cadangan terbaru yang dipertahankan (0 = semua).")
    args = parser.parse_args()

    env = dotenv_values(BASE_DIR / ".env")
    pg_dump = cari_pg_dump()
    if not pg_dump:
        print("pg_dump.exe tidak ditemukan. Pastikan PostgreSQL 17 terpasang.", file=sys.stderr)
        return 1

    folder = Path(args.folder)
    folder.mkdir(parents=True, exist_ok=True)
    cap = datetime.now().strftime("%Y%m%d_%H%M%S")
    tujuan = folder / f"arkas_bridge_{cap}.dump"

    proses_env = os.environ.copy()
    proses_env["PGPASSWORD"] = env.get("DB_PASSWORD", "") or ""
    perintah = [
        pg_dump,
        "-h", env.get("DB_HOST", "127.0.0.1") or "127.0.0.1",
        "-p", str(env.get("DB_PORT", "5432") or "5432"),
        "-U", env.get("DB_USER", "arkas_bridge") or "arkas_bridge",
        "-d", env.get("DB_NAME", "arkas_bridge") or "arkas_bridge",
        "--format=custom",
        "--no-owner",
        "--no-privileges",
        "--file", str(tujuan),
    ]
    hasil = subprocess.run(perintah, env=proses_env, capture_output=True, text=True)
    if hasil.returncode != 0:
        print("Gagal mencadangkan:", (hasil.stderr or hasil.stdout).strip(), file=sys.stderr)
        return hasil.returncode

    ukuran = tujuan.stat().st_size
    print(f"Cadangan tersimpan: {tujuan} ({ukuran / 1024:.1f} KB)")

    if args.simpan and args.simpan > 0:
        cadangan = sorted(folder.glob("arkas_bridge_*.dump"), key=lambda p: p.stat().st_mtime, reverse=True)
        for lama in cadangan[args.simpan:]:
            lama.unlink(missing_ok=True)
            print(f"Cadangan lama dihapus: {lama.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
