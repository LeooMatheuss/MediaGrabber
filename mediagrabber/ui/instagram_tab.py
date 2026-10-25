"""Aba do Instagram: processamento de perfil público e relatórios."""
from __future__ import annotations

import threading

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton,
    QSplitter, QVBoxLayout, QWidget,
)

from mediagrabber.core.errors import MediaGrabberError
from mediagrabber.core.models import ProfileReport
from mediagrabber.core.service import MediaGrabberService
from mediagrabber.ui.bridge import AsyncRunner
from mediagrabber.ui.widgets import OptionsWidget, show_error

HELP_TEXT = (
    "Reels e vídeos de publicações podem ser baixados pela aba Downloads (um link ou vários). "
    "Aqui você informa um <b>perfil público</b>: a aplicação tenta listar as publicações acessíveis, "
    "envia os vídeos para a fila (salvos em Instagram/&lt;perfil&gt;/) e gera um relatório. "
    "O Instagram frequentemente exige login para listar perfis; nesse caso configure uma sessão "
    "autorizada (arquivo de cookies do seu navegador) em <i>Configurações</i>. "
    "Perfis privados, CAPTCHAs e limites de acesso <b>não</b> são contornados."
)


class InstagramTab(QWidget):
    status_message = Signal(str)

    def __init__(self, service: MediaGrabberService, runner: AsyncRunner, parent: QWidget | None = None):
        super().__init__(parent)
        self.service = service
        self.runner = runner
        self._cancel: threading.Event | None = None
        self._current_run: int | None = None
        self._build()
        self.reload_runs()
        self._timer = QTimer(self)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self._refresh_current)
        self._timer.start()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        hint = QLabel(HELP_TEXT)
        hint.setWordWrap(True)
        hint.setObjectName("hint")
        root.addWidget(hint)

        box = QGroupBox("Processar perfil público")
        bl = QVBoxLayout(box)
        row = QHBoxLayout()
        self.profile_edit = QLineEdit()
        self.profile_edit.setPlaceholderText("https://www.instagram.com/nome_do_perfil/")
        self.profile_edit.setClearButtonEnabled(True)
        self.process_btn = QPushButton("Processar perfil")
        self.process_btn.setObjectName("primary")
        self.stop_btn = QPushButton("Interromper listagem")
        self.stop_btn.setEnabled(False)
        row.addWidget(self.profile_edit, 1)
        row.addWidget(self.process_btn)
        row.addWidget(self.stop_btn)
        bl.addLayout(row)
        self.options = OptionsWidget(self.service.settings.default_options)
        bl.addWidget(self.options)
        self.session_label = QLabel()
        self.session_label.setObjectName("hint")
        bl.addWidget(self.session_label)
        root.addWidget(box)

        splitter = QSplitter()
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(QLabel("Execuções anteriores"))
        self.runs_list = QListWidget()
        ll.addWidget(self.runs_list, 1)
        lrow = QHBoxLayout()
        self.refresh_btn = QPushButton("Atualizar")
        self.resume_btn = QPushButton("Retomar")
        self.resume_btn.setToolTip("Reenvia itens que falharam ou foram interrompidos e continua a listagem, "
                                   "se ela parou no meio")
        lrow.addWidget(self.refresh_btn)
        lrow.addWidget(self.resume_btn)
        ll.addLayout(lrow)
        splitter.addWidget(left)
        self.report_view = QPlainTextEdit()
        self.report_view.setReadOnly(True)
        self.report_view.setPlaceholderText("O relatório do perfil aparecerá aqui.")
        splitter.addWidget(self.report_view)
        splitter.setSizes([260, 700])
        root.addWidget(splitter, 1)

        self.process_btn.clicked.connect(self._process)
        self.profile_edit.returnPressed.connect(self._process)
        self.stop_btn.clicked.connect(self._stop)
        self.refresh_btn.clicked.connect(self.reload_runs)
        self.resume_btn.clicked.connect(self._resume)
        self.runs_list.currentItemChanged.connect(self._select_run)
        self.refresh_session()

    def refresh_session(self) -> None:
        self.session_label.setText(f"Sessão: {self.service.session_description()}")
        self.options.set_options(self.service.settings.default_options)

    def _set_running(self, running: bool) -> None:
        self.process_btn.setEnabled(not running)
        self.resume_btn.setEnabled(not running)
        self.stop_btn.setEnabled(running)

    def _process(self) -> None:
        url = self.profile_edit.text().strip()
        if not url:
            show_error(self, "Informe a URL de um perfil do Instagram.")
            return
        self._cancel = threading.Event()
        self._set_running(True)
        self.report_view.setPlainText("Listando publicações do perfil… (há uma pausa entre as páginas para "
                                      "respeitar os limites do Instagram)")
        self.runner.run(self.service.process_instagram_profile, url, self.options.options(), cancel=self._cancel,
                        on_done=self._done, on_error=self._failed)

    def _resume(self) -> None:
        item = self.runs_list.currentItem()
        if not item:
            show_error(self, "Selecione uma execução anterior para retomar.")
            return
        self._cancel = threading.Event()
        self._set_running(True)
        self.runner.run(self.service.resume_profile, item.data(256), self.options.options(), cancel=self._cancel,
                        on_done=self._done, on_error=self._failed)

    def _stop(self) -> None:
        if self._cancel:
            self._cancel.set()
        self.stop_btn.setEnabled(False)

    def _done(self, report: ProfileReport) -> None:
        self._set_running(False)
        self._current_run = report.run_id
        self.report_view.setPlainText(report.as_text())
        self.status_message.emit(f"Perfil @{report.username}: {report.queued} vídeo(s) na fila")
        self.reload_runs(select=report.run_id)

    def _failed(self, err: MediaGrabberError) -> None:
        self._set_running(False)
        self.report_view.setPlainText(f"Falha: {err.user_message}")
        show_error(self, err, "Instagram")

    def reload_runs(self, select: int | None = None) -> None:
        select = select or self._current_run
        self.runs_list.blockSignals(True)
        self.runs_list.clear()
        for report in self.service.profile_runs():
            item = QListWidgetItem(f"@{report.username} — {report.status} "
                                   f"({report.completed}/{report.videos_found} vídeos)")
            item.setData(256, report.run_id)
            self.runs_list.addItem(item)
            if report.run_id == select:
                self.runs_list.setCurrentItem(item)
        self.runs_list.blockSignals(False)

    def _select_run(self, item: QListWidgetItem | None, _prev=None) -> None:
        if item:
            self._current_run = item.data(256)
            self._refresh_current()

    def _refresh_current(self) -> None:
        if self._current_run is None or not self.isVisible() or self.stop_btn.isEnabled():
            return
        try:
            self.report_view.setPlainText(self.service.profile_report(self._current_run).as_text())
        except MediaGrabberError:
            self._current_run = None
