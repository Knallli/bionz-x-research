; Inno Setup 6 script for BIONZ Look Lab (Windows x64).
; Build: iscc /DAppVersion=1.2.3 /DSourceDir=..\dist\BIONZ-Look-Lab-portable installer\BIONZ-Look-Lab.iss
;
; Wraps the same files as the portable zip (scripts/build_look_lab_release.ps1 writes
; dist\BIONZ-Look-Lab-portable: bionz-look-lab.exe + README.txt). The exe is self-contained
; (static MSVC CRT), so nothing else is installed. No administrator rights by default: it installs
; for the current user; the dialog offers an all-users install instead. Look Lab never talks to
; the camera and installs no driver.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\BIONZ-Look-Lab-portable"
#endif
#define AppName "BIONZ Look Lab"
#define AppExe "bionz-look-lab.exe"

[Setup]
AppId={{38DE7116-5917-4AC5-88FA-C9F892612716}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=BIONZ X community project
AppPublisherURL=https://github.com/ivica00/bionz-x-research
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=BIONZ-Look-Lab-Setup
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\apps\isp-studio\crates\bionz-app\assets\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\{#AppName} README"; Filename: "{app}\README.txt"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
