; Fonekstra Windows Zero-Terminal End-User Installer (Inno Setup 6)
; Builds Fonekstra-Setup-x64.exe — no admin/UAC required (per-user %LOCALAPPDATA% install).

#ifndef MyAppVersion
  #define MyAppVersion "0.1.0"
#endif
#define MyAppName "Fonekstra"
#define MyAppPublisher "Fonekstra Open Source"
#define MyAppURL "https://github.com/semudu/fonekstra"
#define MyAppExeName "Fonekstra.exe"

[Setup]
AppId={{8D6E4A1C-9B2F-4E53-A7C2-6B9F1D8E304A}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={localappdata}\Programs\{#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\..\dist\installers
OutputBaseFilename=Fonekstra-{#MyAppVersion}-Windows-Setup-x64
SetupIconFile=..\icons\fonekstra.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Masaüstüne Fonekstra kısayolu oluştur"; GroupDescription: "Kısayollar:"
Name: "autostart"; Description: "Windows açılışında arka planda sessizce başlat (önerilen)"; GroupDescription: "Arka Plan & MCP:"
Name: "mcpauto"; Description: "Kurulu YZ araçlarına (Claude, Codex, Antigravity, Cursor, VS Code) MCP olarak otomatik ekle"; GroupDescription: "Arka Plan & MCP:"

[Files]
Source: "..\..\dist\Fonekstra\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; AppUserModelID: "Fonekstra.Desktop.App"; Comment: "Yerel Yatırım Fonu Portföy Takipçisi"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; AppUserModelID: "Fonekstra.Desktop.App"; Tasks: desktopicon; Comment: "Yerel Yatırım Fonu Portföy Takipçisi"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Fonekstra"; ValueData: """{app}\{#MyAppExeName}"" --background"; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\{#MyAppExeName}"; Parameters: "--register-mcp"; StatusMsg: "Kurulu yapay zeka araçlarına MCP bağlantısı ekleniyor..."; Flags: runhidden waituntilterminated; Tasks: mcpauto
Filename: "{app}\{#MyAppExeName}"; Description: "Fonekstra'yı şimdi başlat"; Flags: nowait postinstall skipifsilent
