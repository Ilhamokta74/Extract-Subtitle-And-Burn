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

CONTOH
------
  python generate_srt.py ./videos --lang id --model small
  python generate_srt.py ./videos --lang id --model medium --device cuda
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


def write_srt(segments, srt_path: Path):
    with open(srt_path, "w", encoding="utf-8") as f:
        for i, seg in enumerate(segments, start=1):
            start = format_timestamp(seg.start)
            end = format_timestamp(seg.end)
            text = seg.text.strip()
            f.write(f"{i}\n{start} --> {end}\n{text}\n\n")


def process_file(idx: int, total: int, model, file_path: Path, out_dir: Path, lang: str | None, tmp_dir: Path):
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
            vad_filter=True,  # buang bagian yang tidak ada suara, hasil lebih rapi
        )

        total_duration = getattr(info, "duration", None)
        segments = []
        # Progress bar untuk video ini. leave=True -> bar ini TETAP tampil setelah
        # selesai (jadi kelihatan riwayat tiap video + berapa lama prosesnya),
        # baru video berikutnya dapat bar baru di baris baru.
        with tqdm(total=round(total_duration, 1) if total_duration else None,
                  unit="detik", desc=f"  transkrip", leave=True,
                  bar_format="{l_bar}{bar}| {n:.1f}/{total_fmt} detik [{elapsed}]") as pbar:
            last_end = 0.0
            for seg in segments_gen:
                segments.append(seg)
                if total_duration:
                    pbar.update(min(seg.end, total_duration) - last_end)
                    last_end = min(seg.end, total_duration)
                else:
                    pbar.update(0)

        if not segments:
            print(f"  ⚠ Tidak ada ucapan terdeteksi, dilewati.")
            return

        srt_path = out_dir / (file_path.stem + ".srt")
        write_srt(segments, srt_path)
        detected_lang = getattr(info, "language", lang or "?")
        elapsed = time.time() - start_time
        print(f"  ✓ Selesai dalam {elapsed:.1f} detik ({len(segments)} baris, bahasa: {detected_lang}) → {srt_path.name}")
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
                process_file(i, len(files), model, f, out_dir, lang, tmp_dir)
                success += 1
            except Exception as e:
                print(f"  ✗ Gagal memproses {f.name}: {e}")
                failed += 1

    total_elapsed = time.time() - total_start
    print(f"\n=== Selesai semua. Berhasil: {success}, Gagal: {failed}, Total waktu: {total_elapsed/60:.1f} menit ===")


if __name__ == "__main__":
    main()
