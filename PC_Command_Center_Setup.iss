#define MyAppName "PULSE"
#define MyAppVersion "1.0.0"
#define MyAppExeName "PulseCDC.exe"

[Setup]
AppId={{D0B7F1C4-9A23-4A68-9E31-5010A1000001}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=Mockingjay
DefaultDirName={autopf}\PULSE
DefaultGroupName=PULSE
OutputDir=Output
OutputBaseFilename=PULSE_Desktop_Setup_{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=assets\PulseCDC.ico
PrivilegesRequired=admin
ArchitecturesInstallIn64BitMode=x64
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "Создать ярлык на рабочем столе"; Flags: unchecked
Name: "autostart"; Description: "Запускать PULSE вместе с Windows"; Flags: checkedonce

[Files]
Source: "dist\PulseCDC\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "sensor-service\publish\*"; DestDir: "{app}\sensor-service"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "install-service.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "uninstall-service.ps1"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\PULSE"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\PULSE"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
Name: "{userstartup}\PULSE"; Filename: "{app}\{#MyAppExeName}"; Tasks: autostart

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\install-service.ps1"""; StatusMsg: "Установка службы датчиков PULSE..."; Flags: runhidden waituntilterminated
Filename: "{app}\{#MyAppExeName}"; Description: "Запустить PULSE"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\uninstall-service.ps1"""; Flags: runhidden waituntilterminated
