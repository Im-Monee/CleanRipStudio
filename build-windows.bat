@echo off
rem Builds the programs that work without Python. The result goes in the dist folder.
cd /d "%~dp0"
if exist .venv-build\ready goto build

set "PY="
for %%P in ("py -3" "python") do if not defined PY (
    %%~P -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul && set "PY=%%~P"
)
if not defined PY goto nopython
%PY% -m venv .venv-build || goto failed
.venv-build\Scripts\python -m pip install -r requirements-build.txt || goto failed
type nul > .venv-build\ready

:build
.venv-build\Scripts\python packaging\build.py || goto broken
pause
exit /b

:nopython
echo Python 3.10 or newer was not found.
echo Install it from https://www.python.org/downloads/ and try again.
pause
exit /b 1
:failed
echo Setup failed. Read the error above, check your internet connection and try again.
pause
exit /b 1
:broken
echo The programs could not be built. Read the error above.
echo If CleanRip Studio is open from the dist folder, close it and try again.
echo If files are missing, extract the whole zip again. If not, delete the .venv-build folder and try again.
pause
exit /b 1
