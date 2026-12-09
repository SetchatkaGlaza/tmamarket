"""API веб-админки: очередь модерации, жалобы, объявления, пользователи, платежи, статистика, правила."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, or_, select

from .. import moderation, search, services
from ..config import get_settings
from ..db import Favorite, Listing, ModerationLog, Payment, Photo, Report, Subscription, User, now, session
from ..domain import CATEGORY_NAME, PRODUCTS, REJECT_REASONS, REPORT_REASONS
from ..bot import moderators
from ..images import hamming
from .deps import admin_name, iso, listing_full

router = APIRouter(prefix="/api/admin")

# Сколько ₽ приносит звезда владельцу: $0.013 (условия Telegram для разработчиков) × курс ≈ 83 ₽/$
STAR_RUB = 1.08


def _err(e: services.ServiceError):
    raise HTTPException(e.code, e.message)


@router.get("/me")
async def me(name: str = Depends(admin_name)):
    s = get_settings()
    return {"name": name, "demo": s.demo_mode, "token_required": bool(s.admin_token),
            "twins": {"telegram": s.bot_is_twin, "s3": s.s3_is_twin, "llm": s.llm_is_twin},
            "llm_model": "twin-moderator" if s.llm_is_twin else s.llm_model}


async def _author_stats(s, uid: int) -> dict:
    by = dict((await s.execute(select(ModerationLog.action, func.count()).where(ModerationLog.user_id == uid)
                               .group_by(ModerationLog.action))).all())
    active = await s.scalar(select(func.count()).select_from(Listing).where(Listing.user_id == uid,
                                                                           Listing.status == "active"))
    return {"approved": by.get("approved", 0) + by.get("auto_published", 0), "rejected": by.get("rejected", 0),
            "active": active, "trusted": await moderation.is_trusted(s, uid)}


async def _similar(s, lst: Listing) -> list[dict]:
    """Объявления с похожими фото — показать модератору рядом."""
    refs = {f.get("ref") for f in (lst.flags or []) if f.get("ref")}
    if not refs:
        return []
    rows = (await s.scalars(select(Listing).where(Listing.id.in_(refs)))).unique().all()
    out = []
    mine = [p.phash for p in lst.photos]
    for r in rows:
        d = min((hamming(a, b.phash) for a in mine for b in r.photos), default=64)
        out.append({"id": r.id, "title": r.title, "status": r.status, "author": r.user.name, "distance": d,
                    "thumb": listing_full(r)["photos"][0]["thumb"] if r.photos else None})
    return out


@router.get("/queue")
async def queue(kind: str = "pending", _: str = Depends(admin_name)):
    async with session() as s:
        rows = (await s.scalars(select(Listing).where(Listing.status == kind)
                                .order_by(Listing.risk.desc(), Listing.updated_at))).unique().all()
        out = []
        for lst in rows:
            d = listing_full(lst, mod=True)
            d["author_stats"] = await _author_stats(s, lst.user_id)
            d["similar"] = await _similar(s, lst)
            reps = (await s.scalars(select(Report).where(Report.listing_id == lst.id, Report.status == "open"))).all()
            d["reports"] = [{"reason": REPORT_REASONS.get(r.reason, r.reason), "comment": r.comment,
                             "at": iso(r.created_at)} for r in reps]
            d["waiting_min"] = int((now() - lst.updated_at).total_seconds() // 60)
            out.append(d)
    return {"items": out, "reasons": REJECT_REASONS}


class Decision(BaseModel):
    action: str          # approve | reject
    reason: str = ""
    comment: str = ""


@router.post("/listings/{lid}/decision")
async def decide(lid: int, body: Decision, name: str = Depends(admin_name)):
    try:
        lst = await services.moderate(lid, body.action, name, body.reason, body.comment.strip()[:300])
    except services.ServiceError as e:
        _err(e)
    return {"id": lst.id, "status": lst.status}


@router.post("/listings/{lid}/recheck")
async def recheck(lid: int, _: str = Depends(admin_name)):
    async with session() as s:
        lst = await s.get(Listing, lid)
        if lst is None:
            raise HTTPException(404)
        user = await s.get(User, lst.user_id)
        flags, ai = await services.run_checks(s, lst, user)
    async with session() as s:
        lst = await s.get(Listing, lid)
        lst.flags, lst.ai = flags, ai
        lst.risk = moderation.risk_of([moderation.Flag(**f) for f in flags], ai)
        await s.commit()
        return listing_full(lst, mod=True)


@router.get("/listings")
async def listings(q: str = "", status: str = "", category: str = "", offset: int = 0, _: str = Depends(admin_name)):
    async with session() as s:
        stmt = select(Listing)
        if status:
            stmt = stmt.where(Listing.status == status)
        if category:
            stmt = stmt.where(Listing.category == category)
        if q.strip().isdigit():
            stmt = stmt.where(Listing.id == int(q))
        elif q.strip():
            stmt, _r = search.apply(stmt, Listing, q, s.bind.dialect.name)
        total = await s.scalar(stmt.with_only_columns(func.count(Listing.id)).order_by(None))
        rows = (await s.scalars(stmt.order_by(Listing.updated_at.desc()).offset(offset).limit(50))).unique().all()
        stats = dict((await s.execute(select(Listing.status, func.count()).group_by(Listing.status))).all())
    return {"items": [listing_full(x, mod=True) for x in rows], "total": total, "by_status": stats}


@router.get("/reports")
async def reports(status: str = "open", _: str = Depends(admin_name)):
    async with session() as s:
        rows = (await s.scalars(select(Report).where(Report.status == status).order_by(Report.created_at.desc())
                                .limit(200))).all()
        lids = {r.listing_id for r in rows}
        lst = {x.id: x for x in (await s.scalars(select(Listing).where(Listing.id.in_(lids)))).unique().all()}
        users = {u.id: u for u in (await s.scalars(select(User).where(User.id.in_({r.user_id for r in rows})))).all()}
    grouped: dict[int, dict] = {}
    for r in rows:
        L = lst.get(r.listing_id)
        if not L:
            continue
        g = grouped.setdefault(r.listing_id, {"listing": listing_full(L, mod=True), "reports": []})
        g["reports"].append({"id": r.id, "reason": REPORT_REASONS.get(r.reason, r.reason), "code": r.reason,
                             "comment": r.comment, "from": users[r.user_id].name if r.user_id in users else r.user_id,
                             "at": iso(r.created_at)})
    return {"items": sorted(grouped.values(), key=lambda g: -len(g["reports"]))}


class ReportDecision(BaseModel):
    action: str   # dismiss | hide
    reason: str = "other"


@router.post("/reports/listing/{lid}")
async def report_decision(lid: int, body: ReportDecision, name: str = Depends(admin_name)):
    """Жалобы на активное объявление: отклонить все или снять объявление с причиной."""
    async with session() as s:
        L = await s.get(Listing, lid)
        if L is None:
            raise HTTPException(404)
        reps = (await s.scalars(select(Report).where(Report.listing_id == lid, Report.status == "open"))).all()
        if body.action == "dismiss":
            for r in reps:
                r.status = "dismissed"
            restored = L.status == "hidden"  # снято автоматически по порогу жалоб → возвращаем в ленту
            if restored:
                L.status = "active"
            services.log_action(s, L, name, "reports_dismissed",
                                f"{len(reps)} жалоб" + (", объявление возвращено в ленту" if restored else ""))
            await s.commit()
            return {"ok": True}
        if L.status == "active":
            L.status = "hidden"
            await s.commit()
    try:
        await services.moderate(lid, "reject", name, body.reason, "по жалобам покупателей")
    except services.ServiceError as e:
        _err(e)
    return {"ok": True}


@router.get("/users")
async def users(q: str = "", banned: bool = False, _: str = Depends(admin_name)):
    async with session() as s:
        stmt = select(User)
        if banned:
            stmt = stmt.where(User.is_banned.is_(True))
        if q.strip():
            like = f"%{q.strip().lstrip('@')}%"
            stmt = stmt.where(or_(User.first_name.ilike(like), User.last_name.ilike(like), User.username.ilike(like)))
        rows = (await s.scalars(stmt.order_by(User.last_seen_at.desc()).limit(100))).all()
        counts = dict((await s.execute(select(Listing.user_id, func.count()).group_by(Listing.user_id))).all())
        out = []
        for u in rows:
            st = await _author_stats(s, u.id)
            out.append({"id": u.id, "name": u.name, "username": u.username, "city": u.city, "banned": u.is_banned,
                        "ban_reason": u.ban_reason, "listings": counts.get(u.id, 0), **st,
                        "created_at": iso(u.created_at), "last_seen_at": iso(u.last_seen_at)})
    return {"items": out}


class BanReq(BaseModel):
    reason: str = ""
    hide_listings: bool = True


@router.post("/users/{uid}/ban")
async def ban(uid: int, body: BanReq, name: str = Depends(admin_name)):
    async with session() as s:
        u = await s.get(User, uid)
        if u is None:
            raise HTTPException(404)
        u.is_banned, u.ban_reason = True, body.reason.strip()[:300] or "нарушение правил"
        n = 0
        if body.hide_listings:
            for L in (await s.scalars(select(Listing).where(Listing.user_id == uid,
                                                            Listing.status.in_(["active", "pending"])))).unique().all():
                L.status, L.reject_reason = "rejected", f"Автор заблокирован: {u.ban_reason}"
                n += 1
        services.log_action(s, None, name, "ban", f"{u.ban_reason}; снято объявлений: {n}", user_id=uid)
        await s.commit()
    return {"ok": True, "hidden": n}


@router.post("/users/{uid}/unban")
async def unban(uid: int, name: str = Depends(admin_name)):
    async with session() as s:
        u = await s.get(User, uid)
        if u is None:
            raise HTTPException(404)
        u.is_banned, u.ban_reason = False, ""
        services.log_action(s, None, name, "unban", user_id=uid)
        await s.commit()
    return {"ok": True}


@router.get("/payments")
async def payments(_: str = Depends(admin_name)):
    async with session() as s:
        rows = (await s.scalars(select(Payment).order_by(Payment.created_at.desc()).limit(200))).all()
        lst = {x.id: x for x in (await s.scalars(select(Listing).where(
            Listing.id.in_({p.listing_id for p in rows})))).unique().all()}
        users = {u.id: u for u in (await s.scalars(select(User).where(User.id.in_({p.user_id for p in rows})))).all()}
    return {"items": [{"id": p.id, "product": p.product, "product_ru": PRODUCTS[p.product]["title"], "stars": p.stars,
                       "rub": round(p.stars * STAR_RUB), "status": p.status, "charge_id": p.charge_id,
                       "listing_id": p.listing_id, "listing": lst[p.listing_id].title if p.listing_id in lst else "",
                       "user": users[p.user_id].name if p.user_id in users else p.user_id,
                       "created_at": iso(p.created_at), "paid_at": iso(p.paid_at)} for p in rows],
            "star_rub": STAR_RUB}


@router.post("/payments/{pid}/refund")
async def refund(pid: int, name: str = Depends(admin_name)):
    try:
        p = await services.refund(pid, name)
    except services.ServiceError as e:
        _err(e)
    except Exception as e:
        raise HTTPException(502, f"Telegram не выполнил возврат: {e}") from e
    return {"id": p.id, "status": p.status}


@router.get("/stats")
async def stats(_: str = Depends(admin_name)):
    t = now()
    since = t - timedelta(days=30)
    async with session() as s:
        by_status = dict((await s.execute(select(Listing.status, func.count()).group_by(Listing.status))).all())
        by_cat = dict((await s.execute(select(Listing.category, func.count()).where(Listing.status == "active")
                                       .group_by(Listing.category))).all())
        users_n = await s.scalar(select(func.count()).select_from(User))
        masters = await s.scalar(select(func.count(func.distinct(Listing.user_id))))
        favs = await s.scalar(select(func.count()).select_from(Favorite))
        subs = await s.scalar(select(func.count()).select_from(Subscription))
        views = await s.scalar(select(func.coalesce(func.sum(Listing.views), 0)))
        open_reports = await s.scalar(select(func.count()).select_from(Report).where(Report.status == "open"))
        logs = (await s.scalars(select(ModerationLog).where(ModerationLog.created_at >= since)
                                .order_by(ModerationLog.created_at))).all()
        pays = (await s.scalars(select(Payment).where(Payment.status == "paid", Payment.paid_at >= since))).all()
        decided = (await s.scalars(select(Listing).where(Listing.status.in_(["active", "rejected", "sold"]))
                                   )).unique().all()
        tokens = [x.ai.get("tokens") for x in decided if x.ai and x.ai.get("tokens")]

    submitted_at: dict[int, object] = {}
    waits, auto, human_ok, human_no = [], 0, 0, 0
    daily: dict[str, Counter] = defaultdict(Counter)
    for lg in logs:
        day = lg.created_at.strftime("%Y-%m-%d")
        if lg.action == "submitted":
            submitted_at[lg.listing_id] = lg.created_at
            daily[day]["submitted"] += 1
        elif lg.action in ("approved", "rejected", "auto_published"):
            daily[day]["approved" if lg.action != "rejected" else "rejected"] += 1
            if lg.action == "auto_published":
                auto += 1
            elif lg.action == "approved":
                human_ok += 1
            else:
                human_no += 1
            st = submitted_at.pop(lg.listing_id, None)
            if st and lg.action != "auto_published":
                waits.append((lg.created_at - st).total_seconds() / 60)
    for p in pays:
        daily[p.paid_at.strftime("%Y-%m-%d")]["stars"] += p.stars

    # согласие ИИ с модератором: только по решениям людей и только явные вердикты модели
    agree = total = 0
    last_human = {lg.listing_id: lg.action for lg in logs if lg.action in ("approved", "rejected")}
    for x in decided:
        v = (x.ai or {}).get("verdict")
        h = last_human.get(x.id)
        if h and v in ("approve", "reject"):
            total += 1
            agree += (v == "approve") == (h == "approved")
    days = [(t - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(13, -1, -1)]
    stars_total = sum(p.stars for p in pays)
    waits.sort()
    return {
        "by_status": by_status, "by_category": {CATEGORY_NAME.get(k, k): v for k, v in by_cat.items()},
        "users": users_n, "masters": masters, "favorites": favs, "subscriptions": subs, "views": views,
        "queue": by_status.get("pending", 0), "hidden": by_status.get("hidden", 0), "open_reports": open_reports,
        "moderation": {"decisions": auto + human_ok + human_no, "auto": auto, "approved": human_ok, "rejected": human_no,
                       "median_wait_min": round(waits[len(waits) // 2]) if waits else None,
                       "ai_agree": round(100 * agree / total) if total else None, "ai_total": total},
        "revenue": {"stars": stars_total, "rub": round(stars_total * STAR_RUB), "payments": len(pays),
                    "by_product": dict(Counter(PRODUCTS[p.product]["title"] for p in pays)), "star_rub": STAR_RUB},
        "llm": {"checks": len(tokens), "tokens_in": sum(t[0] for t in tokens), "tokens_out": sum(t[1] for t in tokens)},
        "daily": [{"day": d, **{k: daily[d].get(k, 0) for k in ("submitted", "approved", "rejected", "stars")}}
                  for d in days],
    }


@router.get("/log")
async def mod_log(limit: int = 100, _: str = Depends(admin_name)):
    async with session() as s:
        rows = (await s.scalars(select(ModerationLog).order_by(ModerationLog.id.desc()).limit(min(limit, 500)))).all()
        titles = dict((await s.execute(select(Listing.id, Listing.title).where(
            Listing.id.in_({r.listing_id for r in rows if r.listing_id})))).all())
    return {"items": [{"id": r.id, "listing_id": r.listing_id, "listing": titles.get(r.listing_id, ""),
                       "actor": r.actor, "action": r.action, "reason": r.reason, "at": iso(r.created_at)} for r in rows]}


@router.get("/settings")
async def get_rules(_: str = Depends(admin_name)):
    async with session() as s:
        words = await moderation.stopwords(s)
        return {"rules": await services.rules(s), "prices": await services.prices(s),
                "stopwords": [{"word": k, "level": v[0], "reason": v[1], "note": v[2]} for k, v in words.items()],
                "reasons": REJECT_REASONS, "moderators": sorted(moderators())}


class RulesReq(BaseModel):
    rules: dict | None = None
    prices: dict | None = None
    stopwords: list[dict] | None = None


@router.put("/settings")
async def put_rules(body: RulesReq, name: str = Depends(admin_name)):
    async with session() as s:
        if body.rules is not None:
            allowed = {"auto_publish_trusted": bool, "trusted_after": int, "reports_to_hide": int, "ai_enabled": bool}
            clean = {k: allowed[k](v) for k, v in body.rules.items() if k in allowed}
            if clean.get("trusted_after", 1) < 1 or clean.get("reports_to_hide", 1) < 1:
                raise HTTPException(422, "Значения должны быть от 1")
            await services.put_setting(s, "rules", (await services.rules(s)) | clean)
        if body.prices is not None:
            pr = {k: int(v) for k, v in body.prices.items() if k in PRODUCTS}
            if any(not 1 <= v <= 10000 for v in pr.values()):
                raise HTTPException(422, "Цена — от 1 до 10 000 звёзд")
            await services.put_setting(s, "prices", (await services.prices(s)) | pr)
        if body.stopwords is not None:
            words = {}
            for w in body.stopwords:
                key = str(w.get("word", "")).strip().lower()
                if not key:
                    continue
                level = w.get("level") if w.get("level") in ("block", "warn") else "warn"
                reason = w.get("reason") if w.get("reason") in REJECT_REASONS or w.get("reason") == "fraud" else "other"
                words[key] = [level, reason, str(w.get("note", ""))[:80] or key]
            await services.put_setting(s, "stopwords", words)
        services.log_action(s, None, name, "settings", ", ".join(k for k, v in body.model_dump().items() if v is not None))
        await s.commit()
    return await get_rules(name)


@router.post("/subscriptions/run")
async def run_subs(_: str = Depends(admin_name)):
    return {"sent": await services.run_subscriptions()}


@router.get("/photo-dups")
async def photo_dups(_: str = Depends(admin_name)):
    """Все пары фото разных авторов с похожим pHash — для разбора «украденных» снимков."""
    async with session() as s:
        rows = (await s.execute(select(Photo.id, Photo.phash, Photo.listing_id, Listing.user_id, Listing.title)
                                .join(Listing, Listing.id == Photo.listing_id))).all()
    pairs = []
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            if a.user_id != b.user_id and a.listing_id != b.listing_id:
                d = hamming(a.phash, b.phash)
                if d <= moderation.DUP_DISTANCE:
                    pairs.append({"a": a.listing_id, "a_title": a.title, "b": b.listing_id, "b_title": b.title, "distance": d})
    return {"pairs": pairs}
