<#
.SYNOPSIS
  Runs the twincat-visu-mcp test suite on this Windows PC and shows progress step by step.

.DESCRIPTION
  Step 1  check Python
  Step 2  prepare the test tools:
            first choice  a virtual environment in .venv
            fallback      a local .deps folder (used when this Python cannot create virtual environments,
                          e.g. a Python that ships inside another application). Nothing is installed into
                          the Python itself in either case.
  Step 3  unit tests (synthetic packages + Beckhoff's reference pages)
  Step 4  tests against Beckhoff's real packages (test_real_packages.py and the package sweep
          test_package_sweep.py): the -Packages folder, or else Framework 14.3.500 and Controls 14.4.64 fetched
          from nuget.org into .test-packages (tools\fetch_test_packages.py, once)
  Step 5  unit tests of the 3D control (JavaScript). They need Node.js 18 or newer; without it the step
          FAILS and names the browser alternative (controls\run-3d-tests.cmd).
  No step is skipped: a test that cannot run is a failure (tests\conftest.py turns a skipped test into one).
  A full log is written to test-results.txt (send it back when something fails).
  The full local CI run (your project's packages, plugin first start, engine proof) is run-local-ci.cmd.

.PARAMETER Packages
  Folder that holds the Beckhoff.TwinCAT.HMI.Framework.* and Beckhoff.TwinCAT.HMI.Controls.* package folders,
  for example the Packages folder of a TE2000 project. Optional: without it the versions the tests were
  measured with are fetched from nuget.org. With your project's newer packages some expected values may differ.

.EXAMPLE
  run-tests.cmd
  run-tests.cmd -Packages "C:\Projects\MyHmi\Packages"

.NOTES
  Start it through run-tests.cmd: Windows blocks .ps1 files by default, the .cmd wrapper lifts that for this
  one run only.

  Version history
    1.0  2026-12-05  First version.
    1.1  2026-12-05  Falls back to a local .deps folder when 'python -m venv' fails (seen with the Python in
                     C:\easytime\Python: venvlauncher.exe missing). No longer stops on text a tool writes to
                     the error stream. Added run-tests.cmd.
    1.2  2026-12-05  Step 5: JavaScript unit tests of the 3D control, when Node.js is installed.
    1.3  2026-12-06  No skipped steps (Ryan): step 4 fetches the packages when none are given, step 5 fails
                     without Node.js, a wrong -Packages path fails. The exit code is 1 for any failure (the
                     largest exit code was used, which is 0 when a step ends with a negative code).
    1.4  2026-12-06  The package sweep (tests\test_package_sweep.py) needs the packages: step 3 leaves it out,
                     step 4 runs it with test_real_packages.py.
    1.5  2026-12-06  Every pytest run gets its own --basetemp (function PytestTemp, as in run-local-ci.ps1 1.2):
                     pytest's clean-up of %TEMP%\pytest-of-cctra raised PermissionError after all tests had
                     passed and ended with exit code 1 (local CI run of 2026-12-06 14:17).
#>
param([string]$Packages = $env:TWINCAT_VISU_PACKAGES)

$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
$root = $PSScriptRoot
$log = Join-Path $root "test-results.txt"
"twincat-visu-mcp test run $(Get-Date -Format s)" | Set-Content $log
$steps = 5
function Step($n, $text) { Write-Host ""; Write-Host "[$n/$steps] $text" -ForegroundColor Cyan }
function Done($text)     { Write-Host "      OK  $text" -ForegroundColor Green }
function Fail($text)     { Write-Host "      FAILED  $text" -ForegroundColor Red }
function PytestTemp($name) {
    # --basetemp for one pytest run: a new folder %TEMP%\twincat-visu-pytest\<time>-<name>. Without it pytest
    # works in %TEMP%\pytest-of-<user> and ends every run by checking the "pytest-current" link there; on Ryan's
    # PC that check raised "Access is denied" after every test had passed, and pytest ended with exit code 1.
    # With --basetemp pytest makes no such link, and its end-of-run check looks only inside that folder. Older
    # folders of the same name are removed first, with rmdir: unlike Remove-Item -Recurse of PowerShell 5.1 it
    # never follows a link into the folder it points to. One that cannot be removed now (a file still open) is
    # left for a later run.
    $base = Join-Path $env:TEMP "twincat-visu-pytest"
    New-Item -ItemType Directory -Force -Path $base | Out-Null
    Get-ChildItem -Path $base -Directory -Filter "*-$name" -ErrorAction SilentlyContinue |
        ForEach-Object { & cmd.exe /d /c rmdir /s /q $_.FullName 2>&1 | Out-Null }
    return (Join-Path $base "$(Get-Date -Format yyyyMMdd-HHmmss)-$name")
}

Step 1 "Checking Python"
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { Fail "python is not on PATH"; exit 2 }
$ver = (& python --version 2>&1 | Out-String).Trim()
Done "$ver  ($($py.Source))"

Step 2 "Preparing the test tools"
$venvPy = Join-Path $root ".venv\Scripts\python.exe"
$deps = Join-Path $root ".deps"
$runPy = "python"
$mode = ""
if (-not (Test-Path $venvPy) -and -not (Test-Path $deps)) {
    Write-Host "      trying a virtual environment (.venv) ..."
    & python -m venv (Join-Path $root ".venv") 2>&1 | Out-File -FilePath $log -Append
}
if (Test-Path $venvPy) {
    $mode = "virtual environment .venv"
    $runPy = $venvPy
    Write-Host "      installing the package and pytest into .venv (first run takes a minute) ..."
    & $runPy -m pip install --quiet --disable-pip-version-check -e ".[dev]" 2>&1 | Out-File -FilePath $log -Append
    if ($LASTEXITCODE -ne 0) { Fail "pip install failed - see test-results.txt"; exit 2 }
} else {
    $mode = "local folder .deps (this Python cannot create a virtual environment)"
    if (Test-Path (Join-Path $root ".venv")) { Remove-Item (Join-Path $root ".venv") -Recurse -Force -ErrorAction SilentlyContinue }
    & python -m pip --version 2>&1 | Out-File -FilePath $log -Append
    if ($LASTEXITCODE -ne 0) { Fail "this Python has no pip - install Python from python.org and run again"; exit 2 }
    if ((Test-Path (Join-Path $deps "mcp")) -and (Test-Path (Join-Path $deps "pydantic")) -and (Test-Path (Join-Path $deps "pytest"))) {
        Write-Host "      .deps already holds mcp, pydantic and pytest (delete the .deps folder to reinstall)"
    } else {
        Write-Host "      installing mcp, pydantic and pytest into .deps (first run takes a minute) ..."
        & python -m pip install --quiet --disable-pip-version-check --upgrade --target $deps "mcp>=1.2" "pydantic>=2" pytest 2>&1 | Out-File -FilePath $log -Append
        if ($LASTEXITCODE -ne 0) { Fail "pip install failed - see test-results.txt"; exit 2 }
    }
    $env:PYTHONPATH = "$root\src;$deps"
}
Done "using $mode"

Step 3 "Unit tests"
$tmpUnit = PytestTemp "unit"
& $runPy -m pytest tests --ignore=tests\test_real_packages.py --ignore=tests\test_package_sweep.py -q --tb=short -p no:cacheprovider "--basetemp=$tmpUnit" 2>&1 | Tee-Object -FilePath $log -Append
$unit = $LASTEXITCODE
if ($unit -eq 0) { Done "all unit tests passed" } else { Fail "unit tests failed (exit code $unit)" }

Step 4 "Tests against Beckhoff's real packages"
$real = 0
if ($Packages -and -not (Test-Path $Packages)) {
    Fail "-Packages '$Packages' is not a folder"
    $real = 1
} elseif (-not $Packages) {
    Write-Host "      no -Packages folder given: fetching Framework 14.3.500 and Controls 14.4.64 from nuget.org (first run only) ..."
    $Packages = Join-Path $root ".test-packages"
    & $runPy (Join-Path $root "tools\fetch_test_packages.py") $Packages 2>&1 | Tee-Object -FilePath $log -Append
    if ($LASTEXITCODE -ne 0) { Fail "could not fetch the packages (see the lines above)"; $real = 1 }
}
if ($real -eq 0) {
    $env:TWINCAT_VISU_PACKAGES = $Packages
    Write-Host "      packages: $Packages"
    $tmpReal = PytestTemp "real"
    & $runPy -m pytest tests\test_real_packages.py tests\test_package_sweep.py -q --tb=short -p no:cacheprovider "--basetemp=$tmpReal" 2>&1 | Tee-Object -FilePath $log -Append
    $real = $LASTEXITCODE
    if ($real -eq 0) { Done "real-package tests passed" } else { Fail "real-package tests failed (exit code $real)" }
}

Step 5 "Unit tests of the 3D control (JavaScript)"
$js = 0
$node = Get-Command node -ErrorAction SilentlyContinue
if ($node) {
    Write-Host "      $((& node --version 2>&1 | Out-String).Trim())  ($($node.Source))"
    & node (Join-Path $root "controls\tests\run-node.mjs") 2>&1 | Tee-Object -FilePath $log -Append
    $js = $LASTEXITCODE
    if ($js -eq 0) { Done "3D control tests passed" } else { Fail "3D control tests failed (exit code $js)" }
} else {
    Fail "Node.js is not installed, so the 3D control tests did not run. Install Node.js 18 or newer (nodejs.org), or run them in your browser: controls\run-3d-tests.cmd"
    "3D control tests NOT run: Node.js not installed" | Out-File -FilePath $log -Append
    $js = 1
}

Write-Host ""
if ($unit -eq 0 -and $real -eq 0 -and $js -eq 0) { Write-Host "RESULT: PASS" -ForegroundColor Green } else { Write-Host "RESULT: FAIL  (log: $log)" -ForegroundColor Red }
if ($unit -eq 0 -and $real -eq 0 -and $js -eq 0) { exit 0 } else { exit 1 }
