"""ИИ-проверка объявления через OpenAI-совместимый API (Polza AI, OpenAI, DeepSeek, локальная модель).

Модель получает текст объявления, результаты правил и до трёх превью фото и возвращает
structured output по JSON Schema. Без ключа запрос уходит в двойник по тому же протоколу.
"""
from __future__ import annotations

import base64
import json
import logging

import httpx

from .config import get_settings
from .domain import CATEGORIES, REJECT_REASONS

log = logging.getLogger("llm")

SYSTEM = (
    "Ты модератор доски объявлений мастеров ручной работы в Telegram. Правила доски: только изделия ручной "
    "работы и мастер-классы; запрещены перепродажа фабричных товаров, копии брендов, запрещённые товары, "
    "контакты в тексте (телефоны, ссылки, ники, мессенджеры), чужие фото. Оцени объявление и фото. "
    "Не выдумывай фактов, которых нет в тексте и на фото. Если сомневаешься — verdict=review. "
    "Отвечай по-русски, коротко."
)

SCHEMA = {
    "name": "moderation",
    "strict": True,
    "schema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["verdict", "reason", "summary", "category_ok", "suggested_category", "handmade", "fixes"],
        "properties": {
            "verdict": {"type": "string", "enum": ["approve", "review", "reject"]},
            "reason": {"type": "string", "enum": [*REJECT_REASONS.keys(), "none"],
                       "description": "код причины отказа, none — если нарушений нет"},
            "summary": {"type": "string", "description": "одно-два предложения для модератора"},
            "category_ok": {"type": "boolean"},
            "suggested_category": {"type": "string", "enum": ["", *[c["slug"] for c in CATEGORIES]]},
            "handmade": {"type": "number", "description": "уверенность 0–1, что это ручная работа"},
            "fixes": {"type": "array", "items": {"type": "string"}, "description": "советы автору, до 3"},
        },
    },
}


def build_messages(listing: dict, flags: list[dict], images: list[bytes]) -> list[dict]:
    payload = {
        "listing": listing,
        "categories": {c["slug"]: c["name"] for c in CATEGORIES},
        "rule_flags": [f["text"] for f in flags],
    }
    content: list[dict] = [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}]
    for img in images[:3]:
        content.append({"type": "image_url", "image_url": {
            "url": "data:image/webp;base64," + base64.b64encode(img).decode(), "detail": "low"}})
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": content}]


async def review(listing: dict, flags: list[dict], images: list[bytes]) -> dict:
    """Возвращает ответ модели + служебные поля model/tokens. При сбое — verdict=review с пометкой."""
    s = get_settings()
    body = {"model": s.llm_model if not s.llm_is_twin else "twin-moderator",
            "messages": build_messages(listing, flags, images),
            "response_format": {"type": "json_schema", "json_schema": SCHEMA},
            "temperature": 0}
    headers = {"Authorization": f"Bearer {s.llm_api_key or 'twin'}"}
    try:
        async with httpx.AsyncClient(timeout=s.llm_timeout) as c:
            r = await c.post(f"{s.effective_llm_base}/chat/completions", json=body, headers=headers)
            r.raise_for_status()
            data = r.json()
        out = json.loads(data["choices"][0]["message"]["content"])
        usage = data.get("usage") or {}
        out["model"] = data.get("model", body["model"])
        out["tokens"] = [usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)]
        out["twin"] = s.llm_is_twin
        if out.get("verdict") not in ("approve", "review", "reject"):
            raise ValueError("verdict вне схемы")
        return out
    except Exception as e:  # модель недоступна — не блокируем подачу, объявление уйдёт человеку
        log.warning("LLM недоступна: %s", e)
        return {"verdict": "review", "reason": "none", "summary": f"ИИ-проверка не выполнена: {type(e).__name__}",
                "category_ok": True, "suggested_category": "", "handmade": 0.5, "fixes": [], "error": True,
                "twin": s.llm_is_twin}
