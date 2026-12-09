"""Загрузка демо-данных: мастера, объявления за две недели, очередь модерации, жалобы, платежи, подписки.

Объявления проходят настоящие проверки (правила + модель) в порядке подачи, фото — настоящую обработку
и загрузку в S3. Очередь модерации отправляется карточками в чат модераторов.
"""
from __future__ import annotations

import io
import logging
import random
import secrets
from datetime import timedelta
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageEnhance

from .. import images, moderation, search, services, storage
from ..config import get_settings
from ..db import Favorite, Listing, ModerationLog, Payment, Photo, Report, Subscription, User, now, session
from ..domain import PRODUCTS, REJECT_REASONS
from . import data

log = logging.getLogger("seed")
PHOTOS = Path(__file__).parent / "photos"


def photo_bytes(name: str) -> bytes:
    base, _, variant = name.partition("~")
    f = PHOTOS / f"{base}.jpg"
    if f.exists():
        im = Image.open(f).convert("RGB")
    else:  # фото ещё не добавлено — заглушка со своим узором (чтобы pHash не совпадал у разных)
        r = random.Random(base)
        im = Image.new("RGB", (1024, 1024), (r.randint(200, 245), r.randint(195, 235), r.randint(185, 225)))
        dr = ImageDraw.Draw(im)
        for _ in range(14):
            x, y, w = r.randint(-200, 1000), r.randint(-200, 1000), r.randint(120, 420)
            dr.ellipse((x, y, x + w, y + w), fill=(r.randint(60, 200), r.randint(60, 190), r.randint(60, 180)))
        dr.text((40, 980), base, fill=(40, 40, 40))
    if variant == "dup":  # «украденное» фото: обрезка по краям, уменьшение, чуть ярче, сильное сжатие
        w, h = im.size
        im = im.crop((int(w * .06), int(h * .05), int(w * .95), int(h * .94))).resize((860, 860))
        im = ImageEnhance.Brightness(im).enhance(1.05)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=70 if variant else 88)
    return buf.getvalue()


async def make_photo(user_id: int, name: str, sort: int) -> Photo:
    res = images.process(photo_bytes(name))
    base = f"p/{secrets.token_hex(10)}"
    await storage.put_bytes(base + ".webp", res["big"])
    await storage.put_bytes(base + "_t.webp", res["thumb"])
    return Photo(user_id=user_id, key=base + ".webp", thumb_key=base + "_t.webp", width=res["width"],
                 height=res["height"], phash=res["phash"], sort=sort)


async def run() -> None:
    rnd = random.Random(42)
    t0 = now()
    async with session() as s:
        for uid, (fn, ln, un, city, about) in data.U.items():
            s.add(User(id=uid, first_name=fn, last_name=ln, username=un, city=city, about=about,
                       created_at=t0 - timedelta(days=rnd.randint(40, 420)), last_seen_at=t0 - timedelta(hours=rnd.randint(1, 90))))
        await s.commit()

    pending_ids: list[int] = []
    by_title: dict[str, int] = {}
    for d in sorted(data.L, key=lambda x: -x["days"]):
        created = t0 - timedelta(days=d["days"])
        async with session() as s:
            lst = Listing(user_id=d["user"], category=d["category"], title=d["title"], description=d["description"],
                          price=d.get("price", 0), price_kind=d.get("price_kind", "fixed"),
                          availability=d.get("availability", "ready"), city=data.U[d["user"]][3],
                          delivery=d.get("delivery", ["pickup"]), status="pending", created_at=created,
                          updated_at=created, views=d.get("views", 0))
            s.add(lst)
            await s.flush()
            for i, name in enumerate(d["photos"]):
                ph = await make_photo(d["user"], name, i)
                ph.listing_id, ph.created_at = lst.id, created
                s.add(ph)
            await s.flush()
            await s.refresh(lst, ["photos"])
            await search.index_listing(s, lst)
            await s.commit()
            lid = lst.id
            by_title[d["title"]] = lid

        async with session() as s:
            lst = await s.get(Listing, lid)
            user = await s.get(User, d["user"])
            flags, ai = await services.run_checks(s, lst, user)
        async with session() as s:
            lst = await s.get(Listing, lid)
            lst.flags, lst.ai = flags, ai
            lst.risk = moderation.risk_of([moderation.Flag(**f) for f in flags], ai)
            s.add(ModerationLog(listing_id=lid, user_id=d["user"], actor="автор", action="submitted", created_at=created))
            st = d["status"]
            if st == "pending":
                pending_ids.append(lid)
            else:
                decided = created + timedelta(minutes=rnd.randint(6, 95))
                trusted = await moderation.is_trusted(s, d["user"])
                if st == "rejected":
                    lst.status = "rejected"
                    lst.reject_reason = REJECT_REASONS[d["reject"]]
                    s.add(ModerationLog(listing_id=lid, user_id=d["user"], actor="Ольга (бот)", action="rejected",
                                        reason=lst.reject_reason, created_at=decided))
                else:
                    if trusted and not moderation.has_serious(flags):
                        s.add(ModerationLog(listing_id=lid, user_id=d["user"], actor="система", action="auto_published",
                                            reason="проверенный мастер, проверки чистые", created_at=created))
                        decided = created
                    else:
                        s.add(ModerationLog(listing_id=lid, user_id=d["user"],
                                            actor=rnd.choice(["Ольга (бот)", "Ольга (админка)"]), action="approved",
                                            created_at=decided))
                    lst.status, lst.published_at, lst.bumped_at = "active", decided, decided
                    if st == "sold":
                        lst.status = "sold"
                        s.add(ModerationLog(listing_id=lid, user_id=d["user"], actor="автор", action="sold",
                                            created_at=decided + timedelta(days=2)))
                    if st == "hidden":
                        lst.status = "hidden"
                        for k, (ru, reason, comment) in enumerate(d.get("reports", [])):
                            s.add(Report(listing_id=lid, user_id=ru, reason=reason, comment=comment,
                                         created_at=decided + timedelta(days=1 + k, hours=k * 3)))
                        s.add(ModerationLog(listing_id=lid, user_id=d["user"], actor="система", action="hidden",
                                            reason=f"{len(d['reports'])} жалобы — снято на перепроверку",
                                            created_at=decided + timedelta(days=1 + len(d["reports"]))))
                for product, ago in d.get("promo", []):
                    paid = t0 - timedelta(days=ago, hours=rnd.randint(1, 8))
                    pay = Payment(payload=f"{product}:{lid}:{secrets.token_hex(8)}", user_id=d["user"], listing_id=lid,
                                  product=product, stars=get_settings().prices[product], status="paid",
                                  charge_id="stxDEMO" + secrets.token_hex(10), created_at=paid, paid_at=paid)
                    if d["title"].startswith(data.REFUNDED):
                        pay.status, pay.refunded_at = "refunded", paid + timedelta(hours=2)
                    else:
                        lst.bumped_at = max(lst.bumped_at or paid, paid)
                        days = PRODUCTS[product]["days"]
                        if product == "highlight":
                            lst.highlight_until = paid + timedelta(days=days)
                        elif product == "top":
                            lst.top_until = paid + timedelta(days=days)
                    s.add(pay)
            lst.updated_at = created
            await s.commit()

    async with session() as s:
        for uid, titles in data.FAVORITES.items():
            for t in titles:
                lid = next(v for k, v in by_title.items() if k.startswith(t))
                s.add(Favorite(user_id=uid, listing_id=lid))
        for sub in data.SUBSCRIPTIONS:
            s.add(Subscription(user_id=sub["user"], query=sub.get("query", ""), category=sub.get("category", ""),
                               price_max=sub.get("price_max", 0), checked_at=t0))
        await s.commit()

    from .. import bot
    for lid in pending_ids:
        await bot.send_mod_card(lid)
    await greet_personas()
    log.info("демо загружено: %s объявлений, в очереди %s", len(data.L), len(pending_ids))


async def greet_personas() -> None:
    """В чатах эмулятора — /start от каждого персонажа, чтобы бот поздоровался."""
    st = get_settings()
    if not st.bot_is_twin:
        return
    from ..twins.telegram import PERSONAS
    async with httpx.AsyncClient(timeout=10) as c:
        for p in PERSONAS:
            await c.post(st.internal_url + "/twin/tg/_emu/send", json={"user_id": p["id"], "text": "/start"})
