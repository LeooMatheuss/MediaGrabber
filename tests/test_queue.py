"""Fila de downloads: concorrência, duplicatas, cancelamento, pausa, repetição e persistência."""
from __future__ import annotations

import threading
import time

import pytest

from mediagrabber.core.errors import DuplicateError, NetworkError, UnavailableError
from mediagrabber.core.models import ContentKind, DownloadOptions, DownloadTask, Platform, TaskStatus
from mediagrabber.download.queue import DownloadQueue
from mediagrabber.storage.database import Database
from tests.conftest import wait_for


def make_task(n: int, audio: bool = False) -> DownloadTask:
    return DownloadTask(url=f"https://youtu.be/video{n:06d}", canonical_url=f"https://youtu.be/video{n:06d}",
                        dedupe_key=f"youtube:media:video{n:06d}", platform=Platform.YOUTUBE, kind=ContentKind.VIDEO,
                        options=DownloadOptions(audio_only=audio))


class Worker:
    def __init__(self, delay: float = 0.05):
        self.delay = delay
        self.running = 0
        self.max_running = 0
        self.order: list[str] = []
        self.fail: dict[str, list[Exception]] = {}
        self.lock = threading.Lock()
        self.gate: threading.Event | None = None

    def __call__(self, task, token, notify):
        with self.lock:
            self.running += 1
            self.max_running = max(self.max_running, self.running)
            self.order.append(task.id)
        try:
            if self.fail.get(task.id):
                raise self.fail[task.id].pop(0)
            task.status = TaskStatus.DOWNLOADING
            notify()
            end = time.monotonic() + self.delay
            while time.monotonic() < end or (self.gate is not None and not self.gate.is_set()):
                if token.is_set():
                    from mediagrabber.core.errors import CancelledError
                    raise CancelledError()
                task.progress = 0.5
                notify()
                time.sleep(0.005)
            task.file_paths = [f"/tmp/{task.id}.mp4"]
        finally:
            with self.lock:
                self.running -= 1


@pytest.fixture
def worker():
    return Worker()


@pytest.fixture
def queue(tmp_db, worker):
    q = DownloadQueue(tmp_db, worker, max_concurrent=2, max_attempts=3, retry_delay=0.05)
    yield q
    q.shutdown()


def test_processes_all_and_respects_concurrency(queue, worker, tmp_db):
    tasks = [queue.add(make_task(i)) for i in range(6)]
    queue.start()
    assert queue.wait_idle(10)
    assert all(queue.get(t.id).status == TaskStatus.COMPLETED for t in tasks)
    assert worker.max_running == 2
    assert len(tmp_db.list_history()) == 6


def test_sequential_mode_runs_in_order(tmp_db, worker):
    q = DownloadQueue(tmp_db, worker, max_concurrent=1)
    tasks = [q.add(make_task(i)) for i in range(4)]
    q.start()
    assert q.wait_idle(10)
    q.shutdown()
    assert worker.max_running == 1
    assert worker.order == [t.id for t in tasks]


def test_changing_concurrency_at_runtime(queue, worker):
    worker.delay = 0.15
    queue.max_concurrent = 4
    for i in range(8):
        queue.add(make_task(i))
    queue.start()
    assert queue.wait_idle(10)
    assert worker.max_running == 4


def test_duplicate_detection(queue):
    queue.add(make_task(1))
    with pytest.raises(DuplicateError):
        queue.add(make_task(1))
    queue.add(make_task(1, audio=True))          # áudio do mesmo vídeo é outro item
    queue.add(make_task(1), allow_duplicate=True)  # forçado pelo usuário
    assert len(queue.tasks()) == 3


def test_duplicate_allowed_after_error(queue, worker):
    t = make_task(1)
    worker.fail[t.id] = [UnavailableError()]
    queue.add(t)
    queue.start()
    assert queue.wait_idle(5)
    assert queue.get(t.id).status == TaskStatus.ERROR
    queue.add(make_task(1))   # não deve lançar DuplicateError


def test_cancel_waiting_task(queue):
    t = queue.add(make_task(1))
    assert queue.cancel(t.id)
    assert queue.get(t.id).status == TaskStatus.CANCELLED
    queue.start()
    assert queue.wait_idle(2)
    assert queue.get(t.id).status == TaskStatus.CANCELLED


def test_cancel_running_task(queue, worker):
    worker.gate = threading.Event()
    t = queue.add(make_task(1))
    queue.start()
    assert wait_for(lambda: queue.get(t.id).status == TaskStatus.DOWNLOADING)
    assert queue.cancel(t.id)
    assert wait_for(lambda: queue.get(t.id).status == TaskStatus.CANCELLED)
    assert queue.get(t.id).error_code == "cancelled"


def test_pause_and_resume_running_task(queue, worker):
    worker.gate = threading.Event()
    t = queue.add(make_task(1))
    queue.start()
    assert wait_for(lambda: queue.get(t.id).status == TaskStatus.DOWNLOADING)
    assert queue.pause(t.id)
    assert wait_for(lambda: queue.get(t.id).status == TaskStatus.PAUSED)
    worker.gate.set()
    assert queue.resume(t.id)
    assert queue.wait_idle(5)
    assert queue.get(t.id).status == TaskStatus.COMPLETED


def test_pause_all_stops_dispatching(queue, worker):
    queue.pause_all()
    t = queue.add(make_task(1))
    queue.start()
    time.sleep(0.3)
    assert queue.get(t.id).status == TaskStatus.WAITING
    queue.resume_all()
    assert queue.wait_idle(5)
    assert queue.get(t.id).status == TaskStatus.COMPLETED


def test_automatic_retry_on_retryable_error(queue, worker):
    t = make_task(1)
    worker.fail[t.id] = [NetworkError(), NetworkError()]
    queue.add(t)
    queue.start()
    assert wait_for(lambda: queue.get(t.id).status == TaskStatus.COMPLETED, 5)
    assert queue.get(t.id).attempts == 3


def test_retry_limit(queue, worker):
    t = make_task(1)
    worker.fail[t.id] = [NetworkError() for _ in range(5)]
    queue.add(t)
    queue.start()
    assert wait_for(lambda: queue.get(t.id).status == TaskStatus.ERROR, 5)
    assert queue.get(t.id).attempts == 3
    assert "conexão" in queue.get(t.id).error_message


def test_non_retryable_fails_immediately_then_manual_retry(queue, worker):
    t = make_task(1)
    worker.fail[t.id] = [UnavailableError()]
    queue.add(t)
    queue.start()
    assert wait_for(lambda: queue.get(t.id).status == TaskStatus.ERROR)
    assert queue.get(t.id).attempts == 1
    assert queue.retry(t.id)
    assert wait_for(lambda: queue.get(t.id).status == TaskStatus.COMPLETED)


def test_persistence_and_recovery_after_crash(tmp_path, worker):
    db_path = tmp_path / "q.db"
    db = Database(db_path)
    q = DownloadQueue(db, worker)
    waiting = q.add(make_task(1))
    interrupted = q.add(make_task(2))
    interrupted.status = TaskStatus.DOWNLOADING   # simula queda do processo no meio do download
    db.save_task(interrupted)
    done = q.add(make_task(3))
    done.status = TaskStatus.COMPLETED
    db.save_task(done)
    db.close()

    db2 = Database(db_path)
    q2 = DownloadQueue(db2, worker)
    restored = {t.id: t for t in q2.restore()}
    assert restored[waiting.id].status == TaskStatus.WAITING
    assert restored[interrupted.id].status == TaskStatus.WAITING
    assert "interrup" in restored[interrupted.id].note
    assert restored[done.id].status == TaskStatus.COMPLETED
    q2.start()
    assert q2.wait_idle(5)
    assert q2.get(interrupted.id).status == TaskStatus.COMPLETED
    q2.shutdown()
    db2.close()


def test_shutdown_keeps_running_task_for_next_start(tmp_path, worker):
    worker.gate = threading.Event()
    db = Database(tmp_path / "q.db")
    q = DownloadQueue(db, worker)
    t = q.add(make_task(1))
    q.start()
    assert wait_for(lambda: q.get(t.id).status == TaskStatus.DOWNLOADING)
    q.shutdown()
    assert q.get(t.id).status == TaskStatus.WAITING
    assert [x.status for x in db.load_tasks()] == [TaskStatus.WAITING]


def test_remove_and_clear_finished(queue):
    a = queue.add(make_task(1))
    b = queue.add(make_task(2))
    queue.cancel(b.id)
    assert queue.clear_finished() == 1
    assert queue.remove(a.id)
    assert queue.tasks() == []


def test_listener_receives_events(queue):
    events = []
    queue.subscribe(lambda e, t: events.append((e, t.status)))
    queue.add(make_task(1))
    queue.start()
    assert queue.wait_idle(5)
    assert events[0] == ("added", TaskStatus.WAITING)
    assert ("updated", TaskStatus.COMPLETED) in events
