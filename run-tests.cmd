@echo off
rem Starts run-tests.ps1 with the script block lifted for this one run only (no setting on the PC changes).
rem Usage:  run-tests.cmd   or   run-tests.cmd -Packages "C:\path\to\Packages"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run-tests.ps1" %*
exit /b %ERRORLEVEL%
