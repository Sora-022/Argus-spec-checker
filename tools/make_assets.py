"""One-off developer tool: builds the app icon (.ico) and the in-app logo pictures from tools/logo-source/Navy_A_Logo_with_Halo_Arc.png.

Argus itself does not need Pillow. Only this script does, and only when the logo changes:
    python -m pip install pillow
    python tools/make_assets.py                 (the logo itself as the icon: navy, transparent background)
    python tools/make_assets.py --style white-tile   (navy logo on a white rounded tile)
    python tools/make_assets.py --style teal-tile    (white logo on a teal rounded tile)
"""
import argparse
import os
from typing import List, Optional, Tuple

from PIL import Image, ImageDraw

ASSETS_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "argus", "assets")
SOURCE_LOGO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo-source", "Navy_A_Logo_with_Halo_Arc.png")
ICON_SIZES = [16, 24, 32, 48, 64, 128, 256]
HEADER_LOGO_PIXELS = 30  # height of the logo in the window header
NAVY, NEARLY_WHITE, TEAL = (18, 27, 42), (230, 233, 238), (15, 118, 110)  # logo colour, logo colour on the dark theme, icon tile colour
BACKGROUND_WHITE, MARK_BLACK = 235, 45  # grey levels: at or above the first is background, at or below the second is solid mark
LOGO_PADDING = 0.04  # empty space around the mark inside the logo pictures, as a fraction of its size
MARK_SCALE, TILE_CORNER, SUPERSAMPLE = 0.74, 0.22, 8  # icon tiles: how much of the tile the mark covers, how round the tile corners are, and drawing detail
ICON_STYLES = ("logo", "white-tile", "teal-tile")
DEFAULT_ICON_STYLE = "logo"
WHITE = (255, 255, 255)


# this function turns the logo (dark mark on a white background) into a square mask: solid where the mark is, empty elsewhere, centred with a little padding
def load_mask() -> Image.Image:
    grey = Image.open(SOURCE_LOGO).convert("L")
    levels = [0 if value >= BACKGROUND_WHITE else 255 if value <= MARK_BLACK else int((BACKGROUND_WHITE - value) / (BACKGROUND_WHITE - MARK_BLACK) * 255) for value in range(256)]
    mask = grey.point(levels)
    mark = mask.crop(mask.getbbox())
    side = int(max(mark.size) * (1 + 2 * LOGO_PADDING))
    square = Image.new("L", (side, side), 0)
    square.paste(mark, ((side - mark.width) // 2, (side - mark.height) // 2))
    return square


# this function paints the mask in one colour on a transparent background at the given square size
def colored_logo(mask: Image.Image, color: Tuple[int, int, int], size: int) -> Image.Image:
    picture = Image.new("RGBA", (size, size), color + (0,))
    picture.putalpha(mask.resize((size, size), Image.LANCZOS))
    return picture


# this function draws the mark on a rounded tile at one exact pixel size, so every icon size is sharp
def icon_tile(mask: Image.Image, size: int, tile_color: Tuple[int, int, int], mark_color: Tuple[int, int, int]) -> Image.Image:
    big = size * SUPERSAMPLE
    corner_mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(corner_mask).rounded_rectangle([0, 0, big - 1, big - 1], radius=int(big * TILE_CORNER), fill=255)
    tile = Image.new("RGBA", (big, big), tile_color + (255,))
    tile.putalpha(corner_mask)
    mark_size = int(big * MARK_SCALE)
    mark = colored_logo(mask, mark_color, mark_size)
    tile.alpha_composite(mark, ((big - mark_size) // 2, (big - mark_size) // 2))
    return tile.resize((size, size), Image.LANCZOS)


# this function makes the icon picture at one exact size in the chosen style: the logo itself, or the logo on a white or teal tile
def icon_picture(mask: Image.Image, size: int, style: str) -> Image.Image:
    if style == "logo":
        return colored_logo(mask, NAVY, size)
    if style == "white-tile":
        return icon_tile(mask, size, WHITE, NAVY)
    return icon_tile(mask, size, TEAL, WHITE)


# this function writes the multi-size .ico file in the chosen style, and the two header logo pictures (navy for the light theme, near-white for the dark theme)
def main(style: str = DEFAULT_ICON_STYLE, icon_path: Optional[str] = None) -> List[str]:
    mask = load_mask()
    pictures = [icon_picture(mask, size, style) for size in ICON_SIZES]
    icon_path = icon_path or os.path.join(ASSETS_FOLDER, "argus.ico")
    pictures[-1].save(icon_path, format="ICO", sizes=[(size, size) for size in ICON_SIZES], append_images=pictures[:-1])
    written = [icon_path]
    for name, color in (("argus-logo-navy.png", NAVY), ("argus-logo-white.png", NEARLY_WHITE)):
        path = os.path.join(ASSETS_FOLDER, name)
        colored_logo(mask, color, HEADER_LOGO_PIXELS).save(path)
        written.append(path)
    return written


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build the Argus icon and logo pictures from the source logo.")
    parser.add_argument("--style", choices=ICON_STYLES, default=DEFAULT_ICON_STYLE, help="how the icon looks (default: the logo itself)")
    for written_path in main(parser.parse_args().style):
        print("wrote", os.path.normpath(written_path))
