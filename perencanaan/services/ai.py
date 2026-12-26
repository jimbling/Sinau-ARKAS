"""Integrasi AI opsional (OpenAI-compatible Chat Completions).

Prinsip:
  - Modul TIDAK wajib memakai AI. Engine deterministik tetap menghasilkan seluruh
    analisis, tabel, dan narasi dasar.
  - API key tidak ditanam (hard-code) di kode. Dikonfigurasi admin lewat menu
    Konfigurasi AI (tersimpan lokal di database) atau variabel lingkungan
    PBD_AI_API_KEY / PBD_AI_BASE_URL / PBD_AI_MODEL.
  - Kegagalan/kuota/timeout tidak menggagalkan generate dokumen; otomatis
    kembali ke narasi deterministik.
"""
from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request

from ..models import KonfigurasiAI

log = logging.getLogger("perencanaan.ai")


def ambil_konfigurasi_efektif() -> dict:
    konf = KonfigurasiAI.ambil()
    api_key = (konf.api_key or os.environ.get("PBD_AI_API_KEY", "")).strip()
    base_url = (konf.base_url or os.environ.get("PBD_AI_BASE_URL", "https://api.openai.com/v1")).strip()
    model = (konf.model or os.environ.get("PBD_AI_MODEL", "gpt-4o-mini")).strip()
    # Key dari database diaktifkan lewat checkbox `aktif`; key dari env saja dianggap opt-in.
    aktif_env = not konf.api_key and bool(os.environ.get("PBD_AI_API_KEY"))
    aktif = bool(api_key and (konf.aktif or aktif_env))
    return {
        "aktif": aktif,
        "base_url": base_url.rstrip("/"),
        "model": model,
        "api_key": api_key,
        "api_key_masked": (api_key[:4] + "•" * 8 + api_key[-4:]) if len(api_key) > 10 else ("•" * len(api_key)),
        "sumber_key": "database" if konf.api_key else ("env" if os.environ.get("PBD_AI_API_KEY") else ""),
        "catatan": konf.catatan,
    }


def status_ringkas() -> dict:
    k = ambil_konfigurasi_efektif()
    return {key: k[key] for key in ("aktif", "base_url", "model", "api_key_masked", "sumber_key")}


def _panggil_chat(messages: list[dict], timeout: int = 45) -> str:
    konf = ambil_konfigurasi_efektif()
    if not konf["api_key"]:
        raise RuntimeError("API key AI belum diisi.")
    url = f"{konf['base_url']}/chat/completions"
    body = json.dumps(
        {
            "model": konf["model"],
            "messages": messages,
            "temperature": 0.2,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {konf['api_key']}",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"]


def _ambil_json(teks: str) -> dict:
    teks = (teks or "").strip()
    if teks.startswith("```"):
        teks = teks.strip("`")
        if teks.lower().startswith("json"):
            teks = teks[4:]
    try:
        hasil = json.loads(teks)
        return hasil if isinstance(hasil, dict) else {}
    except ValueError:
        awal = teks.find("{")
        akhir = teks.rfind("}")
        if awal >= 0 and akhir > awal:
            try:
                hasil = json.loads(teks[awal : akhir + 1])
                return hasil if isinstance(hasil, dict) else {}
            except ValueError:
                return {}
    return {}


def perkaya_narasi(konteks: dict, prioritas: list[dict], satuan: dict) -> tuple[dict, str]:
    """Minta AI menulis ulang narasi kunci berdasarkan data rapor.

    Mengembalikan (dict_perubahan, pesan_status). Bila gagal -> ({}, pesan).
    """
    konf = ambil_konfigurasi_efektif()
    if not konf["aktif"]:
        return {}, "AI tidak aktif atau API key belum diisi."
    data_ringkas = {
        "satuan": satuan,
        "indikator_utama": konteks.get("indikator_utama", []),
        "prioritas": prioritas,
        "indikator_terendah": konteks.get("terendah", []),
        "indikator_menurun": konteks.get("menurun", []),
        "narasi_dasar": {
            k: konteks.get(k)
            for k in (
                "latar_belakang",
                "karakteristik_murid",
                "karakteristik_ptk",
                "kualitas_pembelajaran",
                "sosial_ekonomi_budaya",
                "sarana_prasarana",
                "keterlibatan_orang_tua",
            )
        },
    }
    system = (
        "Anda perencana pendidikan sekolah Indonesia. Tulis narasi dokumen RKT/RKAS/RKJM "
        "berdasarkan data Rapor Pendidikan yang diberikan. Gunakan bahasa Indonesia formal, "
        "ringkas, faktual, dan jangan mengarang angka di luar data. Balas HANYA objek JSON valid."
    )
    user = (
        "Perbaiki dan perkaya narasi berikut agar lebih analitis, tetap setia pada data. "
        "Kembalikan JSON dengan kunci yang sama seperti 'narasi_dasar' (string), ditambah "
        "'target_ringkas' (array string) dan 'rekomendasi_tindakan' (array string maks 8).\n\n"
        + json.dumps(data_ringkas, ensure_ascii=False, default=str)
    )
    try:
        jawaban = _panggil_chat(
            [{"role": "system", "content": system}, {"role": "user", "content": user}]
        )
    except Exception as exc:  # noqa: BLE001 — kegagalan AI tidak boleh menggagalkan generate
        log.warning("Pengayaan AI gagal: %s", exc)
        return {}, f"Pengayaan AI gagal ({exc}); dokumen memakai narasi deterministik."
    hasil = _ambil_json(jawaban)
    if not hasil:
        return {}, "Respons AI tidak dapat diparse sebagai JSON; memakai narasi deterministik."
    bersih: dict = {}
    for k in (
        "latar_belakang",
        "karakteristik_murid",
        "karakteristik_ptk",
        "kualitas_pembelajaran",
        "sosial_ekonomi_budaya",
        "sarana_prasarana",
        "keterlibatan_orang_tua",
    ):
        v = hasil.get(k)
        if isinstance(v, str) and v.strip():
            bersih[k] = v.strip()
    for k in ("target_ringkas", "rekomendasi_tindakan"):
        v = hasil.get(k)
        if isinstance(v, list):
            bersih[k] = [str(x).strip() for x in v if str(x).strip()][:10]
    return bersih, "Narasi diperkaya dengan AI."


def uji_koneksi(tampilkan_catatan_nonaktif: bool = True) -> tuple[bool, str]:
    konf = ambil_konfigurasi_efektif()
    if not konf["api_key"]:
        return False, "API key belum diisi. Isi API key, simpan, lalu uji kembali."
    try:
        balasan = _panggil_chat(
            [{"role": "user", "content": "Balas satu kata: OK"}],
            timeout=20,
        )
        pesan = f"Koneksi AI berhasil. Balasan model: {balasan.strip()[:60]}"
        if not konf["aktif"] and tampilkan_catatan_nonaktif:
            pesan += (
                " Catatan: AI masih nonaktif — centang opsi \"Aktifkan pengayaan narasi dengan AI\" "
                "lalu simpan agar dipakai saat generate."
            )
        return True, pesan
    except Exception as exc:  # noqa: BLE001
        log.warning("Uji koneksi AI gagal: %s", exc)
        return False, f"Koneksi AI gagal: {exc}"
