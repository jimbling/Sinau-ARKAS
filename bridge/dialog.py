"""Dialog file Windows sederhana untuk memilih arkas.db (dipanggil dari browser lokal)."""
from __future__ import annotations

import os
import sys


def pilih_file_arkas(judul: str = "Pilih file database ARKAS (arkas.db)") -> str:
    """Tampilkan dialog Open File Windows; kembalikan path atau string kosong."""
    if sys.platform != "win32":
        return ""
    try:
        import ctypes
        from ctypes import wintypes

        class OPENFILENAMEW(ctypes.Structure):
            _fields_ = [
                ("lStructSize", wintypes.DWORD),
                ("hwndOwner", wintypes.HWND),
                ("hInstance", wintypes.HINSTANCE),
                ("lpstrFilter", wintypes.LPCWSTR),
                ("lpstrCustomFilter", wintypes.LPWSTR),
                ("nMaxCustFilter", wintypes.DWORD),
                ("nFilterIndex", wintypes.DWORD),
                ("lpstrFile", wintypes.LPWSTR),
                ("nMaxFile", wintypes.DWORD),
                ("lpstrFileTitle", wintypes.LPWSTR),
                ("nMaxFileTitle", wintypes.DWORD),
                ("lpstrInitialDir", wintypes.LPCWSTR),
                ("lpstrTitle", wintypes.LPCWSTR),
                ("Flags", wintypes.DWORD),
                ("nFileOffset", wintypes.WORD),
                ("nFileExtension", wintypes.WORD),
                ("lpstrDefExt", wintypes.LPCWSTR),
                ("lCustData", wintypes.LPARAM),
                ("lpfnHook", wintypes.LPVOID),
                ("lpTemplateName", wintypes.LPCWSTR),
                ("pvReserved", wintypes.LPVOID),
                ("dwReserved", wintypes.DWORD),
                ("FlagsEx", wintypes.DWORD),
            ]

        bufsize = 4096
        buffer = ctypes.create_unicode_buffer(bufsize)
        # Filter harus berupa buffer UTF-16 karena berisi beberapa string yang
        # dipisahkan NUL; c_wchar_p biasa akan terpotong pada NUL pertama.
        filter_buffer = ctypes.create_unicode_buffer(
            "Database ARKAS (arkas.db)\0arkas.db\0Semua file (*.*)\0*.*\0\0"
        )
        ofn = OPENFILENAMEW()
        ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
        ofn.hwndOwner = None
        ofn.lpstrFilter = ctypes.cast(filter_buffer, wintypes.LPCWSTR)
        ofn.nFilterIndex = 1
        ofn.lpstrFile = ctypes.cast(buffer, wintypes.LPWSTR)
        ofn.nMaxFile = bufsize
        ofn.lpstrTitle = judul
        ofn.lpstrDefExt = "db"
        ofn.Flags = 0x00080000 | 0x00001000 | 0x00000800 | 0x00000008  # EXPLORER|FILEMUSTEXIST|PATHMUSTEXIST|NOCHANGEDIR
        awal = os.path.join(os.environ.get("APPDATA", ""), "Arkas")
        if os.path.isdir(awal):
            ofn.lpstrInitialDir = awal
        if not ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(ofn)):
            return ""
        return buffer.value or ""
    except Exception:  # noqa: BLE001
        return ""
