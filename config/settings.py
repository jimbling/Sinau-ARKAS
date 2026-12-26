"""Konfigurasi Django untuk aplikasi arkas-bridge.

Aplikasi ini adalah jembatan baca-saja (read-only) antara database ARKAS
(SQLCipher SQLite) dan database PostgreSQL lokal `arkas_bridge`.
Folder dan database ARKAS TIDAK PERNAH ditulis.
"""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
if not getattr(sys, "frozen", False):
    load_dotenv(BASE_DIR / ".env")

_FROZEN = bool(getattr(sys, "frozen", False))
if os.environ.get("ARKAS_BRIDGE_DATA_DIR"):
    DATA_DIR = Path(os.environ["ARKAS_BRIDGE_DATA_DIR"])
elif _FROZEN:
    DATA_DIR = Path(os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or Path.home()) / "ARKAS Bridge"
else:
    DATA_DIR = BASE_DIR
DATA_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR = DATA_DIR / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on", "ya")


def _env_list(name: str, default: str = "") -> list[str]:
    raw = os.environ.get(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-insecure-secret-key-change-me")
DEBUG = _env_bool("DJANGO_DEBUG", True)
ALLOWED_HOSTS = _env_list("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost") or ["127.0.0.1", "localhost"]
CSRF_TRUSTED_ORIGINS = _env_list("DJANGO_CSRF_TRUSTED_ORIGINS", "")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "bridge.apps.BridgeConfig",
    "perencanaan.apps.PerencanaanConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "bridge.middleware.SetupWizardMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "bridge" / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "bridge.context_processors.app_context",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("DB_NAME", "arkas_bridge"),
        "USER": os.environ.get("DB_USER", "arkas_bridge"),
        "PASSWORD": os.environ.get("DB_PASSWORD", ""),
        "HOST": os.environ.get("DB_HOST", "127.0.0.1"),
        "PORT": os.environ.get("DB_PORT", "5432"),
        "CONN_MAX_AGE": 60,
        "OPTIONS": {
            "connect_timeout": 5,
        },
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "id"
TIME_ZONE = "Asia/Jakarta"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
# File statis berada di bridge/static/bridge/app.css dan ditemukan lewat AppDirectoriesFinder.
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = []
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "/masuk/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/masuk/"
SESSION_COOKIE_AGE = 60 * 60 * 12
SESSION_SAVE_EVERY_REQUEST = True
X_FRAME_OPTIONS = "SAMEORIGIN"

# ---------------------------------------------------------------------------
# Pengaturan khusus ARKAS Bridge
# ---------------------------------------------------------------------------
ARKAS_DB_DIR = os.environ.get("ARKAS_DB_DIR") or os.path.join(
    os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")), "Arkas"
)
ARKAS_DB_FILE = os.environ.get("ARKAS_DB_FILE") or os.path.join(ARKAS_DB_DIR, "arkas.db")
ARKAS_DB_KEY = os.environ.get("ARKAS_DB_KEY", "")


def _find_arkas_dll() -> str:
    """Cari sqlite3.dll (SQLite3 Multiple Ciphers, kompatibel format SQLCipher).

    Urutan: env ARKAS_SQLITE_DLL, vendor/sqlite3.dll di proyek, lalu DLL bawaan ARKAS
    (hanya dibaca, tidak pernah ditulis).
    """
    candidates = [
        os.environ.get("ARKAS_SQLITE_DLL", ""),
        str(BASE_DIR / "vendor" / "sqlite3.dll"),
        r"C:\Program Files\ARKAS\resources\app\.webpack\main\print\app-x64\sqlite3.dll",
    ]
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return ""


ARKAS_SQLITE_DLL = _find_arkas_dll()

SNAPSHOT_TMP_DIR = DATA_DIR / "snapshots"
BEND26_BROWSER_CHANNEL = os.environ.get("BEND26_BROWSER_CHANNEL", "msedge") or ""

MESSAGE_STORAGE = "django.contrib.messages.storage.session.SessionStorage"

_handlers_log: dict = {
    "console": {"class": "logging.StreamHandler", "formatter": "sederhana"},
}
_root_handlers = ["console"]
if _FROZEN or os.environ.get("ARKAS_BRIDGE_DATA_DIR"):
    _handlers_log["berkas"] = {
        "class": "logging.handlers.RotatingFileHandler",
        "filename": str(LOGS_DIR / "app.log"),
        "maxBytes": 2_000_000,
        "backupCount": 3,
        "encoding": "utf-8",
        "formatter": "sederhana",
    }
    _root_handlers = ["berkas"]

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "sederhana": {"format": "[{asctime}] {levelname} {name}: {message}", "style": "{"},
    },
    "handlers": _handlers_log,
    "root": {"handlers": _root_handlers, "level": "INFO"},
    "loggers": {
        "django.request": {"handlers": _root_handlers, "level": "ERROR", "propagate": False},
        "bridge": {"handlers": _root_handlers, "level": "INFO", "propagate": False},
    },
}
