@echo off
rem  run-3d-tests.cmd - run the unit tests of the Scene3d control in your browser.
rem
rem  What it does, step by step:
rem    [1/3] starts a small local web server (Python) for this folder on port 8765
rem    [2/3] opens the test page in your default browser
rem    [3/3] keeps the server running until you close its window
rem  The page shows "N passed, M failed". Nothing is installed and nothing leaves this PC.
rem
rem  Version history
rem    1.0  2026-12-05  First version.

setlocal
cd /d "%~dp0"
echo [1/3] Starting a local web server for %CD% on http://localhost:8765 ...
start "Scene3d test server - close this window to stop" python -m http.server 8765 --bind 127.0.0.1
echo [2/3] Opening the test page ...
timeout /t 2 /nobreak >nul
start "" "http://localhost:8765/tests/run.html"
echo [3/3] Done. Read the result in the browser. The demo is at http://localhost:8765/demo.html
echo       and the panel test at http://localhost:8765/webgl-probe.html
echo       Close the "Scene3d test server" window when you are finished.
endlocal
