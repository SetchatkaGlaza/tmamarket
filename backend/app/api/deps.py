"""Авторизация: Mini App — по initData (заголовок «Authorization: tma …»), админка — по токену."""
from __future__ import annotations

import hmac
from datetime import datetime

from fastapi import Header, HTTPException

from .. import services, tg_auth
from ..config import get_settings
from ..db import Listing, User, session
from ..domain import CATEGORY_NAME, DELIVERY, STATUS_RU
from ..storage import public_url


async def tma_user(authorization: str = Header(default="")) -> User:
    s = get_settings()
    scheme, _, data = authorization.partition(" ")
    if scheme.lower() != "tma":
        raise HTTPException(401, "Откройте приложение из Telegram")
    try:
        parsed = tg_auth.validate(data, s.effective_bot_token, s.init_data_ttl)
    except tg_auth.InitDataError as e:
        raise HTTPException(401, str(e)) from None
    if "user" not in parsed:
        raise HTTPException(401, "в initData нет пользователя")
    async with session() as ss:
        u = await services.upsert_user(ss, parsed["user"])
        await ss.commit()
        return u


def admin_name(authorization: str = Header(default=""), x_admin: str = Header(default="")) -> str:
    s = get_settings()
    token = authorization.removeprefix("Bearer ").strip()
    if s.admin_token:
        if not token or not hmac.compare_digest(token, s.admin_token):
            raise HTTPException(401, "Нужен вход в админку")
        return (x_admin or "модератор")[:40] + " (админка)"
    if not s.demo_mode:
        raise HTTPException(503, "Задайте ADMIN_TOKEN в .env, чтобы включить админку")
    return "Ольга (админка)"


def iso(d: datetime | None) -> str | None:
    return d.isoformat() + "Z" if d else None


def active_until(d: datetime | None) -> str | None:
    from ..db import now
    return iso(d) if d and d > now() else None


def listing_card(lst: Listing, fav: set[int] | None = None) -> dict:
    """Короткая карточка для ленты."""
    ph = lst.photos[0] if lst.photos else None
    return {
        "id": lst.id, "title": lst.title, "price": lst.price, "price_kind": lst.price_kind,
        "category": lst.category, "city": lst.city, "availability": lst.availability,
        "thumb": public_url(ph.thumb_key) if ph else None, "photos": len(lst.photos),
        "highlight": active_until(lst.highlight_until) is not None, "top": active_until(lst.top_until) is not None,
        "published_at": iso(lst.published_at), "bumped_at": iso(lst.bumped_at),
        "fav": bool(fav and lst.id in fav),
    }


def listing_full(lst: Listing, me: int | None = None, fav: set[int] | None = None, mod: bool = False) -> dict:
    own = me == lst.user_id
    d = listing_card(lst, fav) | {
        "description": lst.description, "delivery": lst.delivery,
        "delivery_ru": [DELIVERY.get(x, x) for x in lst.delivery], "category_ru": CATEGORY_NAME.get(lst.category, ""),
        "photos": [{"id": p.id, "url": public_url(p.key), "thumb": public_url(p.thumb_key), "w": p.width,
                    "h": p.height} for p in lst.photos],
        "views": lst.views, "status": lst.status, "status_ru": STATUS_RU.get(lst.status, lst.status),
        "created_at": iso(lst.created_at), "own": own,
        "seller": {"id": lst.user.id, "name": lst.user.name, "username": lst.user.username, "city": lst.user.city,
                   "since": iso(lst.user.created_at)},
    }
    if own or mod:
        d |= {"reject_reason": lst.reject_reason, "highlight_until": active_until(lst.highlight_until),
              "top_until": active_until(lst.top_until)}
    if mod:
        d |= {"flags": lst.flags, "ai": lst.ai, "risk": lst.risk}
    return d
