<#
.SYNOPSIS
  The full local CI run on this Windows PC: the GitHub run, your project's packages, the plugin's first start
  and the engine proof, with progress step by step and one summary at the end.

.DESCRIPTION
  Stage 1  Python and the test tools (.venv, or the .deps folder when this Python cannot make a .venv)
  Stage 2  Beckhoff's pinned packages: Framework 14.3.500 and Controls 14.4.64 from nuget.org into
           .test-packages (tools\fetch_test_packages.py checks their content; downloaded once)
  Stage 3  the GitHub run, here: every test (unit tests, real-package tests, package sweep) against the
           pinned packages, with coverage (lines and branches); then the two GitHub gates: no test skipped,
           te2000\formats.py and plugin\launch.py covered 100 %
  Stage 4  your project's packages (Controls 14.9.x / Framework 14.7.23 in TcHmiProject6): the real-package
           tests and the package sweep against them. The sweep goes through every control, attribute,
           default, event, function, value type and theme value of those packages; its report lists every
           offender by control and attribute (local-ci\sweep-project.md)
  Stage 5  unit tests of the 3D control (JavaScript, needs Node.js 18 or newer)
  Stage 6  the plugin's first start as Claude Code does it (tools\plugin_smoke.py), twice:
           6a  your plain Python as it is, an EMPTY dependency folder: an MCP handshake, the tool list, a schema
               ingest of your packages, a second start
           6b  the same with python -S (its own site-packages hidden), as on a PC whose Python has no mcp: the
               launcher must install mcp and pydantic with pip --target (needs internet); the pywin32 probe of
               review item 19 runs here
  Stage 7  the engine proof on a COPY of your project (tools\engine_proof.py): the proof bundle written with
           registration, linted and design-checked. The original project is only read, so this runs while
           TcXaeShell has it open (TcUnit). Ends with the checklist for the one step only the Designer can do.
  Stage 8  summary: every stage with PASS / FAIL and its time

  No stage is skipped: a stage that cannot run is a FAIL with the reason. Everything is written to
  local-ci\local-ci-log.txt; zip the local-ci folder and send it back when something fails.

.PARAMETER Project
  Folder of your HMI project or of its solution. Default: TWINCAT_VISU_PROJECT, else
  %USERPROFILE%\OneDrive\Documents\TcXaeShell\TcHmiProject6.

.PARAMETER Packages
  Folder that holds your project's Beckhoff.TwinCAT.HMI.* package folders. Default: found inside -Project.

.PARAMETER PluginPython
  The Python the plugin is configured with (plugin option "Python command"). Default: python on PATH.

.EXAMPLE
  run-local-ci.cmd
  run-local-ci.cmd -Project "C:\Users\cctra\OneDrive\Documents\TcXaeShell\TcHmiProject6"
  run-local-ci.cmd -Packages "D:\pkgs" -PluginPython "C:\easytime\Python\python.exe"

.NOTES
  Start it through run-local-ci.cmd: Windows blocks .ps1 files by default, the .cmd wrapper lifts that for this
  one run only. ASCII only (Windows PowerShell 5.1 reads a file without BOM as ANSI). The log is written as
  UTF-8 with Add-Content: Out-File and Tee-Object of PowerShell 5.1 write UTF-16 and would mix two encodings
  in one file.

  Version history
    1.0  2026-12-06  First version.
    1.1  2026-12-06  Stage 6 twice (6b with python -S): on Ryan's PC the first run installed nothing, because
                     C:\easytime\Python has mcp and pydantic itself, so the install path was never tried. A
                     -Packages or -Project that does not exist is named as such.
    1.2  2026-12-06  Every pytest run gets its own --basetemp (function PytestTemp). The run of 14:17 read FAIL
                     in stages 3 and 4 although all 1,998 and 100 tests passed (0 failed, 0 skipped in the junit
                     files): pytest's own clean-up of %TEMP%\pytest-of-cctra raised PermissionError (WinError 5)
                     on the link "pytest-current" after the last test and ended with exit code 1. The stages now
                     say which happened: tests failed (each named, function Failures), or pytest failed after
                     the last test.
#>
param(
    [string]$Project = $env:TWINCAT_VISU_PROJECT,
    [string]$Packages = "",
    [string]$PluginPython = ""
)

$ErrorActionPreference = "Continue"
[Console]::OutputEncoding = [Text.Encoding]::UTF8     # Python writes UTF-8 (PYTHONIOENCODING below)
$env:PYTHONIOENCODING = "utf-8"
Set-Location $PSScriptRoot
$root = $PSScriptRoot
$out = Join-Path $root "local-ci"
New-Item -ItemType Directory -Force -Path $out | Out-Null
$log = Join-Path $out "local-ci-log.txt"
Set-Content -Path $log -Value "twincat-visu-mcp local CI run $(Get-Date -Format s)" -Encoding UTF8
$stages = 8
$results = [ordered]@{}
$clock = [Diagnostics.Stopwatch]::new()

function Log($text) { Add-Content -Path $script:log -Value $text -Encoding UTF8 }
function Step($n, $text) {
    Write-Host ""
    Write-Host "[$n/$stages] $text" -ForegroundColor Cyan
    Log ""
    Log "[$n/$stages] $text"
    $script:clock.Restart()
}
function Note($text) { Write-Host "      $text"; Log "      $text" }
function Done($name, $text) {
    $t = [int]$script:clock.Elapsed.TotalSeconds
    Write-Host "      OK  $text  ($t s)" -ForegroundColor Green
    Log "      OK  $text"
    $script:results[$name] = @("PASS", $t, $text)
}
function Fail($name, $text) {
    $t = [int]$script:clock.Elapsed.TotalSeconds
    Write-Host "      FAILED  $text  ($t s)" -ForegroundColor Red
    Log "      FAILED  $text"
    $script:results[$name] = @("FAIL", $t, $text)
}
function Run($exe, [string[]]$arguments) {
    # runs a program, shows and logs every line of its output, returns its exit code
    & $exe @arguments 2>&1 | ForEach-Object { $line = "$_"; Write-Host $line; Log $line }
    return $LASTEXITCODE
}
function Quiet($exe, [string[]]$arguments) {
    # runs a program, logs its output without showing it, returns its exit code
    & $exe @arguments 2>&1 | ForEach-Object { Log "$_" }
    return $LASTEXITCODE
}
function Skipped($junit) {
    # number of skipped tests in a junit file (each one is named), or -1 when the file is missing or holds no
    # test. A number, not a list: PowerShell returns an empty list from a function as $null.
    if (-not (Test-Path $junit)) { return -1 }
    [xml]$x = Get-Content $junit
    $cases = @($x.SelectNodes("//testcase"))
    if ($cases.Count -eq 0) { return -1 }
    $skips = @($x.SelectNodes("//testcase[skipped]"))
    foreach ($s in $skips) { Note "SKIPPED $($s.classname)::$($s.name)" }
    Note "$($cases.Count) test(s) in $(Split-Path $junit -Leaf), $($skips.Count) skipped"
    return $skips.Count
}
function Failures($junit) {
    # number of tests that failed or ended in an error in a junit file (the first 20 are named); 0 when the
    # file is missing or unreadable (Skipped reports that case). A collection error is a test case with an
    # error here too.
    if (-not (Test-Path $junit)) { return 0 }
    [xml]$x = Get-Content $junit
    $bad = @($x.SelectNodes("//testcase[failure or error]"))
    $i = 0
    foreach ($b in $bad) {
        if ($i -lt 20) { Note "FAILED $($b.classname)::$($b.name)" }
        $i++
    }
    if ($bad.Count -gt 20) { Note "... and $($bad.Count - 20) more (all in $(Split-Path $junit -Leaf))" }
    return $bad.Count
}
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

# ---------------------------------------------------------------------------------------------------- 1
Step 1 "Python and the test tools"
$py = Get-Command python -ErrorAction SilentlyContinue
$runPy = $null
if (-not $py) {
    Fail "1 tools" "python is not on PATH"
} else {
    Note "$((& python --version 2>&1 | Out-String).Trim())  ($($py.Source))"
    $venvPy = Join-Path $root ".venv\Scripts\python.exe"
    $deps = Join-Path $root ".deps"
    if (-not (Test-Path $venvPy) -and -not (Test-Path $deps)) {
        Note "trying a virtual environment (.venv) ..."
        $null = Quiet "python" @("-m", "venv", (Join-Path $root ".venv"))
    }
    if (Test-Path $venvPy) {
        Note "installing the package, pytest and pytest-cov into .venv ..."
        $rc = Quiet $venvPy @("-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-e", ".[dev]")
        if ($rc -eq 0) { $runPy = $venvPy; Done "1 tools" "virtual environment .venv" } else { Fail "1 tools" "pip install into .venv failed (see the log)" }
    } else {
        if (Test-Path (Join-Path $root ".venv")) { Remove-Item (Join-Path $root ".venv") -Recurse -Force -ErrorAction SilentlyContinue }
        $need = @()
        foreach ($m in @("mcp", "pydantic", "pytest", "pytest_cov")) { if (-not (Test-Path (Join-Path $deps $m))) { $need += $m } }
        $rc = 0
        if ($need.Count -gt 0) {
            Note "installing mcp, pydantic, pytest and pytest-cov into .deps (missing: $($need -join ', ')) ..."
            $rc = Quiet "python" @("-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--upgrade", "--target", $deps,
                                   "mcp>=1.2", "pydantic>=2", "pytest", "pytest-cov")
        }
        if ($rc -eq 0) {
            $env:PYTHONPATH = "$root\src;$deps"
            $runPy = "python"
            Done "1 tools" "local folder .deps (this Python cannot create a virtual environment)"
        } else { Fail "1 tools" "pip install into .deps failed (see the log)" }
    }
}

# ---------------------------------------------------------------------------------------------------- 2
Step 2 "Beckhoff's pinned packages (Framework 14.3.500, Controls 14.4.64)"
$pinned = Join-Path $root ".test-packages"
if (-not $py) {
    Fail "2 pinned packages" "no Python (stage 1)"
} else {
    $rc = Run "python" @((Join-Path $root "tools\fetch_test_packages.py"), $pinned)
    if ($rc -eq 0) { Done "2 pinned packages" $pinned } else { Fail "2 pinned packages" "could not fetch them (see the lines above)" }
}

# ---------------------------------------------------------------------------------------------------- 3
Step 3 "The GitHub run, here: every test against the pinned packages, coverage, no-skip and coverage gates"
if (-not $runPy -or $results["2 pinned packages"][0] -ne "PASS") {
    Fail "3 GitHub run" "stage 1 or 2 failed, so the tests cannot run"
} else {
    $env:TWINCAT_VISU_PACKAGES = $pinned
    $env:TWINCAT_VISU_SWEEP_REPORT = Join-Path $out "sweep-pinned.json"
    $junit = Join-Path $out "github-run.xml"
    $tmp = PytestTemp "github"
    Note "pytest temporary folder: $tmp"
    $rc = Run $runPy @("-m", "pytest", "-q", "-ra", "--tb=short", "-p", "no:cacheprovider", "--cov", "--cov-report=term-missing:skip-covered",
                       "--cov-report=xml:$out\coverage.xml", "--junitxml=$junit", "--basetemp=$tmp")
    $skipped = Skipped $junit
    $failed = Failures $junit
    Note "coverage gate: te2000\formats.py and plugin\launch.py must be covered 100 % (lines and branches)"
    $gate = Run $runPy @("-m", "coverage", "report", "--include=*formats.py,*launch.py", "--show-missing", "--fail-under=100")
    if ($skipped -lt 0) { Fail "3 GitHub run" "no test result file: the tests did not run" }
    elseif ($skipped -gt 0) { Fail "3 GitHub run" "$skipped test(s) skipped; no test may be skipped" }
    elseif ($rc -ne 0 -and $failed -eq 0) { Fail "3 GitHub run" "every test passed, but pytest ended with exit code $rc after the last test (read the traceback above)" }
    elseif ($rc -ne 0) { Fail "3 GitHub run" "$failed test(s) failed (exit code $rc); sweep report: local-ci\sweep-pinned.md" }
    elseif ($gate -ne 0) { Fail "3 GitHub run" "tests passed, but formats.py / launch.py are not covered 100 %" }
    else { Done "3 GitHub run" "all tests passed, none skipped, coverage gate met" }
}

# ---------------------------------------------------------------------------------------------------- 4
Step 4 "Your project's packages: real-package tests and the package sweep"
if (-not $Project) { $Project = Join-Path $env:USERPROFILE "OneDrive\Documents\TcXaeShell\TcHmiProject6" }
Note "project: $Project"
if (-not $Packages -and (Test-Path $Project)) {
    $fw = Get-ChildItem -Path $Project -Directory -Recurse -Depth 4 -Filter "Beckhoff.TwinCAT.HMI.Framework*" -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($fw) { $Packages = $fw.Parent.FullName }
}
if (-not $runPy) {
    Fail "4 project packages" "no test tools (stage 1)"
} elseif ($Packages -and -not (Test-Path $Packages)) {
    Fail "4 project packages" "-Packages '$Packages' is not a folder"
} elseif (-not $Packages -and -not (Test-Path $Project)) {
    Fail "4 project packages" "-Project '$Project' is not a folder; give the folder of TcHmiProject6 (or -Packages)"
} elseif (-not $Packages) {
    Fail "4 project packages" "no Beckhoff.TwinCAT.HMI.* package folder found in '$Project'; give it with -Packages"
} else {
    Note "packages: $Packages"
    Get-ChildItem -Path $Packages -Directory -Filter "Beckhoff.TwinCAT.HMI.*" | ForEach-Object { Note "  $($_.Name)" }
    $env:TWINCAT_VISU_PACKAGES = $Packages
    $env:TWINCAT_VISU_SWEEP_REPORT = Join-Path $out "sweep-project.json"
    $junit = Join-Path $out "project-run.xml"
    $tmp = PytestTemp "project"
    Note "pytest temporary folder: $tmp"
    $rc = Run $runPy @("-m", "pytest", "tests\test_real_packages.py", "tests\test_package_sweep.py", "-q", "-ra", "--tb=short",
                       "-p", "no:cacheprovider", "--junitxml=$junit", "--basetemp=$tmp")
    $skipped = Skipped $junit
    $failed = Failures $junit
    if ($skipped -lt 0) { Fail "4 project packages" "no test result file: the tests did not run" }
    elseif ($skipped -gt 0) { Fail "4 project packages" "$skipped test(s) skipped; no test may be skipped" }
    elseif ($rc -ne 0 -and $failed -eq 0) { Fail "4 project packages" "every test passed, but pytest ended with exit code $rc after the last test (read the traceback above)" }
    elseif ($rc -ne 0) { Fail "4 project packages" "$failed test(s) differ with your package versions (exit code $rc): read local-ci\sweep-project.md" }
    else { Done "4 project packages" "your packages pass every real-package test and the whole sweep" }
}
Remove-Item Env:\TWINCAT_VISU_SWEEP_REPORT -ErrorAction SilentlyContinue

# ---------------------------------------------------------------------------------------------------- 5
Step 5 "Unit tests of the 3D control (JavaScript)"
$node = Get-Command node -ErrorAction SilentlyContinue
if ($node) {
    Note "$((& node --version 2>&1 | Out-String).Trim())  ($($node.Source))"
    $rc = Run "node" @((Join-Path $root "controls\tests\run-node.mjs"))
    if ($rc -eq 0) { Done "5 3D control" "3D control tests passed" } else { Fail "5 3D control" "3D control tests failed (exit code $rc)" }
} else {
    Fail "5 3D control" "Node.js is not installed. Install Node.js 18 or newer (nodejs.org), or run them in the browser: controls\run-3d-tests.cmd"
}

# ---------------------------------------------------------------------------------------------------- 6
Step 6 "The plugin's first start, as Claude Code does it"
if (-not $PluginPython) { $PluginPython = if ($py) { $py.Source } else { "" } }
if (-not $PluginPython) {
    Fail "6 plugin first start" "no Python to start the plugin with; give -PluginPython"
} else {
    $smoke = Join-Path $root "tools\plugin_smoke.py"
    $argsA = @($smoke, "--python", $PluginPython, "--keep", (Join-Path $out "plugin"))
    $argsB = @($smoke, "--python", $PluginPython, "--keep", (Join-Path $out "plugin-no-site"), "--no-site")
    if ($Packages -and (Test-Path $Packages)) { $argsA += @("--packages", $Packages); $argsB += @("--packages", $Packages) }
    Note "6a: your Python as it is (the plugin option 'Python command')"
    $rcA = Run "python" $argsA
    Note ""
    Note "6b: the same Python with -S (its site-packages hidden), as on a PC whose Python has no mcp"
    $rcB = Run "python" $argsB
    if ($rcA -eq 0 -and $rcB -eq 0) { Done "6 plugin first start" "starts with your Python (6a) and on a Python without mcp, through the install (6b)" }
    elseif ($rcA -eq 0) { Fail "6 plugin first start" "starts with your Python (6a), NOT on a Python without mcp (6b): see its stderr lines and pywin32 probe" }
    elseif ($rcB -eq 0) { Fail "6 plugin first start" "fails with your Python as it is (6a, exit code $rcA); starts on a Python without mcp (6b)" }
    else { Fail "6 plugin first start" "fails in 6a (exit code $rcA) and 6b (exit code $rcB): see the lines above" }
}

# ---------------------------------------------------------------------------------------------------- 7
Step 7 "Engine proof on a copy of your project"
if (-not $runPy) {
    Fail "7 engine proof" "no test tools (stage 1)"
} elseif (-not (Test-Path $Project)) {
    Fail "7 engine proof" "the project folder '$Project' does not exist; give -Project"
} else {
    $proofArgs = @((Join-Path $root "tools\engine_proof.py"), "--project", $Project, "--into", (Join-Path $root "_proof"))
    if ($Packages -and (Test-Path $Packages)) { $proofArgs += @("--packages", $Packages) }
    $rc = Run $runPy $proofArgs
    if ($rc -eq 0) { Done "7 engine proof" "written into the copy and checked; the Designer step is yours (checklist above)" } else { Fail "7 engine proof" "see the lines above (exit code $rc)" }
}

# ---------------------------------------------------------------------------------------------------- 8
Step 8 "Summary"
$failed = 0
foreach ($k in $results.Keys) {
    $r = $results[$k]
    $line = "{0,-22} {1}  {2,5} s  {3}" -f $k, $r[0], $r[1], $r[2]
    if ($r[0] -eq "PASS") { Write-Host "      $line" -ForegroundColor Green } else { Write-Host "      $line" -ForegroundColor Red; $failed++ }
    Log "      $line"
}
Note "log and reports: $out (local-ci-log.txt, sweep-pinned.md, sweep-project.md, github-run.xml, project-run.xml)"
Write-Host ""
if ($failed -eq 0 -and $results.Count -eq 7) {
    Write-Host "RESULT: PASS  (the Designer step of stage 7 is still yours)" -ForegroundColor Green
    Log "RESULT: PASS"
    exit 0
}
Write-Host "RESULT: FAIL  ($failed of $($results.Count) stage(s) failed; zip the local-ci folder and send it)" -ForegroundColor Red
Log "RESULT: FAIL"
exit 1
