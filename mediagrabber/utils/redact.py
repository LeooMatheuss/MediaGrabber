"""Remoção de cookies, tokens e credenciais de textos destinados a logs."""
from __future__ import annotations

import logging
import re

_RULES = [
    (re.compile(r"(?i)\b(cookie|set-cookie|authorization|x-csrftoken|x-ig-www-claim|x-fb-lsd)"
                r"(\s*[:=]\s*)([^\r\n]+)"), r"\1\2[REDACTED]"),
    (re.compile(r"(?i)\b(sessionid|csrftoken|ds_user_id|auth_token|ct0|sid|ssid|hsid|apisid|sapisid|"
                r"__secure-[\w-]+|login_info|access_token|refresh_token|password|passwd|token)"
                r"(=|\"?\s*:\s*\"?)([^;&\s\"',]+)"), r"\1\2[REDACTED]"),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+"), "Bearer [REDACTED]"),
]


def redact(text: str) -> str:
    for pattern, repl in _RULES:
        text = pattern.sub(repl, text)
    return text


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - formatação inválida não deve derrubar o log
            return True
        record.msg = redact(message)
        record.args = None
        if record.exc_text:
            record.exc_text = redact(record.exc_text)
        return True
