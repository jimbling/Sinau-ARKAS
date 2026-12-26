#define MyAppName "ARKAS Bridge"
#ifndef MyAppVersion
  #define MyAppVersion "1.1.0"
#endif
#ifndef MySourceDir
  #define MySourceDir "..\dist\ARKASBridge"
#endif

[Setup]
AppId={{7B2E6C0C-2F6A-4C58-9A3D-0C6E5B8B6A11}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher=ARKAS Bridge
DefaultDirName={localappdata}\Programs\ARKAS Bridge
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist\release
OutputBaseFilename=ARKAS-Bridge-Setup-{#MyAppVersion}
SetupIconFile=..\build_cache\arkas_bridge.ico
UninstallDisplayIcon={app}\ARKASBridge.exe
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
DisableWelcomePage=no

[Languages]
Name: "indonesian"; MessagesFile: "Indonesian.isl"

[Tasks]
Name: "desktopicon"; Description: "Buat shortcut di Desktop"; GroupDescription: "Shortcut:"; Flags: checkedonce
Name: "autostart"; Description: "Jalankan ARKAS Bridge otomatis saat Windows mulai (di tray)"; GroupDescription: "Opsi:"; Flags: checkedonce

[Files]
Source: "{#MySourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\ARKAS Bridge"; Filename: "{app}\ARKASBridge.exe"; WorkingDir: "{app}"
Name: "{group}\Uninstall ARKAS Bridge"; Filename: "{uninstallexe}"
Name: "{autodesktop}\ARKAS Bridge"; Filename: "{app}\ARKASBridge.exe"; WorkingDir: "{app}"; Tasks: desktopicon
Name: "{userstartup}\ARKAS Bridge"; Filename: "{app}\ARKASBridge.exe"; Parameters: "--autostart"; WorkingDir: "{app}"; Tasks: autostart

[Run]
Filename: "{app}\ARKASBridge.exe"; Description: "Jalankan ARKAS Bridge sekarang"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent

[Messages]
indonesian.WelcomeLabel2=Installer akan memasang [name/ver] di komputer ini.%n%nTidak perlu Python, PostgreSQL, atau aplikasi ARKAS. Data aplikasi disimpan terpisah di folder data pengguna dan tidak dihapus saat uninstall.%n%nKlik Lanjut untuk memulai.
indonesian.FinishedLabel=ARKAS Bridge telah dipasang. Jalankan dari shortcut atau biarkan berjalan di tray.
