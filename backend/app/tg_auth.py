"""Проверка initData Telegram Mini App.

Алгоритм из документации Telegram (Validating data received via the Mini App):
secret = HMAC_SHA256(key="WebAppData", msg=bot_token)
hash   = hex(HMAC_SHA256(key=secret, msg=data_check_string)), где data_check_string —
все поля, кроме hash, отсортированные по ключу, «key=value» через перевод строки.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl, urlencode


class InitDataError(ValueError):
    pass


def _secret(bot_token: str) -> bytes:
    return hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()


def _check_string(fields: dict[str, str]) -> str:
    return "\n".join(f"{k}={v}" for k, v in sorted(fields.items()) if k != "hash")


def validate(init_data: str, bot_token: str, ttl: int = 86400, now: float | None = None) -> dict:
    """Возвращает разобранные поля (user — dict) или бросает InitDataError."""
    if not init_data:
        raise InitDataError("нет initData: откройте приложение из Telegram")
    fields = dict(parse_qsl(init_data, keep_blank_values=True, strict_parsing=False))
    got = fields.get("hash", "")
    if not got:
        raise InitDataError("в initData нет подписи")
    want = hmac.new(_secret(bot_token), _check_string(fields).encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(want, got):
        raise InitDataError("подпись initData не сходится")
    try:
        auth_date = int(fields.get("auth_date", "0"))
    except ValueError:
        raise InitDataError("неверный auth_date") from None
    if ttl and (now or time.time()) - auth_date > ttl:
        raise InitDataError("initData устарела, откройте приложение заново")
    out: dict = dict(fields)
    if "user" in fields:
        out["user"] = json.loads(fields["user"])
    return out


def sign(user: dict, bot_token: str, auth_date: int | None = None, **extra: str) -> str:
    """Собирает подписанную initData — так её формирует Telegram. Нужна эмулятору и тестам."""
    fields = {"user": json.dumps(user, ensure_ascii=False, separators=(",", ":")),
              "auth_date": str(auth_date or int(time.time())), **{k: str(v) for k, v in extra.items()}}
    fields["hash"] = hmac.new(_secret(bot_token), _check_string(fields).encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)
