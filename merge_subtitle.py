#!/usr/bin/env python3
"""
merge_subtitle.py
==================
Gabungkan (burn-in / hardsub) video dengan file subtitle .srt yang sudah
dihasilkan oleh generate_srt.py -> hasil akhirnya video baru yang subtitle-nya
sudah nempel permanen di gambar (aman diupload ke platform manapun, gak
tergantung player yang support subtitle track).

Video dan .srt dicocokkan berdasarkan NAMA FILE YANG SAMA:
    videos/kucing_detektif.mp4  +  videos/kucing_detektif.srt
    -> hasil/kucing_detektif.mp4

CARA PAKAI
----------
1. Install dependency (sekali saja):
     pip install tqdm
   Dan pastikan ffmpeg sudah terinstall di sistem (sama seperti generate_srt.py).

2. Pastikan video dan .srt ada di folder yang sama (default kalau kamu
   pakai generate_srt.py tanpa --out, ini otomatis).

3. Jalankan:
     python merge_subtitle.py videos/

   Hasilnya otomatis dibuat di folder "hasil/" (dibuat otomatis kalau
   belum ada), berisi video baru dengan subtitle sudah ter-burn di dalamnya.

OPSI
----
  --out         Nama/lokasi folder output (default: "hasil")
  --margin-v    Jarak subtitle dari bawah frame dalam pixel (default: 250).
                Makin besar angkanya, makin naik posisi subtitle-nya.
  --style       Custom style subtitle ala ffmpeg/ASS, contoh:
                "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000"
  --font        Nama font untuk subtitle (default: sistem, contoh: "Arial")
  --font-size-portrait   Ukuran font untuk video portrait (default: 10)
  --font-size-landscape  Ukuran font untuk video landscape (default: 14)
  --crf         Kualitas video output, makin kecil makin bagus & besar filenya
                (default: 18, range wajar 16-23)
  --skip-existing  Lewati video yang hasilnya sudah ada di folder output

CONTOH
------
  python merge_subtitle.py ./videos
  python merge_subtitle.py ./videos --margin-v 350
  python merge_subtitle.py ./videos --out hasil_final --crf 20
  python merge_subtitle.py ./videos --style "PrimaryColour=&H0000FFFF"
"""

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

from tqdm import tqdm

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"}

# Ukuran font subtitle default (bisa di-override lewat --font-size-portrait / --font-size-landscape).
# Dipilih otomatis berdasarkan orientasi video.
FONT_SIZE_PORTRAIT = 11
FONT_SIZE_LANDSCAPE = 14

TIME_RE = re.compile(r"out_time_ms=(\d+)")
DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+)\.(\d+)")


def get_duration_seconds(video_path: Path) -> float | None:
    """Ambil durasi video (detik) pakai ffprobe untuk keperluan progress bar."""
    cmd = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(video_path),
    ]
    try:
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        return float(result.stdout.decode().strip())
    except Exception:
        return None


def is_portrait(video_path: Path) -> bool:
    """Deteksi orientasi video. Memperhitungkan metadata rotasi (umum di video dari HP).
    Video persegi (lebar == tinggi) dianggap landscape."""
    cmd = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height:stream_tags=rotate:stream_side_data=rotation",
        "-of", "json", str(video_path),
    ]
    try:
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        stream = json.loads(result.stdout.decode())["streams"][0]
        width, height = int(stream["width"]), int(stream["height"])

        rotation = 0
        if "rotate" in stream.get("tags", {}):
            rotation = int(float(stream["tags"]["rotate"]))
        for sd in stream.get("side_data_list", []):
            if "rotation" in sd:
                rotation = int(float(sd["rotation"]))

        if abs(rotation) % 180 == 90:
            width, height = height, width
        return height > width
    except Exception:
        return False  # gagal deteksi -> anggap landscape


def escape_srt_path(path: Path) -> str:
    """ffmpeg subtitles filter butuh path di-escape khusus (terutama di Windows/karakter spesial)."""
    p = str(path.resolve())
    p = p.replace("\\", "/")
    p = p.replace(":", "\\:")
    return p


def burn_subtitle(video_path: Path, srt_path: Path, output_path: Path,
                   crf: int, font: str | None, margin_v: int, style: str | None,
                   font_size_portrait: int, font_size_landscape: int):
    portrait = is_portrait(video_path)
    font_size = font_size_portrait if portrait else font_size_landscape
    print(f"  orientasi: {'portrait' if portrait else 'landscape'} -> FontSize={font_size}")

    subtitle_filter = f"subtitles='{escape_srt_path(srt_path)}'"

    force_style_parts = [f"FontSize={font_size}", f"MarginV={margin_v}"]
    if font:
        force_style_parts.append(f"FontName={font}")
    if style:
        force_style_parts.append(style)
    subtitle_filter += f":force_style='{','.join(force_style_parts)}'"

    duration = get_duration_seconds(video_path)

    cmd = [
        "ffmpeg", "-y",
        "-i", str(video_path),
        "-vf", subtitle_filter,
        "-c:v", "libx264", "-crf", str(crf), "-preset", "medium",
        "-c:a", "copy",
        "-progress", "pipe:1", "-nostats",
        str(output_path),
    ]

    process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                text=True, bufsize=1)

    with tqdm(total=round(duration, 1) if duration else None, unit="detik",
              desc="  merge", leave=True,
              bar_format="{l_bar}{bar}| {n:.1f}/{total_fmt} detik [{elapsed}]") as pbar:
        last_sec = 0.0
        for line in process.stdout:
            match = TIME_RE.search(line)
            if match and duration:
                current_sec = int(match.group(1)) / 1_000_000
                current_sec = min(current_sec, duration)
                pbar.update(current_sec - last_sec)
                last_sec = current_sec

    process.wait()
    if process.returncode != 0:
        raise RuntimeError(f"ffmpeg gagal memproses {video_path.name} (exit code {process.returncode})")


def main():
    parser = argparse.ArgumentParser(description="Merge (burn-in) video dengan subtitle .srt pakai ffmpeg.")
    parser.add_argument("input", help="Folder berisi video + file .srt dengan nama yang sama")
    parser.add_argument("--out", default="hasil", help="Folder output (default: 'hasil')")
    parser.add_argument("--margin-v", type=int, default=30, help="Jarak subtitle dari bawah frame dalam pixel (default: 250, makin besar makin naik)")
    parser.add_argument("--style", default=None,
                         help="Custom force_style ffmpeg/ASS, misal 'FontSize=24,PrimaryColour=&H00FFFFFF'")
    parser.add_argument("--font", default=None, help="Nama font untuk subtitle, misal 'Arial'")
    parser.add_argument("--font-size-portrait", type=int, default=FONT_SIZE_PORTRAIT,
                         help=f"Ukuran font untuk video portrait (default: {FONT_SIZE_PORTRAIT})")
    parser.add_argument("--font-size-landscape", type=int, default=FONT_SIZE_LANDSCAPE,
                         help=f"Ukuran font untuk video landscape (default: {FONT_SIZE_LANDSCAPE})")
    parser.add_argument("--crf", type=int, default=18, help="Kualitas video output (default: 18, lebih kecil = lebih bagus)")
    parser.add_argument("--skip-existing", action="store_true", help="Lewati video yang hasilnya sudah ada di folder output")
    args = parser.parse_args()

    input_dir = Path(args.input)
    if not input_dir.is_dir():
        print(f"Folder tidak ditemukan: {input_dir}")
        sys.exit(1)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    videos = sorted([p for p in input_dir.iterdir() if p.suffix.lower() in VIDEO_EXTS])
    if not videos:
        print(f"Tidak ada video di folder {input_dir}")
        sys.exit(1)

    pairs = []
    missing_srt = []
    for v in videos:
        srt = v.with_suffix(".srt")
        if srt.exists():
            pairs.append((v, srt))
        else:
            missing_srt.append(v.name)

    if missing_srt:
        print(f"⚠ {len(missing_srt)} video tidak punya .srt pasangannya, dilewati:")
        for name in missing_srt:
            print(f"    - {name}")

    if not pairs:
        print("Tidak ada pasangan video+srt yang bisa diproses.")
        sys.exit(1)

    print(f"\nAkan memproses {len(pairs)} video -> disimpan ke folder '{out_dir}/'")

    success, failed, skipped = 0, 0, 0
    total_start = time.time()

    for idx, (video_path, srt_path) in enumerate(pairs, start=1):
        print(f"\n[{idx}/{len(pairs)}] {video_path.name}")
        output_path = out_dir / video_path.name

        if args.skip_existing and output_path.exists():
            print("  → sudah ada, dilewati (--skip-existing)")
            skipped += 1
            continue

        start_time = time.time()
        try:
            burn_subtitle(video_path, srt_path, output_path, args.crf, args.font, args.margin_v, args.style,
                          args.font_size_portrait, args.font_size_landscape)
            elapsed = time.time() - start_time
            print(f"  ✓ Selesai dalam {elapsed:.1f} detik → {output_path.name}")
            success += 1
        except Exception as e:
            print(f"  ✗ Gagal memproses {video_path.name}: {e}")
            failed += 1

    total_elapsed = time.time() - total_start
    print(f"\n=== Selesai semua. Berhasil: {success}, Gagal: {failed}, Dilewati: {skipped}, "
          f"Total waktu: {total_elapsed/60:.1f} menit ===")
    print(f"Hasil ada di folder: {out_dir.resolve()}")


if __name__ == "__main__":
    main()