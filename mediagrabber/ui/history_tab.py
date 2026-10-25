"""Aba de histórico de downloads (persistido em SQLite)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QHeaderView, QLineEdit, QMessageBox, QPushButton, QTableView, QVBoxLayout,
    QWidget,
)

from mediagrabber.core.models import DownloadOptions
from mediagrabber.core.service import MediaGrabberService
from mediagrabber.ui.bridge import AsyncRunner
from mediagrabber.ui.models import HistoryTableModel
from mediagrabber.ui.widgets import show_error
from mediagrabber.utils.paths import open_in_file_manager


class HistoryTab(QWidget):
    def __init__(self, service: MediaGrabberService, runner: AsyncRunner, parent: QWidget | None = None):
        super().__init__(parent)
        self.service = service
        self.runner = runner
        self.model = HistoryTableModel(self)
        root = QVBoxLayout(self)
        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Pesquisar por título, URL ou perfil…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _: self.reload())
        top.addWidget(self.search, 1)
        root.addLayout(top)

        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for col, width in ((0, 130), (2, 100), (3, 100), (4, 380)):
            header.resizeSection(col, width)
        self.table.doubleClicked.connect(lambda _: self._open_folder())
        root.addWidget(self.table, 1)

        actions = QHBoxLayout()
        self.open_btn = QPushButton("Abrir pasta")
        self.copy_btn = QPushButton("Copiar URL")
        self.redo_btn = QPushButton("Baixar novamente")
        self.clear_btn = QPushButton("Limpar histórico")
        for b in (self.open_btn, self.copy_btn, self.redo_btn):
            actions.addWidget(b)
        actions.addStretch(1)
        actions.addWidget(self.clear_btn)
        root.addLayout(actions)
        self.open_btn.clicked.connect(self._open_folder)
        self.copy_btn.clicked.connect(self._copy_url)
        self.redo_btn.clicked.connect(self._redownload)
        self.clear_btn.clicked.connect(self._clear)
        self.reload()

    def reload(self) -> None:
        self.model.set_entries(self.service.history(self.search.text().strip()))

    def _current(self):
        idx = self.table.currentIndex()
        return self.model.entry_at(idx.row()) if idx.isValid() else None

    def _open_folder(self) -> None:
        e = self._current()
        if not e:
            return
        folder = Path(e.file_paths[0]).parent if e.file_paths else self.service.download_dir
        if not folder.exists():
            show_error(self, f"A pasta não existe mais: {folder}")
            return
        open_in_file_manager(folder)

    def _copy_url(self) -> None:
        e = self._current()
        if e:
            QGuiApplication.clipboard().setText(e.url)

    def _redownload(self) -> None:
        e = self._current()
        if not e:
            return
        options = DownloadOptions.from_dict(e.options) if e.options else None
        self.runner.run(self.service.enqueue, e.url, options, force=True,
                        on_done=lambda t: QMessageBox.information(self, "Fila", f"Adicionado: {t.display_name}"),
                        on_error=lambda err: show_error(self, err))

    def _clear(self) -> None:
        if QMessageBox.question(self, "Limpar histórico", "Apagar todo o histórico de downloads? "
                                "(os arquivos baixados não serão removidos)") == QMessageBox.StandardButton.Yes:
            self.service.clear_history()
            self.reload()
