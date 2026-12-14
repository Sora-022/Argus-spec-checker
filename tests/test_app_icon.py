import os
import struct
import sys
import types
import unittest
from unittest.mock import patch

from argus import app_icon


# this class is a fake tkinter window that remembers which icon it was given, and can be told to fail
class FakeRoot:
    # this method creates the fake window
    def __init__(self, fail=False):
        self.icon_path, self.fail = None, fail

    # this method pretends to set the window icon, or fails like a Tk error would
    def iconbitmap(self, default=None):
        if self.fail:
            raise RuntimeError("cannot load icon")
        self.icon_path = default


# this class tests where the icon file is found and that the window and taskbar icon calls are made safely
class AppIconTest(unittest.TestCase):
    # this test confirms the icon is found next to the code when running from source, and inside the bundle when running as the .exe
    def test_resource_path_source_and_bundle(self):
        self.assertTrue(os.path.exists(app_icon.resource_path(app_icon.ICON_RELATIVE_PATH)))
        with patch.object(sys, "_MEIPASS", "bundle_folder", create=True):
            self.assertEqual(app_icon.resource_path("assets/argus.ico"), os.path.join("bundle_folder", "assets/argus.ico"))

    # this test confirms the window icon is set on Windows
    def test_window_icon_is_set_on_windows(self):
        root = FakeRoot()
        with patch.object(sys, "platform", "win32"):
            self.assertTrue(app_icon.set_window_icon(root))
        self.assertEqual(root.icon_path, app_icon.resource_path(app_icon.ICON_RELATIVE_PATH))

    # this test confirms other systems are left alone, and an icon error never stops the program
    def test_window_icon_skipped_or_failing_is_not_fatal(self):
        untouched = FakeRoot()
        with patch.object(sys, "platform", "linux"):
            self.assertFalse(app_icon.set_window_icon(untouched))
        self.assertIsNone(untouched.icon_path)
        with patch.object(sys, "platform", "win32"):
            self.assertFalse(app_icon.set_window_icon(FakeRoot(fail=True)))

    # this test confirms the taskbar identity is requested on Windows and a failure is not fatal
    def test_taskbar_identity(self):
        calls = []
        shell = types.SimpleNamespace(SetCurrentProcessExplicitAppUserModelID=calls.append)
        fake_ctypes = types.SimpleNamespace(windll=types.SimpleNamespace(shell32=shell))
        with patch.object(sys, "platform", "win32"), patch.dict(sys.modules, {"ctypes": fake_ctypes}):
            self.assertTrue(app_icon.set_taskbar_identity())
        self.assertEqual(calls, [app_icon.APP_ID])
        with patch.object(sys, "platform", "win32"), patch.dict(sys.modules, {"ctypes": types.SimpleNamespace()}):
            self.assertFalse(app_icon.set_taskbar_identity())
        with patch.object(sys, "platform", "linux"):
            self.assertFalse(app_icon.set_taskbar_identity())

    # this test confirms the icon file really holds all seven Windows icon sizes (read straight from the .ico header, no image library needed)
    def test_icon_file_has_every_size(self):
        with open(app_icon.resource_path(app_icon.ICON_RELATIVE_PATH), "rb") as handle:
            reserved, kind, count = struct.unpack("<HHH", handle.read(6))
            widths = [handle.read(16)[0] or 256 for _ in range(count)]
        self.assertEqual((reserved, kind), (0, 1))
        self.assertEqual(sorted(widths), [16, 24, 32, 48, 64, 128, 256])

    # this test confirms both logo pictures exist, are real PNG files of the expected size, and the right one is chosen for each theme
    def test_logo_pictures(self):
        for dark, expected_name in ((False, "argus-logo-navy.png"), (True, "argus-logo-white.png")):
            path = app_icon.logo_path(dark_theme=dark)
            self.assertTrue(path.endswith(expected_name), path)
            with open(path, "rb") as handle:
                header = handle.read(24)
            self.assertEqual(header[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", header[16:24]), (30, 30))

    # this test confirms a missing logo file gives None instead of an error
    def test_missing_logo_gives_none(self):
        with patch.object(app_icon, "LOGO_NAVY_PATH", os.path.join("assets", "does-not-exist.png")):
            self.assertIsNone(app_icon.logo_path(dark_theme=False))


if __name__ == "__main__":
    unittest.main()
