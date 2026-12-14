"""Keyboard test logic: the keyboard layouts and which keys have been pressed (no window code, so it can be tested without a screen)."""
from dataclasses import dataclass, replace
from typing import Dict, Iterator, List, Optional, Set, Tuple


# this class describes one key: its id, the text printed on it, its width and height in key units, the key names Tk reports for it, and whether it can be detected
@dataclass(frozen=True)
class KeyDef:
    key_id: str
    label: str
    width: float = 1.0
    keysyms: Tuple[str, ...] = ()
    detectable: bool = True
    name: str = ""  # a longer name for the "not pressed yet" list, for keys whose label is not unique (two Shift keys)
    height: float = 1.0  # the tall numpad + and Enter keys are 2
    spacer: bool = False  # an empty gap between key groups: nothing is drawn


# this function makes a letter key: Tk reports the lower-case name normally and the upper-case name when Shift or Caps Lock is on
def _letter(letter: str) -> KeyDef:
    return KeyDef(letter, letter, 1.0, (letter.lower(), letter))


# this function makes a key with a second symbol under Shift, for example "1" and "exclam"
def _symbol(label: str, keysym: str, shifted_keysym: str) -> KeyDef:
    return KeyDef(label, label, 1.0, (keysym, shifted_keysym))


# this function makes a key from its id, its label and the Tk names it can report
def _special(key_id: str, label: str, *keysyms: str, name: str = "", detectable: bool = True) -> KeyDef:
    return KeyDef(key_id, label, 1.0, keysyms, detectable, name)


# this function makes a numpad digit key; with Num Lock off the same key reports a navigation name such as KP_Home
def _numpad(digit: str, navigation_keysym: str) -> KeyDef:
    return KeyDef(f"Num{digit}", digit, 1.0, (f"KP_{digit}", navigation_keysym), name=f"Numpad {digit}")


# this function builds every key that any layout can use, by key id
def _make_base_keys() -> Dict[str, KeyDef]:
    keys = [_special("Esc", "Esc", "Escape")]
    keys += [_special(f"F{number}", f"F{number}", f"F{number}") for number in range(1, 13)]
    keys += [_letter(letter) for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"]
    keys += [_symbol(*symbol) for symbol in (("`", "grave", "asciitilde"), ("1", "1", "exclam"), ("2", "2", "at"), ("3", "3", "numbersign"), ("4", "4", "dollar"),
                                             ("5", "5", "percent"), ("6", "6", "asciicircum"), ("7", "7", "ampersand"), ("8", "8", "asterisk"), ("9", "9", "parenleft"),
                                             ("0", "0", "parenright"), ("-", "minus", "underscore"), ("=", "equal", "plus"), ("[", "bracketleft", "braceleft"),
                                             ("]", "bracketright", "braceright"), ("\\", "backslash", "bar"), (";", "semicolon", "colon"), ("'", "apostrophe", "quotedbl"),
                                             (",", "comma", "less"), (".", "period", "greater"), ("/", "slash", "question"))]
    keys += [_special("Del", "Del", "Delete", name="Delete"), _special("Backspace", "Backspace", "BackSpace"), _special("Tab", "Tab", "Tab", "ISO_Left_Tab"),
             _special("Caps", "Caps", "Caps_Lock", name="Caps Lock"), _special("Enter", "Enter", "Return"), _special("Space", "Space", "space"),
             _special("ShiftL", "Shift", "Shift_L", name="Left Shift"), _special("ShiftR", "Shift", "Shift_R", name="Right Shift"),
             _special("CtrlL", "Ctrl", "Control_L", name="Left Ctrl"), _special("CtrlR", "Ctrl", "Control_R", name="Right Ctrl"),
             _special("AltL", "Alt", "Alt_L", name="Left Alt"), _special("AltR", "Alt", "Alt_R", "ISO_Level3_Shift", name="Right Alt"),
             _special("Win", "Win", "Win_L", "Super_L", name="Windows key"), _special("WinR", "Win", "Win_R", "Super_R", name="Right Windows key"),
             _special("Menu", "Menu", "Menu", "App", name="Menu key"), _special("Fn", "Fn", name="Fn", detectable=False),
             _special("Left", "\u2190", "Left", name="Left arrow"), _special("Up", "\u2191", "Up", name="Up arrow"),
             _special("Down", "\u2193", "Down", name="Down arrow"), _special("Right", "\u2192", "Right", name="Right arrow"),
             _special("PrtSc", "PrtSc", "Print", name="Print Screen"), _special("ScrLk", "ScrLk", "Scroll_Lock", name="Scroll Lock"), _special("Pause", "Pause", "Pause"),
             _special("Ins", "Ins", "Insert", name="Insert"), _special("Home", "Home", "Home"), _special("End", "End", "End"),
             _special("PgUp", "PgUp", "Prior", name="Page Up"), _special("PgDn", "PgDn", "Next", name="Page Down"),
             _special("NumLock", "Num", "Num_Lock", name="Num Lock"), _special("NumDiv", "/", "KP_Divide", name="Numpad /"), _special("NumMul", "*", "KP_Multiply", name="Numpad *"),
             _special("NumSub", "-", "KP_Subtract", name="Numpad -"), replace(_special("NumAdd", "+", "KP_Add", name="Numpad +"), height=2.0),
             replace(_special("NumEnter", "Enter", "KP_Enter", name="Numpad Enter"), height=2.0), _special("NumDot", ".", "KP_Decimal", "KP_Delete", name="Numpad .")]
    keys += [_numpad(digit, navigation) for digit, navigation in (("0", "KP_Insert"), ("1", "KP_End"), ("2", "KP_Down"), ("3", "KP_Next"), ("4", "KP_Left"),
                                                                 ("5", "KP_Begin"), ("6", "KP_Right"), ("7", "KP_Home"), ("8", "KP_Up"), ("9", "KP_Prior"))]
    keys += [_special("CmdL", "cmd", "Meta_L", "Win_L", "Super_L", name="Left Command"), _special("CmdR", "cmd", "Meta_R", "Win_R", "Super_R", name="Right Command"),
             _special("OptL", "option", "Alt_L", name="Left Option"), _special("OptR", "option", "Alt_R", "ISO_Level3_Shift", name="Right Option"),
             _special("Power", "Power", name="Power / Touch ID", detectable=False)]
    return {key.key_id: key for key in keys}


BASE_KEYS = _make_base_keys()


# this function builds one row from short items: a key id, (key id, width), (key id, width, label), or a plain number for an empty gap
def _row(*items) -> Tuple[KeyDef, ...]:
    row: List[KeyDef] = []
    for item in items:
        if isinstance(item, (int, float)):
            row.append(KeyDef("", "", float(item), spacer=True))
        elif isinstance(item, str):
            row.append(BASE_KEYS[item])
        else:
            key = BASE_KEYS[item[0]]
            row.append(replace(key, width=item[1], label=item[2]) if len(item) > 2 else replace(key, width=item[1]))
    return tuple(row)


# this class is one keyboard layout: its rows of keys, and lookups from key id and from Tk key name to the key
class Layout:
    # this method builds the layout from its name and rows and prepares the lookups and sizes
    def __init__(self, name: str, rows: Tuple[Tuple[KeyDef, ...], ...]) -> None:
        self.name = name
        self.rows = rows
        self.keys: List[KeyDef] = [key for row in rows for key in row if not key.spacer]
        self.keys_by_id: Dict[str, KeyDef] = {key.key_id: key for key in self.keys}
        self.key_by_keysym: Dict[str, KeyDef] = {keysym: key for key in self.keys for keysym in key.keysyms}
        self.width_units = max(sum(key.width for key in row) for row in rows)
        self.row_count = len(rows)
        self.total_keys = sum(1 for key in self.keys if key.detectable)

    # this method lists every drawn key with its row number and its left edge (in key units) so the window can place it
    def positions(self) -> Iterator[Tuple[KeyDef, int, float]]:
        for row_number, row in enumerate(self.rows):
            left_edge = 0.0
            for key in row:
                if not key.spacer:
                    yield key, row_number, left_edge
                left_edge += key.width


FUNCTION_KEYS = [f"F{number}" for number in range(1, 13)]
NUMBER_ROW = ["`", *"1234567890", "-", "=", ("Backspace", 2)]
QWERTY_ROW = [("Tab", 1.5), *"QWERTYUIOP", "[", "]", ("\\", 1.5)]
HOME_ROW = [("Caps", 1.75), *"ASDFGHJKL", ";", "'", ("Enter", 2.25)]
SHIFT_ROW = [("ShiftL", 2.25), *"ZXCVBNM", ",", ".", "/", ("ShiftR", 2.75)]
FULL_BOTTOM_ROW = [("CtrlL", 1.25), ("Win", 1.25), ("AltL", 1.25), ("Space", 6.25), ("AltR", 1.25), ("WinR", 1.25), ("Menu", 1.25), ("CtrlR", 1.25)]
SPACED_FUNCTION_ROW = ["Esc", 1, *FUNCTION_KEYS[:4], 0.5, *FUNCTION_KEYS[4:8], 0.5, *FUNCTION_KEYS[8:]]

LAPTOP = Layout("Laptop", (
    _row("Esc", *FUNCTION_KEYS, ("Del", 2)), _row(*NUMBER_ROW), _row(*QWERTY_ROW), _row(*HOME_ROW), _row(*SHIFT_ROW),
    _row(("CtrlL", 1.25), "Fn", ("Win", 1.25), ("AltL", 1.25), ("Space", 3.75), ("AltR", 1.25), ("CtrlR", 1.25), "Left", "Up", "Down", "Right"),
))
SEVENTY_FIVE = Layout("75%", (
    _row("Esc", *FUNCTION_KEYS, "PrtSc", "Ins", "Del"), _row(*NUMBER_ROW, "PgUp"), _row(*QWERTY_ROW, "PgDn"), _row(*HOME_ROW, "Home"),
    _row(("ShiftL", 2.25), *"ZXCVBNM", ",", ".", "/", ("ShiftR", 1.75), "Up", "End"),
    _row(("CtrlL", 1.25), ("Win", 1.25), ("AltL", 1.25), ("Space", 5.25), "AltR", "Fn", "CtrlR", "Left", "Down", "Right"),
))
TKL = Layout("TKL", (
    _row(*SPACED_FUNCTION_ROW, 0.5, "PrtSc", "ScrLk", "Pause"), _row(*NUMBER_ROW, 0.5, "Ins", "Home", "PgUp"), _row(*QWERTY_ROW, 0.5, "Del", "End", "PgDn"),
    _row(*HOME_ROW), _row(*SHIFT_ROW, 0.5, 1, "Up"), _row(*FULL_BOTTOM_ROW, 0.5, "Left", "Down", "Right"),
))
FULL = Layout("Full size", (
    _row(*SPACED_FUNCTION_ROW, 0.5, "PrtSc", "ScrLk", "Pause"),
    _row(*NUMBER_ROW, 0.5, "Ins", "Home", "PgUp", 0.5, "NumLock", "NumDiv", "NumMul", "NumSub"),
    _row(*QWERTY_ROW, 0.5, "Del", "End", "PgDn", 0.5, "Num7", "Num8", "Num9", "NumAdd"),
    _row(*HOME_ROW, 0.5, 3, 0.5, "Num4", "Num5", "Num6"),
    _row(*SHIFT_ROW, 0.5, 1, "Up", 1, 0.5, "Num1", "Num2", "Num3", "NumEnter"),
    _row(*FULL_BOTTOM_ROW, 0.5, "Left", "Down", "Right", 0.5, ("Num0", 2), "NumDot"),
))
MAC = Layout("Mac laptop", (
    _row(("Esc", 1.5), *FUNCTION_KEYS, ("Power", 1.5)), _row("`", *"1234567890", "-", "=", ("Backspace", 2, "delete")), _row(*QWERTY_ROW),
    _row(("Caps", 1.75), *"ASDFGHJKL", ";", "'", ("Enter", 2.25, "return")), _row(*SHIFT_ROW),
    _row("Fn", "CtrlL", "OptL", ("CmdL", 1.25), ("Space", 4.5), ("CmdR", 1.25), "OptR", "Left", "Up", "Down", "Right"),
))
LAYOUTS: Dict[str, Layout] = {layout.name: layout for layout in (LAPTOP, SEVENTY_FIVE, TKL, FULL, MAC)}


# this class is the outcome of a keyboard test: how many keys were pressed, out of how many keys of the chosen layout can be detected
@dataclass(frozen=True)
class KeyboardResult:
    tested: int
    total: int


# this class remembers which keys were pressed (by the names Tk reported), so the picture can show them on whichever layout is chosen
class KeyboardTester:
    # this method starts with no keys pressed and the Laptop layout
    def __init__(self, layout: Layout = LAPTOP) -> None:
        self.layout = layout
        self.seen_keysyms: List[str] = []  # every key name seen, in the order first seen
        self.held_keysyms: Set[str] = set()

    # this method switches the layout; keys already pressed stay tested on the new layout when it has the same key
    def set_layout(self, layout: Layout) -> None:
        self.layout = layout

    # this property gives the ids of the keys of the current layout that have been pressed at least once
    @property
    def pressed_ids(self) -> Set[str]:
        return {self.layout.key_by_keysym[keysym].key_id for keysym in self.seen_keysyms if keysym in self.layout.key_by_keysym}

    # this property gives the ids of the keys of the current layout that are held down right now
    @property
    def held_ids(self) -> Set[str]:
        return {self.layout.key_by_keysym[keysym].key_id for keysym in self.held_keysyms if keysym in self.layout.key_by_keysym}

    # this property lists the key names seen that are not on the current layout (for example a number pad on a laptop layout)
    @property
    def unknown_keysyms(self) -> List[str]:
        return [keysym for keysym in self.seen_keysyms if keysym not in self.layout.key_by_keysym]

    # this method records a key going down and returns its key id on the current layout, or None for a key that is not on it
    def press(self, keysym: str) -> Optional[str]:
        if keysym not in self.seen_keysyms:
            self.seen_keysyms.append(keysym)
        self.held_keysyms.add(keysym)
        key = self.layout.key_by_keysym.get(keysym)
        return key.key_id if key else None

    # this method records a key coming up and returns its key id, or None for an unknown key
    def release(self, keysym: str) -> Optional[str]:
        key = self.layout.key_by_keysym.get(keysym)
        if key is None:
            self.held_keysyms.discard(keysym)
            return None
        self.held_keysyms.difference_update(key.keysyms)  # releasing Shift first can change the name Tk reports when the key comes up
        return key.key_id

    # this method summarizes the test for the sales listing: keys pressed on the current layout, out of the keys that can be detected
    def result(self) -> KeyboardResult:
        return KeyboardResult(tested=len(self.pressed_ids), total=self.layout.total_keys)

    # this method forgets everything so the test can start again
    def reset(self) -> None:
        self.seen_keysyms.clear()
        self.held_keysyms.clear()

    # this method lists the names of the detectable keys of the current layout that have not been pressed yet, in keyboard order
    def untested_names(self) -> List[str]:
        pressed = self.pressed_ids
        return [key.name or key.label for key in self.layout.keys if key.detectable and key.key_id not in pressed]


KEY_UNIT = 52  # pixels per key unit until the real window size is known
MIN_KEY_UNIT, MAX_KEY_UNIT = 30, 104
KEY_PADDING = 8  # pixels between the keyboard's edge and its keys
STAGE_MARGIN = 24  # empty pixels kept around the keyboard
TEXT_BLOCK_HEIGHT = 170  # pixels kept under the keyboard for the "last key", "not pressed yet" and note lines
FONT_PER_UNIT, MIN_FONT_SIZE = 0.18, 7


# this function works out how many pixels one key unit should be so the keyboard fits the space it has, as large as possible but never beyond the limits
def fit_key_unit(layout: Layout, stage_width: int, stage_height: int) -> int:
    if stage_width <= 1 or stage_height <= 1:  # the window has not been shown yet, so its size is unknown
        return KEY_UNIT
    by_width = (stage_width - 2 * STAGE_MARGIN - 2 * KEY_PADDING) / layout.width_units
    by_height = (stage_height - TEXT_BLOCK_HEIGHT - 2 * STAGE_MARGIN - 2 * KEY_PADDING) / layout.row_count
    return int(max(MIN_KEY_UNIT, min(MAX_KEY_UNIT, by_width, by_height)))


# this function gives the text size for the labels on the keys, growing and shrinking with the key size
def key_font_size(key_unit: int) -> int:
    return max(MIN_FONT_SIZE, round(key_unit * FONT_PER_UNIT))
