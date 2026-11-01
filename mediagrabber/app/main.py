"""Ponto de entrada da aplicação."""
from __future__ import annotations

import argparse
import logging
import sys

from mediagrabber import APP_ID, APP_NAME, __version__
from mediagrabber.app.config import AppPaths
from mediagrabber.app.logging_setup import setup_logging

log = logging.getLogger(__name__)


def build_service(paths: AppPaths):
    from mediagrabber.core.service import MediaGrabberService
    from mediagrabber.storage.database import Database
    from mediagrabber.storage.settings import SettingsStore

    paths.ensure()
    store = SettingsStore(paths.settings_file, paths.default_download_dir)
    return MediaGrabberService(store, Database(paths.database_file))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog=APP_ID, description=f"{APP_NAME} — download de vídeos")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    parser.add_argument("--debug", action="store_true", help="registra detalhes adicionais no log")
    parser.add_argument("--check", action="store_true",
                        help="verifica dependências (FFmpeg, yt-dlp, runtime JS) e sai")
    args = parser.parse_args(argv)

    paths = AppPaths.default()
    paths.ensure()
    setup_logging(paths.log_file, logging.DEBUG if args.debug else logging.INFO)
    log.info("Iniciando %s %s", APP_NAME, __version__)

    if args.check:
        return run_check(paths)

    from PySide6.QtWidgets import QApplication, QMessageBox

    from mediagrabber.ui.main_window import MainWindow
    from mediagrabber.ui.styles import STYLESHEET

    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName(APP_ID)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLESHEET)

    from PySide6.QtGui import QIcon
    from pathlib import Path

    icon = Path(__file__).resolve().parent.parent / "assets" / "icon-256.png"
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    try:
        service = build_service(paths)
    except Exception as exc:  # noqa: BLE001
        log.exception("Falha ao inicializar")
        QMessageBox.critical(None, APP_NAME, f"Não foi possível iniciar a aplicação:\n{exc}\n\n"
                                             f"Detalhes em {paths.log_file}")
        return 1
    window = MainWindow(service, paths.log_dir)
    window.show()
    service.start()
    code = app.exec()
    log.info("Encerrando %s", APP_NAME)
    return code


def run_check(paths: AppPaths) -> int:
    from mediagrabber.download.engine import detect_js_runtimes
    from mediagrabber.utils.ffmpeg import detect_ffmpeg

    ok = True
    ff = detect_ffmpeg()
    print(f"FFmpeg: {ff.description}")
    ok &= ff.available
    try:
        from yt_dlp.version import __version__ as ytv
        print(f"yt-dlp: {ytv}")
    except ImportError:
        print("yt-dlp: NÃO INSTALADO (pip install -r requirements.txt)")
        ok = False
    try:
        import PySide6
        print(f"PySide6: {PySide6.__version__}")
    except ImportError:
        print("PySide6: NÃO INSTALADO")
        ok = False
    rt = detect_js_runtimes()
    print(f"Runtime JS (necessário para YouTube): {', '.join(rt) if rt else 'nenhum — sudo apt install nodejs'}")
    print(f"Configurações: {paths.settings_file}")
    print(f"Banco de dados: {paths.database_file}")
    print(f"Logs: {paths.log_file}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
