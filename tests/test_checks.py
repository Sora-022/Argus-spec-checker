import unittest

from argus.checks import run_all_checks
from argus.models import Battery, Disk, IdentityMismatch, RamModule, SpecReport


# this function builds a healthy Windows report that tests can then break in one specific way
def healthy_report() -> SpecReport:
    return SpecReport(
        platform="windows", os_name="Microsoft Windows 11 Pro", os_build="22631", manufacturer="LENOVO", model="T14", serial="PF123456",
        cpu_name="Intel(R) Core(TM) i7-8550U CPU @ 1.80GHz", cpu_cores=4, cpu_threads=8, cpu_base_mhz=1992,
        ram_os_total_gb=7.8, ram_modules=[RamModule(8.0, 2400)], disks=[Disk("NVMe 512", 512.1, "SSD", "Healthy", 10, 1200)],
        battery=Battery(50000, 43000, 210), activation="Licensed (activated)",
    )


# this function returns the titles of all red findings for a report
def red_titles(report: SpecReport) -> list:
    return [finding.title for finding in run_all_checks(report) if finding.severity == "red"]


# this class tests that clean machines pass and each kind of tampering is caught
class ChecksTest(unittest.TestCase):
    # this test confirms a healthy machine produces no red flags
    def test_healthy_machine_has_no_red_flags(self):
        self.assertEqual(red_titles(healthy_report()), [])

    # this test confirms an i9 name on a 4-core chip is flagged
    def test_i9_with_four_cores_is_red(self):
        report = healthy_report()
        report.cpu_name = "Intel(R) Core(TM) i9-9980HK CPU @ 2.40GHz"
        report.cpu_base_mhz = 2400
        self.assertIn("CPU name does not match its core count", red_titles(report))

    # this test confirms a clock in the name that disagrees with the hardware gives a warning
    def test_clock_mismatch_is_warning(self):
        report = healthy_report()
        report.cpu_base_mhz = 3400
        titles = [f.title for f in run_all_checks(report) if f.severity == "warn"]
        self.assertIn("CPU clock in the name differs from the reported clock", titles)

    # this test confirms the OS seeing more RAM than the sticks add up to is red
    def test_os_ram_above_installed_is_red(self):
        report = healthy_report()
        report.ram_os_total_gb = 15.8
        self.assertIn("OS reports more RAM than is installed", red_titles(report))

    # this test confirms a factory placeholder serial is red
    def test_placeholder_serial_is_red(self):
        report = healthy_report()
        report.serial = "To Be Filled By O.E.M."
        self.assertIn("Serial number is blank or a placeholder", red_titles(report))

    # this test confirms an edited Windows name that disagrees with the build is red
    def test_windows_11_name_on_old_build_is_red(self):
        report = healthy_report()
        report.os_build = "19045"
        self.assertIn("Windows version name does not match its build", red_titles(report))

    # this test confirms low battery health is red, borderline is a warning, and an impossible value is a warning
    def test_battery_levels(self):
        report = healthy_report()
        report.battery = Battery(50000, 25000, 900)
        self.assertIn("Battery is badly worn", red_titles(report))
        report.battery = Battery(50000, 37500, 100)
        self.assertIn("Battery is worn", [f.title for f in run_all_checks(report)])
        report.battery = Battery(50000, 90000, 100)
        self.assertIn("Battery capacity reading looks implausible", [f.title for f in run_all_checks(report)])

    # this test confirms a failing drive health status is red
    def test_bad_drive_health_is_red(self):
        report = healthy_report()
        report.disks[0].health = "Unhealthy"
        self.assertTrue(any(title.startswith("Drive health is not healthy") for title in red_titles(report)))

    # this test confirms red findings are listed before warnings
    def test_red_comes_first(self):
        report = healthy_report()
        report.serial, report.activation = "", "Unlicensed"
        severities = [finding.severity for finding in run_all_checks(report)]
        self.assertEqual(severities, sorted(severities, key={"red": 0, "warn": 1, "info": 2}.get))


    # this test confirms a name Windows reports differently from the BIOS is a red flag that names both values
    def test_name_mismatch_is_red(self):
        report = healthy_report()
        report.identity_mismatches = [IdentityMismatch("Processor name", "Intel(R) Core(TM) i5-8250U", "Intel(R) Core(TM) i9-9980HK")]
        findings = [finding for finding in run_all_checks(report) if finding.severity == "red"]
        self.assertEqual([finding.title for finding in findings], ["Processor name does not match the BIOS"])
        self.assertIn("i5-8250U", findings[0].detail)
        self.assertIn("i9-9980HK", findings[0].detail)

    # this test confirms an unverified processor name on Windows is a warning, a BIOS-verified name is not, and other systems are not warned
    def test_unverified_processor_name_is_a_warning_on_windows_only(self):
        titles = lambda report: [finding.title for finding in run_all_checks(report) if finding.severity == "warn"]
        report = healthy_report()
        report.cpu_source = "windows"
        self.assertIn("Processor name could not be checked against the BIOS", titles(report))
        report.cpu_source = "bios"
        self.assertNotIn("Processor name could not be checked against the BIOS", titles(report))
        report.platform, report.cpu_source = "linux", "windows"
        self.assertNotIn("Processor name could not be checked against the BIOS", titles(report))


if __name__ == "__main__":
    unittest.main()
