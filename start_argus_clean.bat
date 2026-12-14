@echo off
REM Starts Argus in clean mode: it reads and saves no settings on this computer, so it leaves nothing behind. Use it on other people's computers.
call "%~dp0start_argus.bat" --clean
