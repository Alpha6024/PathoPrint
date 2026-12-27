@echo off
setlocal EnableExtensions EnableDelayedExpansion
title Build Vision Pathology Lab Standalone Distribution

REM Always work from the directory containing this script
cd /d "%~dp0"

set "APP_NAME=VisionPathologyBranding"
set "DIST_PKG_NAME=VisionPathologyLab-Windows"
set "BUILD_WORK=%~dp0build"
set "DIST_ROOT=%~dp0dist"
set "PYI_OUT=%DIST_ROOT%\%APP_NAME%"
set "PKG_DIR=%DIST_ROOT%\%DIST_PKG_NAME%"
set "ZIP_PATH=%DIST_ROOT%\%DIST_PKG_NAME%.zip"
set "NO_PAUSE=0"

if /I "%~1"=="--no-pause" set "NO_PAUSE=1"

echo.
echo ================================================================
echo   Vision Pathology Lab - Windows Standalone Build Script
echo ================================================================
echo.

REM ----------------------------------------------------------------
REM 1. Check virtual environment / locate Python
REM ----------------------------------------------------------------
set "PY_CMD="
set "VENV_USED="

if defined VIRTUAL_ENV (
    if exist "%VIRTUAL_ENV%\Scripts\python.exe" (
        set "PY_CMD=%VIRTUAL_ENV%\Scripts\python.exe"
        set "VENV_USED=%VIRTUAL_ENV%"
    )
)

if not defined PY_CMD (
    if exist "%~dp0.venv\Scripts\python.exe" (
        set "PY_CMD=%~dp0.venv\Scripts\python.exe"
        set "VENV_USED=%~dp0.venv"
    ) else if exist "%~dp0venv\Scripts\python.exe" (
        set "PY_CMD=%~dp0venv\Scripts\python.exe"
        set "VENV_USED=%~dp0venv"
    )
)

if defined VENV_USED (
    echo [1/8] Using virtual environment: %VENV_USED%
) else (
    where python >nul 2>nul
    if !ERRORLEVEL! EQU 0 (
        for /f "delims=" %%P in ('python -c "import sys; print(sys.executable)" 2^>nul') do set "PY_CMD=%%P"
    )
    if not defined PY_CMD (
        where py >nul 2>nul
        if !ERRORLEVEL! EQU 0 (
            for /f "delims=" %%P in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do set "PY_CMD=%%P"
        )
    )
    if not defined PY_CMD (
        echo [ERROR] Python 3.11+ was not found in a virtual environment or PATH.
        goto :fail
    )
    echo [1/8] No local .venv\ or venv\ folder found. Using system Python:
    "!PY_CMD!" -c "import sys; print('      ' + sys.executable + ' (' + sys.version.split()[0] + ')')"
)

REM Verify required application files & dependencies exist before building
if not exist "%~dp0main.py" (
    echo [ERROR] main.py not found in %~dp0
    goto :fail
)
if not exist "%~dp0template\lab_template.pdf" (
    echo [ERROR] Required template missing: %~dp0template\lab_template.pdf
    goto :fail
)
if not exist "%~dp0README_DIST.md" (
    echo [ERROR] Distribution README missing: %~dp0README_DIST.md
    goto :fail
)

"!PY_CMD!" -c "import pymupdf, PIL" >nul 2>nul
if !ERRORLEVEL! NEQ 0 (
    echo [ERROR] Missing required packages: pymupdf and/or Pillow.
    echo         Run: "!PY_CMD!" -m pip install -r requirements.txt
    goto :fail
)

REM ----------------------------------------------------------------
REM 2. Install PyInstaller if missing
REM ----------------------------------------------------------------
echo [2/8] Checking PyInstaller...
"!PY_CMD!" -m PyInstaller --version >nul 2>nul
if !ERRORLEVEL! NEQ 0 (
    echo       PyInstaller not found. Installing...
    "!PY_CMD!" -m pip install pyinstaller
    if !ERRORLEVEL! NEQ 0 (
        echo [ERROR] Failed to install PyInstaller. Check your internet connection.
        goto :fail
    )
)
for /f "delims=" %%V in ('"!PY_CMD!" -m PyInstaller --version') do echo       PyInstaller version: %%V

REM ----------------------------------------------------------------
REM 3 & 4. Build standalone executable using --onedir
REM ----------------------------------------------------------------
echo [3/8] Cleaning previous build artifacts...
if exist "%BUILD_WORK%" rmdir /s /q "%BUILD_WORK%"
if exist "%PYI_OUT%" rmdir /s /q "%PYI_OUT%"
if exist "%PKG_DIR%" rmdir /s /q "%PKG_DIR%"
if exist "%ZIP_PATH%" del /f /q "%ZIP_PATH%"
if exist "%~dp0%APP_NAME%.spec" del /f /q "%~dp0%APP_NAME%.spec"

echo [4/8] Building standalone executable (--onedir)...
"!PY_CMD!" -m PyInstaller ^
    --onedir ^
    --console ^
    --clean ^
    --noconfirm ^
    --name "%APP_NAME%" ^
    --distpath "%DIST_ROOT%" ^
    --workpath "%BUILD_WORK%" ^
    --specpath "%BUILD_WORK%" ^
    --hidden-import=config ^
    --hidden-import=pdf_processor ^
    --hidden-import=pymupdf ^
    --hidden-import=PIL ^
    --hidden-import=PIL.Image ^
    --hidden-import=PIL.ImageChops ^
    --exclude-module=onnxruntime ^
    --exclude-module=networkx ^
    --exclude-module=pymupdf_layout ^
    --exclude-module=pymupdf4llm ^
    --exclude-module=yaml ^
    --exclude-module=psutil ^
    --exclude-module=numpy ^
    --exclude-module=pandas ^
    --exclude-module=plotly ^
    --exclude-module=matplotlib ^
    --exclude-module=scipy ^
    --exclude-module=cv2 ^
    --exclude-module=django ^
    --exclude-module=fastapi ^
    --exclude-module=uvicorn ^
    --exclude-module=starlette ^
    --exclude-module=torch ^
    --exclude-module=tensorflow ^
    --exclude-module=tkinter ^
    --exclude-module=pytest ^
    --exclude-module=IPython ^
    --exclude-module=dlib ^
    --exclude-module=face_recognition ^
    --exclude-module=moviepy ^
    --exclude-module=groq ^
    --exclude-module=ollama ^
    --exclude-module=requests ^
    "%~dp0main.py"

if !ERRORLEVEL! NEQ 0 (
    echo [ERROR] PyInstaller build failed. See output above.
    goto :fail
)

if not exist "%PYI_OUT%\%APP_NAME%.exe" (
    echo [ERROR] Expected executable was not produced: %PYI_OUT%\%APP_NAME%.exe
    goto :fail
)

REM ----------------------------------------------------------------
REM 5. Assemble clean distribution folder
REM ----------------------------------------------------------------
echo [5/8] Creating distribution folder: %PKG_DIR%
powershell -NoProfile -ExecutionPolicy Bypass -Command "for ($i=1; $i -le 5; $i++) { try { Move-Item -LiteralPath '%PYI_OUT%' -Destination '%PKG_DIR%' -Force -ErrorAction Stop; exit 0 } catch { if ($i -eq 5) { throw }; Start-Sleep -Seconds 2 } }"
if !ERRORLEVEL! NEQ 0 (
    echo [ERROR] Failed to move PyInstaller output to %PKG_DIR%
    goto :fail
)

REM ----------------------------------------------------------------
REM 6. Copy template ONLY and create clean empty runtime directories
REM    (NEVER bundle patient reports, outputs, or logs)
REM ----------------------------------------------------------------
echo [6/8] Copying template and creating clean input/output/logs/assets folders...
mkdir "%PKG_DIR%\template" 2>nul
mkdir "%PKG_DIR%\input" 2>nul
mkdir "%PKG_DIR%\output" 2>nul
mkdir "%PKG_DIR%\logs" 2>nul
mkdir "%PKG_DIR%\assets" 2>nul

copy /Y "%~dp0template\lab_template.pdf" "%PKG_DIR%\template\lab_template.pdf" >nul
if !ERRORLEVEL! NEQ 0 (
    echo [ERROR] Failed to copy lab_template.pdf into distribution package.
    goto :fail
)

REM Safety check: verify zero patient/test PDFs leaked into input/output/logs
dir /b /a "%PKG_DIR%\input" 2>nul | findstr /r "." >nul
if !ERRORLEVEL! EQU 0 (
    echo [ERROR] Safety check failed: distribution input\ folder is not empty.
    goto :fail
)
dir /b /a "%PKG_DIR%\output" 2>nul | findstr /r "." >nul
if !ERRORLEVEL! EQU 0 (
    echo [ERROR] Safety check failed: distribution output\ folder is not empty.
    goto :fail
)
dir /b /a "%PKG_DIR%\logs" 2>nul | findstr /r "." >nul
if !ERRORLEVEL! EQU 0 (
    echo [ERROR] Safety check failed: distribution logs\ folder is not empty.
    goto :fail
)

REM ----------------------------------------------------------------
REM 7. Include standalone README
REM ----------------------------------------------------------------
echo [7/8] Copying usage README...
copy /Y "%~dp0README_DIST.md" "%PKG_DIR%\README.md" >nul
if !ERRORLEVEL! NEQ 0 (
    echo [ERROR] Failed to copy README into distribution package.
    goto :fail
)

REM ----------------------------------------------------------------
REM 8. Generate ZIP-ready distribution package
REM ----------------------------------------------------------------
echo [8/8] Creating ZIP distribution archive: %ZIP_PATH%
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference = 'SilentlyContinue'; Compress-Archive -Path '%PKG_DIR%' -DestinationPath '%ZIP_PATH%' -CompressionLevel Optimal -Force"
if !ERRORLEVEL! NEQ 0 (
    echo [ERROR] Failed to create ZIP archive.
    goto :fail
)

echo.
echo ================================================================
echo   BUILD SUCCESSFUL
echo ================================================================
echo   Distribution folder : %PKG_DIR%
echo   ZIP archive         : %ZIP_PATH%
powershell -NoProfile -Command "$f = Get-Item -LiteralPath '%ZIP_PATH%'; Write-Host ('  ZIP size            : {0:N2} MB' -f ($f.Length / 1MB))"
echo   Safety check        : input\, output\, logs\ are empty (no patient data bundled)
echo ================================================================
echo.
if "%NO_PAUSE%"=="0" pause
exit /b 0

:fail
echo.
echo ================================================================
echo   BUILD FAILED
echo ================================================================
echo.
if "%NO_PAUSE%"=="0" pause
exit /b 1
