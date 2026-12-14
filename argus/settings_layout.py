"""How the Settings tab arranges its cards for the space it has (pure rules, so they can be tested without a screen)."""
from typing import Dict, Tuple

MIN_COLUMN_WIDTH = 300  # pixels a column needs
COLUMN_GAP = 12  # pixels between columns
CARD_SLACK = 40  # pixels a card uses for its own padding and border
MIN_WRAP = 200  # the narrowest a hint text is allowed to be
DEFAULT_COLUMNS = 3  # used until the real width is known
CARD_KEYS = ("listing", "seller", "keyboard", "privacy", "scan", "backup", "about")
CARD_PLANS: Dict[int, Tuple[Tuple[str, ...], ...]] = {
    3: (("listing", "seller"), ("keyboard", "privacy", "scan"), ("backup", "about")),
    2: (("listing", "seller", "keyboard"), ("privacy", "scan", "backup", "about")),
    1: (CARD_KEYS,),
}


# this function says how many columns fit in the width: three on a wide window, two on a medium one, one on a narrow one
def column_count(width: int) -> int:
    if width <= 0:  # the window has not been shown yet, so its size is unknown
        return DEFAULT_COLUMNS
    return max(1, min(DEFAULT_COLUMNS, (width + COLUMN_GAP) // (MIN_COLUMN_WIDTH + COLUMN_GAP)))


# this function gives the width hint texts should wrap at, so they fit inside a card of that column
def wrap_width(width: int, columns: int) -> int:
    column_width = (max(width, 0) - (columns - 1) * COLUMN_GAP) // columns
    return max(MIN_WRAP, column_width - CARD_SLACK)
