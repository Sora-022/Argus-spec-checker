import unittest

from argus.settings_layout import CARD_KEYS, CARD_PLANS, COLUMN_GAP, DEFAULT_COLUMNS, MIN_COLUMN_WIDTH, MIN_WRAP, column_count, wrap_width


# this class tests the rules that arrange the Settings tab for the space it has
class SettingsLayoutTest(unittest.TestCase):
    # this test confirms narrow windows get one column, medium two and wide three, with the exact switch points, and an unknown width gives the default
    def test_column_count(self):
        self.assertEqual([column_count(width) for width in (100, 311, 611, 612, 923, 924, 5000)], [1, 1, 1, 2, 2, 3, 3])
        self.assertEqual((column_count(0), column_count(-5)), (DEFAULT_COLUMNS, DEFAULT_COLUMNS))
        self.assertEqual(column_count(3 * MIN_COLUMN_WIDTH + 2 * COLUMN_GAP), 3)

    # this test confirms every plan puts each card in exactly one column, and has as many columns as it says
    def test_every_plan_places_every_card_once(self):
        for columns, plan in CARD_PLANS.items():
            self.assertEqual(len(plan), columns)
            placed = [key for column in plan for key in column]
            self.assertEqual(sorted(placed), sorted(CARD_KEYS))

    # this test confirms hint texts wrap inside their column, never narrower than the minimum, and wider when the window is wider
    def test_wrap_width(self):
        self.assertEqual(wrap_width(924, 3), 260)
        self.assertGreater(wrap_width(1400, 3), wrap_width(924, 3))
        self.assertEqual(wrap_width(50, 3), MIN_WRAP)
        self.assertEqual(wrap_width(-10, 1), MIN_WRAP)


if __name__ == "__main__":
    unittest.main()
