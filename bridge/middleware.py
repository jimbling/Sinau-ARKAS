"""Middleware untuk wizard awal saat database belum memiliki akun."""
from __future__ import annotations

from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse


class SetupWizardMiddleware:
    """Arahkan semua pengunjung ke wizard awal bila belum ada pengguna."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path or "/"
        if path.startswith("/static/") or path.startswith("/mulai/") or path.startswith("/media/"):
            return self.get_response(request)
        from django.contrib.auth import get_user_model

        if not get_user_model().objects.exists():
            return redirect("bridge:setup")
        return self.get_response(request)
