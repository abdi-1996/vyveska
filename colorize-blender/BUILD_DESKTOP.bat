@echo off
setlocal
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"
py -3.12 -m venv .desktopenv
if errorlevel 1 exit /b 1
".desktopenv\Scripts\python.exe" -m pip install -r "..\colorize-letter-studio\requirements.txt" "pyinstaller>=6.12,<7"
if errorlevel 1 exit /b 1
".desktopenv\Scripts\python.exe" -m compileall -q desktop.py render_engine.py "..\colorize-letter-studio"
if errorlevel 1 exit /b 1
".desktopenv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onedir --windowed --name ColorizeStudio2 --paths "..\colorize-letter-studio" --add-data "render_engine.py;." --add-data "..\colorize-letter-studio\A_Wave.svg;." --hidden-import matplotlib.backends.backend_tkagg --collect-all shapely --collect-all trimesh --collect-all manifold3d --collect-submodules scipy --hidden-import scipy.spatial --collect-all pyopengltk --hidden-import OpenGL.GL.shaders --hidden-import OpenGL.platform.win32 --hidden-import OpenGL.arrays.numpymodule desktop.py
if errorlevel 1 exit /b 1
if exist desktop-test rmdir /s /q desktop-test
mkdir desktop-test
start "" /wait "%CD%\dist\ColorizeStudio2\ColorizeStudio2.exe" --self-test "%CD%\desktop-test"
if not exist desktop-test\desktop-ok.txt exit /b 1
copy /y DESKTOP_README.txt dist\ColorizeStudio2\README.txt
exit /b 0
