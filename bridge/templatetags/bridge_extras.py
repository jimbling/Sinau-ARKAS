from django import template

from bridge.mapping import (
    format_rupiah,
    format_rupiah_sen,
    format_tanggal_panjang,
    format_tanggal_pendek,
    format_tanggal_singkat,
    terbilang_rupiah,
)

register = template.Library()


@register.filter
def rupiah(nilai):
    return format_rupiah(nilai)


@register.filter
def rp(nilai):
    return format_rupiah(nilai, True)


@register.filter
def rupiah_sen(nilai):
    return format_rupiah_sen(nilai)


@register.filter
def rupiah_strip(nilai):
    """Format ribuan tanpa desimal; nol/tak ada -> '-'."""
    try:
        angka = int(round(float(nilai or 0)))
    except (TypeError, ValueError):
        angka = 0
    return "-" if angka == 0 else format_rupiah(angka)


@register.filter
def rupiah_sen_strip(nilai):
    """Format rupiah dua desimal; nol/tak ada -> '-'."""
    try:
        angka = int(round(float(nilai or 0)))
    except (TypeError, ValueError):
        angka = 0
    return "-" if angka == 0 else format_rupiah_sen(angka)


@register.filter
def tanggal_panjang(nilai):
    return format_tanggal_panjang(nilai)


@register.filter
def tanggal_pendek(nilai):
    return format_tanggal_pendek(nilai)


@register.filter
def tanggal_singkat(nilai):
    return format_tanggal_singkat(nilai)


@register.filter
def terbilang_rupiah_filter(nilai):
    return terbilang_rupiah(nilai)


@register.filter
def get_item(kamus, kunci):
    try:
        return kamus.get(kunci)
    except AttributeError:
        return None


@register.filter
def field(form, nama):
    """Ambil BoundField dari form berdasarkan nama field."""
    try:
        return form[nama]
    except Exception:  # noqa: BLE001
        return None


@register.filter
def pprint(nilai):
    import pprint as _pprint

    try:
        return _pprint.pformat(nilai, width=110, sort_dicts=False)
    except Exception:  # noqa: BLE001
        return str(nilai)


@register.filter
def persen(nilai):
    try:
        teks = f"{float(nilai):.1f}".rstrip("0").rstrip(".")
        return teks.replace(".", ",")
    except (TypeError, ValueError):
        return "0"
