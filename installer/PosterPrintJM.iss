; Script do Instalador Windows — PosterPrintJM (Inno Setup 6)
; Compilado automaticamente pelo GitHub Actions (ou localmente via ISCC.exe)

#ifndef MyAppVersion
  #define MyAppVersion "1.2.0"
#endif

#define MyAppName "PosterPrintJM"
#define MyAppPublisher "Jonas Mikea (DEV-JM)"
#define MyAppURL "https://jonasmikea.github.io/PosterPrintJM/"
#define MyAppExeName "PosterPrintJM.exe"

[Setup]
AppId={{8F6E2B3D-9E41-4A9E-B24B-7D5E4C91A201}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} v{#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL=https://github.com/jonasmikea/PosterPrintJM/issues
AppUpdatesURL=https://github.com/jonasmikea/PosterPrintJM/releases
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; Instala no perfil do usuário sem exigir UAC/Admin, permitindo auto-atualização sem atrito
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=PosterPrintJM-Setup
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=yes

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: checkablealone

[Files]
Source: "..\dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
