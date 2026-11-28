"""Create/replace the main rich menu (2500x843, 4 columns of 625px).

Idempotent: deletes any existing rich menu with RICH_MENU_NAME first, then
creates a new one, uploads the image, and sets it as the default menu.

Usage:
    python scripts/create_rich_menu.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw, ImageFont

from app import line_client
from app.constants import RICH_MENU_HEIGHT, RICH_MENU_NAME, RICH_MENU_WIDTH
from linebot.v3.messaging import PostbackAction, RichMenuRequest

COL_W = RICH_MENU_WIDTH // 4  # 625
COL_H = RICH_MENU_HEIGHT      # 843

# (label_th, label_en, postback data) — order matches rich menu AREAS.
AREAS = [
    ("สแกนอาหาร", "Food Scan", "action=food_scan"),
    ("บันทึกอาหาร", "My Food Log", "action=log_open"),
    ("สแกนยา", "Scan Medicine", "action=med_scan"),
    ("ยาของฉัน", "My Medicines", "action=med_list"),
]

BG = (36, 41, 51)
FG = (255, 255, 255)
ACCENT = (59, 130, 246)


def _font(size: int):
    for name in (
        "C:/Windows/Fonts/leelawui.ttf",      # Leelawadee UI (Thai+Latin)
        "C:/Windows/Fonts/thsarabun.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "/System/Library/Fonts/Supplemental/Ayuthaya.ttf",  # macOS (Thai+Latin)
        "/usr/share/fonts/truetype/noto/NotoSansThai-Regular.ttf",  # Linux
    ):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def build_image(path: str) -> None:
    img = Image.new("RGB", (RICH_MENU_WIDTH, RICH_MENU_HEIGHT), BG)
    draw = ImageDraw.Draw(img)
    font_big = _font(52)
    font_small = _font(34)

    for i, (th, en, _data) in enumerate(AREAS):
        x0 = i * COL_W
        cx = x0 + COL_W // 2
        # Divider line between columns.
        if i > 0:
            draw.line([(x0, 40), (x0, COL_H - 40)], fill=(70, 78, 92), width=3)
        # Accent bar on top of each cell.
        draw.rectangle([x0 + 40, 70, x0 + COL_W - 40, 82], fill=ACCENT)
        # Thai label (primary).
        bb = draw.textbbox((0, 0), th, font=font_big)
        draw.text((cx - (bb[2] - bb[0]) // 2, COL_H // 2 - 70), th,
                  font=font_big, fill=FG)
        # English label (secondary).
        bb2 = draw.textbbox((0, 0), en, font=font_small)
        draw.text((cx - (bb2[2] - bb2[0]) // 2, COL_H // 2 + 10), en,
                  font=font_small, fill=(180, 188, 204))

    img.save(path, "PNG")


def main() -> None:
    out = Path(__file__).resolve().parents[1] / "data" / "richmenu.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    build_image(str(out))

    with line_client.api() as client:
        # Idempotent: remove previous menu with the same name.
        try:
            menus = client.get_rich_menu_list()
            for m in menus:
                if m.name == RICH_MENU_NAME:
                    client.delete_rich_menu(m.rich_menu_id)
                    print(f"deleted old rich menu {m.rich_menu_id}")
        except Exception as e:
            print(f"rich menu list failed ({type(e).__name__}); continuing")

        # Build with real PostbackAction instances — parse_obj on nested
        # dicts loses the discriminator and drops action.data (400 from API).
        req = RichMenuRequest(
            size={"width": RICH_MENU_WIDTH, "height": RICH_MENU_HEIGHT},
            selected=False,
            name=RICH_MENU_NAME,
            chatBarText="เมนู",
            areas=[
                {
                    "bounds": {
                        "x": i * COL_W,
                        "y": 0,
                        "width": COL_W,
                        "height": COL_H,
                    },
                    "action": PostbackAction(
                        type="postback", label=en, data=data),
                }
                for i, (_th, en, data) in enumerate(AREAS)
            ],
        )
        rich_menu = client.create_rich_menu(req)
        rich_menu_id = rich_menu.rich_menu_id
        print(f"created rich menu {rich_menu_id}")

    with line_client.blob_api() as blob:
        blob.set_rich_menu_image(
            rich_menu_id,
            out.read_bytes(),
            _headers={"Content-Type": "image/png"},
        )
    print("uploaded image")

    with line_client.api() as client:
        client.set_default_rich_menu(rich_menu_id=rich_menu_id)
    print("set as default rich menu")


if __name__ == "__main__":
    main()
