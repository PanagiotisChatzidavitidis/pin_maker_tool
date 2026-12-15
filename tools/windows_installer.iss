; Inno Setup script: wraps the PyInstaller build into a normal Windows installer.
; Built by .github/workflows/windows.yml (pass /DAppVersion=1.2.3 to set the version).
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppName=Ozzie's Pin Studio
AppVersion={#AppVersion}
AppPublisher=Ozzie's Pin Studio
DefaultDirName={autopf}\Ozzie's Pin Studio
DefaultGroupName=Ozzie's Pin Studio
UninstallDisplayIcon={app}\Ozzie's Pin Studio.exe
OutputBaseFilename=OzziesPinStudio-Setup-{#AppVersion}
SetupIconFile=..\assets\icon.ico
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "desktopicon"; Description: "Put a shortcut on the desktop"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\Ozzie's Pin Studio.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Ozzie's Pin Studio"; Filename: "{app}\Ozzie's Pin Studio.exe"
Name: "{autodesktop}\Ozzie's Pin Studio"; Filename: "{app}\Ozzie's Pin Studio.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Ozzie's Pin Studio.exe"; Description: "Open Ozzie's Pin Studio"; Flags: nowait postinstall skipifsilent
