@echo off
REM Builds Argus.exe (one file, asks for Administrator so SMART and hardware IDs can be read).
REM Run this once on a Windows computer that has Python installed. Output: dist\Argus.exe
python -m pip install pyinstaller
python -m PyInstaller --onefile --windowed --uac-admin --paths . --icon argus\assets\argus.ico --add-data "argus\assets;assets" --name Argus argus\__main__.py
echo.
echo Done. Copy dist\Argus.exe to your USB drive.
pause
