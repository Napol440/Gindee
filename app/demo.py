"""Demo mode: try every feature without an AI key or real data.

Turn it on with DEMO_MODE=true. Then:
- If no OPENROUTER_API_KEY is set, AI calls are answered by a stand-in that
  builds realistic replies from the Thai food table (typed meals are matched to
  real dishes; photos get a sample plate; tips and micronutrients follow simple
  nutrition rules). The app shows a "Demo" label so nobody mistakes them for
  real AI answers. With a real key, the real model is used as normal.
- load_demo() (POST /api/demo/load) fills the current user with two weeks of
  sample data, Premium, a meal plan and a demo family circle.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from app import db
from app.config import settings


def ai_mode() -> str:
    """'real' with a key, 'demo' with the stand-in, 'off' otherwise."""
    if settings.openrouter_api_key:
        return "real"
    return "demo" if settings.demo_mode else "off"


def ai_available() -> bool:
    return ai_mode() != "off"


# ---------------------------------------------------------------------------
# Stand-in AI
# ---------------------------------------------------------------------------

def _table() -> dict[str, dict]:
    from app.features import food_scan
    return {e["dish_en"]: e for e in food_scan._load_table() if (e.get("per_100g") or {}).get("kcal") is not None}


def _grams(name: str) -> int:
    n = name.lower()
    if "tea" in n:
        return 250
    if any(w in n for w in ("som tum", "larb", "nam tok", "satay", "gai yang", "moo yang", "morning glory")):
        return 200
    return 320


def _item(entry: dict, grams: Optional[int] = None) -> dict:
    g = grams or _grams(entry["dish_en"])
    p, f = entry["per_100g"], g / 100
    return {"name_en": entry["dish_en"], "name_th": entry.get("dish_th", ""), "estimated_grams": g,
            "calories_kcal": round(p["kcal"] * f), "protein_g": round(p["protein_g"] * f, 1),
            "carbs_g": round(p["carbs_g"] * f, 1), "fat_g": round(p["fat_g"] * f, 1)}


PHOTO_PLATES = [
    ["Pad Kra Pao with minced pork and fried egg", "Thai iced tea"],
    ["Khao Man Gai (chicken rice)"],
    ["Som Tum (green papaya salad)", "Gai Yang (grilled chicken)"],
    ["Pad Thai with shrimp"],
    ["Green curry with chicken"],
    ["Tom Yum Goong", "Pineapple fried rice"],
]
_SPLIT = re.compile(r",|\+|&|/|\band\b|\bwith\b|\bplus\b|กับ|และ|\n", re.I)
_GREETING = re.compile(r"^\s*(hi|hello|hey|thanks?|thank you|ok|okay|test|สวัสดี|ขอบคุณ|โอเค)\b", re.I)


def _photo_reply(image_bytes: bytes) -> dict:
    plate = PHOTO_PLATES[int(hashlib.sha256(image_bytes or b"").hexdigest(), 16) % len(PHOTO_PLATES)]
    t = _table()
    return {"is_food": True, "items": [_item(t[n]) for n in plate if n in t], "confidence": "medium",
            "notes": "Demo mode: sample plate (no AI key set), not read from your photo."}


def _text_reply(text: str) -> dict:
    from app.features.food_scan import match_dish
    text = re.sub(r"^Meal description:\s*", "", text or "").strip()
    if not text or _GREETING.match(text):
        return {"is_food": False, "items": [], "confidence": "high", "notes": ""}
    items, unknown = [], []
    for part in _SPLIT.split(text):
        part = re.sub(r"\b\d+\s*(plates?|bowls?|cups?|glass(es)?)\b|\d+\s*(จาน|ชาม|แก้ว)|^\s*\d+\s*x?\s+", "", part).strip(" .")
        if len(part) < 2:
            continue
        found = [match_dish(part, part)]
        if not found[0] and " " in part:  # "ข้าวผัดกะเพรา ไข่ดาว": try each word, drop leftovers like toppings
            found = [match_dish(w, w) for w in part.split()]
        found = [e for e in found if e and (e.get("per_100g") or {}).get("kcal") is not None]
        if found:
            items += [_item(e) for e in found if all(e["dish_en"] != i["name_en"] for i in items)]
        else:
            unknown.append(part)
    for part in unknown[:3]:  # rough guess for dishes the table doesn't know
        items.append({"name_en": part[:60], "name_th": "", "estimated_grams": 250, "calories_kcal": 350,
                      "protein_g": 14, "carbs_g": 42, "fat_g": 13})
    if not items:
        return {"is_food": False, "items": [], "confidence": "low", "notes": ""}
    return {"is_food": True, "items": items[:6], "confidence": "medium" if not unknown else "low",
            "notes": "Demo mode: estimated from the Thai food table (no AI key set)."}


SWAPS = [  # keyword, (current, alternative, benefit) en, th, kcal change
    (r"fried egg|ไข่ดาว", ("Fried egg", "Boiled egg", "Same protein, less oil"),
     ("ไข่ดาว", "ไข่ต้ม", "โปรตีนเท่าเดิม น้ำมันน้อยลง"), -60),
    (r"iced tea|ชาเย็น|sweet", ("Thai iced tea", "Unsweetened iced tea", "Cuts about 6 tsp of sugar"),
     ("ชาเย็น", "ชาไม่หวาน", "ลดน้ำตาลได้ราว 6 ช้อนชา"), -110),
    (r"curry|แกง|massaman|coconut", ("Coconut curry", "Clear soup (tom jued)", "Much less saturated fat"),
     ("แกงกะทิ", "แกงจืด", "ไขมันอิ่มตัวน้อยลงมาก"), -150),
    (r"mango sticky|ข้าวเหนียวมะม่วง", ("Mango sticky rice", "Fresh mango", "Skips the coconut cream and sugar"),
     ("ข้าวเหนียวมะม่วง", "มะม่วงสด", "ไม่มีกะทิและน้ำตาลเพิ่ม"), -220),
    (r"pork|moo|หมู", ("Pork", "Chicken breast", "Leaner protein"), ("หมู", "อกไก่", "โปรตีนไขมันต่ำกว่า"), -60),
    (r"fried rice|ข้าวผัด|pad thai|ผัดไทย", ("Full plate", "Ask for less oil and extra vegetables", "Less oil, more fibre"),
     ("จานปกติ", "สั่งน้ำมันน้อย เพิ่มผัก", "น้ำมันน้อยลง ใยอาหารมากขึ้น"), -90),
    (r"rice|ข้าว", ("White rice", "Half rice or brown rice", "More fibre, fewer calories"),
     ("ข้าวขาว", "ข้าวครึ่งเดียวหรือข้าวกล้อง", "ใยอาหารมากขึ้น แคลอรี่ลดลง"), -120),
]


def _coach_reply(system_prompt: str, user_text: str) -> dict:
    th = "Write every text field in Thai" in system_prompt
    low = user_text.lower()
    halal = "halal" in low or "no pork" in low
    veg = "vegetarian" in low
    meal_kcal = int((re.search(r"This meal \((\d+) kcal\)", user_text) or [0, 0])[1])
    swaps = []
    for pat, en, thai, kcal in SWAPS:
        if (halal or veg) and pat.startswith("pork"):
            continue
        if re.search(pat, low.split("this meal", 1)[-1]):
            c, a, b = thai if th else en
            swaps.append({"current": c, "alternative": a, "benefit": b, "kcal_change": kcal})
        if len(swaps) == 3:
            break
    lose = "lose weight" in low
    heavy = meal_kcal >= 700
    if th:
        feedback = ("มื้อนี้ค่อนข้างหนักสำหรับเป้าลดน้ำหนัก ลองเปลี่ยนตามด้านล่างดูนะ" if lose and heavy else
                    "มื้อนี้พลังงานพอดี ๆ เพิ่มผักอีกนิดจะสมดุลยิ่งขึ้น" if not heavy else "มื้อนี้อิ่มท้อง มื้อต่อไปขอเบา ๆ นะ")
        next_meal = "ต้มจืดเต้าหู้ผักรวม กับข้าวกล้องครึ่งจาน" if heavy else "ยำวุ้นเส้นทะเลหรือสลัดไก่ย่าง"
        tip = "สั่งแบบ \"ไม่หวาน น้ำมันน้อย\" ได้เกือบทุกร้าน"
    else:
        feedback = ("A filling meal, on the heavy side for a weight-loss day. The swaps below help." if lose and heavy else
                    "A reasonable meal. A few more vegetables would balance it." if not heavy else
                    "A big meal. Keep the next one light.")
        next_meal = ("Clear tofu and vegetable soup (tom jued) with half a plate of brown rice." if heavy
                     else "A spicy glass-noodle salad (yum woon sen) or grilled chicken salad.")
        tip = "Ask for \"mai wan, nam man noi\" (not sweet, less oil): most vendors are happy to."
    n_dishes = max(1, low.count("\n- "))
    sodium = 450 + 550 * n_dishes + (350 if re.search(r"noodle|curry|tom yum|som tum|ก๋วยเตี๋ยว|แกง|ต้มยำ|ส้มตำ", low) else 0)
    fibre = 2.5 * n_dishes + (4 if re.search(r"som tum|vegetable|morning glory|ส้มตำ|ผัก", low) else 0)
    return {"feedback": feedback, "swaps": swaps, "next_meal": next_meal, "tip": tip,
            "sodium_mg": sodium, "fibre_g": round(fibre, 1)}


def _micros_reply(user_text: str) -> dict:
    days = int((re.search(r"Logged days: (\d+)", user_text) or [0, 1])[1]) or 1
    tot = {k: 0.0 for k in ("sodium_mg", "sugar_g", "fibre_g", "iron_mg", "magnesium_mg", "calcium_mg",
                            "potassium_mg", "vitamin_c_mg", "vitamin_a_ug")}
    src: dict[str, dict[str, float]] = {k: {} for k in tot}
    for name, times in re.findall(r"- (.+?): eaten (\d+)x", user_text):
        n, k = name.lower(), int(times)
        salty = bool(re.search(r"noodle|curry|tom yum|som tum|pad|kra pao|larb|ก๋วยเตี๋ยว|แกง", n))
        sweet = bool(re.search(r"tea|mango|sticky|dessert|ชา|มะม่วง", n))
        veg = bool(re.search(r"som tum|papaya|vegetable|morning glory|salad|ส้มตำ|ผัก", n))
        meat = bool(re.search(r"pork|moo|beef|liver|larb|kra pao|หมู", n))
        dairy = bool(re.search(r"tea|milk|ชา", n))
        per = {"sodium_mg": 1100 if salty else 550, "sugar_g": 28 if sweet else 6, "fibre_g": 6 if veg else 2.5,
               "iron_mg": 3.2 if meat else 1.6, "magnesium_mg": 70 if veg else 45, "calcium_mg": 160 if dairy else 70,
               "potassium_mg": 550 if veg else 320, "vitamin_c_mg": 35 if veg else 6, "vitamin_a_ug": 160 if veg else 60}
        for key, v in per.items():
            tot[key] += v * k
            src[key][name] = src[key].get(name, 0) + v * k
    nutrients = {key: {"value": round(v / days, 1),
                       "sources": [s for s, _ in sorted(src[key].items(), key=lambda x: -x[1])[:2]]}
                 for key, v in tot.items()}
    return {"nutrients": nutrients,
            "note": "Demo mode: rule-of-thumb estimate from your dishes (no AI key set)."}


def fake_reply(system_prompt: str, user_text: str, image_bytes: Optional[bytes]) -> Optional[str]:
    """Stand-in for the chat-completions call; returns raw JSON text like the model would."""
    from app.features import food_scan, meal_ai
    if system_prompt == food_scan.SYSTEM_PROMPT and image_bytes is not None:
        out = _photo_reply(image_bytes)
    elif system_prompt == meal_ai.TEXT_PROMPT:
        out = _text_reply(user_text)
    elif "nutrition coach" in system_prompt:
        out = _coach_reply(system_prompt, user_text)
    elif "nutrition analyst" in system_prompt:
        out = _micros_reply(user_text)
    else:
        return None  # medicine labels and dose videos stay "unavailable" in demo mode
    return json.dumps(out, ensure_ascii=False)


# ---------------------------------------------------------------------------
# One-tap demo data
# ---------------------------------------------------------------------------

DAY_MENU = [  # (breakfast, lunch, dinner) rotated over the past days
    ("Tom Kha Gai", "Khao Man Gai (chicken rice)", "Green curry with chicken"),
    ("Stir-fried egg with tomato and rice", "Pad Thai with shrimp", "Tom Yum Goong"),
    ("Khao Niew Moo Ping (grilled pork sticky rice)", "Som Tum (green papaya salad)", "Gai Yang (grilled chicken)"),
    ("Thai omelette with rice", "Guay Tiew Reua (boat noodles)", "Larb Moo (minced pork salad)"),
    ("Tom Kha Gai", "Pad Kra Pao with minced chicken", "Massaman curry with chicken"),
    ("Thai omelette with rice", "Khao Mok Gai (Thai biryani chicken)", "Pad Pak Boong (stir-fried morning glory)"),
    ("Khao Niew Moo Ping (grilled pork sticky rice)", "Pad See Ew", "Pineapple fried rice"),
]


def _log(user_id: str, slot: str, name: str, when: datetime, grams: Optional[int] = None,
         photo: bool = False) -> None:
    from app.web import api
    t = _table()
    if name not in t:
        return
    it = _item(t[name], grams)
    r = api.add_log(api.LogIn(slot=slot, eaten_at=when, items=[api.LogItem(
        name_en=it["name_en"], name_th=it["name_th"], grams=it["estimated_grams"], kcal=it["calories_kcal"],
        protein_g=it["protein_g"], carbs_g=it["carbs_g"], fat_g=it["fat_g"], source="thai_table")]), user_id)
    if photo:  # illustrated demo "photo" so the circle has plates to show
        from app.demo_photos import demo_photo
        from app.web import photos
        data, credit = demo_photo(name)
        photos.attach(user_id, r["ids"], data, credit)


def _family(user_id: str) -> None:
    """A small demo family circle the user is part of, with cheers."""
    from app.web import api, circle
    now = datetime.now(timezone.utc)
    members = [("Mum", "female", 52, 158, 60, 12, [("breakfast", "Tom Yum Goong"), ("lunch", "Khao Man Gai (chicken rice)")], 35),
               ("Dad", "male", 55, 170, 82, 5, [("lunch", "Khao Kha Moo (stewed pork leg rice)"), ("dinner", "Moo Yang (grilled pork)"),
                                                ("snack", "Mango sticky rice")], 0),
               ("Nong", "female", 19, 160, 50, 2, [], 0)]
    ids = []
    for name, sex, age, h, w, streak, today, active in members:
        uid = api.WEB_USER_PREFIX + "demo-" + uuid.uuid4().hex[:16]
        ids.append(uid)
        api.put_me(api.ProfileIn(display_name=name, sex=sex, age=age, height_cm=h, weight_kg=w,
                                 activity_level="light", goal="maintain"), uid)
        for k in range(streak, 0, -1):
            _log(uid, "lunch", DAY_MENU[k % 7][1], now - timedelta(days=k))
        for i, (slot, dish) in enumerate(today):
            _log(uid, slot, dish, now - timedelta(minutes=30 - 5 * i), photo=True)
        if active:
            from app.web import exercise
            exercise.save_activity(uid, activity_type="walk", duration_min=active, intensity="moderate",
                                   started_at=now - timedelta(minutes=3))
    c = circle.create_circle(circle.CreateIn(name="Family"), ids[0])
    code = c["circle"]["code"]
    for uid in ids[1:] + [user_id]:
        circle.join_circle(circle.JoinIn(code=code), uid)
    me = circle.get_circle(user_id)
    ids_by_name = {m["name"]: m["id"] for m in me["members"]}
    you = next(m["id"] for m in me["members"] if m["is_me"])  # member ids are the same for every viewer
    circle.cheer(circle.CheerIn(member=you, emoji="🔥"), ids[0])
    circle.cheer(circle.CheerIn(member=ids_by_name["Mum"], emoji="👏"), user_id)


def load_demo(user_id: str) -> dict:
    """Replace this user's data with a rich two-week demo profile."""
    if not settings.demo_mode:
        raise HTTPException(404, "demo_off")
    from app.web import api, exercise, plan, premium
    db.delete_all_user_data(user_id)
    with db.db() as conn:  # remove demo family members from a previous load, photos included
        old = [r["user_id"] for r in conn.execute("SELECT user_id FROM user_prefs WHERE user_id LIKE ?", ("%:demo-%",))]
    for uid in old:
        db.delete_all_user_data(uid)
    now = datetime.now(timezone.utc)
    api.put_me(api.ProfileIn(display_name="Ploy", sex="female", age=29, height_cm=162, weight_kg=63.5,
                             activity_level="light", goal="lose", goal_weight_kg=58, nationality="TH"), user_id)
    api._save_prefs(user_id, conditions=["high_protein"])
    api._save_allergies(user_id, ["peanut"], "")
    premium.activate(premium.ActivateIn(plan="monthly"), user_id)
    # Two weeks of meals, a few workouts, and a gently falling weight.
    with db.db() as conn:
        conn.execute("DELETE FROM weight_log WHERE user_id = ?", (user_id,))
    tz = ZoneInfo(api._tz_name(user_id))
    today = api._local_today(user_id)

    def at(d: date, hh: int, mm: int = 0) -> datetime:  # local wall-clock time -> UTC
        return datetime(d.year, d.month, d.day, hh, mm, tzinfo=tz).astimezone(timezone.utc)

    for k in range(14, 0, -1):
        day = today - timedelta(days=k)
        b, l, d = DAY_MENU[k % 7]
        _log(user_id, "breakfast", b, at(day, 8, 30), 320)
        _log(user_id, "lunch", l, at(day, 12, 30), 400)
        if k % 5:  # skip a dinner now and then, like real life
            _log(user_id, "dinner", d, at(day, 19), 380)
        if k % 3 == 0:
            exercise.save_activity(user_id, activity_type=["walk", "run", "yoga"][(k // 3) % 3], duration_min=35,
                                   intensity="moderate", started_at=at(day, 18))
        if k % 2 == 0:
            with db.db() as conn:
                conn.execute("INSERT INTO weight_log (user_id, weight_kg, logged_at) VALUES (?, ?, ?)",
                             (user_id, round(63.5 - (14 - k) * 0.12, 1), at(day, 7).isoformat()))
    # Today so far: breakfast and lunch, plus a walk.
    _log(user_id, "breakfast", "Tom Kha Gai", now - timedelta(minutes=50), 250, photo=True)
    _log(user_id, "lunch", "Pad Kra Pao with minced chicken", now - timedelta(minutes=20), photo=True)
    exercise.save_activity(user_id, activity_type="walk", duration_min=30, intensity="moderate",
                           started_at=now - timedelta(minutes=5))
    plan.generate(plan.GenerateIn(dates=[today + timedelta(days=i) for i in range(7)]), user_id)
    _family(user_id)
    return {"ok": True}
