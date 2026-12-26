"""Katalog aturan kegiatan & estimasi pembiayaan (engine deterministik).

Katalog ini menjadi "pengetahuan" bawaan modul agar RKT/RKAS dapat dihasilkan
tanpa AI dan tetap dapat diaudit. Setiap kegiatan dicocokkan berdasarkan kata
kunci; hasilnya tetap dapat diedit manual di UI. Penanda sumber pembiayaan
(BOS / NON_BOS / BELUM_DITENTUKAN) sengaja bervariasi untuk mengingatkan bahwa
kegiatan prioritas tidak harus selalu menggunakan dana BOS.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal


@dataclass(frozen=True)
class TemplateKegiatan:
    kunci: tuple[str, ...]
    nama_program: str
    penjelasan: str
    perlu_biaya: bool = True
    uraian: str = ""
    volume: Decimal = Decimal("1")
    satuan: str = "paket"
    harga_satuan: Decimal = Decimal("1000000")
    bulan: tuple[int, ...] = (7, 8)
    sumber: str = "BOS"
    label_sumber: str = "BOS Reguler"
    catatan: str = ""
    kode_rekening: str = ""


def _t(*args, **kwargs) -> TemplateKegiatan:
    return TemplateKegiatan(*args, **kwargs)


# Urutan penting: aturan spesifik lebih dulu.
KATALOG: tuple[TemplateKegiatan, ...] = (
    _t(
        ("komunitas belajar", "kombel", "kelompok belajar"),
        "Pelaksanaan komunitas belajar pendidik",
        "Forum belajar bersama pendidik secara rutin untuk berbagi praktik baik dan menyusun tindak lanjut perbaikan pembelajaran.",
        perlu_biaya=False,
        bulan=(2, 4, 6, 8, 10, 12),
        label_sumber="Tanpa biaya (internal sekolah)",
        catatan="Tidak memerlukan anggaran khusus; dapat terintegrasi dengan kegiatan rutin sekolah.",
    ),
    _t(
        ("refleksi", "supervisi", "monitoring dan evaluasi", "monev", "pembinaan guru"),
        "Pelaksanaan supervisi, refleksi, dan tindak lanjut pembelajaran",
        "Kepala sekolah dan guru melakukan refleksi berkala serta supervisi pembelajaran untuk perbaikan mutu.",
        perlu_biaya=False,
        bulan=(3, 6, 9, 11),
        label_sumber="Tanpa biaya (internal sekolah)",
        catatan="Dapat dilaksanakan tanpa anggaran khusus melalui jadwal rutin sekolah.",
    ),
    _t(
        ("pelatihan", "peningkatan kompetensi", "workshop", "iht", "bimtek", "orientasi", "pelatihan pembelajaran mendalam", "pengembangan diri"),
        "Peningkatan kompetensi pendidik dan tenaga kependidikan",
        "Pelatihan/workshop peningkatan kapasitas GTK sesuai akar masalah prioritas, dilanjutkan dengan implementasi di kelas.",
        perlu_biaya=True,
        uraian="Honorarium narasumber dan konsumsi kegiatan peningkatan kompetensi GTK",
        volume=Decimal("1"),
        satuan="paket",
        harga_satuan=Decimal("1500000"),
        bulan=(6, 7),
        sumber="BOS",
        label_sumber="BOS Reguler",
        catatan="Cek kesesuaian dengan komponen pembiayaan BOSP tahun berjalan.",
    ),
    _t(
        ("pemberdayaan perpustakaan", "buku", "koleksi", "nonteks", "buku teks"),
        "Pengadaan buku dan pemberdayaan perpustakaan",
        "Penambahan koleksi buku teks, buku pengayaan, dan buku nonteks serta penguatan layanan perpustakaan sekolah.",
        perlu_biaya=True,
        uraian="Pengadaan buku pengayaan/nonteks perpustakaan sekolah",
        volume=Decimal("25"),
        satuan="eksemplar",
        harga_satuan=Decimal("90000"),
        bulan=(7, 9),
        sumber="BOS",
        label_sumber="BOS Reguler",
        catatan="Sesuaikan judul dan jumlah dengan kebutuhan serta ketentuan pengadaan.",
    ),
    _t(
        ("poster", "afirmasi", "mading", "media informasi", "kampanye"),
        "Pengadaan media informasi dan poster afirmasi",
        "Cetak poster, mading, dan media kampanye untuk memperkuat budaya positif serta informasi prioritas sekolah.",
        perlu_biaya=True,
        uraian="Cetak poster afirmasi dan media informasi sekolah",
        volume=Decimal("1"),
        satuan="paket",
        harga_satuan=Decimal("750000"),
        bulan=(8, 10),
        sumber="BOS",
        label_sumber="BOS Reguler",
    ),
    _t(
        ("pojok baca", "area baca", "perpustakaan", "sarana literasi"),
        "Pembenahan pojok baca dan sarana literasi",
        "Pembenahan/perawatan pojok baca dan area literasi di lingkungan sekolah agar nyaman digunakan murid.",
        perlu_biaya=True,
        uraian="Pembenahan pojok baca dan rak/media literasi",
        volume=Decimal("2"),
        satuan="unit",
        harga_satuan=Decimal("1250000"),
        bulan=(8,),
        sumber="BELUM_DITENTUKAN",
        label_sumber="Sesuaikan manual (BOS/Non-BOS)",
        catatan="Dapat memakai dana BOS atau sumber non-BOS (komite/PBPSD/swadaya); sesuaikan manual.",
    ),
    _t(
        ("literasi dan numerasi", "kegiatan literasi", "lomba", "bulan bahasa", "literasi"),
        "Pengembangan kegiatan literasi dan numerasi murid",
        "Kegiatan penguatan literasi-numerasi murid melalui pembiasaan membaca, lomba, dan pembelajaran kontekstual.",
        perlu_biaya=True,
        uraian="Pengadaan bahan dan pelaksanaan kegiatan literasi-numerasi murid",
        volume=Decimal("1"),
        satuan="paket",
        harga_satuan=Decimal("1250000"),
        bulan=(4, 8, 10),
        sumber="BOS",
        label_sumber="BOS Reguler",
    ),
    _t(
        ("numerasi", "geometri", "matematika"),
        "Penguatan pembelajaran numerasi",
        "Penguatan pembelajaran numerasi melalui media manipulatif, pemecahan masalah kontekstual, dan penguatan kapasitas guru.",
        perlu_biaya=True,
        uraian="Pengadaan media manipulatif numerasi dan pendukung pembelajaran",
        volume=Decimal("1"),
        satuan="paket",
        harga_satuan=Decimal("1500000"),
        bulan=(7, 9),
        sumber="BOS",
        label_sumber="BOS Reguler",
    ),
    _t(
        ("asesmen", "soal", "sumatif", "anbk", "tka", "aspd", "ujian"),
        "Penyiapan dan pelaksanaan asesmen pembelajaran",
        "Penyusunan instrumen, penggandaan soal, pelaksanaan, serta refleksi hasil asesmen untuk perbaikan pembelajaran.",
        perlu_biaya=True,
        uraian="Penggandaan soal dan dukungan pelaksanaan asesmen",
        volume=Decimal("1"),
        satuan="paket",
        harga_satuan=Decimal("1500000"),
        bulan=(3, 5, 11),
        sumber="BOS",
        label_sumber="BOS Reguler",
    ),
    _t(
        ("sarana ti", "laptop", "printer", "komputer", "lcd", "proyektor", "ti"),
        "Pengadaan sarana teknologi informasi pembelajaran",
        "Penambahan/perbaikan sarana TI untuk mendukung pembelajaran dan administrasi sekolah.",
        perlu_biaya=True,
        uraian="Pengadaan/perbaikan sarana TI pembelajaran",
        volume=Decimal("1"),
        satuan="unit",
        harga_satuan=Decimal("7500000"),
        bulan=(8,),
        sumber="BELUM_DITENTUKAN",
        label_sumber="Sesuaikan manual (BOS/Non-BOS)",
        catatan="Periksa ketentuan BOSP untuk belanja modal TI; dapat dialihkan ke non-BOS/komite.",
    ),
    _t(
        ("media pembelajaran", "alat peraga", "papan tulis", "peralatan olahraga", "media"),
        "Pengadaan media pembelajaran dan alat peraga",
        "Penyediaan media pembelajaran, alat peraga, dan peralatan pendukung pembelajaran yang kontekstual.",
        perlu_biaya=True,
        uraian="Pengadaan media pembelajaran dan alat peraga",
        volume=Decimal("1"),
        satuan="paket",
        harga_satuan=Decimal("2000000"),
        bulan=(8,),
        sumber="BOS",
        label_sumber="BOS Reguler",
    ),
    _t(
        ("perundungan", "kekerasan", "sekolah aman", "ramah anak", "inklusi", "adiwiyata", "sekolah sehat"),
        "Pelaksanaan program sekolah aman, ramah anak, dan inklusif",
        "Pencegahan dan penanganan perundungan/kekerasan, penguatan lingkungan aman, serta kampanye sekolah ramah anak.",
        perlu_biaya=True,
        uraian="Media kampanye dan dukungan pelaksanaan program sekolah aman/ramah anak",
        volume=Decimal("1"),
        satuan="paket",
        harga_satuan=Decimal("1250000"),
        bulan=(8, 9, 11),
        sumber="BOS",
        label_sumber="BOS Reguler",
        catatan="Sebagian kegiatan dapat berupa pembiasaan tanpa biaya.",
    ),
    _t(
        ("konsultasi", "psikolog", "wellbeing", "kesejahteraan psikologis", "konselor"),
        "Layanan konsultasi peningkatan mutu dan kesejahteraan psikologis",
        "Konsultasi dengan psikolog/konsultan pendidikan untuk mendukung kesejahteraan psikologis murid dan guru.",
        perlu_biaya=True,
        uraian="Jasa konsultasi psikolog/konsultan pendidikan",
        volume=Decimal("2"),
        satuan="sesi",
        harga_satuan=Decimal("500000"),
        bulan=(9, 11),
        sumber="NON_BOS",
        label_sumber="Non-BOS (Komite/PBPSD/Lainnya)",
        catatan="Umumnya bukan komponen BOS reguler; sesuaikan dengan sumber dana non-BOS atau kemitraan.",
    ),
    _t(
        ("toleransi", "kebinekaan", "inklusif", "kesetaraan", "disabilitas", "keberagaman", "moderasi"),
        "Penguatan sikap inklusif, toleran, dan kebinekaan",
        "Pembelajaran dan kegiatan yang menumbuhkan sikap menghargai keragaman serta mendukung murid berkebutuhan khusus.",
        perlu_biaya=True,
        uraian="Media pembelajaran inklusif dan dukungan kegiatan kebinekaan",
        volume=Decimal("1"),
        satuan="paket",
        harga_satuan=Decimal("1000000"),
        bulan=(9, 11),
        sumber="BOS",
        label_sumber="BOS Reguler",
    ),
    _t(
        ("kurikulum", "kosp", "silabus", "atp", "tujuan pembelajaran", "perencanaan pembelajaran"),
        "Penyusunan dan pengembangan kurikulum satuan pendidikan",
        "Workshop penyusunan/reviu kurikulum operasional, ATP, dan modul ajar bersama pendidik.",
        perlu_biaya=True,
        uraian="Workshop penyusunan kurikulum dan perangkat pembelajaran",
        volume=Decimal("1"),
        satuan="paket",
        harga_satuan=Decimal("1750000"),
        bulan=(6, 7),
        sumber="BOS",
        label_sumber="BOS Reguler",
    ),
    _t(
        ("kepemimpinan", "visi", "misi", "program sekolah", "rkt", "rkas", "rkjm"),
        "Reviu visi-misi dan penyelarasan program sekolah",
        "Reviu visi, misi, tujuan, dan penyelarasan program sekolah bersama warga sekolah dan komite.",
        perlu_biaya=True,
        uraian="Rapat kerja reviu visi-misi dan penyusunan program sekolah",
        volume=Decimal("1"),
        satuan="paket",
        harga_satuan=Decimal("1000000"),
        bulan=(1, 6),
        sumber="BOS",
        label_sumber="BOS Reguler",
    ),
    _t(
        ("orang tua", "pelibatan", "parenting", "keluarga", "masyarakat"),
        "Pelibatan orang tua/wali dan masyarakat dalam pembelajaran",
        "Kegiatan parenting dan pelibatan orang tua/wali serta masyarakat untuk mendukung perkembangan murid.",
        perlu_biaya=True,
        uraian="Pelaksanaan kegiatan parenting dan pelibatan orang tua/wali",
        volume=Decimal("1"),
        satuan="paket",
        harga_satuan=Decimal("750000"),
        bulan=(3, 9),
        sumber="BELUM_DITENTUKAN",
        label_sumber="Sesuaikan manual (BOS/Non-BOS)",
        catatan="Dapat bersumber dari BOS, komite, atau kemitraan masyarakat; sesuaikan manual.",
    ),
    _t(
        ("ekstrakurikuler", "kokurikuler", "proyek", "karakter", "p5", "profil pelajar", "pembiasaan"),
        "Penguatan karakter melalui kokurikuler dan ekstrakurikuler",
        "Perencanaan dan pelaksanaan pembelajaran berbasis proyek, kokurikuler, serta ekstrakurikuler untuk penguatan karakter.",
        perlu_biaya=True,
        uraian="Dukungan pelaksanaan kegiatan kokurikuler/ekstrakurikuler",
        volume=Decimal("1"),
        satuan="paket",
        harga_satuan=Decimal("1250000"),
        bulan=(2, 5, 10),
        sumber="BOS",
        label_sumber="BOS Reguler",
    ),
    _t(
        ("mpls", "spmb", "orientasi murid baru", "ppdb"),
        "Penyelenggaraan MPLS dan orientasi murid baru",
        "Penyusunan program, pelaksanaan, dan evaluasi masa pengenalan lingkungan sekolah tanpa kekerasan.",
        perlu_biaya=True,
        uraian="Dukungan pelaksanaan MPLS/orientasi murid baru",
        volume=Decimal("1"),
        satuan="paket",
        harga_satuan=Decimal("750000"),
        bulan=(7,),
        sumber="BOS",
        label_sumber="BOS Reguler",
    ),
    _t(
        ("pemeliharaan", "sarana dan prasarana", "prasarana", "perbaikan", "renovasi", "sarana"),
        "Pemeliharaan sarana dan prasarana sekolah",
        "Perawatan berkala sarana/prasarana sekolah untuk menjaga lingkungan belajar yang aman dan layak.",
        perlu_biaya=True,
        uraian="Pemeliharaan sarana dan prasarana sekolah",
        volume=Decimal("1"),
        satuan="paket",
        harga_satuan=Decimal("2000000"),
        bulan=(4, 10),
        sumber="BELUM_DITENTUKAN",
        label_sumber="Sesuaikan manual (BOS/Non-BOS)",
        catatan="Pemeliharaan berat/luar kewenangan BOS dapat menggunakan dana non-BOS/APBD/komite.",
    ),
    _t(
        ("atk", "kebersihan", "listrik", "langganan", "daya dan jasa", "alat tulis"),
        "Belanja pendukung operasional sekolah",
        "Belanja ATK, alat kebersihan, dan kebutuhan operasional penunjang kegiatan pembelajaran.",
        perlu_biaya=True,
        uraian="Belanja ATK dan alat kebersihan/operasional sekolah",
        volume=Decimal("1"),
        satuan="paket",
        harga_satuan=Decimal("1500000"),
        bulan=(1, 4, 7, 10),
        sumber="BOS",
        label_sumber="BOS Reguler",
    ),
    _t(
        ("honor", "narasumber", "tenaga"),
        "Honorarium narasumber/pendukung kegiatan",
        "Honorarium narasumber atau tenaga pendukung kegiatan peningkatan mutu.",
        perlu_biaya=True,
        uraian="Honorarium narasumber kegiatan",
        volume=Decimal("2"),
        satuan="orang/kegiatan",
        harga_satuan=Decimal("500000"),
        bulan=(6, 8),
        sumber="BELUM_DITENTUKAN",
        label_sumber="Sesuaikan manual (BOS/Non-BOS)",
        catatan="Perhatikan batas honorarium BOSP dan ketentuan ASN; dapat dialihkan ke non-BOS.",
    ),
)

DEFAULT_TEMPLATE = TemplateKegiatan(
    kunci=(),
    nama_program="Kegiatan peningkatan mutu layanan pendidikan",
    penjelasan="Kegiatan tindak lanjut rekomendasi PBD untuk memperbaiki akar masalah prioritas.",
    perlu_biaya=True,
    uraian="Paket kegiatan pendukung peningkatan mutu pembelajaran",
    volume=Decimal("1"),
    satuan="paket",
    harga_satuan=Decimal("1000000"),
    bulan=(8,),
    sumber="BELUM_DITENTUKAN",
    label_sumber="Sesuaikan manual (BOS/Non-BOS)",
    catatan="Sesuaikan uraian, volume, harga, dan sumber dana dengan rencana sekolah.",
)


def pilih_template(teks: str, prefer_sumber: str | None = None) -> TemplateKegiatan:
    """Pilih template pertama yang cocok berdasarkan kata kunci."""
    rendah = (teks or "").lower()
    for tpl in KATALOG:
        if any(k in rendah for k in tpl.kunci):
            if prefer_sumber and tpl.sumber != prefer_sumber:
                # Tetap pakai template yang cocok; preferensi hanya mempengaruhi template fallback.
                pass
            return tpl
    return DEFAULT_TEMPLATE


# Landasan hukum umum penyusunan RKT/RKAS/RKJM (dapat ditambah manual per satuan).
LANDASAN_HUKUM = [
    "Undang-Undang Nomor 20 Tahun 2003 tentang Sistem Pendidikan Nasional;",
    "Undang-Undang Nomor 14 Tahun 2005 tentang Guru dan Dosen;",
    "Peraturan Pemerintah Nomor 57 Tahun 2021 sebagaimana telah diubah dengan Peraturan Pemerintah Nomor 4 Tahun 2022 tentang Standar Nasional Pendidikan;",
    "Peraturan Menteri Pendidikan, Kebudayaan, Riset, dan Teknologi Nomor 47 Tahun 2023 tentang Standar Pengelolaan pada Pendidikan Anak Usia Dini, Jenjang Pendidikan Dasar, dan Jenjang Pendidikan Menengah;",
    "Peraturan Menteri Pendidikan, Kebudayaan, Riset, dan Teknologi Nomor 22 Tahun 2023 tentang Standar Sarana dan Prasarana;",
    "Peraturan Menteri Pendidikan, Kebudayaan, Riset, dan Teknologi Nomor 18 Tahun 2023 tentang Standar Pembiayaan;",
    "Peraturan Menteri Pendidikan Dasar dan Menengah Nomor 8 Tahun 2025 tentang Petunjuk Teknis Pengelolaan Dana Bantuan Operasional Satuan Pendidikan;",
    "Peraturan Menteri Pendidikan Dasar dan Menengah Nomor 10 Tahun 2025 tentang Standar Kompetensi Lulusan;",
    "Peraturan Menteri Pendidikan Dasar dan Menengah Nomor 12 Tahun 2025 tentang Standar Isi;",
    "Peraturan Menteri Pendidikan Dasar dan Menengah Nomor 13 Tahun 2025 tentang Kurikulum;",
    "Peraturan Menteri Pendidikan, Kebudayaan, Riset, dan Teknologi Nomor 46 Tahun 2023 tentang Pencegahan dan Penanganan Kekerasan di Lingkungan Satuan Pendidikan;",
    "Peraturan Menteri Pendidikan, Kebudayaan, Riset, dan Teknologi Nomor 9 Tahun 2022 tentang Evaluasi Sistem Pendidikan;",
]
