from django.conf import settings


def app_context(request):
    from .models import ProfilSekolah
    from .services import boleh_ubah

    profil = None
    try:
        if request.user.is_authenticated:
            profil = ProfilSekolah.ambil()
    except Exception:  # mis. database belum dimigrasi
        profil = None
    return {
        "profil_sekolah": profil,
        "boleh_ubah": boleh_ubah(request.user) if request.user.is_authenticated else False,
        "app_nama": "ARKAS Bridge",
        "app_versi": "1.0",
        "debug_mode": settings.DEBUG,
    }
