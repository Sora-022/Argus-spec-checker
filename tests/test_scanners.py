import base64
import json
import re
import unittest
from unittest.mock import patch

from argus.models import FOUND_PREFIX, Battery, IdentityMismatch, ScanError, ignore_progress
from argus.scanners.linux import parse_linux
from argus.scanners.macos import parse_macos
from tests.test_smbios import bios_structure, board_structure, build_table, processor_structure, system_structure
from argus.scanners.windows import POWERSHELL_SCRIPT, SCAN_STEPS, STEP_TOPICS, _run_powershell, apply_battery_report, parse_battery_report, parse_windows, read_scan_output

WINDOWS_RAW = {
    "computer": {"Manufacturer": "LENOVO", "Model": "20L6", "TotalPhysicalMemory": 8 * 1024 ** 3 - 200 * 1024 ** 2},
    "bios": {"Manufacturer": "LENOVO", "SerialNumber": "PF1ABC", "SMBIOSBIOSVersion": "N24ET50W", "ReleaseDate": "2019-05-20"},
    "board": {"Manufacturer": "LENOVO", "Product": "20L6S2N400"},
    "cpu": {"Name": "Intel(R) Core(TM)  i5-8250U CPU @ 1.60GHz", "NumberOfCores": 4, "NumberOfLogicalProcessors": 8, "MaxClockSpeed": 1800},
    "ram": [{"Capacity": 8 * 1024 ** 3, "Speed": 2400}],
    "os": {"Caption": "Microsoft Windows 10 Pro", "BuildNumber": "19045"},
    "gpu": [{"Name": "Intel(R) UHD Graphics 620"}],
    "disks": [
        {"Model": "SAMSUNG MZVLB512", "Size": 512110190592, "MediaType": "SSD", "BusType": "NVMe", "Health": "Healthy", "Wear": 4, "PowerOnHours": 900},
        {"Model": "USB STICK", "Size": 32000000000, "MediaType": "Unspecified", "BusType": "USB", "Health": "Healthy"},
    ],
    "battery_design": {"DesignedCapacity": 48000},
    "battery_full": {"FullChargedCapacity": 40800},
    "battery_cycles": {"CycleCount": 250},
    "license": {"Name": "Windows(R), Professional edition", "LicenseStatus": 1},
}


# this class tests that each OS parser turns sample command output into the right SpecReport
class ScannerParsingTest(unittest.TestCase):
    # this test confirms Windows values, including single-object (non-list) PowerShell results, are read correctly
    def test_windows_parse(self):
        report = parse_windows(WINDOWS_RAW)
        self.assertEqual((report.manufacturer, report.serial, report.cpu_cores, report.cpu_threads), ("LENOVO", "PF1ABC", 4, 8))
        self.assertEqual(report.cpu_name, "Intel(R) Core(TM) i5-8250U CPU @ 1.60GHz")
        self.assertEqual(report.ram_modules[0].capacity_gb, 8.0)
        self.assertEqual(report.battery.health_percent, 85.0)
        self.assertEqual(report.activation, "Licensed (activated)")
        self.assertEqual((report.bios_vendor, report.bios_version, report.bios_date), ("LENOVO", "N24ET50W", "2019-05-20"))
        self.assertEqual((report.board_manufacturer, report.board_model), ("LENOVO", "20L6S2N400"))

    # this test confirms the USB drive Argus runs from is not listed as a computer drive
    def test_windows_skips_usb_drive(self):
        report = parse_windows(WINDOWS_RAW)
        self.assertEqual([disk.model for disk in report.disks], ["SAMSUNG MZVLB512"])

    # this test confirms a mostly empty Windows result does not crash
    def test_windows_empty_result(self):
        report = parse_windows({})
        self.assertEqual((report.cpu_cores, report.disks, report.battery), (0, [], None))

    # this test confirms Apple Silicon core count, memory and battery are read
    def test_macos_parse(self):
        raw = {
            "profiler": {
                "SPHardwareDataType": [{"machine_name": "MacBook Pro", "machine_model": "MacBookPro18,3", "chip_type": "Apple M1 Pro",
                                        "number_processors": "proc 8:6:2", "physical_memory": "16 GB", "serial_number": "C02XYZ"}],
                "SPStorageDataType": [{"size_in_bytes": 494384795648, "physical_drive": {"device_name": "APPLE SSD AP0512R", "is_internal_disk": "yes",
                                                                                         "medium_type": "ssd", "smart_status": "Verified"}}],
            },
            "battery": [{"DesignCapacity": 5800, "AppleRawMaxCapacity": 5100, "CycleCount": 120}],
            "sw_vers": "ProductName:\t\tmacOS\nProductVersion:\t\t14.4\nBuildVersion:\t\t23E214\n",
        }
        report = parse_macos(raw)
        self.assertEqual((report.cpu_cores, report.ram_os_total_gb, report.serial), (8, 16.0, "C02XYZ"))
        self.assertEqual(report.battery.health_percent, 87.9)
        self.assertEqual((report.disks[0].media_type, report.os_name), ("SSD", "macOS 14.4"))

    # this test confirms Linux CPU, memory, disk and battery are read and USB disks are skipped
    def test_linux_parse(self):
        lscpu = json.dumps({"lscpu": [{"field": "Model name:", "data": "AMD Ryzen 5 3500U"}, {"field": "CPU(s):", "data": "8"},
                                      {"field": "Core(s) per socket:", "data": "4"}, {"field": "Socket(s):", "data": "1"}]})
        lsblk = json.dumps({"blockdevices": [{"name": "nvme0n1", "model": "WDC PC SN520", "size": 512110190592, "rota": False, "type": "disk", "tran": "nvme"},
                                             {"name": "sda", "model": "USB DISK", "size": 16000000000, "rota": True, "type": "disk", "tran": "usb"},
                                             {"name": "sr0", "model": "VIRTUAL", "size": 0, "rota": True, "type": "disk", "tran": "sata"}]})
        dmidecode = "Memory Device\n\tSize: 8192 MB\n\tSpeed: 2400 MT/s\nMemory Device\n\tSize: No Module Installed\n"
        raw = {"lscpu": lscpu, "meminfo": "MemTotal:        7900000 kB\n", "dmidecode_memory": dmidecode, "lsblk": lsblk,
               "dmi": {"sys_vendor": "HP", "product_name": "ProBook", "product_serial": "5CD123", "bios_version": "F.10", "bios_vendor": "HP", "bios_date": "03/04/2019",
                   "board_vendor": "HP", "board_name": "8537"},
               "battery": {"energy_full_design": 48000, "energy_full": 36000, "cycle_count": 300}, "os_release": {"PRETTY_NAME": "Ubuntu 24.04"}}
        report = parse_linux(raw)
        self.assertEqual((report.cpu_name, report.cpu_cores, report.cpu_threads), ("AMD Ryzen 5 3500U", 4, 8))
        self.assertEqual(report.ram_modules[0].capacity_gb, 8.0)
        self.assertEqual([disk.model for disk in report.disks], ["WDC PC SN520"])
        self.assertEqual(report.battery.health_percent, 75.0)
        self.assertEqual((report.bios_vendor, report.bios_date, report.board_manufacturer, report.board_model), ("HP", "03/04/2019", "HP", "8537"))

    # this test confirms the powercfg battery report XML is read, even with its XML namespace
    def test_battery_report_parse(self):
        xml = (b'<?xml version="1.0" encoding="UTF-8"?><BatteryReport xmlns="http://schemas.microsoft.com/battery/2012"><Batteries><Battery>'
               b"<DesignCapacity>48000</DesignCapacity><FullChargeCapacity>40800</FullChargeCapacity><CycleCount>250</CycleCount></Battery></Batteries></BatteryReport>")
        battery = parse_battery_report(xml)
        self.assertEqual((battery.design_capacity, battery.full_capacity, battery.cycle_count, battery.health_percent), (48000, 40800, 250, 85.0))

    # this test confirms a report with no capacity numbers, or broken XML, gives a clear error
    def test_battery_report_without_capacity(self):
        with self.assertRaises(ScanError):
            parse_battery_report(b"<BatteryReport><Batteries/></BatteryReport>")
        with self.assertRaises(ScanError):
            parse_battery_report(b"not xml")

    # this test confirms applying a battery report records in the results where the numbers came from
    def test_apply_battery_report_adds_note(self):
        report = parse_windows({})
        apply_battery_report(report, Battery(48000, 40800))
        self.assertEqual(report.battery.health_percent, 85.0)
        self.assertTrue(any("battery report" in note for note in report.scan_notes))

    # this test confirms the scan output is followed line by line: each step reports progress, the data is returned, other text is kept for errors
    def test_scan_output_reports_progress_and_data(self):
        seen = []
        lines = ["@@STEP computer@@\n", "@@STEP disks@@\n", "some warning text\n", '@@JSON@@{"computer": {"Model": "T14"}}\n']
        data, other_lines = read_scan_output(lines, lambda message, fraction: seen.append((message, fraction)))
        self.assertEqual(data["computer"]["Model"], "T14")
        self.assertEqual([message for message, _fraction in seen], ["Reading computer make and model", "Reading drives and health counters (the slowest step)"])
        self.assertAlmostEqual(seen[0][1], [name for name, _message in SCAN_STEPS].index("computer") / len(SCAN_STEPS))
        self.assertAlmostEqual(seen[1][1], [name for name, _message in SCAN_STEPS].index("disks") / len(SCAN_STEPS))
        self.assertEqual(other_lines, ["some warning text"])

    # this test confirms missing or cut-off scan data is reported instead of crashing
    def test_scan_output_without_usable_data(self):
        data, other_lines = read_scan_output(["@@STEP cpu@@", "Access is denied"], ignore_progress)
        self.assertEqual((data, other_lines), (None, ["Access is denied"]))
        data, other_lines = read_scan_output(['@@JSON@@{"cpu": ['], ignore_progress)
        self.assertIsNone(data)
        self.assertIn("cut off", other_lines[0])

    # this test confirms the step names in the Python list and in the PowerShell script match, so progress cannot silently get out of step
    def test_scan_steps_match_the_powershell_script(self):
        script_steps = re.findall(r"Step '(\w+)'", POWERSHELL_SCRIPT)
        self.assertEqual(script_steps, [name for name, _message in SCAN_STEPS])

    # this test confirms each step's data produces "found" lines as soon as it arrives: processor, BIOS, motherboard and serial
    def test_scan_output_reports_found_lines_as_each_step_finishes(self):
        seen = []
        lines = ["@@STEP cpu@@", '@@DATA@@{"cpu": [{"Name": "Intel i7-8550U", "NumberOfCores": 4, "NumberOfLogicalProcessors": 8}]}', "@@STEP bios@@",
                 '@@DATA@@{"bios": {"Manufacturer": "LENOVO", "SMBIOSBIOSVersion": "N24ET50W", "SerialNumber": "PF1", "ReleaseDate": "2019-05-20"}, "board": {"Manufacturer": "LENOVO", "Product": "20L6"}}',
                 "@@JSON@@{}"]
        data, _other_lines = read_scan_output(lines, lambda message, fraction: seen.append(message))
        found = [message for message in seen if message.startswith(FOUND_PREFIX)]
        self.assertEqual(found[0], "+ Processor: Intel i7-8550U (4 cores / 8 threads)")
        self.assertIn("+ BIOS: LENOVO N24ET50W (2019-05-20)", found)
        self.assertIn("+ Motherboard: LENOVO 20L6", found)
        self.assertIn("+ Serial number: PF1", found)
        self.assertEqual(data, {})

    # this test confirms a damaged data line only loses its found lines and does not stop the scan
    def test_scan_output_survives_a_damaged_data_line(self):
        seen = []
        data, _other_lines = read_scan_output(["@@STEP cpu@@", "@@DATA@@{broken", '@@JSON@@{"cpu": []}'], lambda message, fraction: seen.append(message))
        self.assertEqual(data, {"cpu": []})
        self.assertEqual(seen, ["Reading processor"])

    # this test confirms every script step announces itself and sends its data, and each step has found-line topics
    def test_every_script_step_sends_its_data(self):
        emits = re.findall(r"Emit @\(([^)]*)\)", POWERSHELL_SCRIPT)
        self.assertEqual(len(emits), len(SCAN_STEPS))
        self.assertTrue(any("'board'" in emit for emit in emits))
        self.assertIn("'smbios'", emits[0])
        self.assertEqual(set(STEP_TOPICS), {name for name, _message in SCAN_STEPS})

    # this test confirms a whole PowerShell run (with a fake process) streams progress and returns the data
    def test_run_powershell_streams_progress(self):
        class FakeProcess:
            stdout = ["@@STEP cpu@@\n", '@@JSON@@{"cpu": []}\n']

            # this method pretends the process has finished
            def wait(self):
                return 0

        seen = []
        with patch("argus.scanners.windows.subprocess.Popen", return_value=FakeProcess()):
            data = _run_powershell(lambda message, fraction: seen.append(message))
        self.assertEqual(data, {"cpu": []})
        self.assertEqual(seen, ["Reading processor", "Reading finished, checking the results"])

    # this test confirms a PowerShell that cannot start gives a clear error
    def test_run_powershell_cannot_start(self):
        with patch("argus.scanners.windows.subprocess.Popen", side_effect=OSError("not found")):
            with self.assertRaises(ScanError):
                _run_powershell(ignore_progress)


    # this method encodes BIOS tables the way the PowerShell script sends them
    @staticmethod
    def bios_tables(*parts):
        return base64.b64encode(build_table(*parts)).decode()

    # this test is the reported problem: the processor name edited in Windows is NOT used; the name from the BIOS is shown, and the edit is recorded as a mismatch
    def test_processor_name_comes_from_the_bios_not_from_windows(self):
        edited = "Intel(R) Core(TM) i9-9980HK CPU @ 2.40GHz"
        real = "Intel(R) Core(TM) i5-8250U CPU @ 1.60GHz"
        raw = dict(WINDOWS_RAW, cpu=dict(WINDOWS_RAW["cpu"], Name=edited), smbios=self.bios_tables(processor_structure(name=real)))
        report = parse_windows(raw)
        self.assertEqual((report.cpu_name, report.cpu_source), (real, "bios"))
        self.assertEqual(report.identity_mismatches, [IdentityMismatch("Processor name", real, edited)])

    # this test confirms matching names give no mismatch, and the computer, BIOS and motherboard details are taken from the BIOS tables
    def test_matching_names_and_details_from_the_bios(self):
        tables = self.bios_tables(bios_structure(), system_structure(), board_structure("LENOVO", "20L6S2N400"), processor_structure())
        report = parse_windows(dict(WINDOWS_RAW, smbios=tables))
        self.assertEqual((report.cpu_name, report.cpu_source, report.identity_mismatches), ("Intel(R) Core(TM) i5-8250U CPU @ 1.60GHz", "bios", []))
        self.assertEqual((report.manufacturer, report.model, report.serial), ("LENOVO", "20L6S2N400", "PF1ABC"))
        self.assertEqual((report.bios_vendor, report.bios_version, report.bios_date), ("LENOVO", "N24ET50W", "2019-05-20"))

    # this test confirms an edited computer model, BIOS version or motherboard is caught too, each with its own label
    def test_other_edited_names_are_flagged(self):
        raw = dict(WINDOWS_RAW, computer=dict(WINDOWS_RAW["computer"], Model="ThinkPad X1 Extreme Gen9"), bios=dict(WINDOWS_RAW["bios"], SMBIOSBIOSVersion="Z99ZZ99W"),
                   board=dict(WINDOWS_RAW["board"], Product="9999ZZZ"),
                   smbios=self.bios_tables(bios_structure(), system_structure(model="20L6"), board_structure("LENOVO", "20L6S2N400"), processor_structure()))
        labels = [mismatch.label for mismatch in parse_windows(raw).identity_mismatches]
        self.assertEqual(labels, ["Computer model", "BIOS version", "Motherboard"])

    # this test confirms that without BIOS tables the Windows names are kept, marked as not verified, with a note saying why
    def test_without_bios_tables_the_name_is_marked_unverified(self):
        for raw in (WINDOWS_RAW, dict(WINDOWS_RAW, smbios=None), dict(WINDOWS_RAW, smbios=""), dict(WINDOWS_RAW, smbios="this is not base64!!"),
                    dict(WINDOWS_RAW, smbios=base64.b64encode(b"junk").decode()), dict(WINDOWS_RAW, smbios=self.bios_tables())):
            report = parse_windows(raw)
            self.assertEqual((report.cpu_name, report.cpu_source, report.identity_mismatches), ("Intel(R) Core(TM) i5-8250U CPU @ 1.60GHz", "windows", []))
            self.assertTrue(any("BIOS tables could not be read" in note for note in report.scan_notes))

    # this test confirms a BIOS that has no processor name leaves the Windows name marked unverified but still supplies the other details
    def test_bios_without_a_processor_name(self):
        report = parse_windows(dict(WINDOWS_RAW, smbios=self.bios_tables(system_structure(serial="SER123"), processor_structure(name=""))))
        self.assertEqual((report.cpu_source, report.serial), ("windows", "SER123"))
        self.assertTrue(any("no processor name" in note for note in report.scan_notes))

    # this test confirms a placeholder serial in the BIOS does not replace the serial Windows reports
    def test_placeholder_bios_serial_keeps_the_windows_one(self):
        report = parse_windows(dict(WINDOWS_RAW, smbios=self.bios_tables(system_structure(serial="Default string"), processor_structure())))
        self.assertEqual(report.serial, "PF1ABC")

    # this test confirms Linux and macOS processor names are marked as read from the CPU itself
    def test_other_systems_mark_the_cpu_source(self):
        self.assertEqual(parse_linux({"lscpu": json.dumps({"lscpu": [{"field": "Model name:", "data": "AMD Ryzen 5 3500U"}]})}).cpu_source, "cpu")
        self.assertEqual(parse_macos({"profiler": {"SPHardwareDataType": [{"chip_type": "Apple M1 Pro"}]}}).cpu_source, "cpu")


if __name__ == "__main__":
    unittest.main()
