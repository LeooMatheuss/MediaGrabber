"""Fachada do núcleo: a interface gráfica chama apenas esta classe.

Todas as operações que acessam a rede (analisar, enfileirar coleções, processar perfis) são
síncronas e devem ser chamadas fora da thread da interface.
"""
from __future__ import annotations

import json
import logging
import os
import stat
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from mediagrabber.core.errors import (
    DuplicateError, ExtractionError, InvalidURLError, MediaGrabberError, NoVideoError,
    UnsupportedContentError, classify_exception,
)
from mediagrabber.core.models import (
    ClassifiedURL, ContentKind, DownloadOptions, DownloadTask, MediaInfo, Platform, ProfileReport, TaskStatus,
)
from mediagrabber.download.engine import DownloadEngine, SessionConfig, YtDlpEngine
from mediagrabber.download.queue import CancelToken, DownloadQueue
from mediagrabber.platforms.base import DownloadContext
from mediagrabber.platforms.instagram import InstagramAdapter
from mediagrabber.platforms.registry import PlatformRegistry
from mediagrabber.storage.database import Database, HistoryEntry
from mediagrabber.storage.settings import Settings, SettingsStore
from mediagrabber.utils.ffmpeg import FFmpegStatus, detect_ffmpeg
from mediagrabber.utils.paths import check_free_space, ensure_writable_dir, safe_filename
from mediagrabber.utils.urls import split_urls

log = logging.getLogger(__name__)

_PP_LABELS = {"Merger": "mesclando áudio e vídeo", "FFmpegExtractAudio": "extraindo áudio",
              "FFmpegMetadata": "gravando metadados", "FFmpegVideoRemuxer": "convertendo formato",
              "MoveFiles": "finalizando"}
PROFILE_STATUS_LABELS = {"running": "listando publicações", "listed": "em andamento", "partial": "parcial",
                         "failed": "falhou", "finished": "concluído"}


@dataclass
class BatchResult:
    added: list[DownloadTask] = field(default_factory=list)
    errors: list[tuple[str, str]] = field(default_factory=list)      # (url, mensagem)
    collections: list[str] = field(default_factory=list)             # mensagens de coleções expandidas


@dataclass
class CollectionResult:
    title: str
    added: list[DownloadTask] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)
    message: str | None = None


class MediaGrabberService:
    def __init__(self, settings_store: SettingsStore, db: Database, *, registry: PlatformRegistry | None = None,
                 engine: DownloadEngine | None = None, ffmpeg: FFmpegStatus | None = None):
        self.settings_store = settings_store
        self.db = db
        self.registry = registry or PlatformRegistry()
        self.ffmpeg = ffmpeg if ffmpeg is not None else detect_ffmpeg()
        self.engine: DownloadEngine = engine or YtDlpEngine(self._session, self.ffmpeg.path)
        s = settings_store.get()
        self.queue = DownloadQueue(db, self._work, max_concurrent=s.max_concurrent, max_attempts=s.max_attempts,
                                   retry_delay=s.retry_delay_seconds)
        self.queue.subscribe(self._on_queue_event)
        self._profile_lock = threading.Lock()
        self.queue.restore()

    # --------------------------------------------------------- ciclo de vida
    def start(self) -> None:
        self.queue.start()

    def shutdown(self) -> None:
        self.queue.shutdown()

    # --------------------------------------------------------- configurações
    @property
    def settings(self) -> Settings:
        return self.settings_store.get()

    def update_settings(self, settings: Settings) -> None:
        if settings.cookies_file:
            self.secure_cookies_file(Path(settings.cookies_file))
        self.settings_store.save(settings)
        self.queue.max_concurrent = settings.max_concurrent
        self.queue.max_attempts = settings.max_attempts
        self.queue.retry_delay = settings.retry_delay_seconds

    def _session(self) -> SessionConfig:
        s = self.settings_store.get()
        return SessionConfig(cookies_file=s.cookies_file, cookies_browser=s.cookies_browser)

    @staticmethod
    def secure_cookies_file(path: Path) -> str | None:
        """Valida o arquivo de cookies e restringe a permissão para 0600 (retorna aviso, se houver)."""
        if not path.is_file():
            raise InvalidURLError(f"Arquivo de cookies não encontrado: {path}")
        st = path.stat()
        if st.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
            if st.st_uid == os.getuid():
                os.chmod(path, 0o600)
                return "As permissões do arquivo de cookies foram restringidas para 0600 (somente você)."
            return "Atenção: o arquivo de cookies pode ser lido por outros usuários do sistema."
        return None

    def session_description(self) -> str:
        s = self.settings
        if s.cookies_file:
            return f"Cookies do arquivo {Path(s.cookies_file).name}"
        if s.cookies_browser:
            return f"Cookies do navegador {s.cookies_browser}"
        return "Sem sessão (apenas conteúdo público)"

    @property
    def download_dir(self) -> Path:
        return Path(self.settings.download_dir).expanduser()

    # ----------------------------------------------------------- análise
    def classify(self, url: str) -> ClassifiedURL:
        return self.registry.classify(url)

    def analyze(self, url: str) -> MediaInfo:
        classified = self.classify(url)
        adapter = self.registry.get(classified.platform)
        if classified.platform == Platform.INSTAGRAM and classified.kind == ContentKind.PROFILE:
            return MediaInfo(url=classified.canonical_url, platform=classified.platform, kind=classified.kind,
                             title=f"Perfil @{classified.username}", uploader=classified.username, is_collection=True)
        if classified.kind.is_collection:
            info = self.engine.extract_info(classified.canonical_url, flat=True,
                                            extra={"playlistend": self.settings.youtube_playlist_limit})
        else:
            info = self.engine.extract_info(classified.canonical_url, extra={"noplaylist": True})
        try:
            return adapter.media_info(classified, info)
        except Exception as exc:  # noqa: BLE001
            raise ExtractionError(detail=str(exc)) from exc

    # ------------------------------------------------------------ fila
    def enqueue(self, url: str, options: DownloadOptions | None = None, *, force: bool = False,
                subdir: str | None = None, group: str | None = None, profile_run_id: int | None = None,
                title: str | None = None) -> DownloadTask:
        classified = self.classify(url)
        if classified.kind.is_collection:
            raise UnsupportedContentError(
                "Este link é de um perfil, canal ou playlist. Use 'Processar perfil' ou adicione-o pela "
                "área de múltiplas URLs para expandir os vídeos.")
        options = options or self.settings.default_options
        task = DownloadTask(url=classified.url, canonical_url=classified.canonical_url,
                            dedupe_key=classified.dedupe_key, platform=classified.platform, kind=classified.kind,
                            options=DownloadOptions.from_dict(options.to_dict()), subdir=subdir, group=group,
                            profile_run_id=profile_run_id, title=title)
        if not force and self.settings.skip_already_downloaded:
            done = self.db.find_completed(task.queue_key)
            if done and any(Path(p).exists() for p in done.file_paths):
                raise DuplicateError(f"Já baixado anteriormente: {done.title or done.canonical_url}")
        return self.queue.add(task, allow_duplicate=force)

    def enqueue_many(self, text: str, options: DownloadOptions | None = None, *, force: bool = False,
                     cancel: threading.Event | None = None) -> BatchResult:
        """Processa várias URLs; perfis/playlists são expandidos em vídeos individuais."""
        result = BatchResult()
        for raw in split_urls(text):
            if cancel and cancel.is_set():
                break
            try:
                classified = self.classify(raw)
                if classified.platform == Platform.INSTAGRAM and classified.kind == ContentKind.PROFILE:
                    report = self.process_instagram_profile(raw, options, cancel=cancel)
                    result.collections.append(
                        f"@{report.username}: {report.queued} vídeo(s) enviados para a fila"
                        + (f" — {report.message}" if report.message else ""))
                elif classified.kind.is_collection:
                    col = self.enqueue_collection(raw, options)
                    result.added += col.added
                    result.collections.append(f"{col.title}: {len(col.added)} vídeo(s) adicionados"
                                              + (f" — {col.message}" if col.message else ""))
                else:
                    result.added.append(self.enqueue(raw, options, force=force))
            except MediaGrabberError as exc:
                result.errors.append((raw, exc.user_message))
            except Exception as exc:  # noqa: BLE001
                result.errors.append((raw, classify_exception(exc).user_message))
                log.exception("Falha ao enfileirar %s", raw)
        return result

    def enqueue_collection(self, url: str, options: DownloadOptions | None = None) -> CollectionResult:
        """Expande playlists/canais do YouTube e perfis do TikTok (via yt-dlp)."""
        classified = self.classify(url)
        adapter = self.registry.get(classified.platform)
        if classified.kind not in adapter.collection_kinds or classified.platform == Platform.INSTAGRAM:
            raise UnsupportedContentError(f"{adapter.name}: listagem deste tipo de link não é suportada aqui.")
        limit = self.settings.youtube_playlist_limit
        info = self.engine.extract_info(classified.canonical_url, flat=True, extra={"playlistend": limit})
        title = info.get("title") or classified.username or classified.media_id
        subdir = safe_filename(title, 80)
        result = CollectionResult(title=title)
        entries = list(info.get("entries") or [])
        if not entries:
            result.message = "nenhum vídeo acessível foi encontrado"
        for raw_entry in entries:
            entry = adapter.collection_entry(raw_entry) if isinstance(raw_entry, dict) else None
            if entry is None:
                continue
            if entry.is_video is False:
                result.skipped.append((entry.url, entry.reason or "ignorado"))
                continue
            try:
                result.added.append(self.enqueue(entry.url, options, subdir=subdir, group=title, title=entry.title))
            except MediaGrabberError as exc:
                result.skipped.append((entry.url, exc.user_message))
        if len(entries) >= limit:
            result.message = f"limitado aos primeiros {limit} itens (ajustável em Configurações)"
        return result

    def cancel(self, task_id: str) -> bool:
        return self.queue.cancel(task_id)

    def pause(self, task_id: str) -> bool:
        return self.queue.pause(task_id)

    def resume(self, task_id: str) -> bool:
        return self.queue.resume(task_id)

    def retry(self, task_id: str) -> bool:
        return self.queue.retry(task_id)

    def remove(self, task_id: str) -> bool:
        return self.queue.remove(task_id)

    def task_folder(self, task: DownloadTask) -> Path:
        if task.file_paths:
            return Path(task.file_paths[0]).parent
        base = self.download_dir
        folder = base / ("Audio" if task.options.audio_only else task.platform.folder)
        return folder / safe_filename(task.subdir) if task.subdir else folder

    # ---------------------------------------------------------- histórico
    def history(self, search: str = "") -> list[HistoryEntry]:
        return self.db.list_history(search)

    def clear_history(self) -> None:
        self.db.clear_history()

    # ------------------------------------------------------ worker da fila
    def _work(self, task: DownloadTask, token: CancelToken, notify) -> None:
        adapter = self.registry.get(task.platform)
        settings = self.settings
        base = ensure_writable_dir(Path(settings.download_dir).expanduser())
        check_free_space(base)
        ctx = DownloadContext(base_dir=base, ffmpeg=self.ffmpeg, embed_metadata=settings.embed_metadata,
                              overwrite=settings.overwrite_existing)
        opts: dict[str, Any] = adapter.ydl_options(task, ctx)
        if settings.overwrite_existing:
            opts["overwrites"] = True
        task.stage = None
        task.progress = 0.0
        notify()

        def on_info(info: dict[str, Any]) -> None:
            task.title = info.get("title") or task.title
            check_free_space(base, info.get("filesize") or info.get("filesize_approx"))
            task.status = TaskStatus.DOWNLOADING
            notify()

        def progress(d: dict[str, Any]) -> None:
            if d.get("type") == "download" and d.get("status") == "downloading":
                task.status = TaskStatus.DOWNLOADING
                total = d.get("total_bytes") or d.get("total_bytes_estimate")
                done = d.get("downloaded_bytes") or 0
                task.downloaded_bytes, task.total_bytes = done, total
                if total:
                    task.progress = min(done / total, 1.0)
                elif d.get("fragment_count"):
                    task.progress = min((d.get("fragment_index") or 0) / d["fragment_count"], 1.0)
                task.speed, task.eta = d.get("speed"), d.get("eta")
                idx, n = d.get("playlist_index"), d.get("n_entries")
                task.stage = f"item {idx}/{n}" if idx and n and n > 1 else None
            elif d.get("type") == "postprocess" and d.get("status") == "started":
                task.status = TaskStatus.PROCESSING
                task.stage = _PP_LABELS.get(d.get("postprocessor") or "", "processando")
                task.speed = task.eta = None
            notify()

        try:
            result = self.engine.download(task.canonical_url, opts, progress=progress, cancel=token, on_info=on_info)
        except MediaGrabberError as exc:
            raise adapter.translate_error(exc) from exc
        task.file_paths = result.files
        task.stage = None
        if not result.files:
            if result.skipped:
                raise NoVideoError("A publicação contém apenas imagens; nenhum vídeo para baixar.")
            raise ExtractionError("O download terminou sem gerar nenhum arquivo.")
        notes = []
        if result.already_existed:
            notes.append("Arquivo já existia na pasta de destino (não foi sobrescrito)")
        if result.skipped:
            notes.append(f"{len(result.skipped)} imagem(ns) do carrossel ignorada(s)")
        task.note = "; ".join(notes) or None

    def _on_queue_event(self, event: str, task: DownloadTask) -> None:
        if task.profile_run_id is None or event != "updated" or not task.status.is_terminal:
            return
        state = {"completed": "completed", "error": "failed", "cancelled": "failed"}[task.status.value]
        reason = task.error_message if task.status != TaskStatus.COMPLETED else task.note
        if task.status == TaskStatus.ERROR and task.error_code == "no_video":
            state = "skipped"
        self.db.update_profile_item_by_task(task.id, state, reason)

    # --------------------------------------------------- perfil Instagram
    def process_instagram_profile(self, url: str, options: DownloadOptions | None = None, *,
                                  cancel: threading.Event | None = None) -> ProfileReport:
        classified = self.classify(url)
        if classified.platform != Platform.INSTAGRAM or classified.kind != ContentKind.PROFILE:
            raise InvalidURLError("Informe a URL de um perfil do Instagram, ex.: https://www.instagram.com/usuario/")
        run_id = self.db.create_profile_run(Platform.INSTAGRAM.value, classified.username or "",
                                            classified.canonical_url)
        return self._continue_profile(run_id, classified.username or "", options, cancel)

    def resume_profile(self, run_id: int, options: DownloadOptions | None = None, *,
                       cancel: threading.Event | None = None) -> ProfileReport:
        """Retoma uma execução: reenvia itens que falharam/foram interrompidos e continua a listagem."""
        run = self.db.get_profile_run(run_id)
        if run is None:
            raise InvalidURLError("Execução de perfil não encontrada.")
        for item in self.db.profile_items(run_id):
            if not item["is_video"]:
                continue
            task = self.queue.get(item["task_id"]) if item["task_id"] else None
            alive = task is not None and not task.status.is_terminal
            if item["state"] in ("failed", "pending") or (item["state"] == "queued" and not alive):
                if task is not None and task.status in (TaskStatus.ERROR, TaskStatus.CANCELLED):
                    self.queue.retry(task.id)
                    self.db.upsert_profile_item(run_id, item["url"], item["media_id"], True, "queued", None, task.id)
                    continue
                self._enqueue_profile_item(run_id, run["username"], item["url"], item["media_id"], None, options)
        cursor = json.loads(run["cursor"]) if run["cursor"] else None
        if cursor or run["status"] == "failed":
            return self._continue_profile(run_id, run["username"], options, cancel,
                                          cursor=(cursor or {}).get("cursor"), user_id=(cursor or {}).get("user_id"))
        return self.profile_report(run_id)

    def _enqueue_profile_item(self, run_id: int, username: str, url: str, media_id: str, title: str | None,
                              options: DownloadOptions | None) -> None:
        try:
            task = self.enqueue(url, options, subdir=username, group=f"@{username}", profile_run_id=run_id,
                                title=title)
            self.db.upsert_profile_item(run_id, url, media_id, True, "queued", None, task.id)
        except DuplicateError as exc:
            self.db.upsert_profile_item(run_id, url, media_id, True, "skipped", exc.user_message)
        except MediaGrabberError as exc:
            self.db.upsert_profile_item(run_id, url, media_id, True, "failed", exc.user_message)

    def _continue_profile(self, run_id: int, username: str, options: DownloadOptions | None,
                          cancel: threading.Event | None, cursor: str | None = None,
                          user_id: str | None = None) -> ProfileReport:
        adapter = self.registry.get(Platform.INSTAGRAM)
        assert isinstance(adapter, InstagramAdapter)
        s = self.settings
        with self._profile_lock:
            self.db.update_profile_run(run_id, status="running", message=None)
            try:
                listing = adapter.list_profile(username, self.engine.fetch_json, limit=s.instagram_profile_limit,
                                               delay=s.instagram_request_delay, cancel=cancel,
                                               start_cursor=cursor, user_id=user_id)
            except MediaGrabberError as exc:
                log.warning("Perfil @%s: %s | %s", username, exc.user_message, exc.detail)
                self.db.update_profile_run(run_id, status="failed", message=exc.user_message)
                return self.profile_report(run_id)
            known = {row["media_id"] for row in self.db.profile_items(run_id)}
            for entry in listing.entries:
                if entry.media_id in known:
                    continue
                if not entry.is_video:
                    self.db.upsert_profile_item(run_id, entry.url, entry.media_id, False, "skipped", entry.reason)
                else:
                    self._enqueue_profile_item(run_id, username, entry.url, entry.media_id, entry.title, options)
            state = "partial" if (listing.next_cursor or not listing.complete) else "listed"
            next_cursor = ({"cursor": listing.next_cursor, "user_id": listing.user_id}
                           if listing.next_cursor and listing.user_id else None)
            self.db.update_profile_run(run_id, status=state, message=listing.message,
                                       cursor=json.dumps(next_cursor) if next_cursor else None)
        return self.profile_report(run_id)

    def profile_report(self, run_id: int) -> ProfileReport:
        run = self.db.get_profile_run(run_id)
        if run is None:
            raise InvalidURLError("Execução de perfil não encontrada.")
        items = self.db.profile_items(run_id)
        report = ProfileReport(run_id=run_id, platform=Platform(run["platform"]), username=run["username"],
                               profile_url=run["profile_url"], message=run["message"],
                               posts_identified=len(items), videos_found=sum(1 for i in items if i["is_video"]))
        for item in items:
            st = item["state"]
            if st == "completed":
                report.completed += 1
                report.queued += 1
            elif st == "queued":
                report.queued += 1
                report.pending += 1
            elif st == "skipped":
                report.skipped.append((item["url"], item["reason"] or "ignorado"))
            elif st == "failed":
                report.queued += 1 if item["task_id"] else 0
                report.failed.append((item["url"], item["reason"] or "motivo não identificado"))
        status = run["status"]
        if status in ("listed", "partial") and report.pending == 0:
            status = "finished" if status == "listed" else "partial"
        report.status = PROFILE_STATUS_LABELS.get(status, status)
        return report

    def profile_runs(self) -> list[ProfileReport]:
        return [self.profile_report(r["id"]) for r in self.db.list_profile_runs()]
