"""Interface comum dos adaptadores de plataforma."""
from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from mediagrabber.core.errors import (
    FFmpegMissingError, InvalidURLError, MediaGrabberError, UnsupportedContentError,
)
from mediagrabber.core.models import (
    ClassifiedURL, ContentKind, DownloadOptions, DownloadTask, MediaInfo, Platform,
)
from mediagrabber.utils.ffmpeg import FFmpegStatus
from mediagrabber.utils.paths import safe_filename
from mediagrabber.utils.urls import host_of, strip_tracking

FILENAME_TEMPLATE = "%(title).90B [%(id)s].%(ext)s"


@dataclass(frozen=True)
class DownloadContext:
    base_dir: Path
    ffmpeg: FFmpegStatus = field(default_factory=lambda: FFmpegStatus(False))
    embed_metadata: bool = True
    overwrite: bool = False


@dataclass
class CollectionEntry:
    url: str
    media_id: str
    title: str | None = None
    is_video: bool | None = None     # None = desconhecido até a extração
    reason: str | None = None        # motivo para ignorar (ex.: "sem vídeo")


@dataclass
class CollectionListing:
    title: str
    entries: list[CollectionEntry] = field(default_factory=list)
    complete: bool = True
    message: str | None = None       # limitação informada ao usuário


def escape_template(text: str) -> str:
    return text.replace("%", "%%")


def build_format_options(options: DownloadOptions, ffmpeg: FFmpegStatus,
                         embed_metadata: bool = True) -> dict[str, Any]:
    """Converte as escolhas do usuário em parâmetros do yt-dlp (formato, mescla e pós-processamento)."""
    pps: list[dict[str, Any]] = []
    if options.audio_only:
        if not ffmpeg.available:
            raise FFmpegMissingError(
                "A extração de áudio requer o FFmpeg. Instale com: sudo apt install ffmpeg")
        opts: dict[str, Any] = {"format": "ba/b"}
        pps.append({"key": "FFmpegExtractAudio", "preferredcodec": options.audio_format,
                    "preferredquality": "192" if options.audio_format == "mp3" else "0"})
    else:
        h = "" if options.quality == "best" else f"[height<={options.quality}]"
        if ffmpeg.available:
            fmt = {
                "mp4": f"bv*{h}[ext=mp4]+ba[ext=m4a]/b{h}[ext=mp4]/bv*{h}+ba/b{h}/b",
                "webm": f"bv*{h}[ext=webm]+ba[ext=webm]/bv*{h}+ba/b{h}/b",
            }.get(options.container, f"bv*{h}+ba/b{h}/b")
            opts = {"format": fmt, "merge_output_format": options.container}
            if options.container == "mp4":
                # Na mesma resolução, prefere H.264/AAC (reprodução mais compatível).
                opts["format_sort"] = ["res", "fps", "vcodec:h264", "acodec:aac"]
            pps.append({"key": "FFmpegVideoRemuxer",
                        "preferedformat": "webm>webm/mkv" if options.container == "webm" else options.container})
        else:
            # Sem FFmpeg não é possível mesclar vídeo+áudio: usa apenas formatos já combinados.
            opts = {"format": f"b{h}[acodec!=none][vcodec!=none]/b[acodec!=none][vcodec!=none]/b"}
    if embed_metadata and ffmpeg.available:
        pps.append({"key": "FFmpegMetadata", "add_metadata": True, "add_chapters": True})
    opts["postprocessors"] = pps
    return opts


class PlatformAdapter(ABC):
    platform: Platform
    hosts: tuple[str, ...] = ()
    #: tipos de coleção que este adaptador consegue listar
    collection_kinds: tuple[ContentKind, ...] = ()

    @property
    def name(self) -> str:
        return self.platform.label

    def matches(self, url: str) -> bool:
        host = host_of(url)
        return any(host == h or host.endswith("." + h) for h in self.hosts)

    @abstractmethod
    def classify(self, url: str) -> ClassifiedURL:
        """Valida a URL (já normalizada) e identifica o tipo de conteúdo. Lança InvalidURLError."""

    # ---------------------------------------------------------------- helpers
    def _invalid(self, detail: str) -> InvalidURLError:
        return InvalidURLError(f"Link do {self.name} não reconhecido: {detail}")

    def _unsupported(self, detail: str) -> UnsupportedContentError:
        return UnsupportedContentError(f"{self.name}: {detail}")

    def _classified(self, url: str, canonical: str, kind: ContentKind, media_id: str,
                    username: str | None = None) -> ClassifiedURL:
        return ClassifiedURL(url=strip_tracking(url), canonical_url=canonical, platform=self.platform,
                             kind=kind, media_id=media_id, username=username)

    @staticmethod
    def _match(pattern: str, value: str) -> re.Match[str] | None:
        return re.fullmatch(pattern, value)

    # --------------------------------------------------------------- download
    def output_dir_template(self, task: DownloadTask, ctx: DownloadContext) -> str:
        if task.options.audio_only:
            base = ctx.base_dir / "Audio"
        else:
            base = ctx.base_dir / self.platform.folder
        if task.subdir:
            base = base / safe_filename(task.subdir)
        return escape_template(str(base))

    def ydl_options(self, task: DownloadTask, ctx: DownloadContext) -> dict[str, Any]:
        opts = build_format_options(task.options, ctx.ffmpeg, ctx.embed_metadata)
        opts["outtmpl"] = {"default": f"{self.output_dir_template(task, ctx)}/{FILENAME_TEMPLATE}"}
        opts["noplaylist"] = not task.kind.is_collection
        return opts

    def translate_error(self, error: MediaGrabberError) -> MediaGrabberError:
        """Permite que cada plataforma ajuste a mensagem de erro."""
        return error

    def media_info(self, classified: ClassifiedURL, info: dict[str, Any]) -> MediaInfo:
        formats = info.get("formats") or []
        heights = sorted({int(f["height"]) for f in formats
                          if f.get("height") and f.get("vcodec") not in (None, "none")}, reverse=True)
        entries = [{"url": e.get("url") or e.get("webpage_url"), "title": e.get("title")}
                   for e in (info.get("entries") or []) if isinstance(e, dict)]
        size = max((f.get("filesize") or f.get("filesize_approx") or 0 for f in formats), default=0) or None
        return MediaInfo(
            url=classified.canonical_url, platform=self.platform, kind=classified.kind,
            title=info.get("title"), duration=info.get("duration"),
            uploader=info.get("channel") or info.get("uploader"), thumbnail=info.get("thumbnail"),
            heights=heights, has_audio=any(f.get("acodec") not in (None, "none") for f in formats) or not formats,
            is_collection=info.get("_type") == "playlist" or classified.kind.is_collection,
            entries=entries, filesize_approx=size or info.get("filesize_approx"))

    def collection_entry(self, entry: dict[str, Any]) -> CollectionEntry | None:
        """Converte uma entrada 'flat' do yt-dlp em item de coleção."""
        url = entry.get("url") or entry.get("webpage_url")
        if not url:
            return None
        if not url.startswith("http"):
            return None
        return CollectionEntry(url=url, media_id=str(entry.get("id") or url), title=entry.get("title"))
