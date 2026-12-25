import calendar

from django import forms
from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.forms import PasswordChangeForm, SetPasswordForm

from .akun import peran_pengguna, pisah_nama, terapkan_peran
from .mapping import BULAN_ID, format_rupiah
from .models import KelompokBelanja, ProfilSekolah, SumberDana, Transaksi
from .pajak import PAJAK_FIELDS, aturan_pajak, deskripsi_aturan_pajak, hitung_pajak_otomatis, total_pajak
from .services import kelompok_untuk_kode, peta_kelompok_override, rapbs_induk_bulanan

User = get_user_model()

PILIHAN_PERAN = [
    ("admin", "Admin — akses penuh + kelola akun"),
    ("bendahara", "Bendahara — sync, transaksi, cetak, pengaturan"),
    ("pimpinan", "Pimpinan — hanya melihat"),
]
HELP_SANDI = (
    "Minimal 8 karakter; tidak boleh seluruhnya angka, terlalu umum, "
    "atau terlalu mirip nama/username/email."
)


def _beri_gaya(form) -> None:
    for field in form.fields.values():
        css = "input"
        if isinstance(field.widget, (forms.CheckboxInput, forms.RadioSelect)):
            css = ""
        existing = field.widget.attrs.get("class", "")
        field.widget.attrs["class"] = (existing + " " + css).strip()


class _StylableForm(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _beri_gaya(self)


class RapbsIndukSelect(forms.Select):
    """Select anggaran induk RAPBS bulanan (per kode rekening) dengan data atribut."""

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex=subindex, attrs=attrs)
        obj = getattr(self, "induk_map", {}).get(str(value))
        if obj is not None:
            kel = getattr(self, "kelompok_map", {}).get(obj.kunci) or getattr(obj, "kelompok_efektif", None)
            bps = aturan_pajak(obj.kode_rekening)
            option["attrs"].update(
                {
                    "data-kode-rekening": obj.kode_rekening or "",
                    "data-uraian": obj.uraian or "",
                    "data-jumlah": obj.jumlah or 0,
                    "data-terpakai": obj.terpakai or 0,
                    "data-sisa": max(obj.sisa, 0),
                    "data-kelompok-id": kel.id if kel else "",
                    "data-kelompok-nama": kel.nama if kel else "Tidak terpetakan",
                    "data-kelompok-kode": kel.kode if kel else "",
                    "data-pajak-ppn": bps["pajak_ppn"],
                    "data-pajak-pph21": bps["pajak_pph21"],
                    "data-pajak-pph22": bps["pajak_pph22"],
                    "data-pajak-pph23": bps["pajak_pph23"],
                    "data-pajak-pph4": bps["pajak_pph4"],
                    "data-pajak-info": deskripsi_aturan_pajak(obj.kode_rekening),
                }
            )
        return option


# Nama lama dipertahankan agar impor yang sudah ada tetap berjalan.
RapbsPeriodeSelect = RapbsIndukSelect


class TransaksiLokalForm(_StylableForm):
    tahun = forms.IntegerField(label="Tahun anggaran", min_value=2000, max_value=2100)
    sumber_dana = forms.ModelChoiceField(label="Sumber dana", queryset=SumberDana.objects.all(), empty_label="— pilih —")
    tanggal = forms.DateField(
        label="Tanggal pencatatan BKU",
        widget=forms.DateInput(attrs={"type": "date"}),
        help_text="Tanggal saat dana tunai/non tunai tersedia dan dicatat di BKU; menentukan bulan aktif BKU.",
    )
    tanggal_kegiatan = forms.DateField(
        label="Tanggal kegiatan/transaksi nyata (opsional)",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
        help_text=(
            "Isi bila kegiatan/transaksi sudah terjadi sebelum dana tersedia/dicatat. "
            "Kosongkan bila sama dengan tanggal pencatatan BKU. Tanggal ini dipakai pada uraian BEND26."
        ),
    )
    no_bukti = forms.CharField(label="No. bukti", max_length=64, required=False)
    kode_bku = forms.ChoiceField(label="Jenis BKU", choices=[("BPU", "BPU — Kas Keluar"), ("BNU", "BNU — Terima Dana")])
    metode_pembayaran = forms.ChoiceField(
        label="Kriteria pembayaran",
        choices=Transaksi.METODE_PEMBAYARAN,
        widget=forms.RadioSelect(attrs={"class": "radio-group"}),
        required=True,
        help_text="Wajib dipilih salah satu: Tunai, SIPLah, atau Ekstrakurikuler.",
    )
    rapbs_periode = forms.ChoiceField(
        label="Anggaran induk (RAPBS bulanan)",
        choices=[],
        required=False,
        widget=RapbsIndukSelect,
        help_text=(
            "Khusus BPU. Pilihan berupa induk per kode rekening (detail barang digabung, jumlah tetap sama), "
            "hanya bulan transaksi ini atau sebelumnya yang dapat dipilih, harus sudah terpetakan ke kelompok pagu, "
            "dan pilihan yang anggarannya sudah habis digunakan tidak ditampilkan. "
            "Kelompok pagu mengikuti kode rekening anggaran induk, bukan uraian."
        ),
    )
    kode_rekening = forms.CharField(label="Kode rekening", max_length=40, required=False)
    uraian = forms.CharField(label="Uraian", widget=forms.Textarea(attrs={"rows": 2}), required=False)
    saldo = forms.IntegerField(label="Nilai (Rp)", min_value=0, required=False)
    kelompok = forms.ModelChoiceField(
        label="Kelompok belanja",
        queryset=KelompokBelanja.objects.all(),
        empty_label="— otomatis dari mapping —",
        required=False,
        help_text=(
            "Terisi otomatis dari pemetaan kode rekening anggaran / override mapping; "
            "tidak mengikuti uraian bebas."
        ),
    )
    teks_bend26 = forms.CharField(
        label="Teks BEND26 (opsional)",
        required=False,
        widget=forms.Textarea(attrs={"rows": 4}),
        help_text="Dibiarkan kosong = dibuat otomatis dari uraian, RAPBS, dan program.",
    )
    bkp_rek = forms.CharField(label="BKP Rek (opsional)", max_length=64, required=False)
    pajak_otomatis = forms.BooleanField(
        label="Hitung pajak otomatis dari kode rekening",
        required=False,
        initial=True,
        help_text=(
            "Aktif: pajak dipungut dihitung otomatis dari kode rekening anggaran dan nilai bruto. "
            "Nonaktif: isi nominal pajak manual. Pajak hanya informasi BEND26, tidak mengurangi saldo BKU/pagu."
        ),
    )
    pajak_ppn = forms.IntegerField(
        label="PPN (Rp)", min_value=0, required=False, initial=0,
        widget=forms.NumberInput(attrs={"min": 0, "step": 1}),
    )
    pajak_pph21 = forms.IntegerField(
        label="PPh 21 (Rp)", min_value=0, required=False, initial=0,
        widget=forms.NumberInput(attrs={"min": 0, "step": 1}),
    )
    pajak_pph22 = forms.IntegerField(
        label="PPh 22 (Rp)", min_value=0, required=False, initial=0,
        widget=forms.NumberInput(attrs={"min": 0, "step": 1}),
    )
    pajak_pph23 = forms.IntegerField(
        label="PPh 23 2% (Rp)", min_value=0, required=False, initial=0,
        widget=forms.NumberInput(attrs={"min": 0, "step": 1}),
    )
    pajak_pph4 = forms.IntegerField(
        label="PHR / Pajak Daerah 8% (Rp)", min_value=0, required=False, initial=0,
        widget=forms.NumberInput(attrs={"min": 0, "step": 1}),
    )

    def __init__(
        self,
        *args,
        tahun: int | None = None,
        sumber_dana_id: int | None = None,
        bulan: int | None = None,
        tahun_fixed: int | None = None,
        bulan_fixed: int | None = None,
        mode: str = "baru",
        kecuali_pk: int | None = None,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.mode = mode
        self.tahun_fixed = tahun_fixed
        self.bulan_fixed = bulan_fixed
        self.kecuali_pk = kecuali_pk

        if tahun_fixed and bulan_fixed:
            _, akhir = calendar.monthrange(tahun_fixed, bulan_fixed)
            self.fields["tanggal"].widget.attrs["min"] = f"{tahun_fixed}-{bulan_fixed:02d}-01"
            self.fields["tanggal"].widget.attrs["max"] = f"{tahun_fixed}-{bulan_fixed:02d}-{akhir:02d}"
        if tahun_fixed:
            self.fields["tahun"].widget.attrs["readonly"] = "readonly"

        tahun_qs = tahun_fixed or tahun
        bulan_qs = bulan_fixed or bulan
        field_rp = self.fields["rapbs_periode"]
        self._induk_map = {}
        if tahun_qs and bulan_qs and sumber_dana_id:
            daftar = list(
                rapbs_induk_bulanan(tahun_qs, sumber_dana_id, bulan_qs, kecuali_pk=kecuali_pk)
            )
            override_map = peta_kelompok_override()
            kelompok_by_kode = {k.kode: k for k in KelompokBelanja.objects.all()}
            pilihan = [("", "— pilih anggaran induk —")]
            induk_map = {}
            kelompok_map = {}
            for obj in daftar:
                if obj.habis:
                    continue
                kel = kelompok_untuk_kode(obj.kode_rekening, override_map, kelompok_by_kode)
                obj.kelompok_efektif = kel
                induk_map[obj.kunci] = obj
                kelompok_map[obj.kunci] = kel
                label = obj.label
                if kel is not None:
                    label = f"{label} \u00b7 [{kel.nama}]"
                pilihan.append((obj.kunci, label))
            field_rp.choices = pilihan
            self._induk_map = induk_map
            field_rp.widget.induk_map = induk_map
            field_rp.widget.kelompok_map = kelompok_map
        else:
            field_rp.choices = [("", "— pilih anggaran induk —")]
            field_rp.widget.induk_map = {}
            field_rp.widget.kelompok_map = {}

    def clean_tanggal(self):
        tanggal = self.cleaned_data["tanggal"]
        if self.tahun_fixed and tanggal.year != self.tahun_fixed:
            raise forms.ValidationError(f"Tanggal harus berada di tahun {self.tahun_fixed}.")
        if self.bulan_fixed and tanggal.month != self.bulan_fixed:
            nama = BULAN_ID[self.bulan_fixed - 1]
            tahun = self.tahun_fixed or tanggal.year
            raise forms.ValidationError(f"Tanggal harus berada di bulan {nama} {tahun}.")
        return tanggal

    def clean_tanggal_kegiatan(self):
        tanggal_kegiatan = self.cleaned_data.get("tanggal_kegiatan")
        tanggal = self.cleaned_data.get("tanggal")
        if tanggal_kegiatan and tanggal and tanggal_kegiatan > tanggal:
            raise forms.ValidationError(
                "Tanggal kegiatan/transaksi nyata tidak boleh setelah tanggal pencatatan BKU."
            )
        return tanggal_kegiatan

    def clean(self):
        cleaned = super().clean()
        kode_bku = (cleaned.get("kode_bku") or "BPU").upper()
        kunci_rp = cleaned.get("rapbs_periode") or ""
        rp = self._induk_map.get(kunci_rp) if kunci_rp else None
        if kunci_rp and rp is None:
            self.add_error(
                "rapbs_periode",
                "Pilihan anggaran induk tidak tersedia untuk bulan/sumber dana ini.",
            )
        if rp is not None and rp.habis:
            self.add_error(
                "rapbs_periode",
                "Anggaran induk ini sudah habis digunakan. Pilih anggaran induk lain.",
            )
        if kode_bku == "BNU":
            # BKU penerimaan tidak memakai rincian belanja; isian diambil dari field manual.
            cleaned["rapbs_periode"] = None
            if not (cleaned.get("kode_rekening") or "").strip():
                self.add_error("kode_rekening", "Kode rekening wajib diisi untuk BNU.")
            if not (cleaned.get("uraian") or "").strip():
                self.add_error("uraian", "Uraian wajib diisi untuk BNU.")
            if not cleaned.get("saldo"):
                self.add_error("saldo", "Nilai wajib diisi dan lebih dari 0 untuk BNU.")
            kode_bnu = (cleaned.get("kode_rekening") or "").strip()
            kel_bnu = kelompok_untuk_kode(kode_bnu) if kode_bnu else None
            if kel_bnu is not None:
                cleaned["kelompok"] = kel_bnu
            elif not cleaned.get("kelompok"):
                self.add_error(
                    "kelompok",
                    "Pilih kelompok belanja untuk BKU penerimaan (BNU) atau atur pemetaan kode rekeningnya.",
                )
            for field in PAJAK_FIELDS:
                cleaned[field] = 0
            cleaned["pajak_otomatis"] = False
            return cleaned

        if rp is not None:
            cleaned["rapbs_periode"] = rp
            tanggal = cleaned.get("tanggal")
            if tanggal and rp.bulan > tanggal.month:
                self.add_error(
                    "rapbs_periode",
                    "Anggaran induk bulan ini tidak boleh dipakai untuk BKU bulan sebelumnya.",
                )
            if cleaned.get("tahun") and rp.versi.tahun != cleaned.get("tahun"):
                self.add_error("rapbs_periode", "Anggaran induk berasal dari tahun anggaran yang berbeda.")
            sumber = cleaned.get("sumber_dana")
            if sumber and rp.versi.sumber_dana_id != sumber.id:
                self.add_error("rapbs_periode", "Anggaran induk berasal dari sumber dana yang berbeda.")
            kel = kelompok_untuk_kode(rp.kode_rekening)
            if kel is None:
                self.add_error(
                    "rapbs_periode",
                    "Anggaran induk ini belum terpetakan ke kelompok pagu. Atur pemetaan di menu Mapping Rekening.",
                )
            else:
                cleaned["kelompok"] = kel
            if not (cleaned.get("kode_rekening") or "").strip():
                cleaned["kode_rekening"] = rp.kode_rekening
            if not (cleaned.get("uraian") or "").strip():
                cleaned["uraian"] = rp.uraian
            sisa = max(rp.sisa, 0)
            if not cleaned.get("saldo"):
                cleaned["saldo"] = sisa
            elif int(cleaned.get("saldo") or 0) > sisa:
                self.add_error(
                    "saldo",
                    f"Nilai melebihi sisa anggaran induk {rp.kode_rekening} "
                    f"(sisa Rp {format_rupiah(sisa)}).",
                )
        if rp is None:
            cleaned["rapbs_periode"] = None
            self.add_error("rapbs_periode", "Anggaran induk wajib dipilih untuk BKU belanja (BPU).")

        # Pajak dipungut: default otomatis dari kode rekening & nilai bruto.
        # POST lama yang tidak mengirim field pajak sama sekali tetap dianggap otomatis.
        nilai_pajak = int(cleaned.get("saldo") or 0)
        ada_input_pajak = (
            any(k in self.data for k in ("pajak_otomatis",) + PAJAK_FIELDS)
            if self.is_bound else True
        )
        otomatis = bool(cleaned.get("pajak_otomatis")) if ada_input_pajak else True
        if otomatis:
            kode_pajak = rp.kode_rekening if rp is not None else (cleaned.get("kode_rekening") or "")
            dihitung = hitung_pajak_otomatis(kode_pajak, nilai_pajak)
            for field in PAJAK_FIELDS:
                cleaned[field] = dihitung[field]
            cleaned["pajak_otomatis"] = True
        else:
            for field in PAJAK_FIELDS:
                cleaned[field] = int(cleaned.get(field) or 0)
            cleaned["pajak_otomatis"] = False
            total = total_pajak({field: cleaned[field] for field in PAJAK_FIELDS})
            if total > nilai_pajak:
                self.add_error(
                    None,
                    f"Total pajak Rp {format_rupiah(total)} tidak boleh melebihi nilai transaksi "
                    f"Rp {format_rupiah(nilai_pajak)}.",
                )
        return cleaned

    def clean_tahun(self):
        tahun = self.cleaned_data["tahun"]
        if not (2000 <= tahun <= 2100):
            raise forms.ValidationError("Tahun tidak wajar.")
        if self.tahun_fixed and tahun != self.tahun_fixed:
            raise forms.ValidationError(f"Tahun harus {self.tahun_fixed}.")
        return tahun


class TransaksiArkassEditForm(_StylableForm):
    """Untuk transaksi hasil sync ARKAS: kolom khusus cetak & kriteria pembayaran."""

    metode_pembayaran = forms.ChoiceField(
        label="Kriteria pembayaran",
        choices=Transaksi.METODE_PEMBAYARAN,
        widget=forms.RadioSelect(attrs={"class": "radio-group"}),
        required=True,
        help_text="Wajib dipilih salah satu: Tunai, SIPLah, atau Ekstrakurikuler. Tidak ditimpa saat sinkronisasi ARKAS.",
    )
    tanggal_kegiatan = forms.DateField(
        label="Tanggal kegiatan/transaksi nyata (opsional)",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
        help_text=(
            "Isi bila kegiatan/transaksi terjadi sebelum tanggal pencatatan BKU. "
            "Dipakai pada uraian BEND26, sedangkan tanggal bawah tetap tanggal pencatatan BKU."
        ),
    )
    teks_bend26 = forms.CharField(
        label="Teks 'Yaitu untuk pembayaran …' pada BEND26",
        required=False,
        widget=forms.Textarea(attrs={"rows": 5}),
        help_text=(
            "Kosongkan untuk memakai teks otomatis dari data ARKAS. Bila teks otomatis, tanggal pada uraian "
            "memakai tanggal kegiatan/transaksi nyata (atau tanggal pencatatan BKU bila kosong)."
        ),
    )
    bkp_rek = forms.CharField(
        label="BKP Rek",
        max_length=64,
        required=False,
        help_text="Kosongkan untuk memakai kode rekening transaksi.",
    )


class SaldoAwalForm(_StylableForm):
    saldo_bank = forms.IntegerField(
        label="Saldo Awal Bank / Non Tunai (Rp)",
        min_value=0,
        required=False,
        help_text="Sisa saldo di bank pada awal bulan (diisi manual di awal tahun).",
    )
    saldo_tunai = forms.IntegerField(
        label="Saldo Awal Kas Tunai (Rp)",
        min_value=0,
        required=False,
        help_text="Sisa uang tunai di brankas/kas pada awal bulan.",
    )


class TransferKasForm(_StylableForm):
    tanggal = forms.DateField(
        label="Tanggal Tarik Tunai",
        widget=forms.DateInput(attrs={"type": "date"}),
        help_text="Otomatis membuat 2 baris BKU: Tarik Tunai (keluar Bank) dan Pergeseran Uang di Bank (masuk Kas Tunai).",
    )
    no_bukti = forms.CharField(label="No. bukti (opsional)", max_length=64, required=False)
    jumlah = forms.IntegerField(label="Nilai Tarik Tunai (Rp)", min_value=1)

    def __init__(self, *args, tahun: int | None = None, bulan: int | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.tahun_fixed = tahun
        self.bulan_fixed = bulan
        if tahun and bulan:
            _, akhir = calendar.monthrange(tahun, bulan)
            self.fields["tanggal"].widget.attrs["min"] = f"{tahun}-{bulan:02d}-01"
            self.fields["tanggal"].widget.attrs["max"] = f"{tahun}-{bulan:02d}-{akhir:02d}"

    def clean_tanggal(self):
        tanggal = self.cleaned_data["tanggal"]
        if self.tahun_fixed and self.bulan_fixed:
            if tanggal.year != self.tahun_fixed or tanggal.month != self.bulan_fixed:
                nama = BULAN_ID[self.bulan_fixed - 1]
                raise forms.ValidationError(f"Tanggal harus berada di bulan {nama} {self.tahun_fixed}.")
        return tanggal


class TerimaDanaForm(_StylableForm):
    """Form khusus Terima Dana dari Pusat: non tunai, tanpa RAPBS/pagu, 2 tahap per tahun."""

    tanggal = forms.DateField(
        label="Tanggal dana diterima",
        widget=forms.DateInput(attrs={"type": "date"}),
        help_text="Tanggal dana benar-benar diterima di rekening sekolah; menentukan bulan BKU.",
    )
    tanggal_transfer = forms.DateField(
        label="Tanggal transfer dari pusat",
        widget=forms.DateInput(attrs={"type": "date"}),
        help_text="Tanggal pusat melakukan transfer. Tidak boleh setelah tanggal dana diterima.",
    )
    tahap = forms.ChoiceField(
        label="Tahap penerimaan",
        choices=Transaksi.TAHAP_PENERIMAAN,
        widget=forms.RadioSelect(attrs={"class": "radio-group"}),
        help_text="Penerimaan dana dari pusat dalam satu tahun dicatat per tahap (Tahap 1 / Tahap 2).",
    )
    saldo = forms.IntegerField(
        label="Nominal diterima (Rp)",
        min_value=1,
        help_text="Seluruh penerimaan dari pusat dicatat sebagai saldo Bank / Non Tunai.",
    )
    no_bukti = forms.CharField(
        label="No. bukti / referensi (opsional)",
        max_length=64,
        required=False,
        help_text="Mis. nomor bukti transfer / surat keputusan penerimaan dana.",
    )
    keterangan = forms.CharField(
        label="Keterangan (opsional)",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Catatan tambahan; uraian BKU otomatis memuat 'Terima Dana dari Pusat Tahap ...'.",
    )

    def __init__(self, *args, tahun: int | None = None, bulan: int | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.tahun_fixed = tahun
        self.bulan_fixed = bulan
        if tahun and bulan:
            _, akhir = calendar.monthrange(tahun, bulan)
            self.fields["tanggal"].widget.attrs["min"] = f"{tahun}-{bulan:02d}-01"
            self.fields["tanggal"].widget.attrs["max"] = f"{tahun}-{bulan:02d}-{akhir:02d}"

    def clean_tanggal(self):
        tanggal = self.cleaned_data["tanggal"]
        if self.tahun_fixed and self.bulan_fixed:
            if tanggal.year != self.tahun_fixed or tanggal.month != self.bulan_fixed:
                nama = BULAN_ID[self.bulan_fixed - 1]
                raise forms.ValidationError(
                    f"Tanggal dana diterima harus berada di bulan {nama} {self.tahun_fixed}."
                )
        return tanggal

    def clean(self):
        cleaned = super().clean()
        tanggal = cleaned.get("tanggal")
        tanggal_transfer = cleaned.get("tanggal_transfer")
        if tanggal and tanggal_transfer and tanggal_transfer > tanggal:
            self.add_error(
                "tanggal_transfer",
                "Tanggal transfer dari pusat tidak boleh setelah tanggal dana diterima.",
            )
        return cleaned


class SetoranForm(_StylableForm):
    tanggal = forms.DateField(
        label="Tanggal pencatatan BKU",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    tanggal_kegiatan = forms.DateField(
        label="Tanggal kegiatan/transaksi nyata (opsional)",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    no_bukti = forms.CharField(label="No. bukti (opsional)", max_length=64, required=False)
    kode_bku = forms.ChoiceField(
        label="Arah mutasi",
        choices=[
            ("BNU", "Terima / masuk (BNU) — mis. Terima PPh / Terima SIPLah"),
            ("BPU", "Setor / keluar (BPU) — mis. Setor PPh / Setor SIPLah"),
        ],
    )
    metode_pembayaran = forms.ChoiceField(
        label="Kriteria pembayaran",
        choices=Transaksi.METODE_PEMBAYARAN,
        widget=forms.RadioSelect(attrs={"class": "radio-group"}),
        required=True,
        help_text="SIPLah → Bank/Non Tunai; Tunai & Ekstrakurikuler → Kas Tunai.",
    )
    kode_rekening = forms.CharField(label="Kode rekening (opsional)", max_length=40, required=False)
    uraian = forms.CharField(
        label="Uraian",
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Mis. Terima PPh 23 2% isi Toner / Setor PPh 21 Honor Ekstrakurikuler.",
    )
    saldo = forms.IntegerField(label="Nilai (Rp)", min_value=1)

    def __init__(self, *args, tahun: int | None = None, bulan: int | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.tahun_fixed = tahun
        self.bulan_fixed = bulan
        if tahun and bulan:
            _, akhir = calendar.monthrange(tahun, bulan)
            self.fields["tanggal"].widget.attrs["min"] = f"{tahun}-{bulan:02d}-01"
            self.fields["tanggal"].widget.attrs["max"] = f"{tahun}-{bulan:02d}-{akhir:02d}"

    def clean_tanggal(self):
        tanggal = self.cleaned_data["tanggal"]
        if self.tahun_fixed and self.bulan_fixed:
            if tanggal.year != self.tahun_fixed or tanggal.month != self.bulan_fixed:
                nama = BULAN_ID[self.bulan_fixed - 1]
                raise forms.ValidationError(f"Tanggal harus berada di bulan {nama} {self.tahun_fixed}.")
        return tanggal

    def clean_tanggal_kegiatan(self):
        tanggal_kegiatan = self.cleaned_data.get("tanggal_kegiatan")
        tanggal = self.cleaned_data.get("tanggal")
        if tanggal_kegiatan and tanggal and tanggal_kegiatan > tanggal:
            raise forms.ValidationError(
                "Tanggal kegiatan/transaksi nyata tidak boleh setelah tanggal pencatatan BKU."
            )
        return tanggal_kegiatan


class MappingForm(_StylableForm):
    kelompok = forms.ModelChoiceField(label="Kelompok belanja", queryset=KelompokBelanja.objects.all(), empty_label=None)


class ProfilForm(_StylableForm):
    class Meta:
        model = ProfilSekolah
        fields = ["nama", "kecamatan", "tempat_ttd", "label_lembar", "sub_kegiatan", "kegiatan"]

    nama = forms.CharField(label="Nama sekolah", max_length=200)
    kecamatan = forms.CharField(label="Kecamatan (label cetak)", max_length=120)
    tempat_ttd = forms.CharField(label="Tempat tanda tangan", max_length=100)
    label_lembar = forms.CharField(label="Label lembar BEND26", max_length=32)
    sub_kegiatan = forms.CharField(label="Sub kegiatan (teks BEND26)", max_length=200)
    kegiatan = forms.CharField(label="Kegiatan (teks BEND26)", max_length=200)


# ---------------------------------------------------------------------------
# Akun pengguna
# ---------------------------------------------------------------------------
class AkunSayaForm(_StylableForm):
    """Ubah nama lengkap dan email akun sendiri."""

    nama = forms.CharField(
        label="Nama lengkap",
        max_length=150,
        required=False,
        help_text="Ditampilkan di sidebar, audit log, dan sebagai identitas akun.",
        widget=forms.TextInput(attrs={"autocomplete": "name"}),
    )
    email = forms.EmailField(
        label="Email",
        max_length=254,
        required=False,
        help_text="Opsional; tidak dipakai untuk login.",
        widget=forms.EmailInput(attrs={"autocomplete": "email"}),
    )

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_email(self):
        email = (self.cleaned_data.get("email") or "").strip()
        if email and self.user is not None:
            if User.objects.filter(email__iexact=email).exclude(pk=self.user.pk).exists():
                raise forms.ValidationError("Email sudah dipakai akun lain.")
        return email

    def save(self):
        self.user.first_name, self.user.last_name = pisah_nama(self.cleaned_data.get("nama") or "")
        self.user.email = self.cleaned_data.get("email") or ""
        self.user.save(update_fields=["first_name", "last_name", "email"])
        return self.user


class GantiSandiForm(PasswordChangeForm):
    """Ganti kata sandi akun sendiri (wajib kata sandi saat ini)."""

    old_password = forms.CharField(
        label="Kata sandi saat ini",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password", "autofocus": True}),
    )
    new_password1 = forms.CharField(
        label="Kata sandi baru",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text=HELP_SANDI,
    )
    new_password2 = forms.CharField(
        label="Ulangi kata sandi baru",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _beri_gaya(self)


class PenggunaBaruForm(forms.ModelForm):
    """Administrator membuat akun pengguna baru."""

    nama = forms.CharField(
        label="Nama lengkap",
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
    )
    email = forms.EmailField(
        label="Email",
        max_length=254,
        required=False,
        widget=forms.EmailInput(attrs={"autocomplete": "off"}),
    )
    peran = forms.ChoiceField(label="Peran", choices=PILIHAN_PERAN, initial="bendahara")
    password1 = forms.CharField(
        label="Kata sandi awal",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text=HELP_SANDI,
    )
    password2 = forms.CharField(
        label="Ulangi kata sandi awal",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    class Meta:
        model = User
        fields = ["username"]
        widgets = {
            "username": forms.TextInput(attrs={"autocomplete": "off", "autocapitalize": "none", "spellcheck": "false"}),
        }
        labels = {"username": "Nama pengguna"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _beri_gaya(self)

    def clean_username(self):
        username = (self.cleaned_data.get("username") or "").strip()
        if username and User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Nama pengguna sudah dipakai akun lain.")
        return username

    def clean_email(self):
        email = (self.cleaned_data.get("email") or "").strip()
        if email and User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Email sudah dipakai akun lain.")
        return email

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get("password1") or ""
        p2 = cleaned.get("password2") or ""
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "Kata sandi tidak sama.")
        elif p1:
            calon = User(username=cleaned.get("username") or "", email=cleaned.get("email") or "")
            calon.first_name, calon.last_name = pisah_nama(cleaned.get("nama") or "")
            try:
                password_validation.validate_password(p1, calon)
            except forms.ValidationError as exc:
                self.add_error("password1", exc)
        return cleaned

    def save(self, commit=True):
        pengguna = super().save(commit=False)
        pengguna.first_name, pengguna.last_name = pisah_nama(self.cleaned_data.get("nama") or "")
        pengguna.email = self.cleaned_data.get("email") or ""
        pengguna.is_active = True
        if commit:
            pengguna.set_password(self.cleaned_data["password1"])
            pengguna.save()
            terapkan_peran(pengguna, self.cleaned_data.get("peran") or "bendahara")
        return pengguna


class PenggunaUbahForm(forms.ModelForm):
    """Administrator mengubah identitas, email, peran, dan status aktif akun."""

    nama = forms.CharField(
        label="Nama lengkap",
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
    )
    email = forms.EmailField(
        label="Email",
        max_length=254,
        required=False,
        widget=forms.EmailInput(attrs={"autocomplete": "off"}),
    )
    peran = forms.ChoiceField(label="Peran", choices=PILIHAN_PERAN)
    is_active = forms.BooleanField(
        label="Akun aktif",
        required=False,
        help_text="Hapus centang untuk menonaktifkan akun: tidak bisa login, riwayat & jejak audit tetap tersimpan.",
    )

    class Meta:
        model = User
        fields = ["is_active"]

    def __init__(self, *args, kunci_peran=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.kunci_peran = kunci_peran
        if self.instance and self.instance.pk:
            self.initial["nama"] = self.instance.get_full_name()
            self.initial["peran"] = peran_pengguna(self.instance)
        if kunci_peran:
            # Akun sendiri: cegah admin menurunkan peran / menonaktifkan dirinya sampai terkunci.
            self.initial["peran"] = "admin"
            self.initial["is_active"] = True
            self.fields["peran"].disabled = True
            self.fields["is_active"].disabled = True
            self.fields["peran"].help_text = "Peran akun sendiri dikunci agar tetap ada Administrator aktif."
            self.fields["is_active"].help_text = "Akun yang sedang dipakai tidak dapat dinonaktifkan."
        _beri_gaya(self)

    def clean_email(self):
        email = (self.cleaned_data.get("email") or "").strip()
        if email and self.instance.pk:
            if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
                raise forms.ValidationError("Email sudah dipakai akun lain.")
        return email

    def save(self, commit=True):
        pengguna = super().save(commit=False)
        pengguna.first_name, pengguna.last_name = pisah_nama(self.cleaned_data.get("nama") or "")
        pengguna.email = self.cleaned_data.get("email") or ""
        pengguna.is_active = True if self.kunci_peran else bool(self.cleaned_data.get("is_active"))
        if commit:
            pengguna.save()
            peran = "admin" if self.kunci_peran else (self.cleaned_data.get("peran") or "pimpinan")
            terapkan_peran(pengguna, peran)
        return pengguna


class ResetSandiForm(SetPasswordForm):
    """Administrator mereset kata sandi pengguna tanpa perlu kata sandi lama."""

    new_password1 = forms.CharField(
        label="Kata sandi baru",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password", "autofocus": True}),
        help_text=HELP_SANDI,
    )
    new_password2 = forms.CharField(
        label="Ulangi kata sandi baru",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _beri_gaya(self)
