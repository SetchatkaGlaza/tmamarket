"""Живые тесты: приложение целиком с двойниками Telegram, S3 и ИИ (фикстура server поднимает uvicorn)."""
import subprocess
import sys
from pathlib import Path

import pytest

MARIA, ANNA, ILYA, OLGA = 5000001, 5000002, 5000003, 5000009


def test_health_and_twins(client):
    h = client.get("/api/health").json()
    assert h["seed"] == "done" and h["twins"] == {"telegram": True, "s3": True, "llm": True}


def test_initdata_required_and_checked(client, tma):
    assert client.get("/api/me").status_code == 401
    forged = tma(MARIA)["Authorization"].replace("5000001", "5000002")
    assert client.get("/api/me", headers={"Authorization": forged}).status_code == 401
    me = client.get("/api/me", headers=tma(MARIA)).json()
    assert me["id"] == MARIA


def test_feed_filters_and_search(client, tma):
    h = tma(MARIA)
    feed = client.get("/api/listings", headers=h).json()
    assert feed["total"] >= 15 and all(x["thumb"] for x in feed["items"])
    knit = client.get("/api/listings", params={"category": "knit"}, headers=h).json()["items"]
    assert knit and all(x["category"] == "knit" for x in knit)
    cheap = client.get("/api/listings", params={"price_max": 1500}, headers=h).json()["items"]
    assert all(x["price"] <= 1500 or x["price_kind"] == "free" for x in cheap)
    # поиск по основам: «носков» находит «носки»
    found = client.get("/api/listings", params={"q": "шерстяных носков"}, headers=h).json()["items"]
    assert found and "носки" in found[0]["title"].lower()
    page2 = client.get("/api/listings", params={"limit": 5, "offset": 5}, headers=h).json()
    assert len(page2["items"]) == 5 and page2["next"] == 10


def test_pending_listing_hidden_from_others(client, tma):
    q = client.get("/api/admin/queue").json()["items"]
    lid = q[0]["id"]
    assert client.get(f"/api/listings/{lid}", headers=tma(MARIA)).status_code == 404


def test_queue_sorted_by_risk_with_flags(client):
    d = client.get("/api/admin/queue").json()
    risks = [x["risk"] for x in d["items"]]
    assert risks == sorted(risks, reverse=True)
    lv = next(x for x in d["items"] if "Louis" in x["title"])
    assert {f["code"] for f in lv["flags"]} >= {"brand", "stopword"} and lv["ai"]["verdict"] == "reject"
    dup = next(x for x in d["items"] if any(f["code"] == "dup_photo" for f in x["flags"]))
    assert dup["similar"], "дубль фото должен показывать похожее объявление"
    assert set(d["reasons"]) >= {"contacts", "not_handmade", "forbidden", "photos"}


def test_s3_twin_checks_signature(client, tma):
    up = client.post("/api/uploads", json={"count": 1}, headers=tma(ILYA)).json()["uploads"][0]
    bad = up["url"].replace("X-Amz-Signature=", "X-Amz-Signature=0")
    assert client.put(bad, content=b"x").status_code == 403
    # чужой ключ нельзя «завершить»
    assert client.post("/api/photos", json={"key": up["key"]}, headers=tma(MARIA)).status_code == 403


def test_precheck_warns_about_contacts(client, tma):
    r = client.post("/api/precheck", json={"title": "Плед", "description": "Пишите +7 921 123 45 67, отвечу"},
                    headers=tma(ILYA)).json()
    assert any(f["code"] == "contacts" for f in r["flags"])


def test_reports_hide_listing_after_threshold(client, tma):
    adm = client.get("/api/admin/listings", params={"status": "active"}).json()["items"]
    target = next(x for x in adm if x["seller"]["id"] not in (MARIA, ANNA, ILYA) and x["category"] == "ceramics")
    for uid in (MARIA, ANNA, ILYA):
        r = client.post(f"/api/listings/{target['id']}/report", json={"reason": "stolen_photo", "comment": "тест"},
                        headers=tma(uid))
        assert r.status_code == 200, r.text
    again = client.post(f"/api/listings/{target['id']}/report", json={"reason": "fraud", "comment": ""}, headers=tma(MARIA))
    assert again.status_code == 404  # уже снято на перепроверку — для покупателей его нет
    adm = client.get("/api/admin/listings", params={"q": target["title"][:20]}).json()["items"]
    assert next(x for x in adm if x["id"] == target["id"])["status"] == "hidden"
    grp = next(g for g in client.get("/api/admin/reports").json()["items"] if g["listing"]["id"] == target["id"])
    assert len(grp["reports"]) >= 3
    # модератор решает: жалобы необоснованны → объявление возвращается
    assert client.post(f"/api/admin/reports/listing/{target['id']}", json={"action": "dismiss", "reason": ""}).status_code == 200
    assert client.get(f"/api/listings/{target['id']}", headers=tma(MARIA)).status_code == 200


def test_settings_roundtrip(client):
    s = client.get("/api/admin/settings").json()
    s["stopwords"].append({"word": "тестслово", "level": "warn", "reason": "other", "note": "проверка"})
    assert client.put("/api/admin/settings", json=s).status_code == 200
    back = client.get("/api/admin/settings").json()
    assert any(w["word"] == "тестслово" for w in back["stopwords"])


def test_ban_hides_listings(client, tma):
    users = client.get("/api/admin/users", params={"q": "Анна"}).json()["items"]
    anna = next(u for u in users if u["id"] == ANNA)
    assert anna["trusted"]
    anna_ids = {x["id"] for x in client.get("/api/admin/listings", params={"status": "active"}).json()["items"]
                if x["seller"]["id"] == ANNA}
    assert anna_ids
    r = client.post(f"/api/admin/users/{ANNA}/ban", json={"reason": "тест", "hide_listings": True})
    assert r.status_code == 200
    feed = {x["id"] for x in client.get("/api/listings", params={"limit": 50}, headers=tma(MARIA)).json()["items"]}
    assert not feed & anna_ids
    assert client.post(f"/api/admin/users/{ANNA}/unban").status_code == 200


def test_stats_and_log(client):
    st = client.get("/api/admin/stats").json()
    assert st["revenue"]["stars"] > 0 and st["moderation"]["decisions"] > 0 and len(st["daily"]) >= 7
    assert client.get("/api/admin/log", params={"limit": 5}).json()["items"]


def test_frontend_routes(client):
    if not (Path(__file__).resolve().parent.parent / "static" / "index.html").exists():
        pytest.skip("фронтенд не собран (npm run build)")
    for path in ("/", "/app/", "/app/l/5", "/app/edit/3", "/admin/"):
        r = client.get(path)
        assert r.status_code == 200 and "<div id=\"root\">" in r.text, path
    assert client.get("/api/nope").status_code == 404


def test_end_to_end_flow(server):
    """Подача → карточка в чат модераторов → одобрение кнопкой в боте → оплата звёздами → возврат."""
    script = Path(__file__).resolve().parent / "e2e_flow.py"
    r = subprocess.run([sys.executable, str(script), server], capture_output=True, text=True, timeout=180)
    assert r.returncode == 0 and "E2E OK" in r.stdout, r.stdout[-1500:] + r.stderr[-1500:]


def test_mod_cards_have_real_photos(client):
    """Карточки модераторам уходят с фото (multipart attach://), и картинка открывается."""
    st = client.get("/twin/tg/_emu/state", params={"user_id": OLGA}).json()
    group = next(c for c in st["chats"] if c["chat"]["id"] < 0)
    photos = [m["photo"][-1]["url"] for m in group["messages"] if m.get("photo")]
    assert photos and all(u.startswith("/twin/tg/_emu/file/") for u in photos)
    r = client.get(photos[0])
    assert r.status_code == 200 and r.content[:2] == b"\xff\xd8"
