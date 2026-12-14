import unittest

from argus.models import FOUND_PREFIX, Battery, Disk, IdentityMismatch, RamModule, SpecReport
from argus.scanners.found import describe_found, emit_found


# this function builds a report with every field filled so each topic has something to describe
def full_report() -> SpecReport:
    return SpecReport(platform="windows", os_name="Windows 10 Pro", os_build="19045", manufacturer="LENOVO", model="ThinkPad T14", serial="PF1ABC", bios_version="N24ET50W",
                      bios_vendor="LENOVO", bios_date="2019-05-20", board_manufacturer="LENOVO", board_model="20L6", cpu_name="Intel i7-8550U", cpu_cores=4, cpu_threads=8,
                      ram_os_total_gb=7.8, ram_modules=[RamModule(8.0)], disks=[Disk("NVMe", 512.1, "SSD", "Healthy", 4)], gpus=["Intel UHD 620"],
                      battery=Battery(48000, 40800, 250), activation="Licensed (activated)")


# this class tests the short "found" lines shown in the scan terminal
class FoundLinesTest(unittest.TestCase):
    # this test confirms every topic produces the expected text, including the BIOS, motherboard and serial lines
    def test_topics(self):
        report = full_report()
        self.assertEqual(describe_found("machine", report), ["Machine: LENOVO ThinkPad T14"])
        self.assertEqual(describe_found("bios", report), ["BIOS: LENOVO N24ET50W (2019-05-20)", "Motherboard: LENOVO 20L6", "Serial number: PF1ABC"])
        self.assertEqual(describe_found("cpu", report), ["Processor: Intel i7-8550U (4 cores / 8 threads)"])
        self.assertEqual(describe_found("memory", report), ["Memory: 8 GB (8 GB)"])
        self.assertEqual(describe_found("system", report), ["System: Windows 10 Pro (build 19045)"])
        self.assertEqual(describe_found("graphics", report), ["Graphics: Intel UHD 620"])
        self.assertEqual(describe_found("drives", report), ["Drive: NVMe, 512.1 GB SSD, health Healthy, wear 4%"])
        self.assertEqual(describe_found("battery", report), ["Battery: 85% health, 250 cycles"])
        self.assertEqual(describe_found("license", report), ["Windows licence: Licensed (activated)"])
        self.assertEqual(describe_found("unknown topic", report), [])

    # this test confirms missing values read "not available" instead of leaving blanks or crashing
    def test_empty_report(self):
        report = SpecReport()
        self.assertEqual(describe_found("bios", report)[0], "BIOS: not available")
        self.assertEqual(describe_found("drives", report), ["Drive: none found"])
        self.assertIn("no reading", describe_found("battery", report)[0])
        self.assertEqual(describe_found("license", report), [])

    # this test confirms emit_found marks each line with the found prefix and passes the progress fraction along
    def test_emit_found(self):
        seen = []
        emit_found(lambda message, fraction: seen.append((message, fraction)), ("machine", "cpu"), full_report(), 0.4)
        self.assertEqual(seen, [(FOUND_PREFIX + "Machine: LENOVO ThinkPad T14", 0.4), (FOUND_PREFIX + "Processor: Intel i7-8550U (4 cores / 8 threads)", 0.4)])


    # this test confirms the processor lines say whether the name was verified from the BIOS or not, and warn loudly when Windows reports a different name
    def test_processor_lines_show_the_verification(self):
        report = full_report()
        self.assertEqual(len(describe_found("cpu", report)), 1)
        report.cpu_source = "bios"
        self.assertEqual(describe_found("cpu", report)[-1], "Verified from the BIOS tables")
        report.cpu_source = "windows"
        self.assertEqual(describe_found("cpu", report)[-1], "Not verified: the BIOS tables could not be read")
        report.cpu_source, report.identity_mismatches = "bios", [IdentityMismatch("Processor name", "Intel i7-8550U", "Intel i9-9980HK")]
        lines = describe_found("cpu", report)
        self.assertEqual(lines[1], 'WARNING: Windows reports a different processor name: "Intel i9-9980HK" (Argus shows the BIOS value)')
        self.assertEqual(lines[-1], "Verified from the BIOS tables")

    # this test confirms mismatches of the computer, BIOS and motherboard appear under their own topic and not under the others
    def test_other_mismatch_lines_belong_to_their_topic(self):
        report = full_report()
        report.identity_mismatches = [IdentityMismatch("Computer model", "20L6", "X1"), IdentityMismatch("BIOS version", "N24", "Z99"), IdentityMismatch("Motherboard", "B1", "B2")]
        self.assertEqual(sum(line.startswith("WARNING") for line in describe_found("machine", report)), 1)
        self.assertEqual(sum(line.startswith("WARNING") for line in describe_found("bios", report)), 2)
        self.assertEqual(sum(line.startswith("WARNING") for line in describe_found("cpu", report)), 0)


if __name__ == "__main__":
    unittest.main()
