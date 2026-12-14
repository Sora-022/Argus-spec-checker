import unittest

from argus.checklist import FAIL, FAIR, ITEMS, PASS, summarize
from argus.keyboard_test import KeyboardResult
from argus.listing import ENGLISH, TAGLISH, SellerDetails, build_listing, format_price_php, parse_price
from argus.models import Battery, Disk, RamModule, SpecReport


# this function builds a small report for listing tests
def sample_report() -> SpecReport:
    return SpecReport(platform="windows", os_name="Windows 11 Pro", manufacturer="LENOVO", model="ThinkPad T14", serial="SECRET123",
                      cpu_name="Ryzen 5 PRO 4650U", ram_modules=[RamModule(16.0)], disks=[Disk("NVMe", 512.1, "SSD")],
                      gpus=["AMD Radeon Graphics"], battery=Battery(50000, 43500))


# this class tests the checklist tally, price parsing, and listing text
class ChecklistListingTest(unittest.TestCase):
    # this test confirms pass, fail, red-flag and unchecked counts add up
    def test_summarize_counts(self):
        results = {ITEMS[0].key: PASS, "liquid": FAIL, "keys": FAIL}
        summary = summarize(results)
        self.assertEqual(summary.passed_count, 1)
        self.assertEqual([item.key for item in summary.failed], ["liquid", "keys"])
        self.assertEqual([item.key for item in summary.red_flags], ["liquid"])
        self.assertEqual(summary.unchecked_count, len(ITEMS) - 3)

    # this test confirms prices with commas and the peso sign are understood
    def test_parse_price(self):
        self.assertEqual(parse_price("\u20b118,500"), 18500)
        self.assertEqual(parse_price(" 18500 "), 18500)
        with self.assertRaises(ValueError):
            parse_price("free")
        with self.assertRaises(ValueError):
            parse_price("-5")

    # this test confirms the English listing has the specs, issue wording and peso price, and hides the serial
    def test_english_listing(self):
        text = build_listing(sample_report(), summarize({"keys": FAIL}), 18500, ENGLISH, "Charger included")
        self.assertIn("FOR SALE: LENOVO ThinkPad T14", text)
        self.assertIn("Battery health: 87%", text)
        self.assertIn("Some keys do not work", text)
        self.assertIn(f"Price: {format_price_php(18500)}", text)
        self.assertIn("Notes: Charger included", text)
        self.assertNotIn("SECRET123", text)

    # this test confirms the Taglish listing uses Taglish labels and the all-passed message
    def test_taglish_listing(self):
        everything_passed = {item.key: PASS for item in ITEMS}
        text = build_listing(sample_report(), summarize(everything_passed), 18500, TAGLISH)
        self.assertIn("Presyo: \u20b118,500", text)
        self.assertIn("Tested na at gumagana lahat ng na-check.", text)
        self.assertNotIn("hindi pa na-test", text)

    # this test confirms Fair items are counted separately and listed under "Minor flaws" (Fail stays under "Known issues")
    def test_fair_items_become_minor_flaws(self):
        summary = summarize({"pixels": FAIR, "ports": FAIL})
        self.assertEqual([item.key for item in summary.fair], ["pixels"])
        text = build_listing(sample_report(), summary, 18500, ENGLISH)
        self.assertIn("Minor flaws:", text)
        self.assertIn("A few small marks or pixel spots on the screen", text)
        self.assertIn("A port does not work", text)
        self.assertNotIn("Tested and working", text)

    # this test confirms Fair is never offered on red-flag items, which are pass-or-fail only
    def test_red_flag_items_have_no_fair_choice(self):
        self.assertTrue(all(not item.fair_issue for item in ITEMS if item.red_flag_if_failed))

    # this test confirms the BIOS and motherboard lines appear in both languages when the scan has them
    def test_listing_has_bios_and_motherboard(self):
        report = sample_report()
        report.bios_vendor, report.bios_version, report.bios_date = "LENOVO", "N24ET50W", "2019-05-20"
        report.board_manufacturer, report.board_model = "LENOVO", "20L6S2N400"
        for language in (ENGLISH, TAGLISH):
            text = build_listing(report, summarize({}), 18500, language)
            self.assertIn("- BIOS: LENOVO N24ET50W (2019-05-20)", text)
            self.assertIn("- Motherboard: LENOVO 20L6S2N400", text)

    # this test confirms the BIOS and motherboard lines are left out when the scan could not read them
    def test_listing_skips_missing_bios_and_motherboard(self):
        text = build_listing(sample_report(), summarize({}), 18500, ENGLISH)
        self.assertNotIn("BIOS", text)
        self.assertNotIn("Motherboard", text)

    # this test confirms the keyboard line says all keys work when every key was tested, and gives the count when only some were
    def test_listing_keyboard_result(self):
        everything = build_listing(sample_report(), summarize({}), 18500, ENGLISH, keyboard=KeyboardResult(77, 77))
        self.assertIn("- Keyboard: all 77 keys tested, every key works", everything)
        some = build_listing(sample_report(), summarize({}), 18500, ENGLISH, keyboard=KeyboardResult(70, 77))
        self.assertIn("- Keyboard: 70 of 77 keys tested", some)
        self.assertNotIn("every key works", some)

    # this test confirms the Taglish keyboard wording, and that an untested keyboard is not mentioned at all
    def test_listing_keyboard_taglish_and_untested(self):
        taglish = build_listing(sample_report(), summarize({}), 18500, TAGLISH, keyboard=KeyboardResult(77, 77))
        self.assertIn("- Keyboard: lahat ng 77 keys na-test at gumagana", taglish)
        partial = build_listing(sample_report(), summarize({}), 18500, TAGLISH, keyboard=KeyboardResult(5, 77))
        self.assertIn("- Keyboard: 5 sa 77 keys ang na-test", partial)
        untested = build_listing(sample_report(), summarize({}), 18500, ENGLISH, keyboard=KeyboardResult(0, 77))
        self.assertNotIn("Keyboard", untested)
        self.assertNotIn("Keyboard", build_listing(sample_report(), summarize({}), 18500, ENGLISH))

    # this test confirms the seller details are added at the very end in English, only the filled-in fields appear, and nothing is added when all are empty
    def test_seller_details_at_the_end(self):
        seller = SellerDetails(name="Juan Tech Flips", meetup="Quezon City", payment="COD, GCash", warranty="7 days testing")
        text = build_listing(sample_report(), summarize({}), 18500, ENGLISH, "Charger included", seller=seller)
        self.assertTrue(text.endswith("Seller: Juan Tech Flips\nMeet-up: Quezon City\nPayment: COD, GCash\nWarranty: 7 days testing"))
        self.assertNotIn("Contact:", text)
        self.assertLess(text.index("Notes: Charger included"), text.index("Seller:"))
        self.assertNotIn("Seller", build_listing(sample_report(), summarize({}), 18500, ENGLISH, seller=SellerDetails()))
        self.assertNotIn("Seller", build_listing(sample_report(), summarize({}), 18500, ENGLISH))

    # this test confirms the seller labels are in Taglish when the listing is in Taglish, and blank or spaces-only fields are skipped
    def test_seller_details_in_taglish(self):
        seller = SellerDetails(name="Juan Tech Flips", contact="   ", payment="COD, GCash")
        text = build_listing(sample_report(), summarize({}), 18500, TAGLISH, seller=seller)
        self.assertIn("Nagbebenta: Juan Tech Flips", text)
        self.assertIn("Bayad: COD, GCash", text)
        self.assertNotIn("Contact", text)

    # this test confirms the BIOS, motherboard and keyboard lines are always in the listing when the scan and test have them
    def test_bios_board_and_keyboard_lines_are_always_included(self):
        report = sample_report()
        report.bios_vendor, report.bios_version = "LENOVO", "N24ET50W"
        report.board_manufacturer, report.board_model = "LENOVO", "20L6"
        text = build_listing(report, summarize({}), 18500, ENGLISH, keyboard=KeyboardResult(77, 77))
        self.assertTrue(all(word in text for word in ("- BIOS:", "- Motherboard:", "- Keyboard:")))

if __name__ == "__main__":
    unittest.main()
