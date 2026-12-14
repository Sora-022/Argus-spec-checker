"""Window and taskbar icon for Argus on Windows, working both from source and inside the built .exe."""
import os
import sys
from typing import Optional

APP_ID = "Argus.SpecChecker"  # makes Windows treat Argus as its own program, not as Python
ICON_RELATIVE_PATH = os.path.join("assets", "argus.ico")
LOGO_NAVY_PATH = os.path.join("assets", "argus-logo-navy.png")  # for the light theme
LOGO_WHITE_PATH = os.path.join("assets", "argus-logo-white.png")  # for the dark theme


# this function finds a bundled file, both when running from source and inside the PyInstaller .exe
def resource_path(relative_path: str) -> str:
    base_folder = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_folder, relative_path)


# this function finds the logo picture that suits the theme (near-white on the dark theme, navy on the light theme), or None when the file is missing
def logo_path(dark_theme: bool) -> Optional[str]:
    path = resource_path(LOGO_WHITE_PATH if dark_theme else LOGO_NAVY_PATH)
    return path if os.path.exists(path) else None


# this function tells Windows that Argus is its own program, so the taskbar shows Argus's icon instead of Python's; returns True when it worked
def set_taskbar_identity() -> bool:
    if sys.platform != "win32":
        return False
    import ctypes
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except (AttributeError, OSError):
        return False  # only cosmetic: Argus works fine with the default taskbar icon
    return True


# this function puts the Argus icon on the window's title bar and taskbar button; returns True when it worked
def set_window_icon(root) -> bool:
    icon_path = resource_path(ICON_RELATIVE_PATH)
    if sys.platform != "win32" or not os.path.exists(icon_path):
        return False
    try:
        root.iconbitmap(default=icon_path)
    except Exception:  # Tk raises its own error type here, and a missing icon must never stop the program
        return False
    return True
