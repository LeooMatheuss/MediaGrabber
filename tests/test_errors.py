"""Tradução de erros técnicos em mensagens úteis e remoção de credenciais dos logs."""
from __future__ import annotations

import errno
import logging

import pytest
from yt_dlp.utils import DownloadError, ExtractorError

from mediagrabber.core import errors as E
from mediagrabber.utils.redact import RedactingFilter, redact


@pytest.mark.parametrize("message, cls", [
    ("ERROR: [youtube] abc: Video unavailable", E.UnavailableError),
    ("ERROR: [youtube] abc: Private video. Sign in if you've been granted access", E.AccessRestrictedError),
    ("ERROR: [instagram] X: This content is only available for registered users who follow this account",
     E.AccessRestrictedError),
    ("ERROR: [instagram] X: Requested content is not available, rate-limit reached or login required",
     E.RateLimitedError),
    ("ERROR: [youtube] abc: Sign in to confirm you're not a bot. Use --cookies", E.LoginRequiredError),
    ("ERROR: [instagram] X: The webpage request was redirected to the login page.", E.LoginRequiredError),
    ("ERROR: [youtube] abc: Sign in to confirm your age", E.AgeRestrictedError),
    ("ERROR: unable to download video data: HTTP Error 429: Too Many Requests", E.RateLimitedError),
    ("ERROR: [twitter] 1: No video could be found in this tweet", E.NoVideoError),
    ("ERROR: [instagram] X: There is no video in this post", E.NoVideoError),
    ("ERROR: [TikTok] 1: Video not available, status code 10204", E.UnavailableError),
    ("ERROR: [youtube] abc: This video has been removed by the uploader", E.RemovedError),
    ("ERROR: [generic] Unable to download webpage: <urlopen error [Errno -3] Temporary failure in name "
     "resolution>", E.NetworkError),
    ("ERROR: Unsupported URL: https://example.com", E.UnsupportedContentError),
    ("ERROR: You have requested merging of multiple formats but ffmpeg is not installed", E.FFmpegMissingError),
    ("ERROR: unable to write data: [Errno 28] No space left on device", E.DiskFullError),
    ("ERROR: unable to open for writing: [Errno 13] Permission denied: '/x'", E.FolderPermissionError),
    ("ERROR: [youtube] abc: The uploader has not made this video available in your country", E.GeoBlockedError),
    ("ERROR: failed to load cookies", E.CookiesError),
    ("ERROR: [instagram] X: Unable to extract shared data", E.ExtractionError),
])
def test_classify_messages(message, cls):
    err = E.classify_exception(DownloadError(message))
    assert isinstance(err, cls)
    assert err.user_message and "ERROR:" not in err.user_message


def test_classify_uses_wrapped_exception():
    inner = ExtractorError("Video unavailable", expected=True)
    err = E.classify_exception(DownloadError("ERROR: something", exc_info=(type(inner), inner, None)))
    assert isinstance(err, E.UnavailableError)


def test_oserror_mapping():
    assert isinstance(E.classify_exception(OSError(errno.ENOSPC, "No space left")), E.DiskFullError)
    assert isinstance(E.classify_exception(PermissionError(errno.EACCES, "denied")), E.FolderPermissionError)


def test_unknown_error_keeps_message():
    err = E.classify_exception(RuntimeError("algo estranho"))
    assert type(err) is E.MediaGrabberError
    assert "algo estranho" in err.user_message


def test_retryable_flags():
    assert E.NetworkError().retryable and E.RateLimitedError().retryable
    assert not E.UnavailableError().retryable and not E.LoginRequiredError().retryable


def test_redact_secrets():
    text = ("Cookie: sessionid=abc123; csrftoken=zzz\nAuthorization: Bearer tok.en-1\n"
            "url?access_token=SECRET&x=1 sessionid=987654")
    out = redact(text)
    for secret in ("abc123", "zzz", "tok.en-1", "SECRET", "987654"):
        assert secret not in out
    assert "[REDACTED]" in out


def test_logging_filter_redacts(caplog):
    logger = logging.getLogger("mediagrabber.test.redact")
    logger.addFilter(RedactingFilter())
    with caplog.at_level(logging.INFO, logger="mediagrabber.test.redact"):
        logger.info("cookies: %s", "sessionid=TOPSECRET")
    assert "TOPSECRET" not in caplog.text
