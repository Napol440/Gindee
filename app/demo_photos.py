"""Meal photos for demo mode.

Dishes with a real, openly licensed photo in data/demo_photos (from Wikimedia
Commons, see CREDITS.md) use it, with its credit line. Other dishes get a
simple drawing in their food family (curry bowl, rice plate, salad, grilled
skewers, noodles, dessert, drink). Deterministic per dish name.
"""

from __future__ import annotations

import io
import random
import re

from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw, ImageFilter

W = 640
PHOTO_DIR = Path(__file__).resolve().parents[1] / "data" / "demo_photos"

# dish_en -> (file, credit shown under the photo)
REAL_PHOTOS = {
    "Tom Kha Gai": ("tom_kha_gai.jpg", "Photo: Globe-trotter, CC BY-SA 3.0, Wikimedia Commons"),
    "Pad Kra Pao with minced chicken": ("pad_kra_pao.jpg", "Photo: Takeaway, CC BY-SA 3.0, Wikimedia Commons"),
    "Pad Kra Pao with minced pork and fried egg": ("pad_kra_pao.jpg", "Photo: Takeaway, CC BY-SA 3.0, Wikimedia Commons"),
    "Tom Yum Goong": ("tom_yum_goong.jpg", "Photo: David, public domain, Wikimedia Commons"),
    "Khao Man Gai (chicken rice)": ("khao_man_gai.jpg", "Photo: Misaochan, CC BY 4.0, Wikimedia Commons"),
    "Khao Kha Moo (stewed pork leg rice)": ("khao_kha_moo.jpg", "Photo: Takeaway, CC BY-SA 3.0, Wikimedia Commons"),
    "Moo Yang (grilled pork)": ("moo_yang.jpg", "Photo: Takeaway, CC BY-SA 3.0, Wikimedia Commons"),
    "Mango sticky rice": ("mango_sticky_rice.jpg", "Photo: Arthur Taksin, CC BY 4.0, Wikimedia Commons"),
}


def demo_photo(name: str) -> tuple[bytes, Optional[str]]:
    """(jpeg bytes, credit) for a demo meal: a real licensed photo when we have one."""
    real = REAL_PHOTOS.get(name)
    if real and (PHOTO_DIR / real[0]).exists():
        return (PHOTO_DIR / real[0]).read_bytes(), real[1]
    return plate_image(name), None


def _kind(name: str) -> str:
    n = name.lower()
    if re.search(r"tea|ชา", n):
        return "drink"
    if re.search(r"mango|มะม่วง", n):
        return "dessert"
    if re.search(r"curry|tom yum|tom kha|soup|boat noodle|kuay teow|แกง|ต้ม", n):
        return "bowl"
    if re.search(r"som tum|larb|nam tok|salad|morning glory|ส้มตำ|ลาบ", n):
        return "salad"
    if re.search(r"gai yang|moo yang|satay|moo ping|grilled|ย่าง|ปิ้ง", n):
        return "grill"
    if re.search(r"pad thai|pad see ew|noodle|ผัดไทย", n):
        return "noodles"
    return "rice"


def _broth(name: str) -> tuple:
    n = name.lower()
    if "green" in n:
        return (128, 160, 70)
    if "red" in n or "tom yum" in n or "massaman" in n:
        return (205, 95, 45)
    if "kha" in n:
        return (238, 222, 190)
    return (150, 90, 45)


def plate_image(name: str) -> bytes:
    rnd = random.Random(name)
    img = Image.new("RGB", (W, W), (176, 128, 86))
    d = ImageDraw.Draw(img)
    for y in range(0, W, 18):  # wooden table
        d.line([(0, y + rnd.randint(-3, 3)), (W, y + rnd.randint(-3, 3))], fill=(160 + rnd.randint(-10, 10), 114, 76), width=3)
    kind = _kind(name)
    cx = cy = W // 2
    shadow = Image.new("L", (W, W), 0)
    ImageDraw.Draw(shadow).ellipse([cx - 250, cy - 235, cx + 262, cy + 270], fill=120)
    img.paste((70, 45, 30), (0, 0), shadow.filter(ImageFilter.GaussianBlur(18)))
    d = ImageDraw.Draw(img)

    if kind == "drink":
        d.ellipse([cx - 150, cy - 150, cx + 150, cy + 150], fill=(235, 235, 235))
        d.ellipse([cx - 130, cy - 130, cx + 130, cy + 130], fill=(222, 130, 60))
        for _ in range(7):
            x, y = cx + rnd.randint(-80, 60), cy + rnd.randint(-80, 60)
            d.rounded_rectangle([x, y, x + 40, y + 40], 8, fill=(245, 215, 185))
        d.ellipse([cx - 60, cy - 105, cx + 70, cy - 70], fill=(250, 240, 225))
    else:
        d.ellipse([cx - 240, cy - 240, cx + 240, cy + 240], fill=(246, 246, 243))
        d.ellipse([cx - 205, cy - 205, cx + 205, cy + 205], outline=(225, 225, 220), width=4)
        if kind == "bowl":
            d.ellipse([cx - 185, cy - 185, cx + 185, cy + 185], fill=(250, 250, 248))
            d.ellipse([cx - 160, cy - 160, cx + 160, cy + 160], fill=_broth(name))
            for _ in range(10):
                x, y = cx + rnd.randint(-110, 90), cy + rnd.randint(-110, 90)
                d.ellipse([x, y, x + rnd.randint(28, 46), y + rnd.randint(22, 38)], fill=(240, 220, 190))
            for _ in range(14):
                x, y = cx + rnd.randint(-130, 120), cy + rnd.randint(-130, 120)
                d.ellipse([x, y, x + 16, y + 9], fill=(60, 140, 60))
            d.ellipse([cx + 60, cy - 120, cx + 86, cy - 94], fill=(220, 40, 30))
        elif kind == "salad":
            for _ in range(140):
                x, y = cx + rnd.randint(-150, 130), cy + rnd.randint(-150, 130)
                col = rnd.choice([(170, 205, 110), (150, 190, 90), (235, 150, 60), (200, 70, 40)]) \
                    if "tum" in name.lower() or "ตำ" in name else rnd.choice([(150, 95, 60), (120, 80, 50), (70, 150, 70)])
                d.line([(x, y), (x + rnd.randint(-30, 30), y + rnd.randint(-30, 30))], fill=col, width=5)
            for _ in range(5):
                x, y = cx + rnd.randint(-120, 100), cy + rnd.randint(-120, 100)
                d.ellipse([x, y, x + 30, y + 30], fill=(215, 60, 50))
        elif kind == "grill":
            d.ellipse([cx - 40, cy - 30, cx + 120, cy + 120], fill=(252, 249, 238), outline=(214, 206, 186), width=3)
            for i in range(3):
                x0, y0 = cx - 170 + i * 30, cy - 150 + i * 55
                d.rounded_rectangle([x0, y0, x0 + 190, y0 + 60], 25, fill=(150, 80, 35))
                for k in range(5):
                    d.line([(x0 + 25 + k * 32, y0 + 6), (x0 + 15 + k * 32, y0 + 54)], fill=(80, 40, 20), width=5)
            d.ellipse([cx + 90, cy - 170, cx + 170, cy - 90], fill=(230, 160, 60))
        elif kind == "noodles":
            for _ in range(60):
                y = cy + rnd.randint(-150, 140)
                x0 = cx + rnd.randint(-160, -20)
                d.arc([x0, y - 20, x0 + 220, y + 20], rnd.randint(0, 40), rnd.randint(140, 200), fill=(205, 140, 80) if "see ew" not in name.lower() else (110, 70, 40), width=6)
            for _ in range(8):
                x, y = cx + rnd.randint(-120, 100), cy + rnd.randint(-120, 100)
                d.ellipse([x, y, x + 34, y + 22], fill=(240, 150, 120))
            d.pieslice([cx + 70, cy - 160, cx + 170, cy - 60], 200, 340, fill=(150, 200, 70))
        elif kind == "dessert":
            d.ellipse([cx - 160, cy - 60, cx + 20, cy + 120], fill=(252, 249, 238), outline=(214, 206, 186), width=3)
            for i in range(5):
                d.ellipse([cx - 10 + i * 18, cy - 150 + i * 40, cx + 150 + i * 6, cy - 90 + i * 40], fill=(255, 200, 60))
            d.ellipse([cx - 120, cy - 30, cx - 20, cy + 30], fill=(255, 250, 235))
        else:  # rice plate
            d.ellipse([cx - 150, cy - 100, cx + 60, cy + 140], fill=(252, 252, 248))
            for _ in range(60):
                x, y = cx + rnd.randint(-140, 40), cy + rnd.randint(-90, 120)
                d.ellipse([x, y, x + 8, y + 4], fill=(235, 232, 222))
            topping = (110, 70, 40) if re.search(r"kra pao|kha moo|pork|กะเพรา|ขาหมู", name.lower()) else (235, 200, 140)
            for _ in range(26):
                x, y = cx + rnd.randint(10, 150), cy + rnd.randint(-120, 80)
                d.ellipse([x, y, x + rnd.randint(18, 32), y + rnd.randint(14, 26)], fill=topping)
            for _ in range(8):
                x, y = cx + rnd.randint(20, 140), cy + rnd.randint(-110, 70)
                d.ellipse([x, y, x + 18, y + 10], fill=(50, 130, 55))
            if re.search(r"egg|ไข่|omelette", name.lower()):
                d.ellipse([cx - 100, cy - 190, cx + 40, cy - 70], fill=(255, 252, 245))
                d.ellipse([cx - 55, cy - 155, cx - 5, cy - 105], fill=(250, 170, 30))
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return buf.getvalue()
