[Setup]
#define AppVersion GetFileVersion("dist\ContextHub\ContextHub.exe")
#ifndef HubVersion
#define HubVersion "1.2.1"
#endif
AppId=ContextHub.Desktop
AppName=ContextHub
AppVersion={#HubVersion}
VersionInfoVersion={#AppVersion}
AppPublisher=ContextHub
AppPublisherURL=https://github.com/wh1090220084/ContextHub
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\ContextHub
DefaultGroupName=ContextHub
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=release
OutputBaseFilename=ContextHub-Setup-v{#HubVersion}-x64
SetupIconFile=dist\ContextHub\_internal\assets\ContextHub.ico
UninstallDisplayIcon={app}\ContextHub.exe
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
CloseApplications=no
AppMutex=Local\ContextHubInstalled
[Tasks]
Name: desktopicon; Description: "创建桌面快捷方式"
Name: startup; Description: "登录 Windows 后在系统托盘运行"; Flags: unchecked
[Files]
Source: "dist\ContextHub\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "portable.flag,\data\*"
[Icons]
Name: "{group}\ContextHub"; Filename: "{app}\ContextHub.exe"
Name: "{autodesktop}\ContextHub"; Filename: "{app}\ContextHub.exe"; Tasks: desktopicon
Name: "{group}\Chrome 扩展目录"; Filename: "{app}\_internal\extension"
[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "ContextHub"; ValueData: """{app}\ContextHub.exe"" --no-open"; Tasks: startup; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "ContextHub"; Tasks: not startup; Flags: deletevalue
[Run]
Filename: "{app}\ContextHub.exe"; Description: "启动 ContextHub"; Flags: nowait postinstall skipifsilent
