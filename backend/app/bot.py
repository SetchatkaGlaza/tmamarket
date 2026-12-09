"""Telegram-бот доски (aiogram 3): вход в Mini App, уведомления, модерация кнопками, оплата звёздами.

Один и тот же код работает с настоящим Telegram и с двойником Bot API — меняется только адрес сервера.
"""
from __future__ import annotations

import asyncio
import io
import logging

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (BotCommand, BufferedInputFile, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup,
                           LabeledPrice, MenuButtonWebApp, Message, PreCheckoutQuery, WebAppInfo)
from PIL import Image
from sqlalchemy import delete, func, select

from . import services, storage
from .config import get_settings
from .db import Listing, ModCard, Payment, Subscription, User, session
from .domain import CATEGORY_NAME, PRODUCTS, REJECT_REASONS, STATUS_RU

log = logging.getLogger("bot")
router = Router()
_bot: Bot | None = None

SHORT_REASONS = {"contacts": "Контакты в тексте", "not_handmade": "Не ручная работа", "forbidden": "Запрещённый товар",
                 "photos": "Чужие / плохие фото", "duplicate": "Повтор", "category": "Не та категория",
                 "other": "Другое нарушение"}


def get_bot() -> Bot:
    global _bot
    if _bot is None:
        s = get_settings()
        api = TelegramAPIServer.from_base(s.effective_api_base)
        _bot = Bot(s.effective_bot_token, session=AiohttpSession(api=api))
    return _bot


async def close_bot() -> None:
    global _bot
    if _bot is not None:
        await _bot.session.close()
        _bot = None


def app_url(path: str = "") -> str:
    return get_settings().public_url.rstrip("/") + "/app" + path


def moderators() -> set[int]:
    from .twins.telegram import PERSONAS
    s = get_settings()
    ids = s.moderators
    if not ids and s.bot_is_twin:
        ids = {p["id"] for p in PERSONAS if p["role"] == "moderator"}
    return ids


def mod_chats() -> list[int]:
    s = get_settings()
    if s.moderation_chat_id:
        return [s.moderation_chat_id]
    if s.bot_is_twin:
        from .twins.telegram import MOD_CHAT_ID
        return [MOD_CHAT_ID]
    return sorted(moderators())


def kb(rows: list[list[tuple[str, str]]]) -> InlineKeyboardMarkup:
    """(текст, данные): данные «app:/path» — кнопка Mini App, «url:…» — ссылка, иначе callback."""
    out = []
    for row in rows:
        r = []
        for text, data in row:
            if data.startswith("app:"):
                r.append(InlineKeyboardButton(text=text, web_app=WebAppInfo(url=app_url(data[4:]))))
            elif data.startswith("url:"):
                r.append(InlineKeyboardButton(text=text, url=data[4:]))
            else:
                r.append(InlineKeyboardButton(text=text, callback_data=data))
        out.append(r)
    return InlineKeyboardMarkup(inline_keyboard=out)


def money(listing: Listing) -> str:
    if listing.price_kind == "free":
        return "цена договорная"
    p = f"{listing.price:,}".replace(",", " ") + " ₽"
    return ("от " + p) if listing.price_kind == "from" else p


async def jpeg_of(key: str, side: int = 960) -> bytes:
    """Фото для Telegram: WebP из хранилища → JPEG (sendPhoto надёжно принимает JPEG/PNG)."""
    data = await storage.get_bytes(key)
    im = Image.open(io.BytesIO(data)).convert("RGB")
    im.thumbnail((side, side))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return buf.getvalue()


async def _safe(coro):
    try:
        return await coro
    except Exception as e:  # уведомление не должно ронять основную операцию
        log.warning("Telegram: %s", e)
        return None


# ---------------------------------------------------------------- команды

@router.message(CommandStart())
async def cmd_start(m: Message, command: CommandObject):
    async with session() as s:
        await services.upsert_user(s, m.from_user.model_dump())
        await s.commit()
    arg = command.args or ""
    if arg.startswith("l_") and arg[2:].isdigit():
        await m.answer("Открываю объявление 👇", reply_markup=kb([[("Открыть объявление", f"app:/l/{arg[2:]}")]]))
        return
    await m.answer(
        "Привет! Это «Кружево» — доска мастеров ручной работы Вологодской области 🧶\n\n"
        "• Покупайте изделия напрямую у мастеров: вязание, керамика, кружево, дерево, украшения.\n"
        "• Размещайте свои работы: модератор проверит объявление, обычно в течение часа.\n"
        "• Сохраняйте поиск — я пришлю новые объявления по нему.\n\n"
        "Команды: /my — мои объявления, /subs — подписки, /help — помощь.",
        reply_markup=kb([[("🧶 Открыть доску", "app:")], [("➕ Разместить объявление", "app:/new")]]))


@router.message(Command("help"))
async def cmd_help(m: Message):
    await m.answer("Как это работает:\n1. Откройте доску кнопкой ниже.\n2. Чтобы продать — «Разместить», 4 шага.\n"
                   "3. Покупатели пишут вам в Telegram по кнопке «Написать продавцу».\n"
                   "4. Поднять объявление или выделить цветом можно за звёзды Telegram.\n\n"
                   "Правила: только ручная работа, свои фото, без телефонов и ссылок в тексте.",
                   reply_markup=kb([[("Открыть доску", "app:")]]))


@router.message(Command("my"))
async def cmd_my(m: Message):
    async with session() as s:
        rows = (await s.scalars(select(Listing).where(Listing.user_id == m.from_user.id)
                                .order_by(Listing.created_at.desc()).limit(10))).all()
    if not rows:
        await m.answer("У вас пока нет объявлений.", reply_markup=kb([[("➕ Разместить", "app:/new")]]))
        return
    lines = [f"• {lst.title} — {STATUS_RU.get(lst.status, lst.status)}" for lst in rows]
    await m.answer("Ваши объявления:\n" + "\n".join(lines), reply_markup=kb([[("Открыть «Мои объявления»", "app:/my")]]))


@router.message(Command("subs"))
async def cmd_subs(m: Message):
    async with session() as s:
        subs = (await s.scalars(select(Subscription).where(Subscription.user_id == m.from_user.id))).all()
    if not subs:
        await m.answer("Подписок нет. Задайте поиск в ленте и нажмите «🔔 Подписаться».",
                       reply_markup=kb([[("Открыть доску", "app:")]]))
        return
    rows = [[(f"✖ {services.sub_title(x)}", f"unsub:{x.id}")] for x in subs]
    await m.answer("Ваши подписки (нажмите, чтобы отписаться):", reply_markup=kb(rows))


@router.callback_query(F.data.startswith("unsub:"))
async def cb_unsub(c: CallbackQuery):
    sid = int(c.data.split(":")[1])
    async with session() as s:
        await s.execute(delete(Subscription).where(Subscription.id == sid, Subscription.user_id == c.from_user.id))
        await s.commit()
    await c.answer("Подписка удалена")
    await _safe(c.message.edit_text("Подписка удалена. /subs — остальные подписки."))


# ---------------------------------------------------------------- модерация кнопками

def card_text(listing: Listing, author: User, extra: str = "") -> str:
    flags = [f for f in (listing.flags or []) if f["level"] != "info"]
    ai = listing.ai or {}
    lines = [f"🆕 #{listing.id} · {CATEGORY_NAME.get(listing.category, listing.category)} · {listing.city}",
             f"<b>{_esc(listing.title)}</b> — {money(listing)}",
             f"Автор: {_esc(author.name)}" + (f" @{author.username}" if author.username else ""),
             "", _esc(listing.description[:350]) + ("…" if len(listing.description) > 350 else "")]
    if extra:
        lines += ["", extra]
    if flags:
        lines += ["", "Проверки:"] + [("⛔ " if f["level"] == "block" else "⚠️ ") + _esc(f["text"]) for f in flags[:5]]
    if ai.get("verdict"):
        icon = {"approve": "🟢", "review": "🟡", "reject": "🔴"}[ai["verdict"]]
        lines += ["", f"ИИ {icon} {_esc(ai.get('summary', ''))}"]
    lines += ["", f"Риск: {listing.risk}/100"]
    return "\n".join(lines)[:1024]


def _esc(t: str) -> str:
    return (t or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def mod_kb(listing_id: int) -> InlineKeyboardMarkup:
    return kb([[("✅ Одобрить", f"mod:ok:{listing_id}"), ("❌ Отклонить", f"mod:no:{listing_id}")],
               [("Открыть в админке", f"url:{get_settings().public_url.rstrip('/')}/admin/#queue/{listing_id}")]])


async def send_mod_card(listing_id: int, reason_line: str = "") -> None:
    async with session() as s:
        listing = await s.get(Listing, listing_id)
        author = await s.get(User, listing.user_id)
        text = card_text(listing, author, reason_line)
        photo = None
        if listing.photos:
            photo = await _safe(jpeg_of(listing.photos[0].key, 800))
        bot = get_bot()
        for chat in mod_chats():
            if photo:
                msg = await _safe(bot.send_photo(chat, BufferedInputFile(photo, f"l{listing_id}.jpg"), caption=text,
                                                 parse_mode="HTML", reply_markup=mod_kb(listing_id)))
            else:
                msg = await _safe(bot.send_message(chat, text, parse_mode="HTML", reply_markup=mod_kb(listing_id)))
            if msg:
                s.add(ModCard(listing_id=listing_id, chat_id=chat, message_id=msg.message_id))
        await s.commit()


async def close_mod_cards(listing_id: int, actor: str, action: str, reason: str) -> None:
    async with session() as s:
        cards = (await s.scalars(select(ModCard).where(ModCard.listing_id == listing_id))).all()
        listing = await s.get(Listing, listing_id)
        author = await s.get(User, listing.user_id)
        verdict = f"✅ Одобрено · {actor}" if action == "approve" else f"❌ Отклонено · {actor}\n{reason}"
        text = card_text(listing, author)[: 1024 - len(verdict) - 4] + "\n\n" + _esc(verdict)
        for c in cards:
            await _safe(get_bot().edit_message_caption(chat_id=c.chat_id, message_id=c.message_id, caption=text,
                                                       parse_mode="HTML", reply_markup=None))
        await s.execute(delete(ModCard).where(ModCard.listing_id == listing_id))
        await s.commit()


def _is_mod(uid: int) -> bool:
    return uid in moderators()


def _actor(c: CallbackQuery) -> str:
    return f"{c.from_user.first_name} (бот)"


@router.callback_query(F.data.startswith("mod:"))
async def cb_mod(c: CallbackQuery):
    if not _is_mod(c.from_user.id):
        await c.answer("Только для модераторов", show_alert=True)
        return
    parts = c.data.split(":")
    action, lid = parts[1], int(parts[2])
    if action == "no":
        rows = [[(SHORT_REASONS[k], f"mod:r:{lid}:{k}")] for k in REJECT_REASONS]
        rows.append([("← Назад", f"mod:back:{lid}")])
        await c.message.edit_reply_markup(reply_markup=kb(rows))
        await c.answer("Выберите причину")
        return
    if action == "back":
        await c.message.edit_reply_markup(reply_markup=mod_kb(lid))
        await c.answer()
        return
    try:
        if action == "ok":
            await services.moderate(lid, "approve", _actor(c))
            await c.answer("Опубликовано")
        elif action == "r":
            await services.moderate(lid, "reject", _actor(c), parts[3])
            await c.answer("Отклонено, автор получит причину")
    except services.ServiceError as e:
        await c.answer(e.message, show_alert=True)


# ---------------------------------------------------------------- уведомления

async def notify_author(listing: Listing, event: str) -> None:
    bot = get_bot()
    if event == "published":
        text = f"✅ Объявление «{listing.title}» опубликовано."
        rows = [[("Открыть", f"app:/l/{listing.id}")], [("🚀 Поднять в ленте", f"app:/l/{listing.id}?promote=1")]]
    elif event == "rejected":
        text = (f"❌ Объявление «{listing.title}» не прошло модерацию.\n\nПричина: {listing.reject_reason}\n\n"
                "Исправьте и отправьте снова — проверим ещё раз.")
        rows = [[("✏️ Исправить", f"app:/edit/{listing.id}")]]
    elif event == "hidden":
        text = (f"⚠️ На объявление «{listing.title}» поступили жалобы, оно скрыто до проверки модератором. "
                "Обычно это занимает до нескольких часов.")
        rows = [[("Мои объявления", "app:/my")]]
    else:
        return
    await _safe(bot.send_message(listing.user_id, text, reply_markup=kb(rows)))


async def send_subscription_hits(sub: Subscription, hits: list[Listing], total: int) -> None:
    bot = get_bot()
    head = f"🔔 Новое по подписке {services.sub_title(sub)}: {total}"
    await _safe(bot.send_message(sub.user_id, head))
    for lst in hits:
        cap = f"<b>{_esc(lst.title)}</b>\n{money(lst)} · {lst.city}"
        markup = kb([[("Открыть", f"app:/l/{lst.id}")]])
        photo = await _safe(jpeg_of(lst.photos[0].key, 720)) if lst.photos else None
        if photo:
            await _safe(bot.send_photo(sub.user_id, BufferedInputFile(photo, f"l{lst.id}.jpg"), caption=cap,
                                       parse_mode="HTML", reply_markup=markup))
        else:
            await _safe(bot.send_message(sub.user_id, cap, parse_mode="HTML", reply_markup=markup))


# ---------------------------------------------------------------- звёзды

async def create_invoice_link(pay: Payment, listing: Listing) -> str:
    p = PRODUCTS[pay.product]
    return await get_bot().create_invoice_link(
        title=p["title"][:32], description=f"«{listing.title[:60]}». {p['desc']}"[:255], payload=pay.payload,
        currency="XTR", prices=[LabeledPrice(label=p["title"], amount=pay.stars)])


async def refund(user_id: int, charge_id: str) -> None:
    await get_bot().refund_star_payment(user_id=user_id, telegram_payment_charge_id=charge_id)


@router.pre_checkout_query()
async def on_pre_checkout(q: PreCheckoutQuery):
    err = await services.pre_checkout(q.invoice_payload, q.from_user.id, q.total_amount, q.currency)
    if err:
        await q.answer(ok=False, error_message=err)
    else:
        await q.answer(ok=True)


@router.message(F.successful_payment)
async def on_paid(m: Message):
    sp = m.successful_payment
    pay = await services.payment_succeeded(sp.invoice_payload, sp.telegram_payment_charge_id, sp.total_amount,
                                           m.from_user.id)
    if pay is None:
        return
    p = PRODUCTS[pay.product]
    until = f" на {p['days']} дн." if p["days"] else ""
    await m.answer(f"⭐ Оплата получена: {pay.stars} ⭐\n«{p['title']}»{until} — готово.",
                   reply_markup=kb([[("Открыть объявление", f"app:/l/{pay.listing_id}")]]))


# ---------------------------------------------------------------- запуск

async def setup_bot() -> None:
    bot = get_bot()
    await _safe(bot.set_my_commands([BotCommand(command="start", description="Открыть доску"),
                                     BotCommand(command="my", description="Мои объявления"),
                                     BotCommand(command="subs", description="Подписки на поиск"),
                                     BotCommand(command="help", description="Как это работает")]))
    await _safe(bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="Доска", web_app=WebAppInfo(url=app_url()))))


_dp: Dispatcher | None = None


def dispatcher() -> Dispatcher:
    global _dp
    if _dp is None:  # роутер подключается к диспетчеру один раз — иначе перезапуск поллинга падает
        _dp = Dispatcher()
        _dp.include_router(router)
    return _dp


async def run_polling() -> None:
    dp = dispatcher()
    bot = get_bot()
    for attempt in range(30):  # двойник поднимается вместе с приложением — ждём, пока ответит
        try:
            await bot.get_me()
            break
        except Exception:
            await asyncio.sleep(0.5 if attempt < 10 else 2)
    await bot.delete_webhook(drop_pending_updates=False)
    await setup_bot()
    await dp.start_polling(bot, handle_signals=False, polling_timeout=20,
                           allowed_updates=["message", "callback_query", "pre_checkout_query"])


async def stats_line() -> str:
    async with session() as s:
        n = await s.scalar(select(func.count()).select_from(Listing).where(Listing.status == "pending"))
    return f"в очереди: {n}"
