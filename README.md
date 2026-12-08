# Summarize Financial Bot

Ringkasan mingguan kinerja keuangan seluruh emiten yang datanya sudah diolah **idx-financial-bot**
(repo lama, hanya dibaca — tidak diubah). Gratis, tanpa AI/token: angka dihitung dengan kode, narasi berbasis aturan.

Setiap **Jumat 13.00 WIB**, bila ada emiten baru / periode laporan baru sejak kiriman sebelumnya, bot mengirim ke Discord:

| Output | Isi |
|---|---|
| **A. Ranking IHSG** | Tabel top 10 & bottom 5 seluruh universe + narasi perbandingan + katalis positif (top 10) dan sentimen pemberat (bottom 5). Link spreadsheet ranking lengkap ada di narasi. |
| **B. Per sektor IDX-IC** | Semua sektor dikirim tiap minggu (refresh): ranking emiten di sektor + narasi + berita sektor. |
| **C. Peta antarsektor** | Sektor paling tumbuh, paling profitable, paling tangguh, kualitas laba terbaik. |

Emiten dengan periode laporan baru diberi badge **NEW** hijau di tabel (tidak ditulis di narasi).

```
Drive induk (milik idx-financial-bot)           Folder "summarize financial"
├── Emiten/KODE/KODE - Financial Data.xlsx  ──►  ├── Ranking Kinerja Keuangan 9M26 - TANGGAL (Google Sheets)
└── _Sistem/watchlist.csv (nama & sektor)        ├── TANGGAL 9M26 - A_ranking_ihsg.png, B_..., C_...
                                                 ├── TANGGAL 9M26 - Narasi ....md
                                                 └── _state_TANGGAL.json (periode yang sudah dikirim -> deteksi NEW)
```

## Metodologi

- **Sumber angka:** sheet `Data` tiap `KODE - Financial Data.xlsx`. Definisi sama dengan idx-financial-bot
  (laba bersih atribusi induk/inti, ROE disetahunkan atas rata-rata ekuitas induk, pembanding YoY = kolom restated).
- **Periode acuan:** periode terbaru yang sudah dirilis **minimal 10 emiten** (`period.min_reporters`).
  Emiten yang belum merilis periode acuan tidak diranking dan tidak disebut di output mana pun.
- **Saringan data:** periode berstatus `FAIL` di sheet `Validasi` tidak dipakai; pendapatan berstatus WARN/proxy
  tidak dipakai untuk metrik berbasis pendapatan; beban pencadangan bernilai 0 dianggap tidak tersedia.
- **Skor (0-100) = 36% Growth + 33% Profitability + 16% Resilience + 15% Earnings Quality.**
  Bobot ditetapkan dengan AHP (Analytic Hierarchy Process), consistency ratio 0,008 (< 0,10).
  Setiap metrik -> persentil 0-100 terhadap pembanding (bank vs bank, non-bank vs non-bank); skor pilar = rata-rata persentil.

| Pilar | Non-bank | Bank |
|---|---|---|
| Growth | laba bersih, laba operasional, pendapatan YoY | laba bersih, PPOP, NII, kredit YoY |
| Profitability | ROE, margin operasional, margin bersih | ROE, NIM, CIR |
| Resilience (dibandingkan **di dalam sektor**) | net debt/ekuitas, interest coverage | cost of credit, ekuitas/aset |
| Earnings Quality | arus kas operasi / laba bersih | pertumbuhan kredit − pertumbuhan pencadangan |

- Rugi -> laba (**Turnaround**) mendapat persentil 50 pada metrik pertumbuhan; laba -> rugi (**Turned to loss**) dan
  rugi -> rugi (**Loss**) mendapat persentil 0.
- Peta antarsektor memakai median skor pilar anggota (ketahanan dibandingkan lintas universe) agar emiten IDR & USD sebanding.

Semua angka & ambang ada di `config/settings.yaml` (bobot, jumlah top/bottom, jam kirim, kata kunci berita).

## Setup (sekali)

1. **GitHub Secrets** (Settings → Secrets and variables → Actions) — isi sama dengan repo idx-financial-bot:
   - `DISCORD_WEBHOOK_URL`
   - `DRIVE_ROOT_FOLDER_ID` + `GOOGLE_TOKEN` **atau** `BRIDGE_URL` + `BRIDGE_KEY` (bila memakai jembatan Apps Script)
2. Folder arsip "summarize financial" sudah diisi di `config/settings.yaml` (`archive.folder_id`).
   Share folder itu sebagai **Anyone with the link: Viewer** agar link spreadsheet di Discord bisa dibuka nasabah.
3. Akun Google pada token harus punya akses edit ke folder arsip.
4. Tes: tab **Actions → Summarize Financial (mingguan) → Run workflow** (centang `force` untuk kirim pertama kali).

Kiriman pertama tidak memuat badge NEW (belum ada kiriman pembanding); mulai minggu berikutnya badge NEW muncul otomatis.

## Pemakaian

| Ingin… | Caranya |
|---|---|
| Kirim ulang sekarang | Actions → Run workflow → centang `force` |
| Ubah bobot pilar | `scoring.weights` di `config/settings.yaml` (perbarui juga `ahp_cr` bila bobot dari AHP baru) |
| Emiten baru belum punya sektor | Tambahkan di `_Sistem/watchlist.csv` (Drive) atau `config/sectors.csv` |
| Ubah jumlah top/bottom | `output.top_n` / `output.bottom_n` |
| Matikan berita | `catalysts.enabled: false` |

## Uji lokal

```
pip install -r requirements.txt
STORAGE=local LOCAL_ROOT=/path/ke/salinan_drive NO_NETWORK=true python main.py preview
```
`LOCAL_ROOT` berisi `Emiten/KODE/KODE - Financial Data.xlsx` dan `_Sistem/watchlist.csv`. Hasil di `.work/out/`.

## Struktur kode

| Berkas | Isi |
|---|---|
| `summarizer/loader.py` | Membaca universe dari Drive (sheet Data & Validasi, sektor) |
| `summarizer/metrics.py` | Metrik per emiten & definisi pilar |
| `summarizer/scoring.py` | Persentil, skor pilar, skor total, peta sektor |
| `summarizer/narrative.py` | Narasi berbasis aturan (A, B, C) + daftar fakta angka |
| `summarizer/tables.py` | Gambar tabel PNG |
| `summarizer/spreadsheet.py` | Spreadsheet ranking lengkap (Google Sheets) |
| `summarizer/catalysts.py` | Berita RSS Google News |
| `summarizer/pipeline.py` | Alur mingguan, deteksi NEW, arsip & state |
| `core/` | Drive/jembatan/lokal, Discord, format angka (diadaptasi dari idx-financial-bot) |
