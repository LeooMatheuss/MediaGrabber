"""Componentes reutilizáveis da interface."""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QMessageBox, QWidget

from mediagrabber.core.errors import MediaGrabberError
from mediagrabber.core.models import AUDIO_FORMATS, QUALITY_CHOICES, VIDEO_CONTAINERS, DownloadOptions


class OptionsWidget(QWidget):
    """Qualidade, formato e extração de áudio."""

    def __init__(self, options: DownloadOptions, parent: QWidget | None = None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.quality = QComboBox()
        self.container = QComboBox()
        self.container.addItems(VIDEO_CONTAINERS)
        self.audio_only = QCheckBox("Somente áudio")
        self.audio_format = QComboBox()
        self.audio_format.addItems(AUDIO_FORMATS)
        self.set_available_heights([])
        for label, w in (("Qualidade:", self.quality), ("Formato:", self.container)):
            layout.addWidget(QLabel(label))
            layout.addWidget(w)
        layout.addSpacing(12)
        layout.addWidget(self.audio_only)
        layout.addWidget(self.audio_format)
        layout.addStretch(1)
        self.audio_only.toggled.connect(self._sync)
        self.set_options(options)

    def set_available_heights(self, heights: list[int]) -> None:
        """Limita as opções de qualidade às resoluções realmente disponíveis (após 'Analisar')."""
        current = self.quality.currentData() or "best"
        self.quality.clear()
        self.quality.addItem("Melhor disponível", "best")
        choices = [str(h) for h in heights] if heights else [q for q in QUALITY_CHOICES if q != "best"]
        for q in choices:
            if q in QUALITY_CHOICES:
                self.quality.addItem(f"{q}p", q)
            else:
                self.quality.addItem(f"até {q}p", q)
        idx = self.quality.findData(current)
        self.quality.setCurrentIndex(max(idx, 0))

    def _sync(self) -> None:
        audio = self.audio_only.isChecked()
        self.quality.setEnabled(not audio)
        self.container.setEnabled(not audio)
        self.audio_format.setEnabled(audio)

    def set_options(self, options: DownloadOptions) -> None:
        self.quality.setCurrentIndex(max(self.quality.findData(options.quality), 0))
        self.container.setCurrentText(options.container)
        self.audio_only.setChecked(options.audio_only)
        self.audio_format.setCurrentText(options.audio_format)
        self._sync()

    def options(self) -> DownloadOptions:
        quality = self.quality.currentData() or "best"
        if quality not in QUALITY_CHOICES:
            # resolução específica (ex.: 1600) — usa a opção padrão mais próxima acima
            quality = next((q for q in reversed(QUALITY_CHOICES[1:]) if int(q) >= int(quality)), "best")
        return DownloadOptions(quality=quality, container=self.container.currentText(),
                               audio_only=self.audio_only.isChecked(), audio_format=self.audio_format.currentText())


def show_error(parent: QWidget, error: MediaGrabberError | str, title: str = "Erro") -> None:
    message = error.user_message if isinstance(error, MediaGrabberError) else str(error)
    QMessageBox.warning(parent, title, message)
