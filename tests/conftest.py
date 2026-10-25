"""Fixtures compartilhadas: banco temporário, configurações e motor de download simulado."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import threading
import time
from pathlib import Path
from typing import Any, Callable

import pytest

from mediagrabber.core.errors import CancelledError, MediaGrabberError
from mediagrabber.core.service import MediaGrabberService
from mediagrabber.download.engine import DownloadResult
from mediagrabber.storage.database import Database
from mediagrabber.storage.settings import SettingsStore
from mediagrabber.utils.ffmpeg import FFmpegStatus


class FakeEngine:
    """Simula o yt-dlp: gera arquivos, emite progresso e respeita cancelamento."""

    def __init__(self) -> None:
        self.downloads: list[tuple[str, dict[str, Any]]] = []
        self.errors: dict[str, list[BaseException]] = {}     # url -> erros a lançar em sequência
        self.info: dict[str, dict[str, Any]] = {}
        self.json_responses: list[Any] = []                  # respostas/exceções para fetch_json
        self.fetched: list[str] = []
        self.step_delay = 0.0
        self.steps = 5
        self.skipped: dict[str, list[str]] = {}
        self.lock = threading.Lock()

    def extract_info(self, url: str, *, flat: bool = False, extra: dict[str, Any] | None = None) -> dict[str, Any]:
        if url in self.errors and self.errors[url]:
            raise self.errors[url].pop(0)
        return self.info.get(url, {"id": "x", "title": f"Título {url}", "duration": 10,
                                   "formats": [{"height": 720, "vcodec": "h264", "acodec": "aac"}]})

    def download(self, url: str, options: dict[str, Any], *, progress=None, cancel=None, on_info=None) -> DownloadResult:
        with self.lock:
            self.downloads.append((url, options))
        if url in self.errors and self.errors[url]:
            raise self.errors[url].pop(0)
        info = self.info.get(url, {"id": url.rstrip("/").rsplit("/", 1)[-1][:20], "title": f"Vídeo {url[-12:]}"})
        if on_info:
            on_info(info)
        total = 1000
        for i in range(1, self.steps + 1):
            if cancel is not None and cancel.is_set():
                raise CancelledError()
            if progress:
                progress({"type": "download", "status": "downloading", "downloaded_bytes": total * i // self.steps,
                          "total_bytes": total, "speed": 100.0, "eta": self.steps - i})
            time.sleep(self.step_delay)
        if cancel is not None and cancel.is_set():
            raise CancelledError()
        if self.skipped.get(url):
            return DownloadResult(info=info, files=[], skipped=self.skipped[url])
        template = options["outtmpl"]["default"]
        folder = Path(template.rsplit("/", 1)[0].replace("%%", "%").replace(
            "%(channel,uploader_id|perfil_desconhecido)s", info.get("channel", "perfil_desconhecido")))
        folder.mkdir(parents=True, exist_ok=True)
        f = folder / f"{info['id']}.mp4"
        f.write_bytes(b"\0" * 16)
        return DownloadResult(info=info, files=[str(f)])

    def fetch_json(self, url: str, headers: dict[str, str]) -> dict[str, Any]:
        self.fetched.append(url)
        resp = self.json_responses.pop(0)
        if isinstance(resp, BaseException):
            raise resp
        return resp


def wait_for(cond: Callable[[], bool], timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cond():
            return True
        time.sleep(0.01)
    return cond()


@pytest.fixture
def tmp_db(tmp_path: Path) -> Database:
    db = Database(tmp_path / "data" / "test.db")
    yield db
    db.close()


@pytest.fixture
def settings_store(tmp_path: Path) -> SettingsStore:
    store = SettingsStore(tmp_path / "config" / "settings.json", tmp_path / "Downloads" / "MediaGrabber")
    s = store.get()
    s.retry_delay_seconds = 1
    s.instagram_request_delay = 0.5
    store.save(s)
    return store


@pytest.fixture
def fake_engine() -> FakeEngine:
    return FakeEngine()


@pytest.fixture
def service(settings_store, tmp_db, fake_engine):
    svc = MediaGrabberService(settings_store, tmp_db, engine=fake_engine,
                              ffmpeg=FFmpegStatus(True, "/usr/bin/ffmpeg", "test"))
    svc.queue.retry_delay = 0.05
    yield svc
    svc.shutdown()


@pytest.fixture
def no_sleep(monkeypatch):
    import mediagrabber.platforms.instagram as ig
    monkeypatch.setattr(ig.time, "sleep", lambda s: None)


__all__ = ["FakeEngine", "wait_for", "MediaGrabberError"]
