"""Create/replace the main rich menu (2500x843, four fitness actions).

Idempotent: deletes any existing rich menu with RICH_MENU_NAME first, then
creates a new one, uploads the image, and sets it as the default menu.

Usage:
    python scripts/create_rich_menu.py
"""

import sys
import argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw, ImageFont

from app import line_client
from app.constants import RICH_MENU_HEIGHT, RICH_MENU_NAME, RICH_MENU_WIDTH
from linebot.v3.messaging import PostbackAction, RichMenuRequest

COL_W = RICH_MENU_WIDTH // 4
COL_H = RICH_MENU_HEIGHT      # 843

# (label_th, label_en, postback data) — order matches rich menu AREAS.
AREAS = [
    ("บันทึกอาหาร", "Log Food", "action=log_food"),
    ("บันทึกการออกกำลังกาย", "Log Exercise", "action=log_exercise"),
    ("สรุปรายสัปดาห์", "Weekly Summary", "action=log_week"),
    ("แก้ไขข้อมูล", "Change Details", "action=change_details"),
]

BG = (242, 245, 241)
FG = (13, 35, 22)
ACCENT = (16, 164, 82)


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
    font_big = _font(46)
    font_small = _font(34)
    colors = [(226, 247, 232), (238, 234, 255), (255, 238, 220), (227, 240, 255)]
    icons = ["FOOD", "MOVE", "WEEK", "EDIT"]

    for i, (th, en, _data) in enumerate(AREAS):
        x0 = i * COL_W
        cx = x0 + COL_W // 2
        cell_w = COL_W
        draw.rounded_rectangle([x0 + 24, 24, x0 + cell_w - 24, COL_H - 24], radius=54,
                               fill=colors[i])
        # Brand green capsule and simple category label.
        draw.rounded_rectangle([x0 + 62, 68, x0 + 226, 128], radius=30, fill=(16, 164, 82))
        draw.text((x0 + 88, 78), icons[i], font=_font(27), fill=(255, 255, 255))
        # Minimal decorative motif inspired by the website's bento cards.
        draw.ellipse([x0 + cell_w - 190, 70, x0 + cell_w - 80, 180], fill=(255, 255, 255))
        draw.ellipse([x0 + cell_w - 158, 102, x0 + cell_w - 112, 148], fill=ACCENT)
        # Thai label (primary).
        bb = draw.textbbox((0, 0), th, font=font_big)
        draw.text((cx - (bb[2] - bb[0]) // 2, COL_H // 2 - 64), th,
                  font=font_big, fill=FG)
        # English label (secondary).
        bb2 = draw.textbbox((0, 0), en, font=font_small)
        draw.text((cx - (bb2[2] - bb2[0]) // 2, COL_H // 2 + 16), en,
                  font=font_small, fill=(76, 98, 82))

    img.save(path, "PNG")


def _rich_menus(response):
    """Normalize LINE SDK releases that return data alone or an info tuple."""
    if isinstance(response, tuple):
        response = response[0] if response else None
    if isinstance(response, dict):
        return response.get("richmenus", [])
    if response is None:
        return []
    return getattr(response, "richmenus", response)


def main(*, ensure: bool = False) -> None:
    out = Path(__file__).resolve().parents[1] / "data" / "richmenu.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    build_image(str(out))

    with line_client.api() as client:
        menus = _rich_menus(client.get_rich_menu_list())
        existing = next((m for m in menus if m.name == RICH_MENU_NAME), None)
        if ensure and existing:
            client.set_default_rich_menu(rich_menu_id=existing.rich_menu_id)
            print(f"activated existing rich menu {existing.rich_menu_id}")
            return
        if not ensure and existing:
            client.delete_rich_menu(existing.rich_menu_id)
            print(f"deleted old rich menu {existing.rich_menu_id}")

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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ensure", action="store_true",
                        help="create the menu only if it is missing; otherwise activate it")
    main(ensure=parser.parse_args().ensure)
