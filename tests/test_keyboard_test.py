import unittest

from argus.keyboard_test import (FULL, KEY_PADDING, KEY_UNIT, LAPTOP, LAYOUTS, MAC, MAX_KEY_UNIT, MIN_FONT_SIZE, MIN_KEY_UNIT, SEVENTY_FIVE, TEXT_BLOCK_HEIGHT, TKL, KeyboardTester,
                           fit_key_unit, key_font_size)


# this class tests the keyboard layouts and the press/release bookkeeping
class KeyboardTestLogicTest(unittest.TestCase):
    # this test confirms each layout has the standard number of detectable keys (Fn and Power cannot be detected by software)
    def test_key_counts(self):
        self.assertEqual(
            {name: layout.total_keys for name, layout in LAYOUTS.items()},
            {"Laptop": 77, "75%": 83, "TKL": 87, "Full size": 104, "Mac laptop": 76},
        )

    # this test confirms key ids and key names are unique inside each layout, so one key never lights two places
    def test_ids_and_keysyms_are_unique_in_every_layout(self):
        for layout in LAYOUTS.values():
            self.assertEqual(len(layout.keys_by_id), len(layout.keys), layout.name)
            self.assertEqual(len(layout.key_by_keysym), sum(len(key.keysyms) for key in layout.keys), layout.name)

    # this test confirms every layout has all letters, all digits and the Space key
    def test_every_layout_has_the_basics(self):
        for layout in LAYOUTS.values():
            for key_id in list("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") + ["Space", "Enter", "Backspace", "Esc", "F1", "F12"]:
                self.assertIn(key_id, layout.keys_by_id, f"{layout.name} is missing {key_id}")

    # this test confirms only the Full size layout has a number pad, and TKL has the navigation keys but no pad
    def test_numpad_only_on_full_size(self):
        pad_ids = {"NumLock", "NumDiv", "NumMul", "NumSub", "NumAdd", "NumEnter", "NumDot"} | {f"Num{digit}" for digit in range(10)}
        self.assertEqual(pad_ids - set(FULL.keys_by_id), set())
        for layout in (LAPTOP, SEVENTY_FIVE, TKL, MAC):
            self.assertEqual(pad_ids & set(layout.keys_by_id), set(), layout.name)
        self.assertIn("PrtSc", TKL.keys_by_id)
        self.assertIn("Home", TKL.keys_by_id)

    # this test confirms the Mac layout has Command and Option keys instead of Windows and Alt, and an undetectable Fn
    def test_mac_layout_keys(self):
        self.assertTrue({"CmdL", "CmdR", "OptL", "OptR"} <= set(MAC.keys_by_id))
        self.assertTrue({"Win", "AltL"}.isdisjoint(MAC.keys_by_id))
        self.assertFalse(MAC.keys_by_id["Fn"].detectable)

    # this test confirms the number pad Enter and + keys are two rows tall, and positions never overlap within a row
    def test_tall_keys_and_positions(self):
        self.assertEqual((FULL.keys_by_id["NumAdd"].height, FULL.keys_by_id["NumEnter"].height), (2.0, 2.0))
        for layout in LAYOUTS.values():
            edges = {}
            for key, row, left in layout.positions():
                self.assertGreaterEqual(left, edges.get(row, 0.0) - 1e-9, f"{layout.name} row {row} {key.key_id}")
                edges[row] = left + key.width
            self.assertLessEqual(max(edges.values()), layout.width_units + 1e-9)

    # this test confirms letters in both cases, shifted symbols, numpad keys and special keys map to the right physical key
    def test_keysym_mapping(self):
        expected = {"a": "A", "A": "A", "1": "1", "exclam": "1", "at": "2", "underscore": "-", "Return": "Enter", "Shift_R": "ShiftR", "space": "Space", "F12": "F12",
                    "ISO_Left_Tab": "Tab", "Win_L": "Win", "Super_L": "Win", "Left": "Left", "KP_5": "Num5", "KP_Home": "Num7", "KP_Enter": "NumEnter", "Prior": "PgUp"}
        for keysym, key_id in expected.items():
            self.assertEqual(FULL.key_by_keysym[keysym].key_id, key_id, keysym)

    # this test confirms a key is held while down, and stays tested after it comes up
    def test_press_and_release(self):
        tester = KeyboardTester()
        self.assertEqual(tester.press("a"), "A")
        self.assertEqual((tester.held_ids, tester.pressed_ids), ({"A"}, {"A"}))
        self.assertEqual(tester.release("a"), "A")
        self.assertEqual((tester.held_ids, tester.pressed_ids), (set(), {"A"}))

    # this test confirms releasing Shift first still lets the symbol key come up (the release name can differ from the press name)
    def test_release_with_a_different_shifted_name(self):
        tester = KeyboardTester()
        tester.press("exclam")
        tester.release("1")
        self.assertEqual(tester.held_ids, set())

    # this test confirms keys that are not on the layout return None and are listed once, and are known again on a layout that has them
    def test_unknown_keys_depend_on_the_layout(self):
        tester = KeyboardTester()
        self.assertIsNone(tester.press("KP_5"))
        self.assertIsNone(tester.press("KP_5"))
        self.assertEqual(tester.unknown_keysyms, ["KP_5"])
        self.assertIsNone(tester.release("KP_5"))
        tester.set_layout(FULL)
        self.assertEqual((tester.unknown_keysyms, tester.pressed_ids), ([], {"Num5"}))

    # this test confirms the Windows key counts as a Command key when the layout is switched to Mac
    def test_windows_key_counts_as_command_on_mac(self):
        tester = KeyboardTester()
        tester.press("Win_L")
        self.assertEqual(tester.pressed_ids, {"Win"})
        tester.set_layout(MAC)
        self.assertEqual(tester.pressed_ids, {"CmdL"})

    # this test confirms the Fn key is not counted and not listed as untested, because software cannot see it
    def test_fn_key_is_not_counted(self):
        self.assertFalse(LAPTOP.keys_by_id["Fn"].detectable)
        self.assertNotIn("Fn", KeyboardTester().untested_names())

    # this test confirms the untested list uses clear names, shrinks as keys are pressed, and Reset restores it
    def test_untested_names_and_reset(self):
        tester = KeyboardTester()
        names = tester.untested_names()
        self.assertEqual(len(names), LAPTOP.total_keys)
        self.assertIn("Left Shift", names)
        self.assertIn("Right Shift", names)
        tester.press("Shift_L")
        self.assertNotIn("Left Shift", tester.untested_names())
        tester.reset()
        self.assertEqual(len(tester.untested_names()), LAPTOP.total_keys)
        self.assertEqual((tester.pressed_ids, tester.unknown_keysyms), (set(), []))

    # this test confirms pressing every detectable key of each layout empties the untested list
    def test_pressing_every_key_completes_each_layout(self):
        for layout in LAYOUTS.values():
            tester = KeyboardTester(layout)
            for key in layout.keys:
                for keysym in key.keysyms[:1]:
                    tester.press(keysym)
            self.assertEqual(tester.untested_names(), [], layout.name)

    # this test confirms the result for the listing counts pressed keys against the keys of the chosen layout
    def test_result_for_the_listing(self):
        tester = KeyboardTester()
        self.assertEqual((tester.result().tested, tester.result().total), (0, LAPTOP.total_keys))
        tester.press("a")
        tester.press("A")
        tester.press("space")
        self.assertEqual(tester.result().tested, 2)
        tester.set_layout(FULL)
        self.assertEqual((tester.result().tested, tester.result().total), (2, FULL.total_keys))

    # this test confirms the keys grow on a large screen up to the limit, and the default size is used while the window size is unknown
    def test_keys_grow_with_the_window_up_to_a_limit(self):
        self.assertEqual(fit_key_unit(LAPTOP, 1, 1), KEY_UNIT)
        self.assertEqual(fit_key_unit(LAPTOP, 1920, 940), MAX_KEY_UNIT)
        self.assertGreater(fit_key_unit(LAPTOP, 1366, 588), fit_key_unit(LAPTOP, 1040, 580))

    # this test confirms a wider layout gets smaller keys in the same window, and tiny windows never go below the minimum
    def test_wide_layouts_get_smaller_keys_and_there_is_a_minimum(self):
        self.assertLess(fit_key_unit(FULL, 1040, 580), fit_key_unit(LAPTOP, 1040, 580))
        self.assertEqual(fit_key_unit(FULL, 300, 200), MIN_KEY_UNIT)

    # this test confirms that whenever the keys are above the minimum size, the whole keyboard plus its text lines really fits the window
    def test_the_keyboard_always_fits_when_it_can(self):
        for layout in LAYOUTS.values():
            for width, height in ((800, 560), (1040, 580), (1366, 588), (1920, 940), (2560, 1300)):
                unit = fit_key_unit(layout, width, height)
                if unit > MIN_KEY_UNIT:
                    self.assertLessEqual(layout.width_units * unit + 2 * KEY_PADDING, width, f"{layout.name} {width}x{height} too wide")
                    self.assertLessEqual(layout.row_count * unit + 2 * KEY_PADDING + TEXT_BLOCK_HEIGHT, height, f"{layout.name} {width}x{height} too tall")

    # this test confirms the key text size follows the key size and never gets unreadably small
    def test_key_font_size(self):
        self.assertEqual(key_font_size(KEY_UNIT), 9)
        self.assertGreater(key_font_size(MAX_KEY_UNIT), key_font_size(KEY_UNIT))
        self.assertEqual(key_font_size(MIN_KEY_UNIT), max(MIN_FONT_SIZE, key_font_size(MIN_KEY_UNIT)))


if __name__ == "__main__":
    unittest.main()
