"""Unit tests for food scanning: dish matching, table math, JSON parsing."""

from app.features import food_scan
from app.features.food_scan import compute_from_table, match_dish
from app.llm import extract_json_object, strip_code_fences

TABLE = [
    {
        "dish_en": "Pad Thai with shrimp",
        "dish_th": "ผัดไทยกุ้ง",
        "aliases": ["pad thai", "phad thai"],
        "per_100g": {"kcal": 175, "protein_g": 7.0, "carbs_g": 24.0, "fat_g": 5.5},
    },
    {
        "dish_en": "Thai fried rice",
        "dish_th": "ข้าวผัด",
        "aliases": ["khao pad", "fried rice"],
        "per_100g": {"kcal": 180, "protein_g": 5.0, "carbs_g": 27.0, "fat_g": 5.5},
    },
    {
        "dish_en": "Khao Soi",
        "dish_th": "ข้าวซอย",
        "aliases": [],
        "per_100g": None,  # TODO entry
    },
]


class TestMatchDish:
    def test_exact_english(self):
        m = match_dish("Pad Thai with shrimp", "", TABLE)
        assert m is not None
        assert m["dish_en"] == "Pad Thai with shrimp"

    def test_alias_match(self):
        m = match_dish("pad thai", "", TABLE)
        assert m is not None
        assert "pad thai" in m["aliases"]

    def test_thai_match(self):
        m = match_dish("", "ข้าวผัด", TABLE)
        assert m is not None
        assert m["dish_en"] == "Thai fried rice"

    def test_fuzzy_match(self):
        # Slight misspelling still matches above threshold 80
        m = match_dish("Pad Thaai with shrmp", "", TABLE)
        assert m is not None

    def test_no_match_below_threshold(self):
        assert match_dish("Sushi platter", "", TABLE) is None

    def test_empty_query(self):
        assert match_dish("", "", TABLE) is None
        assert match_dish("  ", "", TABLE) is None

    def test_empty_table(self):
        assert match_dish("pad thai", "", []) is None

    def test_uses_default_table_when_not_given(self):
        # Default table loads from data/thai_foods.json — must not crash.
        m = match_dish("ผัดไทย", "")
        # Either matched or None; just verify no exception and sane type.
        assert m is None or isinstance(m, dict)


class TestMatchDishRealTable:
    """Matching against data/thai_foods.json: a wrong match means wrong calories."""

    def _m(self, en, th=""):
        m = match_dish(en, th)
        return m and m["dish_en"]

    def test_model_names_find_the_right_dish(self):
        assert self._m("Shrimp pad thai") == "Pad Thai with shrimp"
        assert self._m("Pad Thai with chicken and egg") == "Pad Thai with chicken"
        assert self._m("Basil chicken stir fry", "ผัดกะเพราไก่") == "Pad Kra Pao with minced chicken"
        assert self._m("Green curry chicken") == "Green curry with chicken"
        assert self._m("Chicken rice") == "Khao Man Gai (chicken rice)"
        assert self._m("Khao soi") == "Khao Soi (northern curry noodles)"
        assert self._m("", "ต้มข่าไก่") == "Tom Kha Gai"

    def test_less_specific_or_different_dishes_do_not_match(self):
        # "mango" alone is not mango sticky rice (several times the calories).
        assert self._m("Mango", "มะม่วง") is None
        # Different cooking method, different dish.
        assert self._m("Fried chicken", "ไก่ทอด") is None
        assert self._m("Rice", "ข้าว") is None
        assert self._m("Tea", "ชา") is None


class TestComputeFromTable:
    def test_scales_by_grams(self):
        entry = TABLE[0]
        out = compute_from_table(entry, 200)
        assert out is not None
        assert out["calories_kcal"] == 350.0  # 175 * 2
        assert out["protein_g"] == 14.0
        assert out["source"] == "thai_table"
        assert out["matched_dish_en"] == "Pad Thai with shrimp"

    def test_half_portion(self):
        out = compute_from_table(TABLE[1], 50)
        assert out["calories_kcal"] == 90.0

    def test_null_entry_returns_none(self):
        assert compute_from_table(TABLE[2], 100) is None

    def test_zero_grams(self):
        out = compute_from_table(TABLE[0], 0)
        assert out is not None
        assert out["calories_kcal"] == 0.0

    def test_partial_null_returns_none(self):
        entry = {"per_100g": {"kcal": 100, "protein_g": None,
                              "carbs_g": 1, "fat_g": 1}}
        assert compute_from_table(entry, 100) is None


def test_explicit_catalog_match_uses_the_exact_variant(monkeypatch):
    monkeypatch.setattr(food_scan, "_table_cache", TABLE)
    grounded = food_scan.ground_items([{
        "name_en": "Pad Thai", "name_th": "ผัดไทย",
        "matched_dish_en": "Pad Thai with shrimp", "estimated_grams": 100,
        "calories_kcal": 999, "protein_g": 1, "carbs_g": 1, "fat_g": 1,
    }])[0]
    assert grounded["name_en"] == "Pad Thai with shrimp"
    assert grounded["name_th"] == "ผัดไทยกุ้ง"
    assert grounded["calories_kcal"] == 175


def test_explicit_uncertain_catalog_match_is_not_fuzzy_forced(monkeypatch):
    monkeypatch.setattr(food_scan, "_table_cache", TABLE)
    grounded = food_scan.ground_items([{
        "name_en": "Pad Thai", "name_th": "ผัดไทย",
        "matched_dish_en": None, "estimated_grams": 100,
        "calories_kcal": 210, "protein_g": 8, "carbs_g": 30, "fat_g": 7,
    }])[0]
    assert grounded["source"] == "ai_estimate"
    assert grounded["calories_kcal"] == 210


class TestJsonParsing:
    def test_plain_json(self):
        assert extract_json_object('{"a": 1}') == {"a": 1}

    def test_fenced_json(self):
        text = '```json\n{"a": 1}\n```'
        assert extract_json_object(text) == {"a": 1}

    def test_json_with_surrounding_prose(self):
        text = 'Here you go:\n{"a": 1}\nHope that helps!'
        assert extract_json_object(text) == {"a": 1}

    def test_invalid_returns_none(self):
        assert extract_json_object("not json") is None
        assert extract_json_object("") is None
        assert extract_json_object(None) is None

    def test_non_object_returns_none(self):
        assert extract_json_object("[1, 2]") is None

    def test_strip_code_fences(self):
        assert strip_code_fences("```\nhi\n```") == "hi"
        assert strip_code_fences("hi") == "hi"
