"""Picks the right scanner for the operating system Argus is running on."""
import platform

from argus.models import ProgressCallback, ScanError, SpecReport, ignore_progress


# this function scans the computer Argus is running on, using the scanner for its operating system and reporting progress as it goes
def scan_this_machine(progress: ProgressCallback = ignore_progress) -> SpecReport:
    system = platform.system()
    if system == "Windows":
        from argus.scanners import windows
        return windows.scan(progress)
    if system == "Darwin":
        from argus.scanners import macos
        return macos.scan(progress)
    if system == "Linux":
        from argus.scanners import linux
        return linux.scan(progress)
    raise ScanError(f"Unsupported operating system: {system}")
