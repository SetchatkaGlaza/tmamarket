"""Автопроверки объявления: правила + ИИ → флаги, риск и решение (в очередь или сразу в ленту).

Окончательное «нет» всегда говорит человек: правила и модель только сортируют очередь
и подсказывают модератору причину. Сразу публикуются лишь чистые объявления проверенных мастеров.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from . import search
from .config import get_settings
from .db import Listing, ModerationLog, Photo, Setting, User
from .images import hamming

DUP_DISTANCE = 10  # из 64 бит; пересжатое/уменьшенное фото даёт 0–4, обрезка по 5 % с краёв — 8–10; сильная обрезка и зеркало не ловятся

DEFAULT_STOPWORDS = {
    # основа/фраза → (уровень, код причины, пояснение)
    "реплик": ("block", "forbidden", "копия бренда"),
    "копия бренд": ("block", "forbidden", "копия бренда"),
    "люкс копи": ("block", "forbidden", "копия бренда"),
    "оптом": ("warn", "not_handmade", "оптовая продажа"),
    "из китая": ("warn", "not_handmade", "перепродажа"),
    "aliexpress": ("warn", "not_handmade", "перепродажа"),
    "алиэкспресс": ("warn", "not_handmade", "перепродажа"),
    "фабричн": ("warn", "not_handmade", "фабричное производство"),
    "под реализаци": ("warn", "not_handmade", "перепродажа"),
    "лекарств": ("block", "forbidden", "лекарства"),
    "бад": ("block", "forbidden", "БАДы"),
    "оруж": ("block", "forbidden", "оружие"),
    "нож": ("warn", "forbidden", "холодное оружие? проверьте"),
    "заработ": ("block", "forbidden", "предложение заработка"),
    "инвестиц": ("block", "forbidden", "инвестиции"),
    "казино": ("block", "forbidden", "азартные игры"),
    "предоплат 100": ("warn", "fraud", "полная предоплата — частая схема мошенников"),
    "только предоплат": ("warn", "fraud", "полная предоплата — частая схема мошенников"),
}
BRANDS = ["gucci", "chanel", "louis vuitton", "dior", "prada", "hermes", "nike", "adidas", "disney", "pandora",
          "гуччи", "шанель", "луи виттон", "диор", "найк", "адидас", "дисней", "пандора"]

PHONE = re.compile(r"(?<!\d)(?:\+7|8|7)[\s\-()]*\d{3}[\s\-()]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}(?!\d)")
URL = re.compile(r"(?i)\b(?:https?://|www\.)\S+|\b[\w-]+\.(?:ru|рф|com|net|org|me|su|io|shop|store)\b(?:/\S*)?")
HANDLE = re.compile(r"(?<![\w.])@[A-Za-z][A-Za-z0-9_]{3,}")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
MESSENGERS = re.compile(r"(?i)(whats\s?app|вотс?апп?|ватс?апп?|viber|вайбер|вк\b|вконтакте|инст(?:а|аграм)|insta(?:gram)?|"
                        r"пиши(?:те)?\s+в\s+(?:лс|личку|директ)|звони(?:те)?)")
DIGITS_WORDS = re.compile(r"(?i)(?:восемь|девять|ноль|семь)[\s,.-]+(?:девять|восемь|ноль|один|два|три)")


@dataclass
class Flag:
    code: str     # contacts | stopword | brand | dup_photo | dup_own | price_low | new_author | banned | caps | short
    level: str    # block | warn | info
    text: str
    reason: str = ""  # код причины отказа (REJECT_REASONS), если флаг подтвердится
    ref: int | None = None  # id связанного объявления (дубль)


WEIGHT = {"block": 45, "warn": 20, "info": 4}


async def stopwords(s: AsyncSession) -> dict[str, tuple[str, str, str]]:
    row = await s.get(Setting, "stopwords")
    if row is None:
        return dict(DEFAULT_STOPWORDS)
    return {k: tuple(v) for k, v in row.value.items()}


def stem_hit(key: list[str], toks: list[str]) -> bool:
    """Ключ из нескольких основ ищется подряд. Основа от 5 букв — как префикс, короче — целиком
    («нож» не совпадёт с «ножницы», «реплик» совпадёт с «репликой»)."""
    if not key:
        return False

    def eq(k: str, t: str) -> bool:
        return t == k or (len(k) >= 5 and t.startswith(k))

    n = len(key)
    return any(all(eq(key[j], toks[i + j]) for j in range(n)) for i in range(len(toks) - n + 1))


def text_flags(title: str, description: str, words: dict) -> list[Flag]:
    out: list[Flag] = []
    full = f"{title}\n{description}"
    low = full.lower().replace("ё", "е")
    found = []
    for rx, what in ((PHONE, "телефон"), (EMAIL, "почта"), (URL, "ссылка"), (HANDLE, "ник"), (MESSENGERS, "мессенджер"),
                     (DIGITS_WORDS, "номер словами")):
        m = rx.search(full)
        if m:
            found.append(f"{what} «{m.group(0).strip()[:40]}»")
    if found:
        out.append(Flag("contacts", "block", "Контакты в тексте: " + ", ".join(found[:3]), "contacts"))
    toks = search.tokens(full)
    seen = set()
    for key, (level, reason, why) in words.items():
        if stem_hit(search.tokens(key), toks) and why not in seen:
            seen.add(why)
            out.append(Flag("stopword", level, f"Стоп-слово «{key}»: {why}", reason))
    for b in BRANDS:
        if re.search(rf"(?<![\w]){re.escape(b)}(?![\w])", low):
            out.append(Flag("brand", "block", f"Чужой бренд «{b}» — возможна подделка", "forbidden"))
            break
    letters = [c for c in title if c.isalpha()]
    if len(letters) >= 8 and sum(c.isupper() for c in letters) / len(letters) > 0.7:
        out.append(Flag("caps", "warn", "Заголовок капслоком"))
    if title.count("!") >= 3 or description.count("!!!") >= 1:
        out.append(Flag("caps", "info", "Много восклицательных знаков"))
    if len(description.strip()) < 40:
        out.append(Flag("short", "info", "Короткое описание: меньше 40 знаков"))
    return out


async def photo_flags(s: AsyncSession, listing: Listing) -> list[Flag]:
    """Дубли фото по pHash: с чужими объявлениями — блок (чужие фото), со своими — повтор."""
    out: list[Flag] = []
    mine = [p.phash for p in listing.photos]
    if not mine:
        return [Flag("no_photo", "block", "Нет фото", "photos")]
    rows = (await s.execute(
        select(Photo.phash, Photo.listing_id, Listing.user_id, Listing.status)
        .join(Listing, Listing.id == Photo.listing_id)
        .where(Photo.listing_id != listing.id, Listing.status.in_(["active", "pending", "sold", "hidden", "rejected"]))
    )).all()
    other_hit: tuple[int, int] | None = None
    own_hit: tuple[int, int] | None = None
    for ph, lid, uid, _st in rows:
        d = min(hamming(ph, m) for m in mine)
        if d <= DUP_DISTANCE:
            if uid != listing.user_id:
                if other_hit is None or d < other_hit[1]:
                    other_hit = (lid, d)
            elif own_hit is None or d < own_hit[1]:
                own_hit = (lid, d)
    if other_hit:
        out.append(Flag("dup_photo", "block",
                        f"Фото совпадает с объявлением #{other_hit[0]} другого мастера (отличие {other_hit[1]} из 64 бит)",
                        "photos", other_hit[0]))
    if own_hit:
        out.append(Flag("dup_own", "warn", f"Фото уже есть в вашем объявлении #{own_hit[0]} — возможно, повтор",
                        "duplicate", own_hit[0]))
    return out


async def context_flags(s: AsyncSession, listing: Listing, user: User) -> list[Flag]:
    out: list[Flag] = []
    if user.is_banned:
        out.append(Flag("banned", "block", f"Автор заблокирован: {user.ban_reason or 'без причины'}", "other"))
    # повтор заголовка у того же автора
    same = await s.scalar(select(Listing.id).where(
        Listing.user_id == listing.user_id, Listing.id != listing.id,
        Listing.status.in_(["active", "pending"]), func.lower(Listing.title) == listing.title.lower()).limit(1))
    if same:
        out.append(Flag("dup_own", "warn", f"Такое же название у вашего объявления #{same}", "duplicate", same))
    # цена сильно ниже медианы категории (минимум 5 активных объявлений)
    if listing.price_kind != "free" and listing.price > 0:
        prices = sorted((await s.scalars(select(Listing.price).where(
            Listing.category == listing.category, Listing.status == "active", Listing.price > 0))).all())
        if len(prices) >= 5:
            med = prices[len(prices) // 2]
            if listing.price < med * 0.15:
                out.append(Flag("price_low", "warn",
                                f"Цена {listing.price} ₽ сильно ниже обычной для категории (медиана {med} ₽)", "other"))
    approved = await approved_count(s, user.id)
    if approved == 0:
        out.append(Flag("new_author", "info", "Первое объявление автора"))
    return out


async def approved_count(s: AsyncSession, user_id: int) -> int:
    return await s.scalar(select(func.count()).select_from(ModerationLog).where(
        ModerationLog.user_id == user_id, ModerationLog.action.in_(["approved", "auto_published"]))) or 0


async def is_trusted(s: AsyncSession, user_id: int) -> bool:
    st = get_settings()
    rejected = await s.scalar(select(func.count()).select_from(ModerationLog).where(
        ModerationLog.user_id == user_id, ModerationLog.action == "rejected")) or 0
    return rejected == 0 and await approved_count(s, user_id) >= st.trusted_after


def risk_of(flags: list[Flag], ai: dict) -> int:
    r = sum(WEIGHT[f.level] for f in flags)
    r += {"reject": 35, "review": 12, "approve": -8}.get(ai.get("verdict", ""), 0)
    return max(0, min(100, r))


async def check(s: AsyncSession, listing: Listing, user: User) -> list[Flag]:
    words = await stopwords(s)
    flags = text_flags(listing.title, listing.description, words)
    flags += await photo_flags(s, listing)
    flags += await context_flags(s, listing, user)
    return flags


def flags_json(flags: list[Flag]) -> list[dict]:
    return [asdict(f) for f in flags]


def has_serious(flags: list[dict]) -> bool:
    return any(f["level"] in ("block", "warn") for f in flags)
