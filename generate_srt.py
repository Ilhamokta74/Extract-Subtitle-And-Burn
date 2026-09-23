#!/usr/bin/env python3
"""
generate_srt.py
================
Deteksi ucapan (speech-to-text) dari video/audio dan hasilkan file subtitle .srt.

Cocok untuk kasus: video sudah di-generate (misal dari Flow/Veo) tapi lupa
menambahkan subtitle di prompt. Daripada generate ulang (buang token/kredit),
script ini bikin subtitle-nya secara lokal & gratis pakai model Whisper.

CARA PAKAI
----------
1. Install dependency (sekali saja):
     pip install faster-whisper tqdm
   Dan pastikan ffmpeg sudah terinstall di sistem:
     - Windows : download dari https://ffmpeg.org/download.html lalu tambahkan ke PATH
     - Mac     : brew install ffmpeg
     - Linux   : sudo apt install ffmpeg

2. Taruh semua video kamu di satu folder, misalnya "videos/"

3. Jalankan:
     python generate_srt.py videos/ --lang id

   File .srt akan dibuat di folder yang sama dengan nama yang sama dengan videonya.
   Contoh: videos/kucing_detektif.mp4 -> videos/kucing_detektif.srt

OPSI
----
  --model     Ukuran model whisper: tiny, base, small, medium, large-v3 (default: small)
              Semakin besar = semakin akurat tapi semakin lambat & butuh RAM lebih besar.
  --lang      Kode bahasa, misal "id" untuk Indonesia, "en" untuk Inggris.
              Kalau tidak diisi, whisper akan auto-detect (bisa kurang akurat
              untuk video singkat/pendek seperti 10 detik).
  --out       Folder output custom untuk file .srt (default: sama dengan folder video)
  --device    "cpu" atau "cuda" (kalau ada GPU Nvidia, pakai "cuda" jauh lebih cepat)
  --max-words Maksimal kata per baris subtitle (default: 8). Makin kecil, subtitle
              makin sering ganti baris tapi makin presisi nempel ke suara.
  --max-gap   Jeda maksimal (detik) antar kata sebelum dianggap baris baru
              (default: 0.5). Kalau ada jeda diam lebih lama dari ini, whisper
              akan memotong ke baris subtitle baru walau kata-per-kata masih pendek.
  --words-per-line  Maksimal kata per baris TAMPILAN sebelum di-wrap ke baris
              baru di bawahnya (default: 4). Jadi kalau satu subtitle punya
              6 kata, otomatis jadi 2 baris (4 kata + 2 kata).

CATATAN SOAL TIMING
--------------------
Secara default script ini pakai timestamp PER-KATA (bukan per-kalimat), lalu
menyusun ulang jadi baris subtitle berdasarkan jeda bicara asli. Ini jauh lebih
presisi dibanding timestamp per-kalimat whisper yang biasanya "digelembungkan"
(subtitle nongol lebih awal/lebih lama dari suara aslinya).

CONTOH
------
  python generate_srt.py ./videos --lang id --model small
  python generate_srt.py ./videos --lang id --model medium --device cuda
  python generate_srt.py ./videos --lang id --max-words 5 --max-gap 0.3
"""

import argparse
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from tqdm import tqdm

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}


def format_timestamp(seconds: float) -> str:
    """Ubah detik (float) jadi format timestamp SRT: HH:MM:SS,mmm"""
    if seconds < 0:
        seconds = 0
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int(round((seconds - int(seconds)) * 1000))
    if millis == 1000:
        millis = 0
        secs += 1
        if secs == 60:
            secs = 0
            minutes += 1
            if minutes == 60:
                minutes = 0
                hours += 1
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def extract_audio(input_path: Path, tmp_dir: Path) -> Path:
    """Extract audio ke wav 16kHz mono pakai ffmpeg (format ideal untuk whisper)."""
    audio_path = tmp_dir / (input_path.stem + ".wav")
    cmd = [
        "ffmpeg", "-y", "-i", str(input_path),
        "-ar", "16000", "-ac", "1",
        "-vn",
        str(audio_path),
    ]
    result = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    if result.returncode != 0:
        raise RuntimeError(
            f"Gagal extract audio dari {input_path.name}.\n"
            f"Pastikan ffmpeg terinstall dan file valid.\n"
            f"Error: {result.stderr.decode(errors='ignore')[-500:]}"
        )
    return audio_path


def group_words_into_lines(all_words, max_words: int, max_gap: float):
    """
    Susun ulang kata-kata (dengan timestamp masing-masing) jadi baris-baris
    subtitle, dipecah setiap ada jeda diam > max_gap detik, atau kalau sudah
    mencapai max_words kata. Ini yang bikin subtitle nempel presisi ke suara
    asli (tidak "digelembungkan" seperti timestamp per-kalimat).
    """
    lines = []
    current = []

    for w in all_words:
        if current:
            gap = w.start - current[-1].end
            if gap > max_gap or len(current) >= max_words:
                lines.append(current)
                current = []
        current.append(w)

    if current:
        lines.append(current)

    return lines


def wrap_text(text: str, words_per_line: int) -> str:
    """Pecah teks jadi beberapa baris (dipisah newline) maksimal words_per_line
    kata per baris. Contoh: 'halo apa kabar semua teman' (5 kata, max 4)
    -> 'halo apa kabar semua\nteman'"""
    words = text.split()
    lines = [words[i:i + words_per_line] for i in range(0, len(words), words_per_line)]
    return "\n".join(" ".join(line) for line in lines)


def write_srt(all_words, srt_path: Path, max_words: int, max_gap: float, words_per_line: int):
    lines = group_words_into_lines(all_words, max_words, max_gap)
    with open(srt_path, "w", encoding="utf-8") as f:
        for i, line_words in enumerate(lines, start=1):
            start = format_timestamp(line_words[0].start)
            end = format_timestamp(line_words[-1].end)
            text = "".join(w.word for w in line_words).strip()
            text = wrap_text(text, words_per_line)
            f.write(f"{i}\n{start} --> {end}\n{text}\n\n")
    return len(lines)


def process_file(idx: int, total: int, model, file_path: Path, out_dir: Path, lang: str | None,
                  tmp_dir: Path, max_words: int, max_gap: float, words_per_line: int):
    print(f"\n[{idx}/{total}] {file_path.name}")
    start_time = time.time()

    # Kalau videonya sudah berupa audio, langsung pakai. Kalau video, extract dulu.
    if file_path.suffix.lower() in AUDIO_EXTS:
        audio_path = file_path
        cleanup = False
    else:
        audio_path = extract_audio(file_path, tmp_dir)
        cleanup = True

    try:
        segments_gen, info = model.transcribe(
            str(audio_path),
            language=lang,
            vad_filter=True,      # buang bagian yang tidak ada suara, hasil lebih rapi
            word_timestamps=True,  # WAJIB True: ini kunci timing presisi per-kata
        )

        total_duration = getattr(info, "duration", None)
        all_words = []
        # Progress bar untuk video ini. leave=True -> bar ini TETAP tampil setelah
        # selesai (jadi kelihatan riwayat tiap video + berapa lama prosesnya),
        # baru video berikutnya dapat bar baru di baris baru.
        with tqdm(total=round(total_duration, 1) if total_duration else None,
                  unit="detik", desc=f"  transkrip", leave=True,
                  bar_format="{l_bar}{bar}| {n:.1f}/{total_fmt} detik [{elapsed}]") as pbar:
            last_end = 0.0
            for seg in segments_gen:
                if seg.words:
                    all_words.extend(seg.words)
                if total_duration:
                    pbar.update(min(seg.end, total_duration) - last_end)
                    last_end = min(seg.end, total_duration)
                else:
                    pbar.update(0)

        if not all_words:
            print(f"  ⚠ Tidak ada ucapan terdeteksi, dilewati.")
            return

        srt_path = out_dir / (file_path.stem + ".srt")
        n_lines = write_srt(all_words, srt_path, max_words, max_gap, words_per_line)
        detected_lang = getattr(info, "language", lang or "?")
        elapsed = time.time() - start_time
        print(f"  ✓ Selesai dalam {elapsed:.1f} detik ({n_lines} baris, bahasa: {detected_lang}) → {srt_path.name}")
    finally:
        if cleanup and audio_path.exists():
            audio_path.unlink()


def main():
    parser = argparse.ArgumentParser(description="Generate file .srt dari video/audio pakai Whisper (offline).")
    parser.add_argument("input", help="Path ke satu file video/audio, atau folder berisi banyak file")
    parser.add_argument("--model", default="small", choices=["tiny", "base", "small", "medium", "large-v3"],
                         help="Ukuran model whisper (default: small)")
    parser.add_argument("--lang", default="id", help="Kode bahasa, misal id/en. Kosongkan untuk auto-detect (--lang auto)")
    parser.add_argument("--out", default=None, help="Folder output untuk file .srt (default: sama dengan input)")
    parser.add_argument("--device", default="cpu", choices=["cpu", "cuda"], help="Device untuk inference (default: cpu)")
    parser.add_argument("--max-words", type=int, default=12, help="Maksimal kata per baris subtitle (default: 8)")
    parser.add_argument("--max-gap", type=float, default=0.4, help="Jeda maksimal antar kata (detik) sebelum ganti baris (default: 0.5)")
    parser.add_argument("--words-per-line", type=int, default=4, help="Maksimal kata per baris tampilan sebelum wrap ke baris baru (default: 4)")
    args = parser.parse_args()

    lang = None if args.lang.lower() == "auto" else args.lang

    try:
        from faster_whisper import WhisperModel
    except ImportError:
        print("Package 'faster-whisper' belum terinstall.")
        print("Jalankan dulu: pip install faster-whisper")
        sys.exit(1)

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"Path tidak ditemukan: {input_path}")
        sys.exit(1)

    if input_path.is_dir():
        files = sorted([
            p for p in input_path.iterdir()
            if p.suffix.lower() in VIDEO_EXTS | AUDIO_EXTS
        ])
        if not files:
            print(f"Tidak ada file video/audio yang didukung di folder {input_path}")
            sys.exit(1)
        out_dir = Path(args.out) if args.out else input_path
    else:
        files = [input_path]
        out_dir = Path(args.out) if args.out else input_path.parent

    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"Ditemukan {len(files)} file. Memuat model whisper '{args.model}' ({args.device})...")
    compute_type = "int8" if args.device == "cpu" else "float16"
    model = WhisperModel(args.model, device=args.device, compute_type=compute_type)

    total_start = time.time()
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        success, failed = 0, 0
        for i, f in enumerate(files, start=1):
            try:
                process_file(i, len(files), model, f, out_dir, lang, tmp_dir, args.max_words, args.max_gap, args.words_per_line)
                success += 1
            except Exception as e:
                print(f"  ✗ Gagal memproses {f.name}: {e}")
                failed += 1

    total_elapsed = time.time() - total_start
    print(f"\n=== Selesai semua. Berhasil: {success}, Gagal: {failed}, Total waktu: {total_elapsed/60:.1f} menit ===")


if __name__ == "__main__":
    main()
