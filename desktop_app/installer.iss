[Setup]
AppName=LiveSub
AppVersion=1.0.0
DefaultDirName={autopf}\LiveSub
DefaultGroupName=LiveSub
SetupIconFile=assets\app.ico
OutputBaseFilename=LiveSub-Setup-v1.0
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=lowest
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\LiveSub\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\LiveSub"; Filename: "{app}\LiveSub.exe"
Name: "{autodesktop}\LiveSub"; Filename: "{app}\LiveSub.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\LiveSub.exe"; Description: "Launch LiveSub"; Flags: nowait postinstall skipifsilent