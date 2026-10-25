"""Fila de downloads com limite de concorrência, pausa, cancelamento, repetição e persistência.

A fila não conhece yt-dlp nem plataformas: executa uma função ``worker`` fornecida pelo serviço,
em threads próprias (nunca na thread da interface).
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Protocol

from mediagrabber.core.errors import (
    CancelledError, DuplicateError, MediaGrabberError, RateLimitedError, classify_exception,
)
from mediagrabber.core.models import DownloadTask, TaskStatus

log = logging.getLogger(__name__)


class CancelToken(threading.Event):
    """Evento de cancelamento; ``keep_partial`` indica pausa (mantém arquivos parciais)."""

    def __init__(self) -> None:
        super().__init__()
        self.keep_partial = False


class TaskStore(Protocol):
    def save_task(self, task: DownloadTask) -> None: ...
    def delete_task(self, task_id: str) -> None: ...
    def load_tasks(self) -> list[DownloadTask]: ...
    def add_history(self, task: DownloadTask) -> int: ...


Worker = Callable[[DownloadTask, CancelToken, Callable[[], None]], None]
Listener = Callable[[str, DownloadTask], None]   # (evento, tarefa): added | updated | removed


class DownloadQueue:
    def __init__(self, store: TaskStore, worker: Worker, *, max_concurrent: int = 2, max_attempts: int = 3,
                 retry_delay: float = 10.0, clock: Callable[[], float] = time.time):
        self._store = store
        self._worker = worker
        self._max_concurrent = max(1, max_concurrent)
        self.max_attempts = max(1, max_attempts)
        self.retry_delay = retry_delay
        self._clock = clock
        self._cond = threading.Condition(threading.RLock())
        self._tasks: dict[str, DownloadTask] = {}
        self._tokens: dict[str, CancelToken] = {}
        self._running: set[str] = set()
        self._threads: dict[str, threading.Thread] = {}
        self._listeners: list[Listener] = []
        self._paused = False
        self._stopping = False
        self._dispatcher: threading.Thread | None = None

    # ------------------------------------------------------------ eventos
    def subscribe(self, listener: Listener) -> None:
        self._listeners.append(listener)

    def _emit(self, event: str, task: DownloadTask) -> None:
        for listener in list(self._listeners):
            try:
                listener(event, task)
            except Exception:  # noqa: BLE001
                log.exception("Falha em listener da fila")

    # ------------------------------------------------------------- estado
    def restore(self) -> list[DownloadTask]:
        """Recarrega a fila salva; tarefas interrompidas no meio voltam a aguardar (retomada)."""
        restored = []
        with self._cond:
            for task in self._store.load_tasks():
                if task.status.is_active:
                    task.status = TaskStatus.WAITING
                    task.note = "Retomado após interrupção inesperada do aplicativo"
                    task.speed = task.eta = None
                    self._store.save_task(task)
                self._tasks[task.id] = task
                restored.append(task)
        return restored

    def tasks(self) -> list[DownloadTask]:
        with self._cond:
            return sorted(self._tasks.values(), key=lambda t: t.created_at)

    def get(self, task_id: str) -> DownloadTask | None:
        with self._cond:
            return self._tasks.get(task_id)

    def find_active_duplicate(self, queue_key: str) -> DownloadTask | None:
        with self._cond:
            return next((t for t in self._tasks.values()
                         if t.queue_key == queue_key and t.status not in (TaskStatus.ERROR, TaskStatus.CANCELLED)
                         and not (t.status == TaskStatus.COMPLETED and not t.file_paths)), None)

    @property
    def max_concurrent(self) -> int:
        return self._max_concurrent

    @max_concurrent.setter
    def max_concurrent(self, value: int) -> None:
        with self._cond:
            self._max_concurrent = max(1, int(value))
            self._cond.notify_all()

    @property
    def paused(self) -> bool:
        return self._paused

    # ------------------------------------------------------------ comandos
    def add(self, task: DownloadTask, *, allow_duplicate: bool = False) -> DownloadTask:
        with self._cond:
            dup = self.find_active_duplicate(task.queue_key)
            if dup and not allow_duplicate:
                state = "já foi baixado" if dup.status == TaskStatus.COMPLETED else "já está na fila"
                raise DuplicateError(f"Este link {state}: {dup.display_name}")
            task.status = TaskStatus.WAITING
            self._tasks[task.id] = task
            self._store.save_task(task)
            self._cond.notify_all()
        self._emit("added", task)
        return task

    def cancel(self, task_id: str) -> bool:
        return self._interrupt(task_id, pause=False)

    def pause(self, task_id: str) -> bool:
        return self._interrupt(task_id, pause=True)

    def _interrupt(self, task_id: str, *, pause: bool) -> bool:
        with self._cond:
            task = self._tasks.get(task_id)
            if not task or task.status.is_terminal:
                return False
            if pause and task.status == TaskStatus.PAUSED:
                return False
            if task_id in self._running:
                token = self._tokens[task_id]
                token.keep_partial = pause
                token.set()
                task.note = "Pausando…" if pause else "Cancelando…"
            else:
                self._set_status(task, TaskStatus.PAUSED if pause else TaskStatus.CANCELLED,
                                 error=CancelledError() if not pause else None)
                return True
        self._emit("updated", task)
        return True

    def resume(self, task_id: str) -> bool:
        with self._cond:
            task = self._tasks.get(task_id)
            if not task or task.status != TaskStatus.PAUSED:
                return False
            task.note = None
            self._set_status(task, TaskStatus.WAITING)
            self._cond.notify_all()
        return True

    def retry(self, task_id: str) -> bool:
        """Repetição manual de uma tarefa com erro ou cancelada (zera as tentativas)."""
        with self._cond:
            task = self._tasks.get(task_id)
            if not task or task.status not in (TaskStatus.ERROR, TaskStatus.CANCELLED):
                return False
            task.attempts = 0
            task.not_before = 0
            task.error_code = task.error_message = task.note = None
            task.progress = 0.0
            self._set_status(task, TaskStatus.WAITING)
            self._cond.notify_all()
        return True

    def remove(self, task_id: str) -> bool:
        with self._cond:
            task = self._tasks.get(task_id)
            if not task or task_id in self._running:
                return False
            del self._tasks[task_id]
            self._store.delete_task(task_id)
        self._emit("removed", task)
        return True

    def clear_finished(self) -> int:
        with self._cond:
            ids = [t.id for t in self._tasks.values() if t.status.is_terminal]
        return sum(self.remove(i) for i in ids)

    def pause_all(self) -> None:
        with self._cond:
            self._paused = True

    def resume_all(self) -> None:
        with self._cond:
            self._paused = False
            self._cond.notify_all()

    # ---------------------------------------------------------- execução
    def start(self) -> None:
        with self._cond:
            if self._dispatcher and self._dispatcher.is_alive():
                return
            self._stopping = False
            self._dispatcher = threading.Thread(target=self._dispatch_loop, name="queue-dispatcher", daemon=True)
            self._dispatcher.start()

    def shutdown(self, timeout: float = 5.0) -> None:
        """Interrompe downloads em andamento mantendo os arquivos parciais para retomada."""
        with self._cond:
            self._stopping = True
            for tid in list(self._running):
                token = self._tokens[tid]
                token.keep_partial = True
                token.set()
            self._cond.notify_all()
            threads = list(self._threads.values())
        deadline = time.monotonic() + timeout
        for t in threads:
            t.join(max(0.0, deadline - time.monotonic()))
        if self._dispatcher:
            self._dispatcher.join(max(0.0, deadline - time.monotonic()))

    def wait_idle(self, timeout: float = 30.0) -> bool:
        """Aguarda até não haver tarefas pendentes/em execução (útil em testes e scripts)."""
        deadline = time.monotonic() + timeout
        with self._cond:
            while time.monotonic() < deadline:
                busy = self._running or any(t.status == TaskStatus.WAITING for t in self._tasks.values())
                if not busy:
                    return True
                self._cond.wait(0.05)
        return False

    def _next_ready(self) -> DownloadTask | None:
        now = self._clock()
        candidates = [t for t in self._tasks.values()
                      if t.status == TaskStatus.WAITING and t.id not in self._running and t.not_before <= now]
        return min(candidates, key=lambda t: t.created_at) if candidates else None

    def _dispatch_loop(self) -> None:
        with self._cond:
            while not self._stopping:
                started = False
                while not self._paused and len(self._running) < self._max_concurrent:
                    task = self._next_ready()
                    if not task:
                        break
                    self._launch(task)
                    started = True
                if not started:
                    self._cond.wait(0.5)

    def _launch(self, task: DownloadTask) -> None:
        token = CancelToken()
        self._tokens[task.id] = token
        self._running.add(task.id)
        task.attempts += 1
        task.error_code = task.error_message = None
        task.note = f"Tentativa {task.attempts} de {self.max_attempts}" if task.attempts > 1 else task.note
        self._set_status(task, TaskStatus.ANALYZING)
        thread = threading.Thread(target=self._run, args=(task, token), name=f"download-{task.id[:8]}", daemon=True)
        self._threads[task.id] = thread
        thread.start()

    def _run(self, task: DownloadTask, token: CancelToken) -> None:
        last_emit = 0.0
        last_status = task.status

        def notify() -> None:
            # chamado pelo worker a cada progresso/mudança de estado (limitado a ~5 atualizações/s)
            nonlocal last_emit, last_status
            now = time.monotonic()
            status_change = last_status != task.status
            if status_change or now - last_emit >= 0.2:
                last_emit, last_status = now, task.status
                task.updated_at = time.time()
                if status_change:
                    self._store.save_task(task)
                self._emit("updated", task)

        try:
            self._worker(task, token, notify)
            if token.is_set():
                raise CancelledError()
            with self._cond:
                task.progress = 1.0
                task.speed = task.eta = None
                task.note = task.note if task.note and "já existia" in task.note else None
                self._set_status(task, TaskStatus.COMPLETED, emit=False)
        except BaseException as exc:  # noqa: BLE001
            err = classify_exception(exc)
            with self._cond:
                task.speed = task.eta = None
                if isinstance(err, CancelledError) or token.is_set():
                    if token.keep_partial and not self._stopping:
                        task.note = "Pausado — o download continuará de onde parou"
                        self._set_status(task, TaskStatus.PAUSED, emit=False)
                    elif token.keep_partial:   # aplicativo fechando: retoma na próxima abertura
                        task.attempts = max(0, task.attempts - 1)
                        task.note = "Interrompido ao fechar o aplicativo; será retomado"
                        self._set_status(task, TaskStatus.WAITING, emit=False)
                    else:
                        task.note = None
                        self._set_status(task, TaskStatus.CANCELLED, error=err, emit=False)
                elif err.retryable and task.attempts < self.max_attempts:
                    factor = 6 if isinstance(err, RateLimitedError) else 1
                    delay = self.retry_delay * factor * task.attempts
                    task.not_before = self._clock() + delay
                    task.note = f"{err.user_message} Nova tentativa em {int(delay)} s."
                    task.error_code = err.code.value
                    self._set_status(task, TaskStatus.WAITING, emit=False)
                    log.warning("Tarefa %s falhou (tentativa %d), repetindo: %s", task.id, task.attempts, err.detail)
                else:
                    log.error("Tarefa %s falhou: %s | %s", task.id, err.user_message, err.detail)
                    self._set_status(task, TaskStatus.ERROR, error=err, emit=False)
        finally:
            with self._cond:
                self._running.discard(task.id)
                self._tokens.pop(task.id, None)
                self._threads.pop(task.id, None)
                self._cond.notify_all()
            self._emit("updated", task)

    def _set_status(self, task: DownloadTask, status: TaskStatus, *, error: MediaGrabberError | None = None,
                    emit: bool = True) -> None:
        task.status = status
        task.updated_at = time.time()
        if error is not None:
            task.error_code = error.code.value
            task.error_message = error.user_message
        self._store.save_task(task)
        if status.is_terminal:
            self._store.add_history(task)
        if emit:
            self._emit("updated", task)
