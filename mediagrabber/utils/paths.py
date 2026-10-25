"""Funções de caminhos: nomes seguros, verificação de permissões e espaço em disco."""
from __future__ import annotations

import os
import re
import shutil
import tempfile
import unicodedata
from pathlib import Path

from mediagrabber.core.errors import DiskFullError, FolderPermissionError

_FORBIDDEN = re.compile(r'[\x00-\x1f\x7f/\\:*?"<>|]')
MIN_FREE_BYTES = 50 * 1024 * 1024


def safe_filename(name: str | None, max_length: int = 120, fallback: str = "sem_nome") -> str:
    """Gera um nome de arquivo/pasta seguro (sem separadores, controles ou nomes reservados)."""
    text = unicodedata.normalize("NFC", str(name or ""))
    text = _FORBIDDEN.sub("_", text)
    text = re.sub(r"\s+", " ", text).strip(" .")
    if text in ("", ".", ".."):
        text = fallback
    encoded = text.encode("utf-8")
    if len(encoded) > max_length:
        text = encoded[:max_length].decode("utf-8", "ignore").rstrip(" .") or fallback
    return text


def is_within(base: Path, target: Path) -> bool:
    try:
        target.resolve().relative_to(base.resolve())
        return True
    except ValueError:
        return False


def ensure_writable_dir(path: Path) -> Path:
    """Cria a pasta se necessário e confirma que é possível gravar nela."""
    path = Path(path).expanduser()
    try:
        path.mkdir(parents=True, exist_ok=True)
    except PermissionError as exc:
        raise FolderPermissionError(detail=str(exc)) from exc
    except OSError as exc:
        raise FolderPermissionError(f"Não foi possível criar a pasta {path}: {exc.strerror}",
                                    detail=str(exc)) from exc
    if not path.is_dir():
        raise FolderPermissionError(f"O caminho {path} não é uma pasta.")
    try:
        with tempfile.NamedTemporaryFile(dir=path, prefix=".mg-write-test-"):
            pass
    except OSError as exc:
        raise FolderPermissionError(detail=str(exc)) from exc
    return path


def free_space(path: Path) -> int:
    p = Path(path)
    while not p.exists() and p != p.parent:
        p = p.parent
    return shutil.disk_usage(p).free


def check_free_space(path: Path, required_bytes: int | None = None) -> None:
    needed = max(MIN_FREE_BYTES, int((required_bytes or 0) * 1.1))
    available = free_space(path)
    if available < needed:
        raise DiskFullError(
            f"Espaço insuficiente em {path}: disponível {available // (1024 * 1024)} MB, "
            f"necessário cerca de {needed // (1024 * 1024)} MB.")


def restrict_permissions(path: Path, mode: int = 0o600) -> None:
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def open_in_file_manager(path: Path) -> bool:
    """Abre uma pasta no gerenciador de arquivos (xdg-open), sem shell."""
    import subprocess
    opener = shutil.which("xdg-open")
    if not opener or not Path(path).exists():
        return False
    subprocess.Popen([opener, str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
    return True
