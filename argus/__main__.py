"""Argus entry point: starts the desktop window."""
from argus.cli import parse_arguments
from argus.gui import run

if __name__ == "__main__":
    run(clean_mode=parse_arguments().clean)
