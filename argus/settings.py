"""Argus settings: what Argus starts with, kept in a small JSON file in the PC's user folder. Only these few choices are stored, never scan results."""
import json
import os
import sys
import tempfile
from contextlib import suppress
from dataclasses import asdict, dataclass
from typing import Mapping, Optional, Tuple

from argus.keyboard_test import LAYOUTS
from argus.listing import LANGUAGES

APP_VERSION = "1.0.0"
THEME_NAMES = ("Light", "Dark")
MAX_NOTES_LENGTH = 300
MAX_SELLER_FIELD_LENGTH = 120
TEXT_SETTINGS = {"listing_notes": MAX_NOTES_LENGTH, "seller_name": MAX_SELLER_FIELD_LENGTH, "seller_meetup": MAX_SELLER_FIELD_LENGTH, "seller_contact": MAX_SELLER_FIELD_LENGTH,
                 "seller_payment": MAX_SELLER_FIELD_LENGTH, "seller_warranty": MAX_SELLER_FIELD_LENGTH}  # every text setting with its longest allowed length
BOOL_SETTINGS = ("hide_serial", "auto_battery_report", "keyboard_auto_pass", "auto_scan_on_open")
SETTINGS_FILE_NAME = "settings.json"


# this class holds the choices Argus remembers; nothing from a scan is ever stored here
@dataclass
class Settings:
    theme: str = "Light"
    keyboard_layout: str = "Laptop"
    listing_language: str = "English"
    listing_notes: str = ""
    seller_name: str = ""  # the next five are added to the end of every listing; only the ones that are filled in appear
    seller_meetup: str = ""
    seller_contact: str = ""
    seller_payment: str = ""
    seller_warranty: str = ""
    hide_serial: bool = True  # leave the serial number out of saved reports
    auto_battery_report: bool = False  # make the Windows battery report automatically when a scan finds no battery reading
    keyboard_auto_pass: bool = False  # mark the checklist item "Every key types correctly" as Pass when every key has been tested
    auto_scan_on_open: bool = False  # start scanning as soon as Argus opens


# this function gives the full path of the settings file in the PC's user folder (Windows: AppData, Mac: Application Support, Linux: .config)
def settings_path(platform: str = sys.platform, environ: Optional[Mapping[str, str]] = None, home: Optional[str] = None) -> str:
    environ = os.environ if environ is None else environ
    home_folder = home or os.path.expanduser("~")
    if platform == "win32":
        return os.path.join(environ.get("APPDATA") or os.path.join(home_folder, "AppData", "Roaming"), "Argus", SETTINGS_FILE_NAME)
    if platform == "darwin":
        return os.path.join(home_folder, "Library", "Application Support", "Argus", SETTINGS_FILE_NAME)
    return os.path.join(environ.get("XDG_CONFIG_HOME") or os.path.join(home_folder, ".config"), "argus", SETTINGS_FILE_NAME)


# this function turns whatever was read from the file into valid settings, replacing every missing or wrong value with its default
def sanitize_settings(raw: object) -> Settings:
    data = raw if isinstance(raw, dict) else {}
    defaults = Settings()
    return Settings(
        theme=data["theme"] if data.get("theme") in THEME_NAMES else defaults.theme,
        keyboard_layout=data["keyboard_layout"] if data.get("keyboard_layout") in LAYOUTS else defaults.keyboard_layout,
        listing_language=data["listing_language"] if data.get("listing_language") in LANGUAGES else defaults.listing_language,
        **{name: data[name][:limit] if isinstance(data.get(name), str) else getattr(defaults, name) for name, limit in TEXT_SETTINGS.items()},
        **{name: data[name] if isinstance(data.get(name), bool) else getattr(defaults, name) for name in BOOL_SETTINGS},
    )


# this function reads the settings file; it returns the settings and a warning text (or None), and never fails: a missing or damaged file just gives the defaults
def load_settings(path: str) -> Tuple[Settings, Optional[str]]:
    try:
        with open(path, encoding="utf-8") as handle:
            raw = json.load(handle)
    except FileNotFoundError:
        return Settings(), None
    except (OSError, ValueError) as error:
        return Settings(), f"The settings file could not be read ({error}), so the defaults are used."
    return sanitize_settings(raw), None


# this function saves the settings safely (write a temporary file, then swap it in, so a crash cannot leave a half-written file); it returns an error text, or None when saved
def save_settings(settings: Settings, path: str) -> Optional[str]:
    temp_path: Optional[str] = None
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=os.path.dirname(path), suffix=".tmp", delete=False) as handle:
            temp_path = handle.name
            json.dump(asdict(settings), handle, indent=2)
        os.replace(temp_path, path)
    except OSError as error:
        if temp_path:
            with suppress(OSError):  # the temporary file may already be gone; the save error below is what matters
                os.remove(temp_path)
        return f"The settings could not be saved ({error}). Argus works as usual but will not remember them."
    return None
