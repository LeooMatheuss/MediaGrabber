"""Aba de configurações: pasta, fila, padrões, sessão autorizada e diagnóstico."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from mediagrabber import __version__
from mediagrabber.core.errors import MediaGrabberError
from mediagrabber.core.service import MediaGrabberService
from mediagrabber.download.engine import detect_js_runtimes
from mediagrabber.storage.settings import SUPPORTED_BROWSERS
from mediagrabber.ui.widgets import OptionsWidget, show_error
from mediagrabber.utils.paths import ensure_writable_dir, open_in_file_manager

SESSION_HELP = (
    "Opcional. Necessário apenas para conteúdo que a plataforma só mostra a usuários conectados "
    "(ex.: listar perfis do Instagram). <b>A aplicação nunca pede sua senha.</b> Use um arquivo "
    "cookies.txt (formato Netscape) exportado da <i>sua própria</i> sessão do navegador com uma extensão "
    "como \"Get cookies.txt LOCALLY\", ou leia os cookies diretamente de um navegador instalado. "
    "O conteúdo dos cookies não é copiado nem registrado em logs; apenas o caminho do arquivo é salvo "
    "e a permissão do arquivo é restringida a 0600."
)


class SettingsTab(QWidget):
    settings_saved = Signal()

    def __init__(self, service: MediaGrabberService, log_dir: Path, parent: QWidget | None = None):
        super().__init__(parent)
        self.service = service
        self.log_dir = log_dir
        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        root = QVBoxLayout(body)

        general = QGroupBox("Downloads")
        gf = QFormLayout(general)
        dir_row = QHBoxLayout()
        self.dir_edit = QLineEdit()
        browse = QPushButton("Selecionar…")
        browse.clicked.connect(self._browse_dir)
        dir_row.addWidget(self.dir_edit, 1)
        dir_row.addWidget(browse)
        gf.addRow("Pasta de destino:", dir_row)
        self.options = OptionsWidget(service.settings.default_options)
        gf.addRow("Opções padrão:", self.options)
        self.concurrent = QSpinBox()
        self.concurrent.setRange(1, 8)
        gf.addRow("Downloads simultâneos:", self.concurrent)
        self.attempts = QSpinBox()
        self.attempts.setRange(1, 10)
        gf.addRow("Tentativas por download:", self.attempts)
        self.retry_delay = QSpinBox()
        self.retry_delay.setRange(1, 600)
        self.retry_delay.setSuffix(" s")
        gf.addRow("Intervalo entre tentativas:", self.retry_delay)
        self.embed_metadata = QCheckBox("Gravar metadados (título, autor, data) no arquivo")
        self.skip_done = QCheckBox("Ignorar links já baixados anteriormente")
        self.overwrite = QCheckBox("Sobrescrever arquivos existentes")
        for w in (self.embed_metadata, self.skip_done, self.overwrite):
            gf.addRow("", w)
        root.addWidget(general)

        platforms = QGroupBox("Plataformas")
        pf = QFormLayout(platforms)
        self.ig_limit = QSpinBox()
        self.ig_limit.setRange(1, 1000)
        pf.addRow("Instagram — máx. publicações por perfil:", self.ig_limit)
        self.ig_delay = QDoubleSpinBox()
        self.ig_delay.setRange(0.5, 30.0)
        self.ig_delay.setSuffix(" s")
        pf.addRow("Instagram — pausa entre páginas:", self.ig_delay)
        self.pl_limit = QSpinBox()
        self.pl_limit.setRange(1, 5000)
        pf.addRow("YouTube/TikTok — máx. itens por playlist/perfil:", self.pl_limit)
        root.addWidget(platforms)

        session = QGroupBox("Sessão autorizada (cookies)")
        sv = QVBoxLayout(session)
        help_label = QLabel(SESSION_HELP)
        help_label.setWordWrap(True)
        help_label.setObjectName("hint")
        sv.addWidget(help_label)
        sf = QFormLayout()
        cookie_row = QHBoxLayout()
        self.cookies_edit = QLineEdit()
        self.cookies_edit.setPlaceholderText("Nenhum arquivo selecionado")
        pick = QPushButton("Selecionar…")
        pick.clicked.connect(self._browse_cookies)
        clear = QPushButton("Remover")
        clear.clicked.connect(self.cookies_edit.clear)
        cookie_row.addWidget(self.cookies_edit, 1)
        cookie_row.addWidget(pick)
        cookie_row.addWidget(clear)
        sf.addRow("Arquivo cookies.txt:", cookie_row)
        self.browser = QComboBox()
        self.browser.addItem("Não usar", None)
        for b in SUPPORTED_BROWSERS:
            self.browser.addItem(b.capitalize(), b)
        sf.addRow("Ou cookies do navegador:", self.browser)
        sv.addLayout(sf)
        root.addWidget(session)

        diag = QGroupBox("Diagnóstico")
        df = QFormLayout(diag)
        df.addRow("MediaGrabber:", QLabel(__version__))
        try:
            from yt_dlp.version import __version__ as ytv
        except ImportError:
            ytv = "não instalado"
        df.addRow("yt-dlp:", QLabel(ytv))
        ff = QLabel(service.ffmpeg.description)
        if not service.ffmpeg.available:
            ff.setObjectName("error")
        df.addRow("FFmpeg:", ff)
        runtimes = detect_js_runtimes()
        df.addRow("Runtime JavaScript (YouTube):", QLabel(", ".join(runtimes) if runtimes else
                                                         "nenhum — instale nodejs ou deno para o YouTube"))
        logs = QPushButton("Abrir pasta de logs")
        logs.clicked.connect(lambda: open_in_file_manager(self.log_dir))
        df.addRow("Logs:", logs)
        root.addWidget(diag)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.revert_btn = QPushButton("Descartar alterações")
        self.save_btn = QPushButton("Salvar configurações")
        self.save_btn.setObjectName("primary")
        buttons.addWidget(self.revert_btn)
        buttons.addWidget(self.save_btn)
        root.addLayout(buttons)
        root.addStretch(1)
        self.revert_btn.clicked.connect(self.load)
        self.save_btn.clicked.connect(self.save)
        self.load()

    def load(self) -> None:
        s = self.service.settings
        self.dir_edit.setText(s.download_dir)
        self.options.set_options(s.default_options)
        self.concurrent.setValue(s.max_concurrent)
        self.attempts.setValue(s.max_attempts)
        self.retry_delay.setValue(s.retry_delay_seconds)
        self.embed_metadata.setChecked(s.embed_metadata)
        self.skip_done.setChecked(s.skip_already_downloaded)
        self.overwrite.setChecked(s.overwrite_existing)
        self.ig_limit.setValue(s.instagram_profile_limit)
        self.ig_delay.setValue(s.instagram_request_delay)
        self.pl_limit.setValue(s.youtube_playlist_limit)
        self.cookies_edit.setText(s.cookies_file or "")
        self.browser.setCurrentIndex(max(self.browser.findData(s.cookies_browser), 0))

    def save(self) -> None:
        s = self.service.settings
        directory = Path(self.dir_edit.text().strip() or s.download_dir).expanduser()
        try:
            ensure_writable_dir(directory)
        except MediaGrabberError as err:
            show_error(self, err)
            return
        if self.overwrite.isChecked() and not s.overwrite_existing and QMessageBox.question(
                self, "Sobrescrever arquivos",
                "Com esta opção, arquivos com o mesmo nome serão substituídos sem perguntar. Continuar?") \
                != QMessageBox.StandardButton.Yes:
            self.overwrite.setChecked(False)
        cookies = self.cookies_edit.text().strip() or None
        warning = None
        if cookies:
            try:
                warning = self.service.secure_cookies_file(Path(cookies).expanduser())
            except MediaGrabberError as err:
                show_error(self, err)
                return
        s.download_dir = str(directory)
        s.default_options = self.options.options()
        s.max_concurrent = self.concurrent.value()
        s.max_attempts = self.attempts.value()
        s.retry_delay_seconds = self.retry_delay.value()
        s.embed_metadata = self.embed_metadata.isChecked()
        s.skip_already_downloaded = self.skip_done.isChecked()
        s.overwrite_existing = self.overwrite.isChecked()
        s.instagram_profile_limit = self.ig_limit.value()
        s.instagram_request_delay = self.ig_delay.value()
        s.youtube_playlist_limit = self.pl_limit.value()
        s.cookies_file = cookies
        s.cookies_browser = self.browser.currentData()
        self.service.update_settings(s)
        self.settings_saved.emit()
        QMessageBox.information(self, "Configurações", "Configurações salvas." + (f"\n\n{warning}" if warning else ""))

    def _browse_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Pasta de destino", self.dir_edit.text())
        if path:
            self.dir_edit.setText(path)

    def _browse_cookies(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Arquivo de cookies (formato Netscape)", str(Path.home()),
                                              "Cookies (*.txt);;Todos os arquivos (*)")
        if path:
            self.cookies_edit.setText(path)
