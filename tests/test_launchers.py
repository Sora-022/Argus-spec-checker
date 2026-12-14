import os
import unittest

PROJECT_FOLDER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# this function reads one of the project's files as raw bytes
def read_bytes(name: str) -> bytes:
    with open(os.path.join(PROJECT_FOLDER, name), "rb") as handle:
        return handle.read()


# this class checks the Windows start files, which cannot be run here, for the mistakes that would break them
class LauncherFilesTest(unittest.TestCase):
    # this test confirms the start files are plain ASCII with Windows line endings (labels and goto break with Unix line endings)
    def test_start_files_are_ascii_with_windows_line_endings(self):
        for name in ("start_argus.bat", "start_argus_clean.bat"):
            data = read_bytes(name)
            data.decode("ascii")
            self.assertIn(b"\r\n", data, name)
            self.assertNotIn(b"\n", data.replace(b"\r\n", b""), name)

    # this test confirms the start file passes its options on to Argus, also when it restarts itself as Administrator, without giving PowerShell an empty argument list
    def test_start_file_forwards_options(self):
        text = read_bytes("start_argus.bat").decode("ascii")
        self.assertIn("py -3 -m argus %*", text)
        self.assertIn("python -m argus %*", text)
        self.assertIn('set "ARGUS_LAUNCHER=%~f0"', text)
        self.assertIn('set "ARGUS_ARGUMENTS=%*"', text)
        self.assertIn("-FilePath $env:ARGUS_LAUNCHER", text)
        self.assertIn("-ArgumentList $env:ARGUS_ARGUMENTS", text)
        self.assertNotIn("-FilePath '%~f0'", text)
        self.assertNotIn("-ArgumentList '%*'", text)
        self.assertIn('if "%~1"=="" (', text)

    # this test confirms the clean start file simply starts the normal one with --clean
    def test_clean_start_file(self):
        text = read_bytes("start_argus_clean.bat").decode("ascii")
        self.assertIn('call "%~dp0start_argus.bat" --clean', text)


if __name__ == "__main__":
    unittest.main()
