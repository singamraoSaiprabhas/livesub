[Setup]
AppName=LiveSub
AppVersion=1.0.0
DefaultDirName={autopf}\LiveSub
DefaultGroupName=LiveSub
SetupIconFile=assets\app.ico
OutputBaseFilename=LiveSub-Setup-v1.0
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=admin
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\LiveSub\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "vc_redist.x64.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall

[Icons]
Name: "{autoprograms}\LiveSub"; Filename: "{app}\LiveSub.exe"
Name: "{autodesktop}\LiveSub"; Filename: "{app}\LiveSub.exe"; Tasks: desktopicon

[Run]
Filename: "{tmp}\vc_redist.x64.exe"; Parameters: "/install /quiet /norestart"; StatusMsg: "Installing Microsoft Visual C++ Runtime..."; Flags: waituntilterminated
Filename: "{app}\LiveSub.exe"; Description: "Launch LiveSub"; Flags: nowait postinstall skipifsilent runasoriginaluser