; Inno Setup 6 Script for RealTimeTranslateCat (Freeware for Windows 11)
#define MyAppName "RealTimeTranslateCat"
#define MyAppVersion "1.0.0"
#define MyAppExeName "RealTimeTranslateCat.exe"

[Setup]
AppId={{8D4F5C1A-2B9E-4B20-9C4E-1234567890AB}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=RealTimeTranslateCat Open Source
DefaultDirName=C:\RealTimeTranslateCat
DisableDirPage=no
DefaultGroupName={#MyAppName}
LicenseFile=..\LICENSE
SetupIconFile=..\assets\cat_icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
OutputDir=..\installer_output
OutputBaseFilename=RealTimeTranslateCat_Setup_Win11
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
MinVersion=10.0.22000
PrivilegesRequired=admin

[Languages]
Name: "chinesetraditional"; MessagesFile: "compiler:Languages\ChineseTraditional.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Dirs]
Name: "{app}\savefile"; Permissions: users-modify
Name: "{app}\models"; Permissions: users-modify

[Files]
Source: "..\dist\RealTimeTranslateCat\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\assets\cat_icon.ico"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\assets\cat_icon.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
