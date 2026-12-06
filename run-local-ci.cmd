@echo off
rem Starts run-local-ci.ps1 with the script block lifted for this one run only (no setting on the PC changes).
rem Usage:  run-local-ci.cmd   or   run-local-ci.cmd -Project "C:\path\to\TcHmiProject6" -Packages "C:\path\to\Packages"
rem Version history
rem   1.0  2026-12-06  First version.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run-local-ci.ps1" %*
exit /b %ERRORLEVEL%
