"""Сквозной сценарий через двойники (на запущенном сервере): подача → карточка модератору → одобрение кнопкой
в боте → оплата звёздами → возврат. Запуск: python tests/e2e_flow.py [base_url]"""
import io
import sys
import time

import httpx
from PIL import Image, ImageDraw

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
ILYA, OLGA, MOD_CHAT = 5000003, 5000009, -1001000000001
c = httpx.Client(base_url=BASE, timeout=30)


def wait(cond, sec=15, what=""):
    for _ in range(sec * 4):
        r = cond()
        if r:
            return r
        time.sleep(0.25)
    raise AssertionError(f"не дождались: {what}")


def auth(uid):
    d = c.get("/twin/tg/_emu/initdata", params={"user_id": uid}).json()["init_data"]
    return {"Authorization": f"tma {d}"}


def picture() -> bytes:
    im = Image.new("RGB", (1400, 1000), (214, 190, 160))
    dr = ImageDraw.Draw(im)
    for i in range(0, 1400, 70):
        dr.rectangle((i, 0, i + 30, 1000), fill=(160, 120, 80))
    dr.ellipse((500, 300, 900, 700), fill=(90, 60, 40))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=85)
    return b.getvalue()


wait(lambda: c.get("/api/health").json()["seed"] == "done", 120, "демо-данные")
H = auth(ILYA)
me = c.get("/api/me", headers=H).json()
print("me:", me["name"], me.get("can_write"))

# 1. фото: presigned PUT → обработка
up = c.post("/api/uploads", json={"count": 1}, headers=H).json()["uploads"][0]
r = httpx.put(up["url"] if up["url"].startswith("http") else BASE + up["url"], content=picture(),
              headers={"Content-Type": "image/jpeg"})
assert r.status_code == 200, r.text
ph = c.post("/api/photos", json={"key": up["key"]}, headers=H)
assert ph.status_code == 200, ph.text
ph = ph.json()
print("photo:", ph["w"], ph["h"])

# 2. подача
body = {"category": "wood", "title": "Хлебница из липы с резной крышкой",
        "description": "Хлебница из массива липы, крышка с ручной резьбой. Пропитка льняным маслом. 40×25×20 см.",
        "price": 4200, "delivery": ["pickup", "post"], "city": "Сокол", "photo_ids": [ph["id"]]}
pre = c.post("/api/precheck", json={"title": body["title"], "description": body["description"]}, headers=H).json()
print("precheck:", pre)
L = c.post("/api/listings", json=body, headers=H)
assert L.status_code == 200, L.text
L = L.json()
lid = L["id"]
print("listing:", lid, L["status"])
assert L["status"] == "pending"


# 3. карточка в чате модераторов
def mod_card():
    st = c.get("/twin/tg/_emu/state", params={"user_id": OLGA}).json()
    for ch in st["chats"]:
        if ch["chat"]["id"] == MOD_CHAT:
            for m in reversed(ch["messages"]):
                kb = (m.get("reply_markup") or {}).get("inline_keyboard") or []
                for row in kb:
                    for b in row:
                        if b.get("callback_data") == f"mod:ok:{lid}":
                            return m
card = wait(mod_card, what="карточка модератору")
print("card:", (card.get("caption") or card.get("text"))[:120].replace("\n", " | "))
c.post("/twin/tg/_emu/callback", json={"user_id": OLGA, "chat_id": MOD_CHAT, "message_id": card["message_id"],
                                       "data": f"mod:ok:{lid}"})
wait(lambda: c.get(f"/api/listings/{lid}", headers=H).json()["status"] == "active", what="одобрение")
print("approved via bot ✓")


def ilya_msgs():
    st = c.get("/twin/tg/_emu/state", params={"user_id": ILYA}).json()
    return [m.get("text") or m.get("caption") or "" for m in st["chats"][0]["messages"]]
wait(lambda: any("опубликовано" in t.lower() for t in ilya_msgs()), what="уведомление автору")
print("author notified ✓")

# 4. продвижение звёздами
stars0 = c.get("/twin/tg/_emu/state", params={"user_id": ILYA}).json()["stars"]
pr = c.post(f"/api/listings/{lid}/promote", json={"product": "highlight"}, headers=H)
assert pr.status_code == 200, pr.text
pr = pr.json()
slug = pr["invoice_link"].rsplit("$", 1)[-1]
print("invoice:", pr["invoice_link"], c.get(f"/twin/tg/_emu/invoice/{slug}").json().get("title"))
pay = c.post("/twin/tg/_emu/pay", json={"user_id": ILYA, "slug": slug}).json()
assert pay["status"] == "paid", pay
wait(lambda: c.get(f"/api/payments/{pr['payment_id']}", headers=H).json()["status"] == "paid", what="оплата")
full = c.get(f"/api/listings/{lid}", headers=H).json()
stars1 = c.get("/twin/tg/_emu/state", params={"user_id": ILYA}).json()["stars"]
print("paid ✓ highlight:", full.get("highlight_until"), "stars", stars0, "→", stars1)
assert stars0 - stars1 == pr["stars"]

# 5. возврат из админки
rf = c.post(f"/api/admin/payments/{pr['payment_id']}/refund")
assert rf.status_code == 200, rf.text
stars2 = c.get("/twin/tg/_emu/state", params={"user_id": ILYA}).json()["stars"]
full = c.get(f"/api/listings/{lid}", headers=H).json()
print("refund ✓", rf.json(), "stars →", stars2, "highlight:", full.get("highlight_until"))
assert stars2 == stars0

# 6. отклонение из админки с причиной
bad = c.post("/api/listings", json=body | {"title": "Чужое фото"}, headers=H)
print("reuse photo →", bad.status_code, bad.json().get("detail"))
assert bad.status_code in (400, 409, 422)
up = c.post("/api/uploads", json={"count": 1}, headers=H).json()["uploads"][0]
httpx.put(BASE + up["url"] if up["url"].startswith("/") else up["url"], content=picture(), headers={"Content-Type": "image/jpeg"})
ph2 = c.post("/api/photos", json={"key": up["key"]}, headers=H).json()
L2 = c.post("/api/listings", json=body | {"title": "Хлебница из липы, вторая", "photo_ids": [ph2["id"]],
                                          "description": body["description"] + " Звоните +7 921 000-11-22"},
            headers=H)
assert L2.status_code == 200, L2.text
L2 = L2.json()
q = c.get("/api/admin/queue").json()["items"]
item = next(x for x in q if x["id"] == L2["id"])
print("queue flags:", [f["code"] for f in item["flags"]], "risk", item["risk"])
d = c.post(f"/api/admin/listings/{L2['id']}/decision", json={"action": "reject", "reason": "contacts"})
assert d.status_code == 200, d.text
my = c.get("/api/my/listings", headers=H).json()
mine = next(x for x in my["items"] if x["id"] == L2["id"])
print("rejected ✓", mine["status"], "—", mine.get("reject_reason"))
print("\nE2E OK")
