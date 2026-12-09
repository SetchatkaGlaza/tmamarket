"""Двойник LLM-модератора: /twin/llm/v1/chat/completions с тем же форматом, что у OpenAI.

Работает по тексту объявления и флагам правил (фото не смотрит — это умеет только настоящая модель).
Ничего не выдумывает: каждое замечание опирается на слова из объявления или на флаг правил.
"""
from __future__ import annotations

import json
import re
import time

from fastapi import APIRouter, Request

from .. import search
from ..moderation import BRANDS, MESSENGERS, PHONE, URL

router = APIRouter(prefix="/twin/llm/v1", include_in_schema=False)

CATEGORY_WORDS = {
    "knit": "плед вязан связа спиц крючк шарф шапк свитер носк варежк пряж текстил лен скатерт салфетк полотенц",
    "ceramics": "керамик кружк тарелк ваз глин глазур чашк пиал горшок фарфор",
    "lace": "кружев коклюш кружевниц вологодск",
    "wood": "дерев берест туес резн шкатулк доск ложк бересто короб",
    "jewelry": "серьг брош колье браслет кольц бус бисер украшен кулон",
    "candles": "свеч мыл воск арома соев бомбочк",
    "leather": "кож кошелек кошельк ремен сумк картхолдер обложк",
    "toys": "игрушк кукл мишк тильд погремушк развивающ",
    "decor": "картин декор панн постер рамк венок",
    "felt": "валенк валян войлок фетр шерст",
    "classes": "мастер-класс мастер класс урок обучен занят курс",
}
HANDMADE_PLUS = ["ручн работ", "сама", "сделал", "связал", "вылеп", "сшил", "своими рук", "на заказ", "авторск",
                 "собственн", "мастерск"]
HANDMADE_MINUS = ["оптом", "фабрик", "китая", "aliexpress", "алиэкспресс", "под реализаци", "в наличии много"]


def _cat_scores(text: str) -> dict[str, int]:
    toks = search.tokens(text)
    joined = " " + " ".join(toks) + " "
    out = {}
    for slug, words in CATEGORY_WORDS.items():
        n = 0
        for w in words.split():
            st = search.tokens(w)
            if st and (" " + st[0]) in joined:
                n += 1
        out[slug] = n
    return out


def judge(payload: dict) -> dict:
    L = payload.get("listing", {})
    flags: list[str] = payload.get("rule_flags", [])
    title, desc = L.get("title", ""), L.get("description", "")
    text = f"{title}\n{desc}"
    low = text.lower().replace("ё", "е")
    reasons: list[tuple[str, str]] = []  # (код, пояснение)

    if PHONE.search(text) or URL.search(text) or MESSENGERS.search(text) or any("Контакты" in f for f in flags):
        reasons.append(("contacts", "в тексте есть контакты, а связь по правилам идёт через кнопку «Написать»"))
    brand = next((b for b in BRANDS if re.search(rf"(?<!\w){re.escape(b)}(?!\w)", low)), None)
    if brand:
        reasons.append(("forbidden", f"упомянут бренд «{brand}» — похоже на копию"))
    if any("копия бренда" in f or "лекарства" in f or "оружие" in f or "заработ" in f or "инвестиц" in f for f in flags):
        reasons.append(("forbidden", "стоп-слово из запрещённого списка"))
    if any("другого мастера" in f for f in flags):
        reasons.append(("photos", "фото совпадает с чужим объявлением — возможно, снимки не свои"))

    plus = sum(1 for w in HANDMADE_PLUS if w in low)
    minus = sum(1 for w in HANDMADE_MINUS if w in low)
    handmade = max(0.05, min(0.98, 0.6 + 0.12 * plus - 0.25 * minus))
    if minus:
        reasons.append(("not_handmade", "по тексту похоже на перепродажу, а не на ручную работу"))

    scores = _cat_scores(text)
    cat = L.get("category", "")
    best = max(scores, key=lambda k: scores[k])
    category_ok = not (scores[best] >= 2 and scores.get(cat, 0) == 0)
    suggested = "" if category_ok else best

    fixes = []
    if len(desc.strip()) < 80:
        fixes.append("Добавьте в описание размеры, материалы и срок изготовления")
    if any(c == "contacts" for c, _ in reasons):
        fixes.append("Уберите телефон и ссылки: покупатель напишет вам через кнопку «Написать продавцу»")
    if not category_ok:
        fixes.append(f"Перенесите объявление в категорию «{payload.get('categories', {}).get(best, best)}»")

    hard = [c for c, _ in reasons if c in ("contacts", "forbidden", "photos")]
    if hard:
        verdict, reason = "reject", hard[0]
    elif reasons or not category_ok or handmade < 0.5:
        verdict, reason = "review", (reasons[0][0] if reasons else ("category" if not category_ok else "none"))
    else:
        verdict, reason = "approve", "none"
    if reasons:
        summary = "; ".join(t for _, t in reasons[:2]).capitalize() + "."
    elif not category_ok:
        summary = "Нарушений не видно, но категория, судя по тексту, другая."
    else:
        summary = "Нарушений по тексту не видно, похоже на ручную работу."
    return {"verdict": verdict, "reason": reason, "summary": summary, "category_ok": category_ok,
            "suggested_category": suggested, "handmade": round(handmade, 2), "fixes": fixes[:3]}


@router.post("/chat/completions")
async def completions(request: Request):
    body = await request.json()
    user = next(m for m in body["messages"] if m["role"] == "user")
    parts = user["content"] if isinstance(user["content"], list) else [{"type": "text", "text": user["content"]}]
    text_part = next(p["text"] for p in parts if p.get("type") == "text")
    images = sum(1 for p in parts if p.get("type") == "image_url")
    out = judge(json.loads(text_part))
    content = json.dumps(out, ensure_ascii=False)
    prompt_tokens = len(text_part) // 3 + 85 * images + 120
    return {
        "id": f"twin-{int(time.time() * 1000)}", "object": "chat.completion", "created": int(time.time()),
        "model": body.get("model", "twin-moderator"),
        "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content}}],
        "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": len(content) // 3,
                  "total_tokens": prompt_tokens + len(content) // 3},
    }
