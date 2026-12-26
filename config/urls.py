from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("perencanaan/", include("perencanaan.urls")),
    path("", include("bridge.urls")),
]
