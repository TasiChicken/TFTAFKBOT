@echo off
rem Quick dev helper: creates/updates .venv, then runs a command inside it.
rem   dev                 setup + run offline tests (default)
rem   dev test            same as above
rem   dev setup           only create the venv and install requirements
rem   dev preview         controller.py preview (no mouse/keyboard input)
rem   dev run             controller.py run (live input, hold F12 to stop)
rem   dev inspect a.png   classify saved screenshots offline
rem   dev shell           open a cmd prompt with the venv activated
setlocal
cd /d "%~dp0"
set "VENV=.venv"
set "PY=%VENV%\Scripts\python.exe"

if not exist "%PY%" (
  echo [dev] Creating virtual environment in %VENV% ...
  py -3 -m venv "%VENV%" 2>nul || python -m venv "%VENV%"
)
if not exist "%PY%" (
  echo [dev] Could not create the venv. Install Python 3 from python.org first.
  exit /b 1
)

rem Reinstall only when requirements.txt changed since the last install.
fc /b requirements.txt "%VENV%\requirements.installed" >nul 2>&1
if errorlevel 1 (
  echo [dev] Installing requirements ...
  "%PY%" -m pip install --disable-pip-version-check -q -r requirements.txt
  if errorlevel 1 exit /b 1
  copy /y requirements.txt "%VENV%\requirements.installed" >nul
)

set "CMD=%~1"
if "%CMD%"=="" set "CMD=test"
if /i "%CMD%"=="test"    goto test
if /i "%CMD%"=="setup"   goto done
if /i "%CMD%"=="preview" goto controller
if /i "%CMD%"=="run"     goto controller
if /i "%CMD%"=="inspect" goto inspect
if /i "%CMD%"=="shell"   goto shell
echo [dev] Unknown command "%CMD%". Use: test, setup, preview, run, inspect, shell
exit /b 2

:test
"%PY%" -m unittest discover -s tests -t . -v
exit /b %errorlevel%

:controller
"%PY%" controller.py %CMD% %2 %3 %4 %5 %6 %7 %8 %9
exit /b %errorlevel%

:inspect
if "%~2"=="" (
  echo [dev] Usage: dev inspect screenshot1.png [screenshot2.png ...]
  exit /b 2
)
"%PY%" inspect_screen.py %2 %3 %4 %5 %6 %7 %8 %9
exit /b %errorlevel%

:shell
endlocal & cmd /k "%~dp0.venv\Scripts\activate.bat"
exit /b

:done
echo [dev] venv ready: %VENV%
exit /b 0
