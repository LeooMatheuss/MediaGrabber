"""Janela principal."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Slot
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QLabel, QMainWindow, QMessageBox, QTabWidget

from mediagrabber import APP_NAME, __version__
from mediagrabber.core.models import DownloadTask, TaskStatus
from mediagrabber.core.service import MediaGrabberService
from mediagrabber.ui.bridge import AsyncRunner, TaskEvents
from mediagrabber.ui.downloads_tab import DownloadsTab
from mediagrabber.ui.history_tab import HistoryTab
from mediagrabber.ui.instagram_tab import InstagramTab
from mediagrabber.ui.settings_tab import SettingsTab


class MainWindow(QMainWindow):
    def __init__(self, service: MediaGrabberService, log_dir: Path):
        super().__init__()
        self.service = service
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.resize(1180, 760)
        self.setMinimumSize(820, 560)
        self.runner = AsyncRunner(self)

        self.tabs = QTabWidget()
        self.downloads = DownloadsTab(service, self.runner)
        self.instagram = InstagramTab(service, self.runner)
        self.history = HistoryTab(service, self.runner)
        self.settings = SettingsTab(service, log_dir)
        self.tabs.addTab(self.downloads, "Downloads")
        self.tabs.addTab(self.instagram, "Instagram — perfis")
        self.tabs.addTab(self.history, "Histórico")
        self.tabs.addTab(self.settings, "Configurações")
        self.setCentralWidget(self.tabs)

        self.counter = QLabel()
        self.statusBar().addPermanentWidget(self.counter)
        for tab in (self.downloads, self.instagram):
            tab.status_message.connect(lambda msg: self.statusBar().showMessage(msg, 8000))
        self.settings.settings_saved.connect(self._settings_saved)
        self.downloads.download_dir_changed.connect(self.settings.load)
        self.tabs.currentChanged.connect(self._tab_changed)

        # eventos da fila chegam de threads de trabalho; o sinal os entrega na thread da interface
        self.events = TaskEvents(self)
        self.events.task_event.connect(self._on_task_event)
        service.queue.subscribe(self.events)
        self._update_counter()
        if not service.ffmpeg.available:
            self.statusBar().showMessage(
                "FFmpeg não encontrado: extração de áudio e mescla de alta qualidade estão desativadas. "
                "Instale com: sudo apt install ffmpeg", 20000)

    @Slot(str, object)
    def _on_task_event(self, event: str, task: DownloadTask) -> None:
        self.downloads.on_task_event(event, task)
        if task.status.is_terminal and self.tabs.currentWidget() is self.history:
            self.history.reload()
        self._update_counter()

    def _update_counter(self) -> None:
        tasks = self.service.queue.tasks()
        active = sum(1 for t in tasks if t.status.is_active)
        waiting = sum(1 for t in tasks if t.status == TaskStatus.WAITING)
        done = sum(1 for t in tasks if t.status == TaskStatus.COMPLETED)
        failed = sum(1 for t in tasks if t.status == TaskStatus.ERROR)
        self.counter.setText(f"Baixando: {active} · Aguardando: {waiting} · Concluídos: {done} · Erros: {failed}")

    def _tab_changed(self, _index: int) -> None:
        if self.tabs.currentWidget() is self.history:
            self.history.reload()
        elif self.tabs.currentWidget() is self.instagram:
            self.instagram.reload_runs()

    def _settings_saved(self) -> None:
        self.downloads.refresh_destination()
        self.instagram.refresh_session()

    def closeEvent(self, event: QCloseEvent) -> None:
        active = [t for t in self.service.queue.tasks() if t.status.is_active]
        if active and QMessageBox.question(
                self, "Sair", f"Há {len(active)} download(s) em andamento. Eles serão interrompidos e "
                "retomados na próxima abertura. Deseja sair?") != QMessageBox.StandardButton.Yes:
            event.ignore()
            return
        self.service.shutdown()
        self.runner.pool.clear()
        event.accept()
