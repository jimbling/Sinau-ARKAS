@echo off
rem Jalankan ARKAS Bridge dengan Waitress di http://127.0.0.1:8000
rem Ubah alamat di bawah menjadi 0.0.0.0:8000 bila ingin diakses dari komputer lain di LAN.
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [ARKAS Bridge] Virtualenv .venv belum ada. Jalankan sekali:
    echo   py -3.13 -m venv .venv
    echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
    pause
    exit /b 1
)

if not exist ".env" (
    echo [ARKAS Bridge] File .env belum ada. Salin .env.example menjadi .env lalu isi DB_PASSWORD dan ARKAS_DB_KEY.
    pause
    exit /b 1
)

echo [ARKAS Bridge] Menerapkan migrasi...
".venv\Scripts\python.exe" manage.py migrate --noinput || goto :gagal

echo [ARKAS Bridge] Mengumpulkan file statis...
".venv\Scripts\python.exe" manage.py collectstatic --noinput >nul || goto :gagal

echo [ARKAS Bridge] Server berjalan di http://127.0.0.1:8000  (tekan Ctrl+C untuk berhenti)
".venv\Scripts\waitress-serve.exe" --listen=127.0.0.1:8000 config.wsgi:application
exit /b %errorlevel%

:gagal
echo [ARKAS Bridge] Gagal dijalankan. Periksa pesan di atas.
pause
exit /b 1
