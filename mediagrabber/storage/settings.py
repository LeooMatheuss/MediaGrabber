"""Configurações do usuário em JSON (permissão 0600)."""
from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from mediagrabber.core.models import DownloadOptions

log = logging.getLogger(__name__)

SUPPORTED_BROWSERS = ("firefox", "chrome", "chromium", "brave", "edge", "opera", "vivaldi")


@dataclass
class Settings:
    download_dir: str = ""
    max_concurrent: int = 2
    max_attempts: int = 3
    retry_delay_seconds: int = 10
    default_options: DownloadOptions = field(default_factory=DownloadOptions)
    embed_metadata: bool = True
    overwrite_existing: bool = False
    skip_already_downloaded: bool = True
    # Sessão autorizada (opcional): caminho de um cookies.txt exportado pelo próprio usuário,
    # ou leitura dos cookies de um navegador local. Nunca guardamos senhas nem o conteúdo dos cookies.
    cookies_file: str | None = None
    cookies_browser: str | None = None
    instagram_profile_limit: int = 50
    instagram_request_delay: float = 2.0
    youtube_playlist_limit: int = 200

    def validate(self) -> Settings:
        self.max_concurrent = min(max(int(self.max_concurrent), 1), 8)
        self.max_attempts = min(max(int(self.max_attempts), 1), 10)
        self.retry_delay_seconds = min(max(int(self.retry_delay_seconds), 1), 600)
        self.instagram_profile_limit = min(max(int(self.instagram_profile_limit), 1), 1000)
        self.instagram_request_delay = min(max(float(self.instagram_request_delay), 0.5), 30.0)
        self.youtube_playlist_limit = min(max(int(self.youtube_playlist_limit), 1), 5000)
        if self.cookies_browser not in SUPPORTED_BROWSERS:
            self.cookies_browser = None
        if self.cookies_file:
            self.cookies_file = str(Path(self.cookies_file).expanduser())
        return self

    def to_dict(self) -> dict:
        d = asdict(self)
        d["default_options"] = self.default_options.to_dict()
        return d

    @classmethod
    def from_dict(cls, data: dict) -> Settings:
        names = {f.name for f in fields(cls)}
        d = {k: v for k, v in data.items() if k in names}
        d["default_options"] = DownloadOptions.from_dict(d.get("default_options"))
        return cls(**d).validate()


class SettingsStore:
    def __init__(self, path: Path, default_download_dir: Path):
        self.path = path
        self.default_download_dir = default_download_dir
        self._lock = threading.Lock()
        self._settings = self._load()

    def _load(self) -> Settings:
        settings = Settings()
        if self.path.exists():
            try:
                settings = Settings.from_dict(json.loads(self.path.read_text(encoding="utf-8")))
            except (OSError, ValueError, TypeError) as exc:
                log.warning("Configurações inválidas em %s; usando padrões (%s)", self.path, exc)
        if not settings.download_dir:
            settings.download_dir = str(self.default_download_dir)
        return settings.validate()

    def get(self) -> Settings:
        with self._lock:
            return Settings.from_dict(self._settings.to_dict())

    def save(self, settings: Settings) -> None:
        settings.validate()
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".settings-")
            try:
                os.fchmod(fd, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(settings.to_dict(), fh, indent=2, ensure_ascii=False)
                os.replace(tmp, self.path)
            except BaseException:
                Path(tmp).unlink(missing_ok=True)
                raise
            self._settings = Settings.from_dict(settings.to_dict())
