"""Detecção do FFmpeg (subprocesso com argumentos separados, sem shell)."""
from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass


@dataclass(frozen=True)
class FFmpegStatus:
    available: bool
    path: str | None = None
    version: str | None = None
    ffprobe: bool = False

    @property
    def description(self) -> str:
        if not self.available:
            return "FFmpeg não encontrado — instale com: sudo apt install ffmpeg"
        return f"FFmpeg {self.version or ''} ({self.path})".replace("  ", " ")


def detect_ffmpeg() -> FFmpegStatus:
    path = shutil.which("ffmpeg")
    if not path:
        return FFmpegStatus(False)
    try:
        out = subprocess.run([path, "-hide_banner", "-version"], capture_output=True, text=True,
                             timeout=10, check=False).stdout
        first = out.splitlines()[0] if out else ""
        version = first.split()[2] if first.startswith("ffmpeg version") else None
    except (OSError, subprocess.SubprocessError, IndexError):
        return FFmpegStatus(False, path)
    return FFmpegStatus(True, path, version, shutil.which("ffprobe") is not None)
