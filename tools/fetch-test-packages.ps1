<#
.SYNOPSIS
  Downloads the two Beckhoff TE2000 packages the real-package tests run against, checks them and unpacks them.

.DESCRIPTION
  tests/test_real_packages.py needs Beckhoff's own control definitions. They are public on nuget.org
  (owner Beckhoff Automation GmbH & Co. KG). This script fetches exactly the versions below, refuses a file
  whose SHA-512 is not the one written here, and unpacks each into <Destination>\<package id>.<version>\,
  the layout of a TE2000 project's Packages folder. Nothing from Beckhoff is kept in the repository.

  Used by .github/workflows/tests.yml and by run-tests.ps1 (when no -Packages folder is given).
  A folder that is already there and complete is not downloaded again.

  Why these versions: they are the ones every expected value of the real-package tests was measured with
  (Controls 14.4.64 needs Framework 14.3.418 or newer; 14.3.500 is the one Beckhoff shipped with it).
  To move to newer packages: change the list, put in the new hashes, and run the tests.

.PARAMETER Destination
  Folder to unpack into. Created when missing.

.OUTPUTS
  The destination folder (full path), as the last line of output.

.NOTES
  Version history
    1.0  2026-12-06  First version (adversarial review 2026-12-06: no test may be skipped, so the 83
                     real-package tests run on GitHub Actions too, against packages fetched here).
#>
param([Parameter(Mandatory = $true)][string]$Destination)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"          # the progress bar of Windows PowerShell 5.1 slows a download tenfold
# nuget.org accepts TLS 1.2 or newer; Windows PowerShell 5.1 on an older .NET does not offer it by default
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
Add-Type -AssemblyName System.IO.Compression.FileSystem

# id, version, SHA-512 of the .nupkg (base64, as nuget.org states it)
$packages = @(
    @{ Id = "Beckhoff.TwinCAT.HMI.Framework"; Version = "14.3.500"; Sha512 = "MTkTtylePBKhOSpOJzc1frSu/YG+2jIy5viktcGjNjzzQzVI6FIwimtvqYJQQJs+/eLptkJ9wpmOJRUtVI2oSQ==" },
    @{ Id = "Beckhoff.TwinCAT.HMI.Controls";  Version = "14.4.64";  Sha512 = "hwDyTnIHKaUMMXGKfC5ogb4h/aqA2/lHHNE32Vei6gQTof6zus6jG9wqLqt00s4ORhCn7mib1sJ9UVlGqNT07Q==" }
)

New-Item -ItemType Directory -Force -Path $Destination | Out-Null
$Destination = (Resolve-Path $Destination).Path
$i = 0
foreach ($p in $packages) {
    $i++
    $name = "$($p.Id).$($p.Version)"
    $folder = Join-Path $Destination $name
    $nupkg = Join-Path $folder "$name.nupkg"
    $done = Join-Path $folder ".unpacked"
    if ((Test-Path $done) -and (Test-Path $nupkg)) {
        Write-Host "      [$i/$($packages.Count)] $name already there"
        continue
    }
    if (Test-Path $folder) { Remove-Item $folder -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $folder | Out-Null
    $url = "https://www.nuget.org/api/v2/package/$($p.Id)/$($p.Version)"
    Write-Host "      [$i/$($packages.Count)] downloading $name from nuget.org ..."
    Invoke-WebRequest -Uri $url -OutFile $nupkg -UseBasicParsing
    $sha = [Security.Cryptography.SHA512]::Create()
    $hash = [Convert]::ToBase64String($sha.ComputeHash([IO.File]::ReadAllBytes($nupkg)))
    if ($hash -ne $p.Sha512) {
        Remove-Item $folder -Recurse -Force
        throw "$name from $url has SHA-512 $hash, expected $($p.Sha512). Not used. (A different file under the same version is not expected on nuget.org; check the download.)"
    }
    # Expand-Archive accepts only the .zip extension; a .nupkg is a zip file
    [IO.Compression.ZipFile]::ExtractToDirectory($nupkg, $folder)
    Set-Content -Path $done -Value $hash
    $controls = @(Get-ChildItem -Path $folder -Recurse -Filter "Description.json").Count
    Write-Host "      [$i/$($packages.Count)] $name checked (SHA-512) and unpacked: $controls Description.json file(s)"
}
$Destination
