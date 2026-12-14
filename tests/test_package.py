"""Checks that the package can start through Python's module launcher."""
import subprocess
import sys
import unittest
from pathlib import Path


# This class checks the supported package launch command without opening a window.
class PackageLaunchTest(unittest.TestCase):
    # This test checks that module launch exposes the CLI options before opening the GUI.
    def test_module_launch_shows_help(self):
        result = subprocess.run(
            [sys.executable, "-m", "argus", "--help"],
            cwd=Path(__file__).resolve().parent.parent,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--clean", result.stdout)


if __name__ == "__main__":
    unittest.main()
