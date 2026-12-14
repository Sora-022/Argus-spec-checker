import unittest

from argus.cli import parse_arguments


# this class tests the command-line options
class CommandLineTest(unittest.TestCase):
    # this test confirms clean mode is off by default and on with --clean
    def test_clean_flag(self):
        self.assertFalse(parse_arguments([]).clean)
        self.assertTrue(parse_arguments(["--clean"]).clean)

    # this test confirms unknown options are ignored instead of stopping Argus
    def test_unknown_options_are_ignored(self):
        self.assertTrue(parse_arguments(["--something-new", "--clean"]).clean)
        self.assertFalse(parse_arguments(["--something-new"]).clean)


if __name__ == "__main__":
    unittest.main()
