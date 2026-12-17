@echo off
setlocal
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"
echo Colorize Letter Studio 4.2 Assembly - stepped flat and hollow mating covers - Windows x64 EXE build
where py >nul 2>&1
if errorlevel 1 goto pythonfallback
py -3.12-64 -m venv .buildenv
if errorlevel 1 goto failpython
goto deps
:pythonfallback
python -c "import sys,struct; assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8"
if errorlevel 1 goto failpython
python -m venv .buildenv
if errorlevel 1 goto failpython
:deps
".buildenv\Scripts\python.exe" -m pip install -r requirements.txt "pyinstaller>=6.12,<7"
if errorlevel 1 goto fail
".buildenv\Scripts\python.exe" -m compileall -q app.py geometry.py advanced.py structure.py joints.py production4.py presentation.py modern_ui.py viewport.py test_structures.py
if errorlevel 1 goto fail
".buildenv\Scripts\python.exe" test_structures.py
if errorlevel 1 goto fail
".buildenv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --windowed --name ColorizeLetterStudio42 --add-data "A_Wave.svg;." --hidden-import matplotlib.backends.backend_tkagg --collect-all shapely --collect-all trimesh --collect-all manifold3d --hidden-import manifold3d --collect-all pyopengltk --hidden-import OpenGL.GL.shaders --hidden-import OpenGL.platform.win32 --hidden-import OpenGL.arrays.numpymodule app.py
if errorlevel 1 goto fail
if exist build-test.txt del build-test.txt
start "" /wait "%CD%\dist\ColorizeLetterStudio42.exe" --self-test "%CD%\build-test.txt"
if not exist build-test.txt goto fail
findstr /b "OK:" build-test.txt >nul
if errorlevel 1 goto fail
echo SUCCESS: dist\ColorizeLetterStudio42.exe
if /i not "%~1"=="--ci" pause
exit /b 0
:failpython
echo Install Python 3.12 x64 from python.org and try again.
:fail
echo Build or self-test failed. Review the output above.
if /i not "%~1"=="--ci" pause
exit /b 1
