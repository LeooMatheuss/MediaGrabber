"""Modelos de domínio compartilhados entre núcleo, fila, armazenamento e interface."""
from __future__ import annotations

import time
import uuid
from dataclasses import asdict, dataclass, field, fields
from enum import StrEnum
from typing import Any


class Platform(StrEnum):
    INSTAGRAM = "instagram"
    YOUTUBE = "youtube"
    TIKTOK = "tiktok"
    TWITTER = "twitter"

    @property
    def label(self) -> str:
        return {"instagram": "Instagram", "youtube": "YouTube", "tiktok": "TikTok",
                "twitter": "X (Twitter)"}[self.value]

    @property
    def folder(self) -> str:
        return {"instagram": "Instagram", "youtube": "YouTube", "tiktok": "TikTok",
                "twitter": "X"}[self.value]


class ContentKind(StrEnum):
    VIDEO = "video"
    REEL = "reel"
    POST = "post"
    SHORT = "short"
    STORY = "story"
    PROFILE = "profile"
    PLAYLIST = "playlist"
    CHANNEL = "channel"

    @property
    def label(self) -> str:
        return {"video": "Vídeo", "reel": "Reel", "post": "Publicação", "short": "Short",
                "story": "Story", "profile": "Perfil", "playlist": "Playlist",
                "channel": "Canal"}[self.value]

    @property
    def is_collection(self) -> bool:
        return self in (ContentKind.PROFILE, ContentKind.PLAYLIST, ContentKind.CHANNEL)


class TaskStatus(StrEnum):
    WAITING = "waiting"
    ANALYZING = "analyzing"
    DOWNLOADING = "downloading"
    PROCESSING = "processing"
    PAUSED = "paused"
    COMPLETED = "completed"
    ERROR = "error"
    CANCELLED = "cancelled"

    @property
    def label(self) -> str:
        return {"waiting": "Aguardando", "analyzing": "Analisando", "downloading": "Baixando",
                "processing": "Processando", "paused": "Pausado", "completed": "Concluído",
                "error": "Erro", "cancelled": "Cancelado"}[self.value]

    @property
    def is_active(self) -> bool:
        return self in (TaskStatus.ANALYZING, TaskStatus.DOWNLOADING, TaskStatus.PROCESSING)

    @property
    def is_terminal(self) -> bool:
        return self in (TaskStatus.COMPLETED, TaskStatus.ERROR, TaskStatus.CANCELLED)


QUALITY_CHOICES = ("best", "2160", "1440", "1080", "720", "480", "360", "240", "144")
VIDEO_CONTAINERS = ("mp4", "mkv", "webm")
AUDIO_FORMATS = ("mp3", "m4a", "opus")


@dataclass
class DownloadOptions:
    quality: str = "best"
    container: str = "mp4"
    audio_only: bool = False
    audio_format: str = "mp3"

    def __post_init__(self) -> None:
        if self.quality not in QUALITY_CHOICES:
            self.quality = "best"
        if self.container not in VIDEO_CONTAINERS:
            self.container = "mp4"
        if self.audio_format not in AUDIO_FORMATS:
            self.audio_format = "mp3"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> DownloadOptions:
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in (data or {}).items() if k in names})

    def summary(self) -> str:
        if self.audio_only:
            return f"Áudio {self.audio_format}"
        q = "melhor" if self.quality == "best" else f"{self.quality}p"
        return f"{q} {self.container}"


@dataclass(frozen=True)
class ClassifiedURL:
    """Resultado da validação/classificação de uma URL por um adaptador."""
    url: str
    canonical_url: str
    platform: Platform
    kind: ContentKind
    media_id: str
    username: str | None = None

    @property
    def dedupe_key(self) -> str:
        return f"{self.platform.value}:{self.kind.value if self.kind.is_collection else 'media'}:{self.media_id}"


def _now() -> float:
    return time.time()


@dataclass
class DownloadTask:
    url: str
    canonical_url: str
    dedupe_key: str
    platform: Platform
    kind: ContentKind
    options: DownloadOptions = field(default_factory=DownloadOptions)
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    status: TaskStatus = TaskStatus.WAITING
    title: str | None = None
    group: str | None = None          # ex.: nome do perfil do Instagram
    subdir: str | None = None         # subpasta fixa dentro da pasta da plataforma
    profile_run_id: int | None = None
    progress: float = 0.0             # 0..1
    downloaded_bytes: int = 0
    total_bytes: int | None = None
    speed: float | None = None
    eta: int | None = None
    stage: str | None = None          # texto curto (ex.: "item 2/3", "mesclando")
    file_paths: list[str] = field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    attempts: int = 0
    not_before: float = 0.0           # agendamento de nova tentativa
    note: str | None = None
    created_at: float = field(default_factory=_now)
    updated_at: float = field(default_factory=_now)

    @property
    def queue_key(self) -> str:
        """Chave de duplicidade: mesma mídia + mesmo modo (vídeo/áudio)."""
        return f"{self.dedupe_key}|{'audio' if self.options.audio_only else 'video'}"

    @property
    def display_name(self) -> str:
        return self.title or self.canonical_url

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["platform"] = self.platform.value
        data["kind"] = self.kind.value
        data["status"] = self.status.value
        data["options"] = self.options.to_dict()
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DownloadTask:
        names = {f.name for f in fields(cls)}
        d = {k: v for k, v in data.items() if k in names}
        d["platform"] = Platform(d["platform"])
        d["kind"] = ContentKind(d["kind"])
        d["status"] = TaskStatus(d.get("status", "waiting"))
        d["options"] = DownloadOptions.from_dict(d.get("options"))
        return cls(**d)


@dataclass
class MediaInfo:
    """Informações exibidas antes do download (título, duração, qualidades...)."""
    url: str
    platform: Platform
    kind: ContentKind
    title: str | None = None
    duration: float | None = None
    uploader: str | None = None
    thumbnail: str | None = None
    heights: list[int] = field(default_factory=list)
    has_audio: bool = True
    is_collection: bool = False
    entries: list[dict[str, Any]] = field(default_factory=list)   # {"url", "title"}
    filesize_approx: int | None = None


@dataclass
class ProfileReport:
    run_id: int
    platform: Platform
    username: str
    profile_url: str
    status: str = "running"             # running | listed | finished | failed | partial
    message: str | None = None
    posts_identified: int = 0
    videos_found: int = 0
    queued: int = 0
    completed: int = 0
    pending: int = 0
    skipped: list[tuple[str, str]] = field(default_factory=list)   # (url, motivo)
    failed: list[tuple[str, str]] = field(default_factory=list)    # (url, motivo)

    def as_text(self) -> str:
        lines = [
            f"Relatório do perfil @{self.username} ({self.profile_url})",
            f"Situação: {self.status}" + (f" — {self.message}" if self.message else ""),
            f"Publicações identificadas: {self.posts_identified}",
            f"Vídeos encontrados: {self.videos_found}",
            f"Enviados para a fila: {self.queued}",
            f"Downloads concluídos: {self.completed}",
            f"Pendentes/em andamento: {self.pending}",
            f"Itens ignorados: {len(self.skipped)}",
        ]
        lines += [f"  - {u}: {r}" for u, r in self.skipped]
        lines.append(f"URLs que falharam: {len(self.failed)}")
        lines += [f"  - {u}: {r}" for u, r in self.failed]
        return "\n".join(lines)
