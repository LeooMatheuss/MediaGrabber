"""Formatação de tamanhos, velocidades e durações para exibição."""
from __future__ import annotations

import time


def human_bytes(n: float | None) -> str:
    if n is None:
        return "—"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def human_speed(bps: float | None) -> str:
    return "—" if not bps else f"{human_bytes(bps)}/s"


def human_duration(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def human_time(ts: float | None) -> str:
    return "—" if not ts else time.strftime("%d/%m/%Y %H:%M", time.localtime(ts))
