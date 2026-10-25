"""Adaptador do YouTube: vídeos, Shorts, playlists e canais (listagem limitada)."""
from __future__ import annotations

from typing import Any

from mediagrabber.core.errors import LoginRequiredError, MediaGrabberError
from mediagrabber.core.models import ClassifiedURL, ContentKind, Platform
from mediagrabber.platforms.base import CollectionEntry, PlatformAdapter
from mediagrabber.utils.urls import host_of, path_segments, query_param

_ID = r"[A-Za-z0-9_-]{11}"
_LIST = r"[A-Za-z0-9_-]{10,64}"


class YouTubeAdapter(PlatformAdapter):
    platform = Platform.YOUTUBE
    hosts = ("youtube.com", "youtu.be", "youtube-nocookie.com")
    collection_kinds = (ContentKind.PLAYLIST, ContentKind.CHANNEL)

    def classify(self, url: str) -> ClassifiedURL:
        host = host_of(url)
        segs = path_segments(url)
        if host == "youtu.be":
            if segs and self._match(_ID, segs[0]):
                return self._video(url, segs[0], ContentKind.VIDEO)
            raise self._invalid("link curto sem identificador de vídeo.")

        first = segs[0].lower() if segs else ""
        if first == "watch":
            vid = query_param(url, "v")
            if vid and self._match(_ID, vid):
                return self._video(url, vid, ContentKind.VIDEO)
            lst = query_param(url, "list")
            if lst and self._match(_LIST, lst):
                return self._playlist(url, lst)
            raise self._invalid("o parâmetro 'v' do vídeo está ausente ou inválido.")
        if first in ("shorts", "live", "embed", "v", "e") and len(segs) > 1:
            if self._match(_ID, segs[1]):
                kind = ContentKind.SHORT if first == "shorts" else ContentKind.VIDEO
                return self._video(url, segs[1], kind)
            raise self._invalid("identificador de vídeo inválido.")
        if first == "playlist":
            lst = query_param(url, "list")
            if lst and self._match(_LIST, lst):
                return self._playlist(url, lst)
            raise self._invalid("playlist sem o parâmetro 'list'.")
        if first.startswith("@") or (first in ("channel", "c", "user") and len(segs) > 1):
            ident = segs[0] if first.startswith("@") else f"{first}/{segs[1]}"
            canonical = f"https://www.youtube.com/{ident}/videos"
            return self._classified(url, canonical, ContentKind.CHANNEL, ident.lower(), username=ident)
        raise self._invalid("use um link de vídeo, Short ou playlist.")

    def _video(self, url: str, vid: str, kind: ContentKind) -> ClassifiedURL:
        canonical = (f"https://www.youtube.com/shorts/{vid}" if kind == ContentKind.SHORT
                     else f"https://www.youtube.com/watch?v={vid}")
        return self._classified(url, canonical, kind, vid)

    def _playlist(self, url: str, lst: str) -> ClassifiedURL:
        return self._classified(url, f"https://www.youtube.com/playlist?list={lst}", ContentKind.PLAYLIST, lst)

    def collection_entry(self, entry: dict[str, Any]) -> CollectionEntry | None:
        vid = entry.get("id")
        if not vid or not self._match(_ID, str(vid)):
            return None
        title = entry.get("title")
        if title in ("[Private video]", "[Deleted video]"):
            return CollectionEntry(url=f"https://www.youtube.com/watch?v={vid}", media_id=vid, title=title,
                                   is_video=False, reason="vídeo privado ou removido")
        return CollectionEntry(url=f"https://www.youtube.com/watch?v={vid}", media_id=vid, title=title,
                               is_video=True)

    def translate_error(self, error: MediaGrabberError) -> MediaGrabberError:
        if isinstance(error, LoginRequiredError) and "bot" in (error.detail or "").lower():
            return LoginRequiredError(
                "O YouTube pediu confirmação de que você não é um robô. Aguarde um pouco ou configure "
                "cookies do seu navegador em Configurações.", detail=error.detail)
        return error
