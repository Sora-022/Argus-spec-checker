import unittest

from argus.models import Battery, Disk, RamModule, SpecReport
from argus.report import BATTERY_CARD_TITLE, build_spec_cards, format_report


# this function builds a small report for card tests
def sample_report(battery) -> SpecReport:
    return SpecReport(platform="windows", os_name="Windows 10 Pro", os_build="19045", cpu_name="Intel i7-8550U", cpu_cores=4, cpu_threads=8,
                      ram_os_total_gb=7.8, ram_modules=[RamModule(8.0)], disks=[Disk("NVMe", 512.1, "SSD", "Healthy")], gpus=["Intel UHD 620"],
                      battery=battery, activation="Licensed (activated)", serial="PF1ABC", bios_vendor="LENOVO", bios_version="N24ET50W", bios_date="2019-05-20",
                      board_manufacturer="LENOVO", board_model="20L6")


# this class tests the text shown on the Scan tab cards
class SpecCardsTest(unittest.TestCase):
    # this test confirms there are seven cards, that the BIOS and board card shows BIOS, motherboard and serial, and that the battery card shows health and cycles
    def test_cards_with_battery(self):
        cards = dict(build_spec_cards(sample_report(Battery(48000, 40800, 250))))
        self.assertEqual(len(cards), 7)
        self.assertEqual(cards["BIOS AND BOARD"], "BIOS: LENOVO N24ET50W (2019-05-20)\nBoard: LENOVO 20L6\nSerial: PF1ABC")
        self.assertEqual(cards[BATTERY_CARD_TITLE], "85% health\n250 cycles")
        self.assertIn("4 cores / 8 threads", cards["PROCESSOR"])
        self.assertEqual(cards["MEMORY"], "8 GB installed\nOS sees 7.8 GB")

    # this test confirms a missing battery reading shows "Not available" so the battery report button makes sense
    def test_battery_card_not_available(self):
        cards = dict(build_spec_cards(sample_report(None)))
        self.assertEqual(cards[BATTERY_CARD_TITLE], "Not available")

    # this test confirms the serial number is in the saved report normally and left out when the setting says so
    def test_report_can_leave_the_serial_out(self):
        report = sample_report(Battery(48000, 40800, 250))
        self.assertIn("Serial:    PF1ABC", format_report(report, []))
        hidden = format_report(report, [], hide_serial=True)
        self.assertIn("Serial:    left out (see Settings)", hidden)
        self.assertNotIn("PF1ABC", hidden)


    # this test confirms the Processor card says where the name came from, so a buyer can see whether it was verified
    def test_processor_card_shows_its_source(self):
        report = sample_report(None)
        self.assertNotIn("not verified", dict(build_spec_cards(report))["PROCESSOR"])
        for source, expected in (("bios", "Verified from the BIOS"), ("windows", "From Windows only, not verified"), ("cpu", "Read from the CPU itself")):
            report.cpu_source = source
            self.assertTrue(dict(build_spec_cards(report))["PROCESSOR"].endswith(expected), source)
            self.assertIn(expected, format_report(report, []))


if __name__ == "__main__":
    unittest.main()
