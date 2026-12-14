import json
import os
import tempfile
import unittest

from argus.settings import MAX_NOTES_LENGTH, MAX_SELLER_FIELD_LENGTH, Settings, load_settings, sanitize_settings, save_settings, settings_path


# this class tests where the settings file lives, how it is read safely and how it is saved safely
class SettingsFileTest(unittest.TestCase):
    # this method makes a temporary folder for each test and removes it afterwards
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.path = os.path.join(self.folder, "Argus", "settings.json")

    # this test confirms the file goes in the right user folder for each operating system, with fallbacks when the folder variables are missing
    def test_settings_path_per_operating_system(self):
        self.assertEqual(settings_path("win32", {"APPDATA": "C:\\Users\\me\\AppData\\Roaming"}, "C:\\Users\\me"), os.path.join("C:\\Users\\me\\AppData\\Roaming", "Argus", "settings.json"))
        self.assertEqual(settings_path("win32", {}, "/home/me"), os.path.join("/home/me", "AppData", "Roaming", "Argus", "settings.json"))
        self.assertEqual(settings_path("darwin", {}, "/Users/me"), os.path.join("/Users/me", "Library", "Application Support", "Argus", "settings.json"))
        self.assertEqual(settings_path("linux", {"XDG_CONFIG_HOME": "/custom"}, "/home/me"), os.path.join("/custom", "argus", "settings.json"))
        self.assertEqual(settings_path("linux", {}, "/home/me"), os.path.join("/home/me", ".config", "argus", "settings.json"))

    # this test confirms settings survive a save and a load, the folder is created, and no temporary file is left behind
    def test_save_and_load_round_trip(self):
        settings = Settings(theme="Dark", keyboard_layout="Mac laptop", listing_language="Taglish", listing_notes="Charger included", hide_serial=True, auto_battery_report=True,
                            keyboard_auto_pass=True, auto_scan_on_open=True, seller_name="Juan Tech Flips", seller_meetup="Quezon City", seller_contact="Messenger Juan",
                            seller_payment="COD, GCash", seller_warranty="7 days testing")
        self.assertIsNone(save_settings(settings, self.path))
        loaded, warning = load_settings(self.path)
        self.assertEqual((loaded, warning), (settings, None))
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["settings.json"])

    # this test confirms only the settings themselves are stored, so no scan result or serial number can end up in the file
    def test_only_the_settings_are_stored(self):
        save_settings(Settings(), self.path)
        with open(self.path, encoding="utf-8") as handle:
            self.assertEqual(sorted(json.load(handle)), ["auto_battery_report", "auto_scan_on_open", "hide_serial", "keyboard_auto_pass", "keyboard_layout", "listing_language",
                                                         "listing_notes", "seller_contact", "seller_meetup", "seller_name", "seller_payment", "seller_warranty", "theme"])

    # this test confirms a missing file gives the defaults quietly
    def test_missing_file_gives_defaults(self):
        self.assertEqual(load_settings(self.path), (Settings(), None))

    # this test confirms a damaged file gives the defaults and a warning instead of a crash
    def test_damaged_file_gives_defaults_and_a_warning(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write("{ this is not json")
        settings, warning = load_settings(self.path)
        self.assertEqual(settings, Settings())
        self.assertIn("could not be read", warning)

    # this test confirms every wrong value is replaced by its own default while the good values are kept, and long notes are cut
    def test_wrong_values_are_replaced_one_by_one(self):
        cleaned = sanitize_settings({"theme": "Purple", "keyboard_layout": "Giant", "listing_language": "Klingon", "listing_notes": 42, "hide_serial": "yes",
                                     "auto_battery_report": True})
        self.assertEqual(cleaned, Settings(auto_battery_report=True))
        self.assertEqual(sanitize_settings({"theme": "Dark"}).theme, "Dark")
        self.assertEqual(len(sanitize_settings({"listing_notes": "x" * 1000}).listing_notes), MAX_NOTES_LENGTH)
        self.assertEqual(sanitize_settings(["not", "a", "dict"]), Settings())

    # this test confirms the switches start at safe defaults (nothing automatic, no seller details), wrong values for them fall back to those defaults, and old settings files with removed settings still load
    def test_new_defaults_and_old_files(self):
        defaults = Settings()
        self.assertEqual((defaults.keyboard_auto_pass, defaults.auto_scan_on_open, defaults.hide_serial, defaults.auto_battery_report), (False, False, True, False))
        self.assertEqual((defaults.seller_name, defaults.seller_meetup, defaults.seller_contact, defaults.seller_payment, defaults.seller_warranty), ("", "", "", "", ""))
        self.assertEqual(sanitize_settings({"auto_scan_on_open": "yes", "keyboard_auto_pass": 1, "seller_name": 42, "seller_payment": ["COD"]}), Settings())
        old_file = {"theme": "Dark", "start_maximized": True, "listing_include_bios": False, "listing_include_keyboard": False}
        self.assertEqual(sanitize_settings(old_file), Settings(theme="Dark"))

    # this test confirms each seller detail is cut to its own length limit
    def test_seller_details_are_cut_to_their_limit(self):
        cleaned = sanitize_settings({"seller_name": "n" * 1000, "seller_contact": "c" * 1000})
        self.assertEqual((len(cleaned.seller_name), len(cleaned.seller_contact)), (MAX_SELLER_FIELD_LENGTH, MAX_SELLER_FIELD_LENGTH))

    # this test confirms a settings folder that cannot be created gives an error text and leaves nothing behind
    def test_save_failure_gives_a_message(self):
        blocker = os.path.join(self.folder, "blocker")
        with open(blocker, "w", encoding="utf-8") as handle:
            handle.write("a file where a folder is needed")
        message = save_settings(Settings(), os.path.join(blocker, "settings.json"))
        self.assertIn("could not be saved", message)
        self.assertEqual(os.listdir(self.folder), ["blocker"])


if __name__ == "__main__":
    unittest.main()
