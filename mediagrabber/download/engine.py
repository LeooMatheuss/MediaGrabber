"""Motor de download baseado no yt-dlp (usado como biblioteca, sem shell)."""
from __future__ import annotations

import json
import logging
import shutil
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Protocol

from mediagrabber.core.errors import CancelledError, HttpStatusError, classify_exception
from mediagrabber.utils.redact import redact

log = logging.getLogger(__name__)
ytdlp_log = logging.getLogger("mediagrabber.yt_dlp")

ProgressCallback = Callable[[dict[str, Any]], None]
InfoCallback = Callable[[dict[str, Any]], None]


@dataclass
class DownloadResult:
    info: dict[str, Any]
    files: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)   # itens ignorados (ex.: imagens de carrossel)
    already_existed: bool = False


@dataclass(frozen=True)
class SessionConfig:
    """Sessão autorizada fornecida pelo usuário (opcional)."""
    cookies_file: str | None = None
    cookies_browser: str | None = None


class DownloadEngine(Protocol):
    def extract_info(self, url: str, *, flat: bool = False, extra: dict[str, Any] | None = None) -> dict[str, Any]: ...

    def download(self, url: str, options: dict[str, Any], *, progress: ProgressCallback | None = None,
                 cancel: threading.Event | None = None, on_info: InfoCallback | None = None) -> DownloadResult: ...

    def fetch_json(self, url: str, headers: dict[str, str]) -> dict[str, Any]: ...


class _YtDlpLogger:
    """Redireciona mensagens do yt-dlp para o logging (com remoção de credenciais)."""

    def __init__(self) -> None:
        self.warnings: list[str] = []
        self.already_downloaded = False

    def debug(self, msg: str) -> None:
        if "has already been downloaded" in msg:
            self.already_downloaded = True
        if msg.startswith("[debug] "):
            ytdlp_log.debug(redact(msg))
        else:
            ytdlp_log.info(redact(msg))

    def info(self, msg: str) -> None:
        ytdlp_log.info(redact(msg))

    def warning(self, msg: str) -> None:
        self.warnings.append(msg)
        ytdlp_log.warning(redact(msg))

    def error(self, msg: str) -> None:
        ytdlp_log.error(redact(msg))


def detect_js_runtimes() -> dict[str, dict[str, Any]]:
    """O YouTube exige um runtime JavaScript; usa deno/node/bun se instalados."""
    return {name: {"path": path} for name in ("deno", "node", "bun") if (path := shutil.which(name))}


class YtDlpEngine:
    def __init__(self, session_provider: Callable[[], SessionConfig] | None = None,
                 ffmpeg_location: str | None = None):
        self._session_provider = session_provider or SessionConfig
        self._ffmpeg_location = ffmpeg_location
        self._js_runtimes = detect_js_runtimes()

    def _base_params(self, logger: _YtDlpLogger) -> dict[str, Any]:
        params: dict[str, Any] = {
            "logger": logger,
            "quiet": True,
            "no_warnings": False,
            "noprogress": True,
            "socket_timeout": 30,
            "retries": 5,
            "fragment_retries": 5,
            "extractor_retries": 2,
            "continuedl": True,
            "trim_file_name": 200,
            "windowsfilenames": False,
            "consoletitle": False,
            "color": {"stderr": "no_color", "stdout": "no_color"},
        }
        if self._js_runtimes:
            params["js_runtimes"] = self._js_runtimes
        if self._ffmpeg_location:
            params["ffmpeg_location"] = self._ffmpeg_location
        session = self._session_provider()
        if session.cookies_file:
            if not Path(session.cookies_file).is_file():
                from mediagrabber.core.errors import CookiesError
                raise CookiesError(f"Arquivo de cookies não encontrado: {session.cookies_file}")
            params["cookiefile"] = session.cookies_file
        elif session.cookies_browser:
            params["cookiesfrombrowser"] = (session.cookies_browser, None, None, None)
        return params

    def _ydl(self, extra: dict[str, Any], logger: _YtDlpLogger):
        from yt_dlp import YoutubeDL
        return YoutubeDL({**self._base_params(logger), **extra})

    def extract_info(self, url: str, *, flat: bool = False, extra: dict[str, Any] | None = None) -> dict[str, Any]:
        logger = _YtDlpLogger()
        opts = {"skip_download": True, **(extra or {})}
        if flat:
            opts["extract_flat"] = "in_playlist"
        try:
            with self._ydl(opts, logger) as ydl:
                info = ydl.extract_info(url, download=False)
                return ydl.sanitize_info(info) if info else {}
        except Exception as exc:  # noqa: BLE001 - convertido em erro amigável
            raise classify_exception(exc) from exc

    def download(self, url: str, options: dict[str, Any], *, progress: ProgressCallback | None = None,
                 cancel: threading.Event | None = None, on_info: InfoCallback | None = None) -> DownloadResult:
        from yt_dlp.utils import DownloadCancelled

        logger = _YtDlpLogger()
        result = DownloadResult(info={})
        temp_files: set[str] = set()

        class _Cancel(DownloadCancelled):
            msg = "Download cancelado pelo usuário"

        def check_cancel() -> None:
            if cancel is not None and cancel.is_set():
                raise _Cancel()

        def progress_hook(d: dict[str, Any]) -> None:
            if d.get("tmpfilename"):
                temp_files.add(d["tmpfilename"])
            check_cancel()
            if progress:
                progress({"type": "download", **{k: d.get(k) for k in (
                    "status", "downloaded_bytes", "total_bytes", "total_bytes_estimate", "speed", "eta",
                    "filename", "fragment_index", "fragment_count")},
                    "playlist_index": (d.get("info_dict") or {}).get("playlist_index"),
                    "n_entries": (d.get("info_dict") or {}).get("n_entries")})

        def pp_hook(d: dict[str, Any]) -> None:
            check_cancel()
            if progress:
                progress({"type": "postprocess", "status": d.get("status"), "postprocessor": d.get("postprocessor")})

        def post_hook(filename: str) -> None:
            if filename not in result.files:
                result.files.append(filename)

        user_filter = options.pop("match_filter", None)

        def match_filter(info: dict[str, Any], *, incomplete: bool = False) -> str | None:
            reason = user_filter(info, incomplete=incomplete) if user_filter else None
            if reason:
                result.skipped.append(f"{info.get('id') or info.get('url')}: {reason}")
            return reason

        params = {**options, "progress_hooks": [progress_hook], "postprocessor_hooks": [pp_hook],
                  "post_hooks": [post_hook], "match_filter": match_filter}
        processed: dict[str, Any] | None = None
        # Em pausa os arquivos .part são mantidos para continuar o download depois.
        keep_partial = bool(getattr(cancel, "keep_partial", False))
        try:
            with self._ydl(params, logger) as ydl:
                check_cancel()
                ie_result = ydl.extract_info(url, download=False, process=False)
                if not ie_result:
                    raise classify_exception(RuntimeError("no video formats found"))
                result.info = {k: v for k, v in ie_result.items() if k != "entries"}
                if on_info:
                    on_info(ie_result)
                check_cancel()
                processed = ydl.process_ie_result(ie_result, download=True)
                if processed:
                    result.info = ydl.sanitize_info({k: v for k, v in processed.items() if k != "entries"})
                result.already_existed = logger.already_downloaded
        except DownloadCancelled as exc:
            if not keep_partial:
                self._cleanup(temp_files)
            raise CancelledError() from exc
        except Exception as exc:  # noqa: BLE001
            # yt-dlp pode mascarar o cancelamento disparado dentro do hook de progresso como um
            # DownloadError ("Did not get any data blocks") no finally do downloader HTTP.
            if cancel is not None and cancel.is_set():
                if not keep_partial:
                    self._cleanup(temp_files)
                raise CancelledError() from exc
            raise classify_exception(exc) from exc
        result.files = [f for f in result.files if Path(f).exists()]
        if not result.files and not result.skipped:
            # yt-dlp não chama post_hooks quando o arquivo já existia; tenta localizar pelo info.
            for req in (processed or {}).get("requested_downloads") or []:
                if req.get("filepath") and Path(req["filepath"]).exists():
                    result.files.append(req["filepath"])
        return result

    @staticmethod
    def _cleanup(temp_files: set[str]) -> None:
        for name in temp_files:
            for path in (Path(name), Path(name + ".ytdl")):
                try:
                    if path.exists() and (path.suffix in (".part", ".ytdl") or ".part" in path.name):
                        path.unlink()
                except OSError:
                    log.debug("Não foi possível remover arquivo temporário %s", path)

    def fetch_json(self, url: str, headers: dict[str, str]) -> dict[str, Any]:
        """GET autenticado com os mesmos cookies/rede do yt-dlp (usado na listagem de perfis)."""
        from yt_dlp.networking import Request
        from yt_dlp.networking.exceptions import HTTPError

        logger = _YtDlpLogger()
        try:
            with self._ydl({}, logger) as ydl:
                ydl.cookiejar  # carrega cookies configurados
                try:
                    with ydl.urlopen(Request(url, headers=headers)) as resp:
                        body = resp.read().decode("utf-8", "replace")
                except HTTPError as exc:
                    text = ""
                    try:
                        text = exc.response.read().decode("utf-8", "replace")
                    except Exception:  # noqa: BLE001
                        pass
                    raise HttpStatusError(exc.status, text, url) from exc
        except HttpStatusError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise classify_exception(exc) from exc
        try:
            return json.loads(body)
        except ValueError as exc:
            if "login" in body[:5000].lower():
                raise HttpStatusError(401, "require_login (HTML de login)", url) from exc
            raise HttpStatusError(200, "resposta não-JSON", url) from exc
