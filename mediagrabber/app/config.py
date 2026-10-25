"""Diretórios da aplicação seguindo a especificação XDG (Linux)."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from mediagrabber import APP_ID, APP_NAME


def _xdg(var: str, default: str) -> Path:
    value = os.environ.get(var, "").strip()
    return Path(value) if value and os.path.isabs(value) else Path.home() / default


def xdg_download_dir() -> Path:
    """Lê XDG_DOWNLOAD_DIR de ~/.config/user-dirs.dirs (pasta Downloads localizada, ex.: 'Transferências')."""
    env = os.environ.get("XDG_DOWNLOAD_DIR")
    if env:
        return Path(os.path.expandvars(env)).expanduser()
    cfg = _xdg("XDG_CONFIG_HOME", ".config") / "user-dirs.dirs"
    try:
        for line in cfg.read_text(encoding="utf-8").splitlines():
            m = re.match(r'\s*XDG_DOWNLOAD_DIR\s*=\s*"(.*)"\s*$', line)
            if m:
                return Path(m.group(1).replace("$HOME", str(Path.home())))
    except OSError:
        pass
    return Path.home() / "Downloads"


@dataclass(frozen=True)
class AppPaths:
    config_dir: Path
    data_dir: Path
    log_dir: Path
    default_download_dir: Path

    @property
    def settings_file(self) -> Path:
        return self.config_dir / "settings.json"

    @property
    def database_file(self) -> Path:
        return self.data_dir / "mediagrabber.db"

    @property
    def log_file(self) -> Path:
        return self.log_dir / "mediagrabber.log"

    @classmethod
    def default(cls) -> AppPaths:
        # MEDIAGRABBER_HOME permite modo portátil/testes: tudo dentro de uma única pasta.
        home = os.environ.get("MEDIAGRABBER_HOME")
        if home:
            base = Path(home).expanduser()
            return cls(base / "config", base / "data", base / "logs", base / "downloads")
        return cls(
            _xdg("XDG_CONFIG_HOME", ".config") / APP_ID,
            _xdg("XDG_DATA_HOME", ".local/share") / APP_ID,
            _xdg("XDG_STATE_HOME", ".local/state") / APP_ID / "logs",
            xdg_download_dir() / APP_NAME,
        )

    def ensure(self) -> None:
        for d in (self.config_dir, self.data_dir, self.log_dir):
            d.mkdir(parents=True, exist_ok=True)
            os.chmod(d, 0o700)
