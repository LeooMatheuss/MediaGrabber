"""Adaptador do TikTok: vídeos individuais, links curtos e perfis (via yt-dlp, quando disponível)."""
from __future__ import annotations

from mediagrabber.core.errors import AccessRestrictedError, MediaGrabberError, UnavailableError
from mediagrabber.core.models import ClassifiedURL, ContentKind, Platform
from mediagrabber.platforms.base import PlatformAdapter
from mediagrabber.utils.urls import host_of, path_segments

_VIDEO_ID = r"\d{8,25}"
_SHORT = r"[A-Za-z0-9]{5,20}"
_USER = r"@[\w.-]{2,30}"


class TikTokAdapter(PlatformAdapter):
    platform = Platform.TIKTOK
    hosts = ("tiktok.com",)
    collection_kinds = (ContentKind.PROFILE,)

    def classify(self, url: str) -> ClassifiedURL:
        host = host_of(url)
        segs = path_segments(url)
        is_vm = host in ("vm.tiktok.com", "vt.tiktok.com")
        if is_vm or (len(segs) > 1 and segs[0] == "t"):
            code = segs[-1] if segs else ""
            if not self._match(_SHORT, code):
                raise self._invalid("link curto inválido.")
            # O link curto é resolvido pelo yt-dlp; a deduplicação usa o código curto.
            canonical = f"https://{host}/{code}/" if is_vm else f"https://www.tiktok.com/t/{code}/"
            return self._classified(url, canonical, ContentKind.VIDEO, f"short-{code}")
        if len(segs) >= 3 and self._match(_USER, segs[0]) and segs[1] in ("video", "photo"):
            if not self._match(_VIDEO_ID, segs[2]):
                raise self._invalid("identificador numérico do vídeo inválido.")
            if segs[1] == "photo":
                raise self._unsupported("publicações de fotos (carrossel) não são vídeos e não são suportadas.")
            return self._classified(url, f"https://www.tiktok.com/{segs[0]}/video/{segs[2]}",
                                    ContentKind.VIDEO, segs[2], username=segs[0][1:])
        if len(segs) >= 3 and segs[0] == "embed" and self._match(_VIDEO_ID, segs[-1]):
            return self._classified(url, f"https://www.tiktok.com/embed/v2/{segs[-1]}", ContentKind.VIDEO, segs[-1])
        if len(segs) == 1 and self._match(_USER, segs[0]):
            return self._classified(url, f"https://www.tiktok.com/{segs[0]}", ContentKind.PROFILE,
                                    segs[0][1:].lower(), username=segs[0][1:])
        if "live" in segs[:2]:
            raise self._unsupported("transmissões ao vivo não são suportadas.")
        raise self._invalid("use um link no formato tiktok.com/@usuario/video/123… ou vm.tiktok.com/…")

    def translate_error(self, error: MediaGrabberError) -> MediaGrabberError:
        detail = (error.detail or "").lower()
        if "ip address is blocked" in detail:
            return AccessRestrictedError(
                "TikTok bloqueou o acesso deste endereço IP a esta publicação (comum em redes de data center/VPN). "
                "Tente de outra rede; a aplicação não contorna bloqueios.", detail=error.detail)
        if "status code 10204" in detail or "video not available" in detail:
            return UnavailableError("TikTok: vídeo indisponível ou removido.", detail=error.detail)
        if "unable to extract universal data" in detail or "webpage_url" in detail:
            return error.__class__(
                "TikTok: não foi possível ler os dados da página (mudança no site ou bloqueio). "
                "Atualize o yt-dlp e tente novamente mais tarde.", detail=error.detail)
        return error
