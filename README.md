# MontaVideoSplash

Desktop Python app for joining multiple videos and adding text splash screens before the beginning and before each part.

The program creates this sequence:

```text
Custom intro splash
Part 1
Video 1
Part 2
Video 2
Part 3
Video 3
...
```

Each splash screen lasts up to 2 seconds.

## Features

- Graphical interface with video drag & drop.
- Video reordering with “Move up” and “Move down” buttons.
- Custom intro splash text.
- Custom small label above the title.
- Modern splash screen design: dark background, gradient, subtle glow, and thin border.
- Automatic checks for resolution, video codec, audio presence, and file compatibility.
- Robust concatenation through intermediate `.ts` segments.
- Original videos are not re-encoded: they are only remuxed/copied with `-c copy`.
- Windows portable build support with FFmpeg included inside the executable.

## Development / Debug Requirements

Python 3.10 or newer is recommended.

Install the Python dependencies:

```bat
pip install -r requirements.txt
```

In debug mode, FFmpeg must be installed on the system and available in the PATH.

Check it with:

```bat
ffmpeg -version
ffprobe -version
```

Then run:

```bat
python monta_video_gui.py
```

In the app log, you should see:

```text
Debug mode: I will use FFmpeg from the system PATH.
```

## How to Use

1. Open the program.
2. Enter the intro splash text.
3. Enter the small label above the title, for example `VIDEO SPLASH`, `CHAPTER`, `SERIES`, etc.
4. Drag videos into the list or use “Add videos”.
5. Reorder the videos if needed.
6. Choose the output file.
7. Press “Create video”.

## Input Video Rules

To avoid re-encoding and keep the process fast, the input videos must have:

- the same resolution;
- the same video codec;
- consistent audio presence across all files;
- the same audio codec, if audio is present.

If a video is not compatible, the app shows an error in the log.

## Windows Portable Build with FFmpeg Included

The portable version does not require FFmpeg to be installed on the target PC.

During the build, FFmpeg and FFprobe are taken from the PATH of the build PC and bundled inside the final executable.

First, make sure FFmpeg is available in the PATH of the build PC:

```bat
ffmpeg -version
ffprobe -version
```

Then generate the executable with:

```bat
python build_installer.py
```

The final executable will be created here:

```text
dist/MontaVideoSplash.exe
```

You can copy only this file to another Windows PC.

The target PC does not need:

- Python;
- FFmpeg;
- FFprobe;
- Python dependencies.

In the portable app log, you should see:

```text
Portable mode: I will use FFmpeg included in the executable.
```

## Main Files

```text
monta_video_gui.py      Main GUI application
build_installer.py      Portable build script using PyInstaller
requirements.txt        Python dependencies
README.md               Project documentation
```

## Alternative Manual Build

If you do not want to use `build_installer.py`, you can build manually from PowerShell:

```powershell
$ffmpeg = (Get-Command ffmpeg).Source
$ffprobe = (Get-Command ffprobe).Source

pyinstaller `
  --onefile `
  --windowed `
  --clean `
  --name MontaVideoSplash `
  --additional-hooks-dir=. `
  --add-binary "$ffmpeg;ffmpeg" `
  --add-binary "$ffprobe;ffmpeg" `
  monta_video_gui.py
```

## Technical Notes

In debug mode:

```text
python monta_video_gui.py
```

The program uses FFmpeg from the system PATH.

In PyInstaller executable mode:

```text
MontaVideoSplash.exe
```

The program uses FFmpeg and FFprobe included in the PyInstaller bundle.

This behavior is handled automatically through `sys.frozen`.

## Troubleshooting

### Error: FFmpeg not found in PATH

This happens in debug mode when FFmpeg is not installed or is not available in the PATH.

Check with:

```bat
ffmpeg -version
```

If the command does not work, install FFmpeg and add it to the PATH.

### Portable version error: bundled ffmpeg.exe not found

The build did not include FFmpeg correctly.

Regenerate the executable with:

```bat
python build_installer.py
```

### The video freezes on the first frame

The script already uses concatenation through intermediate `.ts` segments to avoid this problem. If it still happens, the source videos may have internal parameters that are not fully compatible. In that case, normalize the source videos before concatenation.

### Unsupported video codec

Splash screens are automatically encoded for:

- H.264;
- HEVC/H.265;
- MPEG-4.

If the videos use another codec, the script stops the process to avoid producing an invalid output.
