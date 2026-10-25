"""Validação e normalização de URLs (sem dependência de plataforma)."""
from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from mediagrabber.core.errors import InvalidURLError

MAX_URL_LENGTH = 2048
TRACKING_PARAMS = {
    "igsh", "igshid", "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "fbclid", "gclid", "si", "feature", "_r", "_t", "is_from_webapp", "sender_device", "s", "ref_src",
    "ref_url", "pp",
}
_HOST_RE = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$", re.I)


def normalize_url(raw: str) -> str:
    """Remove espaços, adiciona https:// se faltar e valida o formato básico."""
    if raw is None:
        raise InvalidURLError("Informe uma URL.")
    url = raw.strip().strip("<>\"'")
    if not url:
        raise InvalidURLError("Informe uma URL.")
    if len(url) > MAX_URL_LENGTH:
        raise InvalidURLError("A URL é longa demais.")
    if any(c.isspace() for c in url) or any(ord(c) < 32 for c in url):
        raise InvalidURLError("A URL contém espaços ou caracteres inválidos.")
    if "://" not in url:
        url = "https://" + url.lstrip("/")
    parts = urlsplit(url)
    if parts.scheme.lower() not in ("http", "https"):
        raise InvalidURLError("Apenas endereços http:// ou https:// são aceitos.")
    host = (parts.hostname or "").lower()
    if not host or not _HOST_RE.match(host):
        raise InvalidURLError("O endereço não contém um domínio válido.")
    return urlunsplit(("https", parts.netloc.lower(), parts.path or "/", parts.query, ""))


def host_of(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    for prefix in ("www.", "m.", "mobile.", "music."):
        if host.startswith(prefix):
            host = host[len(prefix):]
    return host


def strip_tracking(url: str) -> str:
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if k.lower() not in TRACKING_PARAMS and not k.lower().startswith("utm_")]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def path_segments(url: str) -> list[str]:
    return [s for s in urlsplit(url).path.split("/") if s]


def query_param(url: str, name: str) -> str | None:
    for k, v in parse_qsl(urlsplit(url).query):
        if k == name:
            return v
    return None


def split_urls(text: str) -> list[str]:
    """Separa várias URLs coladas (uma por linha, espaços ou vírgulas), preservando a ordem."""
    seen: set[str] = set()
    result = []
    lines = [ln for ln in (text or "").splitlines() if not ln.lstrip().startswith("#")]
    for token in re.split(r"[\s,;]+", "\n".join(lines)):
        token = token.strip()
        if token and token not in seen:
            seen.add(token)
            result.append(token)
    return result
