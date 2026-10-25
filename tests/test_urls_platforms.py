"""Validação, classificação de URLs e identificação de plataforma."""
from __future__ import annotations

import pytest

from mediagrabber.core.errors import InvalidURLError, UnsupportedContentError, UnsupportedPlatformError
from mediagrabber.core.models import ContentKind, Platform
from mediagrabber.platforms.registry import PlatformRegistry
from mediagrabber.utils.urls import normalize_url, split_urls, strip_tracking

registry = PlatformRegistry()


@pytest.mark.parametrize("raw, expected", [
    ("  https://www.instagram.com/reel/ABCdef123/  ", "https://www.instagram.com/reel/ABCdef123/"),
    ("instagram.com/p/ABCdef123", "https://instagram.com/p/ABCdef123"),
    ("http://YouTube.com/watch?v=aqz-KE-bpKQ", "https://youtube.com/watch?v=aqz-KE-bpKQ"),
    ("<https://x.com/a/status/12345>", "https://x.com/a/status/12345"),
])
def test_normalize_url(raw, expected):
    assert normalize_url(raw) == expected


@pytest.mark.parametrize("raw", ["", "   ", "ftp://example.com/a", "javascript:alert(1)", "https://",
                                 "https://exa mple.com", "not a url", "https://localhost/x", "file:///etc/passwd",
                                 "https://" + "a" * 3000 + ".com"])
def test_normalize_rejects_invalid(raw):
    with pytest.raises(InvalidURLError):
        normalize_url(raw)


def test_split_urls_dedupes_and_keeps_order():
    text = "https://a.com/1\n\nhttps://b.com/2, https://a.com/1 ;https://c.com/3\n# comentário"
    assert split_urls(text) == ["https://a.com/1", "https://b.com/2", "https://c.com/3"]


def test_strip_tracking():
    assert strip_tracking("https://www.instagram.com/reel/X/?igsh=abc&utm_source=ig") == \
        "https://www.instagram.com/reel/X/"
    assert strip_tracking("https://youtube.com/watch?v=abc&si=zz&t=10") == "https://youtube.com/watch?v=abc&t=10"


@pytest.mark.parametrize("url, platform, kind, media_id", [
    # Instagram
    ("https://www.instagram.com/reel/C1a2B3c4D5e/?igsh=xyz", Platform.INSTAGRAM, ContentKind.REEL, "C1a2B3c4D5e"),
    ("https://www.instagram.com/reels/C1a2B3c4D5e/", Platform.INSTAGRAM, ContentKind.REEL, "C1a2B3c4D5e"),
    ("https://instagram.com/p/CxYz_-12345/", Platform.INSTAGRAM, ContentKind.POST, "CxYz_-12345"),
    ("https://www.instagram.com/nasa/p/CxYz_-12345/", Platform.INSTAGRAM, ContentKind.POST, "CxYz_-12345"),
    ("https://www.instagram.com/tv/CxYz_-12345/", Platform.INSTAGRAM, ContentKind.VIDEO, "CxYz_-12345"),
    ("https://www.instagram.com/NASA/", Platform.INSTAGRAM, ContentKind.PROFILE, "nasa"),
    ("https://www.instagram.com/nasa/reels/", Platform.INSTAGRAM, ContentKind.PROFILE, "nasa"),
    ("https://www.instagram.com/stories/nasa/3141592653589/", Platform.INSTAGRAM, ContentKind.STORY, "3141592653589"),
    # YouTube
    ("https://www.youtube.com/watch?v=aqz-KE-bpKQ&list=PLabcdefghij", Platform.YOUTUBE, ContentKind.VIDEO, "aqz-KE-bpKQ"),
    ("https://youtu.be/aqz-KE-bpKQ?si=abc", Platform.YOUTUBE, ContentKind.VIDEO, "aqz-KE-bpKQ"),
    ("https://m.youtube.com/watch?v=aqz-KE-bpKQ", Platform.YOUTUBE, ContentKind.VIDEO, "aqz-KE-bpKQ"),
    ("https://music.youtube.com/watch?v=aqz-KE-bpKQ", Platform.YOUTUBE, ContentKind.VIDEO, "aqz-KE-bpKQ"),
    ("https://www.youtube.com/shorts/aqz-KE-bpKQ", Platform.YOUTUBE, ContentKind.SHORT, "aqz-KE-bpKQ"),
    ("https://www.youtube.com/live/aqz-KE-bpKQ", Platform.YOUTUBE, ContentKind.VIDEO, "aqz-KE-bpKQ"),
    ("https://www.youtube.com/playlist?list=PLabcdefghij", Platform.YOUTUBE, ContentKind.PLAYLIST, "PLabcdefghij"),
    ("https://www.youtube.com/@BlenderOfficial", Platform.YOUTUBE, ContentKind.CHANNEL, "@blenderofficial"),
    # TikTok
    ("https://www.tiktok.com/@user.name/video/7234567890123456789?lang=pt", Platform.TIKTOK, ContentKind.VIDEO,
     "7234567890123456789"),
    ("https://vm.tiktok.com/ZMabc123/", Platform.TIKTOK, ContentKind.VIDEO, "short-ZMabc123"),
    ("https://www.tiktok.com/t/ZTabc123/", Platform.TIKTOK, ContentKind.VIDEO, "short-ZTabc123"),
    ("https://www.tiktok.com/@user.name", Platform.TIKTOK, ContentKind.PROFILE, "user.name"),
    # X / Twitter
    ("https://x.com/NASA/status/1234567890123456789", Platform.TWITTER, ContentKind.POST, "1234567890123456789"),
    ("https://twitter.com/NASA/status/1234567890123456789/video/1", Platform.TWITTER, ContentKind.POST,
     "1234567890123456789"),
    ("https://mobile.twitter.com/i/web/status/1234567890", Platform.TWITTER, ContentKind.POST, "1234567890"),
])
def test_classify(url, platform, kind, media_id):
    c = registry.classify(url)
    assert (c.platform, c.kind, c.media_id) == (platform, kind, media_id)


def test_reel_and_post_share_dedupe_key():
    a = registry.classify("https://www.instagram.com/reel/C1a2B3c4D5e/")
    b = registry.classify("https://www.instagram.com/p/C1a2B3c4D5e/?igsh=1")
    assert a.dedupe_key == b.dedupe_key


def test_youtube_variants_share_dedupe_key():
    keys = {registry.classify(u).dedupe_key for u in (
        "https://youtu.be/aqz-KE-bpKQ", "https://www.youtube.com/watch?v=aqz-KE-bpKQ&t=3",
        "https://m.youtube.com/watch?v=aqz-KE-bpKQ")}
    assert len(keys) == 1


@pytest.mark.parametrize("url", ["https://vimeo.com/123", "https://example.com/video.mp4",
                                 "https://www.facebook.com/watch?v=1"])
def test_unsupported_platform(url):
    with pytest.raises(UnsupportedPlatformError):
        registry.classify(url)


def test_lookalike_domain_is_not_trusted():
    with pytest.raises(UnsupportedPlatformError):
        registry.classify("https://instagram.com.evil.example/reel/ABCDEF/")
    with pytest.raises(UnsupportedPlatformError):
        registry.classify("https://notyoutube.com/watch?v=aqz-KE-bpKQ")


@pytest.mark.parametrize("url, exc", [
    ("https://www.instagram.com/", InvalidURLError),
    ("https://www.instagram.com/p/%%%/", InvalidURLError),
    ("https://www.instagram.com/explore/tags/cats/", UnsupportedContentError),
    ("https://www.instagram.com/share/reel/BAxyz/", UnsupportedContentError),
    ("https://www.instagram.com/accounts/login/", InvalidURLError),
    ("https://www.youtube.com/watch?v=short", InvalidURLError),
    ("https://www.youtube.com/feed/trending", InvalidURLError),
    ("https://youtu.be/", InvalidURLError),
    ("https://www.tiktok.com/@user/video/abc", InvalidURLError),
    ("https://www.tiktok.com/@user/photo/7234567890123456789", UnsupportedContentError),
    ("https://www.tiktok.com/foryou", InvalidURLError),
    ("https://x.com/NASA", UnsupportedContentError),
    ("https://x.com/NASA/status/abc", InvalidURLError),
    ("https://x.com/home", InvalidURLError),
])
def test_platform_specific_validation(url, exc):
    with pytest.raises(exc) as info:
        registry.classify(url)
    assert info.value.user_message  # sempre há mensagem amigável


def test_error_messages_name_the_platform():
    with pytest.raises(InvalidURLError, match="TikTok"):
        registry.classify("https://www.tiktok.com/foryou")
    with pytest.raises(UnsupportedContentError, match="X"):
        registry.classify("https://x.com/NASA")
