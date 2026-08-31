# Generate Subtitle .srt dari Video (Offline, Gratis)

Untuk kasus video yang sudah ter-generate (misal dari Flow/Veo) tapi lupa
minta subtitle di prompt — daripada generate ulang dan buang token, script
ini bikin file `.srt` dari audio yang sudah ada, jalan 100% lokal di
komputer kamu (tidak butuh API/token berbayar).

## 1. Install dependency (sekali saja)

```bash
pip install faster-whisper tqdm
```

Pastikan **ffmpeg** juga terinstall:
- Windows: download dari https://ffmpeg.org/download.html, tambahkan ke PATH
- Mac: `brew install ffmpeg`
- Linux: `sudo apt install ffmpeg`

## 2. Siapkan folder video

Taruh semua 50 video kamu di satu folder, misal:

```
videos/
  kucing_detektif_ep1.mp4
  gosip_sore_teras.mp4
  ...
```

## 3. Jalankan

```bash
python generate_srt.py videos/ --lang id
```

Hasilnya, tiap video akan punya file `.srt` dengan nama yang sama persis,
di folder yang sama:

```
videos/
  kucing_detektif_ep1.mp4
  kucing_detektif_ep1.srt   <-- baru dibuat
  gosip_sore_teras.mp4
  gosip_sore_teras.srt      <-- baru dibuat
```

## Progress bar

Saat dijalankan, kamu akan lihat dua progress bar:
- **Total progress**: menunjukkan video ke berapa dari total (misal 12/50)
- **transkrip**: progress dalam detik untuk video yang sedang diproses saat itu

## 4. Gabungkan (merge) video dengan subtitle -> folder "hasil"

Setelah semua `.srt` jadi, gabungkan langsung ke videonya (subtitle di-burn
permanen ke gambar, jadi aman diupload kemana saja):

```bash
python merge_subtitle.py videos/
```

Video hasil akhir (sudah ada subtitle-nya) otomatis disimpan di folder
`hasil/` dengan nama file yang sama seperti aslinya:

```
hasil/
  kucing_detektif_ep1.mp4   <-- sudah ada subtitle
  gosip_sore_teras.mp4      <-- sudah ada subtitle
```

Opsi yang tersedia:
- `--out namafolder` — ganti nama folder output (default: `hasil`)
- `--crf 18` — kualitas video (makin kecil makin bagus, default 18)
- `--font "Arial"` — ganti font subtitle
- `--style "FontSize=24,PrimaryColour=&H00FFFFFF"` — custom tampilan subtitle
- `--skip-existing` — lewati video yang sudah pernah di-merge sebelumnya

Video dan `.srt` dicocokkan berdasarkan **nama file yang sama**, jadi
pastikan `generate_srt.py` dijalankan tanpa `--out` (biar `.srt`-nya ada
di folder yang sama dengan videonya).

## Tips

- **Model**: default `small` — cepat & cukup akurat untuk dialog pendek.
  Kalau hasil kurang pas, coba `--model medium` (lebih akurat, lebih lambat).
- **Auto-detect bahasa**: kalau ada video yang bahasanya campur/beda, pakai
  `--lang auto`.
- **Video 1 file saja**: bisa juga jalankan langsung ke satu file:
  ```bash
  python generate_srt.py videos/kucing_detektif_ep1.mp4 --lang id
  ```
- **Punya GPU Nvidia**: tambahkan `--device cuda` supaya jauh lebih cepat
  untuk 50 video sekaligus.
- File `.srt` yang dihasilkan bisa langsung dipakai di editor video
  (CapCut, Premiere, DaVinci Resolve, dll) atau di-burn ke video pakai ffmpeg.
