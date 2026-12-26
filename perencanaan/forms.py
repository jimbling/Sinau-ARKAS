"""Formulir modul perencanaan (PBD / RKT-RKAS / RKJM)."""
from __future__ import annotations

import json

from django import forms
from django.utils import timezone

from .katalog_bulan import BULAN_PANJANG
from .models import (
    DokumenAcuan,
    DokumenPerencanaan,
    EvaluasiDokumen,
    ItemAnggaran,
    ItemProgram,
    KonfigurasiAI,
    RaporPendidikan,
    SatuanPendidikan,
)

TAHUN_INI = timezone.localdate().year


def _beri_gaya(form) -> None:
    for field in form.fields.values():
        if isinstance(field.widget, (forms.CheckboxInput, forms.HiddenInput)):
            continue
        existing = field.widget.attrs.get("class", "")
        if "input" not in existing.split():
            field.widget.attrs["class"] = (existing + " input").strip()


def _parse_daftar_angka(teks: str, batas_min: int, batas_maks: int, label: str) -> list[int]:
    hasil: list[int] = []
    for bagian in (teks or "").replace(";", ",").replace(" ", ",").split(","):
        bagian = bagian.strip()
        if not bagian:
            continue
        try:
            angka = int(bagian)
        except ValueError:
            raise forms.ValidationError(f"{label}: '{bagian}' bukan angka yang valid.")
        if not (batas_min <= angka <= batas_maks):
            raise forms.ValidationError(f"{label}: nilai {angka} harus di antara {batas_min}–{batas_maks}.")
        if angka not in hasil:
            hasil.append(angka)
    return sorted(hasil)


# ---------------------------------------------------------------------------
# Satuan Pendidikan
# ---------------------------------------------------------------------------
FIELDSET_SATUAN = [
    (
        "Identitas Satuan Pendidikan",
        [
            "npsn", "nama", "jenjang", "nss", "nis", "status_sekolah", "akreditasi",
            "tahun_berdiri", "tahun_beroperasi", "alamat", "desa", "kecamatan", "kabupaten",
            "provinsi", "kode_pos", "telepon", "email", "website", "waktu_belajar", "status_tanah",
            "luas_tanah", "luas_bangunan", "daya_listrik", "kapasitas_bandwidth",
        ],
    ),
    (
        "Kepala Sekolah, Bendahara, Komite, dan Dinas",
        [
            "nama_kepala", "nip_kepala", "pangkat_kepala", "golongan_kepala", "tempat_lahir_kepala",
            "tanggal_lahir_kepala", "agama_kepala", "jenis_kelamin_kepala", "alamat_kepala", "hp_kepala",
            "pendidikan_kepala", "tmt_cpns_kepala", "tmt_kepsek", "nama_bendahara", "nip_bendahara",
            "nama_komite", "nip_komite", "nama_pengawas", "nip_pengawas", "nama_kepala_dinas",
            "nip_kepala_dinas", "pangkat_kepala_dinas", "dinas_induk", "nama_kabupaten_dinas",
            "alamat_dinas", "tempat_ttd", "tanggal_ttd",
        ],
    ),
    (
        "Data Guru, Siswa, dan Keuangan",
        [
            "jumlah_guru_asn", "jumlah_guru_nonasn", "jumlah_tendik_asn", "jumlah_tendik_nonasn",
            "jumlah_siswa", "jumlah_rombel", "dana_bos", "dana_pbpsd", "dana_komite", "aktif",
        ],
    ),
    (
        "Visi, Misi, Tujuan, dan Catatan Profil",
        ["visi", "indikator_visi", "misi", "tujuan", "potensi_daerah", "catatan_sarpras"],
    ),
]


class SatuanPendidikanForm(forms.ModelForm):
    """Form identitas satuan pendidikan lengkap (dipakai ulang untuk semua dokumen)."""

    data_peserta_didik_teks = forms.CharField(
        label="Data peserta didik per kelas (JSON)",
        required=False,
        widget=forms.Textarea(attrs={"rows": 5, "class": "input mono"}),
        help_text='Contoh: [{"kelas": "I", "rombel": 1, "l": 8, "p": 7, "jml": 15}]',
    )
    data_peserta_didik_agama_teks = forms.CharField(
        label="Data peserta didik menurut agama (JSON)",
        required=False,
        widget=forms.Textarea(attrs={"rows": 4, "class": "input mono"}),
        help_text='Contoh: [{"agama": "Islam", "kelas": {"I": 10, "VI": 12}, "jumlah": 22}]',
    )
    prestasi_teks = forms.CharField(
        label="Prestasi sekolah (JSON)",
        required=False,
        widget=forms.Textarea(attrs={"rows": 4, "class": "input mono"}),
        help_text='Contoh: [{"jenis": "Olimpiade Sains", "tingkat": "Kabupaten", "peringkat": "Juara 2", "tahun": 2026}]',
    )
    data_tambahan_teks = forms.CharField(
        label="Data tambahan (JSON)",
        required=False,
        widget=forms.Textarea(attrs={"rows": 4, "class": "input mono"}),
        help_text='Contoh: {"catatan_profil": "...", "landasan_hukum_tambahan": ["Perbup ..."]}',
    )

    fieldsets = FIELDSET_SATUAN

    class Meta:
        model = SatuanPendidikan
        exclude = [
            "data_peserta_didik", "data_peserta_didik_agama", "prestasi", "data_tambahan",
            "dibuat_pada", "diperbarui_pada",
        ]
        widgets = {
            "visi": forms.Textarea(attrs={"rows": 3}),
            "indikator_visi": forms.Textarea(attrs={"rows": 3}),
            "misi": forms.Textarea(attrs={"rows": 4}),
            "tujuan": forms.Textarea(attrs={"rows": 4}),
            "potensi_daerah": forms.Textarea(attrs={"rows": 3}),
            "catatan_sarpras": forms.Textarea(attrs={"rows": 3}),
            "tanggal_lahir_kepala": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "tanggal_ttd": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "email": forms.EmailInput(),
            "luas_tanah": forms.NumberInput(attrs={"step": "0.01"}),
            "luas_bangunan": forms.NumberInput(attrs={"step": "0.01"}),
            "dana_bos": forms.NumberInput(attrs={"step": "1"}),
            "dana_pbpsd": forms.NumberInput(attrs={"step": "1"}),
            "dana_komite": forms.NumberInput(attrs={"step": "1"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        inst = self.instance
        if inst and inst.pk:
            self.fields["data_peserta_didik_teks"].initial = json.dumps(inst.data_peserta_didik or [], ensure_ascii=False, indent=2)
            self.fields["data_peserta_didik_agama_teks"].initial = json.dumps(inst.data_peserta_didik_agama or [], ensure_ascii=False, indent=2)
            self.fields["prestasi_teks"].initial = json.dumps(inst.prestasi or [], ensure_ascii=False, indent=2)
            self.fields["data_tambahan_teks"].initial = json.dumps(inst.data_tambahan or {}, ensure_ascii=False, indent=2)
        else:
            self.fields["data_peserta_didik_teks"].initial = "[]"
            self.fields["data_peserta_didik_agama_teks"].initial = "[]"
            self.fields["prestasi_teks"].initial = "[]"
            self.fields["data_tambahan_teks"].initial = "{}"
        _beri_gaya(self)
        for f in ("data_peserta_didik_teks", "data_peserta_didik_agama_teks", "prestasi_teks", "data_tambahan_teks"):
            self.fields[f].widget.attrs.setdefault("class", "input mono")

    def _json(self, nama: str, default):
        teks = (self.cleaned_data.get(nama) or "").strip()
        if not teks:
            return default
        try:
            data = json.loads(teks)
        except ValueError as exc:
            raise forms.ValidationError(f"{self.fields[nama].label}: JSON tidak valid ({exc}).")
        if default is list and not isinstance(data, list):
            raise forms.ValidationError(f"{self.fields[nama].label}: harus berupa daftar (array JSON).")
        if default is dict and not isinstance(data, dict):
            raise forms.ValidationError(f"{self.fields[nama].label}: harus berupa objek (object JSON).")
        return data

    def clean(self):
        cleaned = super().clean()
        try:
            cleaned["_data_peserta_didik"] = self._json("data_peserta_didik_teks", list)
            cleaned["_data_peserta_didik_agama"] = self._json("data_peserta_didik_agama_teks", list)
            cleaned["_prestasi"] = self._json("prestasi_teks", list)
            cleaned["_data_tambahan"] = self._json("data_tambahan_teks", dict)
        except forms.ValidationError as exc:
            self.add_error(None, exc)
        cleaned["npsn"] = (cleaned.get("npsn") or "").strip()
        cleaned["nama"] = (cleaned.get("nama") or "").strip()
        return cleaned

    def save(self, commit=True):
        inst = super().save(commit=False)
        inst.data_peserta_didik = self.cleaned_data.get("_data_peserta_didik", [])
        inst.data_peserta_didik_agama = self.cleaned_data.get("_data_peserta_didik_agama", [])
        inst.prestasi = self.cleaned_data.get("_prestasi", [])
        inst.data_tambahan = self.cleaned_data.get("_data_tambahan", {})
        if commit:
            inst.save()
        return inst


# ---------------------------------------------------------------------------
# Impor identitas dari bridge
# ---------------------------------------------------------------------------
class ImporIdentitasForm(forms.Form):
    tahun_penjab = forms.ChoiceField(label="Ambil pejabat dari tahun", required=False)
    timpa = forms.BooleanField(
        label="Timpa data yang sudah ada",
        required=False,
        help_text="Jika tidak dicentang, hanya field yang masih kosong yang diisi.",
    )

    def __init__(self, *args, **kwargs):
        from bridge.models import PenjabTahun

        super().__init__(*args, **kwargs)
        pilihan = [("", "Tahun terbaru")]
        for th in PenjabTahun.objects.order_by("-tahun").values_list("tahun", flat=True):
            pilihan.append((str(th), str(th)))
        self.fields["tahun_penjab"].choices = pilihan
        _beri_gaya(self)


# ---------------------------------------------------------------------------
# Rapor Pendidikan
# ---------------------------------------------------------------------------
class UploadRaporForm(forms.Form):
    satuan = forms.ModelChoiceField(
        label="Satuan pendidikan",
        queryset=SatuanPendidikan.objects.filter(aktif=True).order_by("nama"),
        empty_label="— pilih satuan pendidikan —",
    )
    tahun = forms.IntegerField(
        label="Tahun Rapor Pendidikan",
        min_value=2000,
        max_value=2100,
        initial=TAHUN_INI,
        help_text="Contoh: Rapor Pendidikan 2026 dipakai untuk menyusun PBD 2027.",
    )
    file = forms.FileField(
        label="Berkas Rapor Pendidikan (.xlsx)",
        help_text="Gunakan berkas unduhan resmi Rapor Pendidikan berformat Excel (.xlsx).",
    )

    def clean_file(self):
        berkas = self.cleaned_data.get("file")
        if not berkas:
            raise forms.ValidationError("Pilih berkas Rapor Pendidikan.")
        if not (berkas.name or "").lower().endswith(".xlsx"):
            raise forms.ValidationError("Berkas Rapor Pendidikan harus berformat .xlsx.")
        if berkas.size > 25 * 1024 * 1024:
            raise forms.ValidationError("Ukuran berkas melebihi 25 MB.")
        return berkas

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _beri_gaya(self)


# ---------------------------------------------------------------------------
# Generate dokumen
# ---------------------------------------------------------------------------
class GenerateForm(forms.Form):
    satuan = forms.ModelChoiceField(
        label="Satuan pendidikan",
        queryset=SatuanPendidikan.objects.filter(aktif=True).order_by("nama"),
        empty_label="— pilih satuan pendidikan —",
    )
    rapor = forms.ModelChoiceField(
        label="Rapor Pendidikan",
        queryset=RaporPendidikan.objects.select_related("satuan").order_by("-tahun", "satuan__nama"),
        empty_label="— pilih rapor —",
        help_text="Rapor menentukan baseline, prioritas, dan akar masalah.",
    )
    jenis = forms.ChoiceField(label="Jenis dokumen", choices=DokumenPerencanaan.JENIS, initial="RKT_RKAS")
    tahun_awal = forms.IntegerField(label="Tahun awal", min_value=2000, max_value=2100, initial=TAHUN_INI + 1)
    tahun_akhir = forms.IntegerField(
        label="Tahun akhir (khusus RKJM)",
        min_value=2000,
        max_value=2110,
        required=False,
        help_text="Untuk RKT & RKAS tahun akhir otomatis sama dengan tahun awal. Untuk RKJM, isi tahun akhir periode (mis. 4 tahun).",
    )
    pakai_ai = forms.BooleanField(
        label="Perkaya narasi dengan AI (opsional)",
        required=False,
        help_text="Hanya berpengaruh bila Konfigurasi AI aktif. Bila gagal/nonaktif, narasi deterministik tetap dipakai.",
    )
    catatan = forms.CharField(
        label="Catatan penyusun (opsional)",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _beri_gaya(self)

    def clean(self):
        cleaned = super().clean()
        satuan = cleaned.get("satuan")
        rapor = cleaned.get("rapor")
        jenis = cleaned.get("jenis")
        tahun_awal = cleaned.get("tahun_awal")
        tahun_akhir = cleaned.get("tahun_akhir")
        if satuan and rapor and rapor.satuan_id != satuan.pk:
            self.add_error("rapor", "Rapor Pendidikan yang dipilih bukan milik satuan pendidikan tersebut.")
        if jenis == "RKT_RKAS" and tahun_awal:
            tahun_akhir = tahun_awal
            cleaned["tahun_akhir"] = tahun_awal
        if jenis == "RKJM":
            if not tahun_akhir:
                tahun_akhir = (tahun_awal + 3) if tahun_awal else None
                cleaned["tahun_akhir"] = tahun_akhir
            if tahun_awal and tahun_akhir:
                if tahun_akhir <= tahun_awal:
                    self.add_error("tahun_akhir", "Tahun akhir RKJM harus lebih besar dari tahun awal.")
                elif tahun_akhir - tahun_awal > 10:
                    self.add_error("tahun_akhir", "Periode RKJM maksimal 10 tahun.")
        return cleaned


# ---------------------------------------------------------------------------
# Edit program / anggaran
# ---------------------------------------------------------------------------
class ItemProgramForm(forms.ModelForm):
    bulan_csv = forms.CharField(
        label="Bulan pelaksanaan (1–12)",
        required=False,
        help_text="Isi nomor bulan dipisah koma, contoh: 7, 8, 10.",
    )
    tahun_targets_csv = forms.CharField(
        label="Tahun target (khusus RKJM)",
        required=False,
        help_text="Isi indeks tahun ke- dipisah koma, contoh: 1, 2, 3, 4. Untuk RKT/RKAS isi 1.",
    )

    class Meta:
        model = ItemProgram
        fields = [
            "tahun_ke", "prioritas", "indikator_kode", "indikator_nama", "capaian",
            "akar_kode", "akar_nama", "akar_level1", "benahi", "kegiatan", "penjelasan",
            "perlu_biaya", "estimasi_biaya", "sumber_pembiayaan", "label_sumber_dana",
            "status_penanda", "catatan_penanda", "status_verifikasi", "catatan_verifikasi",
        ]
        widgets = {
            "penjelasan": forms.Textarea(attrs={"rows": 3}),
            "catatan_penanda": forms.Textarea(attrs={"rows": 2}),
            "catatan_verifikasi": forms.Textarea(attrs={"rows": 2}),
            "estimasi_biaya": forms.NumberInput(attrs={"step": "1"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        inst = self.instance
        if inst and inst.pk:
            self.fields["bulan_csv"].initial = ", ".join(str(b) for b in (inst.bulan or []))
            self.fields["tahun_targets_csv"].initial = ", ".join(str(t) for t in (inst.tahun_targets or []))
        else:
            self.fields["bulan_csv"].initial = "7, 8"
            self.fields["tahun_targets_csv"].initial = "1"
        _beri_gaya(self)

    def clean_bulan_csv(self):
        return _parse_daftar_angka(self.cleaned_data.get("bulan_csv") or "", 1, 12, "Bulan pelaksanaan")

    def clean_tahun_targets_csv(self):
        return _parse_daftar_angka(self.cleaned_data.get("tahun_targets_csv") or "", 1, 10, "Tahun target")

    def save(self, commit=True):
        inst = super().save(commit=False)
        inst.bulan = self.cleaned_data.get("bulan_csv") or []
        inst.tahun_targets = self.cleaned_data.get("tahun_targets_csv") or [inst.tahun_ke or 1]
        if inst.tahun_targets and not inst.tahun_ke:
            inst.tahun_ke = inst.tahun_targets[0]
        if commit:
            inst.save()
        return inst


class ItemAnggaranForm(forms.ModelForm):
    BULAN = [(i, BULAN_PANJANG[i - 1]) for i in range(1, 13)]

    bulan = forms.TypedChoiceField(label="Bulan dianggarkan", choices=BULAN, coerce=int, initial=7)

    class Meta:
        model = ItemAnggaran
        fields = [
            "program", "tahun_ke", "prioritas", "indikator_nama", "kegiatan_benahi",
            "penjelasan", "kegiatan_arkas", "uraian", "kode_rekening", "bulan", "jumlah",
            "satuan", "harga_satuan", "sumber_pembiayaan", "label_sumber_dana",
            "status_penanda", "perlu_validasi", "catatan_penyesuaian",
        ]
        widgets = {
            "penjelasan": forms.Textarea(attrs={"rows": 2}),
            "catatan_penyesuaian": forms.Textarea(attrs={"rows": 2}),
            "jumlah": forms.NumberInput(attrs={"step": "0.01"}),
            "harga_satuan": forms.NumberInput(attrs={"step": "1"}),
        }
        help_texts = {
            "sumber_pembiayaan": "Kegiatan prioritas tidak harus memakai dana BOS. Pilih BOS, Non-BOS, atau Belum ditentukan untuk ditinjau manual.",
            "status_penanda": "Pilih 'Disetujui manual' setelah Anda menetapkan sumber dana.",
            "perlu_validasi": "Centang bila baris masih perlu divalidasi bendahara/kepala sekolah.",
            "label_sumber_dana": "Contoh: BOS Reguler, Komite Sekolah, PBPSD/APBD, Swadaya, Kemitraan.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk and self.instance.dokumen_id:
            self.fields["program"].queryset = ItemProgram.objects.filter(dokumen_id=self.instance.dokumen_id).order_by("urutan")
        self.fields["program"].required = False
        _beri_gaya(self)

    def clean(self):
        cleaned = super().clean()
        sumber = cleaned.get("sumber_pembiayaan")
        status = cleaned.get("status_penanda")
        if "perlu_validasi" not in self.cleaned_data:
            cleaned["perlu_validasi"] = sumber == "BELUM_DITENTUKAN"
        if status == "MANUAL" and sumber in ("BOS", "NON_BOS"):
            cleaned["perlu_validasi"] = False
        return cleaned


# ---------------------------------------------------------------------------
# Evaluasi manual
# ---------------------------------------------------------------------------
class EvaluasiManualForm(forms.Form):
    status = forms.ChoiceField(
        label="Status evaluasi",
        choices=EvaluasiDokumen.STATUS,
        initial="PERLU_REVISI",
    )
    skor = forms.IntegerField(
        label="Skor (0–100)",
        min_value=0,
        max_value=100,
        required=False,
        help_text="Kosongkan untuk memakai skor hasil evaluasi otomatis.",
    )
    catatan = forms.CharField(
        label="Catatan evaluator",
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _beri_gaya(self)


# ---------------------------------------------------------------------------
# Dokumen acuan (analisis relevansi)
# ---------------------------------------------------------------------------
class UploadAcuanForm(forms.Form):
    satuan = forms.ModelChoiceField(
        label="Satuan pendidikan",
        queryset=SatuanPendidikan.objects.filter(aktif=True).order_by("nama"),
        required=False,
        empty_label="— opsional, ikuti rapor —",
    )
    rapor = forms.ModelChoiceField(
        label="Bandingkan dengan Rapor Pendidikan",
        queryset=RaporPendidikan.objects.select_related("satuan").order_by("-tahun", "satuan__nama"),
        required=False,
        empty_label="— pilih rapor (atau pakai rapor terbaru satuan) —",
    )
    jenis = forms.ChoiceField(
        label="Jenis dokumen acuan",
        choices=DokumenAcuan.JENIS,
        initial="RKT_RKAS",
    )
    file = forms.FileField(
        label="Berkas dokumen acuan (.docx)",
        help_text="Unggah dokumen RKT/RKAS/RKJM lama untuk dinilai relevansinya terhadap Rapor Pendidikan terbaru.",
    )

    def clean_file(self):
        berkas = self.cleaned_data.get("file")
        if not berkas:
            raise forms.ValidationError("Pilih berkas dokumen acuan.")
        if not (berkas.name or "").lower().endswith(".docx"):
            raise forms.ValidationError("Dokumen acuan harus berformat .docx.")
        if berkas.size > 30 * 1024 * 1024:
            raise forms.ValidationError("Ukuran berkas melebihi 30 MB.")
        return berkas

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _beri_gaya(self)


# ---------------------------------------------------------------------------
# Konfigurasi AI
# ---------------------------------------------------------------------------
class KonfigurasiAIForm(forms.ModelForm):
    api_key = forms.CharField(
        label="API Key",
        required=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password", "placeholder": "Kosongkan untuk mempertahankan key yang tersimpan"}),
        help_text="Disimpan lokal di database aplikasi (tidak ditanam di kode). Dapat juga diatur lewat env PBD_AI_API_KEY.",
    )

    class Meta:
        model = KonfigurasiAI
        fields = ["aktif", "base_url", "model", "catatan"]
        widgets = {
            "catatan": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _beri_gaya(self)

    def clean_api_key(self):
        baru = (self.cleaned_data.get("api_key") or "").strip()
        if baru:
            return baru
        lama = (self.instance.api_key or "") if self.instance and self.instance.pk else ""
        if not lama:
            lama = KonfigurasiAI.objects.filter(pk=1).values_list("api_key", flat=True).first() or ""
        return lama

    def save(self, commit=True):
        # api_key adalah field tambahan di luar Meta.fields, jadi harus ditulis manual.
        instance = super().save(commit=False)
        instance.api_key = (self.cleaned_data.get("api_key") or "").strip()
        if commit:
            instance.save()
        return instance

    def clean_base_url(self):
        url = (self.cleaned_data.get("base_url") or "").strip().rstrip("/")
        if url and not url.startswith(("http://", "https://")):
            raise forms.ValidationError("Base URL harus diawali http:// atau https://.")
        return url or "https://api.openai.com/v1"
