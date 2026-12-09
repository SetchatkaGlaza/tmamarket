"""API Mini App: лента, карточка, подача, мои объявления, избранное, жалобы, продвижение, подписки."""
from __future__ import annotations

import asyncio
import secrets

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import case, delete, func, or_, select, update

from .. import images, moderation, search, services, storage
from ..config import get_settings
from ..db import Favorite, Listing, Payment, Photo, Subscription, User, now, session
from ..domain import CATEGORIES, CATEGORY_SLUGS, CITIES, DELIVERY, PRODUCTS, REPORT_REASONS
from .deps import listing_card, listing_full, tma_user

router = APIRouter(prefix="/api")


def _err(e: services.ServiceError):
    raise HTTPException(e.code, e.message)


@router.get("/meta")
async def meta():
    s = get_settings()
    async with session() as ss:
        pr = await services.prices(ss)
        counts = dict((await ss.execute(select(Listing.category, func.count()).where(Listing.status == "active")
                                        .group_by(Listing.category))).all())
    return {
        "categories": [c | {"count": counts.get(c["slug"], 0)} for c in CATEGORIES], "cities": CITIES,
        "delivery": DELIVERY, "report_reasons": REPORT_REASONS,
        "products": [{"code": k, **v, "stars": pr[k]} for k, v in PRODUCTS.items()],
        "bot_username": s.bot_username, "max_photos": s.max_photos, "max_upload_mb": s.max_upload_mb,
        "demo": s.demo_mode, "twins": {"telegram": s.bot_is_twin, "s3": s.s3_is_twin, "llm": s.llm_is_twin},
    }


@router.get("/me")
async def me(user: User = Depends(tma_user)):
    async with session() as s:
        counts = dict((await s.execute(select(Listing.status, func.count()).where(Listing.user_id == user.id)
                                       .group_by(Listing.status))).all())
        favs = await s.scalar(select(func.count()).select_from(Favorite).where(Favorite.user_id == user.id))
        subs = await s.scalar(select(func.count()).select_from(Subscription).where(Subscription.user_id == user.id))
        trusted = await moderation.is_trusted(s, user.id)
    return {"id": user.id, "name": user.name, "username": user.username, "city": user.city, "counts": counts,
            "favorites": favs, "subscriptions": subs, "trusted": trusted, "banned": user.is_banned}


async def _favs(s, uid: int) -> set[int]:
    return set((await s.scalars(select(Favorite.listing_id).where(Favorite.user_id == uid))).all())


@router.get("/listings")
async def feed(user: User = Depends(tma_user), q: str = "", category: str = "", city: str = "",
               price_min: int = 0, price_max: int = 0, availability: str = "", sort: str = "new",
               offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=50)):
    t = now()
    async with session() as s:
        stmt = select(Listing).where(Listing.status == "active")
        if category in CATEGORY_SLUGS:
            stmt = stmt.where(Listing.category == category)
        if city:
            stmt = stmt.where(Listing.city == city)
        if price_min:
            stmt = stmt.where(Listing.price >= price_min)
        if price_max:
            stmt = stmt.where(or_(Listing.price <= price_max, Listing.price_kind == "free"))
        if availability in ("ready", "order"):
            stmt = stmt.where(Listing.availability == availability)
        stmt, rank = search.apply(stmt, Listing, q, s.bind.dialect.name)
        top_first = case((Listing.top_until > t, 1), else_=0).desc()
        order = [top_first] if category in CATEGORY_SLUGS else []  # «топ категории» — внутри категории
        if sort == "price_asc":
            order += [Listing.price_kind == "free", Listing.price.asc()]
        elif sort == "price_desc":
            order += [Listing.price.desc()]
        elif rank is not None:
            order += [rank.desc(), Listing.bumped_at.desc()]
        else:
            order += [Listing.bumped_at.desc()]
        total = await s.scalar(stmt.with_only_columns(func.count(Listing.id)).order_by(None))
        rows = (await s.scalars(stmt.order_by(*order, Listing.id.desc()).offset(offset).limit(limit))).unique().all()
        fav = await _favs(s, user.id)
    return {"items": [listing_card(x, fav) for x in rows], "total": total, "offset": offset,
            "next": offset + limit if offset + limit < total else None}


@router.get("/listings/{lid}")
async def get_listing(lid: int, user: User = Depends(tma_user)):
    from ..bot import moderators
    async with session() as s:
        lst = await s.get(Listing, lid)
        is_mod = user.id in moderators()
        if lst is None or (lst.status not in ("active", "sold") and lst.user_id != user.id and not is_mod):
            raise HTTPException(404, "Объявление снято или ещё на модерации")
        if lst.user_id != user.id and lst.status == "active":
            await s.execute(update(Listing).where(Listing.id == lid).values(views=Listing.views + 1))
            await s.commit()
            await s.refresh(lst)
        fav = await _favs(s, user.id)
        more = (await s.scalars(select(Listing).where(Listing.user_id == lst.user_id, Listing.status == "active",
                                                      Listing.id != lid).order_by(Listing.bumped_at.desc()).limit(6))).all()
        seller_active = await s.scalar(select(func.count()).select_from(Listing).where(
            Listing.user_id == lst.user_id, Listing.status.in_(["active", "sold"])))
    d = listing_full(lst, user.id, fav)
    d["seller"]["listings"] = seller_active
    d["more"] = [listing_card(x, fav) for x in more]
    return d


# ---------------------------------------------------------------- фото

class UploadReq(BaseModel):
    count: int = Field(1, ge=1, le=8)
    content_type: str = "image/jpeg"


@router.post("/uploads")
async def upload_urls(body: UploadReq, request: Request, user: User = Depends(tma_user)):
    """Ссылки для прямой загрузки в S3. Браузер сжимает фото до 1600 px и кладёт по PUT."""
    ext = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/heic": "heic"}.get(body.content_type, "jpg")
    host = request.headers.get("host", "")
    out = []
    for _ in range(body.count):
        key = f"uploads/{user.id}/{secrets.token_hex(10)}.{ext}"
        out.append({"key": key, "url": storage.browser_upload_url(key, host)})
    return {"uploads": out, "max_mb": get_settings().max_upload_mb}


class PhotoReq(BaseModel):
    key: str


@router.post("/photos")
async def complete_photo(body: PhotoReq, user: User = Depends(tma_user)):
    if not body.key.startswith(f"uploads/{user.id}/") or ".." in body.key:
        raise HTTPException(403, "Чужой файл")
    st = get_settings()
    try:
        raw = await storage.get_bytes(body.key, limit=st.max_upload_mb * 1024 * 1024)
    except FileNotFoundError:
        raise HTTPException(404, "Файл не загрузился, попробуйте ещё раз") from None
    except ValueError as e:
        raise HTTPException(413, f"Фото больше {st.max_upload_mb} МБ") from e
    try:
        res = await asyncio.to_thread(images.process, raw)
    except images.BadImage as e:
        raise HTTPException(422, str(e)) from None
    base = f"p/{secrets.token_hex(10)}"
    await storage.put_bytes(base + ".webp", res["big"])
    await storage.put_bytes(base + "_t.webp", res["thumb"])
    await storage.delete(body.key)
    async with session() as s:
        ph = Photo(user_id=user.id, key=base + ".webp", thumb_key=base + "_t.webp", width=res["width"],
                   height=res["height"], phash=res["phash"])
        s.add(ph)
        await s.commit()
        return {"id": ph.id, "url": storage.public_url(ph.key), "thumb": storage.public_url(ph.thumb_key),
                "w": ph.width, "h": ph.height}


# ---------------------------------------------------------------- подача и правка

class ListingReq(BaseModel):
    category: str
    title: str
    description: str = ""
    price: int = 0
    price_kind: str = "fixed"
    availability: str = "ready"
    city: str = "Вологда"
    delivery: list[str] = []
    photo_ids: list[int]


class PrecheckReq(BaseModel):
    title: str = ""
    description: str = ""


@router.post("/precheck")
async def precheck(body: PrecheckReq, user: User = Depends(tma_user)):
    """Шаг «Предпросмотр»: подсказать автору нарушения до отправки (контакты, стоп-слова)."""
    async with session() as s:
        words = await moderation.stopwords(s)
    flags = moderation.text_flags(body.title, body.description, words)
    return {"flags": [f.__dict__ for f in flags if f.level != "info" or f.code == "short"]}


async def _save_and_submit(user: User, body: ListingReq, lid: int | None):
    async with session() as s:
        u = await s.get(User, user.id)
        lst = None
        if lid is not None:
            lst = await s.get(Listing, lid)
            if lst is None or lst.user_id != user.id:
                raise HTTPException(404, "Объявление не найдено")
        try:
            lst = await services.save_listing(s, u, body.model_dump(exclude={"photo_ids"}), body.photo_ids, lst)
        except services.ServiceError as e:
            _err(e)
        lst.status = "pending"
        await s.commit()
        lid = lst.id
    lst = await services.submit(lid, user.id)
    async with session() as s:
        lst = await s.get(Listing, lid)
        return listing_full(lst, user.id)


@router.post("/listings")
async def create_listing(body: ListingReq, user: User = Depends(tma_user)):
    return await _save_and_submit(user, body, None)


@router.put("/listings/{lid}")
async def edit_listing(lid: int, body: ListingReq, user: User = Depends(tma_user)):
    return await _save_and_submit(user, body, lid)


class StatusReq(BaseModel):
    status: str  # sold | archived | active


@router.post("/listings/{lid}/status")
async def set_status(lid: int, body: StatusReq, user: User = Depends(tma_user)):
    async with session() as s:
        lst = await s.get(Listing, lid)
        if lst is None or lst.user_id != user.id:
            raise HTTPException(404, "Объявление не найдено")
        allowed = {("active", "sold"), ("active", "archived"), ("sold", "active"), ("archived", "active"),
                   ("sold", "archived")}
        if (lst.status, body.status) not in allowed:
            raise HTTPException(409, "Так поменять статус нельзя")
        if body.status == "active" and not lst.published_at:
            raise HTTPException(409, "Объявление ещё не проходило модерацию")
        lst.status = body.status
        lst.updated_at = now()
        services.log_action(s, lst, "автор", body.status)
        await s.commit()
        return listing_full(lst, user.id)


@router.delete("/listings/{lid}")
async def delete_listing(lid: int, user: User = Depends(tma_user)):
    async with session() as s:
        lst = await s.get(Listing, lid)
        if lst is None or lst.user_id != user.id:
            raise HTTPException(404, "Объявление не найдено")
        paid = await s.scalar(select(func.count()).select_from(Payment).where(Payment.listing_id == lid,
                                                                             Payment.status == "paid"))
        if paid:  # платежи остаются в отчётах владельца — объявление уходит в архив
            lst.status = "archived"
        else:
            await s.delete(lst)
        await s.commit()
    return {"ok": True}


@router.get("/my/listings")
async def my_listings(user: User = Depends(tma_user)):
    async with session() as s:
        rows = (await s.scalars(select(Listing).where(Listing.user_id == user.id)
                                .order_by(Listing.updated_at.desc()))).unique().all()
    return {"items": [listing_full(x, user.id) for x in rows]}


# ---------------------------------------------------------------- избранное и жалобы

@router.post("/listings/{lid}/favorite")
async def add_fav(lid: int, user: User = Depends(tma_user)):
    async with session() as s:
        if not await s.get(Favorite, (user.id, lid)):
            if not await s.get(Listing, lid):
                raise HTTPException(404, "Объявление не найдено")
            s.add(Favorite(user_id=user.id, listing_id=lid))
            await s.commit()
    return {"fav": True}


@router.delete("/listings/{lid}/favorite")
async def del_fav(lid: int, user: User = Depends(tma_user)):
    async with session() as s:
        await s.execute(delete(Favorite).where(Favorite.user_id == user.id, Favorite.listing_id == lid))
        await s.commit()
    return {"fav": False}


@router.get("/my/favorites")
async def my_favs(user: User = Depends(tma_user)):
    async with session() as s:
        rows = (await s.scalars(select(Listing).join(Favorite, Favorite.listing_id == Listing.id)
                                .where(Favorite.user_id == user.id).order_by(Favorite.created_at.desc()))).unique().all()
        fav = {x.id for x in rows}
    return {"items": [listing_card(x, fav) | {"status": x.status} for x in rows]}


class ReportReq(BaseModel):
    reason: str
    comment: str = ""


@router.post("/listings/{lid}/report")
async def report(lid: int, body: ReportReq, user: User = Depends(tma_user)):
    try:
        return await services.report(user, lid, body.reason, body.comment)
    except services.ServiceError as e:
        _err(e)


# ---------------------------------------------------------------- продвижение

class PromoteReq(BaseModel):
    product: str


@router.post("/listings/{lid}/promote")
async def promote(lid: int, body: PromoteReq, user: User = Depends(tma_user)):
    try:
        pay = await services.create_payment(user, lid, body.product)
    except services.ServiceError as e:
        _err(e)
    return {"payment_id": pay.id, "invoice_link": pay.invoice_link, "stars": pay.stars}


@router.get("/payments/{pid}")
async def payment_status(pid: int, user: User = Depends(tma_user)):
    async with session() as s:
        pay = await s.get(Payment, pid)
        if pay is None or pay.user_id != user.id:
            raise HTTPException(404, "Платёж не найден")
        return {"id": pay.id, "status": pay.status, "product": pay.product, "stars": pay.stars}


# ---------------------------------------------------------------- подписки

class SubReq(BaseModel):
    query: str = ""
    category: str = ""
    city: str = ""
    price_max: int = 0


@router.get("/subscriptions")
async def list_subs(user: User = Depends(tma_user)):
    async with session() as s:
        rows = (await s.scalars(select(Subscription).where(Subscription.user_id == user.id)
                                .order_by(Subscription.created_at.desc()))).all()
    return {"items": [{"id": x.id, "title": services.sub_title(x), "query": x.query, "category": x.category,
                       "city": x.city, "price_max": x.price_max, "sent": x.sent_total} for x in rows],
            "every_min": get_settings().subscriptions_every_min}


@router.post("/subscriptions")
async def add_sub(body: SubReq, user: User = Depends(tma_user)):
    if not (body.query.strip() or body.category or body.city or body.price_max):
        raise HTTPException(422, "Задайте поиск или фильтр, на который подписаться")
    if body.category and body.category not in CATEGORY_SLUGS:
        raise HTTPException(422, "Неизвестная категория")
    async with session() as s:
        n = await s.scalar(select(func.count()).select_from(Subscription).where(Subscription.user_id == user.id))
        if n >= 10:
            raise HTTPException(409, "Не больше 10 подписок")
        sub = Subscription(user_id=user.id, query=body.query.strip()[:100], category=body.category,
                           city=body.city, price_max=max(0, body.price_max))
        s.add(sub)
        await s.commit()
        return {"id": sub.id, "title": services.sub_title(sub)}


@router.delete("/subscriptions/{sid}")
async def del_sub(sid: int, user: User = Depends(tma_user)):
    async with session() as s:
        await s.execute(delete(Subscription).where(Subscription.id == sid, Subscription.user_id == user.id))
        await s.commit()
    return {"ok": True}
