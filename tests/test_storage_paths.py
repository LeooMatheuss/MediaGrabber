"""Persistência (histórico, configurações) e organização/validação de caminhos."""
from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest
from yt_dlp import YoutubeDL

from mediagrabber.app.config import AppPaths, xdg_download_dir
from mediagrabber.core.errors import DiskFullError, FFmpegMissingError, FolderPermissionError
from mediagrabber.core.models import ContentKind, DownloadOptions, DownloadTask, Platform, TaskStatus
from mediagrabber.platforms.base import DownloadContext, build_format_options
from mediagrabber.platforms.registry import PlatformRegistry
from mediagrabber.storage.database import Database
from mediagrabber.storage.settings import Settings, SettingsStore
from mediagrabber.utils import paths
from mediagrabber.utils.ffmpeg import FFmpegStatus

FF = FFmpegStatus(True, "/usr/bin/ffmpeg", "8")
NO_FF = FFmpegStatus(False)


def task_for(url: str, options: DownloadOptions | None = None, subdir: str | None = None) -> DownloadTask:
    c = PlatformRegistry().classify(url)
    return DownloadTask(url=c.url, canonical_url=c.canonical_url, dedupe_key=c.dedupe_key, platform=c.platform,
                        kind=c.kind, options=options or DownloadOptions(), subdir=subdir)


# ------------------------------------------------------------------ histórico
def test_history_persists_after_reopen(tmp_path):
    path = tmp_path / "h.db"
    db = Database(path)
    t = task_for("https://youtu.be/aqz-KE-bpKQ")
    t.status, t.title, t.file_paths = TaskStatus.COMPLETED, "Big Buck Bunny", [str(tmp_path / "a.mp4")]
    db.add_history(t)
    t2 = task_for("https://www.instagram.com/reel/ABCDEFG/")
    t2.status, t2.error_code, t2.error_message = TaskStatus.ERROR, "unavailable", "O vídeo está indisponível."
    db.add_history(t2)
    db.close()

    db = Database(path)
    entries = db.list_history()
    assert [e.status for e in entries] == ["error", "completed"]
    assert entries[1].title == "Big Buck Bunny" and entries[1].file_paths == [str(tmp_path / "a.mp4")]
    assert entries[0].error_message == "O vídeo está indisponível."
    assert db.find_completed(t.queue_key).title == "Big Buck Bunny"
    assert db.find_completed(t2.queue_key) is None
    assert len(db.list_history("bunny")) == 1
    db.clear_history()
    assert db.list_history() == []
    db.close()
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


def test_profile_items_upsert(tmp_db):
    run = tmp_db.create_profile_run("instagram", "nasa", "https://www.instagram.com/nasa/")
    tmp_db.upsert_profile_item(run, "https://www.instagram.com/p/A1/", "A1", True, "queued", task_id="t1")
    tmp_db.upsert_profile_item(run, "https://www.instagram.com/p/A1/", "A1", True, "queued")  # mantém task_id
    tmp_db.update_profile_item_by_task("t1", "completed")
    items = tmp_db.profile_items(run)
    assert len(items) == 1 and items[0]["state"] == "completed" and items[0]["task_id"] == "t1"


# -------------------------------------------------------------- configurações
def test_settings_roundtrip_and_permissions(tmp_path):
    store = SettingsStore(tmp_path / "cfg" / "settings.json", tmp_path / "dl")
    s = store.get()
    assert s.download_dir == str(tmp_path / "dl")
    s.max_concurrent = 99
    s.default_options = DownloadOptions(quality="720", container="mkv")
    s.cookies_browser = "rm -rf /"
    store.save(s)
    assert stat.S_IMODE(os.stat(store.path).st_mode) == 0o600
    again = SettingsStore(store.path, tmp_path / "dl").get()
    assert again.max_concurrent == 8                     # limitado
    assert again.cookies_browser is None                 # valor inválido descartado
    assert again.default_options.quality == "720" and again.default_options.container == "mkv"


def test_corrupted_settings_fall_back_to_defaults(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text("{ isto não é json")
    assert SettingsStore(p, tmp_path / "dl").get().max_concurrent == Settings().max_concurrent


def test_settings_never_store_cookie_content(tmp_path):
    cookie = tmp_path / "cookies.txt"
    cookie.write_text("# Netscape HTTP Cookie File\n.instagram.com\tTRUE\t/\tTRUE\t0\tsessionid\tSEGREDO\n")
    store = SettingsStore(tmp_path / "settings.json", tmp_path / "dl")
    s = store.get()
    s.cookies_file = str(cookie)
    store.save(s)
    assert "SEGREDO" not in store.path.read_text()


def test_xdg_paths(tmp_path, monkeypatch):
    monkeypatch.delenv("MEDIAGRABBER_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.delenv("XDG_DOWNLOAD_DIR", raising=False)
    (tmp_path / "cfg").mkdir()
    (tmp_path / "cfg" / "user-dirs.dirs").write_text('XDG_DOWNLOAD_DIR="$HOME/Transferências"\n')
    assert xdg_download_dir() == tmp_path / "Transferências"
    p = AppPaths.default()
    assert p.config_dir == tmp_path / "cfg" / "mediagrabber"
    assert p.default_download_dir == tmp_path / "Transferências" / "MediaGrabber"


# -------------------------------------------------------------------- caminhos
@pytest.mark.parametrize("name, expected", [
    ("Vídeo: teste/1?", "Vídeo_ teste_1_"),
    ("../../etc/passwd", "_.._etc_passwd"),
    ("   ...   ", "sem_nome"),
    ("a\x00b\nc", "a_b_c"),
])
def test_safe_filename(name, expected):
    assert paths.safe_filename(name) == expected


def test_safe_filename_length_in_bytes():
    out = paths.safe_filename("ç" * 200, max_length=50)
    assert len(out.encode()) <= 50


def test_ensure_writable_dir_creates_with_special_chars(tmp_path):
    d = tmp_path / "Meus Vídeos & 100% $HOME (cópia)"
    assert paths.ensure_writable_dir(d).is_dir()


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignora permissões")
def test_ensure_writable_dir_permission_error(tmp_path):
    ro = tmp_path / "ro"
    ro.mkdir()
    ro.chmod(0o500)
    try:
        with pytest.raises(FolderPermissionError):
            paths.ensure_writable_dir(ro)
        with pytest.raises(FolderPermissionError):
            paths.ensure_writable_dir(ro / "sub")
    finally:
        ro.chmod(0o700)


def test_check_free_space(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "free_space", lambda p: 10 * 1024 * 1024)
    with pytest.raises(DiskFullError):
        paths.check_free_space(tmp_path)
    monkeypatch.setattr(paths, "free_space", lambda p: 10 * 1024 ** 3)
    paths.check_free_space(tmp_path, 1024 ** 3)
    with pytest.raises(DiskFullError):
        paths.check_free_space(tmp_path, 20 * 1024 ** 3)


# ------------------------------------------------------- organização de arquivos
def final_path(task: DownloadTask, base: Path, info: dict) -> Path:
    adapter = PlatformRegistry().get(task.platform)
    opts = adapter.ydl_options(task, DownloadContext(base_dir=base, ffmpeg=FF))
    with YoutubeDL({"outtmpl": opts["outtmpl"], "quiet": True}) as ydl:
        return Path(ydl.prepare_filename({"ext": "mp4", **info}))


def test_organization_by_platform(tmp_path):
    base = tmp_path / "Down loads ç%$"
    info = {"id": "abc", "title": "Meu vídeo / parte 1"}
    assert final_path(task_for("https://youtu.be/aqz-KE-bpKQ"), base, info).parent == base / "YouTube"
    assert final_path(task_for("https://www.tiktok.com/@user/video/7234567890123456789"), base, info).parent \
        == base / "TikTok"
    assert final_path(task_for("https://x.com/u/status/1234567890"), base, info).parent == base / "X"
    p = final_path(task_for("https://youtu.be/aqz-KE-bpKQ", DownloadOptions(audio_only=True)), base, info)
    assert p.parent == base / "Audio"
    assert "/" not in p.name and p.name.endswith("[abc].mp4")


def test_instagram_separated_by_profile(tmp_path):
    t = task_for("https://www.instagram.com/reel/ABCDEFG/")
    p = final_path(t, tmp_path, {"id": "ABCDEFG", "title": "Video by nasa", "channel": "nasa"})
    assert p.parent == tmp_path / "Instagram" / "nasa"
    p = final_path(t, tmp_path, {"id": "ABCDEFG", "title": "x"})
    assert p.parent == tmp_path / "Instagram" / "perfil_desconhecido"
    t2 = task_for("https://www.instagram.com/p/ABCDEFG/", subdir="../nasa")
    assert final_path(t2, tmp_path, {"id": "A", "title": "x", "channel": "outro"}).parent == \
        tmp_path / "Instagram" / "_nasa"


def test_malicious_title_cannot_escape_folder(tmp_path):
    p = final_path(task_for("https://youtu.be/aqz-KE-bpKQ"), tmp_path, {"id": "x", "title": "../../../etc/passwd"})
    assert paths.is_within(tmp_path / "YouTube", p)


# --------------------------------------------------------------------- formatos
def test_format_options_video_with_ffmpeg():
    o = build_format_options(DownloadOptions(quality="720", container="mp4"), FF)
    assert "[height<=720]" in o["format"] and o["merge_output_format"] == "mp4"
    assert any(pp["key"] == "FFmpegMetadata" for pp in o["postprocessors"])


def test_format_options_without_ffmpeg_uses_single_file():
    o = build_format_options(DownloadOptions(quality="1080"), NO_FF)
    assert "+" not in o["format"] and "merge_output_format" not in o and o["postprocessors"] == []


def test_audio_requires_ffmpeg():
    with pytest.raises(FFmpegMissingError):
        build_format_options(DownloadOptions(audio_only=True), NO_FF)
    o = build_format_options(DownloadOptions(audio_only=True, audio_format="m4a"), FF)
    assert o["postprocessors"][0] == {"key": "FFmpegExtractAudio", "preferredcodec": "m4a", "preferredquality": "0"}


def test_invalid_options_are_sanitized():
    o = DownloadOptions(quality="9999; rm", container="exe", audio_format="wav")
    assert (o.quality, o.container, o.audio_format) == ("best", "mp4", "mp3")


def test_youtube_single_video_ignores_playlist(tmp_path):
    t = task_for("https://www.youtube.com/watch?v=aqz-KE-bpKQ&list=PLabcdefghij")
    opts = PlatformRegistry().get(Platform.YOUTUBE).ydl_options(t, DownloadContext(base_dir=tmp_path, ffmpeg=FF))
    assert opts["noplaylist"] is True
    assert t.kind == ContentKind.VIDEO
