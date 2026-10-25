"""Persistência em SQLite: fila de tarefas, histórico e execuções de perfis."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mediagrabber.core.models import DownloadTask, TaskStatus
from mediagrabber.utils.paths import restrict_permissions

SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id          TEXT PRIMARY KEY,
    queue_key   TEXT NOT NULL,
    status      TEXT NOT NULL,
    position    INTEGER NOT NULL,
    data        TEXT NOT NULL,
    updated_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tasks_queue_key ON tasks(queue_key);

CREATE TABLE IF NOT EXISTS history (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id       TEXT,
    url           TEXT NOT NULL,
    canonical_url TEXT NOT NULL,
    queue_key     TEXT NOT NULL,
    platform      TEXT NOT NULL,
    kind          TEXT NOT NULL,
    title         TEXT,
    group_name    TEXT,
    status        TEXT NOT NULL,
    file_paths    TEXT,
    error_code    TEXT,
    error_message TEXT,
    options       TEXT,
    finished_at   REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_history_queue_key ON history(queue_key);
CREATE INDEX IF NOT EXISTS idx_history_finished ON history(finished_at);

CREATE TABLE IF NOT EXISTS profile_runs (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    platform         TEXT NOT NULL,
    username         TEXT NOT NULL,
    profile_url      TEXT NOT NULL,
    status           TEXT NOT NULL,
    message          TEXT,
    posts_identified INTEGER NOT NULL DEFAULT 0,
    videos_found     INTEGER NOT NULL DEFAULT 0,
    cursor           TEXT,
    created_at       REAL NOT NULL,
    updated_at       REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS profile_items (
    run_id    INTEGER NOT NULL REFERENCES profile_runs(id) ON DELETE CASCADE,
    url       TEXT NOT NULL,
    media_id  TEXT NOT NULL,
    is_video  INTEGER NOT NULL,
    state     TEXT NOT NULL,
    reason    TEXT,
    task_id   TEXT,
    PRIMARY KEY (run_id, media_id)
);
"""


@dataclass
class HistoryEntry:
    id: int
    task_id: str | None
    url: str
    canonical_url: str
    queue_key: str
    platform: str
    kind: str
    title: str | None
    group_name: str | None
    status: str
    file_paths: list[str]
    error_code: str | None
    error_message: str | None
    finished_at: float
    options: dict[str, Any] | None = None


class Database:
    """Conexão SQLite única protegida por lock (acesso a partir de várias threads)."""

    def __init__(self, path: Path | str):
        self.path = Path(path) if str(path) != ":memory:" else None
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA foreign_keys = ON")
            if self.path:
                self._conn.execute("PRAGMA journal_mode = WAL")
            self._conn.executescript(_SCHEMA)
            self._conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        if self.path:
            restrict_permissions(self.path)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _exec(self, sql: str, params: tuple | dict = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, params)

    def _query(self, sql: str, params: tuple | dict = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    # ------------------------------------------------------------------ fila
    def save_task(self, task: DownloadTask) -> None:
        with self._lock:
            row = self._conn.execute("SELECT position FROM tasks WHERE id = ?", (task.id,)).fetchone()
            position = row["position"] if row else (self._conn.execute(
                "SELECT COALESCE(MAX(position), 0) + 1 FROM tasks").fetchone()[0])
            self._conn.execute(
                "INSERT OR REPLACE INTO tasks (id, queue_key, status, position, data, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (task.id, task.queue_key, task.status.value, position,
                 json.dumps(task.to_dict(), ensure_ascii=False), time.time()))

    def delete_task(self, task_id: str) -> None:
        self._exec("DELETE FROM tasks WHERE id = ?", (task_id,))

    def load_tasks(self) -> list[DownloadTask]:
        tasks = []
        for row in self._query("SELECT data FROM tasks ORDER BY position"):
            try:
                tasks.append(DownloadTask.from_dict(json.loads(row["data"])))
            except (ValueError, KeyError, TypeError):
                continue
        return tasks

    # ------------------------------------------------------------- histórico
    def add_history(self, task: DownloadTask) -> int:
        cur = self._exec(
            "INSERT INTO history (task_id, url, canonical_url, queue_key, platform, kind, title, "
            "group_name, status, file_paths, error_code, error_message, options, finished_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (task.id, task.url, task.canonical_url, task.queue_key, task.platform.value, task.kind.value,
             task.title, task.group, task.status.value, json.dumps(task.file_paths, ensure_ascii=False),
             task.error_code, task.error_message, json.dumps(task.options.to_dict()), time.time()))
        return int(cur.lastrowid)

    @staticmethod
    def _history_row(row: sqlite3.Row) -> HistoryEntry:
        return HistoryEntry(
            id=row["id"], task_id=row["task_id"], url=row["url"], canonical_url=row["canonical_url"],
            queue_key=row["queue_key"], platform=row["platform"], kind=row["kind"], title=row["title"],
            group_name=row["group_name"], status=row["status"],
            file_paths=json.loads(row["file_paths"] or "[]"), error_code=row["error_code"],
            error_message=row["error_message"], finished_at=row["finished_at"],
            options=json.loads(row["options"]) if row["options"] else None)

    def list_history(self, search: str = "", limit: int = 1000) -> list[HistoryEntry]:
        sql = "SELECT * FROM history"
        params: tuple = ()
        if search:
            sql += " WHERE title LIKE ? OR url LIKE ? OR group_name LIKE ?"
            like = f"%{search}%"
            params = (like, like, like)
        sql += " ORDER BY finished_at DESC, id DESC LIMIT ?"
        return [self._history_row(r) for r in self._query(sql, params + (limit,))]

    def find_completed(self, queue_key: str) -> HistoryEntry | None:
        rows = self._query("SELECT * FROM history WHERE queue_key = ? AND status = ? "
                           "ORDER BY finished_at DESC LIMIT 1", (queue_key, TaskStatus.COMPLETED.value))
        return self._history_row(rows[0]) if rows else None

    def clear_history(self) -> None:
        self._exec("DELETE FROM history")

    # --------------------------------------------------------------- perfis
    def create_profile_run(self, platform: str, username: str, profile_url: str) -> int:
        now = time.time()
        cur = self._exec(
            "INSERT INTO profile_runs (platform, username, profile_url, status, created_at, updated_at) "
            "VALUES (?, ?, ?, 'running', ?, ?)", (platform, username, profile_url, now, now))
        return int(cur.lastrowid)

    def update_profile_run(self, run_id: int, **fields_: Any) -> None:
        allowed = {"status", "message", "posts_identified", "videos_found", "cursor"}
        sets = {k: v for k, v in fields_.items() if k in allowed}
        if not sets:
            return
        cols = ", ".join(f"{k} = :{k}" for k in sets)
        self._exec(f"UPDATE profile_runs SET {cols}, updated_at = :now WHERE id = :id",
                   {**sets, "now": time.time(), "id": run_id})

    def get_profile_run(self, run_id: int) -> sqlite3.Row | None:
        rows = self._query("SELECT * FROM profile_runs WHERE id = ?", (run_id,))
        return rows[0] if rows else None

    def list_profile_runs(self, limit: int = 50) -> list[sqlite3.Row]:
        return self._query("SELECT * FROM profile_runs ORDER BY created_at DESC LIMIT ?", (limit,))

    def upsert_profile_item(self, run_id: int, url: str, media_id: str, is_video: bool, state: str,
                            reason: str | None = None, task_id: str | None = None) -> None:
        self._exec(
            "INSERT INTO profile_items (run_id, url, media_id, is_video, state, reason, task_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(run_id, media_id) DO UPDATE SET "
            "state = excluded.state, reason = excluded.reason, "
            "task_id = COALESCE(excluded.task_id, profile_items.task_id)",
            (run_id, url, media_id, int(is_video), state, reason, task_id))

    def update_profile_item_by_task(self, task_id: str, state: str, reason: str | None = None) -> None:
        self._exec("UPDATE profile_items SET state = ?, reason = ? WHERE task_id = ?", (state, reason, task_id))

    def profile_items(self, run_id: int) -> list[sqlite3.Row]:
        return self._query("SELECT * FROM profile_items WHERE run_id = ? ORDER BY rowid", (run_id,))
