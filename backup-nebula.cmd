@echo off
setlocal
call "%~dp0nebula-python.cmd" backup %*
set "BB_STATUS=%errorlevel%"
if not "%BB_STATUS%"=="0" if not defined BLADED_BOLT_NO_PAUSE pause
exit /b %BB_STATUS%
