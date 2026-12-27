#define MyAppName "PULSE"
#define MyAppVersion "1.0.4"
#define MyAppExeName "PULSE.exe"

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
Source: "dist\PULSE\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "sensor-service\publish\*"; DestDir: "{app}\sensor-service"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\PULSE"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\PULSE"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
Name: "{userstartup}\PULSE"; Filename: "{app}\{#MyAppExeName}"; Tasks: autostart

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Запустить PULSE"; Flags: postinstall nowait skipifsilent

[Code]
procedure RunSc(const Params: String; IgnoreFailure: Boolean);
var
  ResultCode: Integer;
  Ok: Boolean;
begin
  Ok := Exec(ExpandConstant('{sys}\sc.exe'), Params, '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  if (not IgnoreFailure) and ((not Ok) or (ResultCode <> 0)) then
    RaiseException('Не удалось настроить службу датчиков PULSE. Код: ' + IntToStr(ResultCode));
end;

procedure RunNetsh(const Params: String; IgnoreFailure: Boolean);
var
  ResultCode: Integer;
  Ok: Boolean;
begin
  Ok := Exec(ExpandConstant('{sys}\netsh.exe'), Params, '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  if (not IgnoreFailure) and ((not Ok) or (ResultCode <> 0)) then
    RaiseException('Не удалось настроить локальный доступ PULSE. Код: ' + IntToStr(ResultCode));
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ServiceExe: String;
begin
  if CurStep = ssPostInstall then
  begin
    RunSc('stop PULSEHardwareSensors', True);
    RunSc('delete PULSEHardwareSensors', True);
    Sleep(2000);
    ServiceExe := ExpandConstant('{app}\sensor-service\PCCommandCenter.SensorService.exe');
    RunSc('create PULSEHardwareSensors binPath= "' + ServiceExe + '" start= auto DisplayName= "PULSE Hardware Sensor Service"', False);
    RunSc('description PULSEHardwareSensors "PULSE hardware monitoring service"', True);
    RunSc('start PULSEHardwareSensors', False);
    RunNetsh('advfirewall firewall delete rule name= "PULSE Local Network"', True);
    RunNetsh('advfirewall firewall add rule name= "PULSE Local Network" dir= in action= allow protocol= TCP localport= 8765 profile= private', False);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
  begin
    RunSc('stop PULSEHardwareSensors', True);
    RunSc('delete PULSEHardwareSensors', True);
    RunNetsh('advfirewall firewall delete rule name= "PULSE Local Network"', True);
  end;
end;
