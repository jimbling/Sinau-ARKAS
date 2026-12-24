#!/usr/bin/env python
"""Utilitas baris perintah Django."""
import os
import sys


def main():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Django tidak dapat diimpor. Pastikan virtual environment aktif "
            "(.venv\\Scripts\\activate) dan dependensi sudah dipasang."
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
