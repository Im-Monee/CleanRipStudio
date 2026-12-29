@echo off
rem First run: sets up a private Python environment. After that it just starts.
cd /d "%~dp0"
if exist .venv\ready goto run

set "PY="
for %%P in ("py -3" "python") do if not defined PY (
    %%~P -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul && set "PY=%%~P"
)
if not defined PY goto nopython
%PY% -m venv .venv || goto failed
.venv\Scripts\python -m pip install -r requirements.txt || goto failed
type nul > .venv\ready

:run
if "%~1"=="" goto window
.venv\Scripts\python -m cleanripstudio %*
exit /b

:window
rem pythonw has no console, so check here that the window can load.
.venv\Scripts\python -c "import cleanripstudio.gui" || goto broken
start "" .venv\Scripts\pythonw -m cleanripstudio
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
echo The program cannot start. Read the error above.
echo If files are missing, extract the whole zip again. If not, delete the .venv folder and try again.
pause
exit /b 1
