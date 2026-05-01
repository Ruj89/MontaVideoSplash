#!/usr/bin/env python3
import json
import math
import os
import queue
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageFilter

try:
    from tkinterdnd2 import TkinterDnD, DND_FILES
except ImportError:
    raise SystemExit("Installa tkinterdnd2 con: pip install tkinterdnd2")

import tkinter as tk
from tkinter import filedialog, messagebox, ttk


# -----------------------------
# Gestione FFmpeg:
#
# DEBUG:
#   python monta_video_gui.py
#   -> usa ffmpeg/ffprobe dal PATH
#
# EXE PORTABLE:
#   PyInstaller --onefile con --add-binary
#   -> usa ffmpeg/ffprobe inclusi nell'eseguibile
# -----------------------------

def is_frozen_app():
    return getattr(sys, "frozen", False)


def app_bundle_dir():
    if is_frozen_app():
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent


def find_tool(name):
    """
    In debug usa SOLO il PATH.
    In exe PyInstaller usa SOLO il binario incluso nel bundle.
    """
    exe_name = f"{name}.exe" if os.name == "nt" else name

    if is_frozen_app():
        candidates = [
            app_bundle_dir() / "ffmpeg" / exe_name,
            Path(sys.executable).resolve().parent / "ffmpeg" / exe_name,
        ]

        for candidate in candidates:
            if candidate.exists():
                return str(candidate)

        raise RuntimeError(
            f"Versione portable: non trovo {exe_name} incluso nel bundle.\n\n"
            f"Assicurati di buildare includendo ffmpeg e ffprobe con --add-binary."
        )

    system_tool = shutil.which(name)

    if system_tool:
        return system_tool

    raise RuntimeError(
        f"Modalità debug: non trovo {name} nel PATH di sistema.\n\n"
        f"Installa FFmpeg sul PC di sviluppo oppure aggiungilo al PATH.\n"
        f"Nella versione .exe portable, invece, FFmpeg verrà incluso nel bundle."
    )


def ffmpeg_bin():
    return find_tool("ffmpeg")


def ffprobe_bin():
    return find_tool("ffprobe")


# -----------------------------
# Utility FFmpeg / FFprobe
# -----------------------------

def log_cmd(cmd):
    return " ".join(shlex.quote(str(c)) for c in cmd)


def run(cmd, log):
    log(f"\n$ {log_cmd(cmd)}\n")

    process = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        universal_newlines=True,
    )

    for line in process.stdout:
        log(line.rstrip())

    code = process.wait()

    if code != 0:
        raise RuntimeError(f"Comando fallito con codice {code}")


def ffprobe(path):
    cmd = [
        ffprobe_bin(),
        "-v", "error",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]

    out = subprocess.check_output(cmd, text=True)
    return json.loads(out)


def get_video_info(path):
    data = ffprobe(path)

    video = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    audio = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)

    if not video:
        raise RuntimeError(f"Nessuno stream video trovato in: {path}")

    fps = video.get("avg_frame_rate")

    if not fps or fps == "0/0":
        fps = video.get("r_frame_rate", "30/1")

    duration = None

    if data.get("format", {}).get("duration"):
        duration = float(data["format"]["duration"])
    elif video.get("duration"):
        duration = float(video["duration"])

    if duration is None or duration <= 0:
        raise RuntimeError(f"Durata non rilevabile per: {path}")

    return {
        "width": int(video["width"]),
        "height": int(video["height"]),
        "codec": video.get("codec_name"),
        "pix_fmt": video.get("pix_fmt", "yuv420p"),
        "fps": fps,
        "duration": duration,
        "has_audio": audio is not None,
        "audio_codec": audio.get("codec_name") if audio else None,
        "audio_rate": int(audio.get("sample_rate", 48000)) if audio else 48000,
        "audio_channels": int(audio.get("channels", 2)) if audio else 2,
    }


# -----------------------------
# Grafica splash screen
# -----------------------------

def load_font(size):
    candidates = [
        # Font locali opzionali nella cartella del progetto / bundle
        app_bundle_dir() / "fonts" / "Montserrat-Bold.ttf",
        app_bundle_dir() / "fonts" / "Inter-Bold.ttf",
        app_bundle_dir() / "fonts" / "Oswald-Bold.ttf",

        # Windows
        "C:/Windows/Fonts/montserrat-bold.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/calibrib.ttf",

        # macOS
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/System/Library/Fonts/Supplemental/Helvetica.ttc",

        # Linux
        "/usr/share/fonts/truetype/montserrat/Montserrat-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]

    for p in candidates:
        p = Path(p)

        if p.exists():
            try:
                return ImageFont.truetype(str(p), size)
            except Exception:
                pass

    return ImageFont.load_default()


def lerp(a, b, t):
    return int(a + (b - a) * t)


def vertical_gradient(size, top_color, bottom_color):
    width, height = size
    img = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(img)

    for y in range(height):
        t = y / max(height - 1, 1)
        color = (
            lerp(top_color[0], bottom_color[0], t),
            lerp(top_color[1], bottom_color[1], t),
            lerp(top_color[2], bottom_color[2], t),
        )
        draw.line([(0, y), (width, y)], fill=color)

    return img


def add_vignette(img, strength=170):
    width, height = img.size

    small_w = max(64, width // 12)
    small_h = max(64, height // 12)

    mask = Image.new("L", (small_w, small_h), 0)
    px = mask.load()

    cx = small_w / 2
    cy = small_h / 2
    max_dist = math.sqrt(cx * cx + cy * cy)

    for y in range(small_h):
        for x in range(small_w):
            dx = x - cx
            dy = y - cy
            dist = math.sqrt(dx * dx + dy * dy)
            t = min(1.0, dist / max_dist)
            alpha = int((t ** 1.8) * strength)
            px[x, y] = alpha

    mask = mask.resize((width, height), Image.Resampling.BICUBIC)

    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    overlay.putalpha(mask)

    return Image.alpha_composite(img.convert("RGBA"), overlay)


def wrap_text(text, font, max_width, draw):
    words = text.split()

    if not words:
        return [""]

    lines = []
    current = ""

    for word in words:
        test = word if not current else current + " " + word
        bbox = draw.textbbox((0, 0), test, font=font)

        if bbox[2] - bbox[0] <= max_width:
            current = test
        else:
            if current:
                lines.append(current)
            current = word

    if current:
        lines.append(current)

    return lines


def draw_centered_glow_text(img, text, font, center_x, center_y, fill, glow_fill, glow_radius):
    text_layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    glow_layer = Image.new("RGBA", img.size, (0, 0, 0, 0))

    d_text = ImageDraw.Draw(text_layer)
    d_glow = ImageDraw.Draw(glow_layer)

    bbox = d_text.textbbox((0, 0), text, font=font)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]

    x = int(center_x - text_w / 2)
    y = int(center_y - text_h / 2)

    d_glow.text((x, y), text, font=font, fill=glow_fill)
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=glow_radius))

    d_text.text((x, y), text, font=font, fill=fill)

    img = Image.alpha_composite(img.convert("RGBA"), glow_layer)
    img = Image.alpha_composite(img, text_layer)

    return img, (x, y, text_w, text_h)


def fit_single_line_font(text, start_size, min_size, max_width, draw):
    text = (text or "").strip()

    if not text:
        text = " "

    size = start_size

    while size >= min_size:
        font = load_font(size)
        bbox = draw.textbbox((0, 0), text, font=font)
        text_w = bbox[2] - bbox[0]

        if text_w <= max_width:
            return font, bbox

        size -= 1

    font = load_font(min_size)
    bbox = draw.textbbox((0, 0), text, font=font)
    return font, bbox


def make_splash_png(text, width, height, output_png, meta_text="VIDEO SPLASH"):
    bg_top = (9, 16, 30)
    bg_bottom = (1, 3, 8)

    title_fill = (230, 250, 255, 255)
    glow_fill = (80, 210, 255, 145)
    accent = (90, 220, 255, 155)
    accent_soft = (60, 180, 230, 85)
    meta_fill = (125, 205, 235, 210)

    img = vertical_gradient((width, height), bg_top, bg_bottom).convert("RGBA")

    # Bagliori astratti morbidi
    light_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ld = ImageDraw.Draw(light_layer)

    ld.ellipse(
        (
            -int(width * 0.12),
            -int(height * 0.22),
            int(width * 0.48),
            int(height * 0.42),
        ),
        fill=(0, 130, 220, 48),
    )

    ld.ellipse(
        (
            int(width * 0.58),
            int(height * 0.62),
            int(width * 1.12),
            int(height * 1.14),
        ),
        fill=(40, 190, 255, 34),
    )

    light_layer = light_layer.filter(ImageFilter.GaussianBlur(radius=max(35, int(height * 0.045))))
    img = Image.alpha_composite(img, light_layer)

    # Vignetta
    img = add_vignette(img, strength=150)

    draw = ImageDraw.Draw(img)

    # Cornice sottile
    margin = int(min(width, height) * 0.045)
    border_w = max(2, int(min(width, height) * 0.0025))
    radius = int(min(width, height) * 0.028)

    draw.rounded_rectangle(
        [margin, margin, width - margin, height - margin],
        radius=radius,
        outline=(70, 180, 235, 105),
        width=border_w,
    )

    # Piccola linea superiore
    center_x = width // 2
    line_w = int(width * 0.16)
    line_h = max(2, int(height * 0.004))
    top_line_y = int(height * 0.31)

    draw.rounded_rectangle(
        [
            center_x - line_w // 2,
            top_line_y,
            center_x + line_w // 2,
            top_line_y + line_h,
        ],
        radius=line_h,
        fill=accent,
    )

    # Etichetta piccola personalizzabile, ridimensionata automaticamente
    meta_text = (meta_text or "").strip()

    if meta_text:
        max_meta_width = int(width * 0.72)
        meta_start_size = max(18, int(height * 0.032))
        meta_min_size = max(11, int(height * 0.016))

        meta_font, meta_bbox = fit_single_line_font(
            text=meta_text,
            start_size=meta_start_size,
            min_size=meta_min_size,
            max_width=max_meta_width,
            draw=draw,
        )

        meta_w = meta_bbox[2] - meta_bbox[0]

        draw.text(
            (center_x - meta_w // 2, top_line_y + int(height * 0.025)),
            meta_text,
            font=meta_font,
            fill=meta_fill,
        )

    # Titolo grande
    max_text_width = int(width * 0.74)
    max_text_height = int(height * 0.34)
    font_size = max(34, int(height * 0.108))

    dummy = ImageDraw.Draw(Image.new("RGB", (10, 10)))

    while font_size > 20:
        title_font = load_font(font_size)
        lines = wrap_text(text, title_font, max_text_width, dummy)

        boxes = [dummy.textbbox((0, 0), line, font=title_font) for line in lines]
        heights = [b[3] - b[1] for b in boxes]
        widths = [b[2] - b[0] for b in boxes]

        spacing = int(font_size * 0.23)
        total_h = sum(heights) + spacing * (len(lines) - 1)

        if max(widths) <= max_text_width and total_h <= max_text_height:
            break

        font_size -= 2

    boxes = [dummy.textbbox((0, 0), line, font=title_font) for line in lines]
    heights = [b[3] - b[1] for b in boxes]
    spacing = int(font_size * 0.23)
    total_h = sum(heights) + spacing * (len(lines) - 1)

    y = int(height * 0.54 - total_h / 2)
    bounds = []

    for i, line in enumerate(lines):
        line_center_y = y + heights[i] / 2

        img, b = draw_centered_glow_text(
            img=img,
            text=line,
            font=title_font,
            center_x=center_x,
            center_y=line_center_y,
            fill=title_fill,
            glow_fill=glow_fill,
            glow_radius=max(8, int(height * 0.013)),
        )

        bounds.append(b)
        y += heights[i] + spacing

    draw = ImageDraw.Draw(img)

    # Linea inferiore
    if bounds:
        bottom = max(b[1] + b[3] for b in bounds)
    else:
        bottom = int(height * 0.6)

    bottom_line_y = bottom + int(height * 0.055)

    draw.rounded_rectangle(
        [
            center_x - line_w // 2,
            bottom_line_y,
            center_x + line_w // 2,
            bottom_line_y + line_h,
        ],
        radius=line_h,
        fill=accent_soft,
    )

    # Micro flare sulla linea inferiore
    flare = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    fd = ImageDraw.Draw(flare)

    flare_w = int(width * 0.22)
    flare_h = int(height * 0.025)

    fd.ellipse(
        [
            center_x - flare_w // 2,
            bottom_line_y - flare_h,
            center_x + flare_w // 2,
            bottom_line_y + flare_h,
        ],
        fill=(90, 220, 255, 45),
    )

    flare = flare.filter(ImageFilter.GaussianBlur(radius=max(12, int(height * 0.018))))
    img = Image.alpha_composite(img, flare)

    img.convert("RGB").save(output_png)


# -----------------------------
# Encoder splash
# -----------------------------

def channel_layout(channels):
    return {
        1: "mono",
        2: "stereo",
        6: "5.1",
        8: "7.1",
    }.get(channels, "stereo")


def video_encoder_for(codec):
    if codec == "h264":
        return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18"]

    if codec == "hevc":
        return ["-c:v", "libx265", "-preset", "veryfast", "-crf", "22", "-tag:v", "hvc1"]

    if codec == "mpeg4":
        return ["-c:v", "mpeg4", "-q:v", "2"]

    raise RuntimeError(
        f"Codec video non gestito per gli splash: {codec}.\n"
        f"Supportati automaticamente: h264, hevc, mpeg4."
    )


def audio_encoder_for(codec):
    if codec == "aac":
        return ["-c:a", "aac", "-b:a", "192k"]

    if codec == "mp3":
        return ["-c:a", "libmp3lame", "-b:a", "192k"]

    if codec == "ac3":
        return ["-c:a", "ac3", "-b:a", "192k"]

    return ["-c:a", "aac", "-b:a", "192k"]


def make_splash_video(png, output_video, info, duration, log):
    fps = info["fps"]

    cmd = [
        ffmpeg_bin(),
        "-y",
        "-loop", "1",
        "-framerate", fps,
        "-t", str(duration),
        "-i", str(png),
    ]

    if info["has_audio"]:
        cmd += [
            "-f", "lavfi",
            "-t", str(duration),
            "-i",
            f"anullsrc=channel_layout={channel_layout(info['audio_channels'])}:sample_rate={info['audio_rate']}",
        ]

    cmd += ["-map", "0:v:0"]

    if info["has_audio"]:
        cmd += ["-map", "1:a:0"]

    cmd += [
        "-r", fps,
        "-pix_fmt", "yuv420p",
        *video_encoder_for(info["codec"]),
    ]

    if info["has_audio"]:
        cmd += audio_encoder_for(info["audio_codec"])
        cmd += ["-shortest"]

    cmd += [
        "-movflags", "+faststart",
        str(output_video),
    ]

    run(cmd, log)


# -----------------------------
# Concatenazione robusta via TS
# Evita blocco sul primo frame
# -----------------------------

def video_bsf_for(codec):
    if codec == "h264":
        return ["-bsf:v", "h264_mp4toannexb"]

    if codec == "hevc":
        return ["-bsf:v", "hevc_mp4toannexb"]

    return []


def remux_to_ts(src, dst, info, log):
    cmd = [
        ffmpeg_bin(),
        "-y",
        "-i", str(src),
        "-map", "0:v:0",
    ]

    if info["has_audio"]:
        cmd += ["-map", "0:a:0?"]

    cmd += [
        "-c", "copy",
        *video_bsf_for(info["codec"]),
        "-f", "mpegts",
        str(dst),
    ]

    run(cmd, log)


def seconds_to_ms(value):
    return max(0, int(round(float(value) * 1000)))


def escape_ffmetadata_value(value):
    return str(value).replace("\\", "\\\\").replace("=", "\\=").replace(";", "\\;").replace("#", "\\#").replace("\n", " ")


def build_chapters(video_infos, splash_duration):
    chapters = []
    current_ms = 0
    splash_ms = seconds_to_ms(splash_duration)

    chapters.append({
        "title": "Intro",
        "start": current_ms,
        "end": current_ms + splash_ms,
    })

    current_ms += splash_ms

    for index, info in enumerate(video_infos, start=1):
        part_start = current_ms
        current_ms += splash_ms
        current_ms += seconds_to_ms(info["duration"])

        chapters.append({
            "title": f"Parte {index}",
            "start": part_start,
            "end": current_ms,
        })

    return chapters


def write_chapters_metadata(chapters, metadata_file):
    with Path(metadata_file).open("w", encoding="utf-8", newline="\n") as f:
        f.write(";FFMETADATA1\n")

        for chapter in chapters:
            start = int(chapter["start"])
            end = int(chapter["end"])

            if end <= start:
                end = start + 1

            f.write("\n[CHAPTER]\n")
            f.write("TIMEBASE=1/1000\n")
            f.write(f"START={start}\n")
            f.write(f"END={end}\n")
            f.write(f"title={escape_ffmetadata_value(chapter['title'])}\n")


def apply_chapters_to_output(output, chapters, log):
    output = Path(output).resolve()

    if not chapters:
        return

    mp4_like = output.suffix.lower() in {".mp4", ".m4v", ".mov"}

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        metadata_file = tmp / "chapters.ffmetadata"
        temp_output = tmp / output.name

        write_chapters_metadata(chapters, metadata_file)

        log("Aggiungo i capitoli al file finale...")

        cmd = [
            ffmpeg_bin(),
            "-y",
            "-i", str(output),
            "-i", str(metadata_file),
            "-map", "0",
            "-map_metadata", "1",
            "-map_chapters", "1",
            "-c", "copy",
        ]

        if mp4_like:
            cmd += ["-movflags", "+faststart"]

        cmd += [str(temp_output)]

        run(cmd, log)
        shutil.move(str(temp_output), str(output))


def concat_copy(files, output, log, info, chapters=None):
    output = Path(output).resolve()

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)

        ts_files = []

        for i, src in enumerate(files):
            ts = tmp / f"part_{i:04d}.ts"
            log(f"Preparo segmento {i + 1}/{len(files)}...")
            remux_to_ts(src, ts, info, log)
            ts_files.append(ts)

        joined_ts = tmp / "joined.ts"

        log("Unisco i segmenti...")
        with joined_ts.open("wb") as out:
            for ts in ts_files:
                with ts.open("rb") as inp:
                    shutil.copyfileobj(inp, out)

        cmd = [
            ffmpeg_bin(),
            "-y",
            "-fflags", "+genpts",
            "-i", str(joined_ts),
            "-map", "0",
            "-c", "copy",
        ]

        mp4_like = output.suffix.lower() in {".mp4", ".m4v", ".mov"}

        if mp4_like and info["has_audio"] and info["audio_codec"] == "aac":
            cmd += ["-bsf:a", "aac_adtstoasc"]

        if mp4_like:
            cmd += ["-movflags", "+faststart"]

        cmd += [str(output)]

        run(cmd, log)

    apply_chapters_to_output(output, chapters, log)


# -----------------------------
# Logica principale
# -----------------------------

def build_video(videos, title_text, meta_text, output, duration, log):
    duration = min(float(duration), 2.0)

    videos = [Path(v) for v in videos]
    output = Path(output).resolve()

    if not title_text.strip():
        raise RuntimeError("Inserisci il testo iniziale.")

    if not videos:
        raise RuntimeError("Aggiungi almeno un video.")

    for v in videos:
        if not v.exists():
            raise FileNotFoundError(v)

    log("Controllo FFmpeg...")
    log(f"FFmpeg: {ffmpeg_bin()}")
    log(f"FFprobe: {ffprobe_bin()}")

    log("Analisi dei video...")

    first_info = get_video_info(videos[0])
    video_infos = [first_info]

    for v in videos[1:]:
        info = get_video_info(v)

        if info["width"] != first_info["width"] or info["height"] != first_info["height"]:
            raise RuntimeError(f"Dimensioni diverse: {v}")

        if info["codec"] != first_info["codec"]:
            raise RuntimeError(f"Codec video diverso: {v}")

        if info["has_audio"] != first_info["has_audio"]:
            raise RuntimeError(f"Audio non coerente tra i file: {v}")

        if info["has_audio"] and info["audio_codec"] != first_info["audio_codec"]:
            raise RuntimeError(f"Codec audio diverso: {v}")

        video_infos.append(info)

    output.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        sequence = []

        splash_specs = [("intro", title_text.strip())]

        for i in range(len(videos)):
            splash_specs.append((f"parte_{i + 1}", f"Parte {i + 1}"))

        splash_videos = {}

        for name, text in splash_specs:
            log(f"Creo splash: {text}")

            png = tmp / f"{name}.png"
            mp4 = tmp / f"{name}.mp4"

            make_splash_png(
                text=text,
                width=first_info["width"],
                height=first_info["height"],
                output_png=png,
                meta_text=meta_text,
            )

            make_splash_video(
                png=png,
                output_video=mp4,
                info=first_info,
                duration=duration,
                log=log,
            )

            splash_videos[name] = mp4

        sequence.append(splash_videos["intro"])

        for i, video in enumerate(videos, start=1):
            sequence.append(splash_videos[f"parte_{i}"])
            sequence.append(video)

        chapters = build_chapters(video_infos, duration)

        log("Concatenazione finale senza ricodificare i video originali...")
        concat_copy(sequence, output, log, first_info, chapters=chapters)

    log(f"\nFatto: {output}")


# -----------------------------
# GUI Drag & Drop
# -----------------------------

class App(TkinterDnD.Tk):
    def __init__(self):
        super().__init__()

        self.title("Monta video con splash screen")
        self.geometry("940x690")
        self.minsize(840, 600)

        self.log_queue = queue.Queue()
        self.worker = None

        self.create_widgets()
        self.after(100, self.flush_log_queue)

    def create_widgets(self):
        root = ttk.Frame(self, padding=14)
        root.pack(fill="both", expand=True)

        ttk.Label(root, text="Testo splash iniziale").grid(row=0, column=0, sticky="w")

        self.title_var = tk.StringVar()
        title_entry = ttk.Entry(root, textvariable=self.title_var)
        title_entry.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(4, 12))

        ttk.Label(root, text="Etichetta piccola sopra al titolo").grid(row=2, column=0, sticky="w")

        self.meta_var = tk.StringVar(value="VIDEO SPLASH")
        meta_entry = ttk.Entry(root, textvariable=self.meta_var)
        meta_entry.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(4, 12))

        ttk.Label(root, text="Video").grid(row=4, column=0, sticky="w")

        self.listbox = tk.Listbox(root, selectmode=tk.EXTENDED, height=10)
        self.listbox.grid(row=5, column=0, columnspan=3, sticky="nsew", pady=(4, 8))

        self.listbox.drop_target_register(DND_FILES)
        self.listbox.dnd_bind("<<Drop>>", self.on_drop)

        scrollbar = ttk.Scrollbar(root, orient="vertical", command=self.listbox.yview)
        scrollbar.grid(row=5, column=3, sticky="ns", pady=(4, 8))
        self.listbox.config(yscrollcommand=scrollbar.set)

        buttons = ttk.Frame(root)
        buttons.grid(row=6, column=0, columnspan=4, sticky="ew", pady=(0, 12))

        ttk.Button(buttons, text="Aggiungi video", command=self.add_files).pack(side="left")
        ttk.Button(buttons, text="Rimuovi selezionati", command=self.remove_selected).pack(side="left", padx=6)
        ttk.Button(buttons, text="Sposta su", command=self.move_up).pack(side="left")
        ttk.Button(buttons, text="Sposta giù", command=self.move_down).pack(side="left", padx=6)
        ttk.Button(buttons, text="Svuota lista", command=self.clear_files).pack(side="left")

        ttk.Label(root, text="Output").grid(row=7, column=0, sticky="w")

        self.output_var = tk.StringVar(value=str(Path.cwd() / "finale.mp4"))
        output_entry = ttk.Entry(root, textvariable=self.output_var)
        output_entry.grid(row=8, column=0, columnspan=3, sticky="ew", pady=(4, 12))

        ttk.Button(root, text="Scegli...", command=self.choose_output).grid(
            row=8,
            column=3,
            sticky="ew",
            padx=(8, 0),
            pady=(4, 12),
        )

        options = ttk.Frame(root)
        options.grid(row=9, column=0, columnspan=4, sticky="ew", pady=(0, 12))

        ttk.Label(options, text="Durata splash, max 2 secondi").pack(side="left")

        self.duration_var = tk.DoubleVar(value=2.0)
        duration_spin = ttk.Spinbox(
            options,
            from_=0.5,
            to=2.0,
            increment=0.5,
            textvariable=self.duration_var,
            width=6,
        )
        duration_spin.pack(side="left", padx=8)

        self.start_button = ttk.Button(root, text="Crea video", command=self.start_build)
        self.start_button.grid(row=10, column=0, columnspan=4, sticky="ew", pady=(0, 12))

        ttk.Label(root, text="Log").grid(row=11, column=0, sticky="w")

        self.log_text = tk.Text(root, height=13, wrap="word")
        self.log_text.grid(row=12, column=0, columnspan=4, sticky="nsew", pady=(4, 0))

        log_scroll = ttk.Scrollbar(root, orient="vertical", command=self.log_text.yview)
        log_scroll.grid(row=12, column=4, sticky="ns", pady=(4, 0))
        self.log_text.config(yscrollcommand=log_scroll.set)

        if is_frozen_app():
            hint_mode = "Modalità portable: userò FFmpeg incluso nell'eseguibile."
        else:
            hint_mode = "Modalità debug: userò FFmpeg dal PATH di sistema."

        hint = (
            "Trascina qui i video oppure usa “Aggiungi video”. "
            "L'ordine nella lista sarà l'ordine finale.\n"
            f"{hint_mode}"
        )

        self.log(hint)

        root.columnconfigure(0, weight=1)
        root.columnconfigure(1, weight=1)
        root.columnconfigure(2, weight=1)
        root.columnconfigure(3, weight=0)
        root.rowconfigure(5, weight=1)
        root.rowconfigure(12, weight=1)

    def log(self, text):
        self.log_queue.put(str(text))

    def flush_log_queue(self):
        while True:
            try:
                msg = self.log_queue.get_nowait()
            except queue.Empty:
                break

            self.log_text.insert("end", msg + "\n")
            self.log_text.see("end")

        self.after(100, self.flush_log_queue)

    def add_video_paths(self, paths):
        valid_exts = {
            ".mp4",
            ".mov",
            ".mkv",
            ".m4v",
            ".avi",
            ".webm",
        }

        existing = set(self.listbox.get(0, "end"))
        added = 0

        for p in paths:
            path = Path(p)

            if path.is_file() and path.suffix.lower() in valid_exts:
                s = str(path.resolve())

                if s not in existing:
                    self.listbox.insert("end", s)
                    existing.add(s)
                    added += 1

        self.log(f"Aggiunti {added} video.")

    def on_drop(self, event):
        paths = self.tk.splitlist(event.data)
        self.add_video_paths(paths)

    def add_files(self):
        files = filedialog.askopenfilenames(
            title="Scegli video",
            filetypes=[
                ("Video", "*.mp4 *.mov *.mkv *.m4v *.avi *.webm"),
                ("Tutti i file", "*.*"),
            ],
        )

        self.add_video_paths(files)

    def remove_selected(self):
        selected = list(self.listbox.curselection())
        selected.reverse()

        for i in selected:
            self.listbox.delete(i)

    def clear_files(self):
        self.listbox.delete(0, "end")

    def move_up(self):
        selected = list(self.listbox.curselection())

        for i in selected:
            if i == 0:
                continue

            text = self.listbox.get(i)
            self.listbox.delete(i)
            self.listbox.insert(i - 1, text)
            self.listbox.selection_set(i - 1)

    def move_down(self):
        selected = list(self.listbox.curselection())
        selected.reverse()

        size = self.listbox.size()

        for i in selected:
            if i >= size - 1:
                continue

            text = self.listbox.get(i)
            self.listbox.delete(i)
            self.listbox.insert(i + 1, text)
            self.listbox.selection_set(i + 1)

    def choose_output(self):
        path = filedialog.asksaveasfilename(
            title="Salva video finale",
            defaultextension=".mp4",
            filetypes=[
                ("MP4", "*.mp4"),
                ("MOV", "*.mov"),
                ("MKV", "*.mkv"),
                ("Tutti i file", "*.*"),
            ],
        )

        if path:
            self.output_var.set(path)

    def start_build(self):
        if self.worker and self.worker.is_alive():
            return

        videos = list(self.listbox.get(0, "end"))
        title_text = self.title_var.get()
        meta_text = self.meta_var.get()
        output = self.output_var.get()
        duration = self.duration_var.get()

        self.start_button.config(state="disabled")
        self.log_text.delete("1.0", "end")

        def job():
            try:
                build_video(
                    videos=videos,
                    title_text=title_text,
                    meta_text=meta_text,
                    output=output,
                    duration=duration,
                    log=self.log,
                )

                self.log("\nCompletato.")
                self.after(
                    0,
                    lambda: messagebox.showinfo("Fatto", "Video creato correttamente."),
                )

            except Exception as exc:
                err = str(exc)
                self.log(f"\nERRORE: {err}")
                self.after(
                    0,
                    lambda err=err: messagebox.showerror("Errore", err),
                )

            finally:
                self.after(0, lambda: self.start_button.config(state="normal"))

        self.worker = threading.Thread(target=job, daemon=True)
        self.worker.start()


if __name__ == "__main__":
    app = App()
    app.mainloop()
