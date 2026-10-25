"""Adaptador do Instagram (módulo prioritário).

* Reels, vídeos do feed (inclusive carrosséis) e IGTV: baixados pelo extrator do yt-dlp.
* Perfis públicos: o extrator ``instagram:user`` do yt-dlp está marcado como quebrado
  (``_WORKING = False``), por isso a listagem é feita aqui, com as mesmas requisições que a página
  web pública executa. Sem sessão o Instagram costuma liberar só a primeira página (ou nenhuma)
  e às vezes exige login; nesse caso a limitação é informada, sem tentar contorná-la.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from mediagrabber.core.errors import (
    AccessRestrictedError, CancelledError, ExtractionError, HttpStatusError, LoginRequiredError,
    MediaGrabberError, NetworkError, RateLimitedError, RemovedError,
)
from mediagrabber.core.models import ClassifiedURL, ContentKind, DownloadTask, Platform
from mediagrabber.platforms.base import CollectionEntry, DownloadContext, PlatformAdapter, escape_template
from mediagrabber.utils.urls import path_segments

log = logging.getLogger(__name__)

_SHORTCODE = r"[A-Za-z0-9_-]{5,64}"
_USERNAME = r"[A-Za-z0-9._]{1,30}"
_MEDIA_PATHS = {"p": ContentKind.POST, "reel": ContentKind.REEL, "reels": ContentKind.REEL,
                "tv": ContentKind.VIDEO}
_RESERVED = {
    "explore", "accounts", "direct", "about", "developer", "legal", "web", "api", "challenge", "emails",
    "session", "stories", "p", "reel", "reels", "tv", "s", "share", "graphql", "privacy", "terms",
    "press", "directory", "lite", "oauth", "static", "nametag", "ar", "topics", "threads",
}
WEB_APP_ID = "936619743392459"
PROFILE_INFO_URL = "https://www.instagram.com/api/v1/users/web_profile_info/?username={username}"
USER_FEED_URL = "https://www.instagram.com/api/v1/feed/user/{user_id}/?count=12{cursor}"

FetchJson = Callable[[str, dict[str, str]], dict[str, Any]]

LOGIN_HELP = (
    "Para acessar publicações que o Instagram só exibe a usuários conectados, exporte os cookies "
    "da sua própria sessão do navegador (extensão 'Get cookies.txt LOCALLY' ou similar, formato "
    "Netscape) e selecione o arquivo em Configurações → Sessão autorizada, ou escolha o navegador "
    "em que você já está conectado. A aplicação nunca pede nem armazena sua senha.")


@dataclass
class ProfileListing:
    username: str
    user_id: str | None = None
    full_name: str | None = None
    is_private: bool = False
    total_posts: int | None = None
    entries: list[CollectionEntry] = field(default_factory=list)
    complete: bool = True
    next_cursor: str | None = None
    message: str | None = None


def _media_url(code: str, product_type: str | None) -> str:
    return (f"https://www.instagram.com/reel/{code}/" if product_type == "clips"
            else f"https://www.instagram.com/p/{code}/")


def parse_graphql_node(node: dict[str, Any]) -> CollectionEntry | None:
    code = node.get("shortcode")
    if not code:
        return None
    children = [e.get("node", {}) for e in (node.get("edge_sidecar_to_children") or {}).get("edges", [])]
    is_video = bool(node.get("is_video")) or any(c.get("is_video") for c in children)
    typename = node.get("__typename", "")
    reason = None if is_video else ("carrossel sem vídeos" if typename == "GraphSidecar" else "publicação só com imagem")
    caption = next(iter(e.get("node", {}).get("text", "") for e in
                        (node.get("edge_media_to_caption") or {}).get("edges", [])), None)
    return CollectionEntry(url=_media_url(code, node.get("product_type")), media_id=code,
                           title=(caption or "")[:80] or None, is_video=is_video, reason=reason)


def parse_feed_item(item: dict[str, Any]) -> CollectionEntry | None:
    code = item.get("code")
    if not code:
        return None
    media_type = item.get("media_type")
    carousel = item.get("carousel_media") or []
    is_video = media_type == 2 or any(c.get("media_type") == 2 for c in carousel)
    reason = None if is_video else ("carrossel sem vídeos" if media_type == 8 else "publicação só com imagem")
    caption = (item.get("caption") or {}).get("text") if isinstance(item.get("caption"), dict) else None
    return CollectionEntry(url=_media_url(code, item.get("product_type")), media_id=code,
                           title=(caption or "")[:80] or None, is_video=is_video, reason=reason)


def _is_login_wall(exc: HttpStatusError) -> bool:
    body = exc.body.lower()
    return exc.status in (401, 403) or "require_login" in body or "login_required" in body


def _http_to_error(exc: HttpStatusError, username: str) -> MediaGrabberError:
    body = exc.body.lower()
    if exc.status == 404:
        return RemovedError(f"Perfil @{username} não encontrado no Instagram.", detail=str(exc))
    if exc.status == 429 or "please wait a few minutes" in body:
        return RateLimitedError(
            "O Instagram limitou as requisições deste computador (\"aguarde alguns minutos\"). "
            "Tente novamente mais tarde; com uma sessão autorizada o limite costuma ser maior.",
            detail=str(exc))
    if _is_login_wall(exc):
        return LoginRequiredError(
            f"O Instagram não disponibilizou a lista de publicações de @{username} sem uma sessão "
            f"autenticada. {LOGIN_HELP} Alternativa: cole os links das publicações na área de "
            "múltiplas URLs.", detail=str(exc))
    return NetworkError(f"O Instagram respondeu com erro HTTP {exc.status}.", detail=str(exc))


class InstagramAdapter(PlatformAdapter):
    platform = Platform.INSTAGRAM
    hosts = ("instagram.com", "instagr.am")
    collection_kinds = (ContentKind.PROFILE,)

    def classify(self, url: str) -> ClassifiedURL:
        segs = path_segments(url)
        if not segs:
            raise self._invalid("informe o link de um Reel, publicação ou perfil.")
        if segs[0] == "share":
            raise self._unsupported(
                "links de compartilhamento (/share/…) precisam ser abertos no navegador para obter o "
                "link definitivo da publicação (/p/… ou /reel/…).")
        # /p/CODE, /reel/CODE, /tv/CODE ou /usuario/p/CODE, /usuario/reel/CODE
        for i in (0, 1):
            if len(segs) > i + 1 and segs[i] in _MEDIA_PATHS:
                code = segs[i + 1]
                if not self._match(_SHORTCODE, code):
                    raise self._invalid("código da publicação inválido.")
                kind = _MEDIA_PATHS[segs[i]]
                path = "reel" if kind == ContentKind.REEL else ("tv" if segs[i] == "tv" else "p")
                user = segs[0] if i == 1 and self._match(_USERNAME, segs[0]) else None
                return self._classified(url, f"https://www.instagram.com/{path}/{code}/", kind, code, user)
        if segs[0] == "stories":
            if len(segs) >= 3 and segs[2].isdigit():
                return self._classified(url, f"https://www.instagram.com/stories/{segs[1]}/{segs[2]}/",
                                        ContentKind.STORY, segs[2], segs[1])
            raise self._unsupported("informe o link de um story específico (stories/usuario/ID).")
        if segs[0] == "explore":
            raise self._unsupported("páginas de hashtags/explorar não são suportadas.")
        username = segs[0]
        if (self._match(_USERNAME, username) and username.lower() not in _RESERVED
                and (len(segs) == 1 or segs[1] in ("reels", "tagged", "videos", "feed"))):
            username = username.lower()
            return self._classified(url, f"https://www.instagram.com/{username}/", ContentKind.PROFILE,
                                    username, username)
        raise self._invalid("use links como instagram.com/reel/…, instagram.com/p/… ou instagram.com/perfil/")

    # ----------------------------------------------------------- download
    def output_dir_template(self, task: DownloadTask, ctx: DownloadContext) -> str:
        if task.options.audio_only or task.subdir:
            return super().output_dir_template(task, ctx)
        # Separação por perfil a partir dos metadados (campo 'channel' = nome de usuário).
        return escape_template(str(ctx.base_dir / self.platform.folder)) + "/%(channel,uploader_id|perfil_desconhecido)s"

    def ydl_options(self, task: DownloadTask, ctx: DownloadContext) -> dict[str, Any]:
        opts = super().ydl_options(task, ctx)
        # Carrosséis viram "playlists" no yt-dlp: baixa todos os vídeos e ignora as imagens.
        opts["noplaylist"] = False
        opts["match_filter"] = _skip_images
        return opts

    def translate_error(self, error: MediaGrabberError) -> MediaGrabberError:
        if isinstance(error, LoginRequiredError):
            detail = (error.detail or "").lower()
            if "rate-limit" in detail or "rate limit" in detail:
                return RateLimitedError(
                    "O Instagram limitou o acesso anônimo a publicações. Aguarde alguns minutos ou use "
                    "uma sessão autorizada (cookies).", detail=error.detail)
            if "follow this account" in detail:
                return AccessRestrictedError(
                    "Instagram: publicação de conta privada — disponível apenas para seguidores "
                    "aprovados (use cookies de uma sessão que siga a conta).", detail=error.detail)
            return LoginRequiredError(f"Instagram: este conteúdo exige sessão autenticada. {LOGIN_HELP}",
                                      detail=error.detail)
        return error

    # ------------------------------------------------------- perfil
    def list_profile(self, username: str, fetch_json: FetchJson, *, limit: int = 50, delay: float = 2.0,
                     cancel: threading.Event | None = None, start_cursor: str | None = None,
                     user_id: str | None = None, sleep: Callable[[float], None] = time.sleep) -> ProfileListing:
        headers = {"X-IG-App-ID": WEB_APP_ID, "X-Requested-With": "XMLHttpRequest",
                   "Referer": f"https://www.instagram.com/{username}/", "Accept": "*/*"}
        listing = ProfileListing(username=username, user_id=user_id)
        seen: set[str] = set()

        def add(entry: CollectionEntry | None) -> None:
            if entry and entry.media_id not in seen and len(listing.entries) < limit:
                seen.add(entry.media_id)
                listing.entries.append(entry)

        cursor = start_cursor
        has_next = True
        if not (start_cursor and user_id):
            try:
                data = fetch_json(PROFILE_INFO_URL.format(username=username), headers)
            except HttpStatusError as exc:
                raise _http_to_error(exc, username) from exc
            user = (data.get("data") or {}).get("user")
            if not user:
                raise RemovedError(f"Perfil @{username} não encontrado ou indisponível.",
                                   detail=json.dumps(data)[:500])
            listing.user_id = str(user.get("id") or "") or None
            listing.full_name = user.get("full_name")
            listing.is_private = bool(user.get("is_private"))
            timeline = user.get("edge_owner_to_timeline_media") or {}
            listing.total_posts = timeline.get("count")
            for edge in timeline.get("edges") or []:
                add(parse_graphql_node(edge.get("node") or {}))
            page = timeline.get("page_info") or {}
            has_next, cursor = bool(page.get("has_next_page")), page.get("end_cursor")
            if listing.is_private and not listing.entries:
                raise AccessRestrictedError(
                    f"O perfil @{username} é privado. Apenas seguidores aprovados podem ver as publicações; "
                    "a aplicação não contorna restrições de privacidade.")

        while has_next and len(listing.entries) < limit and listing.user_id:
            if cancel and cancel.is_set():
                raise CancelledError("Processamento do perfil cancelado.")
            sleep(delay)
            url = USER_FEED_URL.format(user_id=listing.user_id, cursor=f"&max_id={cursor}" if cursor else "")
            try:
                data = fetch_json(url, headers)
            except HttpStatusError as exc:
                err = _http_to_error(exc, username)
                listing.complete = False
                listing.next_cursor = cursor
                listing.message = (
                    f"Listagem interrompida após {len(listing.entries)} publicações: {err.user_message}")
                log.info("Listagem do perfil @%s parou: %s", username, exc)
                return listing
            except MediaGrabberError as err:
                listing.complete, listing.next_cursor = False, cursor
                listing.message = f"Listagem interrompida após {len(listing.entries)} publicações: {err.user_message}"
                return listing
            items = data.get("items")
            if items is None:
                raise ExtractionError("Resposta inesperada do Instagram ao listar publicações.",
                                      detail=json.dumps(data)[:500])
            for item in items:
                add(parse_feed_item(item))
            has_next = bool(data.get("more_available")) and bool(data.get("next_max_id"))
            cursor = data.get("next_max_id")

        if has_next and len(listing.entries) >= limit:
            listing.next_cursor = cursor
            listing.message = f"Limite de {limit} publicações atingido (ajustável em Configurações)."
        return listing


def _skip_images(info: dict[str, Any], *, incomplete: bool = False) -> str | None:
    """match_filter do yt-dlp: ignora itens de carrossel que são apenas imagens."""
    if info.get("_type", "video") == "video" and not info.get("formats") and not info.get("url") \
            and info.get("thumbnails"):
        return "item sem vídeo (imagem) ignorado"
    return None
