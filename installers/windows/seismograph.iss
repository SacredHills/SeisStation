; Inno Setup script. Build the application with PyInstaller first, then:
;   iscc /DAppVersion=0.1.0 installers\windows\seismograph.iss
#ifndef AppVersion
  #error Pass /DAppVersion=x.y.z
#endif

[Setup]
AppId={{7B1E0F7C-5D0B-4B7E-9E0A-6B9C2C1F4A10}
AppName=SEISMOGRAPH
AppVersion={#AppVersion}
AppPublisher=SacredHills
AppPublisherURL=https://github.com/SacredHills/SEISMORA
DefaultDirName={autopf}\SEISMOGRAPH
DefaultGroupName=SEISMOGRAPH
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\..\dist\installers
OutputBaseFilename=SEISMOGRAPH-{#AppVersion}-windows-x64-setup
SetupIconFile=..\..\assets\icons\seismograph.ico
UninstallDisplayIcon={app}\seismograph.exe
; "fast" on several threads keeps builds quick for a somewhat larger installer
Compression=lzma2/fast
SolidCompression=yes
LZMANumBlockThreads=4
WizardStyle=modern
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\..\dist\seismograph\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\SEISMOGRAPH"; Filename: "{app}\seismograph.exe"
Name: "{group}\SEISMOGRAPH (simulation mode, separate data)"; Filename: "{app}\seismograph.exe"; Parameters: "--simulate --home ""{localappdata}\SEISMOGRAPH-simulation"""
Name: "{group}\Uninstall SEISMOGRAPH"; Filename: "{uninstallexe}"
Name: "{autodesktop}\SEISMOGRAPH"; Filename: "{app}\seismograph.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\seismograph.exe"; Description: "{cm:LaunchProgram,SEISMOGRAPH}"; Flags: nowait postinstall skipifsilent
