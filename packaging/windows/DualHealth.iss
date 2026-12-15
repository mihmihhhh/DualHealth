; DualHealth installer for Windows (Inno Setup 6), §84. Built by CI (Actions ▸ CI ▸ Run workflow ▸ build), or by
; hand after tools\windows\build.ps1:
;     iscc /DAppVersion=0.1.0 packaging\windows\DualHealth.iss
; Output: dist\DualHealth-<version>-setup.exe
;
; DualHealth Lite (the same app without the 3D controller): the same script with /DLite=1, after tools\windows\build.ps1 -Lite:
;     iscc /DAppVersion=0.1.0 /DLite=1 packaging\windows\DualHealth.iss
; Output: dist\DualHealth-Lite-<version>-setup.exe. Its own AppId, folder, Start-menu name and exe (DualHealthLite.exe), so
; Lite and the full app install side by side. They share the history and settings (%APPDATA%\DualSenseHealth) and the one
; background tracker, so each uninstaller says so before offering to delete the history.
;
; - Per user, no administrator rights: installs to %LOCALAPPDATA%\Programs\DualHealth, like the app runs (never
;   elevated). A Start-menu entry, an optional desktop icon, an Add/Remove Programs entry with the app icon.
; - Never installs drivers, never changes Windows settings, never touches the controller.
; - Uninstall runs `DualHealth.exe --uninstall` first (stops background tracking so the exe isn't locked, removes the
;   start-at-login entry), then asks whether to delete the history too. The default keeps it, so a reinstall
;   carries on where it left off (PROJECT_NOTES §59).
; - Upgrades: the open app is closed first (Restart Manager); history and settings are untouched.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifdef Lite
  #define AppName "DualHealth Lite"
  #define AppExe "DualHealthLite.exe"
  #define AppDir "DualHealthLite"
  #define OutName "DualHealth-Lite-" + AppVersion + "-setup"
  #define AppGuid "{{B7D41E8A-52C6-4F0D-8E3B-6A9C1F7D2E05}"
#else
  #define AppName "DualHealth"
  #define AppExe "DualHealth.exe"
  #define AppDir "DualHealth"
  #define OutName "DualHealth-" + AppVersion + "-setup"
  #define AppGuid "{{6F0C2B5E-3E5D-4C2A-9B7E-1D4A8C3F2E91}"
#endif
#define Root ".."+"\.."

[Setup]
; Fixed for the life of the app: Windows recognises upgrades and the uninstall entry by it. Lite has its own, so the two
; never replace each other.
AppId={#AppGuid}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=M
AppCopyright=Copyright (c) 2026 M. MIT License.
VersionInfoVersion={#AppVersion}
VersionInfoDescription={#AppName} setup: a health check for your PS5 DualSense controller
VersionInfoProductName={#AppName}
AppComments=A health check for your PS5 DualSense controller: tests, stick calibration, history, and an optional Xbox or PS4 controller translator.
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=
OutputDir={#Root}\dist
OutputBaseFilename={#OutName}
SetupIconFile={#Root}\src\dualsense_health\ui\assets\brand\app_icon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop icon"; Flags: unchecked

[Files]
Source: "{#Root}\dist\{#AppDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "Open {#AppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Left behind by the app beside its files: none today (everything personal lives in %APPDATA%\DualSenseHealth).
Type: dirifempty; Name: "{app}"

[Code]
function InitializeUninstall(): Boolean;
var
  Code: Integer;
  Args: String;
begin
  Args := '--uninstall';
  if SuppressibleMsgBox(
    'Also delete your DualHealth history, settings and saved calibrations?' + #13#10 + #13#10 +
    'Choose No to keep them: if you install DualHealth again, it carries on where it left off.' + #13#10 +
    'DualHealth and DualHealth Lite share them: Yes removes them for both.' + #13#10 +
    'Calibrations kept on the controller itself stay on the controller either way.',
    mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
    Args := Args + ' --remove-data';
  { Before any file is removed: stop the tracker (it would lock the exe) and remove the start-at-login entry.
    Exit code 2 = the app window is open: stop here, nothing has been changed. }
  Result := True;
  if Exec(ExpandConstant('{app}\{#AppExe}'), Args, '', SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 2) then
  begin
    SuppressibleMsgBox('{#AppName} is open. Close it, then uninstall again.', mbError, MB_OK, IDOK);
    Result := False;
  end;
end;
