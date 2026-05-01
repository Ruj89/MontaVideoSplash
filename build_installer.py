#!/usr/bin/env python3
import os
import shutil
import subprocess
import sys
from pathlib import Path


APP_NAME = "MontaVideoSplash"
MAIN_SCRIPT = "monta_video_gui.py"
HOOK_FILE = "hook-tkinterdnd2.py"


def run(cmd):
    print("\n> " + " ".join(f'"{c}"' if " " in str(c) else str(c) for c in cmd))
    subprocess.run(cmd, check=True)


def require_file(path):
    path = Path(path)

    if not path.exists():
        raise SystemExit(f"ERRORE: file mancante: {path}")

    return path.resolve()


def require_tool(name):
    tool = shutil.which(name)

    if not tool:
        raise SystemExit(
            f"ERRORE: non trovo {name} nel PATH.\n"
            f"Installa FFmpeg sul PC di build e verifica con:\n"
            f"  {name} -version"
        )

    return Path(tool).resolve()


def ensure_python_package(import_name, pip_name=None):
    pip_name = pip_name or import_name

    try:
        __import__(import_name)
    except ImportError:
        print(f"Pacchetto mancante: {pip_name}")
        print(f"Installazione automatica di {pip_name}...")
        run([sys.executable, "-m", "pip", "install", pip_name])


def write_tkinterdnd_hook():
    hook_path = Path(HOOK_FILE)

    hook_content = """from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

datas = collect_data_files("tkinterdnd2")
binaries = collect_dynamic_libs("tkinterdnd2")
"""

    hook_path.write_text(hook_content, encoding="utf-8")
    return hook_path.resolve()


def clean_old_outputs():
    for folder in ["build", "dist"]:
        p = Path(folder)
        if p.exists():
            print(f"Rimuovo {p}...")
            shutil.rmtree(p)

    spec = Path(f"{APP_NAME}.spec")
    if spec.exists():
        print(f"Rimuovo {spec}...")
        spec.unlink()


def add_binary_arg(source, target_folder):
    """
    PyInstaller usa:
    Windows: sorgente;destinazione
    macOS/Linux: sorgente:destinazione
    """
    separator = ";" if os.name == "nt" else ":"
    return f"{source}{separator}{target_folder}"


def main():
    print("Build installer / exe portable")
    print("=" * 40)

    main_script = require_file(MAIN_SCRIPT)

    ffmpeg = require_tool("ffmpeg")
    ffprobe = require_tool("ffprobe")

    print(f"FFmpeg trovato:  {ffmpeg}")
    print(f"FFprobe trovato: {ffprobe}")

    ensure_python_package("PIL", "pillow")
    ensure_python_package("tkinterdnd2", "tkinterdnd2")
    ensure_python_package("PyInstaller", "pyinstaller")

    hook_path = write_tkinterdnd_hook()

    clean_old_outputs()

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--windowed",
        "--clean",
        "--name",
        APP_NAME,
        "--additional-hooks-dir",
        str(hook_path.parent),

        # Qui prende ffmpeg e ffprobe dal PATH del PC di build
        # e li inserisce dentro l'exe finale.
        "--add-binary",
        add_binary_arg(ffmpeg, "ffmpeg"),
        "--add-binary",
        add_binary_arg(ffprobe, "ffmpeg"),

        str(main_script),
    ]

    # Se esiste una cartella fonts/, la includo automaticamente.
    fonts_dir = Path("fonts")
    if fonts_dir.exists() and fonts_dir.is_dir():
        cmd.insert(-1, "--add-data")
        cmd.insert(-1, add_binary_arg(fonts_dir.resolve(), "fonts"))

    run(cmd)

    exe_name = f"{APP_NAME}.exe" if os.name == "nt" else APP_NAME
    final_exe = Path("dist") / exe_name

    print("\nBuild completata.")
    print(f"Eseguibile portable creato qui:\n  {final_exe.resolve()}")

    if os.name == "nt":
        print(
            "\nPuoi copiare questo singolo file su un altro PC Windows.\n"
            "Sul PC target non serve installare FFmpeg."
        )


if __name__ == "__main__":
    main()