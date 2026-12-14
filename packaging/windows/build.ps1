# Builds dist\EdgeHop-Setup-<version>.exe: a one-click installer that needs no Python.
# Needs (only on the computer that builds it): Python 3.10+ and Inno Setup 6
#   winget install --id JRSoftware.InnoSetup -e --scope user
# Run:  powershell -ExecutionPolicy Bypass -File packaging\windows\build.ps1
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
Set-Location $root

$version = [regex]::Match((Get-Content edgehop.py -Raw), '__version__ = "([^"]+)"').Groups[1].Value
if (-not $version) { throw "No __version__ found in edgehop.py" }
Write-Host "Building EdgeHop $version"

# 1. A separate Python environment just for building
$venv = Join-Path $root 'build\venv'
$py = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path $py)) {
    if (Get-Command py -ErrorAction SilentlyContinue) { & py -3 -m venv $venv } else { & python -m venv $venv }
}
& $py -m pip install --disable-pip-version-check -q -r requirements.txt 'pyinstaller>=6.10'
if ($LASTEXITCODE) { throw 'pip install failed' }

# 2. Program details shown in Windows (file properties, Task Manager)
$parts = ($version.Split('.') + @('0', '0', '0'))[0..3] -join ', '
$versionInfo = Join-Path $root 'build\version_info.txt'
@"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($parts), prodvers=($parts)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'EdgeHop'),
      StringStruct('FileDescription', 'EdgeHop - one keyboard and mouse for two computers'),
      StringStruct('FileVersion', '$version'),
      StringStruct('InternalName', 'EdgeHop'),
      StringStruct('OriginalFilename', 'EdgeHop.exe'),
      StringStruct('ProductName', 'EdgeHop'),
      StringStruct('ProductVersion', '$version')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"@ | Set-Content -Encoding utf8 $versionInfo

# 3. EdgeHop.exe with everything it needs (Python included) in build\dist\EdgeHop
& $py -m PyInstaller --noconfirm --clean --noconsole --name EdgeHop `
    --icon (Join-Path $root 'packaging\icon.ico') --version-file $versionInfo `
    --exclude-module mac --add-data "$(Join-Path $root 'packaging\icon.ico');packaging" `
    --distpath (Join-Path $root 'build\dist') --workpath (Join-Path $root 'build\work') `
    --specpath (Join-Path $root 'build') edgehop.py
if ($LASTEXITCODE) { throw 'PyInstaller failed' }

# 4. Quick check that the built program starts without Python
$p = Start-Process (Join-Path $root 'build\dist\EdgeHop\EdgeHop.exe') -ArgumentList '--version' -Wait -PassThru
if ($p.ExitCode -ne 0) { throw "Built EdgeHop.exe did not start properly (exit $($p.ExitCode))" }
Write-Host "EdgeHop.exe starts"

# 5. The installer
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
          "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
          "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw 'Inno Setup 6 not found. Install it: winget install --id JRSoftware.InnoSetup -e --scope user' }
& $iscc /Q "/DAppVersion=$version" (Join-Path $root 'packaging\windows\EdgeHop.iss')
if ($LASTEXITCODE) { throw 'Inno Setup failed' }
$setup = Join-Path $root "dist\EdgeHop-Setup-$version.exe"
Write-Host "Done: $setup ($([math]::Round((Get-Item $setup).Length / 1MB, 1)) MB)"
