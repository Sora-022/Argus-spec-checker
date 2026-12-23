import json
import os
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import argus

from argus.checklist import FAIL, FAIR, PASS
from argus.keyboard_test import KEY_PADDING, LAYOUTS, MAX_KEY_UNIT, fit_key_unit, key_font_size
from argus.models import FOUND_PREFIX, Battery, ScanError
from argus.scanners.windows import parse_windows
from argus.settings_layout import CARD_PLANS, wrap_width
from tests.fake_tk import FakeWidget, find_buttons, make_fake_tk
from tests.test_scanners import WINDOWS_RAW

FIRST_ITEMS = ["body_damage", "liquid", "screws", "pixels", "brightness"]  # checklist order, top to bottom


# this class runs the real gui.py against a fake tkinter, to catch redraw and logic bugs without a screen
class GuiLogicTest(unittest.TestCase):
    # this method opens the app with fake tkinter and restores package state after each test
    def setUp(self):
        self.tk, self.shown = make_fake_tk()
        gui_attribute = patch.object(argus, "gui", getattr(argus, "gui", None), create=True)
        gui_attribute.start()
        self.addCleanup(gui_attribute.stop)
        patcher = patch.dict(sys.modules, {"tkinter": self.tk, "tkinter.filedialog": self.tk.filedialog, "tkinter.messagebox": self.tk.messagebox})
        patcher.start()
        self.addCleanup(patcher.stop)
        sys.modules.pop("argus.gui", None)
        import argus.gui as gui
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.settings_file = os.path.join(folder.name, "Argus", "settings.json")
        self.app = gui.ArgusApp(self.tk.Tk(), settings_file=self.settings_file)
        raw = {key: value for key, value in WINDOWS_RAW.items() if not key.startswith("battery")}
        self.app._finish_scan(parse_windows(raw))

    # this method clicks the first living button with the given text on the open page
    def click(self, text):
        buttons = find_buttons(self.app.pages[self.app.current_tab], text)
        self.assertTrue(buttons, f"no '{text}' button on the {self.app.current_tab} tab")
        buttons[0].options["command"]()

    # this test checks screen colors and preserves the manual rating
    def test_screen_test_colors_and_exit(self):
        self.app._select_tab("Checklist")
        self.app._set_check("pixels", FAIR)
        with patch.object(self.tk, "Toplevel", create=True) as window:
            self.click("Test screen")
            screen = window.return_value
            self.assertEqual(window.call_args.kwargs["bg"], "#ffffff")
            screen.attributes.assert_called_with("-fullscreen", True)
            controls = dict(call.args for call in screen.bind.call_args_list)
            for color in ("#000000", "#ff0000", "#00ff00", "#0000ff"):
                controls["<Button-1>"](None)
                screen.configure.assert_called_with(bg=color)
            screen.destroy.assert_not_called()
            controls["<space>"](None)
            screen.destroy.assert_called_once()
            self.assertEqual(self.app.check_vars["pixels"].get(), FAIR)

    # this test checks that Escape closes the screen test immediately
    def test_screen_test_escape(self):
        self.app._select_tab("Checklist")
        with patch.object(self.tk, "Toplevel", create=True) as window:
            self.click("Test screen")
            screen = window.return_value
            controls = dict(call.args for call in screen.bind.call_args_list)
            controls["<Escape>"](None)
            screen.destroy.assert_called_once()

    # this test is the reported bug: after rating one item the checklist must stay drawn so the next item can be rated without switching tabs
    def test_rating_an_item_keeps_the_checklist_usable(self):
        self.app._select_tab("Checklist")
        self.click("Pass")
        self.assertEqual(self.app.check_vars["body_damage"].get(), PASS)
        self.assertGreaterEqual(len(find_buttons(self.app.pages["Checklist"], "Pass")), 10)
        self.click("Pass")
        self.assertEqual(self.app.check_vars["liquid"].get(), PASS)

    # this test confirms many ratings in a row all work and the delayed scroll-restore callbacks of replaced pages do not fail
    def test_rating_several_items_in_a_row(self):
        self.app._select_tab("Checklist")
        for _ in FIRST_ITEMS:
            self.click("Pass")
        self.assertEqual([self.app.check_vars[key].get() for key in FIRST_ITEMS], [PASS] * len(FIRST_ITEMS))
        for callback in list(FakeWidget.after_queue):
            callback()

    # this test confirms clicking a chosen rating again clears it
    def test_clicking_the_same_rating_again_clears_it(self):
        self.app._select_tab("Checklist")
        self.click("Pass")
        self.click("\u2713 Pass")
        self.assertEqual(self.app.check_vars["body_damage"].get(), "not_checked")

    # this test confirms the theme and tab switches keep the ratings, price and language
    def test_theme_and_tab_switch_keep_state(self):
        self.app._select_tab("Checklist")
        self.click("Pass")
        self.app.price_var.set("18500")
        self.app._toggle_theme()
        self.app._select_tab("Listing")
        self.assertEqual((self.app.theme_name, self.app.current_tab), ("Dark", "Listing"))
        self.assertEqual((self.app.check_vars["body_damage"].get(), self.app.price_var.get()), (PASS, "18500"))

    # this test confirms Fair and Fail show up in the live listing preview
    def test_live_listing_preview(self):
        self.app.price_var.set("18500")
        self.app._set_check("pixels", FAIR)
        self.app._set_check("ports", FAIL)
        text = self.app.listing_text.content
        self.assertIn("Minor flaws:", text)
        self.assertIn("A port does not work", text)
        self.assertIn("Price: \u20b118,500", text)

    # this test confirms the battery report button is offered only while there is no battery reading, and the note appears after it
    def test_battery_report_button_and_note(self):
        self.assertTrue(find_buttons(self.app.pages["Scan"], "Run battery report"))
        self.app._finish_battery_report(Battery(48000, 40800, 250))
        self.assertFalse(find_buttons(self.app.pages["Scan"], "Run battery report"))
        self.assertTrue(any("battery report" in note for note in self.app.report.scan_notes))

    # this test confirms a finished background task hands over its result and an error shows a message box
    def test_background_task_result_and_error(self):
        done = []
        self.app._run_in_background(lambda: 42, done.append, "working")
        time.sleep(0.3)
        FakeWidget.after_queue[-1]()
        self.assertEqual((done, self.app.busy), ([42], False))

        def failing_task():
            raise ScanError("no battery")

        self.app._run_in_background(failing_task, done.append, "working")
        time.sleep(0.3)
        FakeWidget.after_queue[-1]()
        self.assertEqual(self.shown[-1][1], "no battery")

    # this method runs the queued poll callbacks until the background task has finished
    def drain_background(self):
        for _ in range(100):
            if not self.app.busy:
                return
            time.sleep(0.02)
            FakeWidget.after_queue[-1]()
        self.fail("the background task never finished")

    # this test confirms a scan shows the terminal with progress lines, then the results, and the log stays available afterwards
    def test_scan_shows_terminal_then_results(self):
        def fake_scan(progress):
            progress("Reading processor", 0.25)
            progress("Reading drives", 0.5)
            return parse_windows(WINDOWS_RAW)

        with patch.object(sys.modules["argus.gui"], "scan_this_machine", fake_scan):
            self.app._start_scan()
        self.assertTrue(self.app.log_visible)
        self.assertTrue(self.app.busy)
        self.drain_background()
        log = "\n".join(self.app.scan_log)
        for expected in ("Scan started", "Reading processor", "Reading drives", "Scan complete"):
            self.assertIn(expected, log)
        self.assertFalse(self.app.log_visible)
        self.assertTrue(find_buttons(self.app.pages["Scan"], "View scan log"))
        self.app._toggle_scan_log()
        self.assertTrue(self.app.log_visible)
        self.assertIn("Reading drives", self.app.scan_terminal.content)

    # this test confirms progress lines are added in place, without redrawing the whole Scan page for every line (no flicker)
    def test_progress_does_not_redraw_the_page(self):
        def fake_scan(progress):
            for index in range(5):
                progress(f"step {index}", index / 5)
            return parse_windows(WINDOWS_RAW)

        with patch.object(sys.modules["argus.gui"], "scan_this_machine", fake_scan):
            with patch.object(self.app, "_render_scan", wraps=self.app._render_scan) as spy:
                self.app._start_scan()
                self.drain_background()
        self.assertEqual(spy.call_count, 2)

    # this test confirms a failed scan is written in the terminal and shown in a message box, and the terminal stays open to read it
    def test_scan_failure_is_logged_and_shown(self):
        def failing_scan(progress):
            progress("Reading processor", 0.1)
            raise ScanError("PowerShell is missing")

        with patch.object(sys.modules["argus.gui"], "scan_this_machine", failing_scan):
            self.app._start_scan()
            self.drain_background()
        self.assertTrue(any("FAILED: PowerShell is missing" in line for line in self.app.scan_log))
        self.assertEqual(self.shown[-1][1], "PowerShell is missing")
        self.assertTrue(self.app.log_visible)

    # this method makes a fake Tk key event with the key name and code
    @staticmethod
    def key_event(keysym, keycode=0):
        return SimpleNamespace(keysym=keysym, keycode=keycode)

    # this test confirms a key lights up while held, turns green when released (tested), and the heading counts it
    def test_keyboard_key_lights_then_stays_tested(self):
        self.app._select_tab("Keyboard")
        colors, label = self.app.colors, self.app.key_labels["A"]
        self.assertEqual(label.options["bg"], colors["bg"])
        self.assertEqual(self.app._on_key_press(self.key_event("a", 65)), "break")
        self.assertEqual(label.options["bg"], colors["accent"])
        self.assertEqual(self.app._on_key_release(self.key_event("a", 65)), "break")
        self.assertEqual(label.options["bg"], colors["pass"])
        self.assertEqual(self.app.keyboard_ui["status"].options["text"], f"1 of {LAYOUTS['Laptop'].total_keys} keys tested")
        self.assertIn("Last key: a", self.app.keyboard_ui["last"].options["text"])

    # this test confirms capital letters and shifted symbols light the physical key, and unknown keys are listed
    def test_keyboard_shift_and_unknown_keys(self):
        self.app._select_tab("Keyboard")
        self.app._on_key_press(self.key_event("A"))
        self.app._on_key_press(self.key_event("exclam"))
        self.app._on_key_press(self.key_event("KP_5"))
        self.assertEqual(self.app.keyboard.pressed_ids, {"A", "1"})
        self.assertIn("Other keys detected: KP_5", self.app.keyboard_ui["missing"].options["text"])

    # this test confirms pressing keys changes colors in place and never redraws the whole Keyboard page (no flicker)
    def test_keyboard_presses_do_not_redraw_the_page(self):
        self.app._select_tab("Keyboard")
        with patch.object(self.app, "_render_keyboard", wraps=self.app._render_keyboard) as spy:
            for keysym in "qwertyuiop":
                self.app._on_key_press(self.key_event(keysym))
                self.app._on_key_release(self.key_event(keysym))
        self.assertEqual(spy.call_count, 0)

    # this test confirms tested keys survive a tab switch and a theme change, and Reset clears them
    def test_keyboard_state_survives_tab_and_theme_and_reset_clears_it(self):
        self.app._select_tab("Keyboard")
        self.app._on_key_press(self.key_event("space"))
        self.app._on_key_release(self.key_event("space"))
        self.app._select_tab("Scan")
        self.app._toggle_theme()
        self.app._select_tab("Keyboard")
        self.assertEqual(self.app.key_labels["Space"].options["bg"], self.app.colors["pass"])
        self.app._reset_keyboard()
        self.assertEqual(self.app.key_labels["Space"].options["bg"], self.app.colors["bg"])
        self.assertEqual(self.app.keyboard.pressed_ids, set())

    # this test confirms the Fn key is shown but dimmed, because the laptop handles it internally
    def test_keyboard_fn_key_is_dimmed(self):
        self.app._select_tab("Keyboard")
        self.assertEqual(self.app.key_labels["Fn"].options["fg"], self.app.colors["muted"])

    # this method collects every piece of text shown by a widget and everything inside it
    @staticmethod
    def all_texts(widget):
        texts = [widget.options["text"]] if "text" in widget.options else []
        for child in widget.children:
            texts += GuiLogicTest.all_texts(child)
        return texts

    # this test confirms the Guided start screen explains the scan before a first check
    def test_guided_scan_welcome_is_clear_before_first_scan(self):
        self.app.report = None
        self.app._render_scan()
        texts = self.all_texts(self.app.pages["Scan"])
        self.assertIn("Before you begin", texts)
        self.assertIn("Let's get to know this computer.", texts)
        self.assertTrue(find_buttons(self.app.pages["Scan"], "Check this computer"))

    # this test confirms navigation changes layout at narrower window widths
    def test_guided_navigation_responds_to_window_width(self):
        self.app._arrange_navigation(1000)
        self.assertEqual(self.app.navigation_layout, "sidebar")
        self.app._arrange_navigation(700)
        self.assertEqual(self.app.navigation_layout, "top")
        self.app._arrange_navigation(500)
        self.assertEqual(self.app.navigation_layout, "compact")

    # this test confirms the word ARGUS no longer appears on the tab bar or anywhere on the pages
    def test_header_has_no_argus_label(self):
        self.assertNotIn("ARGUS", self.all_texts(self.app.window))
        self.assertIn("Keyboard", self.all_texts(self.app.window))

    # this test confirms found results are indented under their step in the scan terminal, while steps keep the arrow
    def test_found_lines_are_indented_under_their_step(self):
        self.app._append_scan_log("Reading processor", 0.2)
        self.app._append_scan_log(FOUND_PREFIX + "Processor: Intel i7", 0.2)
        self.assertTrue(self.app.scan_log[-2].endswith("] > Reading processor"))
        self.assertTrue(self.app.scan_log[-1].endswith("]   + Processor: Intel i7"))

    # this test confirms the Scan tab now has a BIOS and board card
    def test_scan_tab_shows_bios_and_board(self):
        self.assertTrue(any("BIOS: LENOVO N24ET50W" in text for text in self.all_texts(self.app.pages["Scan"])))

    # this test confirms the layout buttons switch the picture (numpad only on Full size, Command keys on Mac) and tested keys are kept
    def test_keyboard_layouts_switch_and_keep_pressed_keys(self):
        self.app._select_tab("Keyboard")
        self.app._on_key_press(self.key_event("a"))
        self.app._on_key_release(self.key_event("a"))
        self.assertNotIn("Num5", self.app.key_labels)
        self.app._set_keyboard_layout("Full size")
        self.assertIn("Num5", self.app.key_labels)
        self.assertEqual(self.app.keyboard_ui["status"].options["text"], f"1 of {LAYOUTS['Full size'].total_keys} keys tested")
        self.assertEqual(self.app.key_labels["A"].options["bg"], self.app.colors["pass"])
        self.app._on_key_press(self.key_event("KP_5"))
        self.assertEqual(self.app.key_labels["Num5"].options["bg"], self.app.colors["accent"])
        self.app._set_keyboard_layout("TKL")
        self.assertNotIn("Num5", self.app.key_labels)
        self.assertIn("PrtSc", self.app.key_labels)
        self.app._set_keyboard_layout("Mac laptop")
        self.assertIn("CmdL", self.app.key_labels)
        self.assertNotIn("Win", self.app.key_labels)

    # this test confirms the layout choice survives a tab switch and a theme change, and every layout can be drawn without errors
    def test_every_keyboard_layout_draws_and_the_choice_is_kept(self):
        self.app._select_tab("Keyboard")
        for name in LAYOUTS:
            self.app._set_keyboard_layout(name)
            self.assertEqual(len(self.app.key_labels), len(LAYOUTS[name].keys), name)
        self.app._select_tab("Scan")
        self.app._toggle_theme()
        self.app._select_tab("Keyboard")
        self.assertEqual(self.app.keyboard.layout.name, "Mac laptop")

    # this test confirms the live listing preview shows the BIOS, the motherboard and the latest keyboard result when the Listing tab is opened
    def test_listing_preview_has_bios_board_and_keyboard_result(self):
        self.app.price_var.set("18500")
        self.app._select_tab("Listing")
        text = self.app.listing_text.content
        self.assertIn("- BIOS: LENOVO N24ET50W (2019-05-20)", text)
        self.assertIn("- Motherboard: LENOVO 20L6S2N400", text)
        self.assertNotIn("Keyboard", text)
        self.app._select_tab("Keyboard")
        for keysym in ("a", "b", "c"):
            self.app._on_key_press(self.key_event(keysym))
            self.app._on_key_release(self.key_event(keysym))
        self.app._select_tab("Listing")
        self.assertIn(f"- Keyboard: 3 of {LAYOUTS['Laptop'].total_keys} keys tested", self.app.listing_text.content)

    # this method tells the open Keyboard tab that its space is now this wide and tall, like Tk does when the window is resized or maximized
    def resize_keyboard_stage(self, width, height):
        self.app._on_keyboard_stage_resized(SimpleNamespace(width=width, height=height))

    # this test confirms the keyboard is kept in the middle of the free space
    def test_keyboard_is_centered(self):
        self.app._select_tab("Keyboard")
        content = self.app.keyboard_ui["board"].parent
        self.assertEqual(content.place_options, {"relx": 0.5, "rely": 0.5, "anchor": "center"})

    # this test confirms a full screen makes the keys bigger (up to the limit) and a small window makes them smaller, with the keys and text resized in place
    def test_keyboard_resizes_with_the_window(self):
        self.app._select_tab("Keyboard")
        gui_module = sys.modules["argus.gui"]
        self.resize_keyboard_stage(1920, 940)
        self.assertEqual(self.app.key_unit, MAX_KEY_UNIT)
        key_a = self.app.key_labels["A"]
        self.assertEqual((key_a.place_options["width"], key_a.place_options["height"]), (MAX_KEY_UNIT - gui_module.KEY_GAP, MAX_KEY_UNIT - gui_module.KEY_GAP))
        self.assertEqual(key_a.options["font"][1], key_font_size(MAX_KEY_UNIT))
        self.assertEqual(self.app.keyboard_ui["board"].options["width"], int(LAYOUTS["Laptop"].width_units * MAX_KEY_UNIT) + 2 * KEY_PADDING)
        self.resize_keyboard_stage(800, 500)
        self.assertLess(self.app.key_unit, MAX_KEY_UNIT)
        self.assertEqual(key_a.place_options["width"], self.app.key_unit - gui_module.KEY_GAP)

    # this test confirms resizing keeps the tested and held keys, and that an unchanged size does no work
    def test_keyboard_resize_keeps_state_and_ignores_the_same_size(self):
        self.app._select_tab("Keyboard")
        self.app._on_key_press(self.key_event("a"))
        self.app._on_key_release(self.key_event("a"))
        self.resize_keyboard_stage(1400, 700)
        self.assertEqual(self.app.key_labels["A"].options["bg"], self.app.colors["pass"])
        with patch.object(self.app, "_apply_keyboard_size", wraps=self.app._apply_keyboard_size) as spy:
            self.resize_keyboard_stage(1400, 700)
        self.assertEqual(spy.call_count, 0)

    # this test confirms switching layouts, tabs or theme after a resize keeps using the remembered size
    def test_keyboard_size_is_remembered_across_layout_tab_and_theme_changes(self):
        self.app._select_tab("Keyboard")
        self.resize_keyboard_stage(1920, 940)
        self.app._set_keyboard_layout("Full size")
        self.assertEqual(self.app.key_unit, fit_key_unit(LAYOUTS["Full size"], 1920, 940))
        self.app._select_tab("Scan")
        self.app._toggle_theme()
        self.app._select_tab("Keyboard")
        self.assertEqual(self.app.key_unit, fit_key_unit(LAYOUTS["Full size"], 1920, 940))

    # this method finds the logo picture shown in the header, by looking for the label that holds an image
    def header_logo_file(self):
        def find(widget):
            if "image" in widget.options:
                return widget.options["image"].options["file"]
            for child in widget.children:
                found = find(child)
                if found:
                    return found
            return None

        return find(self.app.window)

    # this test confirms the header shows the navy logo on the light theme and the near-white one on the dark theme, and never any text label
    def test_header_logo_follows_the_theme(self):
        self.assertTrue(self.header_logo_file().endswith("argus-logo-navy.png"))
        self.app._toggle_theme()
        self.assertTrue(self.header_logo_file().endswith("argus-logo-white.png"))
        self.assertNotIn("ARGUS", self.all_texts(self.app.window))

    # this test confirms the header still draws (with just a gap) when the logo picture is missing
    def test_header_without_the_logo_file(self):
        with patch.object(sys.modules["argus.gui"], "logo_path", return_value=None):
            self.app._build_ui()
        self.assertIsNone(self.header_logo_file())
        self.assertIsNone(self.app.logo_image)

    # this method reads the settings file the app saved, as a dictionary
    def saved_settings(self):
        with open(self.settings_file, encoding="utf-8") as handle:
            return json.load(handle)

    # this test confirms the Settings tab has only settings that have no home on another tab, plus the About text with the clean mode hint
    def test_settings_tab_content(self):
        self.app._select_tab("Settings")
        texts = self.all_texts(self.app.pages["Settings"])
        for expected in ("LISTING", "SELLER DETAILS", "KEYBOARD TEST", "PRIVACY", "SCAN", "BACKUP", "ABOUT", "Default notes", "Your name or shop", "Meet-up place",
                         "Contact (phone or Messenger)", "Payment (COD, GCash...)", "Warranty", "Checklist", "Serial number in saved reports", "Scan on open", "Battery report",
                         "Export settings", "Import settings", "Reset all settings"):
            self.assertIn(expected, texts)
        for removed_or_duplicate in ("LOOK", "WINDOW", "Theme", "Keyboard layout", "Language", "Lines in the listing", "Size at startup", "Clean mode"):
            self.assertNotIn(removed_or_duplicate, texts)
        self.assertTrue(any(text.startswith("Argus ") and "." in text for text in texts))
        self.assertTrue(any("never connects to the internet" in text and "start_argus_clean.bat" in text for text in texts))

    # this test confirms the theme, the keyboard layout and the listing language are remembered where they are changed (top bar, Keyboard tab, Listing tab)
    def test_last_used_choices_are_remembered(self):
        self.app._toggle_theme()
        self.assertEqual(self.saved_settings()["theme"], "Dark")
        self.app._set_keyboard_layout("TKL")
        self.assertEqual(self.saved_settings()["keyboard_layout"], "TKL")
        self.app._set_language("Taglish")
        self.assertEqual(self.saved_settings()["listing_language"], "Taglish")
        self.assertTrue(self.app.settings_message.startswith("Saved to"))

    # this test confirms those remembered choices and the other settings are what Argus starts with next time
    def test_settings_are_loaded_at_startup(self):
        self.app._toggle_theme()
        self.app._set_keyboard_layout("Mac laptop")
        self.app._set_language("Taglish")
        self.app._set_setting("hide_serial", True)
        self.app._on_text_setting_changed("listing_notes", "Charger included")
        self.app._save_settings_now()
        again = sys.modules["argus.gui"].ArgusApp(self.tk.Tk(), settings_file=self.settings_file)
        self.assertEqual((again.theme_name, again.keyboard.layout.name, again.language_var.get(), again.notes_var.get()), ("Dark", "Mac laptop", "Taglish", "Charger included"))
        self.assertTrue(again.settings.hide_serial)

    # this test confirms the default notes are used at once but saved only after typing stops, and a new keystroke cancels the earlier wait
    def test_default_notes_are_saved_after_typing_stops(self):
        self.app._on_text_setting_changed("listing_notes", "Charger")
        self.app._on_text_setting_changed("listing_notes", "Charger included")
        self.assertEqual(self.app.notes_var.get(), "Charger included")
        self.assertFalse(os.path.exists(self.settings_file))
        FakeWidget.after_queue[-1]()
        self.assertEqual(self.saved_settings()["listing_notes"], "Charger included")

    # this test confirms saved reports hide the serial by default and include it only when chosen
    def test_saved_reports_hide_serial_by_default(self):
        folder = os.path.dirname(self.settings_file)
        os.makedirs(folder, exist_ok=True)
        report_path = os.path.join(folder, "report.txt")
        self.tk.filedialog.asksaveasfilename = lambda **kwargs: report_path
        self.app._save_report()
        with open(report_path, encoding="utf-8") as handle:
            text = handle.read()
        self.assertNotIn("PF1ABC", text)
        self.assertIn("left out (see Settings)", text)
        self.app._set_setting("hide_serial", False)
        self.app._save_report()
        with open(report_path, encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("PF1ABC", text)

    # this test confirms the automatic battery report runs after a scan with no battery reading, and a computer without a battery gives no error pop-up
    def test_automatic_battery_report(self):
        self.app._set_setting("auto_battery_report", True)
        no_battery_raw = {key: value for key, value in WINDOWS_RAW.items() if not key.startswith("battery")}
        gui_module = sys.modules["argus.gui"]
        with patch.object(gui_module, "scan_this_machine", lambda progress: parse_windows(no_battery_raw)):
            with patch.object(gui_module, "read_battery_report", return_value=Battery(48000, 40800, 250)):
                self.app._start_scan()
                self.drain_background()
        self.assertEqual(self.app.report.battery.health_percent, 85.0)
        self.assertTrue(any("battery report" in note for note in self.app.report.scan_notes))
        shown_before = len(self.shown)
        with patch.object(gui_module, "scan_this_machine", lambda progress: parse_windows(no_battery_raw)):
            with patch.object(gui_module, "read_battery_report", side_effect=ScanError("no battery")):
                self.app._start_scan()
                self.drain_background()
        self.assertEqual(len(self.shown), shown_before)
        self.assertEqual(self.app.status_text, "No battery report is available on this computer.")

    # this test confirms the battery report is not made automatically while that setting is on Manual
    def test_battery_report_stays_manual_by_default(self):
        no_battery_raw = {key: value for key, value in WINDOWS_RAW.items() if not key.startswith("battery")}
        with patch.object(sys.modules["argus.gui"], "scan_this_machine", lambda progress: parse_windows(no_battery_raw)):
            with patch.object(sys.modules["argus.gui"], "read_battery_report", side_effect=AssertionError("must not run")):
                self.app._start_scan()
                self.drain_background()
        self.assertIsNone(self.app.report.battery)

    # this test confirms Reset puts every setting back to its default, applies that now and saves it
    def test_reset_settings(self):
        self.app._toggle_theme()
        self.app._set_setting("hide_serial", True)
        self.app._reset_settings()
        self.assertEqual((self.app.theme_name, self.app.settings.hide_serial), ("Light", True))
        self.assertEqual(self.saved_settings()["theme"], "Light")

    # this test confirms Argus keeps working, and says so, when the settings cannot be saved
    def test_unwritable_settings_do_not_stop_the_app(self):
        folder = os.path.dirname(os.path.dirname(self.settings_file))
        blocker = os.path.join(folder, "blocker")
        with open(blocker, "w", encoding="utf-8") as handle:
            handle.write("a file where a folder is needed")
        self.app.settings_file = os.path.join(blocker, "settings.json")
        self.app._toggle_theme()
        self.assertEqual(self.app.theme_name, "Dark")
        self.assertIn("could not be saved", self.app.settings_message)

    # this test confirms the theme names the settings accept are exactly the themes the window has
    def test_theme_names_match(self):
        from argus.settings import THEME_NAMES
        self.assertEqual(set(sys.modules["argus.gui"].THEMES), set(THEME_NAMES))

    # this method presses every detectable key of the current keyboard layout, one after the other
    def press_every_key(self):
        for key in self.app.keyboard.layout.keys:
            if key.detectable:
                self.app._on_key_press(self.key_event(key.keysyms[0]))
                self.app._on_key_release(self.key_event(key.keysyms[0]))

    # this test confirms nothing is marked by itself while the keyboard setting is on Manual
    def test_keyboard_test_does_not_mark_the_checklist_by_default(self):
        self.app._select_tab("Keyboard")
        self.press_every_key()
        self.assertEqual(self.app.check_vars["keys"].get(), "not_checked")
        self.assertNotIn("marked Pass", self.app.keyboard_ui["missing"].options["text"])

    # this test confirms Automatic marks "Every key types correctly" as Pass once every key is tested, and says so
    def test_keyboard_test_marks_the_checklist_pass_when_automatic(self):
        self.app._set_setting("keyboard_auto_pass", True)
        self.app._select_tab("Keyboard")
        self.press_every_key()
        self.assertEqual(self.app.check_vars["keys"].get(), PASS)
        self.assertIn("The checklist item was marked Pass.", self.app.keyboard_ui["missing"].options["text"])

    # this test confirms Automatic never overrides a rating you already chose, and does not mark anything while some keys are untested
    def test_keyboard_auto_pass_respects_your_rating_and_needs_every_key(self):
        self.app._set_setting("keyboard_auto_pass", True)
        self.app._select_tab("Keyboard")
        for keysym in "abc":
            self.app._on_key_press(self.key_event(keysym))
        self.assertEqual(self.app.check_vars["keys"].get(), "not_checked")
        self.app.check_vars["keys"].set(FAIL)
        self.press_every_key()
        self.assertEqual(self.app.check_vars["keys"].get(), FAIL)

    # this test confirms clean mode ignores an existing settings file, saves nothing, and says so
    def test_clean_mode_reads_and_saves_nothing(self):
        self.app._toggle_theme()
        modified = os.path.getmtime(self.settings_file)
        with open(self.settings_file, encoding="utf-8") as handle:
            before = handle.read()
        clean = sys.modules["argus.gui"].ArgusApp(self.tk.Tk(), settings_file=self.settings_file, clean_mode=True)
        self.assertEqual(clean.theme_name, "Light")
        clean._toggle_theme()
        clean._set_setting("hide_serial", True)
        clean._on_text_setting_changed("listing_notes", "Charger")
        FakeWidget.after_queue[-1]()
        self.assertEqual(clean.settings_message, "Clean mode: nothing is read or saved on this computer.")
        with open(self.settings_file, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), before)
        self.assertEqual(os.path.getmtime(self.settings_file), modified)
        self.assertTrue(any("Clean mode is on" in text for text in self.all_texts(clean.pages["Settings"])))

    # this method makes a report like the one loaded in every test, but for a different machine name
    @staticmethod
    def report_for(model):
        raw = {key: value for key, value in WINDOWS_RAW.items() if not key.startswith("battery")}
        raw["computer"] = dict(raw["computer"], Model=model)
        return parse_windows(raw)

    # this test confirms the seller details typed in Settings go into the live listing (English and Taglish labels), at the end, and are saved after typing stops
    def test_seller_details_go_into_the_listing(self):
        self.app.price_var.set("18500")
        self.app._on_text_setting_changed("seller_name", "Juan Tech Flips")
        self.app._on_text_setting_changed("seller_meetup", "Quezon City")
        self.app._on_text_setting_changed("seller_payment", "COD, GCash")
        self.app._select_tab("Listing")
        text = self.app.listing_text.content
        self.assertTrue(text.endswith("Seller: Juan Tech Flips\nMeet-up: Quezon City\nPayment: COD, GCash"))
        self.assertNotIn("Contact:", text)
        self.app._set_language("Taglish")
        self.assertIn("Nagbebenta: Juan Tech Flips", self.app.listing_text.content)
        self.assertIn("Bayad: COD, GCash", self.app.listing_text.content)
        FakeWidget.after_queue[-1]()
        saved = self.saved_settings()
        self.assertEqual((saved["seller_name"], saved["seller_meetup"], saved["seller_payment"]), ("Juan Tech Flips", "Quezon City", "COD, GCash"))

    # this test confirms a seller detail is cut to its length limit and the live listing updates while typing in the Settings tab
    def test_seller_details_are_limited_and_update_the_listing_live(self):
        self.app.price_var.set("18500")
        self.app._select_tab("Listing")
        self.app._on_text_setting_changed("seller_contact", "c" * 500)
        self.assertEqual(len(self.app.settings.seller_contact), sys.modules["argus.settings"].MAX_SELLER_FIELD_LENGTH)
        self.assertIn("Contact: " + "c" * 10, self.app.listing_text.content)

    # this test confirms a scan starts by itself when Argus opens if Scan on open is On, and does nothing when it is Off
    def test_scan_on_open(self):
        gui_module = sys.modules["argus.gui"]
        self.app.on_window_ready()
        self.assertFalse(self.app.busy)
        self.app._set_setting("auto_scan_on_open", True)
        with patch.object(gui_module, "scan_this_machine", lambda progress: self.report_for("AUTO-SCAN")):
            self.app.on_window_ready()
            self.assertTrue(self.app.busy)
            self.drain_background()
        self.assertEqual(self.app.report.model, "AUTO-SCAN")

    # this test confirms Export writes the current settings to the chosen file, and Import brings them back, applies them now and saves them
    def test_export_and_import_settings(self):
        folder = os.path.dirname(self.settings_file)
        os.makedirs(folder, exist_ok=True)
        export_path = os.path.join(folder, "argus_settings.json")
        self.app._toggle_theme()
        self.app._on_text_setting_changed("seller_name", "Juan Tech Flips")
        self.app._save_settings_now()
        self.tk.filedialog.asksaveasfilename = lambda **kwargs: export_path
        self.app._export_settings()
        self.assertTrue(self.app.settings_message.startswith("Exported to"))
        with open(export_path, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["seller_name"], "Juan Tech Flips")
        self.app._reset_settings()
        self.assertEqual((self.app.theme_name, self.app.settings.seller_name), ("Light", ""))
        self.tk.filedialog.askopenfilename = lambda **kwargs: export_path
        self.app._import_settings()
        self.assertEqual((self.app.theme_name, self.app.settings.seller_name), ("Dark", "Juan Tech Flips"))
        self.assertEqual(self.saved_settings()["seller_name"], "Juan Tech Flips")
        self.assertTrue(self.app.settings_message.startswith("Imported from"))

    # this test confirms Import replaces wrong values with defaults, an unreadable file changes nothing and shows an error, and cancelling the dialog does nothing
    def test_import_is_safe(self):
        folder = os.path.dirname(self.settings_file)
        os.makedirs(folder, exist_ok=True)
        wrong_path, broken_path = os.path.join(folder, "wrong.json"), os.path.join(folder, "broken.json")
        with open(wrong_path, "w", encoding="utf-8") as handle:
            json.dump({"theme": "Purple", "seller_name": 42, "seller_meetup": "Manila"}, handle)
        with open(broken_path, "w", encoding="utf-8") as handle:
            handle.write("{ not json")
        self.tk.filedialog.askopenfilename = lambda **kwargs: wrong_path
        self.app._import_settings()
        self.assertEqual((self.app.theme_name, self.app.settings.seller_name, self.app.settings.seller_meetup), ("Light", "", "Manila"))
        self.app._on_text_setting_changed("seller_name", "Keep me")
        shown_before = len(self.shown)
        self.tk.filedialog.askopenfilename = lambda **kwargs: broken_path
        self.app._import_settings()
        self.assertEqual(self.app.settings.seller_name, "Keep me")
        self.assertEqual(len(self.shown), shown_before + 1)
        self.tk.filedialog.askopenfilename = lambda **kwargs: ""
        self.app._import_settings()
        self.assertEqual((self.app.settings.seller_name, len(self.shown)), ("Keep me", shown_before + 1))

    # this method tells the open Settings tab that its space is now this wide, like Tk does when the window is resized
    def resize_settings(self, window_width):
        self.app._on_settings_resized(self.app.settings_canvas, 1, SimpleNamespace(width=window_width, height=800))

    # this test checks that thumb dragging previews a valid position and moves the page once on release
    def test_settings_scrollbar_waits_for_release(self):
        self.app._select_tab("Settings")
        canvas = self.app.settings_canvas
        with patch.object(self.tk.Scrollbar, "bind", create=True) as binding:
            scrollbar = self.app._settings_scrollbar(self.app.pages["Settings"], canvas)
        release = binding.call_args.args[1]
        with patch.object(canvas, "yview", return_value=(0.0, 0.25)) as view, \
             patch.object(canvas, "yview_moveto") as move, \
             patch.object(scrollbar, "set") as thumb:
            command = scrollbar.options["command"]
            command("moveto", "0.6")
            command("moveto", "0.9")
            move.assert_not_called()
            self.assertTrue(all(not invocation.args for invocation in view.call_args_list))
            thumb.assert_called_with(0.75, 1.0)
            release(SimpleNamespace())
            move.assert_called_once_with(0.75)
            release(SimpleNamespace())
            move.assert_called_once_with(0.75)

    # this test checks that arrow and track scrolling stay immediate and discard an unfinished thumb preview
    def test_settings_scrollbar_keeps_step_scrolling_immediate(self):
        self.app._select_tab("Settings")
        canvas = self.app.settings_canvas
        with patch.object(self.tk.Scrollbar, "bind", create=True) as binding:
            scrollbar = self.app._settings_scrollbar(self.app.pages["Settings"], canvas)
        release = binding.call_args.args[1]
        with patch.object(canvas, "yview", return_value=(0.0, 0.25)) as view, \
             patch.object(canvas, "yview_moveto") as move:
            command = scrollbar.options["command"]
            for units in ("units", "pages"):
                command("moveto", "0.5")
                command("scroll", "1", units)
                view.assert_called_with("scroll", "1", units)
                release(SimpleNamespace())
            move.assert_not_called()

    # this test checks that Settings preserves padding and cannot scroll into blank space when its content fits
    def test_settings_scroll_limits_cover_content_and_visible_area(self):
        self.app._select_tab("Settings")
        canvas = self.app.settings_canvas
        cases = (
            ((24, 24, 999, 754), 1023, 674, (0, 0, 1023, 778)),
            ((24, 24, 999, 754), 1023, 954, (0, 0, 1023, 954)),
            ((24, 24, 1859, 709), 1883, 954, (0, 0, 1883, 954)),
        )
        for bounds, width, height, expected in cases:
            with self.subTest(width=width, height=height):
                with patch.object(canvas, "bbox", return_value=bounds), \
                     patch.object(canvas, "winfo_width", return_value=width), \
                     patch.object(canvas, "winfo_height", return_value=height):
                    self.app._on_settings_resized(
                        canvas, 1, SimpleNamespace(width=width, height=height)
                    )
                self.assertEqual(canvas.options["scrollregion"], expected)

    # this test checks that repeated scroll events do not reset unchanged limits and trigger canvas redraws
    def test_settings_scroll_keeps_unchanged_limits(self):
        self.app._select_tab("Settings")
        canvas = self.app.settings_canvas
        with patch.object(canvas, "bbox", return_value=(24, 24, 999, 754)), \
             patch.object(canvas, "winfo_width", return_value=1023), \
             patch.object(canvas, "winfo_height", return_value=674), \
             patch.object(canvas, "cget", return_value="0 0 1023 778"), \
             patch.object(canvas, "configure", wraps=canvas.configure) as configure:
            self.app._update_settings_scrollregion(canvas)
            self.app._update_settings_scrollregion(canvas)
        configure.assert_not_called()

    # this test confirms the Settings cards go into three, two or one column depending on the width, each card in the column its plan says, and the hints re-wrap to fit
    def test_settings_tab_is_responsive(self):
        self.app._select_tab("Settings")
        padding = sys.modules["argus.gui"].PAGE_PADDING
        for window_width, columns in ((1100, 3), (800, 2), (400, 1)):
            self.resize_settings(window_width)
            self.assertEqual(self.app.settings_column_count, columns)
            expected = {key: index for index, keys in enumerate(CARD_PLANS[columns]) for key in keys}
            self.assertEqual(self.app.settings_card_columns, expected)
            usable = window_width - 2 * padding
            self.assertTrue(self.app.settings_wrap_labels)
            self.assertTrue(all(label.options["wraplength"] == wrap_width(usable, columns) for label in self.app.settings_wrap_labels))

    # this test confirms resizing never redraws the page, so text typed in a box is kept, and an unchanged width does no work
    def test_settings_resize_keeps_typed_text_and_ignores_the_same_width(self):
        self.app._select_tab("Settings")
        self.app.settings_text_vars["seller_name"].set("Juan Tech Flips")  # typing in the box
        with patch.object(self.app, "_render_settings", wraps=self.app._render_settings) as redraw:
            self.resize_settings(900)
            self.resize_settings(500)
            with patch.object(self.app, "_arrange_settings", wraps=self.app._arrange_settings) as arrange:
                self.resize_settings(500)
        self.assertEqual((redraw.call_count, arrange.call_count), (0, 0))
        self.assertEqual(self.app.settings_text_vars["seller_name"].get(), "Juan Tech Flips")
        self.assertEqual(self.app.settings.seller_name, "Juan Tech Flips")

    # this test confirms the width is remembered when the window is redrawn (a theme switch, another setting), so the tab does not jump back to three columns
    def test_settings_width_is_remembered_across_redraws(self):
        self.app._select_tab("Settings")
        self.resize_settings(400)
        self.app._toggle_theme()
        self.assertEqual(self.app.settings_column_count, 1)
        self.app._set_setting("hide_serial", True)
        self.assertEqual(self.app.settings_column_count, 1)

    # this test confirms the Buy me a coffee button is in the top bar and in the About card, and opens the support page in the browser only when clicked
    def test_coffee_button_opens_the_support_page(self):
        gui_module = sys.modules["argus.gui"]
        buttons = find_buttons(self.app.window, "Buy me a coffee")
        self.assertGreaterEqual(len(buttons), 2)
        with patch.object(gui_module.webbrowser, "open", return_value=True) as opened:
            for button in buttons:
                button.options["command"]()
        self.assertEqual([call.args for call in opened.call_args_list], [("https://buymeacoffee.com/soranagi",)] * len(buttons))

    # this test confirms nothing opens the browser by itself while the window is built or used, and the address is shown when the browser cannot be opened
    def test_browser_is_never_opened_by_itself_and_failures_show_the_address(self):
        gui_module = sys.modules["argus.gui"]
        with patch.object(gui_module.webbrowser, "open", return_value=True) as opened:
            self.app._select_tab("Settings")
            self.app._toggle_theme()
            self.app._set_setting("hide_serial", True)
        self.assertEqual(opened.call_count, 0)
        for failure in ({"return_value": False}, {"side_effect": gui_module.webbrowser.Error("no browser")}):
            with patch.object(gui_module.webbrowser, "open", **failure):
                self.app._open_support_page()
            self.assertIn("https://buymeacoffee.com/soranagi", self.shown[-1][1])

    # this test confirms the About card has the support message and still says Argus does not go online by itself
    def test_support_message_in_about(self):
        texts = self.all_texts(self.app.pages["Settings"])
        self.assertIn("Support Argus", texts)
        self.assertIn(sys.modules["argus.gui"].SUPPORT_MESSAGE, texts)
        self.assertTrue(any("never connects to the internet by itself" in text and "only opens your web browser when you click it" in text for text in texts))


if __name__ == "__main__":
    unittest.main()
