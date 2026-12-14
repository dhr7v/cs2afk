[Setup]
AppId={{A0D7A711-28AE-4A50-AB60-90E0451E3951}
AppName=CS2AFK
AppVersion=2.0.0
DefaultDirName={localappdata}\Programs\CS2AFK
DefaultGroupName=CS2AFK
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=dist
OutputBaseFilename=cs2afk-setup-x64
Compression=lzma2
SolidCompression=yes

[Files]
Source: "dist\cs2afk.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "run.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\CS2AFK"; Filename: "{app}\run.bat"; WorkingDir: "{app}"
