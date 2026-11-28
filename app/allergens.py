"""Food allergen detection for Thai dishes.

Combines three signals, most reliable first:
1. Typical-recipe allergens for dishes in the Thai food table (e.g. Pad Thai
   usually has peanuts, egg, fish sauce and dried shrimp).
2. Keywords in the dish name, English and Thai ("shrimp", "กุ้ง", "satay").
3. Allergens the AI listed for a scanned or typed meal (when available).

These are "may contain" warnings from typical recipes, not guarantees:
restaurants vary, so the app always says to check with the vendor.
"""

from __future__ import annotations

import re
from typing import Iterable, Optional

ALLERGENS = ("peanut", "tree_nut", "shellfish", "fish", "egg", "milk", "soy", "wheat", "sesame")

_KEYWORDS = {
    "peanut": r"peanut|satay|sate\b|ถั่วลิสง|สะเต๊ะ|ถั่ว\b",
    "tree_nut": r"cashew|almond|walnut|pistachio|macadamia|hazelnut|เม็ดมะม่วง|อัลมอนด์",
    "shellfish": r"shrimp|prawn|goong|kung\b|crab|squid|seafood|talay|oyster|mussel|clam|scallop|lobster|shrimp paste|kapi|"
                 r"กุ้ง|ปู|หมึก|หอย|ทะเล|กะปิ",
    "fish": r"\bfish|pla\b|anchov|salmon|tuna|fish sauce|ปลา|น้ำปลา",
    "egg": r"\begg|omelet|omelette|khai\b|kai dao|ไข่",
    "milk": r"milk|cream|cheese|butter|yogh?urt|latte|condensed|นม|ชีส|เนย|ชาเย็น|thai (iced|milk) tea",
    "soy": r"\bsoy|tofu|edamame|miso|ซีอิ๊ว|เต้าหู้|ถั่วเหลือง|เต้าเจี้ยว",
    "wheat": r"wheat|bread|roti|noodle soup|egg noodle|ba ?mee|bami|pasta|spaghetti|dumpling|bun\b|cake|cookie|gluten|"
             r"บะหมี่|ขนมปัง|โรตี|เกี๊ยว",
    "sesame": r"sesame|tahini|งา",
}
_KW = {k: re.compile(v, re.I) for k, v in _KEYWORDS.items()}

# Typical-recipe allergens for the Thai food table (keyed by dish_en).
DISH_ALLERGENS = {
    "Pad Thai with shrimp": ["shellfish", "egg", "peanut", "fish"],
    "Pad Thai": ["egg", "peanut", "fish"],
    "Pad Thai with chicken": ["egg", "peanut", "fish"],
    "Thai fried rice": ["egg", "fish", "soy"],
    "Pineapple fried rice": ["egg", "fish", "soy", "tree_nut"],
    "Green curry with chicken": ["fish", "shellfish"],
    "Red curry with chicken": ["fish", "shellfish"],
    "Massaman curry with chicken": ["fish", "shellfish", "peanut"],
    "Tom Yum Goong": ["shellfish", "fish"],
    "Tom Yum with mixed seafood": ["shellfish", "fish"],
    "Tom Kha Gai": ["fish"],
    "Som Tum (green papaya salad)": ["fish", "shellfish", "peanut"],
    "Som Tum Thai with peanuts": ["fish", "shellfish", "peanut"],
    "Larb Moo (minced pork salad)": ["fish"],
    "Nam Tok Moo (grilled pork salad)": ["fish"],
    "Pad Kra Pao with minced pork and fried egg": ["egg", "fish", "soy", "shellfish"],
    "Pad Kra Pao with minced chicken": ["fish", "soy", "shellfish"],
    "Pad Pak Boong (stir-fried morning glory)": ["soy", "shellfish"],
    "Khao Man Gai (chicken rice)": ["soy", "wheat"],
    "Khao Niew Moo Ping (grilled pork sticky rice)": ["soy", "fish"],
    "Gai Yang (grilled chicken)": ["fish", "soy"],
    "Moo Yang (grilled pork)": ["fish", "soy"],
    "Guay Tiew Reua (boat noodles)": ["soy", "wheat", "fish"],
    "Pad See Ew": ["egg", "soy", "wheat"],
    "Kuay Teow Tom Yum (noodle tom yum)": ["fish", "peanut"],
    "Khao Kha Moo (stewed pork leg rice)": ["soy", "wheat", "egg"],
    "Khao Mok Gai (Thai biryani chicken)": ["milk"],
    "Satay chicken with peanut sauce": ["peanut"],
    "Thai omelette with rice": ["egg", "fish"],
    "Stir-fried egg with tomato and rice": ["egg", "fish"],
    "Mango sticky rice": [],
    "Thai iced tea": ["milk"],
    "Kaeng Liang (mixed vegetable curry)": ["shellfish", "fish"],
    "Khao Soi (northern curry noodles)": ["wheat", "egg", "fish", "shellfish"],
}


def clean(allergens: Optional[Iterable[str]]) -> list[str]:
    seen = []
    for a in allergens or []:
        a = str(a).strip().lower().replace(" ", "_").replace("-", "_")
        a = {"peanuts": "peanut", "tree_nuts": "tree_nut", "nuts": "tree_nut", "eggs": "egg", "dairy": "milk",
             "gluten": "wheat", "crustacean": "shellfish", "shrimp": "shellfish"}.get(a, a)
        if a in ALLERGENS and a not in seen:
            seen.append(a)
    return seen


def detect(name_en: str = "", name_th: str = "", extra: Optional[Iterable[str]] = None) -> list[str]:
    """Allergens a dish may contain, in ALLERGENS order."""
    from app.features.food_scan import match_dish

    found = set(clean(extra))
    entry = match_dish(name_en or "", name_th or "")
    if entry:
        found |= set(DISH_ALLERGENS.get(entry["dish_en"], []))
    text = f"{name_en or ''} {name_th or ''}"
    found |= {k for k, rx in _KW.items() if rx.search(text)}
    return [a for a in ALLERGENS if a in found]


def for_table_entry(entry: dict) -> list[str]:
    text = f"{entry.get('dish_en', '')} {entry.get('dish_th', '')}"
    found = set(DISH_ALLERGENS.get(entry.get("dish_en", ""), []))
    found |= {k for k, rx in _KW.items() if rx.search(text)}
    return [a for a in ALLERGENS if a in found]


def matches(dish_allergens: Iterable[str], user_allergies: Iterable[str], other: str = "",
            names: str = "") -> list[str]:
    """Which of the user's allergies this dish may trigger (incl. free-text 'other' terms in the name)."""
    hits = [a for a in dish_allergens if a in set(user_allergies or [])]
    for term in [t.strip() for t in re.split(r"[,،;/\n]", other or "") if len(t.strip()) >= 3]:
        if term.lower() in (names or "").lower():
            hits.append("other:" + term)
    return hits
