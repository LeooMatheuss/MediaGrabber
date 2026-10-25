"""Aba principal: URL, opções, várias URLs, pasta de destino e lista de downloads."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QFileDialog, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
    QPlainTextEdit, QPushButton, QSplitter, QTableView, QVBoxLayout, QWidget,
)

from mediagrabber.core.errors import MediaGrabberError
from mediagrabber.core.models import DownloadTask, MediaInfo, TaskStatus
from mediagrabber.core.service import BatchResult, MediaGrabberService
from mediagrabber.ui.bridge import AsyncRunner
from mediagrabber.ui.models import ProgressDelegate, TaskTableModel
from mediagrabber.ui.widgets import OptionsWidget, show_error
from mediagrabber.utils.fmt import human_bytes, human_duration
from mediagrabber.utils.paths import ensure_writable_dir, open_in_file_manager


class DownloadsTab(QWidget):
    status_message = Signal(str)
    download_dir_changed = Signal()

    def __init__(self, service: MediaGrabberService, runner: AsyncRunner, parent: QWidget | None = None):
        super().__init__(parent)
        self.service = service
        self.runner = runner
        self.model = TaskTableModel(self)
        self._build()
        for task in service.queue.tasks():
            self.model.upsert(task)
        self._update_buttons()

    # ------------------------------------------------------------------ UI
    def _build(self) -> None:
        root = QVBoxLayout(self)

        single = QGroupBox("Novo download")
        sl = QVBoxLayout(single)
        row = QHBoxLayout()
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("Cole aqui a URL de um Reel, publicação, vídeo do YouTube, TikTok ou X…")
        self.url_edit.setClearButtonEnabled(True)
        self.url_edit.returnPressed.connect(self._download_now)
        self.analyze_btn = QPushButton("Analisar")
        self.analyze_btn.setToolTip("Consulta título, duração e qualidades disponíveis antes de baixar")
        self.download_btn = QPushButton("Baixar vídeo")
        self.download_btn.setObjectName("primary")
        self.queue_btn = QPushButton("Adicionar à fila")
        row.addWidget(self.url_edit, 1)
        for b in (self.analyze_btn, self.download_btn, self.queue_btn):
            row.addWidget(b)
        sl.addLayout(row)
        self.options = OptionsWidget(self.service.settings.default_options)
        sl.addWidget(self.options)
        self.info_label = QLabel("")
        self.info_label.setObjectName("info")
        self.info_label.setWordWrap(True)
        self.info_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        sl.addWidget(self.info_label)
        root.addWidget(single)

        dest = QHBoxLayout()
        dest.addWidget(QLabel("Pasta de destino:"))
        self.dest_label = QLabel()
        self.dest_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        dest.addWidget(self.dest_label, 1)
        self.choose_dir_btn = QPushButton("Selecionar pasta de destino")
        self.open_dir_btn = QPushButton("Abrir pasta de destino")
        dest.addWidget(self.choose_dir_btn)
        dest.addWidget(self.open_dir_btn)
        root.addLayout(dest)
        self.refresh_destination()

        splitter = QSplitter(Qt.Orientation.Vertical)
        batch = QGroupBox("Várias URLs (uma por linha — perfis e playlists são expandidos)")
        bl = QVBoxLayout(batch)
        self.batch_edit = QPlainTextEdit()
        self.batch_edit.setPlaceholderText("https://www.instagram.com/reel/…\nhttps://www.instagram.com/p/…\n"
                                           "https://youtu.be/…\nhttps://www.tiktok.com/@usuario/video/…")
        bl.addWidget(self.batch_edit)
        brow = QHBoxLayout()
        self.batch_btn = QPushButton("Adicionar todas à fila")
        self.batch_status = QLabel("")
        self.batch_status.setObjectName("hint")
        self.batch_status.setWordWrap(True)
        brow.addWidget(self.batch_btn)
        brow.addWidget(self.batch_status, 1)
        bl.addLayout(brow)
        splitter.addWidget(batch)

        queue_box = QGroupBox("Downloads")
        ql = QVBoxLayout(queue_box)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setItemDelegateForColumn(TaskTableModel.PROGRESS_COL, ProgressDelegate(self.table))
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col, width in ((1, 95), (2, 95), (3, 150), (4, 120), (5, 90), (6, 150), (7, 260)):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
            header.resizeSection(col, width)
        self.table.doubleClicked.connect(lambda _: self._open_selected_folder())
        ql.addWidget(self.table)
        actions = QHBoxLayout()
        self.cancel_btn = QPushButton("Cancelar")
        self.pause_btn = QPushButton("Pausar")
        self.resume_btn = QPushButton("Retomar")
        self.retry_btn = QPushButton("Repetir")
        self.remove_btn = QPushButton("Remover da lista")
        self.open_task_btn = QPushButton("Abrir pasta")
        self.clear_btn = QPushButton("Limpar finalizados")
        self.pause_queue_btn = QPushButton("Pausar fila")
        self.pause_queue_btn.setCheckable(True)
        for b in (self.cancel_btn, self.pause_btn, self.resume_btn, self.retry_btn, self.remove_btn,
                  self.open_task_btn):
            actions.addWidget(b)
        actions.addStretch(1)
        actions.addWidget(self.clear_btn)
        actions.addWidget(self.pause_queue_btn)
        ql.addLayout(actions)
        splitter.addWidget(queue_box)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        splitter.setSizes([140, 420])
        root.addWidget(splitter, 1)

        self.analyze_btn.clicked.connect(self._analyze)
        self.download_btn.clicked.connect(self._download_now)
        self.queue_btn.clicked.connect(self._add_to_queue)
        self.batch_btn.clicked.connect(self._add_batch)
        self.choose_dir_btn.clicked.connect(self._choose_dir)
        self.open_dir_btn.clicked.connect(lambda: self._open_folder(self.service.download_dir))
        self.cancel_btn.clicked.connect(lambda: self._for_selected(self.service.cancel))
        self.pause_btn.clicked.connect(lambda: self._for_selected(self.service.pause))
        self.resume_btn.clicked.connect(lambda: self._for_selected(self.service.resume))
        self.retry_btn.clicked.connect(lambda: self._for_selected(self.service.retry))
        self.remove_btn.clicked.connect(self._remove_selected)
        self.open_task_btn.clicked.connect(self._open_selected_folder)
        self.clear_btn.clicked.connect(self._clear_finished)
        self.pause_queue_btn.toggled.connect(self._toggle_queue)
        self.table.selectionModel().selectionChanged.connect(lambda *_: self._update_buttons())
        self.url_edit.textChanged.connect(lambda _: self._reset_analysis())

    # -------------------------------------------------------------- eventos
    def on_task_event(self, event: str, task: DownloadTask) -> None:
        if event == "removed":
            self.model.remove(task.id)
        else:
            self.model.upsert(task)
            if event == "updated" and task.status == TaskStatus.ERROR:
                self.status_message.emit(f"Erro: {task.display_name} — {task.error_message}")
            elif event == "updated" and task.status == TaskStatus.COMPLETED:
                self.status_message.emit(f"Concluído: {task.display_name}")
        self._update_buttons()

    def refresh_destination(self) -> None:
        self.dest_label.setText(str(self.service.download_dir))
        self.options.set_options(self.service.settings.default_options)

    def _selected_tasks(self) -> list[DownloadTask]:
        rows = {i.row() for i in self.table.selectionModel().selectedRows()}
        return [t for r in sorted(rows) if (t := self.model.task_at(r))]

    def _update_buttons(self) -> None:
        sel = self._selected_tasks()
        st = {t.status for t in sel}
        self.cancel_btn.setEnabled(any(not s.is_terminal for s in st))
        self.pause_btn.setEnabled(any(s.is_active or s == TaskStatus.WAITING for s in st))
        self.resume_btn.setEnabled(TaskStatus.PAUSED in st)
        self.retry_btn.setEnabled(bool(st & {TaskStatus.ERROR, TaskStatus.CANCELLED}))
        self.remove_btn.setEnabled(bool(sel) and all(not s.is_active for s in st))
        self.open_task_btn.setEnabled(len(sel) == 1)

    def _set_busy(self, busy: bool) -> None:
        for b in (self.analyze_btn, self.download_btn, self.queue_btn):
            b.setEnabled(not busy)

    def _reset_analysis(self) -> None:
        self.info_label.setText("")
        self.options.set_available_heights([])

    # -------------------------------------------------------------- ações
    def _analyze(self) -> None:
        url = self.url_edit.text().strip()
        if not url:
            show_error(self, "Informe uma URL para analisar.")
            return
        self._set_busy(True)
        self.info_label.setText("Analisando…")
        self.runner.run(self.service.analyze, url, on_done=self._analysis_done, on_error=self._analysis_failed)

    def _analysis_done(self, info: MediaInfo) -> None:
        self._set_busy(False)
        parts = [f"<b>{info.title or 'Sem título'}</b>"]
        if info.uploader:
            parts.append(f"Autor: {info.uploader}")
        if info.duration:
            parts.append(f"Duração: {human_duration(info.duration)}")
        if info.is_collection:
            parts.append(f"{info.kind.label} com {len(info.entries)} item(ns) listados" if info.entries
                         else f"{info.kind.label}: use 'Adicionar à fila' pela área de várias URLs")
        if info.heights:
            parts.append("Qualidades: " + ", ".join(f"{h}p" for h in info.heights[:8]))
        if info.filesize_approx:
            parts.append(f"Tamanho máx. aprox.: {human_bytes(info.filesize_approx)}")
        if not info.has_audio:
            parts.append("Sem trilha de áudio")
        self.info_label.setText(" · ".join(parts))
        self.options.set_available_heights(info.heights)

    def _analysis_failed(self, err: MediaGrabberError) -> None:
        self._set_busy(False)
        self.info_label.setText(f"<span style='color:#c62828'>{err.user_message}</span>")

    def _enqueue_single(self, start_now: bool) -> None:
        url = self.url_edit.text().strip()
        if not url:
            show_error(self, "Informe uma URL.")
            return
        options = self.options.options()
        self._set_busy(True)

        def job():
            classified = self.service.classify(url)
            if classified.kind.is_collection:
                return self.service.enqueue_many(url, options)
            return self.service.enqueue(url, options)

        def done(result) -> None:
            self._set_busy(False)
            self.url_edit.clear()
            if isinstance(result, BatchResult):
                self._show_batch_result(result)
            else:
                self.status_message.emit(f"Adicionado à fila: {result.display_name}")
            if start_now and self.pause_queue_btn.isChecked():
                self.pause_queue_btn.setChecked(False)

        def failed(err: MediaGrabberError) -> None:
            self._set_busy(False)
            if err.code.value == "duplicate" and QMessageBox.question(
                    self, "Link duplicado", f"{err.user_message}\n\nDeseja baixar novamente mesmo assim?") \
                    == QMessageBox.StandardButton.Yes:
                self.runner.run(self.service.enqueue, url, options, force=True, on_done=done,
                                on_error=lambda e: show_error(self, e))
                return
            show_error(self, err, "Não foi possível adicionar")

        self.status_message.emit("Processando link…")
        self.runner.run(job, on_done=done, on_error=failed)

    def _download_now(self) -> None:
        self._enqueue_single(start_now=True)

    def _add_to_queue(self) -> None:
        self._enqueue_single(start_now=False)

    def _add_batch(self) -> None:
        text = self.batch_edit.toPlainText()
        if not text.strip():
            show_error(self, "Cole uma ou mais URLs na área de várias URLs.")
            return
        self.batch_btn.setEnabled(False)
        self.batch_status.setText("Processando URLs…")

        def done(result: BatchResult) -> None:
            self.batch_btn.setEnabled(True)
            failed = {u for u, _ in result.errors}
            self.batch_edit.setPlainText("\n".join(failed))   # mantém apenas as que falharam
            self._show_batch_result(result)

        def failed(err: MediaGrabberError) -> None:
            self.batch_btn.setEnabled(True)
            self.batch_status.setText("")
            show_error(self, err)

        self.runner.run(self.service.enqueue_many, text, self.options.options(), on_done=done, on_error=failed)

    def _show_batch_result(self, result: BatchResult) -> None:
        summary = f"{len(result.added)} adicionada(s) à fila"
        if result.collections:
            summary += " · " + " · ".join(result.collections)
        if result.errors:
            summary += f" · {len(result.errors)} com problema"
        self.batch_status.setText(summary)
        self.status_message.emit(summary)
        if result.errors:
            details = "\n".join(f"• {u}\n   {m}" for u, m in result.errors[:30])
            QMessageBox.information(self, "Algumas URLs não foram adicionadas", details)

    def _for_selected(self, action) -> None:
        for task in self._selected_tasks():
            action(task.id)
        self._update_buttons()

    def _remove_selected(self) -> None:
        for task in self._selected_tasks():
            self.service.remove(task.id)

    def _clear_finished(self) -> None:
        n = self.service.queue.clear_finished()
        self.status_message.emit(f"{n} item(ns) removidos da lista (o histórico foi mantido).")

    def _toggle_queue(self, paused: bool) -> None:
        if paused:
            self.service.queue.pause_all()
            self.pause_queue_btn.setText("Retomar fila")
            self.status_message.emit("Fila pausada: nenhum novo download será iniciado.")
        else:
            self.service.queue.resume_all()
            self.pause_queue_btn.setText("Pausar fila")
            self.status_message.emit("Fila retomada.")

    def _choose_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Selecionar pasta de destino", str(self.service.download_dir))
        if not path:
            return
        try:
            ensure_writable_dir(Path(path))
        except MediaGrabberError as err:
            show_error(self, err)
            return
        settings = self.service.settings
        settings.download_dir = path
        self.service.update_settings(settings)
        self.refresh_destination()
        self.download_dir_changed.emit()

    def _open_selected_folder(self) -> None:
        sel = self._selected_tasks()
        if sel:
            self._open_folder(self.service.task_folder(sel[0]))

    def _open_folder(self, path: Path) -> None:
        target = path
        while not target.exists() and target != target.parent:
            target = target.parent
        if not open_in_file_manager(target):
            show_error(self, f"Não foi possível abrir a pasta {path} (xdg-open indisponível?).")
