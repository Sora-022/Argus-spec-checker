<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="argus/assets/argus-logo-white.png">
    <img src="argus/assets/argus-logo-navy.png" alt="Argus logo" width="64" height="64">
  </picture>
</p>

# Argus - Laptop & PC Spec Checker

Argus helps you check a used laptop or desktop before you buy or sell it. It shows the computer's specs, points out readings that disagree, and gives you a checklist for things you can test yourself, like the screen, keyboard, and ports.

## Get started on Windows

1. **Install Python** if you don't already have it. Argus needs Python 3.9 or newer. Get it from the [official Python downloads for Windows](https://www.python.org/downloads/windows/).
2. **Download Argus.** On the GitHub project page, click **Code**, then **Download ZIP**.
3. **Extract the ZIP.** In File Explorer, right-click the downloaded ZIP and choose **Extract All**. Open the extracted folder that contains `start_argus.bat`.
4. **Open Argus.** Double-click `start_argus.bat` on your own computer. On a computer you're inspecting for someone else, use `start_argus_clean.bat` with their permission. Windows may ask for Administrator access so Argus can read more hardware details, such as drive health.

Taking Argus with you? [Build a portable Windows EXE](#build-a-portable-windows-exe) and copy it to a USB drive.

![Argus Start here screen with the Check this computer button](docs/images/argus-start.png)

## Check a computer

1. In **Start here**, click **Check this computer**. The scan runs on the computer you're using and can take a minute or two.
2. Read the results. A **red flag** is something to investigate before buying. A **warning** means a reading needs a closer look. If a reading is missing, confirm it another way. Even a scan with no warnings can miss problems you need to check in person.
3. Click **Continue to inspection** to check the screen, ports, and physical condition. Use the **Keyboard** tab to test individual keys.
4. To keep a copy of the specs, return to **Start here**, click **Save report**, and choose where to save the text file.

![Example Argus scan results with hardware specs and the serial number covered](docs/images/argus-scan-results.png)

## Selling a computer?

After scanning, open **Listing**, choose **English** or **Taglish**, and enter your price in Philippine pesos. Add any notes you want buyers to see. Review the preview, then click **Copy listing** to paste it into your sales post.

## Clean mode and sharing reports

Clean mode skips loading and saving your usual Argus preferences on that computer. You can still save a report manually. Fresh settings leave the serial number out of saved reports. If you have used Argus before, check **Settings → Privacy → Serial number in saved reports → Leave out** before sharing.

Open the saved report and look for `Serial: left out (see Settings)`. The serial can still appear in the app and scan log, so check screenshots before sharing them.

## If you get stuck

- **Argus says Python was not found.** Install Python from the link above, then open the launcher again.
- **The launcher won't open from the ZIP.** Use **Extract All** and open the launcher from the extracted folder.
- **Battery health is missing.** On Windows, click **Run battery report** if the button appears. Some computers can't provide this reading.

## Build a portable Windows EXE

Build Argus once on your Windows PC, then carry just `Argus.exe` on a USB drive. The EXE includes Python and the files Argus needs, so a compatible Windows computer can run it without installing Python. [How PyInstaller bundles apps](https://pyinstaller.org/en/stable/operating-mode.html).

1. On your Windows PC, install Python and extract the Argus ZIP as described in [Get started on Windows](#get-started-on-windows).
2. Double-click `build_windows.bat` in the extracted folder. The script installs PyInstaller, so have an internet connection for the build.
3. When the build finishes without errors, open the new `dist` folder and copy `Argus.exe` to your USB drive.
4. Double-click `Argus.exe` from the USB drive to try it before you leave. The EXE asks for Administrator access, and the scan itself works offline.

To use [Clean mode](#clean-mode-and-sharing-reports) on another person's computer, open PowerShell in the USB folder containing `Argus.exe` and run:

```powershell
Start-Process -FilePath '.\Argus.exe' -ArgumentList '--clean' -Verb RunAs
```

Clean mode skips that computer's Argus preferences. If you save a report during the inspection, choose your USB drive in the save dialog.

## For developers

From the project folder, run `python -m argus` to start the app. On Linux or macOS, use `python3 -m argus` if that's how Python is installed. Argus uses Tkinter for its window and needs no extra Python packages to run.

Run the tests:

```sh
python -m unittest discover -s tests -t .
```

### Platform status

- **Windows:** The app window and report export have been checked on Windows. Readings can vary by hardware and permissions.
- **Linux:** Tested in a virtual machine.
- **macOS:** Experimental and untested on a real Mac.

### Project structure

- `argus/`: application code, platform scanners, and bundled assets.
- `tests/`: automated tests using the standard-library unittest runner.
- `tools/`: developer tools and the source logo.
- Root batch files: Windows launchers and executable build.

## License

Argus is released under the MIT License. See [LICENSE](LICENSE).
