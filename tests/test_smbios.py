import os
import struct
import unittest

from argus.smbios import FirmwareInfo, FirmwareProcessor, parse_smbios, same_hardware_name

REAL_TABLE_PATH = "/sys/firmware/dmi/tables/DMI"


# this function builds one SMBIOS structure: fixed bytes with the given numbers at the given offsets, texts that are numbered automatically, then the closing zero bytes
def structure(structure_type, length, texts=None, numbers=None):
    fixed = bytearray(length)
    fixed[0], fixed[1] = structure_type, length
    strings = []
    for offset, text in (texts or {}).items():
        if text:
            strings.append(text)
            fixed[offset] = len(strings)
    for offset, value in (numbers or {}).items():
        data = value if isinstance(value, bytes) else bytes([value])
        fixed[offset:offset + len(data)] = data
    body = b"".join(item.encode("ascii") + b"\x00" for item in strings) or b"\x00"
    return bytes(fixed) + body + b"\x00"


# this function builds a BIOS information structure (type 0)
def bios_structure(vendor="LENOVO", version="N24ET50W", date="05/20/2019"):
    return structure(0, 0x18, {0x04: vendor, 0x05: version, 0x08: date})


# this function builds a computer information structure (type 1)
def system_structure(manufacturer="LENOVO", model="20L6S2N400", serial="PF1ABC"):
    return structure(1, 0x1B, {0x04: manufacturer, 0x05: model, 0x07: serial})


# this function builds a motherboard structure (type 2)
def board_structure(manufacturer="LENOVO", product="20L6S2N400"):
    return structure(2, 0x0F, {0x04: manufacturer, 0x05: product})


# this function builds a processor structure (type 4), with the status byte that says whether the socket really holds a CPU
def processor_structure(name="Intel(R) Core(TM) i5-8250U CPU @ 1.60GHz", manufacturer="Intel(R) Corporation", cores=4, threads=8, populated=True, processor_type=3, max_speed=3400, numbers=None):
    values = {0x05: processor_type, 0x14: struct.pack("<H", max_speed), 0x18: 0x41 if populated else 0x00, 0x23: cores, 0x25: threads}
    values.update(numbers or {})
    return structure(4, 0x30, {0x04: "U3E1", 0x07: manufacturer, 0x10: name}, values)


# this function joins structures into one table and closes it with the end marker
def build_table(*parts):
    return b"".join(parts) + structure(127, 4)


# this class tests that the BIOS tables are read correctly, including damaged and unusual ones
class SmbiosParserTest(unittest.TestCase):
    # this test confirms the BIOS, computer, motherboard and processor are all read
    def test_reads_every_part(self):
        info = parse_smbios(build_table(bios_structure(), system_structure(), board_structure(), processor_structure()))
        self.assertEqual((info.bios_vendor, info.bios_version, info.bios_date), ("LENOVO", "N24ET50W", "2019-05-20"))
        self.assertEqual((info.system_manufacturer, info.system_model, info.system_serial), ("LENOVO", "20L6S2N400", "PF1ABC"))
        self.assertEqual((info.board_manufacturer, info.board_model), ("LENOVO", "20L6S2N400"))
        self.assertEqual(info.processors, [FirmwareProcessor("Intel(R) Core(TM) i5-8250U CPU @ 1.60GHz", "Intel(R) Corporation", 3400, 4, 8)])

    # this test confirms factory placeholder texts count as empty
    def test_placeholder_texts_are_empty(self):
        info = parse_smbios(build_table(system_structure("To Be Filled By O.E.M.", "Default string", "Not Specified"), board_structure("Default string", "Not Specified")))
        self.assertEqual((info.system_manufacturer, info.system_model, info.system_serial, info.board_manufacturer, info.board_model), ("", "", "", "", ""))

    # this test confirms empty sockets and things that are not a normal CPU are skipped
    def test_empty_sockets_and_other_processors_are_skipped(self):
        info = parse_smbios(build_table(processor_structure(populated=False), processor_structure(processor_type=4), processor_structure(name="AMD Ryzen 5 3500U")))
        self.assertEqual([processor.name for processor in info.processors], ["AMD Ryzen 5 3500U"])

    # this test confirms big core and thread counts are taken from the two-byte fields when the one-byte fields say 255
    def test_big_counts_use_the_two_byte_fields(self):
        info = parse_smbios(build_table(processor_structure(cores=255, threads=255, numbers={0x2A: struct.pack("<H", 128), 0x2E: struct.pack("<H", 256)})))
        self.assertEqual((info.processors[0].cores, info.processors[0].threads), (128, 256))

    # this test confirms only the first computer, BIOS and motherboard structure count
    def test_only_the_first_of_each_counts(self):
        info = parse_smbios(build_table(system_structure("FIRST", "One", "S1"), system_structure("SECOND", "Two", "S2"), bios_structure(version="v1"), bios_structure(version="v2")))
        self.assertEqual((info.system_manufacturer, info.system_model, info.bios_version), ("FIRST", "One", "v1"))

    # this test confirms nothing after the end marker is read
    def test_nothing_after_the_end_marker(self):
        info = parse_smbios(bios_structure() + structure(127, 4) + system_structure())
        self.assertEqual((info.bios_version, info.system_model), ("N24ET50W", ""))

    # this test confirms damaged, cut-off, empty and garbage tables never raise an error and give whatever could be read
    def test_damaged_tables_do_not_crash(self):
        good = build_table(bios_structure(), system_structure(), processor_structure())
        self.assertEqual(parse_smbios(b""), FirmwareInfo())
        self.assertEqual(parse_smbios(b"\x01"), FirmwareInfo())
        self.assertEqual(parse_smbios(bytes([1, 2, 0, 0]) + b"junk"), FirmwareInfo())
        for cut in range(0, len(good), 7):
            parse_smbios(good[:cut])
        self.assertEqual(parse_smbios(good[:len(bios_structure()) + 10]).bios_version, "N24ET50W")
        parse_smbios(bytes(range(256)) * 4)

    # this test confirms a text number that points outside the strings gives an empty text instead of an error
    def test_bad_text_numbers(self):
        broken = bytearray(system_structure())
        broken[0x05] = 9
        self.assertEqual(parse_smbios(bytes(broken) + structure(127, 4)).system_model, "")

    # this test confirms the BIOS date is made into year-month-day when it has the usual form and left alone otherwise
    def test_bios_date_forms(self):
        for given, expected in (("05/20/2019", "2019-05-20"), ("2019-05-20", "2019-05-20"), ("sometime", "sometime")):
            self.assertEqual(parse_smbios(build_table(bios_structure(date=given))).bios_date, expected)

    # this test runs the parser on the real BIOS tables of this computer when they can be read (skipped otherwise)
    @unittest.skipUnless(os.access(REAL_TABLE_PATH, os.R_OK), "the real BIOS tables cannot be read here")
    def test_real_tables(self):
        with open(REAL_TABLE_PATH, "rb") as handle:
            info = parse_smbios(handle.read())
        self.assertIsInstance(info, FirmwareInfo)
        self.assertTrue(info.bios_version or info.system_model or info.processors)


# this class tests the rule that decides whether Windows' name for a part agrees with the BIOS name
class HardwareNameTest(unittest.TestCase):
    # this test confirms the same name, with different marks and spacing, agrees
    def test_same_names_agree(self):
        self.assertTrue(same_hardware_name("Intel(R) Core(TM) i5-8250U CPU @ 1.60GHz", "Intel(R)  Core(TM) i5-8250U   CPU @ 1.60GHz"))
        self.assertTrue(same_hardware_name("Intel(R) Core(TM) i5-8250U CPU @ 1.60GHz", "intel core i5-8250u cpu @ 1.60ghz"))
        self.assertTrue(same_hardware_name("AMD Ryzen 5 3500U with Radeon Vega Mobile Gfx", "AMD Ryzen 5 3500U with Radeon Vega Mobile Gfx"))

    # this test confirms a shorter name inside the longer one agrees
    def test_one_inside_the_other_agrees(self):
        self.assertTrue(same_hardware_name("Intel(R) Core(TM) i5-8250U CPU @ 1.60GHz", "Intel(R) Core(TM) i5-8250U"))
        self.assertTrue(same_hardware_name("Intel Core i5", "Intel(R) Core(TM) i5-8250U CPU @ 1.60GHz"))

    # this test confirms a different model number is caught, which is exactly what an edited name looks like
    def test_different_models_disagree(self):
        self.assertFalse(same_hardware_name("Intel(R) Core(TM) i5-8250U CPU @ 1.60GHz", "Intel(R) Core(TM) i9-9980HK CPU @ 2.40GHz"))
        self.assertFalse(same_hardware_name("Intel(R) Core(TM) i3-8130U CPU @ 2.20GHz", "Intel(R) Core(TM) i7-8550U CPU @ 1.80GHz"))
        self.assertFalse(same_hardware_name("AMD Ryzen 5 3500U", "AMD Ryzen 9 5900HX"))
        self.assertFalse(same_hardware_name("20L6S2N400", "20XYZ12345"))

    # this test confirms a clock speed alone does not make two otherwise equal names disagree, and a BIOS name with no model word cannot be judged
    def test_clock_speeds_and_unjudgeable_names(self):
        self.assertTrue(same_hardware_name("Intel(R) Core(TM) i5-8250U @ 1.60GHz", "Intel(R) Core(TM) i5-8250U @ 1.6GHz"))
        self.assertTrue(same_hardware_name("Intel Processor", "Intel(R) Core(TM) i9-9980HK CPU @ 2.40GHz"))
        self.assertTrue(same_hardware_name("", "anything"))
        self.assertTrue(same_hardware_name("anything", ""))


if __name__ == "__main__":
    unittest.main()
