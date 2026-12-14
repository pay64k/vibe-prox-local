; Prox Local Windows installer (Inno Setup 6).
;
; Normally built via `just installer`, after `just build` has produced the
; PyInstaller folder in dist\ProxLocal-<version>. Can also be compiled
; directly:
;   ISCC /DAppVersion=<version> installer.iss

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef AppExeName
  #define AppExeName "ProxLocal-" + AppVersion + ".exe"
#endif
#ifndef SourceDir
  #define SourceDir "dist\ProxLocal-" + AppVersion
#endif

#define AppName "Prox Local"
#define AppPublisher "Prox Local"

[Setup]
; NOTE: AppId identifies this application for upgrades/uninstall and must
; never change between releases.
AppId={{33F0CD54-EF34-4108-B572-B1E91E80EA12}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL=
AppSupportURL=
AppUpdatesURL=
DefaultDirName={localappdata}\Programs\ProxLocal
DefaultGroupName=Prox Local
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=ProxLocal-{#AppVersion}-Setup
SetupIconFile=assets\prox_local.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
MinVersion=10.0
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName=Prox Local
UninstallDisplayIcon={app}\{#AppExeName}
VersionInfoVersion={#AppVersion}
VersionInfoProductVersion={#AppVersion}
VersionInfoDescription=Prox Local installer
VersionInfoCompany={#AppPublisher}

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "installai"; Description: "Download and install CPU AI upscale engines (from GitHub and Hugging Face)"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Prox Local"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"; Comment: "Prox Local"
Name: "{userdesktop}\Prox Local"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"; Comment: "Prox Local"; Tasks: desktopicon

[Registry]
; Associate .proxlocal.json project files with Prox Local (per-user).
Root: HKCU; Subkey: "Software\Classes\.proxlocal.json"; ValueType: string; ValueName: ""; ValueData: "ProxLocalProject"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\ProxLocalProject"; ValueType: string; ValueName: ""; ValueData: "Prox Local project"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\ProxLocalProject\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\{#AppExeName},0"; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\ProxLocalProject\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExeName}"" ""%1"""; Flags: uninsdeletevalue

[Run]
Filename: "{app}\{#AppExeName}"; Description: "{cm:LaunchProgram,Prox Local}"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\{#AppExeName}"; Parameters: "--install-ai"; Description: "Install CPU AI upscale engines"; WorkingDir: "{app}"; Flags: skipifsilent; Tasks: installai
