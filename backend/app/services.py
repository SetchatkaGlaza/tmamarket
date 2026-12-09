"""Бизнес-логика доски: подача и модерация, жалобы, продвижение за звёзды, подписки на поиск.

Уведомления в Telegram отправляются после commit — бот не должен видеть незакоммиченные данные,
а SQLite не держит блокировку записи, пока идёт сетевой запрос.
"""
from __future__ import annotations

import logging
import secrets
from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from . import llm, moderation, search, storage
from .config import get_settings
from .db import (Listing, ModerationLog, Payment, Photo, Report, Setting, Subscription, SubscriptionHit, User,
                 now, session)
from .domain import CATEGORY_NAME, PRODUCTS, REJECT_REASONS

log = logging.getLogger("services")


class ServiceError(Exception):
    def __init__(self, message: str, code: int = 422):
        super().__init__(message)
        self.message, self.code = message, code


# ---------------------------------------------------------------- настройки (переопределяются из админки)

async def rules(s: AsyncSession) -> dict:
    st = get_settings()
    base = {"auto_publish_trusted": st.auto_publish_trusted, "trusted_after": st.trusted_after,
            "reports_to_hide": st.reports_to_hide, "ai_enabled": True}
    row = await s.get(Setting, "rules")
    return base | (row.value if row else {})


async def prices(s: AsyncSession) -> dict[str, int]:
    row = await s.get(Setting, "prices")
    return get_settings().prices | (row.value if row else {})


async def put_setting(s: AsyncSession, key: str, value: dict) -> None:
    row = await s.get(Setting, key)
    if row:
        row.value = value
    else:
        s.add(Setting(key=key, value=value))


# ---------------------------------------------------------------- пользователи

async def upsert_user(s: AsyncSession, tg: dict) -> User:
    u = await s.get(User, int(tg["id"]))
    if u is None:
        u = User(id=int(tg["id"]))
        s.add(u)
    u.first_name = tg.get("first_name", "")[:128]
    u.last_name = tg.get("last_name", "")[:128]
    u.username = tg.get("username")
    u.photo_url = tg.get("photo_url")
    if "allows_write_to_pm" in tg:
        u.can_write = bool(tg["allows_write_to_pm"])
    u.last_seen_at = now()
    return u


def log_action(s: AsyncSession, listing: Listing | None, actor: str, action: str, reason: str = "",
               user_id: int | None = None) -> None:
    s.add(ModerationLog(listing_id=listing.id if listing else None,
                        user_id=user_id if user_id is not None else (listing.user_id if listing else None),
                        actor=actor, action=action, reason=reason[:400]))


# ---------------------------------------------------------------- подача

def _clean(data: dict) -> dict:
    title = " ".join(str(data.get("title", "")).split())[:120]
    desc = str(data.get("description", "")).strip()[:3000]
    if len(title) < 5:
        raise ServiceError("Название — от 5 символов")
    if data.get("category") not in CATEGORY_NAME:
        raise ServiceError("Выберите категорию")
    price_kind = data.get("price_kind", "fixed")
    if price_kind not in ("fixed", "from", "free"):
        raise ServiceError("Неверный тип цены")
    price = int(data.get("price") or 0)
    if price_kind != "free" and not (1 <= price <= 5_000_000):
        raise ServiceError("Укажите цену от 1 ₽ или выберите «договорная»")
    delivery = [d for d in data.get("delivery", []) if d in ("pickup", "post", "courier")] or ["pickup"]
    return {"title": title, "description": desc, "category": data["category"], "price": 0 if price_kind == "free" else price,
            "price_kind": price_kind, "availability": "order" if data.get("availability") == "order" else "ready",
            "city": str(data.get("city") or "Вологда")[:64], "delivery": delivery}


async def save_listing(s: AsyncSession, user: User, data: dict, photo_ids: list[int],
                       listing: Listing | None = None) -> Listing:
    """Создать или изменить объявление и отправить на проверку. Возвращает объявление (уже с решением)."""
    if user.is_banned:
        raise ServiceError(f"Аккаунт заблокирован: {user.ban_reason or 'нарушение правил'}", 403)
    if not user.username:
        raise ServiceError("Задайте имя пользователя (username) в настройках Telegram — по нему покупатели "
                           "напишут вам. Без него кнопка «Написать продавцу» не сработает.")
    clean = _clean(data)
    st = get_settings()
    if not photo_ids:
        raise ServiceError("Добавьте хотя бы одно фото")
    if len(photo_ids) > st.max_photos:
        raise ServiceError(f"Не больше {st.max_photos} фото")
    photos = (await s.scalars(select(Photo).where(Photo.id.in_(photo_ids), Photo.user_id == user.id))).all()
    if len(photos) != len(set(photo_ids)):
        raise ServiceError("Фото не найдено — загрузите заново")
    by_id = {p.id: p for p in photos}
    for p in photos:
        if p.listing_id not in (None, listing.id if listing else None):
            raise ServiceError("Фото уже прикреплено к другому объявлению")

    if listing is None:
        listing = Listing(user_id=user.id, **clean)
        s.add(listing)
        await s.flush()
    else:
        if listing.user_id != user.id:
            raise ServiceError("Чужое объявление", 403)
        if listing.status in ("hidden",):
            raise ServiceError("Объявление на перепроверке по жалобам — дождитесь решения модератора", 409)
        for k, v in clean.items():
            setattr(listing, k, v)
        listing.updated_at = now()
        for old in list(listing.photos):
            if old.id not in by_id:
                listing.photos.remove(old)
    for i, pid in enumerate(photo_ids):
        ph = by_id[pid]
        ph.listing_id, ph.sort = listing.id, i
    await s.flush()
    await s.refresh(listing, ["photos"])
    await search.index_listing(s, listing)
    return listing


async def run_checks(s: AsyncSession, listing: Listing, user: User) -> tuple[list[dict], dict]:
    flags = moderation.flags_json(await moderation.check(s, listing, user))
    r = await rules(s)
    ai: dict = {}
    if r.get("ai_enabled", True):
        thumbs = []
        for p in listing.photos[:3]:
            try:
                thumbs.append(await storage.get_bytes(p.thumb_key))
            except Exception as e:  # фото недоступно — проверяем без него
                log.warning("превью %s недоступно: %s", p.thumb_key, e)
        ai = await llm.review({"title": listing.title, "description": listing.description, "price": listing.price,
                               "price_kind": listing.price_kind, "category": listing.category, "city": listing.city},
                              flags, thumbs)
    return flags, ai


async def submit(listing_id: int, user_id: int, actor: str = "автор") -> Listing:
    """Проверить объявление и решить: сразу в ленту или в очередь модератора. Отдельная сессия:
    вызывается после commit сохранения, сетевые запросы к модели идут без открытой транзакции записи."""
    async with session() as s:
        listing = await s.get(Listing, listing_id)
        user = await s.get(User, user_id)
        flags, ai = await run_checks(s, listing, user)
    async with session() as s:
        listing = await s.get(Listing, listing_id)
        user = await s.get(User, user_id)
        listing.flags, listing.ai = flags, ai
        listing.risk = moderation.risk_of([moderation.Flag(**f) for f in flags], ai)
        listing.reject_reason = ""
        r = await rules(s)
        trusted = await moderation.is_trusted(s, user.id)
        clean = not moderation.has_serious(flags) and ai.get("verdict") in ("approve", None)
        log_action(s, listing, actor, "submitted")
        if r["auto_publish_trusted"] and trusted and clean:
            _publish(listing)
            log_action(s, listing, "система", "auto_published", "проверенный мастер, проверки чистые")
            await s.commit()
            from . import bot
            await bot.notify_author(listing, "published")
        else:
            listing.status = "pending"
            await s.commit()
            from . import bot
            await bot.send_mod_card(listing.id)
        return listing


def _publish(listing: Listing) -> None:
    listing.status = "active"
    t = now()
    listing.published_at = listing.published_at or t
    listing.bumped_at = t
    listing.reject_reason = ""


# ---------------------------------------------------------------- модерация

async def moderate(listing_id: int, action: str, actor: str, reason: str = "", comment: str = "") -> Listing:
    async with session() as s:
        listing = await s.get(Listing, listing_id)
        if listing is None:
            raise ServiceError("Объявление не найдено", 404)
        if listing.status not in ("pending", "hidden"):
            raise ServiceError(f"Уже решено: {listing.status}", 409)
        if action == "approve":
            was_hidden = listing.status == "hidden"
            _publish(listing)
            if was_hidden:  # жалобы не подтвердились
                await s.execute(update(Report).where(Report.listing_id == listing.id, Report.status == "open")
                                .values(status="dismissed"))
            log_action(s, listing, actor, "approved", comment)
        elif action == "reject":
            if reason not in REJECT_REASONS:
                raise ServiceError("Выберите причину отказа")
            listing.status = "rejected"
            listing.reject_reason = REJECT_REASONS[reason] + (f". {comment}" if comment else "")
            await s.execute(update(Report).where(Report.listing_id == listing.id, Report.status == "open")
                            .values(status="accepted"))
            log_action(s, listing, actor, "rejected", listing.reject_reason)
        else:
            raise ServiceError("Неизвестное действие")
        await s.commit()
    from . import bot
    await bot.close_mod_cards(listing.id, actor, action, listing.reject_reason)
    await bot.notify_author(listing, "published" if action == "approve" else "rejected")
    return listing


# ---------------------------------------------------------------- жалобы

async def report(user: User, listing_id: int, reason: str, comment: str) -> dict:
    from .domain import REPORT_REASONS
    if reason not in REPORT_REASONS:
        raise ServiceError("Выберите причину")
    hidden = False
    async with session() as s:
        listing = await s.get(Listing, listing_id)
        if listing is None or listing.status != "active":
            raise ServiceError("Объявление недоступно", 404)
        if listing.user_id == user.id:
            raise ServiceError("Нельзя пожаловаться на своё объявление")
        exists = await s.scalar(select(Report.id).where(Report.listing_id == listing_id, Report.user_id == user.id))
        if exists:
            raise ServiceError("Вы уже отправили жалобу на это объявление", 409)
        s.add(Report(listing_id=listing_id, user_id=user.id, reason=reason, comment=comment[:500]))
        await s.flush()
        n = await s.scalar(select(func.count()).select_from(Report).where(
            Report.listing_id == listing_id, Report.status == "open"))
        r = await rules(s)
        if n >= r["reports_to_hide"]:
            listing.status = "hidden"
            log_action(s, listing, "система", "hidden", f"{n} жалоб(ы) — снято на перепроверку")
            hidden = True
        await s.commit()
    if hidden:
        from . import bot
        await bot.send_mod_card(listing_id, reason_line=f"⚠️ {n} жалоб(ы), объявление скрыто до решения")
        await bot.notify_author(listing, "hidden")
    return {"ok": True, "hidden": hidden}


# ---------------------------------------------------------------- продвижение за звёзды

async def create_payment(user: User, listing_id: int, product: str) -> Payment:
    if product not in PRODUCTS:
        raise ServiceError("Неизвестная услуга")
    async with session() as s:
        listing = await s.get(Listing, listing_id)
        if listing is None or listing.user_id != user.id:
            raise ServiceError("Объявление не найдено", 404)
        if listing.status != "active":
            raise ServiceError("Продвигать можно только активное объявление")
        stars = (await prices(s))[product]
        pay = Payment(payload=f"{product}:{listing_id}:{secrets.token_hex(8)}", user_id=user.id,
                      listing_id=listing_id, product=product, stars=stars)
        s.add(pay)
        await s.commit()
        from . import bot
        try:
            link = await bot.create_invoice_link(pay, listing)
        except Exception as e:
            pay.status = "failed"
            await s.commit()
            raise ServiceError(f"Telegram не создал счёт: {e}", 502) from e
        pay.invoice_link = link
        await s.commit()
        return pay


async def pre_checkout(payload: str, user_id: int, total: int, currency: str) -> str | None:
    """Ответ на pre_checkout_query: None — можно платить, иначе текст ошибки для покупателя."""
    async with session() as s:
        pay = await s.scalar(select(Payment).where(Payment.payload == payload))
        if pay is None:
            return "Счёт не найден. Откройте продвижение заново."
        if pay.status != "created":
            return "Этот счёт уже оплачен."
        if pay.user_id != user_id:
            return "Счёт выставлен другому пользователю."
        if currency != "XTR" or total != pay.stars:
            return "Сумма счёта изменилась. Откройте продвижение заново."
        listing = await s.get(Listing, pay.listing_id)
        if listing is None or listing.status != "active":
            return "Объявление снято с публикации — оплата не нужна."
    return None


async def payment_succeeded(payload: str, charge_id: str, total: int, user_id: int) -> Payment | None:
    """successful_payment: применяем услугу ровно один раз (по telegram_payment_charge_id)."""
    async with session() as s:
        dup = await s.scalar(select(Payment).where(Payment.charge_id == charge_id))
        if dup is not None:
            return None
        pay = await s.scalar(select(Payment).where(Payment.payload == payload).with_for_update())
        if pay is None or pay.status != "created" or pay.user_id != user_id or total != pay.stars:
            log.error("successful_payment не сходится со счётом: payload=%s charge=%s", payload, charge_id)
            return None
        pay.status, pay.charge_id, pay.paid_at = "paid", charge_id, now()
        listing = await s.get(Listing, pay.listing_id)
        apply_product(listing, pay.product)
        log_action(s, listing, "оплата", f"promo_{pay.product}", f"{pay.stars} ⭐")
        await s.commit()
        return pay


def apply_product(listing: Listing, product: str) -> None:
    t = now()
    listing.bumped_at = t
    days = PRODUCTS[product]["days"]
    if product == "highlight":
        listing.highlight_until = max(listing.highlight_until or t, t) + timedelta(days=days)
    elif product == "top":
        listing.top_until = max(listing.top_until or t, t) + timedelta(days=days)


async def refund(payment_id: int, actor: str) -> Payment:
    async with session() as s:
        pay = await s.get(Payment, payment_id)
        if pay is None or pay.status != "paid":
            raise ServiceError("Возврат возможен только для оплаченного платежа")
        from . import bot
        await bot.refund(pay.user_id, pay.charge_id)
        pay.status, pay.refunded_at = "refunded", now()
        listing = await s.get(Listing, pay.listing_id)
        if listing:
            if pay.product == "highlight":
                listing.highlight_until = None
            elif pay.product == "top":
                listing.top_until = None
            log_action(s, listing, actor, "refund", f"{pay.stars} ⭐")
        await s.commit()
        return pay


# ---------------------------------------------------------------- подписки

def matches(sub: Subscription, listing: Listing) -> bool:
    if sub.category and listing.category != sub.category:
        return False
    if sub.city and listing.city != sub.city:
        return False
    if sub.price_max and listing.price_kind != "free" and listing.price > sub.price_max:
        return False
    if sub.query:
        q = search.tokens(sub.query)
        have = set(search.tokens(listing.title + " " + listing.description))
        return all(any(h.startswith(t) for h in have) for t in q)
    return True


async def run_subscriptions() -> int:
    """Новые объявления по сохранённым поискам → сообщение в боте. Возвращает число отправок."""
    sent = 0
    async with session() as s:
        subs = (await s.scalars(select(Subscription))).all()
        for sub in subs:
            since = sub.checked_at
            fresh = (await s.scalars(select(Listing).where(
                Listing.status == "active", Listing.published_at > since, Listing.user_id != sub.user_id)
                .order_by(Listing.published_at))).all()
            done = set((await s.scalars(select(SubscriptionHit.listing_id).where(
                SubscriptionHit.subscription_id == sub.id))).all())
            hits = [lst for lst in fresh if lst.id not in done and matches(sub, lst)]
            sub.checked_at = now()
            for lst in hits[:5]:
                s.add(SubscriptionHit(subscription_id=sub.id, listing_id=lst.id))
            sub.sent_total += len(hits[:5])
            await s.commit()
            if hits:
                from . import bot
                await bot.send_subscription_hits(sub, hits[:5], len(hits))
                sent += len(hits[:5])
    return sent


def sub_title(sub: Subscription) -> str:
    parts = []
    if sub.query:
        parts.append(f"«{sub.query}»")
    if sub.category:
        parts.append(CATEGORY_NAME.get(sub.category, sub.category))
    if sub.city:
        parts.append(sub.city)
    if sub.price_max:
        parts.append(f"до {sub.price_max:,} ₽".replace(",", " "))
    return ", ".join(parts) or "все новые объявления"
