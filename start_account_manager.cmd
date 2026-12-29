@echo off
chcp 65001 >nul
setlocal EnableExtensions

set "APP_DIR=%~dp0"
set "APP_ROOT=%APP_DIR:~0,-1%"
set "PYTHON_EXE=%APP_DIR%.venv\Scripts\python.exe"
set "CHECK_SCRIPT=%APP_DIR%tools\check_account_manager_startup.py"
set "PROCESS_LAUNCHER=%APP_DIR%tools\launch_account_manager_process.py"
set "APP_ENTRY=%APP_DIR%run_account_manager.py"

title Account Manager - Startup Check

if not exist "%PYTHON_EXE%" (
    echo [STARTUP FAILED] Project Python runtime was not found:
    echo %PYTHON_EXE%
    echo.
    echo Restore the project .venv environment or contact the maintainer.
    goto :show_error
)

if not exist "%CHECK_SCRIPT%" (
    echo [STARTUP FAILED] Startup checker was not found:
    echo %CHECK_SCRIPT%
    goto :show_error
)

if not exist "%APP_ENTRY%" (
    echo [STARTUP FAILED] Application entry was not found:
    echo %APP_ENTRY%
    goto :show_error
)

if not exist "%PROCESS_LAUNCHER%" (
    echo [STARTUP FAILED] GUI process launcher was not found:
    echo %PROCESS_LAUNCHER%
    goto :show_error
)

"%PYTHON_EXE%" "%CHECK_SCRIPT%" --project-root "%APP_ROOT%" --environment production
if errorlevel 1 goto :show_error

"%PYTHON_EXE%" "%PROCESS_LAUNCHER%" --project-root "%APP_ROOT%" --environment production
if errorlevel 1 goto :show_error
exit /b 0

:show_error
echo.
echo The application was not started. The reason is shown above.
echo This window will stay open until you press a key.
pause >nul
exit /b 1
