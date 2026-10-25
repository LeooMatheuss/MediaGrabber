"""Registro de adaptadores: identifica a plataforma de uma URL."""
from __future__ import annotations

from mediagrabber.core.errors import UnsupportedPlatformError
from mediagrabber.core.models import ClassifiedURL, Platform
from mediagrabber.platforms.base import PlatformAdapter
from mediagrabber.platforms.instagram import InstagramAdapter
from mediagrabber.platforms.tiktok import TikTokAdapter
from mediagrabber.platforms.twitter import TwitterAdapter
from mediagrabber.platforms.youtube import YouTubeAdapter
from mediagrabber.utils.urls import normalize_url


class PlatformRegistry:
    def __init__(self, adapters: list[PlatformAdapter] | None = None):
        self._adapters = adapters or [InstagramAdapter(), YouTubeAdapter(), TikTokAdapter(), TwitterAdapter()]
        self._by_platform = {a.platform: a for a in self._adapters}

    def get(self, platform: Platform) -> PlatformAdapter:
        return self._by_platform[platform]

    def identify(self, url: str) -> PlatformAdapter:
        for adapter in self._adapters:
            if adapter.matches(url):
                return adapter
        raise UnsupportedPlatformError()

    def classify(self, raw_url: str) -> ClassifiedURL:
        url = normalize_url(raw_url)
        return self.identify(url).classify(url)
