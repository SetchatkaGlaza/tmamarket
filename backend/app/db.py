"""Модель данных. SQLite по умолчанию, PostgreSQL — через DATABASE_URL."""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, datetime

from sqlalchemy import (JSON, BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, String, Text,
                        UniqueConstraint, event, text)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from .config import get_settings


def now() -> datetime:
    """UTC без tzinfo: одинаково в SQLite и PostgreSQL."""
    return datetime.now(UTC).replace(tzinfo=None)


class Base(DeclarativeBase):
    type_annotation_map = {dict: JSON, list: JSON}


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)  # Telegram user id
    first_name: Mapped[str] = mapped_column(String(128), default="")
    last_name: Mapped[str] = mapped_column(String(128), default="")
    username: Mapped[str | None] = mapped_column(String(64))
    photo_url: Mapped[str | None] = mapped_column(String(512))
    city: Mapped[str] = mapped_column(String(64), default="Вологда")
    about: Mapped[str] = mapped_column(String(300), default="")
    is_banned: Mapped[bool] = mapped_column(Boolean, default=False)
    ban_reason: Mapped[str] = mapped_column(String(300), default="")
    can_write: Mapped[bool] = mapped_column(Boolean, default=True)  # разрешил ли писать боту (allows_write_to_pm)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    @property
    def name(self) -> str:
        return (self.first_name + " " + self.last_name).strip() or (self.username or f"id{self.id}")


class Listing(Base):
    __tablename__ = "listings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    category: Mapped[str] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    price: Mapped[int] = mapped_column(Integer, default=0)            # ₽, 0 — «договорная»
    price_kind: Mapped[str] = mapped_column(String(12), default="fixed")  # fixed | from | free
    availability: Mapped[str] = mapped_column(String(12), default="ready")  # ready | order
    city: Mapped[str] = mapped_column(String(64), default="Вологда", index=True)
    delivery: Mapped[list] = mapped_column(JSON, default=list)        # ["pickup", "post", "courier"]
    # draft → pending → active → sold | archived;  pending → rejected → (правка) → pending
    status: Mapped[str] = mapped_column(String(12), default="pending", index=True)
    reject_reason: Mapped[str] = mapped_column(String(400), default="")
    flags: Mapped[list] = mapped_column(JSON, default=list)           # автопроверки [{code, level, text}]
    ai: Mapped[dict] = mapped_column(JSON, default=dict)              # ответ модели {verdict, reasons, …}
    risk: Mapped[int] = mapped_column(Integer, default=0)             # 0–100, порядок очереди модерации
    search_text: Mapped[str] = mapped_column(Text, default="")        # основы слов для поиска в SQLite
    views: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    published_at: Mapped[datetime | None] = mapped_column(DateTime)
    bumped_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)  # сортировка ленты
    highlight_until: Mapped[datetime | None] = mapped_column(DateTime)
    top_until: Mapped[datetime | None] = mapped_column(DateTime)

    user: Mapped[User] = relationship(lazy="joined")
    photos: Mapped[list[Photo]] = relationship(order_by="Photo.sort", lazy="selectin",
                                               cascade="all, delete-orphan", back_populates="listing")

    __table_args__ = (Index("ix_listings_feed", "status", "bumped_at"),)


class Photo(Base):
    __tablename__ = "photos"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, index=True)
    listing_id: Mapped[int | None] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(200))          # большое WebP 1280px
    thumb_key: Mapped[str] = mapped_column(String(200))    # превью WebP 400px
    width: Mapped[int] = mapped_column(Integer, default=0)
    height: Mapped[int] = mapped_column(Integer, default=0)
    phash: Mapped[str] = mapped_column(String(16), index=True)  # перцептивный хэш, 64 бита hex
    sort: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    listing: Mapped[Listing | None] = relationship(back_populates="photos")


class Favorite(Base):
    __tablename__ = "favorites"
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Report(Base):
    __tablename__ = "reports"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(BigInteger)
    reason: Mapped[str] = mapped_column(String(32))
    comment: Mapped[str] = mapped_column(String(500), default="")
    status: Mapped[str] = mapped_column(String(12), default="open")  # open | accepted | dismissed
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("listing_id", "user_id", name="uq_report_once"),)


class Payment(Base):
    __tablename__ = "payments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    payload: Mapped[str] = mapped_column(String(64), unique=True)     # invoice_payload, связывает счёт с заказом
    user_id: Mapped[int] = mapped_column(BigInteger, index=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), index=True)
    product: Mapped[str] = mapped_column(String(16))                  # bump | highlight | top
    stars: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12), default="created")  # created | paid | refunded | failed
    charge_id: Mapped[str | None] = mapped_column(String(128), unique=True)  # telegram_payment_charge_id
    invoice_link: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime)
    refunded_at: Mapped[datetime | None] = mapped_column(DateTime)


class Subscription(Base):
    __tablename__ = "subscriptions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, index=True)
    query: Mapped[str] = mapped_column(String(100), default="")
    category: Mapped[str] = mapped_column(String(32), default="")
    city: Mapped[str] = mapped_column(String(64), default="")
    price_max: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    checked_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    sent_total: Mapped[int] = mapped_column(Integer, default=0)


class SubscriptionHit(Base):
    """Что уже отправлено по подписке — чтобы не прислать дважды."""
    __tablename__ = "subscription_hits"
    subscription_id: Mapped[int] = mapped_column(ForeignKey("subscriptions.id", ondelete="CASCADE"), primary_key=True)
    listing_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class ModerationLog(Base):
    __tablename__ = "moderation_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    listing_id: Mapped[int | None] = mapped_column(Integer, index=True)
    user_id: Mapped[int | None] = mapped_column(BigInteger)          # автор объявления / пользователь
    actor: Mapped[str] = mapped_column(String(64))                   # «система», «ИИ», «Ольга (бот)», «админка»
    action: Mapped[str] = mapped_column(String(24))                  # submitted | approved | rejected | auto_published | hidden | ban …
    reason: Mapped[str] = mapped_column(String(400), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)


class ModCard(Base):
    """Сообщение-карточка в чате модераторов — чтобы отредактировать его после решения."""
    __tablename__ = "mod_cards"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    listing_id: Mapped[int] = mapped_column(Integer, index=True)
    chat_id: Mapped[int] = mapped_column(BigInteger)
    message_id: Mapped[int] = mapped_column(Integer)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)


# ---------------------------------------------------------------- engine

_engine = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def engine():
    global _engine, _sessionmaker
    if _engine is None:
        s = get_settings()
        url = s.database_url
        kw: dict = {}
        if url.startswith("sqlite"):
            s.data_dir.mkdir(parents=True, exist_ok=True)
            kw["connect_args"] = {"timeout": 30}
        else:
            kw.update(pool_size=10, max_overflow=10, pool_pre_ping=True)
        _engine = create_async_engine(url, **kw)
        if url.startswith("sqlite"):
            @event.listens_for(_engine.sync_engine, "connect")
            def _pragmas(conn, _):
                cur = conn.cursor()
                cur.execute("PRAGMA journal_mode=WAL")
                cur.execute("PRAGMA foreign_keys=ON")
                cur.execute("PRAGMA busy_timeout=30000")
                cur.close()
        _sessionmaker = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


def is_pg() -> bool:
    return engine().dialect.name == "postgresql"


@asynccontextmanager
async def session():
    engine()
    assert _sessionmaker is not None
    async with _sessionmaker() as s:
        yield s


async def init_db():
    from . import search
    async with engine().begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        for stmt in search.ddl(engine().dialect.name):
            await conn.execute(text(stmt))


async def reset_engine():
    global _engine, _sessionmaker
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _sessionmaker = None
