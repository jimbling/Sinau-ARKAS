@echo off
rem Siapkan lingkungan ARKAS Bridge di komputer baru (cukup sekali).
rem Membuat .venv, memasang dependensi, menyiapkan .env, lalu memeriksa lingkungan.
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" goto :deps

set "ARKAS_PY="
py -3 -c "import sys, struct; sys.exit(0 if sys.version_info >= (3, 13) and struct.calcsize('P') == 8 else 1)" >nul 2>nul
if not errorlevel 1 set "ARKAS_PY=py -3"
if not defined ARKAS_PY (
    python -c "import sys, struct; sys.exit(0 if sys.version_info >= (3, 13) and struct.calcsize('P') == 8 else 1)" >nul 2>nul
    if not errorlevel 1 set "ARKAS_PY=python"
)
if not defined ARKAS_PY (
    python3 -c "import sys, struct; sys.exit(0 if sys.version_info >= (3, 13) and struct.calcsize('P') == 8 else 1)" >nul 2>nul
    if not errorlevel 1 set "ARKAS_PY=python3"
)
if not defined ARKAS_PY (
    echo [ARKAS Bridge] Python 3.13 atau lebih baru ^(64-bit^) tidak ditemukan.
    echo [ARKAS Bridge] Pasang Python 3.13+ 64-bit dari https://www.python.org/downloads/windows/
    echo [ARKAS Bridge] Centang "Add python.exe to PATH" dan "py launcher", lalu buka jendela baru.
    pause
    exit /b 1
)
echo [ARKAS Bridge] Membuat virtualenv .venv memakai %ARKAS_PY% ...
%ARKAS_PY% -m venv .venv
if not exist ".venv\Scripts\python.exe" (
    echo [ARKAS Bridge] Gagal membuat .venv. Pastikan Python 3.13+ 64-bit terpasang dengan benar, lalu jalankan lagi.
    pause
    exit /b 1
)

:deps
echo [ARKAS Bridge] Memasang dependensi (pip install -r requirements.txt) ...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt || goto :gagal

if not exist ".env" (
    if not exist ".env.example" goto :gagal
    copy /Y ".env.example" ".env" >nul || goto :gagal
    echo.
    echo [ARKAS Bridge] File .env dibuat dari .env.example.
    echo   Isi DB_PASSWORD, ARKAS_DB_KEY, dan DJANGO_SECRET_KEY.
    echo   Notepad akan dibuka; simpan lalu tutup Notepad untuk melanjutkan.
    notepad ".env"
)

echo.
echo [ARKAS Bridge] Memeriksa lingkungan ...
".venv\Scripts\python.exe" manage.py periksa_lingkungan
if errorlevel 1 (
    echo.
    echo [ARKAS Bridge] Masih ada item [GAGAL] di atas. Perbaiki lalu jalankan siapkan.bat lagi.
    pause
    exit /b 1
)

echo.
echo [ARKAS Bridge] Lingkungan siap. Jalankan aplikasi dengan: jalankan.bat
pause
exit /b 0

:gagal
echo [ARKAS Bridge] Gagal menyiapkan dependensi. Periksa pesan di atas.
pause
exit /b 1
