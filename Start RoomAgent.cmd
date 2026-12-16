@echo off
setlocal
cd /d "%~dp0" || goto failed
py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 goto launch_py
python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 goto launch_python
echo RoomAgent needs Python 3.10 or newer.
echo Install Python from https://www.python.org/downloads/ and try again.
pause
exit /b 1

:launch_py
py -3 app.py --open
goto done

:launch_python
python app.py --open

:done
if not errorlevel 1 exit /b 0
:failed
echo RoomAgent stopped. Check the message above and the README for help.
pause
exit /b 1
