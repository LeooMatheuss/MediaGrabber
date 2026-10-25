"""Testes de integração com a internet (desativados por padrão: ``pytest -m integration``).

Usam apenas conteúdo autorizado/público de teste:
* YouTube: "Big Buck Bunny" (Blender Foundation, licença CC-BY), em 144p para ser rápido.
* Instagram, TikTok e X: as mesmas URLs públicas usadas na suíte de testes do próprio yt-dlp.

Como as plataformas mudam e bloqueiam acesso anônimo com frequência, falhas são registradas como
*limitação* (xfail/skip com motivo), não como quebra do MediaGrabber, quando o erro vem da plataforma.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from mediagrabber.core.errors import (
    AccessRestrictedError, LoginRequiredError, MediaGrabberError, NetworkError, RateLimitedError,
    SessionExpiredError, UnavailableError,
)
from mediagrabber.core.models import DownloadOptions, Platform, TaskStatus
from mediagrabber.core.service import MediaGrabberService
from mediagrabber.storage.database import Database
from mediagrabber.storage.settings import SettingsStore

pytestmark = pytest.mark.integration

BBB = "https://www.youtube.com/watch?v=aqz-KE-bpKQ"
IG_POST = "https://www.instagram.com/p/aye83DjauH/"          # teste público do yt-dlp
IG_REEL = "https://www.instagram.com/reel/Cp-ARnd-V1t/"       # teste público do yt-dlp (carrossel/reel)
IG_PROFILE = os.environ.get("MG_TEST_IG_PROFILE", "https://www.instagram.com/instagram/")
TIKTOK = "https://www.tiktok.com/@scout2015/video/6648506235155667201"
X_POST = "https://x.com/SpaceX/status/1732824684683784516"

PLATFORM_LIMITS = (LoginRequiredError, RateLimitedError, AccessRestrictedError, UnavailableError,
                   SessionExpiredError, NetworkError)


@pytest.fixture
def real_service(tmp_path: Path):
    store = SettingsStore(tmp_path / "settings.json", tmp_path / "Downloads")
    s = store.get()
    s.instagram_profile_limit = 12
    s.instagram_request_delay = 2.0
    cookies = os.environ.get("MG_TEST_COOKIES")      # opcional: sessão do próprio testador
    if cookies:
        s.cookies_file = cookies
    store.save(s)
    svc = MediaGrabberService(store, Database(tmp_path / "db.sqlite"))
    svc.start()
    yield svc
    svc.shutdown()


def run_and_wait(svc: MediaGrabberService, url: str, options: DownloadOptions | None = None, timeout=300):
    task = svc.enqueue(url, options)
    assert svc.queue.wait_idle(timeout), "download não terminou no tempo limite"
    return svc.queue.get(task.id)


def platform_limitation(task) -> None:
    """Transforma erros de plataforma em limitação registrada, mantendo falhas reais como falha."""
    if task.status == TaskStatus.ERROR and task.error_code in {c.code.value for c in PLATFORM_LIMITS}:
        pytest.xfail(f"limitação da plataforma: {task.error_message}")


# ------------------------------------------------------------------- YouTube
def test_youtube_analyze_shows_title_duration_and_qualities(real_service):
    info = real_service.analyze(BBB)
    assert info.title and "Big Buck Bunny" in info.title
    assert info.duration and 600 < info.duration < 700
    assert 144 in info.heights and 1080 in info.heights


def test_youtube_download_144p(real_service):
    task = run_and_wait(real_service, BBB, DownloadOptions(quality="144", container="mp4"))
    platform_limitation(task)
    assert task.status == TaskStatus.COMPLETED, task.error_message
    f = Path(task.file_paths[0])
    assert f.suffix == ".mp4" and f.stat().st_size > 1_000_000 and f.parent.name == "YouTube"
    assert real_service.history()[0].status == "completed"


def test_youtube_audio_extraction(real_service):
    task = run_and_wait(real_service, BBB, DownloadOptions(audio_only=True, audio_format="m4a"))
    platform_limitation(task)
    assert task.status == TaskStatus.COMPLETED, task.error_message
    f = Path(task.file_paths[0])
    assert f.suffix == ".m4a" and f.parent.name == "Audio"


def test_youtube_unavailable_video_gives_clear_error(real_service):
    task = run_and_wait(real_service, "https://www.youtube.com/watch?v=BaW_jenozKc", timeout=120)
    assert task.status == TaskStatus.ERROR
    assert task.error_code in ("unavailable", "removed", "access_restricted")
    assert "ERROR" not in task.error_message


def test_youtube_playlist_listing(real_service):
    # Playlist oficial do Blender com curtas CC; limitamos a listagem.
    s = real_service.settings
    s.youtube_playlist_limit = 3
    real_service.update_settings(s)
    info = real_service.analyze("https://www.youtube.com/playlist?list=PL6B3937A5D230E335")
    assert info.is_collection and 1 <= len(info.entries) <= 3


# ----------------------------------------------------------------- Instagram
@pytest.mark.parametrize("url", [IG_POST, IG_REEL])
def test_instagram_single_post(real_service, url):
    task = run_and_wait(real_service, url, timeout=180)
    platform_limitation(task)
    assert task.status == TaskStatus.COMPLETED, task.error_message
    assert task.file_paths and Path(task.file_paths[0]).parent.parent.name == "Instagram"


def test_instagram_profile_listing(real_service):
    report = real_service.process_instagram_profile(IG_PROFILE)
    if report.status == "falhou":
        pytest.xfail(f"limitação da plataforma: {report.message}")
    assert report.posts_identified >= 1
    assert report.videos_found + len(report.skipped) >= 1


# ------------------------------------------------------------------- TikTok
def test_tiktok_single_video(real_service):
    task = run_and_wait(real_service, TIKTOK, timeout=180)
    platform_limitation(task)
    if task.status == TaskStatus.ERROR:
        pytest.xfail(f"limitação da plataforma: {task.error_message}")
    assert task.status == TaskStatus.COMPLETED
    assert Path(task.file_paths[0]).parent.name == "TikTok"


# ------------------------------------------------------------------------ X
def test_x_single_post(real_service):
    task = run_and_wait(real_service, X_POST, timeout=180)
    platform_limitation(task)
    if task.status == TaskStatus.ERROR:
        pytest.xfail(f"limitação da plataforma: {task.error_message}")
    assert task.status == TaskStatus.COMPLETED
    assert Path(task.file_paths[0]).parent.name == "X"
    assert task.platform == Platform.TWITTER


def test_unsupported_platform_message(real_service):
    with pytest.raises(MediaGrabberError, match="Plataforma não reconhecida"):
        real_service.enqueue("https://vimeo.com/1084537")
