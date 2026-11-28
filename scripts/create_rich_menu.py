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

from PIL import Image

from app import line_client
from app.constants import RICH_MENU_HEIGHT, RICH_MENU_NAME, RICH_MENU_WIDTH
from linebot.v3.messaging import PostbackAction, RichMenuRequest

# (label_th, label_en, postback data, x, y, width, height).
# The supplied design has one full-width top action and three bottom cards.
AREAS = [
    ("บันทึกอาหาร", "Log Food", "action=log_food", 0, 0, 2500, 843),
    ("บันทึกการออกกำลังกาย", "Log Exercise", "action=log_exercise", 0, 843, 833, 843),
    ("สรุปรายสัปดาห์", "Weekly Summary", "action=log_week", 833, 843, 834, 843),
    ("แก้ไขข้อมูล", "Change Details", "action=change_details", 1667, 843, 833, 843),
]

RICH_MENU_IMAGE = Path(__file__).resolve().parents[1] / "data" / "richmenu.jpg"


def _load_menu_image() -> bytes:
    if not RICH_MENU_IMAGE.is_file():
        raise FileNotFoundError(f"rich menu artwork missing: {RICH_MENU_IMAGE}")
    if RICH_MENU_IMAGE.stat().st_size > 1_000_000:
        raise ValueError("LINE rich menu image must be 1 MB or smaller")
    with Image.open(RICH_MENU_IMAGE) as image:
        if image.size != (RICH_MENU_WIDTH, RICH_MENU_HEIGHT):
            raise ValueError(
                f"rich menu image must be {RICH_MENU_WIDTH}x{RICH_MENU_HEIGHT}, got {image.size}")
    return RICH_MENU_IMAGE.read_bytes()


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
    image_bytes = _load_menu_image()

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
                    "bounds": {"x": x, "y": y, "width": width, "height": height},
                    "action": PostbackAction(type="postback", label=en, data=data),
                }
                for _th, en, data, x, y, width, height in AREAS
            ],
        )
        rich_menu = client.create_rich_menu(req)
        rich_menu_id = rich_menu.rich_menu_id
        print(f"created rich menu {rich_menu_id}")

    with line_client.blob_api() as blob:
        blob.set_rich_menu_image(
            rich_menu_id,
            image_bytes,
            _headers={"Content-Type": "image/jpeg"},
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
