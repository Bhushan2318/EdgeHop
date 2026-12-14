; EdgeHop Windows installer (Inno Setup 6). Built by packaging\windows\build.ps1.
#ifndef AppVersion
  #define AppVersion "1.2.0"
#endif

[Setup]
AppId={{8B7E1C2A-4F1D-4E8B-9C3A-ED6E40B0C001}
AppName=EdgeHop
AppVersion={#AppVersion}
AppVerName=EdgeHop {#AppVersion}
AppPublisher=EdgeHop
DefaultDirName={autopf}\EdgeHop
DefaultGroupName=EdgeHop
DisableProgramGroupPage=yes
OutputDir=..\..\dist
OutputBaseFilename=EdgeHop-Setup-{#AppVersion}
SetupIconFile=..\icon.ico
UninstallDisplayIcon={app}\EdgeHop.exe
UninstallDisplayName=EdgeHop
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
CloseApplications=force
RestartApplications=no

[Tasks]
Name: "autostart"; Description: "Start EdgeHop automatically when I sign in (recommended: no permission question each time)"
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "..\..\build\dist\EdgeHop\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\docs\user-guide.md"; DestDir: "{app}"; DestName: "README.txt"; Flags: ignoreversion

[Icons]
Name: "{group}\EdgeHop"; Filename: "{app}\EdgeHop.exe"
Name: "{group}\EdgeHop - screen layout"; Filename: "{app}\EdgeHop.exe"; Parameters: "--layout"
Name: "{group}\EdgeHop - settings"; Filename: "{app}\EdgeHop.exe"; Parameters: "--setup"
Name: "{group}\EdgeHop - read me"; Filename: "{app}\README.txt"
Name: "{group}\Uninstall EdgeHop"; Filename: "{uninstallexe}"
Name: "{autodesktop}\EdgeHop"; Filename: "{app}\EdgeHop.exe"; Tasks: desktopicon

[Run]
; Let the two computers find and reach each other on home and office networks without
; a firewall question.
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""EdgeHop"""; Flags: runhidden
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall add rule name=""EdgeHop"" dir=in action=allow program=""{app}\EdgeHop.exe"" enable=yes profile=private,domain"; Flags: runhidden; StatusMsg: "Allowing EdgeHop through the firewall..."
Filename: "{app}\EdgeHop.exe"; Parameters: "--autostart on"; Flags: runhidden waituntilterminated; Tasks: autostart; StatusMsg: "Setting EdgeHop to start at sign-in..."
; With start at sign-in chosen, start it through that task: no second permission question.
Filename: "{sys}\schtasks.exe"; Parameters: "/Run /TN EdgeHop"; Description: "Start EdgeHop now"; Flags: postinstall nowait skipifsilent runhidden; Tasks: autostart
Filename: "{app}\EdgeHop.exe"; Description: "Open the EdgeHop window"; Flags: postinstall nowait skipifsilent runasoriginaluser; Tasks: autostart
Filename: "{app}\EdgeHop.exe"; Description: "Start EdgeHop now"; Flags: postinstall nowait skipifsilent runasoriginaluser; Tasks: not autostart

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/im EdgeHop.exe /f"; Flags: runhidden; RunOnceId: "StopEdgeHop"
Filename: "{app}\EdgeHop.exe"; Parameters: "--autostart off"; Flags: runhidden waituntilterminated; RunOnceId: "AutostartOff"
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""EdgeHop"""; Flags: runhidden; RunOnceId: "FirewallOff"
