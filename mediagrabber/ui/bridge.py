"""Ponte entre threads de trabalho e a thread da interface (sinais Qt em conexão enfileirada)."""
from __future__ import annotations

import itertools
import logging
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

from mediagrabber.core.errors import MediaGrabberError, classify_exception
from mediagrabber.core.models import DownloadTask

log = logging.getLogger(__name__)


class TaskEvents(QObject):
    """Recebe eventos da fila (em qualquer thread) e os reemite como sinal Qt."""
    task_event = Signal(str, object)

    def __call__(self, event: str, task: DownloadTask) -> None:
        self.task_event.emit(event, task)


class _JobSignals(QObject):
    done = Signal(int, object)
    failed = Signal(int, object)


class _Job(QRunnable):
    def __init__(self, job_id: int, fn: Callable[..., Any], args: tuple, kwargs: dict):
        super().__init__()
        self.job_id, self.fn, self.args, self.kwargs = job_id, fn, args, kwargs
        self.signals = _JobSignals()
        self.setAutoDelete(False)

    def run(self) -> None:
        try:
            result = self.fn(*self.args, **self.kwargs)
        except BaseException as exc:  # noqa: BLE001
            err = classify_exception(exc)
            if not isinstance(exc, MediaGrabberError):
                log.exception("Erro em tarefa de segundo plano")
            self.signals.failed.emit(self.job_id, err)
        else:
            self.signals.done.emit(self.job_id, result)


class AsyncRunner(QObject):
    """Executa funções bloqueantes num pool de threads e entrega o resultado na thread da interface."""

    def __init__(self, parent: QObject | None = None, max_threads: int = 4):
        super().__init__(parent)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(max_threads)
        self._ids = itertools.count(1)
        self._jobs: dict[int, tuple[_Job, Callable | None, Callable | None]] = {}

    def run(self, fn: Callable[..., Any], *args: Any, on_done: Callable[[Any], None] | None = None,
            on_error: Callable[[MediaGrabberError], None] | None = None, **kwargs: Any) -> int:
        job_id = next(self._ids)
        job = _Job(job_id, fn, args, kwargs)
        job.signals.done.connect(self._handle_done)
        job.signals.failed.connect(self._handle_failed)
        self._jobs[job_id] = (job, on_done, on_error)
        self.pool.start(job)
        return job_id

    @property
    def busy(self) -> bool:
        return bool(self._jobs)

    @Slot(int, object)
    def _handle_done(self, job_id: int, result: Any) -> None:
        _, on_done, _ = self._jobs.pop(job_id, (None, None, None))
        if on_done:
            on_done(result)

    @Slot(int, object)
    def _handle_failed(self, job_id: int, error: MediaGrabberError) -> None:
        _, _, on_error = self._jobs.pop(job_id, (None, None, None))
        if on_error:
            on_error(error)
