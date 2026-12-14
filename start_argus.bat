@echo off
setlocal
REM Starts Argus straight from the Python source (no build needed). Needs Python 3.9 or newer.
REM Asks for Administrator rights (Windows shows a prompt) so drive health and hardware IDs can be read.
REM Options such as --clean are passed on to Argus (see start_argus_clean.bat).
cd /d "%~dp0"
net session >nul 2>&1
if errorlevel 1 (
    echo Asking for Administrator rights...
    set "ARGUS_LAUNCHER=%~f0"
    set "ARGUS_ARGUMENTS=%*"
    if "%~1"=="" (
        powershell -NoProfile -Command "Start-Process -FilePath $env:ARGUS_LAUNCHER -Verb RunAs"
    ) else (
        powershell -NoProfile -Command "Start-Process -FilePath $env:ARGUS_LAUNCHER -ArgumentList $env:ARGUS_ARGUMENTS -Verb RunAs"
    )
    exit /b
)
where py >nul 2>&1
if not errorlevel 1 (
    py -3 -m argus %*
    goto finish
)
where python >nul 2>&1
if not errorlevel 1 (
    python -m argus %*
    goto finish
)
echo Python was not found. Install Python 3.9 or newer from python.org, then run this file again.
pause
exit /b 1

:finish
REM Keep the window open only when Argus ended with an error, so the message can be read.
if errorlevel 1 pause
