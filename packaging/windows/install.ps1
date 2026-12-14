# Installs the ready-to-run EdgeHop folder. Started by "Install EdgeHop.bat".
param([string]$UserHome = $env:USERPROFILE, [switch]$Elevated)
$ErrorActionPreference = 'Stop'
try {
    $me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
    if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        Start-Process powershell -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -UserHome `"$UserHome`" -Elevated"
        exit
    }
    $src = $PSScriptRoot
    $dst = Join-Path $env:ProgramFiles 'EdgeHop'

    Write-Host 'Closing any EdgeHop that is running...'
    Get-Process -Name EdgeHop -ErrorAction SilentlyContinue | Stop-Process -Force
    Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" |
        Where-Object { $_.CommandLine -match 'edgehop\.py' } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    $old = Join-Path $dst 'unins000.exe'
    if (Test-Path $old) { Start-Process $old -ArgumentList '/VERYSILENT /NORESTART' -Wait }
    Start-Sleep -Seconds 2

    Write-Host "Copying EdgeHop to $dst ..."
    if (Test-Path $dst) { Remove-Item $dst -Recurse -Force }
    New-Item -ItemType Directory -Path $dst | Out-Null
    Copy-Item (Join-Path $src 'python'), (Join-Path $src 'app'), (Join-Path $src 'uninstall.ps1') $dst -Recurse
    Get-ChildItem $dst -Recurse -File | Unblock-File

    $python = Join-Path $dst 'python\python.exe'
    $pythonw = Join-Path $dst 'python\pythonw.exe'
    $script = Join-Path $dst 'app\edgehop.py'
    $version = & $python $script --version
    if ($LASTEXITCODE) { throw 'EdgeHop did not start' }
    Write-Host "$version runs."

    # Settings from a first-version folder install are carried over.
    $config = Join-Path $UserHome '.edgehop.json'
    if (-not (Test-Path $config) -and (Test-Path 'C:\edgehop\config.json')) {
        Copy-Item 'C:\edgehop\config.json' $config
        Write-Host 'Kept your earlier settings.'
    }

    Write-Host 'Letting EdgeHop talk on your local network...'
    Get-NetFirewallRule -DisplayName 'EdgeHop' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    New-NetFirewallRule -DisplayName 'EdgeHop' -Direction Inbound -Action Allow -Program $pythonw -RemoteAddress LocalSubnet | Out-Null

    $shell = New-Object -ComObject WScript.Shell
    foreach ($folder in @([Environment]::GetFolderPath('CommonPrograms'), [Environment]::GetFolderPath('CommonDesktopDirectory'))) {
        $link = $shell.CreateShortcut((Join-Path $folder 'EdgeHop.lnk'))
        $link.TargetPath = $pythonw
        $link.Arguments = "`"$script`""
        $link.WorkingDirectory = Split-Path $script
        $link.IconLocation = Join-Path $dst 'app\packaging\icon.ico'
        $link.Save()
    }

    $start = $false
    if ($UserHome -eq $env:USERPROFILE) {
        & $python $script --autostart on
        $start = -not $LASTEXITCODE
    }
    if ($start) { schtasks /Run /TN EdgeHop | Out-Null }
    # Opened through Explorer so the window itself does not run as administrator.
    Start-Process explorer.exe -ArgumentList "`"$([Environment]::GetFolderPath('CommonPrograms'))\EdgeHop.lnk`""
    Write-Host "`nDone. EdgeHop is installed; open it from the desktop icon."
    Write-Host 'It starts by itself when you sign in (untick that in the window if you prefer).'
} catch {
    Write-Host "`nInstall failed: $_" -ForegroundColor Red
}
Read-Host "`nPress Enter to close this installer"
