"""Hierarquia de erros da aplicação e tradução de erros do yt-dlp em mensagens úteis."""
from __future__ import annotations

import errno
import re
from enum import StrEnum


class ErrorCode(StrEnum):
    INVALID_URL = "invalid_url"
    UNSUPPORTED_PLATFORM = "unsupported_platform"
    UNSUPPORTED_CONTENT = "unsupported_content"
    UNAVAILABLE = "unavailable"
    REMOVED = "removed"
    ACCESS_RESTRICTED = "access_restricted"
    LOGIN_REQUIRED = "login_required"
    SESSION_EXPIRED = "session_expired"
    RATE_LIMITED = "rate_limited"
    NETWORK = "network"
    DISK_FULL = "disk_full"
    FFMPEG_MISSING = "ffmpeg_missing"
    PERMISSION = "permission"
    EXTRACTION = "extraction"
    NO_VIDEO = "no_video"
    GEO_BLOCKED = "geo_blocked"
    AGE_RESTRICTED = "age_restricted"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"
    DUPLICATE = "duplicate"
    COOKIES = "cookies"
    UNKNOWN = "unknown"


class MediaGrabberError(Exception):
    """Erro com mensagem amigável (``user_message``) e detalhe técnico (``detail``)."""

    code: ErrorCode = ErrorCode.UNKNOWN
    default_message = "Ocorreu um erro inesperado."
    retryable = False

    def __init__(self, user_message: str | None = None, *, detail: str | None = None,
                 retryable: bool | None = None):
        self.user_message = user_message or self.default_message
        self.detail = detail
        if retryable is not None:
            self.retryable = retryable
        super().__init__(self.user_message)


def _err(name: str, code: ErrorCode, message: str, retryable: bool = False) -> type[MediaGrabberError]:
    return type(name, (MediaGrabberError,), {
        "code": code, "default_message": message, "retryable": retryable})


InvalidURLError = _err("InvalidURLError", ErrorCode.INVALID_URL, "A URL informada é inválida.")
UnsupportedPlatformError = _err(
    "UnsupportedPlatformError", ErrorCode.UNSUPPORTED_PLATFORM,
    "Plataforma não reconhecida. São suportados: Instagram, YouTube, TikTok e X (Twitter).")
UnsupportedContentError = _err(
    "UnsupportedContentError", ErrorCode.UNSUPPORTED_CONTENT,
    "Este tipo de link não é suportado pela plataforma.")
UnavailableError = _err("UnavailableError", ErrorCode.UNAVAILABLE, "O vídeo está indisponível.")
RemovedError = _err("RemovedError", ErrorCode.REMOVED, "A publicação foi removida ou não existe mais.")
AccessRestrictedError = _err(
    "AccessRestrictedError", ErrorCode.ACCESS_RESTRICTED,
    "Conteúdo privado ou com acesso restrito. Apenas conteúdo público (ou acessível pela sua sessão) "
    "pode ser baixado.")
LoginRequiredError = _err(
    "LoginRequiredError", ErrorCode.LOGIN_REQUIRED,
    "A plataforma exige uma sessão autenticada para este conteúdo. Configure um arquivo de cookies "
    "exportado do seu navegador em Configurações (a aplicação nunca solicita sua senha).")
SessionExpiredError = _err(
    "SessionExpiredError", ErrorCode.SESSION_EXPIRED,
    "A sessão (cookies) configurada expirou ou foi recusada. Exporte novamente os cookies do navegador.")
RateLimitedError = _err(
    "RateLimitedError", ErrorCode.RATE_LIMITED,
    "A plataforma limitou temporariamente as requisições. Aguarde alguns minutos e tente novamente.",
    retryable=True)
NetworkError = _err(
    "NetworkError", ErrorCode.NETWORK,
    "Falha de conexão. Verifique sua internet e tente novamente.", retryable=True)
DiskFullError = _err("DiskFullError", ErrorCode.DISK_FULL,
                     "Espaço em disco insuficiente na pasta de destino.")
FFmpegMissingError = _err(
    "FFmpegMissingError", ErrorCode.FFMPEG_MISSING,
    "FFmpeg não encontrado. Instale com: sudo apt install ffmpeg")
FolderPermissionError = _err(
    "FolderPermissionError", ErrorCode.PERMISSION,
    "Sem permissão para gravar na pasta de destino. Escolha outra pasta.")
ExtractionError = _err(
    "ExtractionError", ErrorCode.EXTRACTION,
    "Não foi possível extrair as informações do vídeo. A plataforma pode ter mudado; "
    "tente atualizar o yt-dlp.")
NoVideoError = _err("NoVideoError", ErrorCode.NO_VIDEO, "A publicação não contém vídeo.")
GeoBlockedError = _err("GeoBlockedError", ErrorCode.GEO_BLOCKED,
                       "O conteúdo não está disponível na sua região.")
AgeRestrictedError = _err(
    "AgeRestrictedError", ErrorCode.AGE_RESTRICTED,
    "Conteúdo com restrição de idade: requer uma sessão autenticada (arquivo de cookies).")
CancelledError = _err("CancelledError", ErrorCode.CANCELLED, "Download cancelado.")
ProcessInterruptedError = _err("ProcessInterruptedError", ErrorCode.INTERRUPTED,
                         "O processo foi interrompido inesperadamente.", retryable=True)
DuplicateError = _err("DuplicateError", ErrorCode.DUPLICATE, "Este link já foi adicionado.")
CookiesError = _err(
    "CookiesError", ErrorCode.COOKIES,
    "Não foi possível carregar os cookies configurados. Verifique o arquivo ou o navegador escolhido.")


class HttpStatusError(Exception):
    """Resposta HTTP não-2xx em requisições auxiliares (ex.: listagem de perfil)."""

    def __init__(self, status: int, body: str = "", url: str = ""):
        self.status = status
        self.body = body[:2000]
        self.url = url
        super().__init__(f"HTTP {status} em {url}")


# (padrão regex, classe de erro) — avaliados em ordem; o primeiro que casar vence.
_PATTERNS: list[tuple[re.Pattern[str], type[MediaGrabberError]]] = [
    (re.compile(p, re.I), cls) for p, cls in [
        (r"no space left on device|disk quota exceeded", DiskFullError),
        (r"permission denied|read-only file system", FolderPermissionError),
        (r"ffmpeg (?:is )?not (?:found|installed)|ffprobe (?:and|or) ffmpeg not found|"
         r"you have requested merging .* but ffmpeg is not installed", FFmpegMissingError),
        (r"unsupported url|no suitable extractor", UnsupportedContentError),
        (r"failed to (?:load|decrypt|extract) cookies|could not find .* cookies database|"
         r"cookieloaderror|invalid netscape format cookies", CookiesError),
        (r"cookies (?:are|is) no longer valid|account cookies are no longer valid|"
         r"session (?:has )?expired", SessionExpiredError),
        (r"http error 429|too many requests|rate.?limit|please wait a few minutes", RateLimitedError),
        (r"there is no video in this post|no video formats found|no video could be found",
         NoVideoError),
        (r"sign in to confirm your age|age.?restricted|inappropriate for some users", AgeRestrictedError),
        (r"available (?:in|from) your (?:country|location|region)|geo.?restrict", GeoBlockedError),
        (r"ip address is blocked|your ip .* blocked|access denied", AccessRestrictedError),
        (r"domain not found|http error 5\d\d", UnavailableError),
        (r"private (?:video|account|post)|this account is private|only available for registered users "
         r"who follow|members.only|restricted video|protected (?:tweet|account)", AccessRestrictedError),
        (r"sign in to confirm you.?re not a bot|login required|log in to|requires? (?:a )?login|"
         r"need to log in|use --cookies|authentication|redirected to the login page|"
         r"empty media response", LoginRequiredError),
        (r"has been removed|been deleted|no longer available|does not exist|post not found|"
         r"page not found|http error 404|status (?:is|has been) (?:deleted|removed)|"
         r"video has been taken down|content isn.?t available", RemovedError),
        (r"video unavailable|this video is unavailable|is unavailable|not available", UnavailableError),
        (r"unable to download (?:webpage|json|api)|urlopen error|timed? ?out|connection (?:reset|refused|"
         r"aborted)|name or service not known|temporary failure in name resolution|network is unreachable|"
         r"ssl|transporterror|incomplete ?read|remote end closed", NetworkError),
        (r"unable to extract|failed to parse|extractorerror|no formats|requested format is not available",
         ExtractionError),
    ]
]


def _clean_message(msg: str) -> str:
    msg = re.sub(r"^\s*ERROR:\s*", "", msg)
    msg = re.sub(r"\x1b\[[0-9;]*m", "", msg)
    return msg.strip()


def classify_exception(exc: BaseException) -> MediaGrabberError:
    """Converte qualquer exceção em ``MediaGrabberError`` com mensagem compreensível."""
    if isinstance(exc, MediaGrabberError):
        return exc
    if isinstance(exc, OSError) and exc.errno in (errno.ENOSPC, errno.EDQUOT):
        return DiskFullError(detail=str(exc))
    if isinstance(exc, PermissionError) or (isinstance(exc, OSError) and exc.errno in (errno.EACCES, errno.EROFS)):
        return FolderPermissionError(detail=str(exc))

    # yt-dlp encapsula a exceção original em exc_info
    texts = [str(exc)]
    inner = getattr(exc, "exc_info", None)
    if inner and len(inner) > 1 and inner[1] is not None:
        texts.append(str(inner[1]))
        cause = inner[1]
        if isinstance(cause, OSError) and cause.errno in (errno.ENOSPC, errno.EDQUOT):
            return DiskFullError(detail=str(exc))
        status = getattr(getattr(cause, "cause", None), "status", None)
        if status == 429:
            return RateLimitedError(detail=_clean_message(str(exc)))
    text = " | ".join(_clean_message(t) for t in texts)
    for pattern, cls in _PATTERNS:
        if pattern.search(text):
            return cls(detail=text)
    if type(exc).__name__ in ("TransportError", "SSLError", "ConnectionError", "TimeoutError"):
        return NetworkError(detail=text)
    return MediaGrabberError(f"Erro inesperado: {_clean_message(str(exc))[:300]}", detail=text)
