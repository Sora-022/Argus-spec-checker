"""Command-line options for Argus (kept apart from the window code so it can be tested without a screen)."""
import argparse
from typing import List, Optional


# this function reads the command line: --clean starts Argus in clean mode, which reads and saves no settings on this computer; unknown options are ignored
def parse_arguments(arguments: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Argus - laptop and PC spec checker")
    parser.add_argument("--clean", action="store_true", help="read and save no settings on this computer")
    known, _unknown = parser.parse_known_args(arguments)
    return known
