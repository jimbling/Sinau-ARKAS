"""Pratinjau PDF dokumen RKT/RKAS dan RKJM.

Konversi memakai Microsoft Word (COM melalui PowerShell) bila tersedia, dengan
fallback LibreOffice CLI. PDF di-cache per berkas .docx versi agar pratinjau
berikutnya cepat dan tidak mengubah berkas Word asli.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

from ..models import FileDokumen
from ..penyimpanan import folder_dasar, resolve

log = logging.getLogger("perencanaan.pdf")

JENIS_DOCX = ("RKT_RKAS_DOCX", "RKJM_DOCX")
BATAS_WAKTU_KONVERSI = 240


class PratinjauError(RuntimeError):
    """Gagal menyiapkan pratinjau PDF."""


def berkas_docx_terpilih(dok, versi: int | None = None) -> FileDokumen | None:
    qs = dok.berkas.filter(jenis__in=JENIS_DOCX)
    if versi:
        qs = qs.filter(versi=int(versi))
    return qs.order_by("-versi", "-dibuat_pada", "-pk").first()


def _folder_pratinjau(dok_id: int) -> Path:
    folder = folder_dasar() / "pratinjau" / str(dok_id)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _path_pdf(berkas: FileDokumen) -> Path:
    sidik = (berkas.hash_file or "")[:10] or f"v{berkas.versi}"
    return _folder_pratinjau(berkas.dokumen_id) / f"pratinjau_{berkas.pk}_{sidik}.pdf"


def _skrip_word() -> str:
    return """param(
    [Parameter(Mandatory=$true)][string]$Src,
    [Parameter(Mandatory=$true)][string]$Out
)
$ErrorActionPreference = "Stop"
$word = $null
$doc = $null
try {
    $word = New-Object -ComObject Word.Application
    $word.Visible = $false
    $word.DisplayAlerts = 0
    try { $word.AutomationSecurity = 3 } catch {}
    $doc = $word.Documents.Open($Src, $false, $true)
    $doc.ExportAsFixedFormat($Out, 17)
    $doc.Close($false)
    $doc = $null
} finally {
    if ($doc) { try { $doc.Close($false) } catch {} }
    if ($word) { try { $word.Quit() } catch {} }
}
"""


def _konversi_word(sumber: Path, tujuan: Path) -> None:
    if os.name != "nt":
        raise RuntimeError("Microsoft Word COM hanya tersedia di Windows.")
    with tempfile.TemporaryDirectory(prefix="pbd_word_") as tmp:
        skrip = Path(tmp) / "konversi_word.ps1"
        skrip.write_text(_skrip_word(), encoding="utf-8")
        perintah = [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(skrip),
            "-Src",
            str(sumber.resolve()),
            "-Out",
            str(tujuan.resolve()),
        ]
        proses = subprocess.run(
            perintah,
            capture_output=True,
            text=True,
            timeout=BATAS_WAKTU_KONVERSI,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    if proses.returncode != 0 or not tujuan.is_file() or tujuan.stat().st_size < 100:
        pesan = (proses.stderr or proses.stdout or "").strip()[-600:]
        raise RuntimeError(f"Word gagal mengonversi PDF (kode {proses.returncode}). {pesan}".strip())


def _cari_soffice() -> str | None:
    for nama in ("soffice", "libreoffice"):
        lokasi = shutil.which(nama)
        if lokasi:
            return lokasi
    if os.name == "nt":
        for dasar in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
            if not dasar:
                continue
            kandidat = Path(dasar) / "LibreOffice" / "program" / "soffice.exe"
            if kandidat.is_file():
                return str(kandidat)
    return None


def _konversi_libreoffice(sumber: Path, tujuan: Path, soffice: str) -> None:
    with tempfile.TemporaryDirectory(prefix="pbd_lo_") as tmp:
        outdir = Path(tmp)
        proses = subprocess.run(
            [
                soffice,
                "--headless",
                "--convert-to",
                "pdf",
                "--outdir",
                str(outdir),
                str(sumber.resolve()),
            ],
            capture_output=True,
            text=True,
            timeout=BATAS_WAKTU_KONVERSI,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        hasil = outdir / (sumber.stem + ".pdf")
        if proses.returncode != 0 or not hasil.is_file() or hasil.stat().st_size < 100:
            pesan = (proses.stderr or proses.stdout or "").strip()[-600:]
            raise RuntimeError(f"LibreOffice gagal mengonversi PDF (kode {proses.returncode}). {pesan}".strip())
        shutil.move(str(hasil), str(tujuan))


def _konversi_docx_ke_pdf(sumber: Path, tujuan: Path) -> None:
    alasan: list[str] = []
    if os.name == "nt":
        try:
            _konversi_word(sumber, tujuan)
            return
        except Exception as exc:  # noqa: BLE001
            alasan.append(f"Microsoft Word: {exc}")
            log.warning("Konversi Word gagal untuk %s: %s", sumber, exc)
    soffice = _cari_soffice()
    if soffice:
        try:
            _konversi_libreoffice(sumber, tujuan, soffice)
            return
        except Exception as exc:  # noqa: BLE001
            alasan.append(f"LibreOffice: {exc}")
            log.warning("Konversi LibreOffice gagal untuk %s: %s", sumber, exc)
    pesan = "Pratinjau PDF memerlukan Microsoft Word atau LibreOffice yang terpasang di server."
    if alasan:
        pesan += " " + " | ".join(alasan)
    raise PratinjauError(pesan)


def siapkan_pratinjau(dok, versi: int | None = None) -> tuple[FileDokumen, Path, bool]:
    """Pastikan PDF pratinjau untuk berkas .docx terpilih sudah tersedia.

    Mengembalikan ``(berkas_docx, path_pdf, dibuat_baru)``.
    """
    docx = berkas_docx_terpilih(dok, versi)
    if docx is None:
        if versi:
            raise PratinjauError(
                f"Berkas Word versi {versi} tidak ditemukan. Pastikan versi tersebut masih tersimpan."
            )
        raise PratinjauError(
            "Berkas Word (.docx) belum tersedia untuk dokumen ini. Jalankan generate atau Buat Ulang Berkas terlebih dahulu."
        )
    try:
        sumber = resolve(docx.path_file)
    except Exception as exc:  # noqa: BLE001
        raise PratinjauError("Berkas Word sumber tidak ditemukan di penyimpanan dokumen.") from exc
    if not sumber.is_file():
        raise PratinjauError("Berkas Word sumber tidak ditemukan di penyimpanan dokumen.")

    tujuan = _path_pdf(docx)
    dibuat_baru = False
    perlu_konversi = (
        not tujuan.is_file()
        or tujuan.stat().st_size < 100
        or sumber.stat().st_mtime > tujuan.stat().st_mtime
    )
    if perlu_konversi:
        sementara = tujuan.with_name(f".{tujuan.stem}_{uuid.uuid4().hex[:8]}.pdf")
        try:
            _konversi_docx_ke_pdf(sumber, sementara)
            if not sementara.is_file() or sementara.stat().st_size < 100:
                raise PratinjauError("Hasil konversi PDF kosong atau tidak valid.")
            os.replace(sementara, tujuan)
            dibuat_baru = True
        finally:
            sementara.unlink(missing_ok=True)
    return docx, tujuan, dibuat_baru


def hapus_pratinjau_dokumen(dok_id: int) -> None:
    folder = folder_dasar() / "pratinjau" / str(dok_id)
    shutil.rmtree(folder, ignore_errors=True)
