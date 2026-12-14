# Argus - Laptop & PC Spec Checker

Reads real hardware data, cross-checks it for edited or fake values, guides a used-unit inspection,
and writes a sales listing (English / Taglish, PHP).

The Guided start screen explains the scan, and navigation adapts to the window width.

## Run (needs Python 3.9+, no extra packages)
    python -m argus                 (Windows: run the terminal as Administrator for full SMART data)

## Run the tests
    python -m unittest discover -s tests -t .

## Build the Windows .exe (one time, on a Windows PC with Python)
    build_windows.bat              -> dist\Argus.exe  (copy this to your USB drive)

## Status
- Windows: written and unit-tested with sample data. First real-hardware test still needed.
- Linux: tested on a real (virtual) machine. macOS: experimental, untested.
- The GUI has been checked on a real Windows display; automated GUI tests use fake Tkinter.

## License

Argus is released under the MIT License. See [LICENSE](LICENSE).

## Project structure
- `argus/`: application code, platform scanners, and bundled assets.
- `tests/`: automated tests using the standard-library unittest runner.
- `tools/`: developer tools and the source logo.
- Root batch files: Windows launchers and executable build.
