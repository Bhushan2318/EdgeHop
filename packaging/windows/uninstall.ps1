# Removes EdgeHop. Right-click > Run with PowerShell.
$me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Start-Process powershell -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    exit
}
Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" |
    Where-Object { $_.CommandLine -match 'edgehop\.py' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
schtasks /Delete /TN EdgeHop /F 2>$null
Get-NetFirewallRule -DisplayName 'EdgeHop' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
Remove-Item (Join-Path ([Environment]::GetFolderPath('CommonPrograms')) 'EdgeHop.lnk'), (Join-Path ([Environment]::GetFolderPath('CommonDesktopDirectory')) 'EdgeHop.lnk') -ErrorAction SilentlyContinue
Set-Location $env:TEMP
Remove-Item (Join-Path $env:ProgramFiles 'EdgeHop') -Recurse -Force
