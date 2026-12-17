@echo off
setlocal
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"
py -3.12 -m venv .buildenv
if errorlevel 1 exit /b 1
".buildenv\Scripts\python.exe" -m pip install "pyinstaller>=6.12,<7" "numpy>=1.26,<3" "shapely>=2.1,<3" "matplotlib>=3.9,<4" "fonttools>=4.53,<5" "trimesh>=4.5,<5" "manifold3d>=3,<4" "scipy>=1.13,<2"
if errorlevel 1 exit /b 1
".buildenv\Scripts\python.exe" -m compileall -q launcher.py worker.py studio.py
if errorlevel 1 exit /b 1
".buildenv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onedir --windowed --name ColorizeStudio --paths "..\colorize-letter-studio" --add-data "studio.py;." --add-data "..\colorize-letter-studio\A_Wave.svg;." --collect-all shapely --collect-all trimesh --collect-all manifold3d --collect-submodules scipy --hidden-import scipy.spatial --hidden-import worker launcher.py
if errorlevel 1 exit /b 1
if exist build-test rmdir /s /q build-test
mkdir build-test
start "" /wait "%CD%\dist\ColorizeStudio\ColorizeStudio.exe" --self-test "%CD%\build-test"
if not exist build-test\test-ok.txt exit /b 1
copy /y README.txt dist\ColorizeStudio\README.txt
exit /b 0
