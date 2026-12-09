"""Чистые функции: подпись initData, автофлаги, риск, поиск, pHash, подпись S3, ИИ-двойник, подписки."""
import io
import time
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw

from app import images, moderation, search, services, storage, tg_auth
from app.twins import llm as twin_llm

TOKEN = "123456:TEST-token"
USER = {"id": 42, "first_name": "Анна", "username": "anna_knit"}


# ---------- initData

def test_initdata_roundtrip():
    d = tg_auth.validate(tg_auth.sign(USER, TOKEN), TOKEN)
    assert d["user"]["id"] == 42 and d["user"]["first_name"] == "Анна"


def test_initdata_wrong_token_or_tamper():
    s = tg_auth.sign(USER, TOKEN)
    with pytest.raises(tg_auth.InitDataError):
        tg_auth.validate(s, "999:other")
    with pytest.raises(tg_auth.InitDataError):
        tg_auth.validate(s.replace("42", "43"), TOKEN)


def test_initdata_expired_and_empty():
    old = tg_auth.sign(USER, TOKEN, auth_date=int(time.time()) - 3 * 86400)
    with pytest.raises(tg_auth.InitDataError, match="устарела"):
        tg_auth.validate(old, TOKEN, ttl=86400)
    with pytest.raises(tg_auth.InitDataError):
        tg_auth.validate("", TOKEN)


# ---------- автофлаги

def codes(title, desc):
    return {f.code: f for f in moderation.text_flags(title, desc, moderation.DEFAULT_STOPWORDS)}


@pytest.mark.parametrize("text", ["звоните +7 (921) 123-45-67", "пишите 89211234567", "мой сайт kruzhka.ru",
                                  "пишите в директ @masha_knits", "пишите в whatsapp", "восемь девять два один"])
def test_contacts_detected(text):
    f = codes("Кружка", f"Отличная кружка ручной работы, {text}, жду")
    assert f["contacts"].level == "block" and f["contacts"].reason == "contacts"


def test_clean_text_has_no_serious_flags():
    f = moderation.text_flags("Кружка с потёками глазури", "Кружка из каменной массы, объём 350 мл, "
                              "можно в посудомойку. Делаю сама в мастерской в Вологде.", moderation.DEFAULT_STOPWORDS)
    assert not moderation.has_serious(moderation.flags_json(f))


def test_stopwords_and_brand():
    f = codes("Кошелёк Louis Vuitton", "Реплика люкс, качество как оригинал, отправлю почтой")
    assert f["brand"].level == "block" and f["stopword"].reason == "forbidden"
    assert codes("Свечи оптом", "Продаю свечи оптом из Китая, есть много")["stopword"].level == "warn"


def test_short_stem_not_prefix():
    # «нож» — короткая основа, совпадает только целиком: «ножницы» не флагуются
    assert "stopword" not in codes("Чехол для ножниц", "Кожаный чехол для швейных ножниц, прошит вручную вощёной нитью")
    assert "stopword" in codes("Нож туристический", "Нож ручной ковки, рукоять из берёзы, длина клинка 12 см")


def test_caps_and_short():
    f = codes("СРОЧНО ПРОДАМ ПЛЕД", "плед")
    assert f["caps"].level == "warn" and f["short"].level == "info"


def test_risk_bounds():
    F = moderation.Flag
    assert moderation.risk_of([], {"verdict": "approve"}) == 0
    assert moderation.risk_of([F("a", "block", ""), F("b", "block", ""), F("c", "warn", "")], {"verdict": "reject"}) == 100
    assert moderation.risk_of([F("a", "warn", "")], {"verdict": "review"}) == 32


# ---------- поиск

def test_tokens_stem_russian_forms():
    assert search.tokens("Вязаные носки") == search.tokens("вязаных носков")
    assert search.tokens("и в на") == []
    assert search.tokens("Ёлка") == search.tokens("елка")


def test_fts_query():
    q = search.fts_query("кружевные салфетки")
    assert q.count("AND") == 1 and q.endswith("*")


# ---------- фото

def picture(w=900, h=700, shift=0, color=(200, 150, 90)) -> Image.Image:
    im = Image.new("RGB", (w, h), (240, 230, 215))
    d = ImageDraw.Draw(im)
    for i in range(0, w, 60):
        d.rectangle((i + shift, 0, i + shift + 25, h), fill=color)
    d.ellipse((w // 3, h // 4, w // 3 + 250, h // 4 + 250), fill=(60, 90, 120))
    return im


def jpeg(im: Image.Image, q=88) -> bytes:
    b = io.BytesIO()
    im.save(b, "JPEG", quality=q)
    return b.getvalue()


def test_phash_survives_resize_crop_recompress():
    a = images.phash(picture())
    stolen = picture().crop((20, 15, 880, 690)).resize((600, 470))
    b = images.phash(Image.open(io.BytesIO(jpeg(stolen, 60))))
    assert images.hamming(a, b) <= moderation.DUP_DISTANCE


def test_phash_differs_for_other_photo():
    other = Image.new("RGB", (900, 700), (30, 30, 30))
    ImageDraw.Draw(other).polygon([(0, 700), (450, 0), (900, 700)], fill=(250, 250, 250))
    assert images.hamming(images.phash(picture()), images.phash(other)) > moderation.DUP_DISTANCE


def test_process_makes_webp_and_rejects_small():
    out = images.process(jpeg(picture(1600, 1200)))
    assert out["big"][:4] == b"RIFF" and out["thumb"][8:12] == b"WEBP"
    with pytest.raises(images.BadImage):
        images.process(jpeg(picture(200, 150)))
    with pytest.raises(images.BadImage):
        images.process(b"not an image")


# ---------- S3 SigV4

def test_presign_verify_roundtrip():
    from urllib.parse import parse_qsl, urlsplit

    from app.config import get_settings
    s = get_settings()
    at = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
    url = storage.presign("PUT", "raw/abc.jpg", 900, endpoint="https://s3.example.ru", at=at)
    u = urlsplit(url)
    q = dict(parse_qsl(u.query))
    args = (u.netloc, s.s3_secret_key, s.s3_region, s.s3_access_key)
    assert storage.verify("PUT", u.path, q, *args, now=at) is None
    assert storage.verify("GET", u.path, q, *args, now=at) == "SignatureDoesNotMatch"
    late = datetime(2026, 11, 30, 12, 20, tzinfo=UTC)
    assert "expired" in storage.verify("PUT", u.path, q, *args, now=late)


def test_signing_key_matches_aws_example():
    # пример из документации AWS SigV4
    k = storage.signing_key("wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY", "20120215", "us-east-1", "iam")
    assert k.hex() == "f4780e2d9f65fa895f9c67b32ce1baf0b0d8a43505a000a1a9e090d414db404d"


# ---------- ИИ-двойник

def judge(title, desc, category="knit", flags=()):
    return twin_llm.judge({"listing": {"title": title, "description": desc, "category": category},
                           "rule_flags": list(flags), "categories": {"ceramics": "Керамика"}})


def test_ai_twin_verdicts():
    ok = judge("Плед крупной вязки", "Связала сама из мериноса, размер 130×170, на заказ любой цвет, срок 10 дней.")
    assert ok["verdict"] == "approve" and ok["handmade"] > 0.6
    bad = judge("Кошелёк", "Реплика Gucci, звоните +7 921 000-00-00")
    assert bad["verdict"] == "reject" and bad["reason"] in ("contacts", "forbidden")
    bulk = judge("Свечи", "Продаю свечи оптом из Китая, фабричное качество", category="candles")
    assert bulk["verdict"] == "review" and bulk["reason"] == "not_handmade"


def test_ai_twin_suggests_category():
    r = judge("Кружка из глины", "Керамическая кружка, глазурь, обжиг в печи, гончарный круг", category="knit")
    assert r["category_ok"] is False and r["suggested_category"] == "ceramics"


# ---------- подписки

def test_subscription_matches():
    sub = SimpleNamespace(category="knit", city="Вологда", price_max=5000, query="носки")
    lst = SimpleNamespace(category="knit", city="Вологда", price=1400, price_kind="fixed",
                          title="Шерстяные носки", description="С северным узором")
    assert services.matches(sub, lst)
    assert not services.matches(SimpleNamespace(**{**vars(sub), "price_max": 1000}), lst)
    assert not services.matches(SimpleNamespace(**{**vars(sub), "query": "варежки"}), lst)
    assert not services.matches(SimpleNamespace(**{**vars(sub), "city": "Череповец"}), lst)
