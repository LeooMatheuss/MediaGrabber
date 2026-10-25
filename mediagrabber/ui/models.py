"""Modelos Qt para as tabelas de downloads e histórico."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QRect, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QStyle, QStyledItemDelegate, QStyleOptionProgressBar

from mediagrabber.core.models import DownloadTask, Platform, TaskStatus
from mediagrabber.storage.database import HistoryEntry
from mediagrabber.utils.fmt import human_bytes, human_duration, human_speed, human_time

STATUS_COLORS = {
    TaskStatus.COMPLETED: QColor("#2e7d32"),
    TaskStatus.ERROR: QColor("#c62828"),
    TaskStatus.CANCELLED: QColor("#757575"),
    TaskStatus.PAUSED: QColor("#ef6c00"),
    TaskStatus.DOWNLOADING: QColor("#1565c0"),
    TaskStatus.ANALYZING: QColor("#6a1b9a"),
    TaskStatus.PROCESSING: QColor("#00838f"),
}
PROGRESS_ROLE = Qt.ItemDataRole.UserRole + 1


class TaskTableModel(QAbstractTableModel):
    COLUMNS = ("Título", "Plataforma", "Opções", "Status", "Progresso", "Velocidade", "Tamanho", "Detalhes")
    PROGRESS_COL = 4

    def __init__(self, parent=None):
        super().__init__(parent)
        self._tasks: list[DownloadTask] = []
        self._rows: dict[str, int] = {}

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self._tasks)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self.COLUMNS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.COLUMNS[section]
        return None

    def task_at(self, row: int) -> DownloadTask | None:
        return self._tasks[row] if 0 <= row < len(self._tasks) else None

    def tasks(self) -> list[DownloadTask]:
        return list(self._tasks)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        task = self.task_at(index.row())
        if task is None:
            return None
        col = index.column()
        if role == PROGRESS_ROLE:
            return task.progress
        if role == Qt.ItemDataRole.DisplayRole:
            return self._display(task, col)
        if role == Qt.ItemDataRole.ToolTipRole:
            parts = [task.display_name, task.url]
            if task.file_paths:
                parts += task.file_paths
            if task.error_message:
                parts.append(f"Erro: {task.error_message}")
            if task.note:
                parts.append(task.note)
            return "\n".join(parts)
        if role == Qt.ItemDataRole.ForegroundRole and col in (3, 7):
            return STATUS_COLORS.get(task.status)
        return None

    @staticmethod
    def _display(task: DownloadTask, col: int) -> str:
        if col == 0:
            return (f"[{task.group}] " if task.group else "") + task.display_name
        if col == 1:
            return task.platform.label
        if col == 2:
            return task.options.summary()
        if col == 3:
            return task.status.label + (f" ({task.stage})" if task.stage else "")
        if col == 4:
            return f"{task.progress * 100:.0f}%"
        if col == 5:
            return human_speed(task.speed) if task.status == TaskStatus.DOWNLOADING else ""
        if col == 6:
            if task.total_bytes:
                return f"{human_bytes(task.downloaded_bytes)} / {human_bytes(task.total_bytes)}"
            return human_bytes(task.downloaded_bytes) if task.downloaded_bytes else ""
        if col == 7:
            if task.status == TaskStatus.ERROR:
                return task.error_message or "Erro"
            if task.status == TaskStatus.DOWNLOADING and task.eta is not None:
                return f"Restam {human_duration(task.eta)}"
            if task.status == TaskStatus.COMPLETED and task.file_paths:
                return task.note or task.file_paths[0]
            return task.note or ""
        return ""

    def upsert(self, task: DownloadTask) -> None:
        row = self._rows.get(task.id)
        if row is None:
            self.beginInsertRows(QModelIndex(), len(self._tasks), len(self._tasks))
            self._rows[task.id] = len(self._tasks)
            self._tasks.append(task)
            self.endInsertRows()
        else:
            self._tasks[row] = task
            self.dataChanged.emit(self.index(row, 0), self.index(row, len(self.COLUMNS) - 1))

    def remove(self, task_id: str) -> None:
        row = self._rows.get(task_id)
        if row is None:
            return
        self.beginRemoveRows(QModelIndex(), row, row)
        del self._tasks[row]
        self._rows = {t.id: i for i, t in enumerate(self._tasks)}
        self.endRemoveRows()


class ProgressDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index) -> None:
        value = index.data(PROGRESS_ROLE) or 0.0
        bar = QStyleOptionProgressBar()
        bar.rect = QRect(option.rect.adjusted(4, 4, -4, -4))
        bar.minimum, bar.maximum = 0, 1000
        bar.progress = int(value * 1000)
        bar.text = f"{value * 100:.0f}%"
        bar.textVisible = True
        bar.state = option.state | QStyle.StateFlag.State_Enabled | QStyle.StateFlag.State_Horizontal
        style = option.widget.style() if option.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ProgressBar, bar, painter, option.widget)


class HistoryTableModel(QAbstractTableModel):
    COLUMNS = ("Data", "Título", "Plataforma", "Status", "Arquivo / erro")

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows: list[HistoryEntry] = []

    def set_entries(self, entries: list[HistoryEntry]) -> None:
        self.beginResetModel()
        self._rows = entries
        self.endResetModel()

    def entry_at(self, row: int) -> HistoryEntry | None:
        return self._rows[row] if 0 <= row < len(self._rows) else None

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self.COLUMNS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.COLUMNS[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        e = self.entry_at(index.row())
        if e is None:
            return None
        status = TaskStatus(e.status)
        if role == Qt.ItemDataRole.DisplayRole:
            return [
                human_time(e.finished_at),
                (f"[{e.group_name}] " if e.group_name else "") + (e.title or e.canonical_url),
                Platform(e.platform).label,
                status.label,
                (e.file_paths[0] if e.file_paths else "") if status == TaskStatus.COMPLETED else (e.error_message or ""),
            ][index.column()]
        if role == Qt.ItemDataRole.ToolTipRole:
            return "\n".join([e.url, *e.file_paths, e.error_message or ""]).strip()
        if role == Qt.ItemDataRole.ForegroundRole and index.column() == 3:
            return STATUS_COLORS.get(status)
        return None
