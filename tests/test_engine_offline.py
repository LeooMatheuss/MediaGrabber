"""Motor yt-dlp real contra um servidor HTTP local (sem internet).

Valida download real, progresso, cancelamento (remove .part), pausa/retomada (mantém .part e
continua via Range), FFmpeg/metadados e o fetch_json usado na listagem de perfis (com cookies).
"""
from __future__ import annotations

import logging
import re
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from mediagrabber.core.errors import CancelledError, HttpStatusError, UnsupportedContentError
from mediagrabber.core.models import DownloadOptions
from mediagrabber.download.engine import SessionConfig, YtDlpEngine
from mediagrabber.download.queue import CancelToken
from mediagrabber.platforms.base import build_format_options
from mediagrabber.utils.ffmpeg import detect_ffmpeg

FFMPEG = detect_ffmpeg()
pytestmark = pytest.mark.skipif(not FFMPEG.available, reason="FFmpeg necessário para gerar o vídeo de teste")


@pytest.fixture(scope="module")
def sample_video(tmp_path_factory) -> bytes:
    out = tmp_path_factory.mktemp("media") / "sample.mp4"
    subprocess.run([FFMPEG.path, "-v", "error", "-f", "lavfi", "-i", "testsrc=duration=3:size=320x240:rate=25",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-c:v", "libx264", "-preset",
                    "ultrafast", "-c:a", "aac", "-shortest", str(out)], check=True, timeout=60)
    return out.read_bytes()


class Server:
    def __init__(self, video: bytes):
        self.video = video
        self.throttle = 0.0          # segundos por bloco de 16 KB
        self.requests: list[dict] = []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                server.requests.append({"path": self.path, "headers": dict(self.headers)})
                if self.path.startswith("/api/ok"):
                    return self._send(200, b'{"data": {"ok": true}}', "application/json")
                if self.path.startswith("/api/login"):
                    return self._send(401, b'{"message":"login_required","require_login":true}', "application/json")
                if not self.path.startswith("/video.mp4"):
                    return self._send(404, b"not found", "text/plain")
                start = 0
                rng = self.headers.get("Range")
                if rng and (m := re.match(r"bytes=(\d+)-", rng)):
                    start = int(m.group(1))
                body = server.video[start:]
                self.send_response(206 if start else 200)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(len(body)))
                if start:
                    self.send_header("Content-Range", f"bytes {start}-{len(server.video) - 1}/{len(server.video)}")
                self.end_headers()
                try:
                    for i in range(0, len(body), 16384):
                        self.wfile.write(body[i:i + 16384])
                        if server.throttle:
                            time.sleep(server.throttle)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def _send(self, code, body, ctype):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()


@pytest.fixture
def server(sample_video):
    s = Server(sample_video)
    yield s
    s.close()


def opts_for(folder: Path, **kw) -> dict:
    o = build_format_options(DownloadOptions(**kw), FFMPEG)
    o["outtmpl"] = {"default": str(folder).replace("%", "%%") + "/%(title)s [%(id)s].%(ext)s"}
    return o


def test_real_download_with_progress_and_metadata(server, tmp_path):
    engine = YtDlpEngine(ffmpeg_location=FFMPEG.path)
    events, infos = [], []
    folder = tmp_path / "pasta com espaço & ç"
    result = engine.download(f"{server.url}/video.mp4", opts_for(folder), progress=events.append,
                             on_info=infos.append)
    assert len(result.files) == 1
    f = Path(result.files[0])
    assert f.exists() and f.parent == folder
    # o conteúdo pode crescer (metadados) ou ser re-empacotado; compara a trilha de vídeo
    assert Path(f).stat().st_size > len(server.video) * 0.9
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0",
                          str(f)], capture_output=True, text=True, check=True).stdout.split()
    assert {"video", "audio"} <= set(out)
    assert infos and infos[0]["id"] == "video"
    dl = [e for e in events if e["type"] == "download" and e["status"] == "downloading"]
    assert dl and dl[-1]["downloaded_bytes"] > 0
    assert any(e["type"] == "postprocess" for e in events)


def test_already_downloaded_is_not_overwritten(server, tmp_path):
    engine = YtDlpEngine(ffmpeg_location=FFMPEG.path)
    first = engine.download(f"{server.url}/video.mp4", opts_for(tmp_path))
    mtime = Path(first.files[0]).stat().st_mtime_ns
    second = engine.download(f"{server.url}/video.mp4", opts_for(tmp_path))
    assert second.already_existed and second.files == first.files
    assert Path(first.files[0]).stat().st_mtime_ns == mtime


def test_audio_extraction(server, tmp_path):
    engine = YtDlpEngine(ffmpeg_location=FFMPEG.path)
    result = engine.download(f"{server.url}/video.mp4", opts_for(tmp_path, audio_only=True, audio_format="mp3"))
    assert result.files and result.files[0].endswith(".mp3") and Path(result.files[0]).stat().st_size > 1000


def test_cancel_removes_partial_file(server, tmp_path):
    server.throttle = 0.05
    engine = YtDlpEngine(ffmpeg_location=FFMPEG.path)
    token = CancelToken()
    seen = threading.Event()

    def progress(d):
        if d.get("downloaded_bytes"):
            seen.set()
            token.set()

    with pytest.raises(CancelledError):
        engine.download(f"{server.url}/video.mp4", opts_for(tmp_path), progress=progress, cancel=token)
    assert seen.is_set()
    assert not [p for p in tmp_path.rglob("*") if p.is_file()]


def test_pause_keeps_partial_and_resume_continues(server, tmp_path):
    assert len(server.video) > 65536, "o vídeo de teste precisa ser grande o bastante para pausar no meio"
    server.throttle = 0.005
    engine = YtDlpEngine(ffmpeg_location=FFMPEG.path)
    token = CancelToken()
    token.keep_partial = True
    # blocos fixos de 1 KB tornam o ponto de pausa determinístico (sem resize do buffer)
    opts = {**opts_for(tmp_path), "noresizebuffer": True}

    def progress(d):
        if (d.get("downloaded_bytes") or 0) >= 16384:
            token.set()

    with pytest.raises(CancelledError):
        engine.download(f"{server.url}/video.mp4", opts, progress=progress, cancel=token)
    parts = list(tmp_path.rglob("*.part"))
    assert parts and 16384 <= parts[0].stat().st_size < len(server.video)
    partial_size = parts[0].stat().st_size

    server.throttle = 0
    requests_before = len(server.requests)
    result = engine.download(f"{server.url}/video.mp4", opts)
    assert Path(result.files[0]).stat().st_size > 0.9 * len(server.video)
    assert any(r["headers"].get("Range") == f"bytes={partial_size}-"
               for r in server.requests[requests_before:]), "o download deveria continuar de onde parou"


def test_unsupported_and_missing_urls(server, tmp_path):
    engine = YtDlpEngine(ffmpeg_location=FFMPEG.path)
    with pytest.raises(Exception) as info:
        engine.download(f"{server.url}/nada", opts_for(tmp_path))
    assert getattr(info.value, "user_message", None)
    with pytest.raises(UnsupportedContentError):
        engine.extract_info("https://example.invalid/", extra={"allowed_extractors": ["youtube"]})


def test_fetch_json_uses_cookies_without_logging_them(server, tmp_path, caplog):
    cookie = tmp_path / "cookies.txt"
    cookie.write_text("# Netscape HTTP Cookie File\n127.0.0.1\tFALSE\t/\tFALSE\t0\tsessionid\tSEGREDO123\n")
    engine = YtDlpEngine(lambda: SessionConfig(cookies_file=str(cookie)))
    with caplog.at_level(logging.DEBUG):
        assert engine.fetch_json(f"{server.url}/api/ok", {"X-Test": "1"}) == {"data": {"ok": True}}
    assert "sessionid=SEGREDO123" in server.requests[-1]["headers"].get("Cookie", "")
    assert server.requests[-1]["headers"]["X-Test"] == "1"
    assert "SEGREDO123" not in caplog.text
    with pytest.raises(HttpStatusError) as info:
        engine.fetch_json(f"{server.url}/api/login", {})
    assert info.value.status == 401 and "require_login" in info.value.body


def test_missing_cookie_file_gives_clear_error(tmp_path):
    from mediagrabber.core.errors import CookiesError
    engine = YtDlpEngine(lambda: SessionConfig(cookies_file=str(tmp_path / "nao_existe.txt")))
    with pytest.raises(CookiesError):
        engine.extract_info("http://127.0.0.1:9/x")


@pytest.mark.skipif(shutil.which("ffprobe") is None, reason="ffprobe ausente")
def test_merged_file_is_valid_media(server, tmp_path):
    engine = YtDlpEngine(ffmpeg_location=FFMPEG.path)
    result = engine.download(f"{server.url}/video.mp4", opts_for(tmp_path, container="mkv"))
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0",
                          result.files[0]], capture_output=True, text=True, check=True).stdout.split()
    assert result.files[0].endswith(".mkv") and {"video", "audio"} <= set(out)
