@echo off
chcp 65001 >nul
title MH Cleaner Scan Test
setlocal
set "APP_DIR=%~dp0"
set "PYTHON_EXE=C:\Users\Administrator\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"

if not exist "%PYTHON_EXE%" (
    echo ERROR: Python runtime was not found.
    echo Please report this message to Codex.
    timeout /t 30
    exit /b 1
)

"%PYTHON_EXE%" "%APP_DIR%run_scan.py" --open-output
set "SCAN_EXIT=%ERRORLEVEL%"
echo.
if not "%SCAN_EXIT%"=="0" (
    echo Scan failed. Please report the message above to Codex.
) else (
    echo Scan completed. The output folder has been opened.
)
echo This window will close automatically in 30 seconds.
echo Press any key to close it now.
timeout /t 30
exit /b %SCAN_EXIT%
