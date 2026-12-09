"""Single admin login. The password lives only in the environment (ADMIN_PASSWORD)."""

from __future__ import annotations

import hmac

MIN_PASSWORD_LENGTH = 12


def password_configured(expected: str | None) -> bool:
    return bool(expected) and len(expected) >= MIN_PASSWORD_LENGTH


def check_password(given: str | None, expected: str | None) -> bool:
    if not password_configured(expected) or not given:
        return False
    return hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8"))
