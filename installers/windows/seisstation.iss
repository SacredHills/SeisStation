; Inno Setup script. Build the application with PyInstaller first, then:
;   iscc /DAppVersion=0.1.0 installers\windows\seisstation.iss
#ifndef AppVersion
  #error Pass /DAppVersion=x.y.z
#endif

[Setup]
AppId={{7B1E0F7C-5D0B-4B7E-9E0A-6B9C2C1F4A10}
AppName=SeisStation
AppVersion={#AppVersion}
AppPublisher=SacredHills
AppPublisherURL=https://github.com/SacredHills/SEISMORA
DefaultDirName={autopf}\SeisStation
DefaultGroupName=SeisStation
DisableProgramGroupPage=yes
; same AppId, so this upgrades an installation made under the old name
UsePreviousGroup=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\..\dist\installers
OutputBaseFilename=SeisStation-{#AppVersion}-windows-x64-setup
SetupIconFile=..\..\assets\icons\seisstation.ico
UninstallDisplayIcon={app}\seisstation.exe
; "fast" on several threads keeps builds quick for a somewhat larger installer
Compression=lzma2/fast
SolidCompression=yes
LZMANumBlockThreads=4
WizardStyle=modern
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; program file and shortcuts from the old name (user data is elsewhere and is not touched)
Type: files; Name: "{app}\seismograph.exe"
Type: filesandordirs; Name: "{autoprograms}\SEISMOGRAPH"
Type: files; Name: "{autodesktop}\SEISMOGRAPH.lnk"

[Files]
Source: "..\..\dist\seisstation\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\SeisStation"; Filename: "{app}\seisstation.exe"
Name: "{group}\SeisStation (simulation mode, separate data)"; Filename: "{app}\seisstation.exe"; Parameters: "--simulate --home ""{localappdata}\SeisStation-simulation"""
Name: "{group}\Uninstall SeisStation"; Filename: "{uninstallexe}"
Name: "{autodesktop}\SeisStation"; Filename: "{app}\seisstation.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\seisstation.exe"; Description: "{cm:LaunchProgram,SeisStation}"; Flags: nowait postinstall skipifsilent
