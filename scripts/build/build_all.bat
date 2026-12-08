@echo off
REM Every path below is from the repo root, so go there first: the build docs
REM start this from scripts\build, and a double-click starts it there too.
cd /d "%~dp0..\.."
echo ========================================
echo Smart Citizen - Build Script
echo ========================================
echo.

REM No clean step here: build_exe.py removes build and dist itself, after it
REM checks that each package it collects whole imports, so a build it refuses
REM keeps the last one (#644).

echo Step 1: Installing PyInstaller (if needed)...
.venv\Scripts\python.exe -m pip install pyinstaller --quiet
if errorlevel 1 (
    echo WARNING: Could not install PyInstaller
    echo Please install manually: .venv\Scripts\pip install pyinstaller
    pause
)
echo   - PyInstaller ready
echo.

echo Step 2: Building executable...
.venv\Scripts\python.exe scripts\build\build_exe.py
if errorlevel 1 (
    echo ERROR: Failed to build executable
    pause
    exit /b 1
)
echo   - Executable created
echo.

echo Step 3: Verifying onedir build...
if exist "dist\SmartCitizen\" (
    echo   - Build folder exists: OK
) else (
    echo   - ERROR: Build folder not found!
    pause
    exit /b 1
)
echo.

echo Step 4: Creating installer (requires Inno Setup)...
if exist "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" (
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer.iss
    if errorlevel 1 (
        echo WARNING: Installer creation failed
        echo You can create it manually with Inno Setup
    ) else (
        echo   - Installer created successfully!
    )
) else (
    echo WARNING: Inno Setup not found at default location
    echo Skipping installer creation
    echo You can install Inno Setup from: https://jrsoftware.org/isdl.php
    echo Or create the installer manually by opening installer.iss
)
echo.

echo ========================================
echo Build Complete!
echo ========================================
echo.
echo Outputs:
for %%f in (dist\SmartCitizen-*-Setup.exe) do (
    echo   [OK] Installer: %%f
)
echo.
echo Next steps:
echo   1. Test the installer: dist\SmartCitizen-*-Setup.exe
echo   2. Upload the installer to GitHub releases!
echo.
pause
