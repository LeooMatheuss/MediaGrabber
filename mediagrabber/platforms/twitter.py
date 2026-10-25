"""Adaptador do X (antigo Twitter): vídeos de publicações individuais."""
from __future__ import annotations

from mediagrabber.core.errors import MediaGrabberError, NoVideoError
from mediagrabber.core.models import ClassifiedURL, ContentKind, Platform
from mediagrabber.platforms.base import PlatformAdapter
from mediagrabber.utils.urls import path_segments

_STATUS_ID = r"\d{5,25}"
_USER = r"[A-Za-z0-9_]{1,15}"
_RESERVED = {"home", "explore", "notifications", "messages", "settings", "search", "compose", "login", "i"}


class TwitterAdapter(PlatformAdapter):
    platform = Platform.TWITTER
    hosts = ("x.com", "twitter.com")

    def classify(self, url: str) -> ClassifiedURL:
        segs = path_segments(url)
        # /usuario/status/ID[/video/1], /i/status/ID, /i/web/status/ID
        for i, seg in enumerate(segs[:-1]):
            if seg in ("status", "statuses"):
                sid = segs[i + 1]
                if not self._match(_STATUS_ID, sid):
                    raise self._invalid("identificador da publicação inválido.")
                user = segs[0] if i == 1 and self._match(_USER, segs[0]) and segs[0] not in _RESERVED else None
                canonical = f"https://x.com/{user or 'i'}/status/{sid}"
                return self._classified(url, canonical, ContentKind.POST, sid, username=user)
        if len(segs) == 1 and self._match(_USER, segs[0]) and segs[0].lower() not in _RESERVED:
            raise self._unsupported(
                "o download de todos os vídeos de um perfil não é suportado pelo motor de extração. "
                "Cole os links das publicações individualmente.")
        raise self._invalid("use um link no formato x.com/usuario/status/123…")

    def translate_error(self, error: MediaGrabberError) -> MediaGrabberError:
        detail = (error.detail or "").lower()
        if "no video could be found" in detail or "no video formats" in detail:
            return NoVideoError("X: esta publicação não contém vídeo.", detail=error.detail)
        if "nsfw" in detail or "age-restricted" in detail or "sensitive" in detail:
            return error.__class__(
                "X: conteúdo marcado como sensível exige sessão autenticada (cookies).", detail=error.detail)
        return error
