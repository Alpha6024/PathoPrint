@echo off
setlocal
title Vision Pathology Lab - PDF Branding Software

REM Always work from the folder containing this batch file
cd /d "%~dp0"

echo.
echo ================================================================
echo   Vision Pathology Lab - Automated PDF Branding Software
echo ================================================================
echo.

REM Locate Python 3
set "PY_CMD="
where python >nul 2>nul
if %ERRORLEVEL% EQU 0 (
    set "PY_CMD=python"
) else (
    where py >nul 2>nul
    if %ERRORLEVEL% EQU 0 (
        set "PY_CMD=py -3"
    )
)

if "%PY_CMD%"=="" (
    echo [ERROR] Python 3 is not installed or not added to PATH.
    echo Please install Python 3.11 or newer from https://www.python.org/
    echo.
    pause
    exit /b 1
)

REM Verify required packages are available
%PY_CMD% -c "import pymupdf, PIL" >nul 2>nul
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Required Python packages are missing.
    echo Run this command once to install them:
    echo     %PY_CMD% -m pip install -r requirements.txt
    echo.
    pause
    exit /b 1
)

REM Run the PDF branding processor
%PY_CMD% "%~dp0main.py" %*
set "EXIT_CODE=%ERRORLEVEL%"

echo.
if %EXIT_CODE% EQU 0 (
    echo Processing completed successfully. Check the "output" folder.
) else if %EXIT_CODE% EQU 2 (
    echo Processing finished with some failed files. Check "logs\processing.log".
) else (
    echo Processing could not start. Please read the error message above.
)
echo.
pause
exit /b %EXIT_CODE%
