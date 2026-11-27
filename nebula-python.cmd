@echo off
setlocal
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
if not defined BLADED_BOLT_PYTHON goto detect
"%BLADED_BOLT_PYTHON%" -c "import sys;sys.exit(sys.version_info < (3,11))" >nul 2>&1
if errorlevel 1 goto missing
"%BLADED_BOLT_PYTHON%" "%~dp0app.py" %*
exit /b %errorlevel%
:detect
py -3 -c "import sys;sys.exit(sys.version_info < (3,11))" >nul 2>&1
if errorlevel 1 goto fallback
py -3 "%~dp0app.py" %*
exit /b %errorlevel%
:fallback
python -c "import sys;sys.exit(sys.version_info < (3,11))" >nul 2>&1
if errorlevel 1 goto missing
python "%~dp0app.py" %*
exit /b %errorlevel%
:missing
echo Python 3.11 or newer is required. Install it or set BLADED_BOLT_PYTHON to an existing python.exe.
exit /b 2
