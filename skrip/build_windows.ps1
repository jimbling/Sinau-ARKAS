param(
    [string]$PgZip = "",
    [string]$InnoCompiler = "",
    [switch]$SkipPip
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Version = (Get-Content (Join-Path $Root "VERSION") -Raw).Trim()
$Py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) { throw "Virtualenv .venv belum ada. Jalankan siapkan.bat dulu." }

$BuildCache = Join-Path $Root "build_cache"
$Dist = Join-Path $Root "dist"
$Release = Join-Path $Dist "release"
New-Item -ItemType Directory -Force -Path $BuildCache | Out-Null
if (Test-Path $Release) { Remove-Item -Recurse -Force $Release }
New-Item -ItemType Directory -Force -Path $Release | Out-Null

if (-not $SkipPip) {
    Write-Host "[1/7] Memasang dependensi build..."
    & $Py -m pip install --disable-pip-version-check -q -r (Join-Path $Root "requirements-build.txt")
    if ($LASTEXITCODE -ne 0) { throw "pip install gagal" }
}

# --- PostgreSQL portable ---------------------------------------------------
$PgDir = Join-Path $BuildCache "pgsql"
if (-not (Test-Path (Join-Path $PgDir "bin\pg_ctl.exe"))) {
    $zipPath = $PgZip
    if (-not $zipPath -or -not (Test-Path $zipPath)) {
        $zipPath = Join-Path $BuildCache "postgresql-17.7-windows-x64-binaries.zip"
        if (-not (Test-Path $zipPath)) {
            Write-Host "[2/7] Mengunduh PostgreSQL 17 portable (~331 MB)..."
            & curl.exe -L --fail --silent --show-error -o $zipPath "https://get.enterprisedb.com/postgresql/postgresql-17.7-1-windows-x64-binaries.zip"
            if ($LASTEXITCODE -ne 0) { throw "Gagal mengunduh PostgreSQL portable" }
        }
    }
    Write-Host "[2/7] Mengekstrak PostgreSQL portable..."
    $tmpExtract = Join-Path $BuildCache "_pg_extract"
    if (Test-Path $tmpExtract) { Remove-Item -Recurse -Force $tmpExtract }
    Expand-Archive -LiteralPath $zipPath -DestinationPath $tmpExtract -Force
    if (Test-Path $PgDir) { Remove-Item -Recurse -Force $PgDir }
    Move-Item (Join-Path $tmpExtract "pgsql") $PgDir
    Remove-Item -Recurse -Force $tmpExtract
}

# Buang berkas yang tidak perlu untuk runtime (dokumentasi & simbol debug).
foreach ($hapus in @("doc", "symbols", "include", "pgAdmin 4", "StackBuilder")) {
    $p = Join-Path $PgDir $hapus
    if (Test-Path $p) { Remove-Item -Recurse -Force $p }
}
$pgsqlSize = (Get-ChildItem $PgDir -Recurse -File | Measure-Object Length -Sum).Sum / 1MB
Write-Host ("      PostgreSQL portable: {0:N1} MB" -f $pgsqlSize)

# --- Ikon aplikasi ---------------------------------------------------------
Write-Host "[3/7] Menyiapkan ikon aplikasi..."
& $Py -c @"
from PIL import Image, ImageDraw
img = Image.new('RGBA', (256, 256), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((8, 8, 248, 248), radius=56, fill=(14, 107, 87, 255))
d.line([(72, 192), (128, 64), (184, 192)], fill=(255, 255, 255, 255), width=24, joint='curve')
d.line([(92, 148), (164, 148)], fill=(255, 255, 255, 255), width=20)
img.save(r'$BuildCache\arkas_bridge.ico', sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
"@
if ($LASTEXITCODE -ne 0) { throw "Gagal membuat ikon" }

# --- Static files ----------------------------------------------------------
Write-Host "[4/7] Mengumpulkan file statis..."
& $Py manage.py collectstatic --noinput | Out-Null
if ($LASTEXITCODE -ne 0) { throw "collectstatic gagal" }

# --- PyInstaller -----------------------------------------------------------
Write-Host "[5/7] Membekukan aplikasi dengan PyInstaller..."
$pyiArgs = @(
    "--noconfirm", "--clean", "--windowed",
    "--name", "ARKASBridge",
    "--icon", (Join-Path $BuildCache "arkas_bridge.ico"),
    "--distpath", $Dist,
    "--workpath", (Join-Path $Root "build\pyinstaller"),
    "--specpath", (Join-Path $Root "build"),
    "--add-data", "$Root\bridge\templates;bridge\templates",
    "--add-data", "$Root\bridge\static;bridge\static",
    "--add-data", "$Root\perencanaan\templates;perencanaan\templates",
    "--add-data", "$Root\perencanaan\static;perencanaan\static",
    "--add-data", "$Root\vendor;vendor",
    "--add-data", "$Root\staticfiles;staticfiles",
    "--add-data", "$Root\LICENSE;.",
    "--add-data", "$Root\THIRD-PARTY-NOTICES.txt;.",
    "--add-data", "$PgDir;pgsql",
    "--collect-submodules", "bridge",
    "--collect-submodules", "perencanaan",
    "--collect-submodules", "config",
    "--collect-submodules", "django.core.management.commands",
    "--collect-all", "playwright",
    "--collect-all", "openpyxl",
    "--collect-all", "docx",
    "--hidden-import", "bridge.middleware",
    "--hidden-import", "bridge.templatetags.bridge_extras",
    "--hidden-import", "pystray._win32",
    "--hidden-import", "pystray._util.win32",
    "--collect-submodules", "whitenoise",
    "--hidden-import", "django.contrib.admin",
    "--hidden-import", "django.contrib.auth",
    "--hidden-import", "django.contrib.contenttypes",
    "--hidden-import", "django.contrib.sessions",
    "--hidden-import", "django.contrib.messages",
    "--hidden-import", "django.contrib.staticfiles",
    "--hidden-import", "django.contrib.humanize",
    "--hidden-import", "psycopg_binary",
    "launcher.py"
)
& $Py -m PyInstaller @pyiArgs
if ($LASTEXITCODE -ne 0) { throw "PyInstaller gagal" }

# --- Portable ZIP ----------------------------------------------------------
Write-Host "[6/7] Membuat paket portable..."
$PortableName = "ARKAS-Bridge-Portable-$Version"
$PortableStage = Join-Path $Dist $PortableName
if (Test-Path $PortableStage) { Remove-Item -Recurse -Force $PortableStage }
New-Item -ItemType Directory -Force -Path $PortableStage | Out-Null
Copy-Item -Recurse (Join-Path $Dist "ARKASBridge\*") $PortableStage
Set-Content -Encoding ASCII -Path (Join-Path $PortableStage "portable.mode") -Value "portable"
$bacaSaya = @"
ARKAS Bridge $Version (Portable)
================================

1. Ekstrak seluruh isi ZIP ini ke satu folder, misalnya D:\ARKAS Bridge.
2. Double-click ARKASBridge.exe.
3. Browser terbuka otomatis ke halaman persiapan awal:
   - buat akun Admin,
   - pilih file arkas.db dan isi kunci dekripsi ARKAS,
   - klik Simpan & Lanjutkan, lalu konfirmasi sinkronisasi.
4. Aplikasi berjalan di tray (ikon A di kanan bawah). Klik kanan ikon untuk:
   - Buka ARKAS Bridge
   - Cadangkan Database
   - Buka Folder Data
   - Keluar

Data aplikasi (database, cadangan, log) tersimpan di folder "data" di dalam
folder ini. Jangan hapus folder "data" bila ingin data tetap ada.
Tidak perlu memasang Python atau PostgreSQL.
"@
Set-Content -Encoding UTF8 -Path (Join-Path $PortableStage "BACA-SAYA.txt") -Value $bacaSaya
$PortableZip = Join-Path $Release "$PortableName.zip"
if (Test-Path $PortableZip) { Remove-Item -Force $PortableZip }
& $Py -c @"
import sys, zipfile
from pathlib import Path
src, dst = Path(sys.argv[1]), Path(sys.argv[2])
with zipfile.ZipFile(dst, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=1) as zf:
    for f in sorted(src.rglob('*')):
        if f.is_file():
            zf.write(f, f.relative_to(src).as_posix())
"@ $PortableStage $PortableZip
if ($LASTEXITCODE -ne 0) { throw "Gagal membuat ZIP portable" }
Remove-Item -Recurse -Force $PortableStage
Write-Host ("      Portable ZIP: {0:N1} MB" -f ((Get-Item $PortableZip).Length / 1MB))

# --- Installer Inno Setup --------------------------------------------------
Write-Host "[7/7] Membuat installer Windows (Inno Setup)..."
if (-not $InnoCompiler) {
    $kandidat = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
        "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        "C:\Program Files\Inno Setup 6\ISCC.exe"
    )
    $InnoCompiler = $kandidat | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $InnoCompiler -or -not (Test-Path $InnoCompiler)) {
    throw "ISCC.exe (Inno Setup 6) tidak ditemukan. Pasang Inno Setup 6 lalu jalankan ulang."
}
& $InnoCompiler "/DMyAppVersion=$Version" "/DMySourceDir=$(Join-Path $Dist 'ARKASBridge')" (Join-Path $Root "installer\arkas_bridge.iss")
if ($LASTEXITCODE -ne 0) { throw "Inno Setup gagal" }

# --- Checksum & ringkasan --------------------------------------------------
$installer = Get-ChildItem $Release -Filter "ARKAS-Bridge-Setup-*.exe" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $installer) { throw "Installer tidak ditemukan di dist\release" }
$checksumLines = @()
foreach ($f in @($installer, (Get-Item $PortableZip))) {
    $h = (Get-FileHash -Algorithm SHA256 -Path $f.FullName).Hash.ToLower()
    $checksumLines += "$h  $($f.Name)"
}
Set-Content -Encoding ASCII -Path (Join-Path $Release "SHA256SUMS.txt") -Value $checksumLines
Write-Host ""
Write-Host "SELESAI:"
Write-Host ("  Installer : {0} ({1:N1} MB)" -f $installer.FullName, ($installer.Length / 1MB))
Write-Host ("  Portable  : {0} ({1:N1} MB)" -f $PortableZip, ((Get-Item $PortableZip).Length / 1MB))
Write-Host ("  Checksum  : {0}" -f (Join-Path $Release "SHA256SUMS.txt"))
